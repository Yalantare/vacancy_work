import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from models import HHAuth

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(ENV_PATH, override=True)

HH_API_BASE = "https://api.hh.ru"
HH_OAUTH_AUTHORIZE = "https://hh.ru/oauth/authorize"
HH_OAUTH_TOKEN_URL = "https://api.hh.ru/token"


def _reload_env() -> None:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)


def _clean_user_agent() -> str:
    _reload_env()
    ua = os.getenv("HH_USER_AGENT", "").strip()
    # По документации hh.ru (стр. 1) запрещены домены example.com и .local
    if not ua or ".local" in ua or "example.com" in ua:
        return "VacancyWorkHR/1.0 (hr-support@vacancywork.app)"
    return ua


def _hh_headers(token: str = "") -> dict:
    ua = _clean_user_agent()
    headers = {
        "HH-User-Agent": ua,
        "User-Agent": ua,
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def has_oauth_credentials() -> bool:
    _reload_env()
    return bool(os.getenv("HH_CLIENT_ID", "").strip() and os.getenv("HH_CLIENT_SECRET", "").strip())


def get_redirect_uri() -> str:
    _reload_env()
    return os.getenv("HH_REDIRECT_URI", "http://127.0.0.1:8000/api/hh/oauth/callback").strip()


def _get_or_create_auth_row(db: Session) -> HHAuth:
    row = db.query(HHAuth).first()
    if not row:
        row = HHAuth()
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def get_hh_status_info(db: Session) -> dict:
    _reload_env()
    env_token = os.getenv("HH_ACCESS_TOKEN", "").strip()
    row = db.query(HHAuth).first()
    user_connected = bool(env_token or (row and row.access_token))
    account_name = (row.account_name if row and row.account_name else "") or (
        "ENV Token" if env_token else ""
    )
    return {
        "hh_oauth_ready": has_oauth_credentials(),
        "hh_token_configured": user_connected,
        "hh_account": account_name,
    }


def build_oauth_authorize_url() -> str:
    """Формирует ссылку OAuth2 авторизации пользователя/работодателя (стр. 4-7 документации)."""
    client_id = os.getenv("HH_CLIENT_ID", "").strip()
    if not client_id:
        raise ValueError("Укажите HH_CLIENT_ID и HH_CLIENT_SECRET в backend/.env (из https://dev.hh.ru/admin)")
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": get_redirect_uri(),
        "skip_choose_account": "true",
    }
    return f"{HH_OAUTH_AUTHORIZE}?{urlencode(params)}"


async def exchange_code_for_token(db: Session, code: str) -> HHAuth:
    """Обменивает временный authorization_code на пару access_token + refresh_token (стр. 6, 9-10)."""
    client_id = os.getenv("HH_CLIENT_ID", "").strip()
    client_secret = os.getenv("HH_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise ValueError("HH_CLIENT_ID / HH_CLIENT_SECRET не настроены")

    form_data = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "redirect_uri": get_redirect_uri(),
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            HH_OAUTH_TOKEN_URL,
            data=form_data,
            headers={**_hh_headers(), "Content-Type": "application/x-www-form-urlencoded"},
        )
        resp.raise_for_status()
        token_data = resp.json()

        access_token = token_data["access_token"]
        me_resp = await client.get(f"{HH_API_BASE}/me", headers=_hh_headers(access_token))
        me_data = me_resp.json() if me_resp.status_code == 200 else {}

    row = _get_or_create_auth_row(db)
    row.access_token = access_token
    row.refresh_token = token_data.get("refresh_token", "")
    expires_in = int(token_data.get("expires_in", 1209600))
    row.expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(expires_in - 60, 60))

    employer = me_data.get("employer") or {}
    manager = me_data.get("manager") or {}
    person = " ".join(x for x in [me_data.get("first_name", ""), me_data.get("last_name", "")] if x).strip()
    row.account_name = employer.get("name") or person or me_data.get("email") or "hh.ru"
    row.employer_id = str(employer.get("id") or "")
    row.manager_id = str(manager.get("id") or "")
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def clear_hh_auth(db: Session) -> None:
    row = db.query(HHAuth).first()
    if row:
        row.access_token = ""
        row.refresh_token = ""
        row.expires_at = None
        row.account_name = ""
        db.commit()


async def get_valid_user_token(db: Session) -> str:
    """Возвращает действующий токен работодателя (при истечении обновляет по refresh_token, стр. 6-7)."""
    env_token = os.getenv("HH_ACCESS_TOKEN", "").strip()
    if env_token:
        return env_token

    row = db.query(HHAuth).first()
    if not row or not row.access_token:
        return ""

    now = datetime.now(timezone.utc)
    exp = row.expires_at
    if exp and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)

    if exp and now >= exp and row.refresh_token:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                HH_OAUTH_TOKEN_URL,
                data={"grant_type": "refresh_token", "refresh_token": row.refresh_token},
                headers={**_hh_headers(), "Content-Type": "application/x-www-form-urlencoded"},
            )
            if resp.status_code == 200:
                data = resp.json()
                row.access_token = data["access_token"]
                row.refresh_token = data.get("refresh_token", row.refresh_token)
                expires_in = int(data.get("expires_in", 1209600))
                row.expires_at = now + timedelta(seconds=max(expires_in - 60, 60))
                db.commit()

    return row.access_token


async def get_any_read_token(db: Session) -> str:
    """Возвращает токен пользователя либо бессрочный токен приложения (стр. 331) для публичных методов."""
    user_tok = await get_valid_user_token(db)
    if user_tok:
        return user_tok

    row = _get_or_create_auth_row(db)
    if row.app_token:
        return row.app_token

    client_id = os.getenv("HH_CLIENT_ID", "").strip()
    client_secret = os.getenv("HH_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        return ""

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            HH_OAUTH_TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers={**_hh_headers(), "Content-Type": "application/x-www-form-urlencoded"},
        )
        if resp.status_code == 200:
            row.app_token = resp.json().get("access_token", "")
            db.commit()
            return row.app_token
    return ""


def extract_hh_id(url_or_id: str) -> str:
    match = re.search(r"vacancy/(\d{6,12})", (url_or_id or "").strip())
    if match:
        return match.group(1)
    match_num = re.search(r"\b(\d{6,12})\b", (url_or_id or "").strip())
    return match_num.group(1) if match_num else ""


def extract_hh_host(url_or_id: str) -> str:
    raw = (url_or_id or "").lower()
    for host in ("hh.kz", "rabota.by", "hh.uz", "hh1.az", "headhunter.ge", "headhunter.kg"):
        if host in raw:
            return host
    return "hh.ru"


def strip_html(raw_html: str) -> str:
    text = re.sub(r"<(br|p|/p|/li|li)[^>]*>", "\n", raw_html or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


async def fetch_hh_vacancy(db: Session, url_or_id: str) -> dict:
    """Импорт описания вакансии GET /vacancies/{vacancy_id} (стр. 165-169)."""
    vacancy_id = extract_hh_id(url_or_id)
    if not vacancy_id:
        raise ValueError("Не удалось распознать ID вакансии hh.ru")

    host = extract_hh_host(url_or_id)
    token = await get_any_read_token(db)

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(
            f"{HH_API_BASE}/vacancies/{vacancy_id}",
            params={"host": host},
            headers=_hh_headers(token),
        )
        if resp.status_code == 403:
            err_body = resp.json() if "application/json" in resp.headers.get("content-type", "") else {}
            errors = err_body.get("errors") or []
            is_captcha = any("captcha" in (e.get("value") or "") or "captcha" in (e.get("type") or "") for e in errors)
            hint = "требуется капча для анонимного запроса" if is_captcha else "доступ ограничен без токена"
            raise ValueError(
                f"API hh.ru вернул 403 ({hint}). Вставьте текст вакансии в открывшемся поле ниже "
                "или импортируйте её в 1 клик через браузерное расширение HR AI (либо подключите OAuth2 / HH_ACCESS_TOKEN)."
            )
        resp.raise_for_status()
        data = resp.json()

    description = strip_html(data.get("description", ""))
    skills = [s.get("name", "") for s in data.get("key_skills", []) if s.get("name")]
    exp = (data.get("experience") or {}).get("name", "")
    work_formats = ", ".join(w.get("name", "") for w in (data.get("work_format") or []) if w.get("name"))
    schedule = work_formats or (data.get("schedule") or {}).get("name", "")
    area = (data.get("area") or {}).get("name", "")
    employer = (data.get("employer") or {}).get("name", "")

    profile_parts = [
        p
        for p in [
            f"Опыт: {exp}" if exp else "",
            f"Формат: {schedule}" if schedule else "",
            f"Город: {area}" if area else "",
        ]
        if p
    ]

    return {
        "hh_vacancy_id": vacancy_id,
        "title": data.get("name", ""),
        "company_description": employer,
        "responsibilities": description,
        "requirements": ", ".join(skills) if skills else description[:600],
        "candidate_profile": " | ".join(profile_parts),
    }


async def fetch_hh_negotiations(db: Session, hh_vacancy_id: str) -> list[dict]:
    """Подгружает отклики работодателя (стр. 93-94, 104-108, 126-127, 204-205 — бесплатно с topic_id)."""
    token = await get_valid_user_token(db)
    if not token:
        raise ValueError(
            "Подключите аккаунт работодателя hh.ru (OAuth2 / HH_ACCESS_TOKEN) "
            "или соберите отклики прямо со страницы hh.ru через браузерное расширение Vue."
        )

    vacancy_id = extract_hh_id(hh_vacancy_id)
    if not vacancy_id:
        raise ValueError("У вакансии не указан ID вакансии на hh.ru (укажите в «Шаблоны и авто-ответы»)")

    results = []
    async with httpx.AsyncClient(timeout=25.0) as client:
        # Шаг 1: получаем список коллекций откликов конкретной вакансии (стр. 116-118)
        meta_resp = await client.get(
            f"{HH_API_BASE}/negotiations",
            params={"vacancy_id": vacancy_id, "status": "active"},
            headers=_hh_headers(token),
        )
        meta_resp.raise_for_status()
        collections = meta_resp.json().get("collections", [])

        # Берем коллекцию неразобранных откликов (response) или первую доступную
        collection_urls = [
            c.get("url")
            for c in collections
            if c.get("url") and c.get("id") in ("response", "unread", "consider")
        ]
        if not collection_urls and collections:
            first_url = collections[0].get("url")
            if first_url:
                collection_urls = [first_url]

        seen_ids = set()
        for col_url in collection_urls[:2]:
            items_resp = await client.get(
                col_url,
                params={"vacancy_id": vacancy_id, "per_page": 20},
                headers=_hh_headers(token),
            )
            if items_resp.status_code != 200:
                continue

            for item in items_resp.json().get("items", []):
                nid = str(item.get("id") or "")
                if not nid or nid in seen_ids:
                    continue
                seen_ids.add(nid)

                resume_short = item.get("resume") or {}
                # resume.url уже содержит ?topic_id={nid} (стр. 127, 205), что дает бесплатный просмотр резюме и контактов откликнувшегося
                resume_url = resume_short.get("url")
                full_resume = resume_short
                if resume_url:
                    r_resp = await client.get(resume_url, headers=_hh_headers(token))
                    if r_resp.status_code == 200:
                        full_resume = r_resp.json()

                chat_id = str(item.get("chat_id") or "")
                actions_map = {
                    (a.get("id") or "").lower(): a.get("url")
                    for a in (item.get("actions") or [])
                    if a.get("id") and a.get("url")
                }
                results.append(_format_hh_resume(nid, chat_id, actions_map, full_resume))

    return results


def _format_hh_resume(negotiation_id: str, chat_id: str, actions_map: dict, r: dict) -> dict:
    name = " ".join(
        x for x in [r.get("last_name", ""), r.get("first_name", ""), r.get("middle_name", "")] if x
    ).strip() or (r.get("title") or "Кандидат с hh.ru")

    exp_lines = []
    for job in r.get("experience") or []:
        company = job.get("company", "")
        pos = job.get("position", "")
        desc = strip_html(job.get("description", ""))
        start = job.get("start", "")
        end = job.get("end") or "по настоящее время"
        exp_lines.append(f"- {pos} в {company} ({start} — {end}): {desc}")

    skills = ", ".join(r.get("skill_set") or [])
    about = strip_html(r.get("skills", ""))

    contacts = {
        "hh_url": r.get("alternate_url", ""),
        "hh_chat_id": chat_id,
        "hh_actions": actions_map,
    }
    for c in r.get("contact") or []:
        ctype = (c.get("type") or {}).get("id", "")
        val = c.get("value")
        if ctype == "email" and isinstance(val, str):
            contacts["email"] = val
        elif ctype == "cell" and isinstance(val, dict):
            phone = val.get("formatted", "")
            contacts["phone"] = phone
            digits = re.sub(r"\D", "", phone)
            if len(digits) >= 10:
                contacts["whatsapp"] = digits

    # Ссылки на соцсети / Telegram из поля site резюме (стр. 204, 209)
    for site in r.get("site") or []:
        s_url = str(site.get("url") or "")
        tg_m = re.search(r"(?:t\.me/|@)([A-Za-z0-9_]{4,32})", s_url)
        if tg_m and not contacts.get("telegram"):
            contacts["telegram"] = tg_m.group(1)

    resume_text = (
        f"ФИО: {name}\n"
        f"Желаемая должность: {r.get('title', '')}\n"
        f"Ключевые навыки: {skills}\n"
        f"Опыт работы:\n" + "\n".join(exp_lines) + "\n"
        f"О себе:\n{about}"
    ).strip()

    return {
        "hh_negotiation_id": negotiation_id,
        "full_name": name,
        "contacts": contacts,
        "resume_text": resume_text,
    }


async def send_hh_status(
    db: Session,
    negotiation_id: str,
    target_status: str,
    message: str,
    contacts: dict | None = None,
) -> bool:
    """
    Меняет статус отклика через actions[].url (application/x-www-form-urlencoded, стр. 114)
    и при необходимости отправляет сообщение через актуальный API чатов /common/chats/{chat_id}/messages (стр. 216-217).
    """
    token = await get_valid_user_token(db)
    if not token or not negotiation_id:
        return False

    desired_keywords = (
        ("phone_interview", "interview", "consider", "invite")
        if target_status == "invited"
        else ("discard_by_employer", "discard")
    )

    contacts = contacts or {}
    cached_actions = contacts.get("hh_actions") or {}
    chat_id = str(contacts.get("hh_chat_id") or "")

    async with httpx.AsyncClient(timeout=15.0) as client:
        action_url = ""
        for k, url in cached_actions.items():
            if any(dw in k for dw in desired_keywords):
                action_url = url
                break

        # Если список действий не закэширован, запрашиваем актуальный отклик GET /negotiations/{id} (стр. 124-126)
        if not action_url:
            neg_resp = await client.get(
                f"{HH_API_BASE}/negotiations/{negotiation_id}",
                headers=_hh_headers(token),
            )
            if neg_resp.status_code == 200:
                neg_data = neg_resp.json()
                chat_id = chat_id or str(neg_data.get("chat_id") or "")
                for act in neg_data.get("actions") or []:
                    act_id = (act.get("id") or "").lower()
                    if any(dw in act_id for dw in desired_keywords) and act.get("url"):
                        action_url = act["url"]
                        break

        # Перевод отклика с сопроводительным сообщением (application/x-www-form-urlencoded, стр. 114, 129)
        if action_url:
            put_resp = await client.put(
                action_url,
                data={"message": message} if message else {},
                headers={**_hh_headers(token), "Content-Type": "application/x-www-form-urlencoded"},
            )
            if put_resp.status_code < 300:
                return True

        # Резерв: отправка в новый API чатов POST /common/chats/{chat_id}/messages с UUID idempotency_key (стр. 216-217)
        if chat_id and message:
            chat_resp = await client.post(
                f"{HH_API_BASE}/common/chats/{chat_id}/messages",
                json={"idempotency_key": str(uuid.uuid4()), "text": message},
                headers=_hh_headers(token),
            )
            return chat_resp.status_code < 300

    return False
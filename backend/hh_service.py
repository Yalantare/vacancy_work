import os
import re
import httpx
from dotenv import load_dotenv

load_dotenv()

HH_API_BASE = "https://api.hh.ru"


def _hh_headers(with_auth: bool = False) -> dict:
    headers = {
        "User-Agent": os.getenv("HH_USER_AGENT", "HR-AI-Assistant/1.0 (hr@company.local)"),
        "Accept": "application/json",
    }
    token = os.getenv("HH_ACCESS_TOKEN", "").strip()
    if with_auth and token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def has_hh_token() -> bool:
    return bool(os.getenv("HH_ACCESS_TOKEN", "").strip())


def extract_hh_id(url_or_id: str) -> str:
    match = re.search(r"(\d{6,12})", (url_or_id or "").strip())
    return match.group(1) if match else ""


def strip_html(raw_html: str) -> str:
    text = re.sub(r"<(br|p|/p|/li|li)[^>]*>", "\n", raw_html or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


async def fetch_hh_vacancy(url_or_id: str) -> dict:
    """Публичный импорт описания вакансии с hh.ru по ссылке или ID (работает без токена)."""
    vacancy_id = extract_hh_id(url_or_id)
    if not vacancy_id:
        raise ValueError("Не удалось распознать ID вакансии hh.ru")

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(f"{HH_API_BASE}/vacancies/{vacancy_id}", headers=_hh_headers())
        resp.raise_for_status()
        data = resp.json()

    description = strip_html(data.get("description", ""))
    skills = [s.get("name", "") for s in data.get("key_skills", []) if s.get("name")]
    exp = (data.get("experience") or {}).get("name", "")
    schedule = (data.get("schedule") or {}).get("name", "")
    area = (data.get("area") or {}).get("name", "")
    employer = (data.get("employer") or {}).get("name", "")

    profile_parts = [
        p
        for p in [
            f"Опыт: {exp}" if exp else "",
            f"График: {schedule}" if schedule else "",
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


async def fetch_hh_negotiations(hh_vacancy_id: str) -> list[dict]:
    """Подгружает отклики работодателя по вакансии с hh.ru (требуется HH_ACCESS_TOKEN)."""
    if not has_hh_token():
        raise ValueError(
            "Для автоподгрузки откликов по API укажите HH_ACCESS_TOKEN работодателя в backend/.env "
            "(либо соберите отклики прямо со страницы hh.ru через браузерное расширение Vue)."
        )

    vacancy_id = extract_hh_id(hh_vacancy_id)
    if not vacancy_id:
        raise ValueError("У вакансии не указан корректный ID hh.ru")

    results = []
    async with httpx.AsyncClient(timeout=25.0) as client:
        meta_resp = await client.get(
            f"{HH_API_BASE}/negotiations",
            params={"vacancy_id": vacancy_id},
            headers=_hh_headers(with_auth=True),
        )
        meta_resp.raise_for_status()
        collections = meta_resp.json().get("collections", [])

        target_url = next(
            (c.get("url") for c in collections if c.get("id") in ("response", "unread", "consider")),
            f"{HH_API_BASE}/negotiations/response",
        )

        items_resp = await client.get(
            target_url,
            params={"vacancy_id": vacancy_id, "per_page": 20},
            headers=_hh_headers(with_auth=True),
        )
        items_resp.raise_for_status()
        items = items_resp.json().get("items", [])

        for item in items:
            resume = item.get("resume") or {}
            resume_url = resume.get("url")
            full_resume = resume
            if resume_url:
                r_resp = await client.get(resume_url, headers=_hh_headers(with_auth=True))
                if r_resp.status_code == 200:
                    full_resume = r_resp.json()

            results.append(_format_hh_resume(str(item.get("id", "")), full_resume))

    return results


async def search_hh_resumes(query_text: str, per_page: int = 10) -> list[dict]:
    """Автоматический поиск резюме по базе hh.ru под запрос/фильтры вакансии."""
    if not has_hh_token():
        raise ValueError(
            "Для поиска по базе резюме hh.ru через API требуется HH_ACCESS_TOKEN работодателя в backend/.env "
            "(без токена откройте поиск резюме на hh.ru в браузере и нажмите «Собрать список со страницы» в нашем Vue-расширении)."
        )

    results = []
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.get(
            f"{HH_API_BASE}/resumes",
            params={"text": query_text, "per_page": min(max(per_page, 1), 20)},
            headers=_hh_headers(with_auth=True),
        )
        resp.raise_for_status()
        items = resp.json().get("items", [])

        for item in items:
            resume_url = item.get("url")
            full_resume = item
            if resume_url:
                r_resp = await client.get(resume_url, headers=_hh_headers(with_auth=True))
                if r_resp.status_code == 200:
                    full_resume = r_resp.json()
            results.append(_format_hh_resume("", full_resume))

    return results


def _format_hh_resume(negotiation_id: str, r: dict) -> dict:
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

    contacts = {"hh_url": r.get("alternate_url", "")}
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

    resume_text = (
        f"ФИО: {name}\n"
        f"Желаемая должность: {r.get('title', '')}\n"
        f"Ключевые навыки: {skills}\n"
        f"Опыт работы:\n" + "\n".join(exp_lines) + "\n"
        f"О себе:\n{about}"
    ).strip()

    return {
        "hh_negotiation_id": str(negotiation_id),
        "full_name": name,
        "contacts": contacts,
        "resume_text": resume_text,
    }


async def send_hh_status(negotiation_id: str, target_status: str, message: str) -> bool:
    """Отправляет приглашение или отказ в отклик на hh.ru, проверяя доступные переходы воронки."""
    if not negotiation_id or not has_hh_token():
        return False

    desired_keywords = (
        ("interview", "phone_interview", "invite", "consider")
        if target_status == "invited"
        else ("discard", "discard_by_employer")
    )

    async with httpx.AsyncClient(timeout=15.0) as client:
        # Пробуем узнать точный URL действия из самого отклика работодателя
        action_url = ""
        neg_resp = await client.get(
            f"{HH_API_BASE}/negotiations/{negotiation_id}",
            headers=_hh_headers(with_auth=True),
        )
        if neg_resp.status_code == 200:
            for act in neg_resp.json().get("actions") or []:
                act_id = (act.get("id") or "").lower()
                if any(k in act_id for k in desired_keywords) and act.get("url"):
                    action_url = act["url"]
                    break

        if not action_url:
            fallback_col = "interview" if target_status == "invited" else "discard_by_employer"
            action_url = f"{HH_API_BASE}/negotiations/{fallback_col}/{negotiation_id}"

        resp = await client.put(
            action_url,
            data={"message": message},
            headers=_hh_headers(with_auth=True),
        )
        return resp.status_code < 300

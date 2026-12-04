import json
import os
import re
from pathlib import Path

import httpx
from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parent / ".env"
FALLBACK_AI_MODELS = ("deepseek-v4.1-flash", "deepseek-v4-flash", "gpt-5.5", "gemini-3.8-flash")


def _reload_env() -> None:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)


def _env_first(*names: str, default: str = "") -> str:
    _reload_env()
    for name in names:
        val = os.getenv(name, "").strip()
        if val:
            return val
    return default


def get_ai_base_url() -> str:
    raw = _env_first("AI_BASE_URL", "DOGAI_BASE_URL", default="https://api.openai.com/v1").rstrip("/")
    if raw.endswith("/chat/completions"):
        raw = raw[: -len("/chat/completions")].rstrip("/")
    if not raw.endswith("/v1"):
        raw = f"{raw}/v1"
    return raw


def get_ai_model() -> str:
    return _env_first("AI_MODEL", "DOGAI_MODEL", default="gpt-4o-mini") or "gpt-4o-mini"


def get_ai_key() -> str:
    key = _env_first("AI_API_KEY", "DOGAI_API_KEY")
    if not key or key == "your_ai_api_key_here":
        return ""
    return key


def is_ai_configured() -> bool:
    return bool(get_ai_key())


def _extract_json(text: str) -> dict:
    """Достает JSON-объект из ответа модели даже если он обернут в ```json ... ```."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


async def _call_llm(system_prompt: str, user_prompt: str, json_mode: bool = True) -> str:
    api_key = get_ai_key()
    base_url = get_ai_base_url()
    primary_model = get_ai_model()

    if "dogai.ru" in base_url.lower():
        models_to_try = [primary_model] + [m for m in FALLBACK_AI_MODELS if m != primary_model]
    else:
        models_to_try = [primary_model]

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    last_exc: Exception | None = None
    timeout = httpx.Timeout(20.0, connect=8.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        for model_name in models_to_try[:3]:
            payload = {
                "model": model_name,
                "temperature": 0.1,  # Низкая температура, чтобы исключить выдумывание фактов
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if json_mode:
                payload["response_format"] = {"type": "json_object"}

            try:
                resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
                if resp.status_code in (401, 402, 403):
                    resp.raise_for_status()
                if resp.status_code == 400 and json_mode:
                    # На случай если выбранная модель не поддерживает response_format
                    payload.pop("response_format", None)
                    resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
                if resp.status_code >= 500:
                    last_exc = RuntimeError(f"{model_name} HTTP {resp.status_code}: {resp.text[:200]}")
                    continue
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in (401, 402, 403):
                    raise
                last_exc = exc
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                print(f"[AI] Таймаут/сеть на модели {model_name}, пробуем резервный канал: {exc!r}")
                last_exc = exc

    if last_exc:
        raise last_exc
    raise RuntimeError("Не удалось получить ответ от ИИ-сервиса")


async def parse_raw_vacancy_text(raw_text: str, lang: str = "ru") -> dict:
    """Разбирает скопированный текст вакансии (с hh.ru, Habr Career, LinkedIn и т.д.) по полям формы."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise ValueError("Вставьте текст вакансии для разбора")

    if not is_ai_configured():
        return _fallback_parse_raw_vacancy(cleaned)

    lang_label = "русском" if lang == "ru" else "английском (English)"
    system_prompt = (
        "Ты HR-аналитик. Разложи сырой текст вакансии строго по полям формы.\n"
        "ПРАВИЛА:\n"
        "1. Используй ТОЛЬКО факты из текста. Ничего не выдумывай.\n"
        "2. НЕ добавляй оценку личных или психологических качеств.\n"
        f"3. Верни строго JSON на {lang_label} языке:\n"
        "{\n"
        '  "title": "Название должности",\n'
        '  "company_description": "Компания / о проекте",\n'
        '  "responsibilities": "Обязанности и задачи",\n'
        '  "requirements": "Требования и стек",\n'
        '  "candidate_profile": "Опыт, город, график, формат работы и жесткие фильтры"\n'
        "}"
    )

    try:
        content = await _call_llm(system_prompt, cleaned[:12000], json_mode=True)
        parsed = _extract_json(content)
        fallback = _fallback_parse_raw_vacancy(cleaned)
        return {
            "title": str(parsed.get("title") or fallback["title"]).strip(),
            "company_description": str(parsed.get("company_description") or fallback["company_description"]).strip(),
            "responsibilities": str(parsed.get("responsibilities") or fallback["responsibilities"]).strip(),
            "requirements": str(parsed.get("requirements") or fallback["requirements"]).strip(),
            "candidate_profile": str(parsed.get("candidate_profile") or fallback["candidate_profile"]).strip(),
        }
    except Exception as exc:
        print(f"[AI] Ошибка разбора текста вакансии, используем локальный парсер: {exc!r}")
        return _fallback_parse_raw_vacancy(cleaned)


async def analyze_vacancy(vacancy_data: dict, lang: str = "ru") -> dict:
    """Шаг 2 логики: выделяет ключевые тезисы и жесткие фильтры отбора по вакансии."""
    lang_label = "русском" if lang == "ru" else "английском (English)"
    raw_text = (
        f"Вакансия: {vacancy_data.get('title', '')}\n"
        f"О компании: {vacancy_data.get('company_description', '')}\n"
        f"Обязанности: {vacancy_data.get('responsibilities', '')}\n"
        f"Требования: {vacancy_data.get('requirements', '')}\n"
        f"Портрет кандидата и фильтры: {vacancy_data.get('candidate_profile', '')}"
    )

    if not is_ai_configured():
        return _fallback_vacancy_analysis(vacancy_data, lang=lang)

    system_prompt = (
        "Ты строгий HR-аналитик. Твоя задача — структурировать вводные по вакансии.\n"
        "ПРАВИЛА:\n"
        "1. Бери ТОЛЬКО факты из переданного описания. Ничего не додумывай.\n"
        "2. НЕ добавляй оценку личных или психологических качеств кандидата.\n"
        f"3. Отвечай строго в JSON на {lang_label} языке в формате:\n"
        '{"theses": ["тезис 1", "тезис 2"], "filters": ["фильтр/навык 1", "фильтр/навык 2"]}'
    )

    try:
        content = await _call_llm(system_prompt, raw_text, json_mode=True)
        parsed = _extract_json(content)
        return {
            "theses": [str(x) for x in parsed.get("theses", [])][:8],
            "filters": [str(x) for x in parsed.get("filters", [])][:12],
        }
    except Exception as exc:
        print(f"[AI] Ошибка анализа вакансии, используем резервный разбор: {exc!r}")
        return _fallback_vacancy_analysis(vacancy_data, lang=lang)


async def evaluate_resume(
    vacancy_data: dict,
    resume_text: str,
    lang: str = "ru",
    preset_name: str = "",
    preset_contacts: dict | None = None,
) -> dict:
    """Шаг 4 логики: сверяет резюме с вакансией и выдает релевантность строго по фактам."""
    lang_label = "русском" if lang == "ru" else "английском (English)"

    if not is_ai_configured():
        return _fallback_resume_evaluation(vacancy_data, resume_text, preset_name, preset_contacts, lang)

    system_prompt = (
        "Ты ИИ-ассистент рекрутера для объективного скрининга резюме.\n"
        "ЖЕСТКИЕ ПРАВИЛА:\n"
        "1. Используй ТОЛЬКО факты из текста вакансии и текста резюме. Запрещено выдумывать опыт, компании или навыки.\n"
        "2. ЗАПРЕЩЕНО оценивать личные, человеческие или психологические качества кандидата — оценивай исключительно опыт, навыки и фильтры вакансии.\n"
        "3. verdict должен быть одним из: 'fit' (score >= 70), 'maybe' (score 45..69), 'reject' (score < 45).\n"
        f"4. Поля summary, matched и missing пиши на {lang_label} языке.\n"
        "5. Верни строго JSON:\n"
        "{\n"
        '  "full_name": "Имя Фамилия из резюме (или Не указано)",\n'
        '  "contacts": {"email": "", "phone": "", "telegram": "", "whatsapp": ""},\n'
        '  "score": 0,\n'
        '  "verdict": "fit | maybe | reject",\n'
        '  "summary": "Короткая фактическая сводка релевантности (2-4 предложения)",\n'
        '  "matched": ["совпавший навык/требование"],\n'
        '  "missing": ["чего нет в резюме из требований"]\n'
        "}"
    )

    user_prompt = (
        f"=== ВАКАНСИЯ ===\n"
        f"Название: {vacancy_data.get('title')}\n"
        f"Обязанности: {vacancy_data.get('responsibilities')}\n"
        f"Требования: {vacancy_data.get('requirements')}\n"
        f"Портрет и фильтры: {vacancy_data.get('candidate_profile')}\n"
        f"Зафиксированные фильтры: {', '.join(vacancy_data.get('ai_filters') or [])}\n\n"
        f"=== РЕЗЮМЕ КАНДИДАТА ===\n{resume_text[:12000]}"
    )

    try:
        content = await _call_llm(system_prompt, user_prompt, json_mode=True)
        parsed = _extract_json(content)
        score = max(0, min(100, int(parsed.get("score", 0))))
        verdict = parsed.get("verdict", "")
        if verdict not in ("fit", "maybe", "reject"):
            verdict = "fit" if score >= 70 else ("maybe" if score >= 45 else "reject")

        merged_contacts = _extract_contacts_regex(resume_text)
        for k, v in (parsed.get("contacts") or {}).items():
            if v:
                merged_contacts[k] = str(v)
        for k, v in (preset_contacts or {}).items():
            if v:
                merged_contacts[k] = str(v)

        default_name = "Candidate" if lang == "en" else "Кандидат"
        return {
            "full_name": preset_name or parsed.get("full_name") or default_name,
            "contacts": merged_contacts,
            "score": score,
            "verdict": verdict,
            "summary": str(parsed.get("summary", "")),
            "matched": [str(x) for x in parsed.get("matched", [])],
            "missing": [str(x) for x in parsed.get("missing", [])],
        }
    except Exception as exc:
        print(f"[AI] Ошибка оценки резюме, используем резервный разбор: {exc!r}")
        return _fallback_resume_evaluation(vacancy_data, resume_text, preset_name, preset_contacts, lang)


async def generate_cover_letter(
    vacancy_data: dict,
    candidate_data: dict,
    recruiter_comment: str,
    template: str,
    lang: str = "ru",
) -> str:
    """Шаг 5 логики: формирует сопроводительное/рекомендательное письмо для ЛПР/заказчика."""
    lang_label = "русском" if lang == "ru" else "английском (English)"

    if not is_ai_configured():
        return render_template(
            template,
            name=candidate_data.get("full_name", ""),
            vacancy=vacancy_data.get("title", ""),
            summary=candidate_data.get("ai_summary", ""),
            matched=", ".join(candidate_data.get("matched_skills") or []),
            comment=recruiter_comment or ("Без дополнительных комментариев" if lang == "ru" else "No extra comments"),
        )

    system_prompt = (
        "Ты помощник HR-менеджера. Составь короткое, понятное и профессиональное сопроводительное "
        "(рекомендательное) письмо по кандидату для нанимающего менеджера (ЛПР) или заказчика.\n"
        "ПРАВИЛА:\n"
        "1. Бери информацию СТРОГО из данных вакансии, резюме и комментария рекрутера. Ничего не придумывай.\n"
        "2. НЕ оценивай личные и психологические качества кандидата.\n"
        "3. Опирайся на структуру шаблона пользователя.\n"
        f"4. Напиши готовый текст письма на {lang_label} языке без лишних вступлений."
    )

    user_prompt = (
        f"Шаблон письма:\n{template}\n\n"
        f"Вакансия: {vacancy_data.get('title')}\n"
        f"Требования вакансии: {vacancy_data.get('requirements')}\n\n"
        f"Кандидат: {candidate_data.get('full_name')} (релевантность {candidate_data.get('relevance_score')}%)\n"
        f"Сводка по резюме: {candidate_data.get('ai_summary')}\n"
        f"Совпавшие навыки: {', '.join(candidate_data.get('matched_skills') or [])}\n"
        f"Пробелы: {', '.join(candidate_data.get('missing_skills') or [])}\n"
        f"Фрагмент резюме:\n{candidate_data.get('resume_text', '')[:5000]}\n\n"
        f"Комментарий рекрутера:\n{recruiter_comment or 'Нет'}"
    )

    try:
        return (await _call_llm(system_prompt, user_prompt, json_mode=False)).strip()
    except Exception as exc:
        print(f"[AI] Ошибка генерации письма: {exc}")
        return render_template(
            template,
            name=candidate_data.get("full_name", ""),
            vacancy=vacancy_data.get("title", ""),
            summary=candidate_data.get("ai_summary", ""),
            matched=", ".join(candidate_data.get("matched_skills") or []),
            comment=recruiter_comment or "—",
        )


def render_template(template: str, **kwargs) -> str:
    """Безопасная подстановка плейсхолдеров {name}, {vacancy}, {summary}, {matched}, {comment}."""
    result = template or ""
    for key, value in kwargs.items():
        result = result.replace(f"{{{key}}}", str(value or ""))
    return result.strip()


# --- Вспомогательные функции (извлечение контактов и локальный fallback без ключа ИИ) ---


def _extract_contacts_regex(text: str) -> dict:
    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    phone_match = re.search(r"(?:\+7|8|7)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", text)
    tg_match = re.search(r"(?:t\.me/|@)([A-Za-z0-9_]{4,32})", text)
    phone = phone_match.group(0).strip() if phone_match else ""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    return {
        "email": email_match.group(0) if email_match else "",
        "phone": phone,
        "telegram": tg_match.group(1) if tg_match else "",
        "whatsapp": digits if len(digits) >= 10 else "",
    }


def _split_items(text: str) -> list[str]:
    parts = re.split(r"[\n,;•●\-]+", text or "")
    return [p.strip() for p in parts if len(p.strip()) >= 2]


def _fallback_parse_raw_vacancy(raw_text: str) -> dict:
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    title = lines[0][:120] if lines else "Вакансия"

    sections = {
        "company_description": [],
        "responsibilities": [],
        "requirements": [],
        "candidate_profile": [],
    }
    current = "company_description"

    resp_re = re.compile(
        r"^(обязанности|задачи|чем предстоит|что предстоит|что нужно делать|responsibilities|what you will do)\b",
        re.IGNORECASE,
    )
    req_re = re.compile(
        r"^(требования|мы ожидаем|ожидания|ключевые навыки|стек|навыки|requirements|qualifications|skills)\b",
        re.IGNORECASE,
    )
    prof_re = re.compile(
        r"^(условия|мы предлагаем|формат|график|опыт работы|требуемый опыт|conditions|benefits|location)\b",
        re.IGNORECASE,
    )

    for ln in lines[1:]:
        clean_hdr = ln.rstrip(":—- ").strip()
        if len(clean_hdr) <= 55 and resp_re.search(clean_hdr):
            current = "responsibilities"
            continue
        if len(clean_hdr) <= 55 and req_re.search(clean_hdr):
            current = "requirements"
            continue
        if len(clean_hdr) <= 55 and prof_re.search(clean_hdr):
            current = "candidate_profile"
            continue
        sections[current].append(ln)

    body = "\n".join(lines[1:]) if len(lines) > 1 else raw_text
    responsibilities = "\n".join(sections["responsibilities"]).strip()
    requirements = "\n".join(sections["requirements"]).strip()
    company_desc = "\n".join(sections["company_description"]).strip()
    profile = "\n".join(sections["candidate_profile"]).strip()

    if not responsibilities and not requirements:
        responsibilities = body[:1500]
        requirements = body[:600]
        company_desc = ""

    return {
        "title": title,
        "company_description": company_desc[:1000],
        "responsibilities": responsibilities or body[:1200],
        "requirements": requirements or responsibilities[:600],
        "candidate_profile": profile[:800],
    }


def _fallback_vacancy_analysis(vacancy_data: dict, lang: str = "ru") -> dict:
    theses = []
    if vacancy_data.get("title"):
        prefix = "Role" if lang == "en" else "Позиция"
        theses.append(f"{prefix}: {vacancy_data['title']}")
    for line in _split_items(vacancy_data.get("responsibilities", ""))[:4]:
        theses.append(line)
    filters = _split_items(
        f"{vacancy_data.get('requirements', '')}\n{vacancy_data.get('candidate_profile', '')}"
    )[:10]
    default_thesis = "Key responsibilities listed in description" if lang == "en" else "Ключевые задачи указаны в описании"
    return {"theses": theses or [default_thesis], "filters": filters}


def _fallback_resume_evaluation(
    vacancy_data: dict,
    resume_text: str,
    preset_name: str = "",
    preset_contacts: dict | None = None,
    lang: str = "ru",
) -> dict:
    filters = vacancy_data.get("ai_filters") or _fallback_vacancy_analysis(vacancy_data, lang=lang)["filters"]
    resume_lower = resume_text.lower()

    matched, missing = [], []
    for item in filters:
        tokens = [w for w in re.findall(r"[A-Za-zА-Яа-яЁё0-9+#.]{2,}", item.lower()) if len(w) > 2]
        if tokens and any(tok in resume_lower for tok in tokens):
            matched.append(item)
        else:
            missing.append(item)

    score = int(round((len(matched) / max(len(filters), 1)) * 100)) if filters else 60
    verdict = "fit" if score >= 70 else ("maybe" if score >= 45 else "reject")

    first_line = next((ln.strip() for ln in resume_text.splitlines() if ln.strip()), "")
    default_name = "Candidate" if lang == "en" else "Кандидат"
    guessed_name = preset_name or (first_line[:60] if len(first_line.split()) <= 4 else default_name)

    contacts = _extract_contacts_regex(resume_text)
    for k, v in (preset_contacts or {}).items():
        if v:
            contacts[k] = str(v)

    if lang == "en":
        summary = (
            f"Matched {len(matched)} of {len(filters)} vacancy filters ({score}%). "
            "Demo keyword mode active (set AI_API_KEY in backend/.env for full LLM analysis)."
        )
    else:
        summary = (
            f"Совпало критериев вакансии: {len(matched)} из {len(filters)} ({score}%). "
            "Работает демо-режим (укажите AI_API_KEY в backend/.env для полноценного ИИ-анализа)."
        )

    return {
        "full_name": guessed_name,
        "contacts": contacts,
        "score": score,
        "verdict": verdict,
        "summary": summary,
        "matched": matched,
        "missing": missing,
    }
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship
from database import Base

DEFAULT_REJECT_RU = (
    "Здравствуйте, {name}! Спасибо за отклик на вакансию «{vacancy}». "
    "Сейчас мы рассматриваем кандидатов с более близким релевантным опытом по нашим текущим задачам, "
    "поэтому пока не готовы сделать предложение. Желаем успехов в поиске!"
)

DEFAULT_INVITE_RU = (
    "Здравствуйте, {name}! Изучили ваше резюме по вакансии «{vacancy}» — ваш опыт отлично подходит. "
    "Будем рады пообщаться и рассказать подробнее о задачах. Подскажите, когда вам удобно созвониться?"
)

DEFAULT_LETTER_RU = (
    "Представляем кандидата {name} на позицию «{vacancy}».\n"
    "Ключевая релевантность: {summary}\n"
    "Совпадение по требованиям: {matched}\n"
    "Комментарий рекрутера: {comment}"
)

DEFAULT_REJECT_EN = (
    "Hello {name}! Thank you for applying for the \"{vacancy}\" position. "
    "At the moment we are moving forward with candidates whose background aligns more closely with our current requirements. "
    "We wish you all the best in your job search!"
)

DEFAULT_INVITE_EN = (
    "Hello {name}! We reviewed your resume for the \"{vacancy}\" role and your experience looks like a strong match. "
    "We would love to schedule a quick call to discuss the role. When would be a convenient time for you?"
)

DEFAULT_LETTER_EN = (
    "Candidate Presentation: {name} for \"{vacancy}\".\n"
    "Relevance Summary: {summary}\n"
    "Matched Requirements: {matched}\n"
    "Recruiter Notes: {comment}"
)


def get_default_templates(lang: str = "ru") -> dict:
    if lang == "en":
        return {
            "reject_template": DEFAULT_REJECT_EN,
            "invite_template": DEFAULT_INVITE_EN,
            "letter_template": DEFAULT_LETTER_EN,
        }
    return {
        "reject_template": DEFAULT_REJECT_RU,
        "invite_template": DEFAULT_INVITE_RU,
        "letter_template": DEFAULT_LETTER_RU,
    }


class HHAuth(Base):
    """Хранение OAuth2 токенов работодателя и бессрочного токена приложения hh.ru."""
    __tablename__ = "hh_auth"

    id = Column(Integer, primary_key=True, index=True)
    access_token = Column(Text, default="")
    refresh_token = Column(Text, default="")
    expires_at = Column(DateTime, nullable=True)
    app_token = Column(Text, default="")
    account_name = Column(String(255), default="")
    employer_id = Column(String(64), default="")
    manager_id = Column(String(64), default="")
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Vacancy(Base):
    __tablename__ = "vacancies"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    company_description = Column(Text, default="")
    responsibilities = Column(Text, default="")
    requirements = Column(Text, default="")
    candidate_profile = Column(Text, default="")

    # Зафиксированные ИИ тезисы и фильтры для отбора
    ai_theses = Column(JSON, default=list)
    ai_filters = Column(JSON, default=list)

    # Настройки интеграции с hh.ru и шаблоны
    hh_vacancy_id = Column(String(64), default="")
    auto_sync_hh = Column(Boolean, default=False)
    auto_reject = Column(Boolean, default=False)
    reject_template = Column(Text, default=DEFAULT_REJECT_RU)
    invite_template = Column(Text, default=DEFAULT_INVITE_RU)
    letter_template = Column(Text, default=DEFAULT_LETTER_RU)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    candidates = relationship(
        "Candidate",
        back_populates="vacancy",
        cascade="all, delete-orphan",
        order_by="desc(Candidate.relevance_score)",
    )


class Candidate(Base):
    __tablename__ = "candidates"

    id = Column(Integer, primary_key=True, index=True)
    vacancy_id = Column(Integer, ForeignKey("vacancies.id", ondelete="CASCADE"), nullable=False)

    full_name = Column(String(255), nullable=False)
    contacts = Column(JSON, default=dict)  # phone, email, telegram, whatsapp, hh_url, hh_chat_id
    source = Column(String(50), default="manual")  # manual | file | extension | hh
    hh_negotiation_id = Column(String(64), default="")
    resume_text = Column(Text, nullable=False)

    # Результаты ИИ-анализа релевантности
    relevance_score = Column(Integer, default=0)
    verdict = Column(String(32), default="maybe")  # fit | maybe | reject
    ai_summary = Column(Text, default="")
    matched_skills = Column(JSON, default=list)
    missing_skills = Column(JSON, default=list)

    # Коммуникация и письмо для ЛПР
    status = Column(String(32), default="new")  # new | invited | rejected
    outreach_message = Column(Text, default="")
    recruiter_comment = Column(Text, default="")
    cover_letter = Column(Text, default="")

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    vacancy = relationship("Vacancy", back_populates="candidates")

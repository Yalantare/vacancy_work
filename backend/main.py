import asyncio
import io
import os
import xml.etree.ElementTree as ET
import zipfile
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlencode

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from pypdf import PdfReader
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

import ai_service
import hh_service
from database import Base, SessionLocal, engine, ensure_postgres_db_exists, get_db
from models import Candidate, HHAuth, Vacancy, get_default_templates

ENV_PATH = Path(__file__).resolve().parent / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)

HH_AUTO_SYNC_SECONDS = int(os.getenv("HH_AUTO_SYNC_SECONDS", "120"))
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://127.0.0.1:5173").rstrip("/")


def ensure_schema_columns() -> None:
    """Безопасно добавляет новые колонки в существующую БД, если таблица была создана ранее."""
    inspector = inspect(engine)
    if "vacancies" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("vacancies")}
        if "auto_sync_hh" not in cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE vacancies ADD COLUMN auto_sync_hh BOOLEAN DEFAULT FALSE"))


async def background_hh_sync_loop() -> None:
    """Фоновый воркер: автоматически подгружает отклики с hh.ru для вакансий с auto_sync_hh=True."""
    while True:
        await asyncio.sleep(HH_AUTO_SYNC_SECONDS)
        db = SessionLocal()
        try:
            if not hh_service.get_hh_status_info(db)["hh_token_configured"]:
                continue
            vacancies = (
                db.query(Vacancy)
                .filter(Vacancy.auto_sync_hh.is_(True), Vacancy.hh_vacancy_id != "")
                .all()
            )
            for vacancy in vacancies:
                try:
                    await _sync_vacancy_from_hh(db, vacancy, lang="ru")
                except Exception as exc:
                    print(f"[AutoSync HH] Вакансия #{vacancy.id}: {exc}")
        finally:
            db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_postgres_db_exists()
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns()
    sync_task = asyncio.create_task(background_hh_sync_loop())
    try:
        yield
    finally:
        sync_task.cancel()
        with suppress(asyncio.CancelledError):
            await sync_task


app = FastAPI(title="HR AI API", version="1.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Извлечение текста резюме из PDF / DOCX / TXT ---


def extract_text_from_docx(raw_bytes: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs = []
    for elem in root.iter():
        if elem.tag.endswith("}p"):
            runs = [t.text for t in elem.iter() if t.tag.endswith("}t") and t.text]
            line = "".join(runs).strip()
            if line:
                paragraphs.append(line)
    return "\n".join(paragraphs)


def extract_resume_text_from_file(filename: str, raw_bytes: bytes) -> str:
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    if lower.endswith(".docx"):
        return extract_text_from_docx(raw_bytes).strip()
    return raw_bytes.decode("utf-8", errors="ignore").strip()


# --- Pydantic-схемы ---


class VacancyCreate(BaseModel):
    title: str
    company_description: str = ""
    responsibilities: str = ""
    requirements: str = ""
    candidate_profile: str = ""
    hh_vacancy_id: str = ""
    auto_sync_hh: bool = False
    auto_reject: bool = False
    lang: str = "ru"


class VacancyUpdate(BaseModel):
    title: str | None = None
    company_description: str | None = None
    responsibilities: str | None = None
    requirements: str | None = None
    candidate_profile: str | None = None
    ai_theses: list[str] | None = None
    ai_filters: list[str] | None = None
    hh_vacancy_id: str | None = None
    auto_sync_hh: bool | None = None
    auto_reject: bool | None = None
    reject_template: str | None = None
    invite_template: str | None = None
    letter_template: str | None = None


class CandidateCreate(BaseModel):
    resume_text: str
    full_name: str = ""
    contacts: dict = Field(default_factory=dict)
    source: str = "manual"
    hh_negotiation_id: str = ""
    lang: str = "ru"


class CandidateBatchCreate(BaseModel):
    items: list[CandidateCreate]
    lang: str = "ru"


class CandidateUpdate(BaseModel):
    full_name: str | None = None
    contacts: dict | None = None
    status: str | None = None
    outreach_message: str | None = None
    recruiter_comment: str | None = None
    cover_letter: str | None = None
    send_to_hh: bool = False


class CoverLetterRequest(BaseModel):
    recruiter_comment: str = ""
    template: str = ""
    lang: str = "ru"


class HHImportRequest(BaseModel):
    url_or_id: str


class VacancyParseTextRequest(BaseModel):
    raw_text: str
    lang: str = "ru"


# --- Сериализация ---


def serialize_candidate(c: Candidate) -> dict:
    return {
        "id": c.id,
        "vacancy_id": c.vacancy_id,
        "full_name": c.full_name,
        "contacts": c.contacts or {},
        "source": c.source,
        "hh_negotiation_id": c.hh_negotiation_id,
        "resume_text": c.resume_text,
        "relevance_score": c.relevance_score,
        "verdict": c.verdict,
        "ai_summary": c.ai_summary,
        "matched_skills": c.matched_skills or [],
        "missing_skills": c.missing_skills or [],
        "status": c.status,
        "outreach_message": c.outreach_message,
        "recruiter_comment": c.recruiter_comment,
        "cover_letter": c.cover_letter,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def serialize_vacancy(v: Vacancy, include_candidates: bool = False) -> dict:
    data = {
        "id": v.id,
        "title": v.title,
        "company_description": v.company_description,
        "responsibilities": v.responsibilities,
        "requirements": v.requirements,
        "candidate_profile": v.candidate_profile,
        "ai_theses": v.ai_theses or [],
        "ai_filters": v.ai_filters or [],
        "hh_vacancy_id": v.hh_vacancy_id,
        "auto_sync_hh": bool(v.auto_sync_hh),
        "auto_reject": bool(v.auto_reject),
        "reject_template": v.reject_template,
        "invite_template": v.invite_template,
        "letter_template": v.letter_template,
        "candidates_count": len(v.candidates),
        "created_at": v.created_at.isoformat() if v.created_at else None,
    }
    if include_candidates:
        data["candidates"] = [serialize_candidate(c) for c in v.candidates]
    return data


def vacancy_to_ai_dict(v: Vacancy) -> dict:
    return {
        "title": v.title,
        "company_description": v.company_description,
        "responsibilities": v.responsibilities,
        "requirements": v.requirements,
        "candidate_profile": v.candidate_profile,
        "ai_filters": v.ai_filters or [],
    }


async def process_and_save_candidate(
    db: Session,
    vacancy: Vacancy,
    resume_text: str,
    full_name: str = "",
    contacts: dict | None = None,
    source: str = "manual",
    hh_negotiation_id: str = "",
    lang: str = "ru",
) -> Candidate:
    eval_res = await ai_service.evaluate_resume(
        vacancy_to_ai_dict(vacancy),
        resume_text=resume_text,
        lang=lang,
        preset_name=full_name,
        preset_contacts=contacts,
    )

    verdict = eval_res["verdict"]
    chosen_template = vacancy.reject_template if verdict == "reject" else vacancy.invite_template
    outreach = ai_service.render_template(
        chosen_template,
        name=eval_res["full_name"],
        vacancy=vacancy.title,
        summary=eval_res["summary"],
        matched=", ".join(eval_res["matched"]),
    )

    status = "new"
    if verdict == "reject" and vacancy.auto_reject:
        status = "rejected"
        if hh_negotiation_id:
            await hh_service.send_hh_status(db, hh_negotiation_id, "rejected", outreach, eval_res["contacts"])

    candidate = Candidate(
        vacancy_id=vacancy.id,
        full_name=eval_res["full_name"],
        contacts=eval_res["contacts"],
        source=source,
        hh_negotiation_id=hh_negotiation_id,
        resume_text=resume_text,
        relevance_score=eval_res["score"],
        verdict=verdict,
        ai_summary=eval_res["summary"],
        matched_skills=eval_res["matched"],
        missing_skills=eval_res["missing"],
        status=status,
        outreach_message=outreach,
    )
    db.add(candidate)
    db.commit()
    db.refresh(candidate)
    return candidate


async def _sync_vacancy_from_hh(db: Session, vacancy: Vacancy, lang: str = "ru") -> list[dict]:
    items = await hh_service.fetch_hh_negotiations(db, vacancy.hh_vacancy_id)
    existing_ids = {c.hh_negotiation_id for c in vacancy.candidates if c.hh_negotiation_id}
    added = []
    for item in items:
        if item["hh_negotiation_id"] and item["hh_negotiation_id"] in existing_ids:
            continue
        cand = await process_and_save_candidate(
            db=db,
            vacancy=vacancy,
            resume_text=item["resume_text"],
            full_name=item["full_name"],
            contacts=item["contacts"],
            source="hh",
            hh_negotiation_id=item["hh_negotiation_id"],
            lang=lang,
        )
        added.append(serialize_candidate(cand))
    return added


# --- Эндпоинты API ---


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    return {
        "status": "ok",
        "ai_configured": ai_service.is_ai_configured(),
        "ai_model": ai_service.get_ai_model(),
        **hh_service.get_hh_status_info(db),
        "default_templates": {
            "ru": get_default_templates("ru"),
            "en": get_default_templates("en"),
        },
    }


@app.get("/api/hh/oauth/url")
def get_hh_oauth_url():
    try:
        return {"url": hh_service.build_oauth_authorize_url()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/hh/oauth/callback")
async def hh_oauth_callback(code: str = "", error: str = "", db: Session = Depends(get_db)):
    target = os.getenv("FRONTEND_URL", FRONTEND_URL).rstrip("/")
    if error or not code:
        qs = urlencode({"hh_error": error or "no_code"})
        return RedirectResponse(f"{target}/?{qs}")
    try:
        await hh_service.exchange_code_for_token(db, code)
        return RedirectResponse(f"{target}/?hh_connected=1")
    except Exception as exc:
        qs = urlencode({"hh_error": str(exc)})
        return RedirectResponse(f"{target}/?{qs}")


@app.post("/api/hh/oauth/logout")
def hh_oauth_logout(db: Session = Depends(get_db)):
    hh_service.clear_hh_auth(db)
    return hh_service.get_hh_status_info(db)


@app.post("/api/hh/import-vacancy")
async def import_hh_vacancy(payload: HHImportRequest, db: Session = Depends(get_db)):
    try:
        return await hh_service.fetch_hh_vacancy(db, payload.url_or_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/vacancies/parse-text")
async def parse_vacancy_from_text(payload: VacancyParseTextRequest):
    try:
        return await ai_service.parse_raw_vacancy_text(payload.raw_text, lang=payload.lang)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/vacancies")
def list_vacancies(db: Session = Depends(get_db)):
    vacancies = db.query(Vacancy).order_by(Vacancy.id.desc()).all()
    return [serialize_vacancy(v, include_candidates=False) for v in vacancies]


@app.post("/api/vacancies")
async def create_vacancy(payload: VacancyCreate, db: Session = Depends(get_db)):
    analysis = await ai_service.analyze_vacancy(payload.model_dump(), lang=payload.lang)
    tpls = get_default_templates(payload.lang)
    vacancy = Vacancy(
        title=payload.title,
        company_description=payload.company_description,
        responsibilities=payload.responsibilities,
        requirements=payload.requirements,
        candidate_profile=payload.candidate_profile,
        hh_vacancy_id=hh_service.extract_hh_id(payload.hh_vacancy_id),
        auto_sync_hh=payload.auto_sync_hh,
        auto_reject=payload.auto_reject,
        ai_theses=analysis["theses"],
        ai_filters=analysis["filters"],
        reject_template=tpls["reject_template"],
        invite_template=tpls["invite_template"],
        letter_template=tpls["letter_template"],
    )
    db.add(vacancy)
    db.commit()
    db.refresh(vacancy)
    return serialize_vacancy(vacancy, include_candidates=True)


@app.get("/api/vacancies/{vacancy_id}")
def get_vacancy(vacancy_id: int, db: Session = Depends(get_db)):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    return serialize_vacancy(vacancy, include_candidates=True)


@app.put("/api/vacancies/{vacancy_id}")
def update_vacancy(vacancy_id: int, payload: VacancyUpdate, db: Session = Depends(get_db)):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field == "hh_vacancy_id" and value:
            value = hh_service.extract_hh_id(value) or value
        setattr(vacancy, field, value)
    db.commit()
    db.refresh(vacancy)
    return serialize_vacancy(vacancy, include_candidates=True)


@app.post("/api/vacancies/{vacancy_id}/reset-templates")
def reset_vacancy_templates(vacancy_id: int, lang: str = "ru", db: Session = Depends(get_db)):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    tpls = get_default_templates(lang)
    vacancy.reject_template = tpls["reject_template"]
    vacancy.invite_template = tpls["invite_template"]
    vacancy.letter_template = tpls["letter_template"]
    db.commit()
    db.refresh(vacancy)
    return serialize_vacancy(vacancy, include_candidates=True)


@app.post("/api/vacancies/{vacancy_id}/reanalyze")
async def reanalyze_vacancy(vacancy_id: int, lang: str = "ru", db: Session = Depends(get_db)):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    analysis = await ai_service.analyze_vacancy(vacancy_to_ai_dict(vacancy), lang=lang)
    vacancy.ai_theses = analysis["theses"]
    vacancy.ai_filters = analysis["filters"]
    db.commit()
    db.refresh(vacancy)
    return serialize_vacancy(vacancy, include_candidates=True)


@app.delete("/api/vacancies/{vacancy_id}")
def delete_vacancy(vacancy_id: int, db: Session = Depends(get_db)):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    db.delete(vacancy)
    db.commit()
    return {"ok": True}


@app.post("/api/vacancies/{vacancy_id}/candidates")
async def add_candidate(vacancy_id: int, payload: CandidateCreate, db: Session = Depends(get_db)):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    if not payload.resume_text.strip():
        raise HTTPException(status_code=400, detail="Текст резюме пуст")

    candidate = await process_and_save_candidate(
        db=db,
        vacancy=vacancy,
        resume_text=payload.resume_text,
        full_name=payload.full_name,
        contacts=payload.contacts,
        source=payload.source,
        hh_negotiation_id=payload.hh_negotiation_id,
        lang=payload.lang,
    )
    return serialize_candidate(candidate)


@app.post("/api/vacancies/{vacancy_id}/candidates-batch")
async def add_candidates_batch(
    vacancy_id: int,
    payload: CandidateBatchCreate,
    db: Session = Depends(get_db),
):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")

    added = []
    for item in payload.items[:25]:
        if not item.resume_text.strip():
            continue
        cand = await process_and_save_candidate(
            db=db,
            vacancy=vacancy,
            resume_text=item.resume_text,
            full_name=item.full_name,
            contacts=item.contacts,
            source=item.source or "extension_list",
            lang=payload.lang,
        )
        added.append(serialize_candidate(cand))
    return {"added_count": len(added), "candidates": added}


@app.post("/api/vacancies/{vacancy_id}/upload-resumes")
async def upload_resume_files(
    vacancy_id: int,
    files: list[UploadFile] = File(...),
    lang: str = Form("ru"),
    db: Session = Depends(get_db),
):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")

    added = []
    for file in files:
        raw_bytes = await file.read()
        try:
            resume_text = extract_resume_text_from_file(file.filename or "", raw_bytes)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Ошибка чтения файла {file.filename}: {exc}",
            ) from exc

        if not resume_text:
            continue

        cand = await process_and_save_candidate(
            db=db,
            vacancy=vacancy,
            resume_text=resume_text,
            source="file",
            lang=lang,
        )
        added.append(serialize_candidate(cand))

    if not added:
        raise HTTPException(status_code=400, detail="Не удалось извлечь текст ни из одного файла резюме")
    return {"added_count": len(added), "candidates": added}


@app.post("/api/vacancies/{vacancy_id}/sync-hh")
async def sync_hh_responses(vacancy_id: int, lang: str = "ru", db: Session = Depends(get_db)):
    vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if not vacancy:
        raise HTTPException(status_code=404, detail="Вакансия не найдена")
    try:
        added = await _sync_vacancy_from_hh(db, vacancy, lang=lang)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"added_count": len(added), "candidates": added}


@app.put("/api/candidates/{candidate_id}")
async def update_candidate(candidate_id: int, payload: CandidateUpdate, db: Session = Depends(get_db)):
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Кандидат не найден")

    data = payload.model_dump(exclude_unset=True)
    send_to_hh = data.pop("send_to_hh", False)

    for field, value in data.items():
        setattr(candidate, field, value)

    hh_sent = False
    if send_to_hh and candidate.hh_negotiation_id and candidate.status in ("invited", "rejected"):
        hh_sent = await hh_service.send_hh_status(
            db,
            candidate.hh_negotiation_id,
            candidate.status,
            candidate.outreach_message,
            candidate.contacts or {},
        )

    db.commit()
    db.refresh(candidate)
    res = serialize_candidate(candidate)
    res["hh_sent"] = hh_sent
    return res


@app.post("/api/candidates/{candidate_id}/cover-letter")
async def create_cover_letter(
    candidate_id: int,
    payload: CoverLetterRequest,
    db: Session = Depends(get_db),
):
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Кандидат не найден")

    vacancy = candidate.vacancy
    if payload.recruiter_comment is not None:
        candidate.recruiter_comment = payload.recruiter_comment

    chosen_template = payload.template.strip() or vacancy.letter_template
    letter = await ai_service.generate_cover_letter(
        vacancy_data=vacancy_to_ai_dict(vacancy),
        candidate_data=serialize_candidate(candidate),
        recruiter_comment=candidate.recruiter_comment,
        template=chosen_template,
        lang=payload.lang,
    )
    candidate.cover_letter = letter
    db.commit()
    db.refresh(candidate)
    return serialize_candidate(candidate)


@app.delete("/api/candidates/{candidate_id}")
def delete_candidate(candidate_id: int, db: Session = Depends(get_db)):
    candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if not candidate:
        raise HTTPException(status_code=404, detail="Кандидат не найден")
    db.delete(candidate)
    db.commit()
    return {"ok": True}
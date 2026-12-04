import os
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

ENV_PATH = Path(__file__).resolve().parent / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)
else:
    load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/hrai",
)


def ensure_postgres_db_exists() -> None:
    """Автоматически создает БД в PostgreSQL при первом запуске, если её ещё нет."""
    if not DATABASE_URL.startswith("postgresql"):
        return
    try:
        parsed = urlparse(DATABASE_URL.replace("postgresql+psycopg://", "postgresql://"))
        db_name = (parsed.path or "/hrai").lstrip("/")
        admin_dsn = (
            f"postgresql://{parsed.username}:{parsed.password}"
            f"@{parsed.hostname}:{parsed.port or 5432}/postgres"
        )
        with psycopg.connect(admin_dsn, autocommit=True, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
                if not cur.fetchone():
                    cur.execute(f'CREATE DATABASE "{db_name}"')
    except Exception as exc:
        print(f"[DB] Пропуск авто-создания базы ({exc}). Проверьте DATABASE_URL в .env.")


engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
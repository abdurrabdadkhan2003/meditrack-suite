import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

API_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PG_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/meditrack_dev",
)
LOCAL_SQLITE_URL = f"sqlite:///{os.path.join(API_DIR, 'meditrack_local.db')}"


def _init_engine():
    """Creates SQLAlchemy engine for PostgreSQL or falls back to local SQLite if offline."""
    if DEFAULT_PG_URL.startswith("sqlite"):
        eng = create_engine(DEFAULT_PG_URL, connect_args={"check_same_thread": False})
        return eng, "SQLite Local Dev"

    try:
        pg_engine = create_engine(DEFAULT_PG_URL, connect_args={"connect_timeout": 2})
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return pg_engine, "PostgreSQL 15"
    except Exception:
        sqlite_engine = create_engine(LOCAL_SQLITE_URL, connect_args={"check_same_thread": False})
        return sqlite_engine, "SQLite Local Fallback"


engine, DB_ENGINE_LABEL = _init_engine()
SQLALCHEMY_DATABASE_URL = str(engine.url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """Yields a SQLAlchemy database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

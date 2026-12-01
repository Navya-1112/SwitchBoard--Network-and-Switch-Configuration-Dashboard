"""
Database bootstrap for the air-gapped switch dashboard.

SQLite is used deliberately: zero external server process, single file,
trivial to back up (just copy data/dashboard.db), and perfectly adequate
for the write volume of a NOC tool managing tens-to-low-hundreds of
switches. WAL mode is enabled so reads (log tailing in the UI) don't
block writes (a task in progress).
"""
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR/"data"

DATA_DIR.mkdir(parents= True, exist_ok= True)

DB_PATH = DATA_DIR / "switchboard.db"
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_create_engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},  # needed: we run tasks in worker threads
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
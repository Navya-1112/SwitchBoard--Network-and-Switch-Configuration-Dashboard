import sys
from pathlib import Path

BASE_DIR= Path(__file__).resolve().parent
sys.path.append(str(BASE_DIR))

from app.database import engine, Base
from app import models

def init_db():
    print("Creating database tables...")
    Base.metadata.create_all(bind= engine)
    print("Database initialized successfully...")

if __name__ == "__main__":
    init_db()
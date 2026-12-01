import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
#from fastapi.responses import FileResponse

from app.routers import devices, tasks, backups, templates

app = FastAPI(title="HP Switch Dashboard")

# Define cross-platform paths using pathlib
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BACKUP_DIR = DATA_DIR / "backups"
LOG_DIR = DATA_DIR / "logs"
FRONTEND_DIR = BASE_DIR.parent / "frontend"

# ✅ Auto-create data, backup, and log directories on startup
for folder in [DATA_DIR, BACKUP_DIR, LOG_DIR]:
    folder.mkdir(parents=True, exist_ok=True)

# Include API routers
app.include_router(devices.router)
app.include_router(tasks.router)
app.include_router(backups.router)
app.include_router(templates.router)

# ✅ Mount static frontend files for offline web serving
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html= True), name="frontend")
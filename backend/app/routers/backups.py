from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..database import get_db
from .. import models, schemas
from ..netmiko_engine import pull_running_config, config_hash
from ..template_engine import render_template, TemplateRenderError
from ..diff_engine import side_by_side_diff, diff_summary_counts, unified_diff_text
from .devices import _to_conn
from .tasks import _take_backup

router = APIRouter(prefix="/api/backups", tags=["backups"])


@router.get("/device/{device_id}", response_model=list[schemas.BackupOut])
def list_backups_for_device(device_id: int, db: Session = Depends(get_db)):
    return (
        db.query(models.ConfigBackup)
        .filter_by(device_id=device_id)
        .order_by(models.ConfigBackup.taken_at.desc())
        .all()
    )


@router.post("/device/{device_id}/capture", response_model=schemas.BackupOut, status_code=201)
def capture_backup_now(device_id: int, db: Session = Depends(get_db)):
    device = db.get(models.Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    backup = _take_backup(db, device, trigger="manual")
    if backup is None:
        raise HTTPException(502, "Could not reach device to pull running-config")
    return backup


@router.get("/{backup_id}/raw", response_class=PlainTextResponse)
def get_backup_raw(backup_id: int, db: Session = Depends(get_db)):
    backup = db.get(models.ConfigBackup, backup_id)
    if not backup:
        raise HTTPException(404, "Backup not found")
    return Path(backup.file_path).read_text(encoding="utf-8")


@router.post("/diff")
def diff_config(payload: schemas.DiffRequest, db: Session = Depends(get_db)):
    """Compare a device's current running-config (pulled live) against either:
      - a stored backup (baseline_backup_id), or
      - a rendered baseline template (against_template_id + template_variables), or
      - its own most recent backup, if neither is specified.
    """
    device = db.get(models.Device, payload.device_id)
    if not device:
        raise HTTPException(404, "Device not found")

    conn = _to_conn(device)
    live = pull_running_config(conn)
    if not live.success:
        raise HTTPException(502, f"Could not pull live running-config: {live.error}")

    if payload.against_template_id:
        template = db.get(models.ConfigTemplate, payload.against_template_id)
        if not template:
            raise HTTPException(404, "Baseline template not found")
        try:
            baseline_text = render_template(template.body, payload.template_variables)
        except TemplateRenderError as exc:
            raise HTTPException(422, str(exc))
        baseline_label = f"template:{template.name}"
    else:
        backup = None
        if payload.baseline_backup_id:
            backup = db.get(models.ConfigBackup, payload.baseline_backup_id)
        else:
            backup = (
                db.query(models.ConfigBackup)
                .filter_by(device_id=device.id)
                .order_by(models.ConfigBackup.taken_at.desc())
                .first()
            )
        if not backup:
            raise HTTPException(404, "No baseline backup available for this device — capture one first")
        baseline_text = Path(backup.file_path).read_text(encoding="utf-8")
        baseline_label = f"backup:{backup.taken_at.isoformat()}"

    rows = side_by_side_diff(baseline_text, live.output)
    return {
        "device_id": device.id,
        "baseline_label": baseline_label,
        "current_hash": config_hash(live.output),
        "identical": live.output.strip() == baseline_text.strip(),
        "summary": diff_summary_counts(rows),
        "unified_diff": unified_diff_text(baseline_text, live.output, baseline_label, "live"),
        "rows": [r.__dict__ for r in rows],
    }

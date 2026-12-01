import datetime as dt
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db, DATA_DIR
from .. import models, schemas, crypto
from ..template_engine import render_to_command_list, TemplateRenderError
from ..netmiko_engine import DeviceConn, batch_push, pull_running_config, config_hash
from .devices import _to_conn

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

BACKUPS_DIR = DATA_DIR / "backups"


def _take_backup(db: Session, device: models.Device, trigger: str) -> models.ConfigBackup | None:
    conn = _to_conn(device)
    result = pull_running_config(conn)
    if not result.success:
        return None  # backup failure shouldn't silently block the caller from knowing; caller checks None
    filename = f"{device.id}_{dt.datetime.utcnow().strftime('%Y%m%dT%H%M%S')}.cfg"
    path = BACKUPS_DIR / filename
    path.write_text(result.output, encoding="utf-8")
    backup = models.ConfigBackup(
        device_id=device.id,
        trigger=trigger,
        file_path=str(path),
        running_config_hash=config_hash(result.output),
    )
    db.add(backup)
    db.commit()
    db.refresh(backup)
    return backup


@router.post("/push", response_model=schemas.TaskOut, status_code=201)
def push_task(payload: schemas.PushRequest, db: Session = Depends(get_db)):
    devices = db.query(models.Device).filter(models.Device.id.in_(payload.device_ids)).all()
    if not devices:
        raise HTTPException(404, "No matching devices found")
    if len(devices) != len(set(payload.device_ids)):
        raise HTTPException(404, "One or more device_ids do not exist")

    # --- Resolve config lines: either a template render or raw ad-hoc lines ---
    template = None
    if payload.template_id:
        template = db.get(models.ConfigTemplate, payload.template_id)
        if not template:
            raise HTTPException(404, "Template not found")
        try:
            command_lines = render_to_command_list(template.body, payload.variables)
        except TemplateRenderError as exc:
            raise HTTPException(422, str(exc))
    elif payload.raw_config:
        command_lines = [ln.strip() for ln in payload.raw_config.splitlines() if ln.strip()]
    else:
        raise HTTPException(422, "Provide either template_id+variables or raw_config")

    rendered_preview = "\n".join(command_lines)

    task = models.Task(
        label=payload.label,
        template_id=template.id if template else None,
        rendered_preview=rendered_preview,
        mode=payload.mode,
        dry_run=payload.dry_run,
        status=models.TaskStatus.running,
        started_at=dt.datetime.utcnow(),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # Pre-create per-device result rows so the UI can show "pending" immediately
    device_by_id = {d.id: d for d in devices}
    result_rows = {}
    for device in devices:
        row = models.TaskDeviceResult(task_id=task.id, device_id=device.id, status="pending")
        db.add(row)
        result_rows[device.id] = row
    db.commit()

    if payload.dry_run:
        # Dry run = render + validate only, never touches the switch.
        for device in devices:
            row = result_rows[device.id]
            row.status = "success"
            row.output = f"[DRY RUN] Would push {len(command_lines)} command(s):\n{rendered_preview}"
            row.started_at = row.finished_at = dt.datetime.utcnow()
        task.status = models.TaskStatus.completed
        task.finished_at = dt.datetime.utcnow()
        db.commit()
        db.refresh(task)
        return task

    any_failed = False
    for device in devices:
        row = result_rows[device.id]
        if payload.take_backup_first:
            backup = _take_backup(db, device, trigger="pre-change")
            if backup is None:
                row.status = "failed"
                row.error = "Pre-change backup failed — push aborted for this device as a safety measure."
                row.finished_at = dt.datetime.utcnow()
                any_failed = True
                db.commit()
                continue
            row.backup_id = backup.id
            db.commit()

    conns = [_to_conn(d) for d in devices if result_rows[d.id].status == "pending"]

    def on_result(res):
        row = result_rows[res.device_id]
        row.status = "success" if res.success else "failed"
        row.output = res.output
        row.error = res.error
        row.started_at = res.started_at
        row.finished_at = res.finished_at
        db.commit()

    if conns:
        batch_push(conns, command_lines, mode=payload.mode, on_result=on_result)

    any_failed = any_failed or any(r.status == "failed" for r in result_rows.values())
    task.status = models.TaskStatus.completed_with_errors if any_failed else models.TaskStatus.completed
    task.finished_at = dt.datetime.utcnow()
    db.add(models.AuditLog(
        actor=task.created_by, action="task.push", target=task.label,
        detail=f"devices={payload.device_ids} mode={payload.mode} dry_run={payload.dry_run}",
    ))
    db.commit()
    db.refresh(task)
    return task


@router.get("", response_model=list[schemas.TaskOut])
def list_tasks(db: Session = Depends(get_db)):
    return db.query(models.Task).order_by(models.Task.created_at.desc()).limit(100).all()


@router.get("/{task_id}", response_model=schemas.TaskOut)
def get_task(task_id: int, db: Session = Depends(get_db)):
    task = db.get(models.Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return task


@router.post("/{task_id}/rollback/{device_id}")
def rollback_device(task_id: int, device_id: int, db: Session = Depends(get_db)):
    """Re-push the pre-change backup captured for this device/task as a
    full config restore. HP/Aruba switches don't have a one-shot 'rollback'
    verb the way some vendors do, so this replays the saved config text as
    a config-mode command set — review the diff first (GET /api/backups/diff)
    before trusting this blindly on a core box."""
    row = (
        db.query(models.TaskDeviceResult)
        .filter_by(task_id=task_id, device_id=device_id)
        .first()
    )
    if not row or not row.backup_id:
        raise HTTPException(404, "No backup recorded for this task/device — cannot roll back")
    backup = db.get(models.ConfigBackup, row.backup_id)
    device = db.get(models.Device, device_id)
    if not backup or not device:
        raise HTTPException(404, "Backup or device no longer exists")

    config_text = Path(backup.file_path).read_text(encoding="utf-8")
    command_lines = [ln for ln in config_text.splitlines() if ln.strip()]
    conn = _to_conn(device)
    results = batch_push([conn], command_lines, mode="sequential")
    result = results[0]

    db.add(models.AuditLog(
        action="task.rollback", target=device.name,
        detail=f"restored backup_id={backup.id} success={result.success}",
    ))
    db.commit()
    if not result.success:
        raise HTTPException(500, f"Rollback failed: {result.error}")
    return {"restored_backup_id": backup.id, "output": result.output}

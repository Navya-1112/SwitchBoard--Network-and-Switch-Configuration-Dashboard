import datetime as dt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from ..database import get_db
from .. import models, schemas, crypto
from ..netmiko_engine import DeviceConn, check_devices_status

router = APIRouter(prefix="/api/devices", tags=["devices"])


def _to_conn(device: models.Device) -> DeviceConn:
    return DeviceConn(
        id=device.id,
        name=device.name,
        ip_address=device.ip_address,
        platform=device.platform.value if hasattr(device.platform, "value") else device.platform,
        ssh_port=device.ssh_port,
        username=device.username,
        password=crypto.decrypt(device.password_encrypted),
        enable_secret=crypto.decrypt(device.enable_secret_encrypted) if device.enable_secret_encrypted else None,
    )


@router.get("", response_model=list[schemas.DeviceOut])
def list_devices(db: Session = Depends(get_db)):
    return db.query(models.Device).order_by(models.Device.name).all()


@router.post("", response_model=schemas.DeviceOut, status_code=201)
def create_device(payload: schemas.DeviceCreate, db: Session = Depends(get_db)):
    device = models.Device(
        name=payload.name,
        ip_address=payload.ip_address,
        platform=payload.platform,
        model=payload.model,
        firmware_version=payload.firmware_version,
        ssh_port=payload.ssh_port,
        username=payload.username,
        password_encrypted=crypto.encrypt(payload.password),
        enable_secret_encrypted=crypto.encrypt(payload.enable_secret) if payload.enable_secret else None,
        site=payload.site,
        role=payload.role,
        notes=payload.notes,
    )
    db.add(device)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A device with that name or IP address already exists")
    db.refresh(device)
    db.add(models.AuditLog(action="device.create", target=device.name, detail=f"ip={device.ip_address}"))
    db.commit()
    return device


@router.patch("/{device_id}", response_model=schemas.DeviceOut)
def update_device(device_id: int, payload: schemas.DeviceUpdate, db: Session = Depends(get_db)):
    device = db.get(models.Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    data = payload.model_dump(exclude_unset=True)
    if "password" in data:
        device.password_encrypted = crypto.encrypt(data.pop("password"))
    if "enable_secret" in data:
        device.enable_secret_encrypted = crypto.encrypt(data.pop("enable_secret"))
    for field, value in data.items():
        setattr(device, field, value)
    device.updated_at = dt.datetime.utcnow()
    db.commit()
    db.refresh(device)
    return device


@router.delete("/{device_id}", status_code=204)
def delete_device(device_id: int, db: Session = Depends(get_db)):
    device = db.get(models.Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    db.add(models.AuditLog(action="device.delete", target=device.name))
    db.delete(device)
    db.commit()
    return None


@router.post("/refresh-status")
def refresh_status(db: Session = Depends(get_db)):
    """Ping + SSH-probe every device and update their status column.
    Wire this to a periodic background job (see main.py) or a manual
    'Refresh' button in the UI."""
    devices = db.query(models.Device).all()
    conns = [_to_conn(d) for d in devices]
    statuses = check_devices_status(conns)
    now = dt.datetime.utcnow()
    for device in devices:
        new_status = statuses.get(device.id, "unreachable")
        device.status = new_status
        if new_status == "online":
            device.last_seen = now
    db.commit()
    return {"checked": len(devices), "statuses": statuses}


@router.get("/{device_id}", response_model=schemas.DeviceOut)
def get_device(device_id: int, db: Session = Depends(get_db)):
    device = db.get(models.Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    return device

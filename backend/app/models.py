"""
ORM models. Schema in plain SQL lives in docs/schema.sql for reference /
manual inspection — this file is the source of truth Alembic-free (init_db.py
just calls Base.metadata.create_all, which is fine for a single-tenant,
air-gapped tool; add Alembic later only if you need real migrations).
"""
import enum
import datetime as dt
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, Enum, Boolean, JSON
)
from sqlalchemy.orm import relationship
from .database import Base


def utcnow():
    return dt.datetime.utcnow()


class DeviceStatus(str, enum.Enum):
    unknown = "unknown"
    online = "online"
    offline = "offline"
    unreachable = "unreachable"   # ping ok, SSH failed (bad creds, ACL, etc.)


class DevicePlatform(str, enum.Enum):
    aruba_os_s = "aruba_os_s"     # HP/Aruba OS-S (ProCurve descendant), Netmiko: hp_procurve
    aruba_os_cx = "aruba_os_cx"   # Aruba OS-CX, Netmiko: aruba_osswitch / aruba_aoscx (see engine)


class TaskStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    completed_with_errors = "completed_with_errors"
    failed = "failed"


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False, unique=True)
    ip_address = Column(String(64), nullable=False, unique=True)
    platform = Column(Enum(DevicePlatform), nullable=False, default=DevicePlatform.aruba_os_s)
    model = Column(String(64))
    firmware_version = Column(String(64))
    ssh_port = Column(Integer, default=22)
    username = Column(String(128), nullable=False)
    password_encrypted = Column(String(512), nullable=False)
    enable_secret_encrypted = Column(String(512), nullable=True)
    site = Column(String(128), nullable=True)          # e.g. "Bldg-A Core", free text grouping
    role = Column(String(64), nullable=True)            # e.g. "core", "distribution"
    status = Column(Enum(DeviceStatus), default=DeviceStatus.unknown)
    last_seen = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    backups = relationship("ConfigBackup", back_populates="device", cascade="all, delete-orphan")
    task_results = relationship("TaskDeviceResult", back_populates="device", cascade="all, delete-orphan")


class ConfigTemplate(Base):
    __tablename__ = "config_templates"

    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False, unique=True)
    category = Column(String(64), nullable=False)  # vlan, svi, ospf, trunk, acl, custom
    description = Column(Text, nullable=True)
    platform = Column(Enum(DevicePlatform), nullable=False, default=DevicePlatform.aruba_os_s)
    # Jinja2 source. Rendered against a JSON param dict supplied at push time.
    body = Column(Text, nullable=False)
    # JSON schema-ish description of expected variables, used to auto-build the UI form.
    variables_spec = Column(JSON, nullable=False, default=list)
    is_baseline = Column(Boolean, default=False)  # used as the "golden config" for drift checks
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True)
    label = Column(String(256), nullable=False)
    template_id = Column(Integer, ForeignKey("config_templates.id"), nullable=True)
    rendered_preview = Column(Text, nullable=True)   # rendered config shown to user before confirm
    mode = Column(String(16), default="parallel")     # parallel | sequential
    dry_run = Column(Boolean, default=False)
    status = Column(Enum(TaskStatus), default=TaskStatus.pending)
    created_by = Column(String(128), default="local-admin")
    created_at = Column(DateTime, default=utcnow)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)

    results = relationship("TaskDeviceResult", back_populates="task", cascade="all, delete-orphan")


class TaskDeviceResult(Base):
    __tablename__ = "task_device_results"

    id = Column(Integer, primary_key=True)
    task_id = Column(Integer, ForeignKey("tasks.id"), nullable=False)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False)
    status = Column(String(24), default="pending")   # pending, success, failed, skipped
    output = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    backup_id = Column(Integer, ForeignKey("config_backups.id"), nullable=True)  # pre-change backup
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)

    task = relationship("Task", back_populates="results")
    device = relationship("Device", back_populates="task_results")


class ConfigBackup(Base):
    __tablename__ = "config_backups"

    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False)
    trigger = Column(String(32), default="manual")  # manual, pre-change, scheduled
    file_path = Column(String(512), nullable=False)  # config text stored on disk under data/backups/
    running_config_hash = Column(String(64), nullable=True)
    taken_at = Column(DateTime, default=utcnow)

    device = relationship("Device", back_populates="backups")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    actor = Column(String(128), default="local-admin")
    action = Column(String(128), nullable=False)   # e.g. "device.create", "task.push", "rollback"
    target = Column(String(256), nullable=True)
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
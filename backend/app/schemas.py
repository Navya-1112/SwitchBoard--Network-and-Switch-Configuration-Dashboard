import datetime as dt
from typing import Optional, List, Any, Dict
from pydantic import BaseModel, Field, field_validator


# ---------- Devices ----------

class DeviceCreate(BaseModel):
    name: str
    ip_address: str
    platform: str = "aruba_os_s"   # aruba_os_s | aruba_os_cx
    model: Optional[str] = None
    firmware_version: Optional[str] = None
    ssh_port: int = 22
    username: str
    password: str                   # plaintext in, encrypted before storage
    enable_secret: Optional[str] = None
    site: Optional[str] = None
    role: Optional[str] = None
    notes: Optional[str] = None

    @field_validator("ip_address")
    @classmethod
    def basic_ip_shape(cls, v):
        parts = v.split(".")
        if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
            raise ValueError("ip_address must look like a dotted IPv4 address")
        return v


class DeviceUpdate(BaseModel):
    name: Optional[str] = None
    ip_address: Optional[str] = None
    platform: Optional[str] = None
    model: Optional[str] = None
    firmware_version: Optional[str] = None
    ssh_port: Optional[int] = None
    username: Optional[str] = None
    password: Optional[str] = None
    enable_secret: Optional[str] = None
    site: Optional[str] = None
    role: Optional[str] = None
    notes: Optional[str] = None


class DeviceOut(BaseModel):
    id: int
    name: str
    ip_address: str
    platform: str
    model: Optional[str]
    firmware_version: Optional[str]
    ssh_port: int
    username: str
    site: Optional[str]
    role: Optional[str]
    status: str
    last_seen: Optional[dt.datetime]
    notes: Optional[str]

    class Config:
        from_attributes = True


# ---------- Templates ----------

class TemplateVariable(BaseModel):
    name: str
    label: str
    type: str = "text"       # text | number | select | list
    required: bool = True
    default: Optional[Any] = None
    options: Optional[List[str]] = None   # for type=select
    help_text: Optional[str] = None


class TemplateCreate(BaseModel):
    name: str
    category: str
    description: Optional[str] = None
    platform: str = "aruba_os_s"
    body: str
    variables_spec: List[TemplateVariable] = Field(default_factory=list)
    is_baseline: bool = False


class TemplateOut(BaseModel):
    id: int
    name: str
    category: str
    description: Optional[str]
    platform: str
    body: str
    variables_spec: List[Dict[str, Any]]
    is_baseline: bool

    class Config:
        from_attributes = True


class TemplateRenderRequest(BaseModel):
    template_id: int
    variables: Dict[str, Any]


# ---------- Tasks / push ----------

class PushRequest(BaseModel):
    label: str
    device_ids: List[int]
    template_id: Optional[int] = None
    variables: Dict[str, Any] = Field(default_factory=dict)
    raw_config: Optional[str] = None   # ad-hoc command list, bypasses template
    mode: str = "parallel"             # parallel | sequential
    dry_run: bool = False
    take_backup_first: bool = True

    @field_validator("mode")
    @classmethod
    def mode_valid(cls, v):
        if v not in ("parallel", "sequential"):
            raise ValueError("mode must be 'parallel' or 'sequential'")
        return v


class TaskDeviceResultOut(BaseModel):
    device_id: int
    device_name: Optional[str] = None
    status: str
    output: Optional[str]
    error: Optional[str]
    backup_id: Optional[int]
    started_at: Optional[dt.datetime]
    finished_at: Optional[dt.datetime]

    class Config:
        from_attributes = True


class TaskOut(BaseModel):
    id: int
    label: str
    mode: str
    dry_run: bool
    status: str
    created_at: dt.datetime
    started_at: Optional[dt.datetime]
    finished_at: Optional[dt.datetime]
    results: List[TaskDeviceResultOut] = []

    class Config:
        from_attributes = True


# ---------- Backups / diff ----------

class BackupOut(BaseModel):
    id: int
    device_id: int
    trigger: str
    taken_at: dt.datetime
    running_config_hash: Optional[str]

    class Config:
        from_attributes = True


class DiffRequest(BaseModel):
    device_id: int
    baseline_backup_id: Optional[int] = None   # if omitted, compares to latest backup
    against_template_id: Optional[int] = None  # or diff against a rendered baseline template
    template_variables: Dict[str, Any] = Field(default_factory=dict)
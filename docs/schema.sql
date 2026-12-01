-- Reference schema. The application creates this automatically via
-- SQLAlchemy (backend/app/models.py + init_db.py) — you do not need to
-- run this file by hand. It's here so you can inspect the data model,
-- write ad-hoc reporting queries, or restore from a raw .db file without
-- reading Python.

PRAGMA foreign_keys = ON;

CREATE TABLE devices (
    id                      INTEGER PRIMARY KEY,
    name                    VARCHAR(128) NOT NULL UNIQUE,
    ip_address              VARCHAR(64)  NOT NULL UNIQUE,
    platform                VARCHAR(16)  NOT NULL DEFAULT 'aruba_os_s',  -- aruba_os_s | aruba_os_cx
    model                   VARCHAR(64),
    firmware_version        VARCHAR(64),
    ssh_port                INTEGER DEFAULT 22,
    username                VARCHAR(128) NOT NULL,
    password_encrypted      VARCHAR(512) NOT NULL,   -- Fernet-encrypted, see backend/app/crypto.py
    enable_secret_encrypted VARCHAR(512),
    site                    VARCHAR(128),
    role                    VARCHAR(64),
    status                  VARCHAR(16) DEFAULT 'unknown',  -- unknown|online|offline|unreachable
    last_seen               DATETIME,
    notes                   TEXT,
    created_at              DATETIME,
    updated_at              DATETIME
);

CREATE TABLE config_templates (
    id              INTEGER PRIMARY KEY,
    name            VARCHAR(128) NOT NULL UNIQUE,
    category        VARCHAR(64)  NOT NULL,   -- vlan|svi|ospf|trunk|acl|custom
    description     TEXT,
    platform        VARCHAR(16)  NOT NULL DEFAULT 'aruba_os_s',
    body            TEXT NOT NULL,           -- Jinja2 source
    variables_spec  JSON NOT NULL DEFAULT '[]',  -- drives the auto-built UI form
    is_baseline     BOOLEAN DEFAULT 0,       -- golden-config candidate for drift checks
    created_at      DATETIME,
    updated_at      DATETIME
);

CREATE TABLE tasks (
    id                 INTEGER PRIMARY KEY,
    label              VARCHAR(256) NOT NULL,
    template_id        INTEGER REFERENCES config_templates(id),
    rendered_preview   TEXT,
    mode               VARCHAR(16) DEFAULT 'parallel',   -- parallel|sequential
    dry_run            BOOLEAN DEFAULT 0,
    status             VARCHAR(24) DEFAULT 'pending',    -- pending|running|completed|completed_with_errors|failed
    created_by         VARCHAR(128) DEFAULT 'local-admin',
    created_at         DATETIME,
    started_at         DATETIME,
    finished_at        DATETIME
);

CREATE TABLE config_backups (
    id                      INTEGER PRIMARY KEY,
    device_id               INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    trigger                 VARCHAR(32) DEFAULT 'manual',  -- manual|pre-change|scheduled
    file_path               VARCHAR(512) NOT NULL,          -- config text stored under data/backups/
    running_config_hash     VARCHAR(64),
    taken_at                DATETIME
);

CREATE TABLE task_device_results (
    id            INTEGER PRIMARY KEY,
    task_id       INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    device_id     INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    status        VARCHAR(24) DEFAULT 'pending',  -- pending|success|failed|skipped
    output        TEXT,
    error         TEXT,
    backup_id     INTEGER REFERENCES config_backups(id),  -- pre-change backup taken for THIS push
    started_at    DATETIME,
    finished_at   DATETIME
);

CREATE TABLE audit_log (
    id          INTEGER PRIMARY KEY,
    actor       VARCHAR(128) DEFAULT 'local-admin',
    action      VARCHAR(128) NOT NULL,   -- device.create, task.push, task.rollback, ...
    target      VARCHAR(256),
    detail      TEXT,
    created_at  DATETIME
);

CREATE INDEX idx_backups_device ON config_backups(device_id, taken_at DESC);
CREATE INDEX idx_task_results_task ON task_device_results(task_id);
CREATE INDEX idx_audit_created ON audit_log(created_at DESC);

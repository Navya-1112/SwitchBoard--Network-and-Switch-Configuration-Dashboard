# Switchboard — air-gapped HP/Aruba core switch management dashboard

A lightweight, open-source, single-process web dashboard for centrally
managing HP/Aruba OS-S and OS-CX Layer 3 core switches from a control
machine on an air-gapped network. Built to be readable and small enough
that one network engineer can maintain the whole thing, not a platform
that needs its own ops team.

## 1. System architecture

```
                         Air-gapped management LAN
                         ──────────────────────────

  ┌───────────────────────────┐         SSH (22/tcp)        ┌──────────────┐
  │     Control machine        │ ───────────────────────────▶│ Core switch 1 │
  │  (Linux or Windows PC)     │ ───────────────────────────▶│ Core switch 2 │
  │                            │ ───────────────────────────▶│     ...       │
  │  ┌──────────────────────┐  │                              └──────────────┘
  │  │   uvicorn (ASGI)      │  │
  │  │   FastAPI app         │  │
  │  │  ┌──────────────────┐ │  │
  │  │  │ routers/          │ │  │   devices · templates · tasks · backups
  │  │  ├──────────────────┤ │  │
  │  │  │ netmiko_engine.py │ │  │   threaded SSH fan-out (ThreadPoolExecutor)
  │  │  │ template_engine.py│ │  │   sandboxed Jinja2 rendering
  │  │  │ diff_engine.py    │ │  │   difflib-based config drift
  │  │  │ crypto.py         │ │  │   Fernet-encrypted credentials at rest
  │  │  └──────────────────┘ │  │
  │  │           │            │  │
  │  │      SQLAlchemy        │  │
  │  │           │            │  │
  │  │  ┌──────────────────┐ │  │
  │  │  │  SQLite (WAL)     │ │  │   data/dashboard.db
  │  │  └──────────────────┘ │  │
  │  └──────────────────────┘  │
  │                            │
  │  Static frontend served    │  → browser on the same LAN, no external
  │  from the same process     │    JS/CSS CDN calls at runtime (vendored)
  └───────────────────────────┘
```

Everything — API, business logic, database, and the served frontend —
runs in a single `uvicorn` process on the control machine. No message
queue, no separate DB server, no container orchestration: those add
operational surface area an air-gapped single-operator tool doesn't need.

### Component breakdown

| Component | File(s) | Responsibility |
|---|---|---|
| API layer | `backend/app/routers/*.py` | REST endpoints, request validation (Pydantic) |
| SSH automation | `backend/app/netmiko_engine.py` | Netmiko/Paramiko connections, threaded batch push, connectivity sweep |
| Template rendering | `backend/app/template_engine.py` | Sandboxed Jinja2 → CLI command list |
| Config diffing | `backend/app/diff_engine.py` | difflib-based side-by-side + unified diff |
| Credential security | `backend/app/crypto.py` | Fernet encryption for stored passwords/enable secrets |
| Data model | `backend/app/models.py`, `docs/schema.sql` | SQLAlchemy ORM / reference DDL |
| Frontend | `frontend/index.html`, `styles.css`, `app.js` | Alpine.js single-page dashboard, no build step |
| Seed content | `backend/templates/*.j2`, `backend/init_db.py` | Built-in VLAN/SVI/OSPF/trunk/ACL templates |

### Why these choices

- **SQLite over Postgres/MySQL**: zero-config, single file, trivial
  backup (copy `dashboard.db`), and the write volume here (a handful of
  config pushes per maintenance window) is nowhere near where SQLite's
  single-writer model becomes a bottleneck.
- **Netmiko (+ Paramiko) over pure Scrapli or raw paramiko**: Netmiko has
  the broadest, most battle-tested support for quirky vendor CLI
  behavior (prompt detection, paging, `send_config_set` error markers)
  which matters more than raw speed for a change-management tool.
  Scrapli is listed as a backend dependency for teams that want its
  async/screen-scraping model instead — swap it in `netmiko_engine.py`
  if you prefer it.
- **Threads, not asyncio, for SSH fan-out**: Netmiko's transport is
  synchronous. `ThreadPoolExecutor` is the correct concurrency primitive
  here, not a partially-async rewrite that would still block on every
  actual socket call.
- **No Tailwind build step**: Tailwind needs either a Node build
  pipeline or a CDN JIT compiler script — both are awkward in an
  air-gapped environment. Hand-authored CSS with a small token system
  (`frontend/styles.css`) gets the same design discipline with zero
  external dependency beyond the one vendored Alpine.js file.

## 2. Database schema

See `docs/schema.sql` for the full reference DDL (devices, config
templates, tasks, per-device task results, config backups, audit log).
The application creates and migrates this automatically via
`backend/init_db.py` — you don't need to run the SQL by hand.

## 3. Backend implementation

- Multi-threaded SSH: `backend/app/netmiko_engine.py` — `batch_push()`,
  `check_devices_status()`.
- Jinja2 templating: `backend/app/template_engine.py` — sandboxed
  environment, strict-undefined variables, renders to a clean CLI
  command list.
- Safe execution/error capture: every `push_config()` call wraps the SSH
  session in try/except, scans output for switch-side error markers
  (`% invalid`, `% unrecognized`, ...), and always returns a structured
  `ExecResult` rather than letting an exception escape into the task
  loop — one failed device never aborts a batch push to the others.

## 4. Frontend

Single-page Alpine.js dashboard (`frontend/index.html` +
`frontend/app.js` + `frontend/styles.css`): device inventory with
live status LEDs, template gallery, a two-column push screen (device
picker + template form on the left, rendered CLI preview and per-device
results on the right), a config drift/diff viewer, and a task log.

## 5. Air-gap setup

Full step-by-step instructions — building an offline wheelhouse,
vendoring the one JS dependency, transferring across the gap, and
running — are in **`docs/AIRGAP_SETUP.md`**. Start there for actual
deployment.

## Quickstart (on a machine that already has the wheels installed)

```bash
cd backend
pip install -r requirements.txt   # or: pip install --no-index --find-links ../wheelhouse -r requirements.txt
python init_db.py
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Then open `http://localhost:8000/`.

## Known gaps / next steps

This is a solid v1, not a finished product — worth knowing what's
deliberately left out:

- **No dashboard login.** See the security note in `AIRGAP_SETUP.md`;
  add a reverse proxy with basic auth, or a proper FastAPI auth
  dependency, before multi-user use.
- **No scheduled/cron backups yet** — `POST /api/backups/device/{id}/capture`
  exists for manual and pre-change backups; wire a simple `asyncio`
  timer (same pattern as the status-poll loop in `main.py`) if you want
  nightly baseline snapshots.
- **Rollback replays the saved config as commands**, since HP/Aruba
  doesn't expose a single-shot "rollback to checkpoint" verb the way
  some vendors do. Review the diff before trusting it blindly on a core
  box (`POST /api/backups/diff`).
- **Netmiko device_type strings for Aruba can drift by version** — see
  the comment at the top of `netmiko_engine.py`. Verify against whatever
  Netmiko version ends up in your wheelhouse.

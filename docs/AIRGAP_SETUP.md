# Air-gapped setup guide

This tool has two kinds of dependency to get across the air gap:
Python packages (backend) and two small JS/CSS files (frontend). Both are
one-time downloads on a machine *with* internet access, then copied
across on removable media.

Do this on an **internet-connected machine that matches your target OS
and Python version** — wheels are platform- and version-specific. If your
control machine is Linux x86_64 running Python 3.11, download on a
machine with the same combination, or use `pip download --platform` /
`--python-version` flags to cross-target (see step 2).

---

## 1. Prepare the staging machine

```bash
# Match this to your air-gapped control machine's Python version
python3 --version        # e.g. Python 3.11.x

mkdir switchboard-airgap
cd switchboard-airgap
git clone <this-repo-or-copy-the-project-folder> hp-switch-dashboard
cd hp-switch-dashboard
```

## 2. Download all Python wheels into a local wheelhouse

```bash
mkdir wheelhouse
pip download -r backend/requirements.txt -d wheelhouse

# Cross-platform target example — building the wheelhouse on macOS for a
# Linux x86_64 / Python 3.11 control machine:
# pip download -r backend/requirements.txt -d wheelhouse \
#     --platform manylinux2014_x86_64 --python-version 311 \
#     --implementation cp --abi cp311 --only-binary=:all:
```

This pulls every dependency (FastAPI, Netmiko, Paramiko, Scrapli,
SQLAlchemy, Jinja2, cryptography, etc.) plus their transitive
dependencies as `.whl` files into `wheelhouse/`. Expect ~40-60 files —
`cryptography` and `paramiko` in particular pull in several sub-wheels.

Verify nothing was skipped:

```bash
pip install --dry-run -r backend/requirements.txt --find-links wheelhouse --no-index
```

If this reports missing packages, re-run `pip download` — it usually
means a platform/ABI mismatch from step 2's flags.

## 3. Download Python itself (if the control machine has none)

If the air-gapped machine doesn't already have Python 3.11+ installed,
grab an installer for your OS while you have connectivity:
- Windows: the official python.org embeddable/installer `.exe`
- Linux: your distro's offline `.deb`/`.rpm` package, or a static build
  (e.g. python-build-standalone) if the box has no package manager access

## 4. Download the two frontend JS/CSS dependencies

The frontend intentionally avoids anything that needs a build step. You
only need to vendor **one file**:

```bash
mkdir -p frontend/vendor
curl -L -o frontend/vendor/alpine.min.js \
  https://cdn.jsdelivr.net/npm/alpinejs@3/dist/cdn.min.js
```

Then edit `frontend/index.html` and change the `<script defer src=...>`
tag to point at `/static/vendor/alpine.min.js` (it already does in the
shipped file — this step is only needed if you regenerate index.html).

There is no Tailwind build step by design: `styles.css` is hand-authored
plain CSS, so there's nothing else to fetch or compile for the UI.

## 5. Transfer everything across the air gap

Copy the whole `hp-switch-dashboard/` folder — now including
`wheelhouse/` and `frontend/vendor/alpine.min.js` — via your approved
transfer method (USB drive through a scanning station, one-way data
diode, etc.). Typical total size is under 60 MB.

## 6. Install on the air-gapped control machine

```bash
cd hp-switch-dashboard/backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install --no-index --find-links ../wheelhouse -r requirements.txt
```

`--no-index` is the important flag — it stops pip from even trying to
reach PyPI, which fails fast and clearly if something in the wheelhouse
is missing rather than hanging on a DNS timeout.

## 7. Initialize the database and seed the template library

```bash
python init_db.py
```

This creates `data/dashboard.db` and `data/secret.key` (the credential
encryption key — back this up separately from the database; see the
comment in `app/crypto.py`).

## 8. Run it

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open `http://<control-machine-ip>:8000/` from any browser on the same
air-gapped LAN segment.

For production-ish persistence (survives a reboot, restarts on crash),
wrap this in a systemd unit (Linux) or NSSM/Task Scheduler (Windows)
rather than running it in a terminal you might close.

## 9. Ongoing maintenance without internet

- **Adding a device**: no new dependency needed, just use the UI.
- **New Python package needed later**: repeat steps 1-2 on the staging
  machine for just the new package, add its wheels to the existing
  wheelhouse, re-transfer, `pip install --no-index --find-links wheelhouse <pkg>`.
- **Back up regularly**: `data/dashboard.db`, `data/secret.key`, and
  `data/backups/*.cfg` together are the entire state of the tool. Copy
  all three to your normal backup destination on whatever schedule your
  change-control policy requires.

## Security notes for an air-gapped deployment

- Switch credentials are encrypted at rest with a locally generated key
  (`data/secret.key`) — see `backend/app/crypto.py`. Restrict filesystem
  permissions on the `data/` directory to the account running the
  dashboard.
- This build ships without authentication on the dashboard's own web UI
  (single-operator, physically-controlled-access assumption typical of
  air-gapped NOC rooms). If more than one person can reach port 8000,
  put a reverse proxy with basic auth (e.g. a locally-built nginx with
  `htpasswd`) in front of it before relying on this in a shared room.
- SSH host key checking: Netmiko/Paramiko will prompt-accept unknown
  host keys by default in this configuration. For a locked-down
  deployment, pre-populate a `known_hosts` file for your switch fleet and
  tighten `netmiko_engine.py`'s `ConnectHandler` call accordingly.

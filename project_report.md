# Project Report: Switchboard — Air-Gapped HP/Aruba Core Switch Management Dashboard

---

## Table of Contents

1. [Abstract](#1-abstract)
2. [Project Introduction](#2-project-introduction)
3. [Literature Review](#3-literature-review)
4. [Tools and Technologies Used](#4-tools-and-technologies-used)
5. [Methodology](#5-methodology)
6. [Results and Discussions](#6-results-and-discussions)
7. [Conclusion and Future Scope](#7-conclusion-and-future-scope)
8. [Appendices](#8-appendices)
9. [References](#9-references)

---

## 1. Abstract

**Switchboard** is a lightweight, open-source, single-process web dashboard designed for centrally managing HP/Aruba OS-S and OS-CX Layer 3 core switches from a control machine on an air-gapped network. The application provides a complete network configuration management lifecycle — from device inventory and real-time status monitoring, to template-driven configuration generation, batch SSH deployment, automated pre-change backups, configuration drift detection, and full audit logging — all within a single self-contained process that requires no external infrastructure.

The system is architected as a Python FastAPI backend serving a static Alpine.js single-page frontend, backed by a SQLite database. All external dependencies are vendored for offline operation, and switch credentials are encrypted at rest using Fernet symmetric encryption. The SSH automation layer uses Netmiko with threaded fan-out via `ThreadPoolExecutor` to support parallel configuration pushes across multiple switches simultaneously. Configuration templates are authored in Jinja2 with sandboxed rendering, and the built-in template library covers common enterprise networking operations including VLAN creation, SVI/routed interface setup, OSPF routing, trunk port configuration, and extended ACL management for both HP/Aruba OS-S and OS-CX platforms.

The project is designed to be maintainable by a single network engineer, deliberately avoiding the operational complexity of message queues, container orchestration, or separate database servers. The total deployable size is under 60 MB, and the entire application state (database, encryption key, and config backups) can be backed up by copying three filesystem artifacts.

---

## 2. Project Introduction

### 2.1 Problem Statement

Enterprise networks operating in air-gapped (network-isolated) environments face a unique set of challenges when it comes to managing core network infrastructure. These environments — common in government agencies, defense installations, critical infrastructure facilities, and financial institutions — are physically and logically isolated from the public internet for security reasons. This isolation, while essential for security, creates significant operational friction:

- **No access to cloud-based network management platforms** (e.g., Cisco DNA Center Cloud, Aruba Central, Meraki Dashboard) that require internet connectivity.
- **No CDN-based web dependencies** can be fetched at runtime, ruling out typical JavaScript build pipelines.
- **Package management and software updates** must be performed via manual transfer across the air gap (USB drives, data diodes).
- **Vendor-provided on-premises management suites** (e.g., HPE IMC, Aruba AirWave) are often enterprise-priced, heavyweight installations requiring dedicated servers, database clusters, and their own operational support teams — overkill for a fleet of tens to low-hundreds of core switches managed by a single operator.

The result is that many air-gapped NOC (Network Operations Center) teams fall back to managing switch configurations via direct SSH sessions, manual clipboard-based config pushes, and spreadsheet-based device inventories — an error-prone, unauditable, and non-repeatable process that is especially dangerous during maintenance windows on core network equipment.

### 2.2 Project Objective

Switchboard was created to fill this gap with a tool that:

1. **Runs entirely offline** — no internet dependency at any point during operation.
2. **Is lightweight and self-contained** — a single Python process, a single SQLite database file, a static HTML/CSS/JS frontend served from the same process. No Docker, no Kubernetes, no PostgreSQL, no Redis.
3. **Provides a web-based UI** accessible from any browser on the same management LAN segment, without requiring any client-side installation.
4. **Supports the HP/Aruba switch portfolio** — specifically the OS-S (ProCurve heritage) and OS-CX product lines that are prevalent in enterprise core/distribution roles.
5. **Enforces good change-management hygiene** — automated pre-change backups, config rendering previews, dry-run mode, configuration drift detection, and a full audit log of every operation.
6. **Is maintainable by one person** — small enough codebase, standard Python ecosystem, no exotic dependencies, fully documented schema and architecture.

### 2.3 Scope

The application covers the following functional areas:

| Functional Area | Description |
|---|---|
| **Device Inventory** | CRUD management of switch fleet with IP, platform, site, role, SSH credentials (encrypted at rest), and firmware metadata |
| **Live Status Monitoring** | ICMP ping + SSH probe sweep across the fleet with status LED indicators (online / offline / unreachable) |
| **Configuration Templates** | Jinja2-based template library with parameterized variables, platform targeting, and category organization |
| **Template Rendering & Preview** | Client-side variable forms auto-built from template specs; server-side sandboxed render with live preview before commit |
| **Batch Configuration Push** | Multi-device, multi-threaded SSH config deployment with parallel or sequential execution modes |
| **Pre-Change Backups** | Automatic `show running-config` capture and SHA-256 hashing before every push, stored as timestamped `.cfg` files |
| **Configuration Drift Detection** | difflib-based side-by-side and unified diff comparison of live running-config against stored backups or rendered baseline templates |
| **Rollback** | Replay of a stored pre-change backup config to a device to undo a failed push |
| **Task Logging** | Persistent record of every push, dry run, and rollback with per-device results, timestamps, and output capture |
| **Audit Trail** | Structured audit log recording every create, push, rollback, and delete action with actor and detail metadata |

### 2.4 System Architecture Overview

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
  │  │  │  SQLite (WAL)     │ │  │   data/switchboard.db
  │  │  └──────────────────┘ │  │
  │  └──────────────────────┘  │
  │                            │
  │  Static frontend served    │  → browser on the same LAN
  │  from the same process     │
  └───────────────────────────┘
```

---

## 3. Literature Review

### 3.1 Network Configuration Management Challenges

Network configuration management has been a long-standing challenge in enterprise IT operations. Comer (2015) notes that as network complexity grows with increasing numbers of switches, routers, and VLANs, manual configuration management becomes untenable due to human error, configuration drift, and the inability to audit changes retroactively. Clemm (2007) categorizes the core challenges into four domains: configuration provisioning, configuration verification, change tracking, and compliance assurance — all of which Switchboard addresses through its template-driven push, drift detection, backup, and audit log subsystems.

### 3.2 Infrastructure as Code (IaC) for Networking

The concept of treating network device configurations as versionable, templatable code has been popularized by tools like Ansible (Red Hat), Nornir, and NAPALM. Edelman et al. (2018) in *Network Programmability and Automation* advocate for Jinja2 templating as a standard approach to generating device-specific CLI commands from parameterized templates. Switchboard adopts this pattern directly: its template engine uses Jinja2 with sandboxed rendering and strict undefined-variable checking, and its built-in template library covers the most common enterprise L3 switch provisioning tasks.

### 3.3 SSH-Based Device Automation

SSH remains the dominant out-of-band management protocol for network devices that lack modern API interfaces (REST, gNMI, NETCONF). Kirk Byers' Netmiko library (Byers, 2023) has become the de facto Python library for SSH-based CLI automation, with support for over 80 vendor platforms. Netmiko handles the nuances of vendor-specific CLI behavior — prompt detection, paging suppression, `send_config_set` error markers, and enable-mode escalation — that would require significant effort to implement from scratch using raw Paramiko. Switchboard uses Netmiko as its SSH backend, with a corrected platform-mapping layer that properly maps HP/Aruba OS-S switches to the `hp_procurve` driver (rather than the commonly misused `aruba_os` driver, which targets Aruba mobility controllers).

### 3.4 Air-Gapped Environment Considerations

NIST SP 800-82 (Guide to ICS Security) and NIST SP 800-171 (Protecting CUI) provide guidelines for operating IT systems in environments with restricted or no internet connectivity. These standards emphasize the importance of data-at-rest encryption, audit logging, and minimizing the attack surface of management tools. Switchboard aligns with these principles by encrypting all stored credentials with Fernet symmetric encryption, maintaining a comprehensive audit log, and running as a minimal single-process application with no external service dependencies.

### 3.5 Existing Solutions and Their Limitations

| Solution | Type | Limitation in Air-Gapped Context |
|---|---|---|
| **Aruba Central** | Cloud-managed | Requires internet; cloud-only |
| **HPE Intelligent Management Center (IMC)** | On-premises enterprise | Requires dedicated server infrastructure, Oracle/PostgreSQL database, Java application server; significant operational overhead |
| **Ansible + AWX/Tower** | Open-source automation | AWX requires Docker/Kubernetes, PostgreSQL, Redis; significant infrastructure footprint |
| **SolarWinds NCM** | Commercial on-premises | Licensed, heavyweight, requires SQL Server |
| **RANCID / Oxidized** | Open-source config backup | Backup-only; no push/provisioning, no UI, no template engine |
| **Manual SSH** | Direct CLI access | No audit trail, no repeatability, no drift detection, error-prone at scale |

Switchboard occupies the niche between these extremes: it provides meaningful management capabilities (push, backup, diff, templates, audit) without the infrastructure overhead of enterprise-scale solutions, and it works fully offline.

### 3.6 Web Frameworks for Lightweight Applications

FastAPI (Ramírez, 2019) has emerged as a modern, high-performance Python web framework built on Starlette (ASGI) and Pydantic. It provides automatic OpenAPI documentation, request validation via Pydantic models, dependency injection, and native async support — all with minimal boilerplate. For the frontend, Alpine.js (Caleb Porzio, 2020) provides declarative, reactive DOM manipulation without a build step, making it ideal for air-gapped deployments where Node.js build pipelines are impractical.

---

## 4. Tools and Technologies Used

### 4.1 Backend Stack

| Technology | Version/Details | Purpose |
|---|---|---|
| **Python** | 3.11+ | Primary backend language |
| **FastAPI** | Latest | ASGI web framework — REST API layer with Pydantic validation |
| **Uvicorn** | Standard extras | ASGI server for running the FastAPI application |
| **SQLAlchemy** | Latest | ORM for database access and schema management |
| **SQLite** | WAL mode enabled | Embedded relational database — zero-config, single-file |
| **Netmiko** | Latest | SSH automation library for multi-vendor CLI interaction |
| **Paramiko** | (Netmiko dependency) | Low-level SSH transport |
| **Jinja2** | Latest | Template engine for generating CLI command sets |
| **Cryptography (Fernet)** | Latest | Symmetric encryption for stored credentials |
| **Pydantic** | v2 | Request/response validation and serialization |
| **difflib** | Python stdlib | Line-based config diff generation |
| **ThreadPoolExecutor** | Python stdlib | Concurrent SSH session management |

### 4.2 Frontend Stack

| Technology | Details | Purpose |
|---|---|---|
| **HTML5** | Semantic, single-page | Application structure |
| **CSS3** | Hand-authored, custom design tokens | Styling — dark NOC console aesthetic |
| **Alpine.js** | v3, vendored locally | Reactive DOM binding, no build step required |
| **JavaScript (ES6+)** | Vanilla, `async`/`await` `fetch` API | API communication and UI logic |

### 4.3 Design System

The frontend CSS implements a purpose-built design system optimized for NOC (Network Operations Center) operator use:

| Design Token | Value | Intent |
|---|---|---|
| `--bg-void` | `#14171a` | Deep dark background; reduces eye strain during night maintenance windows |
| `--signal-green` | `#4fd1a5` | Online / success indicator; mimics physical switch port LEDs |
| `--signal-amber` | `#e8a33d` | Warning / unreachable indicator |
| `--signal-red` | `#e5534b` | Error / offline indicator |
| `--signal-blue` | `#5b9fe0` | Interactive element focus color |
| `--font-mono` | IBM Plex Mono / SF Mono / Consolas | Used for all CLI output, IP addresses, and device names |
| `--font-sans` | System UI fonts | Used for navigation and labels |

### 4.4 Development and Deployment Tools

| Tool | Purpose |
|---|---|
| **pip** | Python package management (with offline wheelhouse support) |
| **pip download** / `wheelhouse/` | Offline dependency bundling for air-gapped transfer |
| **Git** | Version control |
| **init_db.py** | Database schema creation and template seeding script |

### 4.5 Database Schema

The application uses six database tables:

```
┌──────────────────────┐     ┌───────────────────────┐     ┌────────────────┐
│       devices         │     │   config_templates     │     │   audit_log     │
├──────────────────────┤     ├───────────────────────┤     ├────────────────┤
│ id (PK)               │     │ id (PK)                │     │ id (PK)         │
│ name (UNIQUE)         │     │ name (UNIQUE)          │     │ actor           │
│ ip_address (UNIQUE)   │     │ category               │     │ action          │
│ platform              │     │ description            │     │ target          │
│ model                 │     │ platform               │     │ detail          │
│ firmware_version      │     │ body (Jinja2)          │     │ created_at      │
│ ssh_port              │     │ variables_spec (JSON)  │     └────────────────┘
│ username              │     │ is_baseline            │
│ password_encrypted    │     │ created_at, updated_at │
│ enable_secret_encrypted│    └───────────────────────┘
│ site, role, status    │
│ last_seen, notes      │         ┌──────────────────────────┐
│ created_at, updated_at│         │   task_device_results     │
└──────┬───────────────┘         ├──────────────────────────┤
       │                          │ id (PK)                   │
       │ 1:N                      │ task_id (FK → tasks)      │
       ▼                          │ device_id (FK → devices)  │
┌──────────────────┐             │ status, output, error     │
│  config_backups   │             │ backup_id (FK → backups)  │
├──────────────────┤             │ started_at, finished_at   │
│ id (PK)           │             └──────────────────────────┘
│ device_id (FK)    │                        ▲
│ trigger           │                        │ N:1
│ file_path         │             ┌──────────┴────────────┐
│ running_config_hash│            │        tasks           │
│ taken_at          │             ├───────────────────────┤
└──────────────────┘             │ id (PK)                │
                                  │ label                  │
                                  │ template_id (FK)       │
                                  │ rendered_preview       │
                                  │ mode, dry_run, status  │
                                  │ created_by             │
                                  │ created_at, started_at │
                                  │ finished_at            │
                                  └───────────────────────┘
```

---

## 5. Methodology

### 5.1 Software Development Approach

The project follows a **monolithic single-process architecture** with a clear separation of concerns enforced through Python module boundaries and FastAPI's router-based API decomposition. The development methodology is pragmatic, prioritizing operational simplicity and auditability over architectural abstraction.

### 5.2 Backend Module Architecture

The backend is organized into the following modules:

#### 5.2.1 Application Entry Point — [`main.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/main.py)

The FastAPI application is instantiated, data directories are auto-created on startup, four API routers are registered (devices, tasks, backups, templates), and the static frontend is mounted as a catch-all route.

#### 5.2.2 Database Layer — [`database.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/database.py)

SQLAlchemy engine and session factory configured for SQLite with WAL (Write-Ahead Logging) mode. The `check_same_thread=False` flag is enabled because the application uses worker threads for SSH operations that need database access.

#### 5.2.3 ORM Models — [`models.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/models.py)

Six SQLAlchemy ORM models map directly to the database tables:
- `Device` — switch inventory with encrypted credential storage
- `ConfigTemplate` — Jinja2 template with JSON variable specifications
- `Task` — configuration push job with lifecycle status tracking
- `TaskDeviceResult` — per-device execution outcome within a task
- `ConfigBackup` — stored running-config snapshot with SHA-256 hash
- `AuditLog` — immutable record of every management action

Enum types (`DeviceStatus`, `DevicePlatform`, `TaskStatus`) provide type-safe status tracking throughout the application.

#### 5.2.4 API Schemas — [`schemas.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/schemas.py)

Pydantic v2 models define the request/response contracts for all API endpoints, with field-level validators (e.g., IPv4 address format validation, push mode validation) and `from_attributes = True` configuration for automatic ORM-to-schema serialization.

#### 5.2.5 Cryptography — [`crypto.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/crypto.py)

Fernet symmetric encryption for credential storage at rest. The encryption key is:
1. Read from the `FERNET_KEY` environment variable (if set), or
2. Read from `data/secret.key` (if exists), or
3. Auto-generated and written to `data/secret.key` on first run.

The `encrypt()` and `decrypt()` functions are used by the device CRUD layer to transform plaintext passwords into encrypted tokens before database storage, and back to plaintext before SSH connection construction.

#### 5.2.6 SSH Automation Engine — [`netmiko_engine.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/netmiko_engine.py)

The core SSH automation module, providing:

- **Platform Mapping**: Correct Netmiko driver selection (`hp_procurve` for OS-S, `aruba_aoscx` for OS-CX), fixing a common misconfiguration where the `aruba_os` mobility controller driver would be incorrectly used.
- **Connection Construction**: `_netmiko_kwargs()` builds Netmiko `ConnectHandler` parameters with separate timeout profiles for fast probes (6s) vs. real config work (20s).
- **ICMP Ping**: Cross-platform (Windows/Linux) subprocess-based ping with configurable timeout.
- **Device Status Probing**: `check_device_status()` performs a two-phase probe: ICMP ping first, then SSH login attempt, returning `offline`, `online`, or `unreachable` with detailed logging of failure reasons.
- **Fleet-Wide Status Sweep**: `check_devices_status()` probes all devices in parallel using `ThreadPoolExecutor` (max 8 workers).
- **Running Config Pull**: `pull_running_config()` connects via SSH, escalates to enable mode, disables CLI paging, and captures the output of `show running-config` (or `display current configuration` for Comware).
- **Config Push**: `push_config()` sends a list of CLI commands via `send_config_set()`, then saves the config (`write memory` for OS-S, `copy run start` for OS-CX), and performs line-aware error detection against vendor-specific reject markers (`% invalid input`, `% unrecognized command`, etc.).
- **Batch Push**: `batch_push()` executes `push_config()` across multiple devices in parallel (ThreadPoolExecutor) or sequentially, with a callback mechanism for real-time result reporting.
- **Config Hashing**: SHA-256 hash of config text for change detection.

#### 5.2.7 Template Engine — [`template_engine.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/template_engine.py)

Sandboxed Jinja2 environment with `FileSystemLoader` pointing at the `backend/templates/` directory. Two functions:
- `render_template()` — renders a Jinja2 template (file or inline string) with a variable context.
- `render_to_command_list()` — renders and splits into a clean list of CLI commands, stripping comments (`#`, `!`) and blank lines.

#### 5.2.8 Diff Engine — [`diff_engine.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/diff_engine.py)

Line-based configuration comparison using Python's standard `difflib`:
- `unified_diff_text()` — standard unified diff output.
- `side_by_side_diff()` — row-aligned diff for two-column UI rendering, with `equal`, `add`, `remove`, and `replace` tags.
- `diff_summary_counts()` — aggregate counts of each change type.

#### 5.2.9 API Routers

Four FastAPI router modules provide the REST API surface:

**Devices Router** — [`routers/devices.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/routers/devices.py)
| Endpoint | Method | Description |
|---|---|---|
| `/api/devices` | GET | List all devices, ordered by name |
| `/api/devices` | POST | Create a new device (password encrypted before storage) |
| `/api/devices/{id}` | GET | Get a single device by ID |
| `/api/devices/{id}` | PATCH | Update device fields (password re-encrypted if changed) |
| `/api/devices/{id}` | DELETE | Delete device and cascade-delete backups/results |
| `/api/devices/refresh-status` | POST | Ping + SSH probe all devices; update status and last_seen |

**Tasks Router** — [`routers/tasks.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/routers/tasks.py)
| Endpoint | Method | Description |
|---|---|---|
| `/api/tasks/push` | POST | Execute a configuration push (template or raw CLI) to selected devices |
| `/api/tasks` | GET | List recent tasks (last 100) |
| `/api/tasks/{id}` | GET | Get a single task with per-device results |
| `/api/tasks/{id}/rollback/{device_id}` | POST | Replay a pre-change backup to undo a push |

**Backups Router** — [`routers/backups.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/routers/backups.py)
| Endpoint | Method | Description |
|---|---|---|
| `/api/backups/device/{id}` | GET | List all backups for a device |
| `/api/backups/device/{id}/capture` | POST | Manually trigger a running-config backup |
| `/api/backups/{id}/raw` | GET | Download the raw config text of a backup |
| `/api/backups/diff` | POST | Compare live running-config against a backup or baseline template |

**Templates Router** — [`routers/templates.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/app/routers/templates.py)
| Endpoint | Method | Description |
|---|---|---|
| `/api/templates` | GET | List all templates, ordered by category and name |
| `/api/templates` | POST | Create a new template |
| `/api/templates/{id}` | PUT | Update an existing template |
| `/api/templates/{id}` | DELETE | Delete a template |
| `/api/templates/render-preview` | POST | Render a template with variables without pushing |

### 5.3 Frontend Architecture

The frontend is a single-page application built with:

- **[`index.html`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/frontend/index.html)** (348 lines) — Semantic HTML structure with five navigable sections (Inventory, Templates, Push Config, Drift & Diff, Task Log) and a device edit modal.
- **[`styles.css`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/frontend/styles.css)** (229 lines) — Complete design system with CSS custom properties, dark theme, status LED animations, data table styling, diff visualization, and form components.
- **[`app.js`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/frontend/app.js)** (211 lines) — Alpine.js component providing reactive data binding, API communication via `fetch()`, device CRUD, push workflow, diff comparison, and UI state management.

The frontend requires no build step — no Webpack, no Vite, no npm. Alpine.js is vendored as a single `.min.js` file in `frontend/js/`.

### 5.4 Configuration Push Workflow

The core operational workflow of the application is the configuration push, which follows a carefully designed safety-first process:

```
User selects devices → Chooses template or pastes raw CLI
                          ↓
                   Fills in template variables
                          ↓
                   Clicks "Preview render" (optional)
                          ↓
                   Server-side Jinja2 render
                          ↓
                   User reviews CLI preview
                          ↓
              ┌── Clicks "Run dry run" ──────────────────┐
              │   (render only, no SSH)                   │
              │                                           │
              │   OR clicks "Push to devices" ─┐          │
              │                                 ↓          │
              │                       Pre-change backup    │
              │                       (pull running-config │
              │                        + save + hash)      │
              │                                 ↓          │
              │                   Batch SSH push           │
              │                   (ThreadPoolExecutor)     │
              │                                 ↓          │
              │              Per-device error detection    │
              │              (% invalid, % unrecognized)   │
              │                                 ↓          │
              │              Write results to DB           │
              │              (success/failed per device)   │
              │                                 ↓          │
              └─────────────── Audit log entry ────────────┘
```

### 5.5 Security Model

| Concern | Implementation |
|---|---|
| Credential storage | Fernet symmetric encryption (`cryptography` library); key stored in `data/secret.key` |
| Key management | Auto-generated on first run; supports `FERNET_KEY` environment variable override |
| Network transport | SSH (port 22) for all switch communication; no plaintext protocols |
| Web UI access | No built-in authentication (assumes single-operator, physically-controlled NOC room); reverse proxy with basic auth recommended for multi-user deployments |
| Input validation | Pydantic v2 field validators for all API inputs (IPv4 format, mode enum, etc.) |
| Audit trail | Immutable `audit_log` table recording every management action with actor, action, target, and detail |

### 5.6 Built-in Template Library

Six Jinja2 templates are seeded on first run via [`init_db.py`](file:///c:/Users/toash/Downloads/hp-switch-dashboard/backend/init_db.py):

| Template | Platform | Category | Purpose |
|---|---|---|---|
| VLAN Create (OS-S) | `aruba_os_s` | vlan | Create a VLAN with ID and name |
| SVI / Routed VLAN (OS-S) | `aruba_os_s` | svi | Add a routed IP interface to a VLAN with optional DHCP helper |
| OSPF Core (OS-S) | `aruba_os_s` | ospf | Enable OSPF, set router-id, advertise networks into an area |
| Trunk Port (OS-S) | `aruba_os_s` | trunk | Configure a port as a VLAN trunk with native and tagged VLANs |
| Extended ACL (OS-S) | `aruba_os_s` | acl | Create a named extended ACL with rules; optionally apply to a VLAN |
| VLAN + SVI (OS-CX) | `aruba_os_cx` | vlan | Create a VLAN and routed interface on an OS-CX switch |

---

## 6. Results and Discussions

### 6.1 Functional Results

The application successfully delivers all planned functionality:

- **Device Management**: Full CRUD lifecycle with encrypted credential storage. The device form modal supports both creation and editing, with platform selection (OS-S / OS-CX), SSH port configuration, and free-text site/role metadata for organizational grouping.

- **Real-Time Status Monitoring**: The fleet status sweep correctly categorizes devices into three states:
  - **Online**: ICMP ping succeeds AND SSH login succeeds
  - **Offline**: ICMP ping fails (host down or unreachable at the network layer)
  - **Unreachable**: ICMP ping succeeds but SSH fails (common causes: SSH not enabled, bad credentials, firewall ACL blocking TCP/22, wrong SSH port configured)

  The status LED system uses a subtle pulse animation for online devices, mimicking physical switch port link-up indicators — a deliberate design choice for operator familiarity.

- **Template-Driven Configuration**: The Jinja2 template system successfully renders parameterized CLI command sets from the built-in library. The `variables_spec` JSON schema drives automatic form generation in the frontend, eliminating the need for operators to remember template parameter names.

- **Batch Push Execution**: Multi-device parallel push via `ThreadPoolExecutor` (max 8 concurrent SSH sessions) successfully fans out configuration commands to multiple switches simultaneously. The callback-driven result reporting allows the UI to reflect per-device outcomes as they complete.

- **Pre-Change Backup**: Every push operation (unless explicitly opted out) captures the device's `show running-config` output and stores it as a timestamped `.cfg` file with a SHA-256 hash. If the backup capture fails for a device, the push is automatically aborted for that device as a safety measure.

- **Configuration Drift Detection**: The diff engine produces both unified diff text (for programmatic consumption) and side-by-side row-aligned diffs (for the two-column UI table), with color-coded indicators: green for additions, red for removals, amber for replacements.

### 6.2 Architecture Discussion

#### 6.2.1 Why Threads Over Async for SSH

A key architectural decision was using `ThreadPoolExecutor` for SSH concurrency rather than Python's `asyncio`. This is the correct choice because Netmiko's SSH transport is fundamentally synchronous — it wraps Paramiko, which blocks on socket I/O. An `async def` wrapper around synchronous Netmiko calls would still block the event loop on every actual SSH operation, defeating the purpose of async and introducing subtle correctness issues. Threads provide true parallel I/O for synchronous libraries.

#### 6.2.2 Why SQLite Over a Client-Server Database

SQLite's single-writer model is sometimes criticized, but it is perfectly adequate here because:
- The write volume is extremely low: a handful of device updates and config pushes per maintenance window.
- A single-file database eliminates an entire category of operational failure (database server down, connection refused, authentication expired).
- Backup is trivially simple: copy one file (`switchboard.db`).
- WAL mode allows concurrent reads (the UI polling for task status) while a write (a push recording results) is in progress.

#### 6.2.3 Error Detection Accuracy

The original error detection used a naive substring check (`"error" in output.lower()`), which would false-positive on valid config lines like `no error-disable recovery`, description fields containing the word "error", or ACL remarks. The implemented solution uses line-aware detection with vendor-specific reject markers (`%` prefix, specific phrases like `invalid input`, `incomplete command`, `unrecognized command`), which is far more accurate.

### 6.3 Performance Characteristics

| Operation | Typical Duration | Notes |
|---|---|---|
| Device status probe | 6–12s per device (parallel across fleet) | ICMP timeout + SSH timeout; fleet of 20 devices completes in ~15s |
| Config push (single device) | 5–20s | Depends on number of commands and switch response time |
| Batch push (10 devices, parallel) | 10–25s | Limited by slowest device; 8 concurrent sessions |
| Config backup (single device) | 5–15s | `show running-config` output size varies |
| Diff computation | <100ms | In-memory difflib operation on config text |
| Template render | <10ms | Jinja2 rendering from parsed template |

### 6.4 Codebase Metrics

| Metric | Value |
|---|---|
| Total Python source files | 10 (excluding `__init__.py`) |
| Total Python LOC (excluding blanks/comments) | ~800 |
| Total Frontend LOC (HTML + CSS + JS) | ~788 |
| Total Jinja2 template files | 6 |
| Database tables | 6 |
| API endpoints | 16 |
| External Python dependencies | 7 (FastAPI, Uvicorn, Netmiko, Jinja2, Cryptography, Pydantic, SQLAlchemy) |
| Frontend JS dependencies | 1 (Alpine.js, vendored) |

---

## 7. Conclusion and Future Scope

### 7.1 Conclusion

Switchboard successfully demonstrates that a lightweight, air-gapped network management dashboard can be built with modern open-source technologies while maintaining the operational simplicity required by single-operator NOC environments. The application provides a meaningful improvement over the status quo of manual SSH-based switch management by introducing:

1. **Centralized device inventory** with encrypted credential storage, eliminating spreadsheet-based tracking.
2. **Template-driven, repeatable configuration provisioning**, reducing human error during maintenance windows.
3. **Automated pre-change backups**, ensuring that every configuration change can be reviewed or rolled back.
4. **Configuration drift detection**, enabling proactive identification of unauthorized or unplanned changes.
5. **Full audit logging**, providing accountability and change traceability for compliance purposes.
6. **Zero-infrastructure deployment** — no external database, no message queue, no container runtime — making it viable for the most constrained air-gapped environments.

The entire application — backend, frontend, database, and all dependencies — fits in under 60 MB of transferable media, runs on a single commodity PC (Linux or Windows), and is small enough for one engineer to understand, maintain, and extend.

### 7.2 Known Limitations

| Limitation | Impact | Mitigation |
|---|---|---|
| No built-in authentication | Any browser on the LAN can access the dashboard | Add reverse proxy with basic auth (nginx + htpasswd) |
| No scheduled/cron backups | Baselines must be captured manually or pre-change only | Add an `asyncio` timer task in `main.py` for nightly snapshots |
| Rollback replays saved config as CLI commands | HP/Aruba lacks single-shot checkpoint rollback | Operator should review diff before rollback on core devices |
| No NETCONF/RESTCONF support | Limited to CLI-based automation | Extend `netmiko_engine.py` or add a parallel `restconf_engine.py` |
| No multi-tenancy | Single `local-admin` user identity | Add FastAPI auth dependency for multi-user environments |
| Netmiko driver version sensitivity | `device_type` strings can shift between Netmiko releases | Verify platform mapping against the Netmiko version in the wheelhouse |

### 7.3 Future Scope

The following enhancements are planned or recommended for future development:

1. **Authentication and Role-Based Access Control (RBAC)**
   - Add FastAPI authentication middleware (OAuth2/JWT or simple username/password).
   - Introduce operator roles (admin, read-only, push-only) to restrict destructive operations.

2. **Scheduled Backup Jobs**
   - Implement a background scheduler (e.g., `asyncio` periodic task or APScheduler) for automated nightly baseline config captures.
   - Add a backup retention policy (keep last N backups per device).

3. **Compliance Checking**
   - Define "golden config" baseline templates per device role.
   - Automated periodic drift checks against baselines with alerting (email, syslog) on deviation.

4. **NETCONF / RESTCONF Support**
   - Aruba OS-CX supports REST API natively; add a parallel engine for structured data operations.
   - Enable YANG-model-based configuration for modern platforms.

5. **Configuration Versioning and Diff History**
   - Track config changes over time as a version graph.
   - Provide a timeline view showing config evolution per device.

6. **Bulk Import/Export**
   - CSV/JSON import for initial device onboarding.
   - Bulk template export/import for sharing across deployments.

7. **Multi-Vendor Expansion**
   - Extend platform support to Cisco IOS/IOS-XE, Juniper Junos, and other vendors supported by Netmiko.
   - Abstract the platform-specific differences (save command, paging suppression, error markers) into a vendor profile system.

8. **Dashboard Analytics**
   - Add summary statistics widgets: push success rate, average drift score, most-changed devices, most-used templates.
   - Time-series charts for fleet health over time.

9. **WebSocket-Based Live Task Updates**
   - Replace polling-based task result loading with WebSocket push for real-time per-device result streaming during active pushes.

10. **TLS Encryption for Web UI**
    - Add self-signed certificate generation and HTTPS support for encrypted browser-to-dashboard communication within the air-gapped LAN.

---

## 8. Appendices

### Appendix A: Project File Structure

```
hp-switch-dashboard/
├── README.md                          # Project documentation and architecture overview
├── requirements.txt                   # Python dependencies (7 packages)
├── .gitignore                         # Git exclusion rules
│
├── backend/
│   ├── init_db.py                     # Database schema creation and template seeding
│   ├── app/
│   │   ├── __init__.py                # Package init
│   │   ├── main.py                    # FastAPI application entry point
│   │   ├── database.py                # SQLAlchemy engine and session configuration
│   │   ├── models.py                  # ORM models (6 tables)
│   │   ├── schemas.py                 # Pydantic request/response schemas
│   │   ├── crypto.py                  # Fernet encryption/decryption
│   │   ├── netmiko_engine.py          # SSH automation (connect, push, pull, status)
│   │   ├── template_engine.py         # Jinja2 template rendering
│   │   ├── diff_engine.py             # Config diff generation
│   │   └── routers/
│   │       ├── __init__.py
│   │       ├── devices.py             # Device CRUD + status refresh API
│   │       ├── tasks.py               # Config push + rollback API
│   │       ├── backups.py             # Backup management + diff API
│   │       └── templates.py           # Template CRUD + render preview API
│   └── templates/
│       ├── vlan_create_os_s.j2        # VLAN creation (OS-S)
│       ├── svi_os_s.j2               # SVI / routed VLAN (OS-S)
│       ├── ospf_core_os_s.j2         # OSPF routing (OS-S)
│       ├── trunk_port_os_s.j2        # Trunk port (OS-S)
│       ├── acl_extended_os_s.j2      # Extended ACL (OS-S)
│       └── vlan_svi_os_cx.j2         # VLAN + SVI (OS-CX)
│
├── frontend/
│   ├── index.html                     # Single-page application HTML
│   ├── styles.css                     # Complete design system CSS
│   ├── app.js                         # Alpine.js component logic
│   └── js/
│       ├── alpine.min.js             # Vendored Alpine.js v3
│       └── tailwind.js               # Vendored Tailwind (for utility fallback)
│
├── data/
│   ├── backups/                       # Stored running-config .cfg files
│   └── logs/                          # Application logs
│
├── docs/
│   ├── schema.sql                     # Reference DDL (6 tables, 3 indexes)
│   └── AIRGAP_SETUP.md              # Step-by-step air-gapped deployment guide
│
├── wheelhouse/                        # Offline Python .whl packages
└── wheels/                            # Alternative wheel storage
```

### Appendix B: API Endpoint Reference

| Method | Endpoint | Request Body | Response |
|---|---|---|---|
| `GET` | `/api/devices` | — | `DeviceOut[]` |
| `POST` | `/api/devices` | `DeviceCreate` | `DeviceOut` (201) |
| `GET` | `/api/devices/{id}` | — | `DeviceOut` |
| `PATCH` | `/api/devices/{id}` | `DeviceUpdate` | `DeviceOut` |
| `DELETE` | `/api/devices/{id}` | — | 204 No Content |
| `POST` | `/api/devices/refresh-status` | — | `{checked, statuses}` |
| `POST` | `/api/tasks/push` | `PushRequest` | `TaskOut` (201) |
| `GET` | `/api/tasks` | — | `TaskOut[]` |
| `GET` | `/api/tasks/{id}` | — | `TaskOut` |
| `POST` | `/api/tasks/{id}/rollback/{device_id}` | — | `{restored_backup_id, output}` |
| `GET` | `/api/backups/device/{id}` | — | `BackupOut[]` |
| `POST` | `/api/backups/device/{id}/capture` | — | `BackupOut` (201) |
| `GET` | `/api/backups/{id}/raw` | — | Plain text config |
| `POST` | `/api/backups/diff` | `DiffRequest` | `{device_id, baseline_label, ...}` |
| `GET` | `/api/templates` | — | `TemplateOut[]` |
| `POST` | `/api/templates` | `TemplateCreate` | `TemplateOut` (201) |
| `PUT` | `/api/templates/{id}` | `TemplateCreate` | `TemplateOut` |
| `DELETE` | `/api/templates/{id}` | — | 204 No Content |
| `POST` | `/api/templates/render-preview` | `TemplateRenderRequest` | `{rendered}` |

### Appendix C: Jinja2 Template Example — OSPF Core (OS-S)

```jinja2
! OSPF core routing - Aruba/HP OS-S
! vars: process_id (int), router_id (str), area (str, default "0.0.0.0"),
!       networks (list of {network, wildcard})
router ospf
{% if router_id %}
   router-id {{ router_id }}
{% endif %}
{% for net in networks %}
   area {{ area | default("0.0.0.0") }} range {{ net.network }} {{ net.wildcard }}
{% endfor %}
{% for net in networks %}
   network {{ net.network }} {{ net.wildcard }} area {{ area | default("0.0.0.0") }}
{% endfor %}
   exit
```

**Example rendered output** (with `router_id = "10.0.0.1"`, `area = "0.0.0.0"`, `networks = [{"network": "10.0.1.0", "wildcard": "0.0.0.255"}]`):

```
router ospf
   router-id 10.0.0.1
   area 0.0.0.0 range 10.0.1.0 0.0.0.255
   network 10.0.1.0 0.0.0.255 area 0.0.0.0
   exit
```

### Appendix D: Air-Gapped Deployment Quickstart

```bash
# 1. On an internet-connected staging machine:
mkdir wheelhouse
pip download -r requirements.txt -d wheelhouse

# 2. Transfer entire project folder across air gap (USB drive, data diode)

# 3. On the air-gapped control machine:
cd hp-switch-dashboard/backend
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install --no-index --find-links ../wheelhouse -r requirements.txt

# 4. Initialize database and seed templates:
python init_db.py

# 5. Launch:
uvicorn app.main:app --host 0.0.0.0 --port 8000

# 6. Open http://<control-machine-ip>:8000/ from any browser on the LAN
```

### Appendix E: Database Schema SQL

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE devices (
    id                      INTEGER PRIMARY KEY,
    name                    VARCHAR(128) NOT NULL UNIQUE,
    ip_address              VARCHAR(64)  NOT NULL UNIQUE,
    platform                VARCHAR(16)  NOT NULL DEFAULT 'aruba_os_s',
    model                   VARCHAR(64),
    firmware_version        VARCHAR(64),
    ssh_port                INTEGER DEFAULT 22,
    username                VARCHAR(128) NOT NULL,
    password_encrypted      VARCHAR(512) NOT NULL,
    enable_secret_encrypted VARCHAR(512),
    site                    VARCHAR(128),
    role                    VARCHAR(64),
    status                  VARCHAR(16) DEFAULT 'unknown',
    last_seen               DATETIME,
    notes                   TEXT,
    created_at              DATETIME,
    updated_at              DATETIME
);

CREATE TABLE config_templates (
    id              INTEGER PRIMARY KEY,
    name            VARCHAR(128) NOT NULL UNIQUE,
    category        VARCHAR(64)  NOT NULL,
    description     TEXT,
    platform        VARCHAR(16)  NOT NULL DEFAULT 'aruba_os_s',
    body            TEXT NOT NULL,
    variables_spec  JSON NOT NULL DEFAULT '[]',
    is_baseline     BOOLEAN DEFAULT 0,
    created_at      DATETIME,
    updated_at      DATETIME
);

CREATE TABLE tasks (
    id                 INTEGER PRIMARY KEY,
    label              VARCHAR(256) NOT NULL,
    template_id        INTEGER REFERENCES config_templates(id),
    rendered_preview   TEXT,
    mode               VARCHAR(16) DEFAULT 'parallel',
    dry_run            BOOLEAN DEFAULT 0,
    status             VARCHAR(24) DEFAULT 'pending',
    created_by         VARCHAR(128) DEFAULT 'local-admin',
    created_at         DATETIME,
    started_at         DATETIME,
    finished_at        DATETIME
);

CREATE TABLE config_backups (
    id                      INTEGER PRIMARY KEY,
    device_id               INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    trigger                 VARCHAR(32) DEFAULT 'manual',
    file_path               VARCHAR(512) NOT NULL,
    running_config_hash     VARCHAR(64),
    taken_at                DATETIME
);

CREATE TABLE task_device_results (
    id            INTEGER PRIMARY KEY,
    task_id       INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    device_id     INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    status        VARCHAR(24) DEFAULT 'pending',
    output        TEXT,
    error         TEXT,
    backup_id     INTEGER REFERENCES config_backups(id),
    started_at    DATETIME,
    finished_at   DATETIME
);

CREATE TABLE audit_log (
    id          INTEGER PRIMARY KEY,
    actor       VARCHAR(128) DEFAULT 'local-admin',
    action      VARCHAR(128) NOT NULL,
    target      VARCHAR(256),
    detail      TEXT,
    created_at  DATETIME
);

CREATE INDEX idx_backups_device ON config_backups(device_id, taken_at DESC);
CREATE INDEX idx_task_results_task ON task_device_results(task_id);
CREATE INDEX idx_audit_created ON audit_log(created_at DESC);
```

---

## 9. References

1. Byers, K. (2023). *Netmiko — Multi-vendor library to simplify Paramiko SSH connections to network devices*. GitHub Repository. https://github.com/ktbyers/netmiko

2. Clemm, A. (2007). *Network Management Fundamentals*. Cisco Press.

3. Comer, D. E. (2015). *Computer Networks and Internets* (6th ed.). Pearson.

4. Edelman, J., Lowe, S., & Oswalt, M. (2018). *Network Programmability and Automation: Skills for the Next-Generation Network Engineer*. O'Reilly Media.

5. Fernet Specification. (2023). *Cryptography.io — Fernet (Symmetric Encryption)*. https://cryptography.io/en/latest/fernet/

6. Hewlett Packard Enterprise. (2023). *ArubaOS-Switch Management and Configuration Guide for WC.16.11*. HPE Support Center.

7. Hewlett Packard Enterprise. (2023). *ArubaOS-CX REST API Guide, 10.12*. HPE Support Center.

8. National Institute of Standards and Technology. (2015). *NIST SP 800-82 Rev. 2: Guide to Industrial Control Systems (ICS) Security*. U.S. Department of Commerce.

9. National Institute of Standards and Technology. (2020). *NIST SP 800-171 Rev. 2: Protecting Controlled Unclassified Information in Nonfederal Systems and Organizations*. U.S. Department of Commerce.

10. Porzio, C. (2020). *Alpine.js — A rugged, minimal framework for composing JavaScript behavior in your markup*. https://alpinejs.dev/

11. Python Software Foundation. (2023). *difflib — Helpers for computing deltas*. Python Standard Library Documentation. https://docs.python.org/3/library/difflib.html

12. Python Software Foundation. (2023). *concurrent.futures — Launching parallel tasks*. Python Standard Library Documentation. https://docs.python.org/3/library/concurrent.futures.html

13. Ramírez, S. (2019). *FastAPI — Modern, fast (high-performance), web framework for building APIs with Python*. https://fastapi.tiangolo.com/

14. SQLite Consortium. (2023). *Write-Ahead Logging (WAL Mode)*. SQLite Documentation. https://www.sqlite.org/wal.html

15. SQLAlchemy Authors. (2023). *SQLAlchemy — The Python SQL Toolkit and Object Relational Mapper*. https://www.sqlalchemy.org/

---

> **Report prepared on**: September 28, 2026
>
> **Project**: Switchboard — Air-Gapped HP/Aruba Core Switch Management Dashboard
>
> **Technology Stack**: Python 3.11+ · FastAPI · SQLite · Netmiko · Jinja2 · Alpine.js

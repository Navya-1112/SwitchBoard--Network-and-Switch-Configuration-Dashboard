# Switchboard – Centralized Network Switch Management & Configuration Dashboard

## 1. Project Overview

Switchboard is a centralized network switch management and configuration automation dashboard designed to simplify the administration and monitoring of multiple HP/Aruba network switches through a unified web-based interface.

The application integrates network automation, SSH-based device communication, configuration management, and real-time device status monitoring. It enables network administrators to manage devices, execute configuration tasks, maintain configuration backups, and identify configuration differences from a centralized control dashboard.

Built using Python, FastAPI, Netmiko, and SQLite, the system follows a modular architecture that combines backend APIs, network automation components, configuration templates, and a lightweight frontend.

The application is designed to support offline and air-gapped network environments where external internet connectivity is unavailable or restricted.

## 2. Key Features

### Network Device Management
- Centralized inventory and management of multiple network switches.
- Device registration, modification, and removal.
- Device reachability and SSH connectivity verification.
- Device status monitoring and device-specific error reporting.

### Network Configuration Automation
- SSH-based communication with network switches using Netmiko.
- Automated configuration deployment across multiple devices.
- Support for sequential and batch configuration execution.
- Configuration preview before deployment.
- Dry-run execution to validate rendered commands without modifying devices.

### Configuration Template Management
- Jinja2-based dynamic configuration template rendering.
- Reusable templates for common network configuration operations.
- Support for VLAN, SVI, trunk port, OSPF, and ACL configuration templates.
- Dynamic configuration generation using user-provided variables.

### Configuration Backup and Comparison
- Manual and pre-deployment configuration backups.
- Comparison of existing configurations against stored backups or templates.
- Configuration difference visualization.
- Configuration restoration using previously captured backups.

### Task Monitoring and Audit Logging
- Monitoring of configuration deployment tasks.
- Per-device execution results and error reporting.
- Task history and execution status tracking.
- Audit logs for important device and configuration operations.

## 3. Technology Stack

| Component | Technologies |
|---|---|
| Programming Language | Python |
| Backend Framework | FastAPI |
| Network Automation | Netmiko, Paramiko |
| Communication Protocol | SSH |
| Database | SQLite |
| ORM | SQLAlchemy |
| Configuration Templating | Jinja2 |
| Data Validation | Pydantic |
| Frontend | HTML, CSS, JavaScript |
| Frontend Interactivity | Alpine.js |
| Credential Encryption | Cryptography (Fernet) |
| Server | Uvicorn |

## 4. System Architecture

Switchboard follows a centralized architecture consisting of the following components:

**Frontend Layer:** Provides a web-based dashboard for device inventory, connectivity monitoring, configuration management, task execution, and configuration comparison.

**Backend Layer:** Built using FastAPI, it handles API requests, business logic, device management, and communication between the frontend and network automation components.

**Network Automation Layer:** Uses Netmiko and SSH to establish connections with network switches, execute configuration commands, retrieve running configurations, and perform connectivity checks.

**Configuration Management Layer:** Uses Jinja2 templates to generate network configuration commands and supports configuration previews, backups, comparisons, and restoration.

**Database Layer:** Uses SQLite and SQLAlchemy to maintain device information, configuration templates, task records, backup metadata, and audit logs.

## 5. Project Structure

```text
hp-switch-dashboard/
│
├── backend/
│   ├── app/
│   │   ├── routers/
│   │   │   ├── devices.py
│   │   │   ├── tasks.py
│   │   │   ├── backups.py
│   │   │   └── templates.py
│   │   │
│   │   ├── crypto.py
│   │   ├── database.py
│   │   ├── diff_engine.py
│   │   ├── main.py
│   │   ├── models.py
│   │   ├── netmiko_engine.py
│   │   ├── schemas.py
│   │   └── template_engine.py
│   │
│   ├── templates/
│   └── init_db.py
│
├── frontend/
│   ├── index.html
│   ├── app.js
│   ├── styles.css
│   └── js/
│
├── data/
├── docs/
│   ├── AIRGAP_SETUP.md
│   └── schema.sql
│
└── requirements.txt
```

## 6. Installation and Execution

### Prerequisites
- Python 3.11 or later.
- pip package manager.
- Access to the network switches for which management is authorized.
- SSH connectivity to the configured devices.

### Step 1: Clone the Repository

```bash
git clone <repository-url>
cd hp-switch-dashboard
```

### Step 2: Create a Virtual Environment

```bash
python -m venv .venv
```

Activate it:

Windows:
```bash
.venv\Scripts\activate
```

Linux:
```bash
source .venv/bin/activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Initialize the Database

```bash
cd backend
python init_db.py
```

### Step 5: Start the Application

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Step 6: Access the Dashboard

Open the following address in your browser:

```text
http://127.0.0.1:8000/
```

For offline deployment instructions, refer to `docs/AIRGAP_SETUP.md`.

## 7. Security Considerations

- SSH-based communication for network device management.
- Fernet-based encryption for stored device passwords and enable secrets.
- Local credential encryption key management.
- Controlled execution of network configuration operations through the backend.

**Deployment note:** The current version does not implement dashboard-level user authentication. Additional access controls should be implemented before deployment in a shared or production environment.

## 8. Project Objective

The primary objective of Switchboard is to simplify network infrastructure administration by integrating device management, network automation, configuration deployment, monitoring, and backup management into a centralized platform.

The system aims to reduce repetitive manual operations, improve configuration visibility, and provide a structured approach to managing multiple network switches.

## 9. Future Enhancements

- Role-based access control and dashboard authentication.
- Scheduled configuration backups.
- Enhanced network monitoring and alerting.
- Extended vendor and device platform support.
- Advanced configuration validation and change tracking.

---

**Note:** This repository should contain only authorized, sanitized project materials. No confidential infrastructure information, real device credentials, or restricted network configurations should be published.

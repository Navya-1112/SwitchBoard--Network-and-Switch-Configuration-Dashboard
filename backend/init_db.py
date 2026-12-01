"""
Run once after install:

    python init_db.py

Creates the SQLite schema and seeds the built-in Jinja2 template library
from backend/templates/*.j2 so the dashboard isn't empty on first login.
Safe to re-run — seeding is skipped for templates that already exist by name.
"""
from pathlib import Path
from app.database import Base, engine, SessionLocal
from app import models
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
SEED_TEMPLATES = [
    dict(
        name="VLAN Create (OS-S)", category="vlan", platform="aruba_os_s",
        file="vlan_create_os_s.j2",
        description="Create a VLAN with a name on an Aruba/HP OS-S switch.",
        variables_spec=[
            {"name": "vlan_id", "label": "VLAN ID", "type": "number", "required": True},
            {"name": "vlan_name", "label": "VLAN Name", "type": "text", "required": True},
        ],
    ),
    dict(
        name="SVI / Routed VLAN (OS-S)", category="svi", platform="aruba_os_s",
        file="svi_os_s.j2",
        description="Add a routed IP interface to an existing VLAN and enable IP routing.",
        variables_spec=[
            {"name": "vlan_id", "label": "VLAN ID", "type": "number", "required": True},
            {"name": "ip_address", "label": "IP Address", "type": "text", "required": True},
            {"name": "subnet_mask", "label": "Subnet Mask", "type": "text", "required": True,
             "help_text": "e.g. 255.255.255.0"},
            {"name": "helper_address", "label": "DHCP Helper Address", "type": "text", "required": False},
        ],
    ),
    dict(
        name="OSPF Core (OS-S)", category="ospf", platform="aruba_os_s",
        file="ospf_core_os_s.j2",
        description="Enable OSPF and advertise one or more networks into an area.",
        variables_spec=[
            {"name": "router_id", "label": "Router ID", "type": "text", "required": False},
            {"name": "area", "label": "OSPF Area", "type": "text", "required": False, "default": "0.0.0.0"},
            {"name": "networks", "label": "Networks (JSON list of {network, wildcard})", "type": "list", "required": True},
        ],
    ),
    dict(
        name="Trunk Port (OS-S)", category="trunk", platform="aruba_os_s",
        file="trunk_port_os_s.j2",
        description="Configure a port as a VLAN trunk with a native VLAN and tagged VLAN set.",
        variables_spec=[
            {"name": "port", "label": "Port", "type": "text", "required": True, "help_text": "e.g. 24 or A1"},
            {"name": "native_vlan", "label": "Native VLAN", "type": "number", "required": True},
            {"name": "tagged_vlans", "label": "Tagged VLANs", "type": "text", "required": True,
             "help_text": "e.g. 10,20,30 or 10-30"},
        ],
    ),
    dict(
        name="Extended ACL (OS-S)", category="acl", platform="aruba_os_s",
        file="acl_extended_os_s.j2",
        description="Create a named extended ACL and optionally apply it to a VLAN.",
        variables_spec=[
            {"name": "acl_name", "label": "ACL Name", "type": "text", "required": True},
            {"name": "rules", "label": "Rules (JSON list of {action, protocol, src, dst, extra})", "type": "list", "required": True},
            {"name": "apply_to_vlan", "label": "Apply to VLAN", "type": "number", "required": False},
            {"name": "apply_direction", "label": "Direction", "type": "select", "required": False,
             "options": ["in", "out"], "default": "in"},
        ],
    ),
    dict(
        name="VLAN + SVI (OS-CX)", category="vlan", platform="aruba_os_cx",
        file="vlan_svi_os_cx.j2",
        description="Create a VLAN and routed interface on an Aruba OS-CX switch.",
        variables_spec=[
            {"name": "vlan_id", "label": "VLAN ID", "type": "number", "required": True},
            {"name": "vlan_name", "label": "VLAN Name", "type": "text", "required": True},
            {"name": "ip_address", "label": "IP Address", "type": "text", "required": True},
            {"name": "prefix_len", "label": "Prefix Length", "type": "number", "required": True, "default": 24},
        ],
    ),
]
def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing_names = {t.name for t in db.query(models.ConfigTemplate.name).all()}
        added = 0
        for spec in SEED_TEMPLATES:
            if spec["name"] in existing_names:
                continue
            body = (TEMPLATES_DIR / spec["file"]).read_text(encoding="utf-8")
            tmpl = models.ConfigTemplate(
                name=spec["name"],
                category=spec["category"],
                description=spec["description"],
                platform=spec["platform"],
                body=body,
                variables_spec=spec["variables_spec"],
                is_baseline=False,
            )
            db.add(tmpl)
            added += 1
        db.commit()
        print(f"Database ready. Seeded {added} new template(s) (skipped {len(SEED_TEMPLATES) - added} already present).")
    finally:
        db.close()
if __name__ == "__main__":
    main()
from __future__ import annotations

import logging
import subprocess
import platform as py_platform
import hashlib
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Optional, List, Dict, Callable

from netmiko import ConnectHandler
from netmiko.exceptions import (
    NetmikoTimeoutException,
    NetmikoAuthenticationException,
)

log = logging.getLogger("switchboard.netmiko_engine")

# --- FIX (Issue 2.1): "aruba_os" is Netmiko's driver for Aruba OS *mobility
# controllers* (WLAN controllers), NOT for ArubaOS-S/ProCurve switches.
# Using it against an OS-S switch means send_config_set()/session_preparation()
# run controller-specific logic (different paging command, different prompt
# handling) against a switch CLI that doesn't match it, which is a common
# cause of hangs/timeouts on an otherwise perfectly reachable switch.
# The correct driver for ArubaOS-S / HP ProCurve-lineage switches is
# "hp_procurve" (aliases: "aruba_procurve", "aruba_osswitch").
PLATFORM_MAP = {
    "aruba_os_s": "hp_procurve",    # HP/Aruba OS-S, ProCurve CLI lineage
    "aruba_os_cx": "aruba_aoscx",   # Aruba OS-CX
}

MAX_WORKERS = 8  # cap concurrent SSH sessions; tune to control panel host resources

# Timeouts used for the lightweight "is it there" probe in check_device_status.
# Kept short and separate from the timeouts used for real config pushes/pulls,
# so a single slow/dead device doesn't stall a fleet-wide status refresh.
PROBE_CONN_TIMEOUT = 6
PROBE_AUTH_TIMEOUT = 6
PROBE_BANNER_TIMEOUT = 6

# Timeouts for actual config work (push/pull), where we'd rather wait than
# false-negative on a switch that's just slow to send its MOTD banner.
WORK_CONN_TIMEOUT = 20
WORK_AUTH_TIMEOUT = 20
WORK_BANNER_TIMEOUT = 20


@dataclass
class DeviceConn:
    id: int
    name: str
    ip_address: str
    platform: str          # our internal enum value, e.g. "aruba_os_s"
    ssh_port: int
    username: str
    password: str            # already decrypted by the caller
    enable_secret: Optional[str] = None


@dataclass
class ExecResult:
    device_id: int
    success: bool
    output: str = ""
    error: str = ""
    started_at: Optional[dt.datetime] = None
    finished_at: Optional[dt.datetime] = None


def _netmiko_kwargs(dev: DeviceConn, fast_probe: bool = False) -> dict:
    """Build the kwargs dict Netmiko's ConnectHandler expects.

    FIX: the original referenced a module-level/undefined `device` name
    instead of the `dev` parameter, which raised a NameError on every
    single call. Because every caller wraps ConnectHandler construction in
    `except Exception`, that NameError was silently swallowed and reported
    as a generic "unreachable" status or a generic push/pull failure —
    this alone explains a switch that pings fine and has SSH working being
    marked unreachable 100% of the time.
    """
    platform_val = getattr(dev, "platform", "")
    if hasattr(platform_val, "value"):
        platform_val = platform_val.value

    device_type = PLATFORM_MAP.get(platform_val, "hp_procurve")

    conn_timeout = PROBE_CONN_TIMEOUT if fast_probe else WORK_CONN_TIMEOUT
    auth_timeout = PROBE_AUTH_TIMEOUT if fast_probe else WORK_AUTH_TIMEOUT
    banner_timeout = PROBE_BANNER_TIMEOUT if fast_probe else WORK_BANNER_TIMEOUT

    return {
        "device_type": device_type,
        "host": getattr(dev, "ip_address", ""),
        "port": getattr(dev, "ssh_port", 22),
        "username": getattr(dev, "username", ""),
        "password": getattr(dev, "password", ""),
        "secret": getattr(dev, "enable_secret", "") or getattr(dev, "password", ""),
        "global_delay_factor": 2,
        "fast_cli": False,
        "conn_timeout": conn_timeout,
        "auth_timeout": auth_timeout,
        "banner_timeout": banner_timeout,
    }


def ping_host(ip_address: str, timeout_s: int = 2) -> bool:
    is_windows = py_platform.system().lower() == "windows"
    count_flag = "-n" if is_windows else "-c"
    timeout_flag = "-w" if is_windows else "-W"
    timeout_val = str(timeout_s * 1000) if is_windows else str(timeout_s)
    try:
        result = subprocess.run(
            ["ping", count_flag, "1", timeout_flag, timeout_val, ip_address],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout_s + 2,
        )
        return result.returncode == 0
    except Exception:
        return False


def check_device_status(dev: DeviceConn) -> str:
    """Ping, then SSH-probe. Returns 'offline' | 'online' | 'unreachable'.

    FIX (Issue 1.4): the original caught
    (NetmikoTimeoutException, NetmikoAuthenticationException, Exception) as
    a single tuple and returned the same "unreachable" string in every
    case, so a bad password and a genuinely dead SSH daemon were
    indistinguishable. This version still returns the same status string
    (the DeviceStatus enum in models.py only has 4 values, so we don't
    invent a 5th), but it now logs *why* per-device so `refresh-status`
    failures are diagnosable from the server console/log file instead of
    being a black box.
    """
    if not ping_host(dev.ip_address):
        log.info("device %s (%s): ICMP ping failed -> offline", dev.id, dev.ip_address)
        return "offline"

    try:
        conn = ConnectHandler(**_netmiko_kwargs(dev, fast_probe=True))
        conn.disconnect()
        return "online"
    except NetmikoAuthenticationException as exc:
        log.warning(
            "device %s (%s): ping OK, SSH authentication failed (bad username/password/enable "
            "secret, or local user not configured for SSH) -> unreachable: %s",
            dev.id, dev.ip_address, exc,
        )
        return "unreachable"
    except NetmikoTimeoutException as exc:
        log.warning(
            "device %s (%s): ping OK, SSH connection timed out (port 22 not open — "
            "'ip ssh' not enabled, no host key generated, ACL/firewall blocking TCP/22, "
            "or wrong ssh_port configured) -> unreachable: %s",
            dev.id, dev.ip_address, exc,
        )
        return "unreachable"
    except Exception as exc:
        log.warning(
            "device %s (%s): ping OK, SSH probe raised an unexpected error -> unreachable: %s",
            dev.id, dev.ip_address, exc,
        )
        return "unreachable"


def check_devices_status(devices: List[DeviceConn]) -> Dict[int, str]:
    results: Dict[int, str] = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_map = {pool.submit(check_device_status, d): d.id for d in devices}
        for future in as_completed(future_map):
            device_id = future_map[future]
            try:
                results[device_id] = future.result()
            except Exception:
                results[device_id] = "unreachable"
    return results


def pull_running_config(dev: DeviceConn) -> ExecResult:
    """Pull the running config and return it as an ExecResult.

    FIX (Issue 2.2): this previously returned a bare `str` (or blew up with
    a NameError from the `device`/`dev` mismatch before ever returning).
    Every caller — `tasks._take_backup()` and `routers/backups.diff_config()`
    — does `result.success` / `result.output` / `result.error`, which is a
    guaranteed AttributeError against a plain string. Wrapping the whole
    thing in ExecResult makes the return type match what every caller
    already assumes.
    """
    started = dt.datetime.utcnow()
    kwargs = _netmiko_kwargs(dev)

    try:
        net_connect = ConnectHandler(**kwargs)
    except Exception as exc:
        return ExecResult(
            device_id=dev.id,
            success=False,
            output="",
            error=f"Could not connect via SSH: {exc}",
            started_at=started,
            finished_at=dt.datetime.utcnow(),
        )

    try:
        if not net_connect.check_enable_mode():
            net_connect.enable()
        try:
            net_connect.send_command_timing("no page")
        except Exception:
            pass

        platform_val = getattr(dev, "platform", "")
        if hasattr(platform_val, "value"):
            platform_val = platform_val.value

        if "comware" in platform_val.lower():
            cmd = "display current configuration"
        else:
            cmd = "show running-config"

        config_text = net_connect.send_command(cmd, read_timeout=30)

        return ExecResult(
            device_id=dev.id,
            success=True,
            output=config_text,
            error="",
            started_at=started,
            finished_at=dt.datetime.utcnow(),
        )
    except Exception as exc:
        return ExecResult(
            device_id=dev.id,
            success=False,
            output="",
            error=str(exc),
            started_at=started,
            finished_at=dt.datetime.utcnow(),
        )
    finally:
        try:
            net_connect.disconnect()
        except Exception:
            pass


_ERROR_LINE_PREFIXES = ("%",)  # ArubaOS-S/CX error/warning lines start with "%"
_ERROR_PHRASES = (
    "invalid input",
    "incomplete command",
    "ambiguous command",
    "unrecognized command",
    "unrecognised command",
    "authorization failed",
    "command authorization failed",
)


def _output_has_error(output: str) -> bool:
    """Line-aware error detection.

    FIX: the original used `"error" in output.lower()`, a bare substring
    check that false-positives on entirely valid config lines (e.g.
    'no error-disable ...', a description containing the word "error", an
    ACL comment, etc.) and would have marked successful pushes as failed.
    This checks each line for the vendor's actual reject markers instead.
    """
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        lowered = stripped.lower()
        if stripped.startswith(_ERROR_LINE_PREFIXES):
            return True
        if any(phrase in lowered for phrase in _ERROR_PHRASES):
            return True
    return False


def push_config(dev: DeviceConn, config_lines: List[str]) -> ExecResult:
    """Push a list of config-mode commands and save the config.

    FIX (Issue 2.2 / broken function): the original body referenced
    `device` (undefined — should be the `dev` parameter),
    `config_commands` (undefined — should be the `config_lines`
    parameter), and constructed ExecResult with `started_st`/`finished_st`
    keyword arguments that don't exist on the dataclass (it defines
    `started_at`/`finished_at`). Every one of those is a NameError or
    TypeError raised before a result could ever be returned, so
    `batch_push()` / `tasks.push_task()` could never succeed.
    """
    started = dt.datetime.utcnow()
    kwargs = _netmiko_kwargs(dev)

    try:
        net_connect = ConnectHandler(**kwargs)
    except Exception as exc:
        return ExecResult(
            device_id=dev.id,
            success=False,
            output="",
            error=f"Could not connect via SSH: {exc}",
            started_at=started,
            finished_at=dt.datetime.utcnow(),
        )

    try:
        if not net_connect.check_enable_mode():
            net_connect.enable()
        try:
            net_connect.send_command_timing("no page")
        except Exception:
            pass

        output = net_connect.send_config_set(config_lines)

        try:
            if kwargs["device_type"] == "aruba_aoscx":
                save_out = net_connect.send_command("copy run start", read_timeout=20)
            else:
                save_out = net_connect.send_command("write memory", read_timeout=20)
            output += f"\n{save_out}"
        except Exception:
            pass

        has_error = _output_has_error(output)

        return ExecResult(
            device_id=dev.id,
            success=not has_error,
            output=output,
            error="Switch returned an error/reject marker — review output" if has_error else "",
            started_at=started,
            finished_at=dt.datetime.utcnow(),
        )

    except Exception as exc:
        return ExecResult(
            device_id=dev.id,
            success=False,
            output="",
            error=str(exc),
            started_at=started,
            finished_at=dt.datetime.utcnow(),
        )
    finally:
        try:
            net_connect.disconnect()
        except Exception:
            pass


def batch_push(
    devices: List[DeviceConn],
    config_lines: List[str],
    mode: str = "parallel",
    on_result: Optional[Callable[[ExecResult], None]] = None,
) -> List[ExecResult]:
    results: List[ExecResult] = []

    if mode == "sequential":
        for dev in devices:
            res = push_config(dev, config_lines)
            results.append(res)
            if on_result:
                on_result(res)
        return results

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_map = {pool.submit(push_config, d, config_lines): d for d in devices}
        for future in as_completed(future_map):
            dev = future_map[future]
            try:
                res = future.result()
            except Exception as exc:
                res = ExecResult(device_id=dev.id, success=False, error=str(exc))
            results.append(res)
            if on_result:
                on_result(res)
    return results


def config_hash(config_text: str) -> str:
    return hashlib.sha256(config_text.encode("utf-8")).hexdigest()

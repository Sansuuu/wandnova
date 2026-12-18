"""Startup check for the ViGEmBus virtual gamepad driver on Windows."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Optional

VIGEMBUS_DOWNLOAD_URL = "https://github.com/nefarius/ViGEmBus/releases/latest"
VIGEMBUS_WINGET_CMD = "winget install --id Nefarius.ViGEmBus -e"


@dataclass(frozen=True)
class DriverStatus:
    """Result of checking whether ViGEmBus is installed."""

    installed: bool
    version: Optional[str]
    details: str
    download_url: str = VIGEMBUS_DOWNLOAD_URL


def _read_registry_version() -> tuple[bool, Optional[str], str]:
    """Inspect Windows registry keys created by the ViGEmBus driver installer."""
    import winreg

    service_key_path = r"SYSTEM\CurrentControlSet\Services\ViGEmBus"
    has_service = False
    service_info = ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, service_key_path) as key:
            has_service = True
            try:
                image_path, _ = winreg.QueryValueEx(key, "ImagePath")
                service_info = f"Service registered ({image_path})"
            except OSError:
                service_info = "Service registered"
    except OSError:
        pass

    # Check Uninstall registry keys for an exact installed version string.
    version: Optional[str] = None
    uninstall_roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        ),
    ]
    for root, path in uninstall_roots:
        try:
            with winreg.OpenKey(root, path) as uninstall_key:
                index = 0
                while True:
                    try:
                        subkey_name = winreg.EnumKey(uninstall_key, index)
                        index += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(uninstall_key, subkey_name) as subkey:
                            display_name, _ = winreg.QueryValueEx(subkey, "DisplayName")
                            if "vigembus" in str(display_name).lower():
                                try:
                                    display_version, _ = winreg.QueryValueEx(
                                        subkey, "DisplayVersion"
                                    )
                                    version = str(display_version)
                                except OSError:
                                    version = None
                                has_service = True
                                if not service_info:
                                    service_info = str(display_name)
                                break
                    except OSError:
                        continue
        except OSError:
            continue
        if version:
            break

    return has_service, version, service_info


def check_vigembus() -> DriverStatus:
    """Detect whether the ViGEmBus driver is installed on Windows."""
    if sys.platform != "win32":
        return DriverStatus(
            installed=False,
            version=None,
            details="Non-Windows OS detected; ViGEmBus is only supported on Windows 10/11.",
        )

    sys_root = os.environ.get("SystemRoot", r"C:\Windows")
    driver_file = os.path.join(sys_root, "System32", "drivers", "ViGEmBus.sys")
    driver_exists = os.path.isfile(driver_file)

    has_reg, version, reg_details = _read_registry_version()

    if driver_exists and has_reg:
        detail = reg_details or f"Driver found at {driver_file}"
        return DriverStatus(installed=True, version=version, details=detail)

    if driver_exists:
        return DriverStatus(
            installed=True,
            version=version,
            details=f"Driver binary found at {driver_file}",
        )

    if has_reg:
        return DriverStatus(
            installed=True,
            version=version,
            details=f"{reg_details} (driver file not yet verified at {driver_file})",
        )

    return DriverStatus(
        installed=False,
        version=None,
        details="ViGEmBus driver was not detected in Windows services or System32\\drivers.",
    )


def print_vigembus_status(status: Optional[DriverStatus] = None) -> DriverStatus:
    """Check and print a clear human-readable ViGEmBus driver status banner."""
    if status is None:
        status = check_vigembus()

    if status.installed:
        ver_str = f" v{status.version}" if status.version else ""
        print(f"[OK] ViGEmBus driver detected{ver_str} - {status.details}")
    else:
        print("[WARNING] ViGEmBus driver is NOT installed!")
        print(f"          {status.details}")
        print("          Virtual Xbox 360 / DualShock 4 emulation (Phase 2) requires ViGEmBus.")
        print("          (Raw Input sniffing in Phase 1 still works without it.)")
        print(f"          Download: {status.download_url}")
        print(f"          Or install via winget: {VIGEMBUS_WINGET_CMD}")

    return status

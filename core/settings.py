"""Persistent user settings (config.json) and Windows startup registration."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

def _resolve_config_path() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "config.json"
    return Path(__file__).resolve().parent.parent / "config.json"


DEFAULT_CONFIG_PATH = _resolve_config_path()
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "WandNova"


@dataclass
class AppSettings:
    """User preferences persisted across WandNova launches."""

    last_profile: str = "profiles/default_gamepad.json"
    last_mode: str = "xbox360"
    dpad_as_left_stick: bool = False
    block_digits: bool = False
    block_keys: bool = False
    block_custom: bool = False
    custom_blocked_vks: list[int] = field(default_factory=list)
    mouse_speed: float = 14.0
    scroll_speed: float = 2.0
    auto_start_controller: bool = False
    minimize_to_tray: bool = False
    show_releases_log: bool = True
    show_unmapped_log: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        mode = str(data.get("last_mode", "xbox360")).strip().lower()
        if mode not in ("xbox360", "ds4", "laptop"):
            mode = "xbox360"
        raw_custom = data.get("custom_blocked_vks") or []
        clean_custom: list[int] = []
        if isinstance(raw_custom, list):
            for item in raw_custom:
                try:
                    vk = int(item, 16) if isinstance(item, str) else int(item)
                    if 0 < vk < 256 and vk not in clean_custom:
                        clean_custom.append(vk)
                except (ValueError, TypeError):
                    continue
        return cls(
            last_profile=str(data.get("last_profile") or "profiles/default_gamepad.json"),
            last_mode=mode,
            dpad_as_left_stick=bool(data.get("dpad_as_left_stick", False)),
            block_digits=bool(data.get("block_digits", False)),
            block_keys=bool(data.get("block_keys", False)),
            block_custom=bool(data.get("block_custom", False)),
            custom_blocked_vks=sorted(clean_custom),
            mouse_speed=max(2.0, min(50.0, float(data.get("mouse_speed", 14.0)))),
            scroll_speed=max(0.5, min(10.0, float(data.get("scroll_speed", 2.0)))),
            auto_start_controller=bool(data.get("auto_start_controller", False)),
            minimize_to_tray=bool(data.get("minimize_to_tray", False)),
            show_releases_log=bool(data.get("show_releases_log", True)),
            show_unmapped_log=bool(data.get("show_unmapped_log", True)),
        )


def load_settings(path: str | Path = DEFAULT_CONFIG_PATH) -> AppSettings:
    """Load saved settings, falling back gracefully to defaults if missing or corrupt."""
    file_path = Path(path)
    if not file_path.is_file():
        return AppSettings()
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppSettings()
        return AppSettings.from_dict(raw)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return AppSettings()


def save_settings(settings: AppSettings, path: str | Path = DEFAULT_CONFIG_PATH) -> Path:
    """Write AppSettings to disk as formatted JSON."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")
    return file_path


def get_app_launch_command() -> str:
    """Return the command line used for Windows auto-start."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    gui_script = Path(__file__).resolve().parent.parent / "gui.py"
    return f'"{sys.executable}" "{gui_script}"'


def is_startup_enabled() -> bool:
    """Check whether WandNova is registered in HKCU\\...\\Run."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return True
    except OSError:
        return False


def set_startup_enabled(enabled: bool) -> bool:
    """Enable or disable WandNova auto-launch on Windows sign-in (no admin required)."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, get_app_launch_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False

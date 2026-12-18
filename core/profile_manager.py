"""JSON keymap profile storage, parsing, and event-to-binding matching."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from core.raw_input import InputEvent


def _resolve_profiles_dir() -> Path:
    if getattr(sys, "frozen", False):
        exe_profiles = Path(sys.executable).resolve().parent / "profiles"
        # When running as a single-file exe, seed bundled default profiles beside the exe.
        bundled = getattr(sys, "_MEIPASS", None)
        if bundled:
            bundled_dir = Path(bundled) / "profiles"
            if bundled_dir.is_dir():
                exe_profiles.mkdir(parents=True, exist_ok=True)
                for src in bundled_dir.glob("*.json"):
                    dst = exe_profiles / src.name
                    if not dst.exists():
                        try:
                            dst.write_bytes(src.read_bytes())
                        except OSError:
                            pass
        return exe_profiles
    return Path(__file__).resolve().parent.parent / "profiles"


DEFAULT_PROFILES_DIR = _resolve_profiles_dir()

VALID_MODES = ("xbox360", "ds4", "laptop")

# Standardized action catalog shared by ControllerBridge, mapper.py, and Phase 3 GUI.
GAMEPAD_ACTIONS: list[str] = [
    "DPAD_UP",
    "DPAD_DOWN",
    "DPAD_LEFT",
    "DPAD_RIGHT",
    "A",
    "B",
    "X",
    "Y",
    "LB",
    "RB",
    "LT",
    "RT",
    "LS",
    "RS",
    "BACK",
    "START",
    "GUIDE",
    "LSTICK_UP",
    "LSTICK_DOWN",
    "LSTICK_LEFT",
    "LSTICK_RIGHT",
    "RSTICK_UP",
    "RSTICK_DOWN",
    "RSTICK_LEFT",
    "RSTICK_RIGHT",
    "TOUCHPAD",
]

LAPTOP_ACTIONS: list[str] = [
    "MOUSE_UP",
    "MOUSE_DOWN",
    "MOUSE_LEFT_MOVE",
    "MOUSE_RIGHT_MOVE",
    "MOUSE_LEFT",
    "MOUSE_RIGHT",
    "MOUSE_MIDDLE",
    "SCROLL_UP",
    "SCROLL_DOWN",
    "SCROLL_LEFT",
    "SCROLL_RIGHT",
    "VOLUME_UP",
    "VOLUME_DOWN",
    "VOLUME_MUTE",
    "MEDIA_PLAY_PAUSE",
    "MEDIA_NEXT",
    "MEDIA_PREV",
    "MEDIA_STOP",
    "KEY_ENTER",
    "KEY_ESC",
    "KEY_BACKSPACE",
    "KEY_SPACE",
    "KEY_TAB",
    "KEY_UP",
    "KEY_DOWN",
    "KEY_LEFT",
    "KEY_RIGHT",
    "KEY_PAGE_UP",
    "KEY_PAGE_DOWN",
    "KEY_HOME",
    "KEY_END",
    "KEY_WIN",
    "KEY_F11",
    "KEY_ALT_TAB",
    "KEY_ALT_F4",
    "KEY_CTRL_W",
    "KEY_CTRL_SHIFT_ESC",
    "KEY_WIN_D",
]


@dataclass
class DeviceFilter:
    """Identifies which physical remote a profile targets."""

    name: str = ""
    vid: Optional[int] = None
    pid: Optional[int] = None
    match_by: str = "vid_pid"  # "vid_pid" | "handle"

    @property
    def vid_hex(self) -> Optional[str]:
        return f"0x{self.vid:04X}" if self.vid is not None else None

    @property
    def pid_hex(self) -> Optional[str]:
        return f"0x{self.pid:04X}" if self.pid is not None else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "vid": self.vid_hex,
            "pid": self.pid_hex,
            "match_by": self.match_by,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DeviceFilter:
        return cls(
            name=str(data.get("name") or ""),
            vid=_parse_optional_hex_int(data.get("vid")),
            pid=_parse_optional_hex_int(data.get("pid")),
            match_by=str(data.get("match_by") or "vid_pid"),
        )


@dataclass
class ProfileSettings:
    """Behavioral settings stored alongside a profile's keymap."""

    dpad_as_left_stick: bool = False
    mouse_speed: float = 12.0
    scroll_speed: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "dpad_as_left_stick": self.dpad_as_left_stick,
            "mouse_speed": self.mouse_speed,
            "scroll_speed": self.scroll_speed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProfileSettings:
        return cls(
            dpad_as_left_stick=bool(data.get("dpad_as_left_stick", False)),
            mouse_speed=float(data.get("mouse_speed", 12.0)),
            scroll_speed=float(data.get("scroll_speed", 1.0)),
        )


@dataclass
class MappingEntry:
    """A single remote button binding."""

    action: str
    label: str = ""

    def to_json(self) -> Any:
        if self.label:
            return {"action": self.action, "label": self.label}
        return self.action

    @classmethod
    def from_json(cls, value: Any) -> MappingEntry:
        if isinstance(value, str):
            return cls(action=value.strip().upper())
        if isinstance(value, dict):
            return cls(
                action=str(value.get("action", "")).strip().upper(),
                label=str(value.get("label", "")).strip(),
            )
        raise ValueError(f"Unsupported mapping entry format: {value!r}")


@dataclass
class Profile:
    """Complete WandNova button mapping profile."""

    name: str
    mode: str = "xbox360"
    description: str = ""
    schema_version: int = 1
    device: DeviceFilter = field(default_factory=DeviceFilter)
    settings: ProfileSettings = field(default_factory=ProfileSettings)
    mappings: dict[str, MappingEntry] = field(default_factory=dict)
    source_path: Optional[Path] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "description": self.description,
            "mode": self.mode,
            "device": self.device.to_dict(),
            "settings": self.settings.to_dict(),
            "mappings": {k: v.to_json() for k, v in self.mappings.items()},
        }

    def set_mapping(self, binding_key: str, action: str, label: str = "") -> None:
        self.mappings[normalize_binding_key(binding_key)] = MappingEntry(
            action=action.strip().upper(), label=label.strip()
        )

    def get_mapping(self, event: InputEvent) -> Optional[MappingEntry]:
        for key in candidate_binding_keys(event):
            entry = self.mappings.get(key)
            if entry is not None:
                return entry
        return None


def _parse_optional_hex_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.lower().startswith("0x"):
        return int(text, 16)
    try:
        return int(text, 16) if any(c in text.lower() for c in "abcdef") else int(text)
    except ValueError:
        return None


def normalize_binding_key(key: str) -> str:
    """Normalize binding key casing so JSON lookup is resilient."""
    parts = key.strip().split(":", 2)
    if not parts:
        return key.strip()
    prefix = parts[0].upper()
    if prefix == "KB" and len(parts) == 2:
        sub = parts[1].upper()
        if sub.startswith("VK_0X"):
            return f"KB:VK_0x{sub[5:]}"
        if sub.startswith("SC_0X"):
            return f"KB:SC_0x{sub[5:]}"
        return f"KB:{sub}"
    if prefix == "HID" and len(parts) == 3:
        try:
            page = int(parts[1], 16)
            usage = int(parts[2], 16)
            return f"HID:0x{page:04X}:0x{usage:04X}"
        except ValueError:
            return key.strip()
    if prefix == "RAW" and len(parts) == 3:
        try:
            page = int(parts[1], 16)
            hex_data = parts[2].replace(" ", "").upper()
            return f"RAW:0x{page:04X}:{hex_data}"
        except ValueError:
            return key.strip()
    return key.strip()


def event_to_binding_key(event: InputEvent) -> str:
    """Return the canonical binding key string for a captured InputEvent."""
    if event.kind == "keyboard":
        vk = event.vkey if event.vkey is not None else 0
        if vk == 0xFF and event.extended_scan_code is not None:
            return f"KB:SC_0x{event.extended_scan_code:04X}"
        return f"KB:VK_0x{vk:02X}"
    if event.kind == "consumer":
        page = event.usage_page or 0
        usage = event.usage or 0
        return f"HID:0x{page:04X}:0x{usage:04X}"
    # Raw vendor HID report
    page = event.usage_page or 0
    hex_data = event.raw_bytes.hex().upper()
    return f"RAW:0x{page:04X}:{hex_data}"


def candidate_binding_keys(event: InputEvent) -> list[str]:
    """Return ordered lookup keys (most specific first) for matching an InputEvent."""
    keys: list[str] = []
    if event.kind == "keyboard":
        if event.extended_scan_code is not None:
            keys.append(f"KB:SC_0x{event.extended_scan_code:04X}")
        if event.vkey is not None:
            keys.append(f"KB:VK_0x{event.vkey:02X}")
    elif event.kind == "consumer":
        page = event.usage_page or 0
        usage = event.usage or 0
        keys.append(f"HID:0x{page:04X}:0x{usage:04X}")
    else:
        page = event.usage_page or 0
        hex_data = event.raw_bytes.hex().upper()
        keys.append(f"RAW:0x{page:04X}:{hex_data}")
    return keys


def load_profile(path: str | Path) -> Profile:
    """Load and validate a WandNova JSON profile from disk."""
    file_path = Path(path)
    raw = json.loads(file_path.read_text(encoding="utf-8"))

    mode = str(raw.get("mode", "xbox360")).strip().lower()
    if mode not in VALID_MODES:
        raise ValueError(f"Unsupported profile mode {mode!r} in {file_path}. Expected one of {VALID_MODES}.")

    raw_mappings = raw.get("mappings") or {}
    mappings: dict[str, MappingEntry] = {}
    for key, value in raw_mappings.items():
        norm_key = normalize_binding_key(str(key))
        mappings[norm_key] = MappingEntry.from_json(value)

    return Profile(
        name=str(raw.get("name") or file_path.stem),
        mode=mode,
        description=str(raw.get("description") or ""),
        schema_version=int(raw.get("schema_version", 1)),
        device=DeviceFilter.from_dict(raw.get("device") or {}),
        settings=ProfileSettings.from_dict(raw.get("settings") or {}),
        mappings=mappings,
        source_path=file_path,
    )


def save_profile(profile: Profile, path: str | Path) -> Path:
    """Write a WandNova Profile to disk as nicely formatted JSON."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(
        json.dumps(profile.to_dict(), indent=2) + "\n",
        encoding="utf-8",
    )
    profile.source_path = file_path
    return file_path


def list_profiles(profiles_dir: str | Path = DEFAULT_PROFILES_DIR) -> list[Profile]:
    """Load all valid JSON profiles found in the profiles directory."""
    directory = Path(profiles_dir)
    if not directory.is_dir():
        return []
    profiles: list[Profile] = []
    for json_file in sorted(directory.glob("*.json")):
        try:
            profiles.append(load_profile(json_file))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return profiles

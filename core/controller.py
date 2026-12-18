"""Virtual Xbox 360 / DualShock 4 gamepad and laptop mouse/media controller bridge."""

from __future__ import annotations

import math
import threading
from abc import ABC, abstractmethod
from typing import Callable, Optional

from core.device_manager import DeviceInfo
from core.driver_check import VIGEMBUS_DOWNLOAD_URL, VIGEMBUS_WINGET_CMD, check_vigembus
from core.profile_manager import (
    VALID_MODES,
    MappingEntry,
    Profile,
    event_to_binding_key,
)
from core.raw_input import InputEvent

# Normalize PlayStation / Xbox aliases into canonical action names per backend.
_ACTION_ALIASES: dict[str, str] = {
    "CROSS": "A",
    "CIRCLE": "B",
    "SQUARE": "X",
    "TRIANGLE": "Y",
    "L1": "LB",
    "R1": "RB",
    "L2": "LT",
    "R2": "RT",
    "L3": "LS",
    "R3": "RS",
    "SHARE": "BACK",
    "SELECT": "BACK",
    "VIEW": "BACK",
    "OPTIONS": "START",
    "MENU": "START",
    "PS": "GUIDE",
    "HOME": "GUIDE",
}

_STICK_DIRS = {
    "LSTICK_UP": ("L", "UP"),
    "LSTICK_DOWN": ("L", "DOWN"),
    "LSTICK_LEFT": ("L", "LEFT"),
    "LSTICK_RIGHT": ("L", "RIGHT"),
    "RSTICK_UP": ("R", "UP"),
    "RSTICK_DOWN": ("R", "DOWN"),
    "RSTICK_LEFT": ("R", "LEFT"),
    "RSTICK_RIGHT": ("R", "RIGHT"),
}

_DPAD_TO_LSTICK = {
    "DPAD_UP": "LSTICK_UP",
    "DPAD_DOWN": "LSTICK_DOWN",
    "DPAD_LEFT": "LSTICK_LEFT",
    "DPAD_RIGHT": "LSTICK_RIGHT",
}


def _canonical_gamepad_action(action: str) -> str:
    upper = action.strip().upper()
    return _ACTION_ALIASES.get(upper, upper)


def _stick_vector(dirs: set[str]) -> tuple[float, float]:
    x = (1.0 if "RIGHT" in dirs else 0.0) - (1.0 if "LEFT" in dirs else 0.0)
    y = (1.0 if "UP" in dirs else 0.0) - (1.0 if "DOWN" in dirs else 0.0)
    if x != 0.0 and y != 0.0:
        inv = 1.0 / math.sqrt(2.0)
        x *= inv
        y *= inv
    return x, y


def _ensure_vigembus() -> None:
    status = check_vigembus()
    if not status.installed:
        raise RuntimeError(
            "ViGEmBus driver is not installed. "
            f"Download from {VIGEMBUS_DOWNLOAD_URL} "
            f"or run: {VIGEMBUS_WINGET_CMD}"
        )


class InputBackend(ABC):
    """Abstract target backend receiving mapped button press/release actions."""

    mode: str

    @abstractmethod
    def apply_action(self, action: str, pressed: bool) -> bool:
        """Apply a mapped action. Returns True if recognized and handled."""

    @abstractmethod
    def reset(self) -> None:
        """Release all currently held controls."""

    def close(self) -> None:
        """Release resources cleanly."""
        self.reset()


class DryRunBackend(InputBackend):
    """No-op backend that records dispatched actions for testing and --dry-run."""

    def __init__(self, mode: str = "xbox360") -> None:
        self.mode = mode
        self.history: list[tuple[str, bool]] = []

    def apply_action(self, action: str, pressed: bool) -> bool:
        self.history.append((action.upper(), pressed))
        return True

    def reset(self) -> None:
        pass


class Xbox360Backend(InputBackend):
    """Virtual Xbox 360 gamepad via vgamepad.VX360Gamepad (ViGEmBus)."""

    mode = "xbox360"

    def __init__(self, dpad_as_left_stick: bool = False) -> None:
        _ensure_vigembus()
        import vgamepad as vg

        self._vg = vg
        self._pad = vg.VX360Gamepad()
        self.dpad_as_left_stick = dpad_as_left_stick
        self._lstick_dirs: set[str] = set()
        self._rstick_dirs: set[str] = set()

        self._button_map = {
            "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            "GUIDE": vg.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE,
            "LS": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
            "RS": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
            "DPAD_UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "DPAD_DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "DPAD_LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            "DPAD_RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
        }

    def apply_action(self, action: str, pressed: bool) -> bool:
        canon = _canonical_gamepad_action(action)
        if self.dpad_as_left_stick and canon in _DPAD_TO_LSTICK:
            canon = _DPAD_TO_LSTICK[canon]

        if canon in self._button_map:
            btn = self._button_map[canon]
            if pressed:
                self._pad.press_button(button=btn)
            else:
                self._pad.release_button(button=btn)
            self._pad.update()
            return True

        if canon == "LT":
            self._pad.left_trigger_float(value_float=1.0 if pressed else 0.0)
            self._pad.update()
            return True

        if canon == "RT":
            self._pad.right_trigger_float(value_float=1.0 if pressed else 0.0)
            self._pad.update()
            return True

        if canon in _STICK_DIRS:
            stick, direction = _STICK_DIRS[canon]
            target_set = self._lstick_dirs if stick == "L" else self._rstick_dirs
            if pressed:
                target_set.add(direction)
            else:
                target_set.discard(direction)
            x, y = _stick_vector(target_set)
            if stick == "L":
                self._pad.left_joystick_float(x_value_float=x, y_value_float=y)
            else:
                self._pad.right_joystick_float(x_value_float=x, y_value_float=y)
            self._pad.update()
            return True

        return False

    def reset(self) -> None:
        self._lstick_dirs.clear()
        self._rstick_dirs.clear()
        self._pad.reset()
        self._pad.update()


class DS4Backend(InputBackend):
    """Virtual Sony DualShock 4 gamepad via vgamepad.VDS4Gamepad (ViGEmBus)."""

    mode = "ds4"

    def __init__(self, dpad_as_left_stick: bool = False) -> None:
        _ensure_vigembus()
        import vgamepad as vg

        self._vg = vg
        self._pad = vg.VDS4Gamepad()
        self.dpad_as_left_stick = dpad_as_left_stick
        self._dpad_dirs: set[str] = set()
        self._lstick_dirs: set[str] = set()
        self._rstick_dirs: set[str] = set()

        self._button_map = {
            "A": vg.DS4_BUTTONS.DS4_BUTTON_CROSS,
            "B": vg.DS4_BUTTONS.DS4_BUTTON_CIRCLE,
            "X": vg.DS4_BUTTONS.DS4_BUTTON_SQUARE,
            "Y": vg.DS4_BUTTONS.DS4_BUTTON_TRIANGLE,
            "LB": vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_LEFT,
            "RB": vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_RIGHT,
            "LT": vg.DS4_BUTTONS.DS4_BUTTON_TRIGGER_LEFT,
            "RT": vg.DS4_BUTTONS.DS4_BUTTON_TRIGGER_RIGHT,
            "LS": vg.DS4_BUTTONS.DS4_BUTTON_THUMB_LEFT,
            "RS": vg.DS4_BUTTONS.DS4_BUTTON_THUMB_RIGHT,
            "BACK": vg.DS4_BUTTONS.DS4_BUTTON_SHARE,
            "START": vg.DS4_BUTTONS.DS4_BUTTON_OPTIONS,
        }
        self._special_map = {
            "GUIDE": vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_PS,
            "TOUCHPAD": vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_TOUCHPAD,
        }
        d = vg.DS4_DPAD_DIRECTIONS
        self._dpad_lookup = {
            frozenset(): d.DS4_BUTTON_DPAD_NONE,
            frozenset({"UP"}): d.DS4_BUTTON_DPAD_NORTH,
            frozenset({"UP", "RIGHT"}): d.DS4_BUTTON_DPAD_NORTHEAST,
            frozenset({"RIGHT"}): d.DS4_BUTTON_DPAD_EAST,
            frozenset({"DOWN", "RIGHT"}): d.DS4_BUTTON_DPAD_SOUTHEAST,
            frozenset({"DOWN"}): d.DS4_BUTTON_DPAD_SOUTH,
            frozenset({"DOWN", "LEFT"}): d.DS4_BUTTON_DPAD_SOUTHWEST,
            frozenset({"LEFT"}): d.DS4_BUTTON_DPAD_WEST,
            frozenset({"UP", "LEFT"}): d.DS4_BUTTON_DPAD_NORTHWEST,
        }

    def _resolve_dpad(self) -> object:
        active = set(self._dpad_dirs)
        if "UP" in active and "DOWN" in active:
            active.discard("UP")
            active.discard("DOWN")
        if "LEFT" in active and "RIGHT" in active:
            active.discard("LEFT")
            active.discard("RIGHT")
        return self._dpad_lookup.get(
            frozenset(active), self._vg.DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NONE
        )

    def apply_action(self, action: str, pressed: bool) -> bool:
        canon = _canonical_gamepad_action(action)
        if self.dpad_as_left_stick and canon in _DPAD_TO_LSTICK:
            canon = _DPAD_TO_LSTICK[canon]

        if canon in self._button_map:
            btn = self._button_map[canon]
            if pressed:
                self._pad.press_button(button=btn)
            else:
                self._pad.release_button(button=btn)
            if canon == "LT":
                self._pad.left_trigger_float(value_float=1.0 if pressed else 0.0)
            elif canon == "RT":
                self._pad.right_trigger_float(value_float=1.0 if pressed else 0.0)
            self._pad.update()
            return True

        if canon in self._special_map:
            btn = self._special_map[canon]
            if pressed:
                self._pad.press_special_button(special_button=btn)
            else:
                self._pad.release_special_button(special_button=btn)
            self._pad.update()
            return True

        if canon.startswith("DPAD_"):
            direction = canon[5:]
            if direction in ("UP", "DOWN", "LEFT", "RIGHT"):
                if pressed:
                    self._dpad_dirs.add(direction)
                else:
                    self._dpad_dirs.discard(direction)
                self._pad.directional_pad(direction=self._resolve_dpad())
                self._pad.update()
                return True

        if canon in _STICK_DIRS:
            stick, direction = _STICK_DIRS[canon]
            target_set = self._lstick_dirs if stick == "L" else self._rstick_dirs
            if pressed:
                target_set.add(direction)
            else:
                target_set.discard(direction)
            x, y = _stick_vector(target_set)
            if stick == "L":
                self._pad.left_joystick_float(x_value_float=x, y_value_float=y)
            else:
                self._pad.right_joystick_float(x_value_float=x, y_value_float=y)
            self._pad.update()
            return True

        return False

    def reset(self) -> None:
        self._dpad_dirs.clear()
        self._lstick_dirs.clear()
        self._rstick_dirs.clear()
        self._pad.reset()
        self._pad.update()


class LaptopBackend(InputBackend):
    """Mouse cursor, click, scroll, media, and keyboard controller via pynput."""

    mode = "laptop"

    def __init__(self, mouse_speed: float = 12.0, scroll_speed: float = 1.0) -> None:
        from pynput.keyboard import Controller as KeyController
        from pynput.keyboard import Key
        from pynput.mouse import Button
        from pynput.mouse import Controller as MouseController

        self._mouse = MouseController()
        self._keyboard = KeyController()
        self.mouse_speed = max(1.0, float(mouse_speed))
        self.scroll_speed = max(0.5, float(scroll_speed))

        self._mouse_buttons = {
            "MOUSE_LEFT": Button.left,
            "MOUSE_RIGHT": Button.right,
            "MOUSE_MIDDLE": Button.middle,
        }
        self._key_map = {
            "VOLUME_UP": Key.media_volume_up,
            "VOLUME_DOWN": Key.media_volume_down,
            "VOLUME_MUTE": Key.media_volume_mute,
            "MEDIA_PLAY_PAUSE": Key.media_play_pause,
            "MEDIA_NEXT": Key.media_next,
            "MEDIA_PREV": Key.media_previous,
            "MEDIA_STOP": Key.media_stop,
            "KEY_ENTER": Key.enter,
            "KEY_ESC": Key.esc,
            "KEY_BACKSPACE": Key.backspace,
            "KEY_SPACE": Key.space,
            "KEY_TAB": Key.tab,
            "KEY_UP": Key.up,
            "KEY_DOWN": Key.down,
            "KEY_LEFT": Key.left,
            "KEY_RIGHT": Key.right,
            "KEY_PAGE_UP": Key.page_up,
            "KEY_PAGE_DOWN": Key.page_down,
            "KEY_HOME": Key.home,
            "KEY_END": Key.end,
            "KEY_WIN": Key.cmd,
            "KEY_F11": Key.f11,
        }
        self._combo_map = {
            "KEY_ALT_TAB": (Key.alt, Key.tab),
            "KEY_ALT_F4": (Key.alt, Key.f4),
            "KEY_CTRL_W": (Key.ctrl, "w"),
            "KEY_CTRL_SHIFT_ESC": (Key.ctrl, Key.shift, Key.esc),
            "KEY_WIN_D": (Key.cmd, "d"),
        }
        self._modifier_names = {
            "CTRL": Key.ctrl,
            "SHIFT": Key.shift,
            "ALT": Key.alt,
            "WIN": Key.cmd,
            "CMD": Key.cmd,
        }
        self._Key = Key

        self._move_dirs: set[str] = set()
        self._hold_seconds: float = 0.0
        self._held_buttons: set[object] = set()
        self._held_keys: set[object] = set()
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._motion_thread = threading.Thread(
            target=self._cursor_loop, name="WandNovaLaptopMouse", daemon=True
        )
        self._motion_thread.start()

    def _cursor_loop(self) -> None:
        tick = 1.0 / 60.0
        while not self._stop_event.wait(tick):
            with self._lock:
                dirs = set(self._move_dirs)
                if dirs:
                    self._hold_seconds = min(1.5, self._hold_seconds + tick)
                    hold_t = self._hold_seconds
                else:
                    self._hold_seconds = 0.0
                    hold_t = 0.0
            if not dirs:
                continue
            dx = (1.0 if "RIGHT" in dirs else 0.0) - (1.0 if "LEFT" in dirs else 0.0)
            dy = (1.0 if "DOWN" in dirs else 0.0) - (1.0 if "UP" in dirs else 0.0)
            if dx != 0.0 and dy != 0.0:
                inv = 1.0 / math.sqrt(2.0)
                dx *= inv
                dy *= inv
            # Hold-to-accelerate physics: starts precise (0.45x), ramps smoothly to 2.2x.
            accel = 0.45 + 1.75 * min(1.0, hold_t / 0.85) ** 1.4
            step = self.mouse_speed * accel
            if dx or dy:
                self._mouse.move(int(round(dx * step)), int(round(dy * step)))

    def _tap_combo(self, keys: tuple[object, ...]) -> None:
        pressed_so_far: list[object] = []
        try:
            for key_obj in keys:
                self._keyboard.press(key_obj)
                pressed_so_far.append(key_obj)
        finally:
            for key_obj in reversed(pressed_so_far):
                try:
                    self._keyboard.release(key_obj)
                except Exception:
                    pass

    def _parse_combo_spec(self, raw_spec: str) -> Optional[tuple[object, ...]]:
        tokens = [t.strip() for t in raw_spec.split("+") if t.strip()]
        if not tokens:
            return None
        resolved: list[object] = []
        for tok in tokens:
            up = tok.upper()
            if up in self._modifier_names:
                resolved.append(self._modifier_names[up])
            elif len(tok) == 1:
                resolved.append(tok.lower())
            else:
                kobj = getattr(self._Key, up.lower(), None)
                if kobj is None:
                    return None
                resolved.append(kobj)
        return tuple(resolved)

    def apply_action(self, action: str, pressed: bool) -> bool:
        upper = action.strip().upper()

        move_map = {
            "MOUSE_UP": "UP",
            "MOUSE_DOWN": "DOWN",
            "MOUSE_LEFT_MOVE": "LEFT",
            "MOUSE_RIGHT_MOVE": "RIGHT",
        }
        if upper in move_map:
            direction = move_map[upper]
            with self._lock:
                if pressed:
                    self._move_dirs.add(direction)
                else:
                    self._move_dirs.discard(direction)
            return True

        if upper in self._mouse_buttons:
            btn = self._mouse_buttons[upper]
            if pressed:
                self._mouse.press(btn)
                self._held_buttons.add(btn)
            else:
                self._mouse.release(btn)
                self._held_buttons.discard(btn)
            return True

        scroll_map = {
            "SCROLL_UP": (0.0, 1.0),
            "SCROLL_DOWN": (0.0, -1.0),
            "SCROLL_LEFT": (-1.0, 0.0),
            "SCROLL_RIGHT": (1.0, 0.0),
        }
        if upper in scroll_map:
            if pressed:
                sx, sy = scroll_map[upper]
                self._mouse.scroll(sx * self.scroll_speed, sy * self.scroll_speed)
            return True

        if upper in self._combo_map:
            if pressed:
                self._tap_combo(self._combo_map[upper])
            return True

        if upper.startswith("COMBO:"):
            combo = self._parse_combo_spec(action.strip()[6:])
            if combo is not None:
                if pressed:
                    self._tap_combo(combo)
                return True
            return False

        key_obj: Optional[object] = self._key_map.get(upper)
        if key_obj is None and upper.startswith("KEY:"):
            spec = action.strip()[4:]
            if len(spec) == 1:
                key_obj = spec.lower()
            else:
                key_obj = getattr(self._Key, spec.lower(), None)

        if key_obj is not None:
            if pressed:
                self._keyboard.press(key_obj)
                self._held_keys.add(key_obj)
            else:
                self._keyboard.release(key_obj)
                self._held_keys.discard(key_obj)
            return True

        return False

    def reset(self) -> None:
        with self._lock:
            self._move_dirs.clear()
        for btn in list(self._held_buttons):
            try:
                self._mouse.release(btn)
            except Exception:
                pass
        self._held_buttons.clear()
        for key_obj in list(self._held_keys):
            try:
                self._keyboard.release(key_obj)
            except Exception:
                pass
        self._held_keys.clear()

    def close(self) -> None:
        self._stop_event.set()
        if self._motion_thread.is_alive():
            self._motion_thread.join(timeout=1.0)
        self.reset()


ActionCallback = Callable[[InputEvent, str, str, bool], None]
UnmappedCallback = Callable[[InputEvent, str], None]


class ControllerBridge:
    """Bridges RawInputListener events through a JSON Profile into a virtual controller."""

    def __init__(
        self,
        profile: Profile,
        *,
        mode_override: Optional[str] = None,
        dpad_as_left_stick: Optional[bool] = None,
        dry_run: bool = False,
        on_action: Optional[ActionCallback] = None,
        on_unmapped: Optional[UnmappedCallback] = None,
    ) -> None:
        self.profile = profile
        self.active_mode: str = (mode_override or profile.mode).strip().lower()
        if self.active_mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode {self.active_mode!r}. Expected {VALID_MODES}.")

        self._dpad_as_left_stick = (
            profile.settings.dpad_as_left_stick
            if dpad_as_left_stick is None
            else bool(dpad_as_left_stick)
        )
        self.dry_run = dry_run
        self.on_action = on_action
        self.on_unmapped = on_unmapped

        self.locked_device: Optional[DeviceInfo] = None
        self.backend: Optional[InputBackend] = None
        self.suppressed_vks: set[int] = set()
        self._active_raw_actions: dict[tuple[int, int], tuple[str, str]] = {}
        self._held_binding_actions: dict[str, str] = {}
        self._lock = threading.Lock()

    def _build_backend(self, mode: str) -> InputBackend:
        if self.dry_run:
            return DryRunBackend(mode=mode)
        if mode == "xbox360":
            return Xbox360Backend(dpad_as_left_stick=self._dpad_as_left_stick)
        if mode == "ds4":
            return DS4Backend(dpad_as_left_stick=self._dpad_as_left_stick)
        if mode == "laptop":
            return LaptopBackend(
                mouse_speed=self.profile.settings.mouse_speed,
                scroll_speed=self.profile.settings.scroll_speed,
            )
        raise ValueError(f"Unsupported mode: {mode!r}")

    def start(self, mode: Optional[str] = None) -> None:
        """Create and activate the virtual controller / laptop backend."""
        target_mode = (mode or self.active_mode).strip().lower()
        if target_mode not in VALID_MODES:
            raise ValueError(f"Unsupported mode {target_mode!r}. Expected {VALID_MODES}.")

        with self._lock:
            if self.backend is not None:
                self.backend.close()
                self.backend = None
            self.backend = self._build_backend(target_mode)
            self.active_mode = target_mode

    def switch_mode(self, mode: str) -> None:
        """Switch live between 'xbox360', 'ds4', and 'laptop' modes."""
        self.stop()
        self.start(mode=mode)

    def set_dpad_as_left_stick(self, enabled: bool) -> None:
        """Toggle D-Pad -> Left Analog Stick mapping live."""
        with self._lock:
            self._dpad_as_left_stick = bool(enabled)
            if isinstance(self.backend, (Xbox360Backend, DS4Backend)):
                self.backend.reset()
                self.backend.dpad_as_left_stick = self._dpad_as_left_stick

    def lock_device(self, device: DeviceInfo) -> None:
        """Explicitly lock onto a specific remote device."""
        with self._lock:
            self.locked_device = device

    def matches_device(self, device: DeviceInfo) -> bool:
        """Return True if an event from ``device`` belongs to the targeted remote."""
        if not device.handle:
            return False

        # Prefer an explicitly locked runtime device.
        if self.locked_device is not None:
            if device.handle == self.locked_device.handle:
                return True
            if self.profile.device.match_by == "handle":
                return False
            return (
                self.locked_device.vid is not None
                and self.locked_device.pid is not None
                and device.vid == self.locked_device.vid
                and device.pid == self.locked_device.pid
            )

        # Otherwise match the profile's saved VID/PID (supports all sibling HID interfaces).
        dev_filter = self.profile.device
        if dev_filter.vid is not None and dev_filter.pid is not None:
            return device.vid == dev_filter.vid and device.pid == dev_filter.pid

        # No filter configured yet: accept any device until auto-locked.
        return True

    def handle_event(self, event: InputEvent, *, from_blocker: bool = False) -> bool:
        """Translate a RawInputListener or KeyBlocker event into a virtual controller action.

        Returns True if the event matched and dispatched an action.
        """
        if self.backend is None:
            return False

        if not from_blocker:
            if not self.matches_device(event.device):
                return False
            # Avoid double-firing if KeyBlocker already swallowed & forwarded this VK.
            if event.kind == "keyboard" and event.vkey in self.suppressed_vks:
                return False

        binding_key = event_to_binding_key(event)

        # For raw vendor HID reports (e.g. proprietary OTT buttons), an all-zero
        # release report carries no button ID, so release whichever action was active.
        if event.kind == "hid_raw" and event.pressed is False:
            report_id = event.raw_bytes[0] if event.raw_bytes else 0
            raw_state_key = (event.device.handle, report_id)
            with self._lock:
                active_pair = self._active_raw_actions.pop(raw_state_key, None)
                if active_pair is None or self.backend is None:
                    return False
                prev_binding, action = active_pair
                self._held_binding_actions.pop(prev_binding, None)
                handled = self.backend.apply_action(action, False)
            if handled and self.on_action is not None:
                self.on_action(event, prev_binding, action, False)
            return handled

        entry: Optional[MappingEntry] = self.profile.get_mapping(event)
        if entry is None:
            if event.pressed is True and self.on_unmapped is not None:
                self.on_unmapped(event, binding_key)
            return False

        pressed = bool(event.pressed) if event.pressed is not None else True
        action = entry.action

        with self._lock:
            if self.backend is None:
                return False
            handled = self.backend.apply_action(action, pressed)
            if handled:
                if pressed:
                    self._held_binding_actions[binding_key] = action
                    if event.kind == "hid_raw":
                        report_id = event.raw_bytes[0] if event.raw_bytes else 0
                        self._active_raw_actions[(event.device.handle, report_id)] = (
                            binding_key,
                            action,
                        )
                else:
                    self._held_binding_actions.pop(binding_key, None)

        if handled and self.on_action is not None:
            self.on_action(event, binding_key, action, pressed)
        return handled

    def stop(self) -> None:
        """Reset all held inputs and shut down the active backend cleanly."""
        with self._lock:
            self._active_raw_actions.clear()
            self._held_binding_actions.clear()
            if self.backend is not None:
                self.backend.close()
                self.backend = None

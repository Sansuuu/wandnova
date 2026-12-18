"""Opt-in Windows low-level keyboard hook (WH_KEYBOARD_LL) for suppressing duplicate keys.

Why this exists:
    Windows delivers both Raw Input (``WM_INPUT``, which identifies the remote)
    AND legacy keyboard messages (``WM_KEYDOWN``/``WM_KEYUP``) to focused games.
    When a remote button like ``1`` is mapped to Xbox ``X`` (attack), a game may
    also react to keyboard ``1`` (switch weapon).

Safety design:
    - Never blocks modifier keys (Ctrl, Shift, Alt, Win), C, Tab, Delete, or F1-F12,
      so ``Ctrl+C``, ``Alt+Tab``, and the toggle hotkey always work.
    - Only blocks non-injected physical key events (synthetic ``pynput`` keys pass through).
    - Toggle pause/resume instantly anytime with ``Ctrl+Shift+B``.
    - Always unhooks cleanly on ``stop()`` / ``Ctrl+C``.

Limitation:
    ``WH_KEYBOARD_LL`` does not expose the raw device handle (``hDevice``), so it
    blocks the selected VK codes system-wide while active (paused via ``Ctrl+Shift+B``).
    For true per-device hardware blocking (including games reading keyboard Raw Input),
    a kernel filter driver such as Interception is required.
"""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from ctypes import wintypes
from typing import Any, Callable, Iterable, Optional

from core.device_manager import RIM_TYPEKEYBOARD, DeviceInfo
from core.hid_usages import get_vk_name
from core.raw_input import InputEvent

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10

_HOOK_DEVICE = DeviceInfo(
    handle=0xFFFFFFFF,
    device_type=RIM_TYPEKEYBOARD,
    device_type_name="Keyboard (Blocked)",
    name="KeyBlocker Hook",
    manufacturer=None,
    vid=None,
    pid=None,
    usage_page=0x01,
    usage=0x06,
    usage_label="Keyboard (0x01:0x06)",
    connection="Hook",
    path="",
)

VK_CONTROL = 0x11
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_SHIFT = 0x10
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_MENU = 0x12
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_B = 0x42
VK_R = 0x52

# Keys that are NEVER blocked under any circumstance (safety allowlist).
NEVER_BLOCK_VKS: frozenset[int] = frozenset(
    {
        0x09,  # Tab
        0x10,  # Shift
        0x11,  # Ctrl
        0x12,  # Alt
        0x2E,  # Delete
        0x43,  # C (keeps Ctrl+C working)
        0x5B,  # Left Win
        0x5C,  # Right Win
        0xA0,  # LShift
        0xA1,  # RShift
        0xA2,  # LCtrl
        0xA3,  # RCtrl
        0xA4,  # LAlt
        0xA5,  # RAlt
        *range(0x70, 0x7C),  # F1-F12
    }
)

DIGIT_VKS: frozenset[int] = frozenset(range(0x30, 0x3A))  # '0'-'9'

LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int,
    HOOKPROC,
    wintypes.HINSTANCE,
    wintypes.DWORD,
]
_user32.SetWindowsHookExW.restype = wintypes.HHOOK

_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL

_user32.CallNextHookEx.argtypes = [
    wintypes.HHOOK,
    ctypes.c_int,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
_user32.CallNextHookEx.restype = LRESULT

_user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
_user32.GetAsyncKeyState.restype = ctypes.c_short

_user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
_user32.GetMessageW.restype = wintypes.BOOL

_user32.PeekMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
    wintypes.UINT,
]
_user32.PeekMessageW.restype = wintypes.BOOL

_user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
_user32.TranslateMessage.restype = wintypes.BOOL

_user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
_user32.DispatchMessageW.restype = LRESULT

_user32.PostThreadMessageW.argtypes = [
    wintypes.DWORD,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
_user32.PostThreadMessageW.restype = wintypes.BOOL

_kernel32.GetCurrentThreadId.argtypes = []
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def extract_profile_vks(mapping_keys: Iterable[str]) -> set[int]:
    """Extract all ``KB:VK_0x..`` virtual key codes from a profile's mappings."""
    vks: set[int] = set()
    for key in mapping_keys:
        upper = key.strip().upper()
        if upper.startswith("KB:VK_0X"):
            try:
                vks.add(int(upper[8:], 16))
            except ValueError:
                continue
    return vks


BlockedKeyCallback = Callable[[InputEvent], None]


class KeyBlocker:
    """Suppresses selected legacy keyboard keys and optionally forwards them directly.

    Because returning ``1`` from ``WH_KEYBOARD_LL`` can also prevent ``WM_INPUT``
    from seeing the swallowed keystroke on Windows 10/11, ``on_blocked_key`` emits
    a normalized ``InputEvent`` straight to the controller so the virtual gamepad
    still responds immediately while games never receive the keyboard key.
    """

    def __init__(
        self,
        blocked_vks: Iterable[int],
        *,
        on_blocked_key: Optional[BlockedKeyCallback] = None,
        on_toggle: Optional[Callable[[bool], None]] = None,
        on_failsafe: Optional[Callable[[], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.blocked_vks: frozenset[int] = frozenset(
            int(vk) for vk in blocked_vks if int(vk) not in NEVER_BLOCK_VKS
        )
        self.enabled: bool = True
        self._on_blocked_key = on_blocked_key
        self._on_toggle = on_toggle
        self._on_failsafe = on_failsafe
        self._on_error = on_error

        self._hook_handle: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._dispatch_thread: Optional[threading.Thread] = None
        self._dispatch_queue: queue.SimpleQueue[Any] = queue.SimpleQueue()
        self._thread_id: int = 0
        self._ready = threading.Event()
        self._startup_error: Optional[BaseException] = None
        self._hook_proc = HOOKPROC(self._low_level_proc)
        self._toggle_chord_down = False
        self._failsafe_chord_down = False
        self._down_keys: dict[int, tuple[int, bool]] = {}  # vk -> (scan_code, is_extended)

    def _report_error(self, message: str) -> None:
        if self._on_error is not None:
            try:
                self._on_error(message)
            except Exception:
                pass

    def _dispatch_loop(self) -> None:
        """Process forwarded key events off the WH_KEYBOARD_LL hook thread."""
        while True:
            item = self._dispatch_queue.get()
            if item is None:
                break
            kind = item[0]
            try:
                if kind == "key":
                    _, vk, scan_code, is_extended, pressed = item
                    self._emit_key_event(vk, scan_code, is_extended, pressed)
                elif kind == "toggle":
                    if self._on_toggle is not None:
                        self._on_toggle(item[1])
                elif kind == "failsafe":
                    if self._on_failsafe is not None:
                        self._on_failsafe()
            except Exception as exc:
                self._report_error(f"KeyBlocker dispatch error: {exc}")

    def _enqueue_or_run(self, item: tuple[Any, ...]) -> None:
        if self._dispatch_thread is not None and self._dispatch_thread.is_alive():
            self._dispatch_queue.put(item)
            return
        kind = item[0]
        try:
            if kind == "key":
                _, vk, scan_code, is_extended, pressed = item
                self._emit_key_event(vk, scan_code, is_extended, pressed)
            elif kind == "toggle":
                if self._on_toggle is not None:
                    self._on_toggle(item[1])
            elif kind == "failsafe":
                if self._on_failsafe is not None:
                    self._on_failsafe()
        except Exception as exc:
            self._report_error(f"KeyBlocker error: {exc}")

    def start(self, timeout: float = 3.0) -> None:
        if not self.blocked_vks:
            return
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._startup_error = None
        self._dispatch_thread = threading.Thread(
            target=self._dispatch_loop, name="WandNovaKeyDispatch", daemon=True
        )
        self._dispatch_thread.start()
        self._thread = threading.Thread(
            target=self._run_hook_loop, name="WandNovaKeyBlocker", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout):
            raise TimeoutError("Timed out starting KeyBlocker hook thread.")
        if self._startup_error is not None:
            raise self._startup_error

    def _emit_key_event(
        self, vk: int, scan_code: int, is_extended: bool, pressed: bool
    ) -> None:
        if self._on_blocked_key is None:
            return
        ext_scan = (0xE000 | scan_code) if is_extended else scan_code
        ev = InputEvent(
            kind="keyboard",
            device=_HOOK_DEVICE,
            pressed=pressed,
            vkey=vk,
            scan_code=scan_code,
            extended_scan_code=ext_scan,
            key_name=f"{get_vk_name(vk, scan_code=scan_code, is_extended=is_extended)} [BLOCKED]",
            flags=LLKHF_EXTENDED if is_extended else 0,
            timestamp=time.monotonic(),
        )
        self._on_blocked_key(ev)

    def _release_all_down(self) -> None:
        held = list(self._down_keys.items())
        self._down_keys.clear()
        for vk, (scan_code, is_extended) in held:
            self._enqueue_or_run(("key", vk, scan_code, is_extended, False))

    def stop(self, timeout: float = 2.0) -> None:
        self._release_all_down()
        if self._thread_id:
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        if self._dispatch_thread and self._dispatch_thread.is_alive():
            self._dispatch_queue.put(None)
            self._dispatch_thread.join(timeout=timeout)
        self._thread = None
        self._dispatch_thread = None
        self._thread_id = 0
        self._hook_handle = None

    def set_enabled(self, enabled: bool) -> None:
        new_state = bool(enabled)
        if not new_state and self.enabled:
            self._release_all_down()
        self.enabled = new_state
        self._enqueue_or_run(("toggle", self.enabled))

    def toggle(self) -> bool:
        self.set_enabled(not self.enabled)
        return self.enabled

    @staticmethod
    def _is_down(vk: int) -> bool:
        return bool(_user32.GetAsyncKeyState(vk) & 0x8000)

    def _handle_toggle_hotkey(self, vk: int, is_keydown: bool) -> bool:
        ctrl = self._is_down(VK_CONTROL) or self._is_down(VK_LCONTROL) or self._is_down(VK_RCONTROL)
        shift = self._is_down(VK_SHIFT) or self._is_down(VK_LSHIFT) or self._is_down(VK_RSHIFT)
        alt = self._is_down(VK_MENU) or self._is_down(VK_LMENU) or self._is_down(VK_RMENU)

        # Emergency failsafe hotkey: Ctrl + Shift + Alt + R (pauses suppression + stops engine)
        if vk == VK_R:
            if ctrl and shift and alt:
                if is_keydown and not self._failsafe_chord_down:
                    self._failsafe_chord_down = True
                    self.set_enabled(False)
                    self._enqueue_or_run(("failsafe",))
                elif not is_keydown:
                    self._failsafe_chord_down = False
                return True
            if not is_keydown:
                self._failsafe_chord_down = False
            return False

        if vk != VK_B:
            return False
        if ctrl and shift and not alt:
            if is_keydown and not self._toggle_chord_down:
                self._toggle_chord_down = True
                self.toggle()
            elif not is_keydown:
                self._toggle_chord_down = False
            return True
        if not is_keydown:
            self._toggle_chord_down = False
        return False

    def _should_block(self, vk: int, flags: int) -> bool:
        if not self.enabled:
            return False
        if flags & LLKHF_INJECTED:
            return False
        return vk in self.blocked_vks

    def _low_level_proc(self, n_code: int, wparam: int, lparam: int) -> int:
        if n_code >= 0 and lparam:
            kb = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            vk = int(kb.vkCode)
            flags = int(kb.flags)
            is_keydown = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
            is_keyup = wparam in (WM_KEYUP, WM_SYSKEYUP)

            if is_keydown or is_keyup:
                if self._handle_toggle_hotkey(vk, is_keydown):
                    return 1
                if self._should_block(vk, flags):
                    scan_code = int(kb.scanCode)
                    is_extended = bool(flags & LLKHF_EXTENDED)
                    if is_keydown:
                        # Suppress OS auto-repeat spam while the button is held down.
                        if vk not in self._down_keys:
                            self._down_keys[vk] = (scan_code, is_extended)
                            self._enqueue_or_run(("key", vk, scan_code, is_extended, True))
                    else:
                        prev = self._down_keys.pop(vk, (scan_code, is_extended))
                        self._enqueue_or_run(("key", vk, prev[0], prev[1], False))
                    return 1

        return _user32.CallNextHookEx(self._hook_handle, n_code, wparam, lparam)

    def _run_hook_loop(self) -> None:
        self._thread_id = int(_kernel32.GetCurrentThreadId())
        try:
            # For WH_KEYBOARD_LL, hMod must be NULL (0) when running in Python.
            hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, None, 0)
            if not hook:
                raise ctypes.WinError(ctypes.get_last_error())
            self._hook_handle = int(hook)
        except BaseException as exc:
            self._startup_error = exc
            self._ready.set()
            return

        # Force creation of this thread's message queue before signalling ready so
        # an immediate PostThreadMessageW(WM_QUIT) from stop() is never lost.
        msg = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self._ready.set()

        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if self._hook_handle:
                _user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None

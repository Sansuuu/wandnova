"""Windows Raw Input listener using WM_INPUT (ctypes, 64-bit safe).

Registers for:
- Keyboard devices (Usage Page 0x01, Usage 0x06)
- Consumer Control devices (Usage Page 0x0C, Usage 0x01) — media, volume, Home, Back, app keys
- System Control devices (Usage Page 0x01, Usage 0x80) — power/sleep/menu
- Any connected vendor-defined HID interfaces (Usage Page >= 0xFF00) for proprietary OTT buttons
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Optional

from core.device_manager import (
    RIDI_PREPARSEDDATA,
    RIM_TYPEHID,
    RIM_TYPEKEYBOARD,
    DeviceInfo,
    get_device_info,
    list_devices,
)
from core.hid_usages import get_usage_name, get_usage_page_name, get_vk_name

# Window / message constants
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_QUIT = 0x0012
WM_INPUT_DEVICE_CHANGE = 0x00FE
WM_INPUT = 0x00FF
HWND_MESSAGE = wintypes.HWND(-3)

# Raw Input flags
RID_INPUT = 0x10000003
RIDEV_INPUTSINK = 0x00000100
RIDEV_DEVNOTIFY = 0x00002000

GIDC_ARRIVAL = 1
GIDC_REMOVAL = 2

# RAWKEYBOARD flags
RI_KEY_MAKE = 0x00
RI_KEY_BREAK = 0x01
RI_KEY_E0 = 0x02
RI_KEY_E1 = 0x04

# HID parser constants
HidP_Input = 0
HIDP_STATUS_SUCCESS = 0x00110000

# Error codes
ERROR_CLASS_ALREADY_EXISTS = 1410

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(
    LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
        ("dwFlags", wintypes.DWORD),
        ("hwndTarget", wintypes.HWND),
    ]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSize", wintypes.DWORD),
        ("hDevice", wintypes.HANDLE),
        ("wParam", wintypes.WPARAM),
    ]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", wintypes.USHORT),
        ("Flags", wintypes.USHORT),
        ("Reserved", wintypes.USHORT),
        ("VKey", wintypes.USHORT),
        ("Message", wintypes.UINT),
        ("ExtraInformation", wintypes.ULONG),
    ]


class RAWHID_HEADER(ctypes.Structure):
    _fields_ = [
        ("dwSizeHid", wintypes.DWORD),
        ("dwCount", wintypes.DWORD),
    ]


class USAGE_AND_PAGE(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_hid = ctypes.WinDLL("hid", use_last_error=True)

_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE

_user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
_user32.RegisterClassExW.restype = wintypes.ATOM

_user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
_user32.UnregisterClassW.restype = wintypes.BOOL

_user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.HWND,
    wintypes.HMENU,
    wintypes.HINSTANCE,
    wintypes.LPVOID,
]
_user32.CreateWindowExW.restype = wintypes.HWND

_user32.DestroyWindow.argtypes = [wintypes.HWND]
_user32.DestroyWindow.restype = wintypes.BOOL

_user32.DefWindowProcW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
_user32.DefWindowProcW.restype = LRESULT

_user32.GetMessageW.argtypes = [
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
]
_user32.GetMessageW.restype = wintypes.BOOL

_user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
_user32.TranslateMessage.restype = wintypes.BOOL

_user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
_user32.DispatchMessageW.restype = LRESULT

_user32.PostMessageW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
]
_user32.PostMessageW.restype = wintypes.BOOL

_user32.PostQuitMessage.argtypes = [ctypes.c_int]
_user32.PostQuitMessage.restype = None

_user32.RegisterRawInputDevices.argtypes = [
    ctypes.POINTER(RAWINPUTDEVICE),
    wintypes.UINT,
    wintypes.UINT,
]
_user32.RegisterRawInputDevices.restype = wintypes.BOOL

_user32.GetRawInputData.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT,
    wintypes.LPVOID,
    ctypes.POINTER(wintypes.UINT),
    wintypes.UINT,
]
_user32.GetRawInputData.restype = wintypes.UINT

_user32.GetRawInputDeviceInfoW.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT,
    wintypes.LPVOID,
    ctypes.POINTER(wintypes.UINT),
]
_user32.GetRawInputDeviceInfoW.restype = wintypes.UINT

_hid.HidP_MaxUsageListLength.argtypes = [
    ctypes.c_int,
    wintypes.USHORT,
    wintypes.LPVOID,
]
_hid.HidP_MaxUsageListLength.restype = wintypes.ULONG

_hid.HidP_GetUsagesEx.argtypes = [
    ctypes.c_int,
    wintypes.USHORT,
    ctypes.POINTER(USAGE_AND_PAGE),
    ctypes.POINTER(wintypes.ULONG),
    wintypes.LPVOID,
    wintypes.LPVOID,
    wintypes.ULONG,
]
_hid.HidP_GetUsagesEx.restype = ctypes.c_long


@dataclass(frozen=True)
class InputEvent:
    """Normalized button event emitted by RawInputListener."""

    kind: str  # "keyboard" | "consumer" | "hid_raw"
    device: DeviceInfo
    pressed: Optional[bool]  # True=PRESS, False=RELEASE, None=raw state change
    vkey: Optional[int]
    scan_code: Optional[int]
    extended_scan_code: Optional[int]
    key_name: str
    usage_page: Optional[int] = None
    usage: Optional[int] = None
    raw_bytes: bytes = b""
    flags: int = 0
    timestamp: float = 0.0

    @property
    def state_label(self) -> str:
        if self.pressed is True:
            return "PRESS"
        if self.pressed is False:
            return "RELEASE"
        return "REPORT"


EventCallback = Callable[[InputEvent], None]
DeviceChangeCallback = Callable[[int, bool], None]  # (handle, arrived)


class RawInputListener:
    """Background Windows Raw Input listener that tags every event with its source device."""

    def __init__(
        self,
        on_event: EventCallback,
        on_device_change: Optional[DeviceChangeCallback] = None,
        *,
        include_vendor_hid: bool = True,
        include_system_control: bool = True,
    ) -> None:
        self._on_event = on_event
        self._on_device_change = on_device_change
        self._include_vendor_hid = include_vendor_hid
        self._include_system_control = include_system_control

        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._startup_error: Optional[BaseException] = None
        self._hwnd: Optional[int] = None
        self._class_name = f"WandNovaRawInput_{id(self)}"
        self._hinstance = _kernel32.GetModuleHandleW(None)
        self._wndproc = WNDPROC(self._window_proc)

        self._device_cache: dict[int, DeviceInfo] = {}
        self._preparsed_cache: dict[int, Optional[ctypes.Array[ctypes.c_char]]] = {}
        self._hid_active_usages: dict[tuple[int, int], set[tuple[int, int]]] = {}
        self._hid_last_raw: dict[tuple[int, int], bytes] = {}
        self._known_handles: set[int] = set()
        self._lock = threading.Lock()
        self.registered_usages: list[tuple[int, int]] = []

    def start(self, timeout: float = 5.0) -> None:
        """Start the hidden message window and Raw Input loop on a background thread."""
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._startup_error = None
        self._thread = threading.Thread(
            target=self._run_message_loop, name="WandNovaRawInput", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout):
            raise TimeoutError("Timed out starting Windows Raw Input listener thread.")
        if self._startup_error is not None:
            raise self._startup_error

    def stop(self, timeout: float = 2.0) -> None:
        """Gracefully close the message window and stop the listener thread."""
        hwnd = self._hwnd
        if hwnd:
            _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None
        self._hwnd = None

    def __enter__(self) -> RawInputListener:
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.stop()

    def _get_device(self, handle: int) -> DeviceInfo:
        with self._lock:
            cached = self._device_cache.get(handle)
        if cached is not None:
            return cached
        info = get_device_info(handle)
        if handle:
            with self._lock:
                self._device_cache[handle] = info
        return info

    def _invalidate_device(self, handle: int) -> None:
        with self._lock:
            self._device_cache.pop(handle, None)
            self._preparsed_cache.pop(handle, None)
            stale_keys = [k for k in self._hid_active_usages if k[0] == handle]
            for key in stale_keys:
                self._hid_active_usages.pop(key, None)
            stale_raw = [k for k in self._hid_last_raw if k[0] == handle]
            for key in stale_raw:
                self._hid_last_raw.pop(key, None)

    def _get_preparsed_data(self, handle: int) -> Optional[ctypes.Array[ctypes.c_char]]:
        if not handle:
            return None
        with self._lock:
            if handle in self._preparsed_cache:
                return self._preparsed_cache[handle]

        size = wintypes.UINT(0)
        res = _user32.GetRawInputDeviceInfoW(
            handle, RIDI_PREPARSEDDATA, None, ctypes.byref(size)
        )
        if res == 0xFFFFFFFF or size.value == 0:
            with self._lock:
                self._preparsed_cache[handle] = None
            return None

        buf = ctypes.create_string_buffer(size.value)
        actual = wintypes.UINT(size.value)
        res = _user32.GetRawInputDeviceInfoW(
            handle, RIDI_PREPARSEDDATA, buf, ctypes.byref(actual)
        )
        result = buf if res != 0xFFFFFFFF else None
        with self._lock:
            self._preparsed_cache[handle] = result
        return result

    def _register_devices(self, hwnd: int) -> None:
        flags = RIDEV_INPUTSINK | RIDEV_DEVNOTIFY
        targets: list[tuple[int, int]] = [
            (0x01, 0x06),  # Generic Desktop: Keyboard
            (0x0C, 0x01),  # Consumer Control (media, volume, Home, Back, OTT/app keys)
        ]
        if self._include_system_control:
            targets.append((0x01, 0x80))  # System Control (power, sleep, menu)

        # Register any connected vendor-defined HID collections (e.g. proprietary OTT keys).
        if self._include_vendor_hid:
            try:
                for dev in list_devices(include_all_hid=True):
                    if dev.usage_page is not None and dev.usage is not None:
                        if dev.usage_page >= 0xFF00:
                            pair = (dev.usage_page, dev.usage)
                            if pair not in targets:
                                targets.append(pair)
            except OSError:
                pass

        # Snapshot already-connected handles so initial RIDEV_DEVNOTIFY arrival
        # bursts do not spam device-connected callbacks on startup.
        try:
            with self._lock:
                self._known_handles = {
                    dev.handle
                    for dev in list_devices(include_mice=True, include_all_hid=True)
                    if dev.handle
                }
        except OSError:
            pass

        # Register core interfaces first; tolerate optional vendor page rejections.
        registered: list[tuple[int, int]] = []
        core_targets = targets[:2]
        rid_array = (RAWINPUTDEVICE * len(core_targets))()
        for idx, (page, usage) in enumerate(core_targets):
            rid_array[idx].usUsagePage = page
            rid_array[idx].usUsage = usage
            rid_array[idx].dwFlags = flags
            rid_array[idx].hwndTarget = hwnd

        if not _user32.RegisterRawInputDevices(
            rid_array, len(core_targets), ctypes.sizeof(RAWINPUTDEVICE)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        registered.extend(core_targets)

        for page, usage in targets[2:]:
            rid = RAWINPUTDEVICE(page, usage, flags, hwnd)
            if _user32.RegisterRawInputDevices(
                ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE)
            ):
                registered.append((page, usage))

        self.registered_usages = registered

    def _run_message_loop(self) -> None:
        hwnd = None
        try:
            wndclass = WNDCLASSEXW()
            wndclass.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wndclass.lpfnWndProc = self._wndproc
            wndclass.hInstance = self._hinstance
            wndclass.lpszClassName = self._class_name

            atom = _user32.RegisterClassExW(ctypes.byref(wndclass))
            if not atom:
                err = ctypes.get_last_error()
                if err != ERROR_CLASS_ALREADY_EXISTS:
                    raise ctypes.WinError(err)

            hwnd = _user32.CreateWindowExW(
                0,
                self._class_name,
                "WandNova Raw Input Sink",
                0,
                0,
                0,
                0,
                0,
                HWND_MESSAGE,
                None,
                self._hinstance,
                None,
            )
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())

            self._hwnd = int(hwnd)
            self._register_devices(self._hwnd)
        except BaseException as exc:
            self._startup_error = exc
            self._ready.set()
            return

        self._ready.set()

        msg = wintypes.MSG()
        while True:
            ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            _user32.TranslateMessage(ctypes.byref(msg))
            _user32.DispatchMessageW(ctypes.byref(msg))

        _user32.UnregisterClassW(self._class_name, self._hinstance)

    def _window_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_INPUT:
            self._handle_wm_input(lparam)
            return 0
        if msg == WM_INPUT_DEVICE_CHANGE:
            handle = int(lparam) if lparam else 0
            arrived = wparam == GIDC_ARRIVAL
            if arrived:
                with self._lock:
                    if handle in self._known_handles:
                        return 0
                    if handle:
                        self._known_handles.add(handle)
            elif wparam == GIDC_REMOVAL:
                self._invalidate_device(handle)
                with self._lock:
                    self._known_handles.discard(handle)
            if self._on_device_change is not None:
                try:
                    self._on_device_change(handle, arrived)
                except Exception:
                    pass
            return 0
        if msg == WM_CLOSE:
            _user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            _user32.PostQuitMessage(0)
            return 0
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _handle_wm_input(self, hrawinput: int) -> None:
        header_size = ctypes.sizeof(RAWINPUTHEADER)
        size = wintypes.UINT(0)
        res = _user32.GetRawInputData(
            hrawinput, RID_INPUT, None, ctypes.byref(size), header_size
        )
        if res == 0xFFFFFFFF or size.value < header_size:
            return

        buf = ctypes.create_string_buffer(size.value)
        actual = wintypes.UINT(size.value)
        res = _user32.GetRawInputData(
            hrawinput, RID_INPUT, buf, ctypes.byref(actual), header_size
        )
        if res == 0xFFFFFFFF or res < header_size:
            return

        header = RAWINPUTHEADER.from_buffer_copy(buf.raw[:header_size])
        handle = int(header.hDevice) if header.hDevice else 0
        device = self._get_device(handle)
        now = time.monotonic()

        if header.dwType == RIM_TYPEKEYBOARD:
            self._process_keyboard(buf.raw[header_size:], device, now)
        elif header.dwType == RIM_TYPEHID:
            self._process_hid(buf.raw[header_size:], device, now)

    def _process_keyboard(self, payload: bytes, device: DeviceInfo, now: float) -> None:
        if len(payload) < ctypes.sizeof(RAWKEYBOARD):
            return
        kb = RAWKEYBOARD.from_buffer_copy(payload[: ctypes.sizeof(RAWKEYBOARD)])
        flags = int(kb.Flags)
        make_code = int(kb.MakeCode)
        vkey = int(kb.VKey)

        is_break = bool(flags & RI_KEY_BREAK)
        is_e0 = bool(flags & RI_KEY_E0)
        is_e1 = bool(flags & RI_KEY_E1)
        is_extended = is_e0 or is_e1

        if is_e0:
            ext_scan = 0xE000 | make_code
        elif is_e1:
            ext_scan = 0xE100 | make_code
        else:
            ext_scan = make_code

        key_name = get_vk_name(vkey, scan_code=make_code, is_extended=is_extended)
        event = InputEvent(
            kind="keyboard",
            device=device,
            pressed=not is_break,
            vkey=vkey,
            scan_code=make_code,
            extended_scan_code=ext_scan,
            key_name=key_name,
            flags=flags,
            timestamp=now,
        )
        self._on_event(event)

    def _process_hid(self, payload: bytes, device: DeviceInfo, now: float) -> None:
        hid_hdr_size = ctypes.sizeof(RAWHID_HEADER)
        if len(payload) < hid_hdr_size:
            return
        hid_hdr = RAWHID_HEADER.from_buffer_copy(payload[:hid_hdr_size])
        report_size = int(hid_hdr.dwSizeHid)
        report_count = int(hid_hdr.dwCount)
        if report_size <= 0 or report_count <= 0:
            return

        data_offset = hid_hdr_size
        preparsed = self._get_preparsed_data(device.handle)

        for idx in range(report_count):
            start = data_offset + idx * report_size
            end = start + report_size
            if end > len(payload):
                break
            report = payload[start:end]
            report_id = report[0] if report else 0
            state_key = (device.handle, report_id)

            decoded = self._decode_hid_usages(preparsed, report)
            if decoded is not None:
                prev = self._hid_active_usages.get(state_key, set())
                pressed_set = decoded - prev
                released_set = prev - decoded
                self._hid_active_usages[state_key] = decoded

                for usage_page, usage in sorted(pressed_set):
                    self._on_event(
                        InputEvent(
                            kind="consumer",
                            device=device,
                            pressed=True,
                            vkey=None,
                            scan_code=None,
                            extended_scan_code=None,
                            key_name=get_usage_name(usage_page, usage),
                            usage_page=usage_page,
                            usage=usage,
                            raw_bytes=report,
                            timestamp=now,
                        )
                    )
                for usage_page, usage in sorted(released_set):
                    self._on_event(
                        InputEvent(
                            kind="consumer",
                            device=device,
                            pressed=False,
                            vkey=None,
                            scan_code=None,
                            extended_scan_code=None,
                            key_name=get_usage_name(usage_page, usage),
                            usage_page=usage_page,
                            usage=usage,
                            raw_bytes=report,
                            timestamp=now,
                        )
                    )
                if pressed_set or released_set:
                    self._hid_last_raw[state_key] = report
                    continue

                # If decoded usages stayed empty, still surface raw byte changes
                # (catches vendor-specific OTT buttons encoded as raw values).
                if not decoded and not prev:
                    last_raw = self._hid_last_raw.get(state_key)
                    if last_raw != report:
                        self._hid_last_raw[state_key] = report
                        page = device.usage_page or 0
                        # All-zero payload (after report ID) indicates release.
                        payload_body = report[1:] if len(report) > 1 else report
                        pressed_flag: Optional[bool]
                        if last_raw is None:
                            pressed_flag = True if any(payload_body) else False
                        else:
                            pressed_flag = True if any(payload_body) else False
                        self._on_event(
                            InputEvent(
                                kind="hid_raw",
                                device=device,
                                pressed=pressed_flag,
                                vkey=None,
                                scan_code=None,
                                extended_scan_code=None,
                                key_name=f"{get_usage_page_name(page)} Raw Report",
                                usage_page=device.usage_page,
                                usage=device.usage,
                                raw_bytes=report,
                                timestamp=now,
                            )
                        )
            else:
                # No preparsed descriptor or parser unsupported: emit raw report on change.
                last_raw = self._hid_last_raw.get(state_key)
                if last_raw != report:
                    self._hid_last_raw[state_key] = report
                    page = device.usage_page or 0
                    payload_body = report[1:] if len(report) > 1 else report
                    self._on_event(
                        InputEvent(
                            kind="hid_raw",
                            device=device,
                            pressed=True if any(payload_body) else False,
                            vkey=None,
                            scan_code=None,
                            extended_scan_code=None,
                            key_name=f"{get_usage_page_name(page)} Raw Report",
                            usage_page=device.usage_page,
                            usage=device.usage,
                            raw_bytes=report,
                            timestamp=now,
                        )
                    )

    @staticmethod
    def _decode_hid_usages(
        preparsed: Optional[ctypes.Array[ctypes.c_char]],
        report: bytes,
    ) -> Optional[set[tuple[int, int]]]:
        """Decode currently active (usage_page, usage) pairs via hid.dll."""
        if preparsed is None or not report:
            return None

        max_len = _hid.HidP_MaxUsageListLength(HidP_Input, 0, preparsed)
        if max_len == 0:
            return None

        usage_buf = (USAGE_AND_PAGE * max_len)()
        usage_len = wintypes.ULONG(max_len)
        report_buf = ctypes.create_string_buffer(report, len(report))

        status = _hid.HidP_GetUsagesEx(
            HidP_Input,
            0,
            usage_buf,
            ctypes.byref(usage_len),
            preparsed,
            report_buf,
            len(report),
        )
        # Treat unsigned/signed NTSTATUS identically.
        if (status & 0xFFFFFFFF) != HIDP_STATUS_SUCCESS:
            return None

        active: set[tuple[int, int]] = set()
        for idx in range(usage_len.value):
            entry = usage_buf[idx]
            active.add((int(entry.UsagePage), int(entry.Usage)))
        return active

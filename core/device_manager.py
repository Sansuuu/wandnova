"""Windows Raw Input HID & Keyboard device enumeration and metadata resolution."""

from __future__ import annotations

import ctypes
import re
from ctypes import wintypes
from dataclasses import dataclass
from typing import Optional

from core.hid_usages import get_usage_name, get_usage_page_name

# Raw Input device type constants
RIM_TYPEMOUSE = 0
RIM_TYPEKEYBOARD = 1
RIM_TYPEHID = 2

# GetRawInputDeviceInfo commands
RIDI_PREPARSEDDATA = 0x20000005
RIDI_DEVICENAME = 0x20000007
RIDI_DEVICEINFO = 0x2000000B

# CreateFile constants for non-intrusive HID metadata reads
OPEN_EXISTING = 3
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

_USB_VID_PID_RE = re.compile(r"VID_([0-9A-Fa-f]{4}).*?PID_([0-9A-Fa-f]{4})", re.IGNORECASE)
_BT_VID_PID_RE = re.compile(
    r"VID&([0-9A-Fa-f]{4,8}).*?PID&([0-9A-Fa-f]{4})", re.IGNORECASE
)
_BTH_MAC_RE = re.compile(r"_(?:LOCALMFG&\w+_)?([0-9A-Fa-f]{12})(?:[#&]|$)", re.IGNORECASE)


class RAWINPUTDEVICELIST(ctypes.Structure):
    _fields_ = [
        ("hDevice", wintypes.HANDLE),
        ("dwType", wintypes.DWORD),
    ]


class RID_DEVICE_INFO_MOUSE(ctypes.Structure):
    _fields_ = [
        ("dwId", wintypes.DWORD),
        ("dwNumberOfButtons", wintypes.DWORD),
        ("dwSampleRate", wintypes.DWORD),
        ("fHasHorizontalWheel", wintypes.BOOL),
    ]


class RID_DEVICE_INFO_KEYBOARD(ctypes.Structure):
    _fields_ = [
        ("dwType", wintypes.DWORD),
        ("dwSubType", wintypes.DWORD),
        ("dwKeyboardMode", wintypes.DWORD),
        ("dwNumberOfFunctionKeys", wintypes.DWORD),
        ("dwNumberOfIndicators", wintypes.DWORD),
        ("dwNumberOfKeysTotal", wintypes.DWORD),
    ]


class RID_DEVICE_INFO_HID(ctypes.Structure):
    _fields_ = [
        ("dwVendorId", wintypes.DWORD),
        ("dwProductId", wintypes.DWORD),
        ("dwVersionNumber", wintypes.DWORD),
        ("usUsagePage", wintypes.USHORT),
        ("usUsage", wintypes.USHORT),
    ]


class _RID_DEVICE_INFO_UNION(ctypes.Union):
    _fields_ = [
        ("mouse", RID_DEVICE_INFO_MOUSE),
        ("keyboard", RID_DEVICE_INFO_KEYBOARD),
        ("hid", RID_DEVICE_INFO_HID),
    ]


class RID_DEVICE_INFO(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("dwType", wintypes.DWORD),
        ("u", _RID_DEVICE_INFO_UNION),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_hid = ctypes.WinDLL("hid", use_last_error=True)

_user32.GetRawInputDeviceList.argtypes = [
    ctypes.POINTER(RAWINPUTDEVICELIST),
    ctypes.POINTER(wintypes.UINT),
    wintypes.UINT,
]
_user32.GetRawInputDeviceList.restype = wintypes.UINT

_user32.GetRawInputDeviceInfoW.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT,
    wintypes.LPVOID,
    ctypes.POINTER(wintypes.UINT),
]
_user32.GetRawInputDeviceInfoW.restype = wintypes.UINT

_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE

_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

_hid.HidD_GetProductString.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.ULONG]
_hid.HidD_GetProductString.restype = wintypes.BOOLEAN

_hid.HidD_GetManufacturerString.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.ULONG]
_hid.HidD_GetManufacturerString.restype = wintypes.BOOLEAN


@dataclass(frozen=True)
class DeviceInfo:
    """Metadata describing a connected Raw Input HID or Keyboard device."""

    handle: int
    device_type: int
    device_type_name: str
    name: str
    manufacturer: Optional[str]
    vid: Optional[int]
    pid: Optional[int]
    usage_page: Optional[int]
    usage: Optional[int]
    usage_label: str
    connection: str
    path: str

    @property
    def handle_hex(self) -> str:
        return f"0x{self.handle:016X}" if self.handle > 0xFFFFFFFF else f"0x{self.handle:08X}"

    @property
    def vid_hex(self) -> str:
        return f"{self.vid:04X}" if self.vid is not None else "----"

    @property
    def pid_hex(self) -> str:
        return f"{self.pid:04X}" if self.pid is not None else "----"

    @property
    def vid_pid(self) -> str:
        if self.vid is None and self.pid is None:
            return "N/A"
        return f"{self.vid_hex}:{self.pid_hex}"

    @property
    def is_keyboard(self) -> bool:
        return self.device_type == RIM_TYPEKEYBOARD

    @property
    def is_consumer_control(self) -> bool:
        return self.device_type == RIM_TYPEHID and self.usage_page == 0x0C

    @property
    def is_system_control(self) -> bool:
        return (
            self.device_type == RIM_TYPEHID
            and self.usage_page == 0x01
            and self.usage == 0x80
        )

    @property
    def is_remote_candidate(self) -> bool:
        """True for devices relevant to TV remote sniffing (Keyboard/Consumer/System/Vendor)."""
        if self.device_type == RIM_TYPEKEYBOARD:
            return True
        if self.device_type == RIM_TYPEHID:
            if self.usage_page == 0x0C:
                return True
            if self.usage_page == 0x01 and self.usage in (0x06, 0x07, 0x80):
                return True
            if self.usage_page is not None and self.usage_page >= 0xFF00:
                return True
        return False


def _parse_vid_pid(path: str) -> tuple[Optional[int], Optional[int]]:
    """Extract USB or Bluetooth VID/PID from a Windows device interface path."""
    match = _USB_VID_PID_RE.search(path)
    if match:
        return int(match.group(1), 16), int(match.group(2), 16)

    match = _BT_VID_PID_RE.search(path)
    if match:
        vid_raw = match.group(1)
        # Bluetooth PNP IDs often prefix a 4-hex VID source (e.g. 0002045E -> 045E).
        vid_hex = vid_raw[-4:] if len(vid_raw) > 4 else vid_raw
        return int(vid_hex, 16), int(match.group(2), 16)

    return None, None


def _detect_connection(path: str) -> str:
    """Infer transport/bus type from the Windows Raw Input device path."""
    upper = path.upper()
    if "BTHLE" in upper or "00001812-0000-1000-8000-00805F9B34FB" in upper:
        return "Bluetooth LE"
    if "BTHENUM" in upper or "00001124-0000-1000-8000-00805F9B34FB" in upper:
        return "Bluetooth"
    if "ACPI\\" in upper or "ACPI#" in upper or "PNP0303" in upper or "I8042" in upper:
        return "PS/2 / Internal"
    if "RDP_" in upper or "TERMINPUT" in upper:
        return "Virtual / RDP"
    if "VHID" in upper or "ROOT#" in upper:
        return "Virtual HID"
    if "HID#" in upper and "VID_" in upper:
        return "USB / Wireless"
    return "HID / Unknown"


def _read_hid_strings(path: str) -> tuple[Optional[str], Optional[str]]:
    """Query HID product and manufacturer strings without requiring exclusive access."""
    if not path:
        return None, None

    handle = _kernel32.CreateFileW(
        path,
        0,  # Zero desired access permits metadata queries even on locked keyboards.
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None,
    )
    if not handle or handle == INVALID_HANDLE_VALUE:
        return None, None

    try:
        buf = ctypes.create_unicode_buffer(256)
        product: Optional[str] = None
        manufacturer: Optional[str] = None
        if _hid.HidD_GetProductString(handle, buf, ctypes.sizeof(buf)):
            val = buf.value.strip()
            if val:
                product = val

        buf = ctypes.create_unicode_buffer(256)
        if _hid.HidD_GetManufacturerString(handle, buf, ctypes.sizeof(buf)):
            val = buf.value.strip()
            if val:
                manufacturer = val

        return product, manufacturer
    finally:
        _kernel32.CloseHandle(handle)


def _clean_registry_desc(raw: str) -> str:
    """Strip INF localization prefix like '@keyboard.inf,%hid.kb%;HID Keyboard Device'."""
    text = raw.strip()
    if ";" in text and text.startswith("@"):
        return text.split(";", 1)[1].strip()
    return text


def _read_registry_device_name(path: str) -> Optional[str]:
    """Look up FriendlyName or DeviceDesc from HKLM\\SYSTEM\\CurrentControlSet\\Enum."""
    if not path:
        return None

    import winreg

    normalized = path
    if normalized.startswith("\\\\?\\"):
        normalized = normalized[4:]

    parts = normalized.split("#")
    if len(parts) < 3:
        return None

    reg_path = rf"SYSTEM\CurrentControlSet\Enum\{parts[0]}\{parts[1]}\{parts[2]}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path) as key:
            for value_name in ("FriendlyName", "DeviceDesc"):
                try:
                    raw, _ = winreg.QueryValueEx(key, value_name)
                    cleaned = _clean_registry_desc(str(raw))
                    if cleaned:
                        return cleaned
                except OSError:
                    continue
    except OSError:
        return None
    return None


def _read_bluetooth_friendly_name(path: str) -> Optional[str]:
    """Resolve the paired Bluetooth / BLE device name from its 12-hex MAC in the path."""
    if not path:
        return None
    upper = path.upper()
    if not any(tag in upper for tag in ("BTHLE", "BTHENUM", "00001812-", "00001124-")):
        return None

    match = _BTH_MAC_RE.search(path)
    if not match:
        return None
    mac = match.group(1).lower()

    import winreg

    for base in (r"SYSTEM\CurrentControlSet\Enum\BTHLE", r"SYSTEM\CurrentControlSet\Enum\BTHENUM"):
        subkey_path = rf"{base}\Dev_{mac}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey_path) as dev_key:
                idx = 0
                while True:
                    try:
                        inst = winreg.EnumKey(dev_key, idx)
                        idx += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(dev_key, inst) as inst_key:
                            friendly, _ = winreg.QueryValueEx(inst_key, "FriendlyName")
                            cleaned = str(friendly).strip()
                            if cleaned:
                                return cleaned
                    except OSError:
                        continue
        except OSError:
            continue
    return None


def _get_raw_device_path(handle: int) -> str:
    size = wintypes.UINT(0)
    res = _user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, None, ctypes.byref(size))
    if res == 0xFFFFFFFF or size.value == 0:
        return ""
    buf = ctypes.create_unicode_buffer(size.value + 1)
    actual = wintypes.UINT(size.value + 1)
    res = _user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, buf, ctypes.byref(actual))
    if res == 0xFFFFFFFF:
        return ""
    return buf.value


def _get_raw_device_info(handle: int) -> Optional[RID_DEVICE_INFO]:
    info = RID_DEVICE_INFO()
    info.cbSize = ctypes.sizeof(RID_DEVICE_INFO)
    size = wintypes.UINT(info.cbSize)
    res = _user32.GetRawInputDeviceInfoW(
        handle, RIDI_DEVICEINFO, ctypes.byref(info), ctypes.byref(size)
    )
    if res == 0xFFFFFFFF:
        return None
    return info


def get_device_info(handle: int, dw_type: Optional[int] = None) -> DeviceInfo:
    """Resolve full metadata for a single Raw Input device handle."""
    if not handle:
        return DeviceInfo(
            handle=0,
            device_type=dw_type if dw_type is not None else -1,
            device_type_name="Synthetic/Unknown",
            name="Unknown / Synthetic Input (hDevice=0)",
            manufacturer=None,
            vid=None,
            pid=None,
            usage_page=None,
            usage=None,
            usage_label="N/A",
            connection="Virtual / Injected",
            path="",
        )

    path = _get_raw_device_path(handle)
    raw_info = _get_raw_device_info(handle)
    resolved_type = raw_info.dwType if raw_info is not None else (dw_type if dw_type is not None else -1)

    vid, pid = _parse_vid_pid(path)
    usage_page: Optional[int] = None
    usage: Optional[int] = None

    if raw_info is not None and resolved_type == RIM_TYPEHID:
        hid_info = raw_info.hid
        if hid_info.dwVendorId and vid is None:
            vid = int(hid_info.dwVendorId) & 0xFFFF
        if hid_info.dwProductId and pid is None:
            pid = int(hid_info.dwProductId) & 0xFFFF
        usage_page = int(hid_info.usUsagePage)
        usage = int(hid_info.usUsage)

    if resolved_type == RIM_TYPEKEYBOARD:
        type_name = "Keyboard"
        usage_label = "Keyboard (0x01:0x06)"
    elif resolved_type == RIM_TYPEMOUSE:
        type_name = "Mouse"
        usage_label = "Mouse (0x01:0x02)"
    elif resolved_type == RIM_TYPEHID:
        type_name = "HID"
        if usage_page is not None and usage is not None:
            page_name = get_usage_page_name(usage_page)
            usage_name = get_usage_name(usage_page, usage)
            usage_label = f"{usage_name} ({usage_page:#04x}:{usage:#04x})"
            if usage_page == 0x0C:
                type_name = "HID Consumer"
            elif usage_page == 0x01 and usage == 0x80:
                type_name = "HID System"
            elif usage_page >= 0xFF00:
                type_name = "HID Vendor"
            else:
                type_name = f"HID ({page_name})"
        else:
            usage_label = "HID"
    else:
        type_name = "Unknown"
        usage_label = "Unknown"

    product, manufacturer = _read_hid_strings(path)
    reg_name = _read_registry_device_name(path)
    bt_name = _read_bluetooth_friendly_name(path)

    # Prefer the paired Bluetooth friendly name (e.g. "TS Binge+") or HID product string.
    if bt_name:
        base_desc = product or reg_name
        if base_desc and bt_name.lower() not in base_desc.lower():
            name = f"{bt_name} ({base_desc})"
        else:
            name = bt_name
    elif product and reg_name and product.lower() != reg_name.lower():
        name = product
    else:
        name = product or reg_name or f"Unnamed {type_name} Device"

    connection = _detect_connection(path)

    return DeviceInfo(
        handle=int(handle),
        device_type=resolved_type,
        device_type_name=type_name,
        name=name,
        manufacturer=manufacturer,
        vid=vid,
        pid=pid,
        usage_page=usage_page,
        usage=usage,
        usage_label=usage_label,
        connection=connection,
        path=path,
    )


def list_devices(
    *,
    include_mice: bool = False,
    include_all_hid: bool = False,
) -> list[DeviceInfo]:
    """Enumerate connected Windows Raw Input devices.

    By default, returns Keyboard, HID Consumer Control, HID System Control, and
    vendor-defined HID collections — the interfaces TV remotes commonly use.
    """
    num_devices = wintypes.UINT(0)
    struct_size = ctypes.sizeof(RAWINPUTDEVICELIST)
    res = _user32.GetRawInputDeviceList(None, ctypes.byref(num_devices), struct_size)
    if res == 0xFFFFFFFF:
        raise ctypes.WinError(ctypes.get_last_error())
    if num_devices.value == 0:
        return []

    # Allocate slightly larger buffer in case a device arrives between calls.
    count = num_devices.value
    device_list = (RAWINPUTDEVICELIST * count)()
    actual = wintypes.UINT(count)
    res = _user32.GetRawInputDeviceList(device_list, ctypes.byref(actual), struct_size)
    if res == 0xFFFFFFFF:
        raise ctypes.WinError(ctypes.get_last_error())

    devices: list[DeviceInfo] = []
    for idx in range(res):
        entry = device_list[idx]
        handle_val = int(entry.hDevice) if entry.hDevice else 0
        dev_type = int(entry.dwType)

        if dev_type == RIM_TYPEMOUSE and not include_mice:
            continue

        info = get_device_info(handle_val, dw_type=dev_type)
        if not include_all_hid and not include_mice and not info.is_remote_candidate:
            continue

        devices.append(info)

    # Sort nicely: Bluetooth first, then Keyboard/Consumer, then by name.
    def _sort_key(d: DeviceInfo) -> tuple[int, int, str]:
        bt_rank = 0 if "Bluetooth" in d.connection else 1
        type_rank = 0 if d.is_keyboard else (1 if d.is_consumer_control else 2)
        return (bt_rank, type_rank, d.name.lower())

    devices.sort(key=_sort_key)
    return devices

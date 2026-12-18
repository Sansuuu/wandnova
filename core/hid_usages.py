"""Lookup tables and formatting helpers for Windows VK codes and HID usages."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

# Windows Virtual Key code names (focused on keyboard, TV remote, media, and browser keys).
VK_NAMES: dict[int, str] = {
    0x01: "VK_LBUTTON",
    0x02: "VK_RBUTTON",
    0x03: "VK_CANCEL",
    0x04: "VK_MBUTTON",
    0x05: "VK_XBUTTON1",
    0x06: "VK_XBUTTON2",
    0x08: "VK_BACK",
    0x09: "VK_TAB",
    0x0C: "VK_CLEAR",
    0x0D: "VK_RETURN (Enter/Select)",
    0x10: "VK_SHIFT",
    0x11: "VK_CONTROL",
    0x12: "VK_MENU (Alt)",
    0x13: "VK_PAUSE",
    0x14: "VK_CAPITAL (CapsLock)",
    0x1B: "VK_ESCAPE (Back)",
    0x20: "VK_SPACE",
    0x21: "VK_PRIOR (PageUp/Ch+)",
    0x22: "VK_NEXT (PageDown/Ch-)",
    0x23: "VK_END",
    0x24: "VK_HOME",
    0x25: "VK_LEFT (D-Pad Left)",
    0x26: "VK_UP (D-Pad Up)",
    0x27: "VK_RIGHT (D-Pad Right)",
    0x28: "VK_DOWN (D-Pad Down)",
    0x29: "VK_SELECT",
    0x2A: "VK_PRINT",
    0x2B: "VK_EXECUTE",
    0x2C: "VK_SNAPSHOT (PrintScreen)",
    0x2D: "VK_INSERT",
    0x2E: "VK_DELETE",
    0x2F: "VK_HELP",
    0x5B: "VK_LWIN (Home/Meta)",
    0x5C: "VK_RWIN",
    0x5D: "VK_APPS (ContextMenu)",
    0x5F: "VK_SLEEP",
    0x6A: "VK_MULTIPLY",
    0x6B: "VK_ADD",
    0x6C: "VK_SEPARATOR",
    0x6D: "VK_SUBTRACT",
    0x6E: "VK_DECIMAL",
    0x6F: "VK_DIVIDE",
    0x90: "VK_NUMLOCK",
    0x91: "VK_SCROLL",
    0xA0: "VK_LSHIFT",
    0xA1: "VK_RSHIFT",
    0xA2: "VK_LCONTROL",
    0xA3: "VK_RCONTROL",
    0xA4: "VK_LMENU (Left Alt)",
    0xA5: "VK_RMENU (Right Alt)",
    0xA6: "VK_BROWSER_BACK",
    0xA7: "VK_BROWSER_FORWARD",
    0xA8: "VK_BROWSER_REFRESH",
    0xA9: "VK_BROWSER_STOP",
    0xAA: "VK_BROWSER_SEARCH",
    0xAB: "VK_BROWSER_FAVORITES",
    0xAC: "VK_BROWSER_HOME",
    0xAD: "VK_VOLUME_MUTE",
    0xAE: "VK_VOLUME_DOWN",
    0xAF: "VK_VOLUME_UP",
    0xB0: "VK_MEDIA_NEXT_TRACK",
    0xB1: "VK_MEDIA_PREV_TRACK",
    0xB2: "VK_MEDIA_STOP",
    0xB3: "VK_MEDIA_PLAY_PAUSE",
    0xB4: "VK_LAUNCH_MAIL",
    0xB5: "VK_LAUNCH_MEDIA_SELECT",
    0xB6: "VK_LAUNCH_APP1",
    0xB7: "VK_LAUNCH_APP2",
    0xBA: "VK_OEM_1 (;)",
    0xBB: "VK_OEM_PLUS (=)",
    0xBC: "VK_OEM_COMMA (,)",
    0xBD: "VK_OEM_MINUS (-)",
    0xBE: "VK_OEM_PERIOD (.)",
    0xBF: "VK_OEM_2 (/)",
    0xC0: "VK_OEM_3 (`)",
    0xDB: "VK_OEM_4 ([)",
    0xDC: "VK_OEM_5 (\\)",
    0xDD: "VK_OEM_6 (])",
    0xDE: "VK_OEM_7 (')",
    0xFF: "VK_NONE (0xFF Overrun/Placeholder)",
}

# Digits 0-9
for _digit in range(10):
    VK_NAMES[0x30 + _digit] = f"VK_{_digit}"
    VK_NAMES[0x60 + _digit] = f"VK_NUMPAD{_digit}"

# Letters A-Z
for _ch in range(ord("A"), ord("Z") + 1):
    VK_NAMES[_ch] = f"VK_{chr(_ch)}"

# Function keys F1-F24
for _fn in range(1, 25):
    VK_NAMES[0x70 + _fn - 1] = f"VK_F{_fn}"

# Common HID Usage Page labels.
USAGE_PAGE_NAMES: dict[int, str] = {
    0x01: "Generic Desktop",
    0x02: "Simulation Controls",
    0x04: "Sport Controls",
    0x05: "Game Controls",
    0x06: "Generic Device Controls",
    0x07: "Keyboard/Keypad",
    0x08: "LED",
    0x09: "Button",
    0x0C: "Consumer Control",
    0x0D: "Digitizer",
    0x8C: "Barcode Scanner",
}

# Generic Desktop Page (0x01) usages.
GENERIC_DESKTOP_USAGES: dict[int, str] = {
    0x01: "Pointer",
    0x02: "Mouse",
    0x04: "Joystick",
    0x05: "Game Pad",
    0x06: "Keyboard",
    0x07: "Keypad",
    0x08: "Multi-axis Controller",
    0x80: "System Control",
    0x81: "System Power Down",
    0x82: "System Sleep",
    0x83: "System Wake Up",
    0x84: "System Context Menu",
    0x85: "System Main Menu",
    0x86: "System App Menu",
    0x87: "System Menu Help",
    0x88: "System Menu Exit",
    0x89: "System Menu Select",
    0x8A: "System Menu Right",
    0x8B: "System Menu Left",
    0x8C: "System Menu Up",
    0x8D: "System Menu Down",
}

# Consumer Page (0x0C) usages commonly emitted by Android TV / Bluetooth remotes.
CONSUMER_USAGES: dict[int, str] = {
    0x01: "Consumer Control",
    0x04: "Microphone / Voice",
    0x30: "Power",
    0x31: "Reset",
    0x32: "Sleep",
    0x34: "Sleep Mode",
    0x40: "Menu",
    0x41: "Menu Pick (Select/OK)",
    0x42: "Menu Up (D-Pad Up)",
    0x43: "Menu Down (D-Pad Down)",
    0x44: "Menu Left (D-Pad Left)",
    0x45: "Menu Right (D-Pad Right)",
    0x46: "Menu Escape (Back)",
    0x60: "Data On Screen (Info)",
    0x61: "Closed Caption (Subtitles)",
    0x65: "Snapshot",
    0x67: "Broadcast Mode",
    0x69: "Red Color Button",
    0x6A: "Green Color Button",
    0x6B: "Blue Color Button",
    0x6C: "Yellow Color Button",
    0x6D: "Aspect",
    0x80: "Selection",
    0x83: "Recall Last",
    0x89: "Media Select TV",
    0x8D: "Media Select Program Guide (EPG)",
    0x8E: "Media Select DVD",
    0x94: "Quit",
    0x95: "Help",
    0x96: "Media Select Cable",
    0x98: "Media Select Satellite",
    0x9A: "Media Select Home",
    0x9B: "Media Select Call",
    0x9C: "Channel Increment (Ch+)",
    0x9D: "Channel Decrement (Ch-)",
    0xB0: "Play",
    0xB1: "Pause",
    0xB2: "Record",
    0xB3: "Fast Forward",
    0xB4: "Rewind",
    0xB5: "Scan Next Track",
    0xB6: "Scan Previous Track",
    0xB7: "Stop",
    0xB8: "Eject",
    0xBB: "Repeat",
    0xBC: "Random Play",
    0xCD: "Play/Pause",
    0xCF: "Voice Command",
    0xE2: "Mute",
    0xE9: "Volume Increment (Vol+)",
    0xEA: "Volume Decrement (Vol-)",
    0x183: "AL Consumer Control Config",
    0x18A: "AL Email Reader",
    0x192: "AL Calculator",
    0x194: "AL Local Machine Browser",
    0x196: "AL Internet Browser",
    0x19E: "AL Terminal Lock/Screensaver",
    0x1A2: "AL File Browser",
    0x1B8: "AL Movie Browser",
    0x1BC: "AL Documents",
    0x1C7: "AL Audio Player",
    0x201: "AC New",
    0x202: "AC Open",
    0x204: "AC Exit",
    0x208: "AC Print",
    0x209: "AC Properties",
    0x21A: "AC Undo",
    0x21F: "AC Find",
    0x221: "AC Search",
    0x222: "AC Go To",
    0x223: "AC Home",
    0x224: "AC Back",
    0x225: "AC Forward",
    0x226: "AC Stop",
    0x227: "AC Refresh",
    0x22A: "AC Bookmarks",
    0x238: "AC Pan",
}

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetKeyNameTextW.argtypes = [wintypes.LONG, wintypes.LPWSTR, ctypes.c_int]
_user32.GetKeyNameTextW.restype = ctypes.c_int


def get_vk_name(vkey: int, scan_code: int = 0, is_extended: bool = False) -> str:
    """Return a readable name for a Windows Virtual Key code."""
    name = VK_NAMES.get(vkey)
    if name:
        return name

    # Fallback to Windows GetKeyNameTextW for locale/OEM keys.
    if scan_code:
        lparam = (scan_code & 0xFF) << 16
        if is_extended:
            lparam |= 1 << 24
        buf = ctypes.create_unicode_buffer(64)
        length = _user32.GetKeyNameTextW(lparam, buf, len(buf))
        if length > 0:
            return f"VK_0x{vkey:02X} ({buf.value})"

    return f"VK_0x{vkey:02X}"


def get_usage_page_name(usage_page: int) -> str:
    """Return a friendly label for an HID usage page."""
    if usage_page in USAGE_PAGE_NAMES:
        return USAGE_PAGE_NAMES[usage_page]
    if 0xFF00 <= usage_page <= 0xFFFF:
        return f"Vendor-Defined (0x{usage_page:04X})"
    return f"UsagePage 0x{usage_page:04X}"


def get_usage_name(usage_page: int, usage: int) -> str:
    """Return a friendly label for an HID (usage_page, usage) pair."""
    if usage_page == 0x0C:
        return CONSUMER_USAGES.get(usage, f"Consumer_0x{usage:04X}")
    if usage_page == 0x01:
        return GENERIC_DESKTOP_USAGES.get(usage, f"Desktop_0x{usage:04X}")
    if 0xFF00 <= usage_page <= 0xFFFF:
        return f"Vendor_0x{usage_page:04X}:0x{usage:04X}"
    return f"HID_0x{usage_page:04X}:0x{usage:04X}"

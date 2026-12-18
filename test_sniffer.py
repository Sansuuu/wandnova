"""WandNova Phase 1 CLI Diagnostic Tool — Raw Input Remote Sniffer.

Usage:
    python test_sniffer.py                 # List devices, auto-detect remote, live dump
    python test_sniffer.py --list-only     # Check ViGEmBus, list detected devices, and exit
    python test_sniffer.py --all           # Print events from ALL devices (no locking)
    python test_sniffer.py --strict-handle # Match only the exact detected hDevice handle
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from typing import Optional

from core import __app_name__, __version__
from core.device_manager import DeviceInfo, list_devices
from core.driver_check import print_vigembus_status
from core.raw_input import InputEvent, RawInputListener


def _truncate(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[: width - 3] + "..."


def print_device_table(devices: list[DeviceInfo]) -> None:
    """Print detected HID/Keyboard devices in a neat formatted table."""
    if not devices:
        print("  (No HID keyboard or consumer control devices detected.)")
        return

    handle_width = max(12, max(len(d.handle_hex) for d in devices) + 2)
    header = (
        f"{'#':>2}  {'Type':<14} {'Connection':<16} {'VID:PID':<10} "
        f"{'Handle':<{handle_width}} {'Name'}"
    )
    print(header)
    print("-" * len(header))
    for idx, dev in enumerate(devices, start=1):
        print(
            f"{idx:>2}  {_truncate(dev.device_type_name, 14):<14} "
            f"{_truncate(dev.connection, 16):<16} "
            f"{dev.vid_pid:<10} "
            f"{dev.handle_hex:<{handle_width}} "
            f"{dev.name}"
        )


def format_event(event: InputEvent, show_handle: bool = False) -> str:
    """Format a captured InputEvent as a single clear diagnostic line."""
    ts = time.strftime("%H:%M:%S")
    state = f"{event.state_label:<7}"
    handle_tag = f" [{event.device.handle_hex}]" if show_handle else ""

    if event.kind == "keyboard":
        vk = event.vkey if event.vkey is not None else 0
        sc = event.scan_code if event.scan_code is not None else 0
        ext = event.extended_scan_code if event.extended_scan_code is not None else sc
        sc_str = f"0x{ext:04X}" if ext > 0xFF else f"0x{sc:02X}"
        return (
            f"[{ts}] {state} | KB      | VK=0x{vk:02X} ({vk:>3}) | "
            f"SC={sc_str:<6} | {event.key_name}{handle_tag}"
        )

    hex_bytes = event.raw_bytes.hex(" ").upper() if event.raw_bytes else "--"
    page = f"0x{event.usage_page:04X}" if event.usage_page is not None else "----"
    usage = f"0x{event.usage:04X}" if event.usage is not None else "----"
    kind_label = "HID" if event.kind == "consumer" else "HID-RAW"
    return (
        f"[{ts}] {state} | {kind_label:<7} | Page={page} Usage={usage} | "
        f"{event.key_name} | Raw=[{hex_bytes}]{handle_tag}"
    )


def _matches_locked_device(
    event_dev: DeviceInfo,
    locked: DeviceInfo,
    strict_handle: bool,
) -> bool:
    if event_dev.handle == locked.handle:
        return True
    if strict_handle:
        return False
    # Bluetooth TV remotes commonly expose Keyboard + Consumer Control as separate
    # HID handles sharing the same non-null VID and PID.
    if (
        locked.vid is not None
        and locked.pid is not None
        and event_dev.vid == locked.vid
        and event_dev.pid == locked.pid
    ):
        return True
    return False


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"{__app_name__} v{__version__} — Raw Input TV Remote Sniffer"
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Run driver check, list detected HID/keyboard devices, and exit.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Print events from all devices without auto-locking.",
    )
    parser.add_argument(
        "--strict-handle",
        action="store_true",
        help="Lock strictly to the exact hDevice handle (ignore sibling VID:PID interfaces).",
    )
    parser.add_argument(
        "--include-mice",
        action="store_true",
        help="Include mouse devices in the initial device list.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.0,
        help="Optional timeout in seconds before exiting (0 = run until Ctrl+C).",
    )
    args = parser.parse_args(argv)

    print("=" * 72)
    print(f"  {__app_name__} v{__version__} — Phase 1 Raw Input Diagnostic Sniffer")
    print("=" * 72)
    print()

    if sys.platform != "win32":
        print("[ERROR] Windows Raw Input API is only supported on Windows 10/11.")
        return 1

    print_vigembus_status()
    print()

    print("Detected HID Keyboard / Consumer Control Devices:")
    devices = list_devices(include_mice=args.include_mice)
    print_device_table(devices)
    print()

    if args.list_only:
        return 0

    locked_device: Optional[DeviceInfo] = None
    lock = threading.Lock()
    stop_event = threading.Event()

    def on_event(event: InputEvent) -> None:
        nonlocal locked_device
        with lock:
            if args.all:
                print(format_event(event, show_handle=True))
                return

            if locked_device is None:
                # Ignore synthetic events (hDevice=0) and release events during auto-detect.
                if event.device.handle == 0 or event.pressed is False:
                    return
                locked_device = event.device
                print()
                print("=" * 72)
                print(f"[LOCKED] TV Remote detected: {locked_device.name}")
                print(f"         Type       : {locked_device.device_type_name} ({locked_device.usage_label})")
                print(f"         Connection : {locked_device.connection}")
                print(f"         VID:PID    : {locked_device.vid_pid}")
                print(f"         Handle     : {locked_device.handle_hex}")
                if not args.strict_handle and locked_device.vid is not None:
                    print(
                        "         Match mode : Exact handle + sibling HID interfaces "
                        f"sharing VID:PID {locked_device.vid_pid}"
                    )
                    print(
                        "                      (so Volume/Home/Back/OTT buttons are also captured)"
                    )
                else:
                    print("         Match mode : Strict exact hDevice handle only")
                print("         Press Ctrl+C to stop sniffing.")
                print("=" * 72)
                print()
                print(format_event(event, show_handle=True))
                return

            if _matches_locked_device(event.device, locked_device, args.strict_handle):
                print(format_event(event, show_handle=False))

    def on_device_change(handle: int, arrived: bool) -> None:
        action = "CONNECTED" if arrived else "DISCONNECTED"
        print(f"[DEVICE] {action}: handle=0x{handle:X}")

    listener = RawInputListener(on_event=on_event, on_device_change=on_device_change)
    try:
        listener.start()
    except OSError as exc:
        print(f"[ERROR] Failed to start Raw Input listener: {exc}")
        return 1

    usages_str = ", ".join(f"0x{p:02X}:0x{u:02X}" for p, u in listener.registered_usages)
    print(f"Registered Raw Input usages: {usages_str}")
    if args.all:
        print("Listening to ALL devices. Press Ctrl+C to stop.")
    else:
        print()
        print(">>> Press any button on your TV remote to auto-detect it...")
        print("    (Tip: Avoid pressing laptop keys until the remote locks in.)")

    deadline = time.monotonic() + args.timeout if args.timeout > 0 else None
    try:
        while not stop_event.is_set():
            if deadline is not None and time.monotonic() >= deadline:
                break
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\nStopping sniffer...")
    finally:
        listener.stop()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

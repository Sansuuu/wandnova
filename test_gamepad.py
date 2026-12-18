"""CLI diagnostic utility to verify virtual Xbox 360 / DualShock 4 output in Windows joy.cpl.

Usage:
    python test_gamepad.py                  # Test virtual Xbox 360 controller
    python test_gamepad.py --mode ds4       # Test virtual PlayStation DualShock 4
    python test_gamepad.py --dry-run        # Print test sequence without creating a device
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Optional

from core import __app_name__, __version__
from core.controller import DS4Backend, DryRunBackend, InputBackend, Xbox360Backend
from core.driver_check import print_vigembus_status


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"{__app_name__} v{__version__} — Virtual Gamepad Diagnostic (joy.cpl)"
    )
    parser.add_argument(
        "--mode",
        choices=("xbox360", "ds4"),
        default="xbox360",
        help="Virtual controller type to test (default: xbox360).",
    )
    parser.add_argument(
        "--step-delay",
        type=float,
        default=0.25,
        help="Seconds to hold each button (default: 0.25s).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate the test sequence without instantiating ViGEmBus.",
    )
    args = parser.parse_args(argv)

    print("=" * 68)
    print(f"  {__app_name__} v{__version__} — Virtual Gamepad Test ({args.mode.upper()})")
    print("=" * 68)

    if sys.platform != "win32":
        print("[ERROR] WandNova requires Windows 10 or Windows 11.")
        return 1

    if not args.dry_run:
        status = print_vigembus_status()
        if not status.installed:
            return 1

    print()
    print("Tip: Press Win+R, type `joy.cpl`, and click Properties on the virtual")
    print("     controller (or open https://hardwaretester.com/gamepad) to watch!")
    print()

    backend: InputBackend
    if args.dry_run:
        backend = DryRunBackend(mode=args.mode)
    elif args.mode == "ds4":
        backend = DS4Backend()
    else:
        backend = Xbox360Backend()

    buttons = (
        ("A", "A / Cross"),
        ("B", "B / Circle"),
        ("X", "X / Square"),
        ("Y", "Y / Triangle"),
        ("LB", "LB / L1"),
        ("RB", "RB / R1"),
        ("LT", "LT / L2"),
        ("RT", "RT / R2"),
        ("BACK", "Back / Share"),
        ("START", "Start / Options"),
        ("GUIDE", "Guide / PS"),
        ("DPAD_UP", "D-Pad Up"),
        ("DPAD_RIGHT", "D-Pad Right"),
        ("DPAD_DOWN", "D-Pad Down"),
        ("DPAD_LEFT", "D-Pad Left"),
        ("LSTICK_UP", "Left Stick Up"),
        ("LSTICK_RIGHT", "Left Stick Right"),
        ("LSTICK_DOWN", "Left Stick Down"),
        ("LSTICK_LEFT", "Left Stick Left"),
    )

    delay = max(0.01, float(args.step_delay))
    try:
        for action, label in buttons:
            print(f"  [PRESS]   {label:<20} ({action})")
            backend.apply_action(action, True)
            time.sleep(delay)
            backend.apply_action(action, False)
            time.sleep(delay * 0.4)
        print("\n[OK] Diagnostic cycle completed cleanly!")
    except KeyboardInterrupt:
        print("\nTest stopped early by user.")
    finally:
        backend.close()

    print("Virtual controller disconnected cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

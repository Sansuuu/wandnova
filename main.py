"""WandNova — Turn a Bluetooth Android TV remote into a virtual gamepad & PC controller.

Phase 2 entry point: runs the live Raw Input -> Profile -> Virtual Controller / Laptop bridge.

Examples:
    python main.py                                    # Default TS Binge+ Xbox 360 profile
    python main.py --profile profiles/default_ds4.json
    python main.py --mode laptop                      # Override mode to laptop mouse/media
    python main.py --dpad-stick --verbose             # Map D-Pad to Left Stick + log buttons
    python main.py --list-profiles
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Optional

from core import __app_name__, __version__
from core.controller import ControllerBridge
from core.device_manager import list_devices
from core.driver_check import print_vigembus_status
from core.hid_usages import get_vk_name
from core.key_blocker import DIGIT_VKS, KeyBlocker, extract_profile_vks
from core.profile_manager import (
    DEFAULT_PROFILES_DIR,
    VALID_MODES,
    Profile,
    list_profiles,
    load_profile,
)
from core.raw_input import InputEvent, RawInputListener


def _print_profiles() -> None:
    profiles = list_profiles()
    if not profiles:
        print(f"No JSON profiles found in {DEFAULT_PROFILES_DIR}")
        return
    print(f"Available Profiles ({DEFAULT_PROFILES_DIR}):")
    print("-" * 72)
    for prof in profiles:
        fname = prof.source_path.name if prof.source_path else "(unsaved)"
        dev_str = f"{prof.device.name or 'Any'} ({prof.device.vid_hex or '----'}:{prof.device.pid_hex or '----'})"
        print(
            f"  {fname:<24} mode={prof.mode:<8} keys={len(prof.mappings):<3} "
            f"device={dev_str}"
        )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"{__app_name__} v{__version__} — Virtual Gamepad & PC Remote Controller"
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch the PySide6 desktop GUI instead of CLI mode.",
    )
    parser.add_argument(
        "--profile",
        type=str,
        default=str(DEFAULT_PROFILES_DIR / "default_gamepad.json"),
        help="Path to JSON keymap profile (default: profiles/default_gamepad.json).",
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default=None,
        help="Override target mode from profile (xbox360 | ds4 | laptop).",
    )
    parser.add_argument(
        "--dpad-stick",
        action="store_true",
        help="Map D-Pad directions to the Left Analog Stick in gamepad modes.",
    )
    parser.add_argument(
        "--block-digits",
        action="store_true",
        help="Suppress legacy keyboard digits (0-9) so games don't switch weapons on remote presses (toggle: Ctrl+Shift+B).",
    )
    parser.add_argument(
        "--block-keys",
        action="store_true",
        help="Suppress all mapped legacy keyboard keys from the profile while playing (toggle: Ctrl+Shift+B).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Log every mapped action and unmapped remote button press.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run without creating a virtual gamepad or moving the real mouse/keyboard.",
    )
    parser.add_argument(
        "--list-profiles",
        action="store_true",
        help="List all JSON profiles in profiles/ and exit.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.0,
        help="Optional runtime limit in seconds (0 = run until Ctrl+C).",
    )
    args = parser.parse_args(argv)

    if args.gui:
        from ui.main_window import run_gui

        return run_gui()

    print("=" * 72)
    print(f"  {__app_name__} v{__version__} (Phase 2 — Virtual Gamepad & Laptop Controller)")
    print("=" * 72)

    if sys.platform != "win32":
        print("[ERROR] WandNova requires Windows 10 or Windows 11.")
        return 1

    if args.list_profiles:
        _print_profiles()
        return 0

    profile_path = Path(args.profile)
    if not profile_path.is_file():
        print(f"[ERROR] Profile not found: {profile_path}")
        _print_profiles()
        return 1

    profile: Profile = load_profile(profile_path)
    target_mode = (args.mode or profile.mode).lower()

    if target_mode in ("xbox360", "ds4") and not args.dry_run:
        status = print_vigembus_status()
        if not status.installed:
            return 1
    else:
        print_vigembus_status()

    def on_action(event: InputEvent, binding_key: str, action: str, pressed: bool) -> None:
        if args.verbose:
            state = "PRESS  " if pressed else "RELEASE"
            print(f"  [{state}] {binding_key:<20} ({event.key_name}) -> {action}")

    def on_unmapped(event: InputEvent, binding_key: str) -> None:
        if args.verbose:
            print(f"  [UNMAP  ] {binding_key:<20} ({event.key_name}) [no mapping]")

    bridge = ControllerBridge(
        profile=profile,
        mode_override=args.mode,
        dpad_as_left_stick=True if args.dpad_stick else None,
        dry_run=args.dry_run,
        on_action=on_action,
        on_unmapped=on_unmapped,
    )

    try:
        bridge.start()
    except RuntimeError as exc:
        print(f"[ERROR] {exc}")
        return 1

    devices = list_devices()
    matching = [d for d in devices if bridge.matches_device(d)]

    print()
    print(f"Profile : {profile.name} ({profile_path.name})")
    print(f"Mode    : {bridge.active_mode.upper()}" + (" [DRY-RUN]" if args.dry_run else ""))
    print(f"Mappings: {len(profile.mappings)} button binding(s) loaded")
    if matching:
        dev = matching[0]
        print(f"Remote  : {dev.name} ({dev.vid_pid}) — {len(matching)} matching interface(s) active")
    elif profile.device.vid is not None and profile.device.pid is not None:
        print(
            f"Remote  : Waiting for {profile.device.name or 'device'} "
            f"({profile.device.vid:04X}:{profile.device.pid:04X})..."
        )
    else:
        print("Remote  : Listening to first active HID/keyboard device (no VID:PID filter).")

    blocker: Optional[KeyBlocker] = None
    failsafe_triggered = False
    if (args.block_keys or args.block_digits) and not args.dry_run:
        if bridge.active_mode == "laptop":
            print("Blocking: Skipped in LAPTOP mode (laptop keyboard keys stay normal).")
        else:
            target_vks: set[int] = set()
            if args.block_keys:
                target_vks |= extract_profile_vks(profile.mappings.keys())
            if args.block_digits:
                target_vks |= set(DIGIT_VKS)

            def on_toggle(on: bool) -> None:
                if on and blocker is not None:
                    bridge.suppressed_vks = set(blocker.blocked_vks)
                else:
                    bridge.suppressed_vks.clear()
                print(
                    f"  [BLOCKER] {'ACTIVE (blocked keys forwarded to controller only)' if on else 'PAUSED (keys pass through to Windows)'}"
                )

            def on_failsafe() -> None:
                nonlocal failsafe_triggered
                failsafe_triggered = True
                bridge.suppressed_vks.clear()
                print("\n  [FAILSAFE] Ctrl+Shift+Alt+R pressed — stopping engine & restoring keys!")

            blocker = KeyBlocker(
                target_vks,
                on_blocked_key=lambda ev: bridge.handle_event(ev, from_blocker=True),
                on_toggle=on_toggle,
                on_failsafe=on_failsafe,
                on_error=lambda msg: print(f"  [ERROR] {msg}"),
            )
            blocker.start()
            bridge.suppressed_vks = set(blocker.blocked_vks)
            blocked_labels = ", ".join(get_vk_name(vk) for vk in sorted(blocker.blocked_vks))
            print(f"Blocking: ACTIVE ({len(blocker.blocked_vks)} key(s): {blocked_labels})")
            print("          Swallowed keys still drive the virtual controller (no double-fire).")
            print("          Hotkeys: Ctrl+Shift+B (pause blocking) | Ctrl+Shift+Alt+R (emergency stop).")
    elif bridge.active_mode in ("xbox360", "ds4"):
        print(
            "(Tip: if a game reacts to 1/2 as keyboard keys, add --block-digits or --block-keys.)"
        )

    print()
    print("Controller is ACTIVE! Press Ctrl+C to stop and disconnect cleanly.")
    if not args.verbose:
        print("(Tip: add --verbose to see every button press and unmapped OTT key.)")

    listener = RawInputListener(on_event=bridge.handle_event)
    try:
        listener.start()
        deadline = time.monotonic() + args.timeout if args.timeout > 0 else None
        while True:
            if failsafe_triggered:
                break
            if deadline is not None and time.monotonic() >= deadline:
                break
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\nStopping WandNova...")
    finally:
        listener.stop()
        if blocker is not None:
            blocker.stop()
        bridge.suppressed_vks.clear()
        bridge.stop()

    print("Virtual controller disconnected cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

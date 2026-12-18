"""Interactive CLI button mapper for creating custom WandNova JSON profiles.

Usage:
    python mapper.py                                   # Create/edit Xbox 360 profile
    python mapper.py --mode ds4 --output my_ds4.json   # Create DualShock 4 profile
    python mapper.py --mode laptop --output desktop.json
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from core import __app_name__, __version__
from core.device_manager import DeviceInfo
from core.profile_manager import (
    DEFAULT_PROFILES_DIR,
    GAMEPAD_ACTIONS,
    LAPTOP_ACTIONS,
    VALID_MODES,
    DeviceFilter,
    Profile,
    event_to_binding_key,
    save_profile,
)
from core.raw_input import InputEvent, RawInputListener


def _capture_next_press(
    listener_state: dict[str, object],
    locked_device: Optional[DeviceInfo],
    prompt: str,
) -> Optional[InputEvent]:
    """Wait for the next physical button press or user Enter/q skip."""
    print(prompt, flush=True)
    event_ready: threading.Event = listener_state["event_ready"]  # type: ignore[assignment]
    listener_state["captured"] = None
    listener_state["locked"] = locked_device
    listener_state["accepting"] = True
    event_ready.clear()

    # Wait until either a remote button press arrives OR user presses Enter in console.
    import msvcrt

    while not event_ready.is_set():
        if msvcrt.kbhit():
            ch = msvcrt.getwch()
            if ch in ("\r", "\n"):
                listener_state["accepting"] = False
                return None
            if ch.lower() == "q":
                listener_state["accepting"] = False
                raise KeyboardInterrupt
        time.sleep(0.03)

    listener_state["accepting"] = False
    captured = listener_state.get("captured")
    return captured if isinstance(captured, InputEvent) else None


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=f"{__app_name__} v{__version__} — Interactive Button Mapper"
    )
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="xbox360",
        help="Target controller mode (default: xbox360).",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="",
        help="Output JSON filename inside profiles/ (or full path).",
    )
    parser.add_argument(
        "--name",
        type=str,
        default="",
        help="Friendly profile name stored inside the JSON.",
    )
    args = parser.parse_args(argv)

    if sys.platform != "win32":
        print("[ERROR] WandNova requires Windows 10 or Windows 11.")
        return 1

    out_path = (
        Path(args.output)
        if args.output and (Path(args.output).is_absolute() or "/" in args.output or "\\" in args.output)
        else DEFAULT_PROFILES_DIR / (args.output or f"custom_{args.mode}.json")
    )
    profile_name = args.name or f"Custom {args.mode.upper()} Profile"
    actions = LAPTOP_ACTIONS if args.mode == "laptop" else GAMEPAD_ACTIONS

    state: dict[str, object] = {
        "accepting": False,
        "locked": None,
        "captured": None,
        "event_ready": threading.Event(),
    }

    def on_event(event: InputEvent) -> None:
        if not state["accepting"]:
            return
        if event.device.handle == 0 or event.pressed is False:
            return
        locked = state["locked"]
        if isinstance(locked, DeviceInfo):
            same_handle = event.device.handle == locked.handle
            same_vid_pid = (
                locked.vid is not None
                and locked.pid is not None
                and event.device.vid == locked.vid
                and event.device.pid == locked.pid
            )
            if not (same_handle or same_vid_pid):
                return
        state["captured"] = event
        state["accepting"] = False
        event_ready: threading.Event = state["event_ready"]  # type: ignore[assignment]
        event_ready.set()

    print("=" * 68)
    print(f"  {__app_name__} v{__version__} — Interactive Remote Button Mapper")
    print("=" * 68)
    print(f"Mode   : {args.mode}")
    print(f"Output : {out_path}")
    print("Controls: Press button on remote to bind | Enter = skip | Q = save & quit")
    print()

    profile = Profile(name=profile_name, mode=args.mode)
    listener = RawInputListener(on_event=on_event)
    listener.start()

    try:
        first_ev = _capture_next_press(
            state,
            None,
            ">>> Step 1: Press ANY button on your TV remote to lock onto it...",
        )
        if first_ev is None:
            print("Cancelled before detecting a remote.")
            return 0

        locked = first_ev.device
        profile.device = DeviceFilter(
            name=locked.name,
            vid=locked.vid,
            pid=locked.pid,
            match_by="vid_pid" if locked.vid is not None and locked.pid is not None else "handle",
        )
        print(f"[LOCKED] {locked.name} (VID:PID {locked.vid_pid}, Handle {locked.handle_hex})")
        print()

        for action in actions:
            try:
                ev = _capture_next_press(
                    state,
                    locked,
                    f"  Bind [{action:<17}] — press remote button (Enter=skip, Q=save): ",
                )
            except KeyboardInterrupt:
                print("\nFinishing early and saving captured mappings...")
                break

            if ev is None:
                print("    -> skipped")
                continue

            key = event_to_binding_key(ev)
            profile.set_mapping(key, action, label=ev.key_name)
            print(f"    -> {key} ({ev.key_name}) => {action}")

    except KeyboardInterrupt:
        print("\nInterrupted — saving captured mappings...")
    finally:
        listener.stop()

    if not profile.mappings:
        print("No mappings recorded; file not written.")
        return 0

    saved = save_profile(profile, out_path)
    print()
    print(f"[SAVED] {len(profile.mappings)} mapping(s) written to {saved}")
    print(f"Run with: python main.py --profile \"{saved}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

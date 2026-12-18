"""Launch the WandNova PySide6 desktop GUI."""

from __future__ import annotations

import sys

from ui.main_window import run_gui


def main() -> int:
    if sys.platform != "win32":
        print("[ERROR] WandNova requires Windows 10 or Windows 11.")
        return 1
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())

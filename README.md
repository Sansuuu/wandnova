# WandNova

Turn any Bluetooth Android TV remote (like a **Tata Play Binge+**, Mi TV, Fire TV, or Chromecast remote) into a virtual **Xbox 360** / **PlayStation DualShock 4** gamepad or a **Windows mouse and media controller**.

WandNova uses the **Windows Raw Input API** so it can tell your TV remote apart from your laptop's built-in keyboard, then routes remote buttons through **ViGEmBus** (`vgamepad`) or `pynput`.

---

## Features

- **Device-specific input capture** — Listens to HID Keyboard (`0x01:0x06`), Consumer Control (`0x0C:0x01`), System Control (`0x01:0x80`), and vendor-defined HID (`0xFF00+`) interfaces so volume, Home, Back, D-Pad, numbers, and proprietary OTT buttons (Netflix/Prime/Binge) all show up.
- **Friendly Bluetooth names** — Reads paired Bluetooth LE / Classic names straight from Windows (for example `TS Binge+`) and groups sibling HID interfaces under one entry.
- **Virtual Xbox 360 & PlayStation (DS4) modes** — Switch live between `Xbox 360` (XInput) and `DualShock 4` (Sony), with full button, trigger, 8-way D-Pad, stick, and **D-Pad as Left Analog Stick** support.
- **Laptop Mouse & Media mode** — Smooth **hold-to-accelerate** cursor movement on the D-Pad, clicks, scroll, volume/media controls, and multi-key shortcuts (`Alt+Tab`, `F11`, `Win+D`, `Ctrl+Shift+Esc`, `Alt+F4`, `Ctrl+W`, or custom `COMBO:`).
- **Per-key Blocked Keys Manager** — Stop remote keys like `1` and `2` from triggering weapon swaps in games while still pressing the virtual controller buttons. Choose presets, capture individual keys from the remote, or add hex VK codes manually.
  - **`Ctrl+Shift+B`** — Pause or resume key blocking anytime.
  - **`Ctrl+Shift+Alt+R`** — Emergency failsafe (immediately pauses blocking and stops the engine).
- **Dark-mode PySide6 desktop GUI** — 6 clean tabs (**Dashboard**, **Button Mapper**, **Blocked Keys**, **Devices**, **Live Log**, **Settings**) with a live controller visualizer, per-row **Rebind**, inline action dropdowns, profile New/Save/Delete, persistent `config.json`, system tray menu, and optional Windows sign-in startup.
- **CLI utilities** — `test_sniffer.py`, `test_gamepad.py`, `mapper.py`, and headless `main.py` for diagnostics and automation.

---

## Quick Start (Windows 10 / 11)

### 1. Install ViGEmBus (required for Xbox 360 / PlayStation modes)

Download the latest installer from: https://github.com/nefarius/ViGEmBus/releases/latest

Or install via `winget`:

```powershell
winget install --id Nefarius.ViGEmBus -e
```

*(Laptop Mouse/Media mode and `test_sniffer.py` work without ViGEmBus.)*

### 2. Pair your Bluetooth remote

1. Put the remote into pairing mode (on a **Tata Play Binge+** remote, hold **Back + Home** or **Back + Volume Down** for ~5 seconds until the LED blinks).
2. Open **Windows Settings → Bluetooth & devices → Add device → Bluetooth**.
3. Pick your remote (e.g. `TS Binge+`) and wait for **Connected**.

### 3. Download & run

Grab **`WandNova.exe`** (single-file) or **`WandNova-v1.0.0-win64.zip`** (portable folder, fastest launch) from the [Releases](https://github.com/Sansuuu/wandnova/releases) page.

On first launch, default JSON profiles are created inside the `profiles/` folder right next to `WandNova.exe` so you can edit or share them freely.

---

## Running from Source

Requires **Python 3.10+** on Windows 10 or 11.

```powershell
git clone https://github.com/Sansuuu/wandnova.git
cd wandnova
pip install -r requirements.txt
python gui.py
```

You can also double-click `WandNova.bat` or run `python main.py --gui`.

### CLI Tools

```powershell
# List all HID/keyboard devices and inspect raw remote button codes
python test_sniffer.py

# Cycle through virtual Xbox 360 or DualShock 4 inputs to test in joy.cpl
python test_gamepad.py --mode xbox360
python test_gamepad.py --mode ds4

# Run headless from the terminal
python main.py --block-digits --verbose
python main.py --profile profiles/default_ds4.json --verbose
python main.py --profile profiles/retro_emulator.json --verbose
python main.py --profile profiles/default_laptop.json --verbose

# Interactive button mapper wizard
python mapper.py --mode xbox360 --output my_remote.json

# Run automated tests
python -m pytest -v

# Build standalone exe + release zip
python build_exe.py
```

---

## Included Profiles

| Profile | Mode | Description |
| :--- | :--- | :--- |
| `profiles/default_gamepad.json` | Xbox 360 | D-Pad, Select (`A`), Back (`B`), `1`–`9`/`0`, Home, Ch+/Ch-, Vol+/Vol- |
| `profiles/default_ds4.json` | DualShock 4 | PlayStation layout (`Cross`, `Circle`, `Square`, `Triangle`, `L1`/`R1`, `PS`) |
| `profiles/retro_emulator.json` | Xbox 360 | D-Pad-first mapping for RetroArch, SNES, NES, GBA, and PS1 emulators |
| `profiles/default_laptop.json` | Laptop Mouse | Accelerating cursor, clicks, scroll, volume/media, `4`=`Alt+Tab`, `5`=`F11`, `6`=`Win+D` |

Default profiles target `TS Binge+` (`06E7:8125`), and you can lock onto any other Bluetooth remote using **Auto-Detect** inside the app.

---

## Testing in `joy.cpl` & Steam

- **Windows Game Controllers (`joy.cpl`):** Press `Win+R`, run `joy.cpl`, select the virtual Xbox 360 or Wireless Controller, click **Properties**, and press buttons on your remote.
- **Browser tester:** Open https://hardwaretester.com/gamepad while WandNova is active.
- **Steam Big Picture:** Open **Steam → Settings → Controller**; the virtual controller is picked up automatically.

---

## Troubleshooting

- **Game ignores the controller or blocked keys:** If a game runs as Administrator, Windows restricts non-elevated apps from interacting with it. Right-click `WandNova.exe` and choose **Run as administrator**.
- **Pressing `1`/`2` triggers both gamepad attack and keyboard weapon switch:** Open **Blocked Keys**, click **Preset: Digits (0–9)** (or pick specific keys), make sure **Custom List** or **Block Digits (0–9)** is checked, and start the controller. Press **`Ctrl+Shift+B`** to pause blocking when you need to type digits on your laptop keyboard.
  - *Note:* Windows' `WH_KEYBOARD_LL` hook does not expose the raw device handle, so blocked keys are paused/resumed globally with `Ctrl+Shift+B`. For true per-device hardware blocking without toggling, a kernel filter driver like [Interception](https://github.com/oblitum/Interception) is required.
- **Safety-protected keys:** `Ctrl`, `Shift`, `Alt`, `Win`, `C`, `Tab`, `Delete`, and `F1`–`F12` are never blocked so `Ctrl+C`, `Alt+Tab`, and recovery hotkeys always work.
- **Only one button registers at a time:** Some budget TV remotes only support 1–2 key rollover in hardware. Check simultaneous presses with `python test_sniffer.py`.
- **Remote sleeps and disconnects:** Press any button to wake it up. WandNova matches by `VID:PID` and reconnects automatically.
- **Need to stop everything right away:** Press **`Ctrl+Shift+Alt+R`**.

---

## Project Layout

```text
wandnova/
├── core/
│   ├── controller.py       # Virtual Xbox 360, DS4, and Laptop backends + ControllerBridge
│   ├── device_manager.py   # HID/Keyboard enumeration and Bluetooth name lookup
│   ├── driver_check.py     # ViGEmBus detection and install links
│   ├── hid_usages.py       # VK code and Consumer Control lookup tables
│   ├── key_blocker.py      # WH_KEYBOARD_LL suppressor, forwarding, and failsafe hotkeys
│   ├── profile_manager.py  # JSON keymap loader/saver and binding normalization
│   ├── raw_input.py        # 64-bit-safe Windows Raw Input (WM_INPUT) listener
│   └── settings.py         # Persistent config.json and Windows startup registration
├── ui/
│   ├── controller_widget.py# Live QPainter gamepad and mouse visualizer
│   ├── main_window.py      # Main PySide6 window (6 tabs + system tray)
│   ├── theme.py            # Dark-mode QSS theme
│   └── worker.py           # Thread-safe Qt signal bridge
├── profiles/               # Default and custom JSON keymap profiles
├── tests/                  # Automated pytest suite
├── gui.py                  # GUI entry point
├── main.py                 # CLI runner (supports --gui)
├── mapper.py               # Interactive CLI button mapper
├── test_sniffer.py         # Raw Input diagnostic sniffer
├── test_gamepad.py         # joy.cpl virtual gamepad tester
├── build_exe.py            # PyInstaller build script (exe + zip)
└── WandNova.bat            # Double-click Windows launcher
```

---

## License

MIT — see [LICENSE](LICENSE).

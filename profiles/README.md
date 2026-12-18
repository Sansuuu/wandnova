# WandNova Profiles

JSON keymap profiles map Bluetooth Android TV remote buttons (captured via Windows Raw Input) to virtual Xbox 360, DualShock 4, or Laptop mouse/media actions.

## Included Profiles
- `default_gamepad.json` — Xbox 360 controller mapping for **TS Binge+ (`06E7:8125`)**
- `default_ds4.json` — Sony DualShock 4 mapping for **TS Binge+ (`06E7:8125`)**
- `default_laptop.json` — Laptop mouse cursor, click, scroll, and media mapping for **TS Binge+ (`06E7:8125`)**

## Binding Key Format
- Keyboard VK code: `"KB:VK_0x26"` (D-Pad Up)
- Keyboard extended scan code (takes priority over VK): `"KB:SC_0xE048"`
- HID Consumer Control usage: `"HID:0x000C:0x00E9"` (Volume Increment)
- Raw vendor HID report (for proprietary OTT buttons): `"RAW:0xFF01:05010000"`

Use `python mapper.py` to interactively record custom profiles, including OTT buttons (Netflix / Prime / Binge).

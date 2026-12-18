# Contributing to WandNova

Thanks for checking out WandNova! Contributions, bug reports, and keymap profiles for more Bluetooth Android TV remotes are welcome.

## Development Setup

```powershell
git clone https://github.com/Sansuuu/wandnova.git
cd wandnova
pip install -r requirements.txt
python -m pytest -v
```

## Adding a Remote Profile

1. Run `python test_sniffer.py` and lock onto your remote.
2. Note its `VID:PID` and button codes (Keyboard VK, Consumer Control usage, or raw vendor HID report).
3. Record a JSON mapping using `python mapper.py` or the **Button Mapper** tab in the GUI.
4. Save it in `profiles/` with a clear filename (e.g. `mi_tv_remote.json`) and open a pull request.

## Code Style & Testing

- Keep code readable, typed, and well-scoped.
- Run `python -m pytest -v` before opening a PR.
- Test hardware-dependent changes with `python test_sniffer.py` and `python test_gamepad.py`.

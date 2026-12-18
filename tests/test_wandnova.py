"""Automated pytest suite covering WandNova core modules and PySide6 GUI."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

import pytest

from core import __app_name__, __version__
from core.controller import (
    ControllerBridge,
    DS4Backend,
    Xbox360Backend,
    _stick_vector,
)
from core.device_manager import (
    RID_DEVICE_INFO,
    DeviceInfo,
    _clean_registry_desc,
    _parse_vid_pid,
)
from core.driver_check import check_vigembus
from core.hid_usages import get_usage_name, get_usage_page_name, get_vk_name
from core.key_blocker import (
    DIGIT_VKS,
    LLKHF_INJECTED,
    KeyBlocker,
    extract_profile_vks,
)
from core.profile_manager import (
    Profile,
    event_to_binding_key,
    list_profiles,
    load_profile,
    normalize_binding_key,
    save_profile,
)
from core.raw_input import (
    RAWHID_HEADER,
    RAWKEYBOARD,
    RAWINPUTHEADER,
    USAGE_AND_PAGE,
    InputEvent,
)
from core.settings import AppSettings, load_settings, save_settings


def test_version_and_structs() -> None:
    assert __app_name__ == "WandNova"
    assert __version__ == "1.0.1"
    assert ctypes.sizeof(RAWINPUTHEADER) == 24
    assert ctypes.sizeof(RAWKEYBOARD) == 16
    assert ctypes.sizeof(RAWHID_HEADER) == 8
    assert ctypes.sizeof(USAGE_AND_PAGE) == 4
    assert ctypes.sizeof(RID_DEVICE_INFO) == 32


def test_device_parsing_and_hid_names() -> None:
    assert _parse_vid_pid(r"\\?\HID#VID_046D&PID_C534&MI_00#7&1234#") == (0x046D, 0xC534)
    assert _parse_vid_pid(
        r"\\?\HID#{00001812-0000-1000-8000-00805f9b34fb}_Dev_VID&0206e7_PID&8125_REV&0110_b8f2551ca3db&Col01#a#"
    ) == (0x06E7, 0x8125)
    assert _parse_vid_pid(r"\\?\ACPI#PNP0303#4&1a2b#") == (None, None)
    assert _clean_registry_desc("@keyboard.inf,%hid.kb%;HID Keyboard Device") == "HID Keyboard Device"

    assert get_vk_name(0x26) == "VK_UP (D-Pad Up)"
    assert get_vk_name(0x31) == "VK_1"
    assert get_usage_name(0x0C, 0xE9) == "Volume Increment (Vol+)"
    assert get_usage_name(0x0C, 0x223) == "AC Home"
    assert get_usage_name(0x0C, 0x224) == "AC Back"
    assert get_usage_name(0x0C, 0x43) == "Menu Down (D-Pad Down)"
    assert "Vendor-Defined" in get_usage_page_name(0xFF01)


def test_combo_parsing_and_test_gamepad_dry_run() -> None:
    from core.controller import LaptopBackend
    from test_gamepad import main as test_gamepad_main

    lb = LaptopBackend.__new__(LaptopBackend)
    from pynput.keyboard import Key

    lb._Key = Key
    lb._modifier_names = {"CTRL": Key.ctrl, "SHIFT": Key.shift, "ALT": Key.alt, "WIN": Key.cmd}
    assert lb._parse_combo_spec("CTRL+SHIFT+ESC") == (Key.ctrl, Key.shift, Key.esc)
    assert lb._parse_combo_spec("ALT+TAB") == (Key.alt, Key.tab)
    assert lb._parse_combo_spec("WIN+d") == (Key.cmd, "d")
    assert lb._parse_combo_spec("ALT+NONEXISTENTKEY") is None

    assert test_gamepad_main(["--dry-run", "--mode", "xbox360", "--step-delay", "0.01"]) == 0
    assert test_gamepad_main(["--dry-run", "--mode", "ds4", "--step-delay", "0.01"]) == 0


def test_driver_check_returns_valid_status() -> None:
    status = check_vigembus()
    assert isinstance(status.installed, bool)
    assert "github.com/nefarius/ViGEmBus" in status.download_url


def test_profile_normalization_and_roundtrip(tmp_path: Path) -> None:
    assert normalize_binding_key("kb:vk_0x26") == "KB:VK_0x26"
    assert normalize_binding_key("hid:0xc:0xe9") == "HID:0x000C:0x00E9"
    assert normalize_binding_key("raw:0xff01:05 01 00") == "RAW:0xFF01:050100"

    profiles = list_profiles()
    assert len(profiles) >= 4
    names = {p.source_path.name for p in profiles if p.source_path}
    assert "retro_emulator.json" in names
    assert "default_gamepad.json" in names
    assert "default_ds4.json" in names
    assert "default_laptop.json" in names

    prof = load_profile(Path(__file__).resolve().parent.parent / "profiles" / "default_gamepad.json")
    prof.set_mapping("RAW:0xFF01:05010000", "Y", label="Netflix OTT")
    out = tmp_path / "custom.json"
    save_profile(prof, out)
    loaded = load_profile(out)
    assert loaded.mappings["RAW:0xFF01:05010000"].action == "Y"
    assert loaded.device.vid == 0x06E7
    assert loaded.device.pid == 0x8125


def test_settings_persistence_and_recovery(tmp_path: Path) -> None:
    cfg = tmp_path / "config.json"
    assert load_settings(cfg).last_mode == "xbox360"

    custom = AppSettings(
        last_profile="profiles/default_ds4.json",
        last_mode="ds4",
        dpad_as_left_stick=True,
        block_digits=True,
        mouse_speed=22.0,
        scroll_speed=4.0,
        auto_start_controller=True,
        minimize_to_tray=True,
    )
    save_settings(custom, cfg)
    loaded = load_settings(cfg)
    assert loaded.last_mode == "ds4"
    assert loaded.dpad_as_left_stick is True
    assert loaded.block_digits is True
    assert loaded.mouse_speed == 22.0
    assert loaded.auto_start_controller is True

    # Corrupt file recovers safely to defaults
    cfg.write_text("{not valid json", encoding="utf-8")
    assert load_settings(cfg).last_mode == "xbox360"


def test_controller_bridge_filtering_and_raw_release() -> None:
    prof = Profile(name="Test", mode="xbox360")
    prof.device.vid = 0x06E7
    prof.device.pid = 0x8125
    prof.set_mapping("KB:VK_0x31", "X")
    prof.set_mapping("HID:0x000C:0x0043", "DPAD_DOWN")
    prof.set_mapping("RAW:0xFF01:05010000", "Y")

    d_kb = DeviceInfo(0x100, 1, "Keyboard", "TS Binge+", None, 0x06E7, 0x8125, None, None, "KB", "BLE", "")
    d_cc = DeviceInfo(0x200, 2, "HID Consumer", "TS Binge+", None, 0x06E7, 0x8125, 0x0C, 0x01, "CC", "BLE", "")
    d_vnd = DeviceInfo(0x300, 2, "HID Vendor", "TS Binge+", None, 0x06E7, 0x8125, 0xFF01, 0x04, "V", "BLE", "")
    d_ps2 = DeviceInfo(0x400, 1, "Keyboard", "PS/2", None, None, None, None, None, "KB", "PS/2", "")

    seen: list[tuple[str, str, bool]] = []
    bridge = ControllerBridge(
        prof,
        dry_run=True,
        on_action=lambda _ev, k, a, p: seen.append((k, a, p)),
    )
    bridge.start()

    assert bridge.handle_event(InputEvent("keyboard", d_ps2, True, 0x31, 0x02, 0x02, "VK_1")) is False
    assert bridge.handle_event(InputEvent("keyboard", d_kb, True, 0x31, 0x02, 0x02, "VK_1")) is True
    assert bridge.handle_event(InputEvent("keyboard", d_kb, False, 0x31, 0x02, 0x02, "VK_1")) is True
    assert bridge.handle_event(InputEvent("consumer", d_cc, True, None, None, None, "Menu Down", 0x0C, 0x43)) is True
    assert bridge.handle_event(InputEvent("hid_raw", d_vnd, True, None, None, None, "OTT", 0xFF01, 0x04, b"\x05\x01\x00\x00")) is True
    assert bridge.handle_event(InputEvent("hid_raw", d_vnd, False, None, None, None, "OTT", 0xFF01, 0x04, b"\x05\x00\x00\x00")) is True
    bridge.stop()

    assert seen == [
        ("KB:VK_0x31", "X", True),
        ("KB:VK_0x31", "X", False),
        ("HID:0x000C:0x0043", "DPAD_DOWN", True),
        ("RAW:0xFF01:05010000", "Y", True),
        ("RAW:0xFF01:05010000", "Y", False),
    ]


def test_stick_vector_math() -> None:
    assert _stick_vector({"UP", "DOWN"}) == (0.0, 0.0)
    assert _stick_vector({"LEFT", "RIGHT"}) == (0.0, 0.0)
    x, y = _stick_vector({"UP", "RIGHT"})
    assert abs(x - 0.7071) < 0.001
    assert abs(y - 0.7071) < 0.001


def test_key_blocker_safety_and_forwarding() -> None:
    prof = load_profile(Path(__file__).resolve().parent.parent / "profiles" / "default_gamepad.json")
    vks = extract_profile_vks(prof.mappings.keys())
    assert 0x31 in vks and 0x32 in vks

    seen: list[tuple[str, str, bool]] = []
    bridge = ControllerBridge(
        prof,
        dry_run=True,
        on_action=lambda _ev, k, a, p: seen.append((k, a, p)),
    )
    bridge.start()

    blocker = KeyBlocker(
        list(DIGIT_VKS) + [0x43, 0x11, 0x70, 0x09],
        on_blocked_key=lambda ev: bridge.handle_event(ev, from_blocker=True),
        on_toggle=lambda on: bridge.suppressed_vks.update(blocker.blocked_vks) if on else bridge.suppressed_vks.clear(),
    )
    assert all(safe not in blocker.blocked_vks for safe in (0x43, 0x11, 0x70, 0x09))
    assert blocker._should_block(0x31, 0) is True
    assert blocker._should_block(0x31, LLKHF_INJECTED) is False

    bridge.suppressed_vks = set(blocker.blocked_vks)
    blocker._down_keys[0x31] = (0x02, False)
    blocker._emit_key_event(0x31, 0x02, False, True)
    d_kb = DeviceInfo(0x100, 1, "Keyboard", "TS Binge+", None, 0x06E7, 0x8125, None, None, "KB", "BLE", "")
    assert bridge.handle_event(InputEvent("keyboard", d_kb, True, 0x31, 0x02, 0x02, "VK_1")) is False

    blocker.set_enabled(False)
    assert 0x31 not in bridge.suppressed_vks
    assert seen == [("KB:VK_0x31", "X", True), ("KB:VK_0x31", "X", False)]

    blocker.set_enabled(True)
    blocker.start()
    assert blocker._hook_handle is not None
    assert blocker._dispatch_thread is not None and blocker._dispatch_thread.is_alive()
    # Real async dispatch queue forwards VK_1 press & release off the hook thread
    import ctypes
    from core.key_blocker import KBDLLHOOKSTRUCT

    kb = KBDLLHOOKSTRUCT(vkCode=0x31, scanCode=0x02, flags=0, time=0, dwExtraInfo=0)
    assert blocker._low_level_proc(0, 0x0100, ctypes.addressof(kb)) == 1
    assert blocker._low_level_proc(0, 0x0101, ctypes.addressof(kb)) == 1
    blocker.stop()
    assert blocker._hook_handle is None
    assert blocker._dispatch_thread is None
    assert seen[-2:] == [("KB:VK_0x31", "X", True), ("KB:VK_0x31", "X", False)]
    bridge.stop()


@pytest.mark.skipif(not check_vigembus().installed, reason="ViGEmBus driver not installed")
def test_real_vigembus_backends() -> None:
    xb = Xbox360Backend(dpad_as_left_stick=True)
    try:
        for act in ("DPAD_UP", "DPAD_LEFT", "A", "B", "X", "Y", "LB", "RB", "LT", "RT", "BACK", "START", "GUIDE"):
            assert xb.apply_action(act, True) is True
            assert xb.apply_action(act, False) is True
        assert xb.apply_action("INVALID", True) is False
    finally:
        xb.close()

    ds = DS4Backend(dpad_as_left_stick=False)
    try:
        for act in ("DPAD_UP", "DPAD_RIGHT", "CROSS", "CIRCLE", "SQUARE", "TRIANGLE", "L1", "R1", "L2", "R2", "SHARE", "OPTIONS", "PS", "TOUCHPAD"):
            assert ds.apply_action(act, True) is True
        ds.reset()
    finally:
        ds.close()


def test_gui_window_all_tabs_and_persistence(tmp_path: Path) -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    cfg = tmp_path / "config.json"
    win = MainWindow(enable_tray=False, settings_path=cfg)
    win.show()
    app.processEvents()

    assert win._tabs.count() == 6
    assert win._profile_combo.count() >= 3
    assert win._map_table.rowCount() > 0
    assert win._blocked_table.rowCount() >= 10
    assert win._dev_table.rowCount() == len(win._devices)

    # Blocked Keys Manager: presets, manual add, safety protection, and remote capture
    win._apply_blocked_preset("digits")
    assert 0x31 in win._custom_blocked_vks and 0x26 not in win._custom_blocked_vks
    assert win._block_custom_cb.isChecked() is True
    win._apply_blocked_preset("clear")
    assert len(win._custom_blocked_vks) == 0
    assert win._block_custom_cb.isChecked() is False

    win._blk_vk_input.setText("0x20")
    win._on_add_blocked_vk_clicked()
    assert 0x20 in win._custom_blocked_vks

    win._blk_vk_input.setText("0x11")  # Ctrl is safety-protected
    win._on_add_blocked_vk_clicked()
    assert 0x11 not in win._custom_blocked_vks

    win._blk_capture_btn.setChecked(True)
    win._on_capture_blocked_key_clicked(True)
    d_kb = DeviceInfo(0x100, 1, "Keyboard", "TS Binge+", None, 0x06E7, 0x8125, None, None, "KB", "BLE", "")
    win._on_raw_event_ui(InputEvent("keyboard", d_kb, True, 0x32, 0x03, 0x03, "VK_2"))
    assert 0x32 in win._custom_blocked_vks
    assert win._capture_mode is None

    # Inline action edit
    first_key = next(iter(win._active_profile.mappings.keys()))
    win._update_mapping_action(first_key, "START")
    assert win._active_profile.mappings[first_key].action == "START"

    # Mouse slider live update
    win._mouse_slider.setValue(25)
    assert win._mouse_val_lbl.text() == "25 px"

    # Mode switching + visualizer
    for mode in ("xbox360", "ds4", "laptop"):
        win._select_mode(mode)
        win._visualizer.set_action_state("A", True)
        win._visualizer.grab()
        win._visualizer.clear_pressed()

    # Capture flow (back in xbox360 mode, assert Y binds cleanly)
    win._select_mode("xbox360")
    win._action_combo.setCurrentText("Y")
    win._capture_btn.setChecked(True)
    win._on_capture_bind_clicked(True)
    d = DeviceInfo(0x100, 2, "HID Vendor", "TS Binge+", None, 0x06E7, 0x8125, 0xFF01, 0x04, "V", "BLE", "")
    ev = InputEvent("hid_raw", d, True, None, None, None, "Binge OTT", 0xFF01, 0x04, b"\x05\x03\x00\x00")
    win._on_raw_event_ui(ev)
    assert event_to_binding_key(ev) == "RAW:0xFF01:05030000"
    assert win._active_profile.mappings["RAW:0xFF01:05030000"].action == "Y"

    # Per-row Rebind flow replaces binding key while keeping action
    win._start_row_rebind("RAW:0xFF01:05030000")
    assert win._capture_mode == "rebind_row"
    ev_new = InputEvent("hid_raw", d, True, None, None, None, "Prime OTT", 0xFF01, 0x04, b"\x05\x04\x00\x00")
    win._on_raw_event_ui(ev_new)
    assert "RAW:0xFF01:05030000" not in win._active_profile.mappings
    assert win._active_profile.mappings["RAW:0xFF01:05040000"].action == "Y"

    # Emergency failsafe slot unchecks blocking and stops controller cleanly
    win._block_digits_cb.setChecked(True)
    win._block_keys_cb.setChecked(True)
    # In Laptop mode, key blocker must stay OFF automatically while running
    win._select_mode("laptop")
    win._toggle_running()
    app.processEvents()
    assert win._blocker is None
    assert len(win._bridge.suppressed_vks) == 0
    # Switching to Xbox 360 or DS4 immediately enables key blocker & forwards keys
    for mode in ("xbox360", "ds4"):
        win._select_mode(mode)
        app.processEvents()
        assert win._blocker is not None and win._blocker.enabled is True
        assert 0x31 in win._bridge.suppressed_vks
    win._on_failsafe_ui()
    assert win._block_digits_cb.isChecked() is False
    assert win._block_keys_cb.isChecked() is False
    assert win._running is False

    win.close()
    app.processEvents()
    assert cfg.is_file()
    saved = load_settings(cfg)
    assert saved.mouse_speed == 25.0
    assert saved.last_mode == "ds4"
    assert saved.custom_blocked_vks == [0x20, 0x32]
    assert win._listener is None

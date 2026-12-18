"""Main PySide6 window for WandNova v1.0 (Desktop App)."""

from __future__ import annotations

import os
import time
import webbrowser
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core import __app_name__, __version__
from core.controller import ControllerBridge, LaptopBackend
from core.device_manager import DeviceInfo, list_devices
from core.driver_check import VIGEMBUS_DOWNLOAD_URL, check_vigembus
from core.hid_usages import get_vk_name
from core.key_blocker import DIGIT_VKS, NEVER_BLOCK_VKS, KeyBlocker, extract_profile_vks
from core.profile_manager import (
    DEFAULT_PROFILES_DIR,
    GAMEPAD_ACTIONS,
    LAPTOP_ACTIONS,
    DeviceFilter,
    Profile,
    event_to_binding_key,
    list_profiles,
    save_profile,
)
from core.raw_input import InputEvent, RawInputListener
from core.settings import (
    AppSettings,
    is_startup_enabled,
    load_settings,
    save_settings,
    set_startup_enabled,
)
from ui.controller_widget import GamepadVisualizer
from ui.theme import DARK_STYLESHEET
from ui.worker import EngineSignals


def _make_app_icon() -> QIcon:
    """Create a crisp programmatic icon so no external image asset is required."""
    px = QPixmap(64, 64)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#0EA5E9"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(4, 4, 56, 56, 16, 16)
    p.setPen(QColor("#FFFFFF"))
    p.setFont(QFont("Segoe UI", 26, QFont.Weight.Bold))
    p.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, "W")
    p.end()
    return QIcon(px)


def _card() -> QFrame:
    frame = QFrame()
    frame.setObjectName("Card")
    return frame


class MainWindow(QMainWindow):
    """WandNova desktop application window."""

    def __init__(
        self,
        *,
        enable_tray: bool = True,
        settings_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__}")
        self.resize(940, 700)
        self.setMinimumSize(780, 560)
        self._icon = _make_app_icon()
        self.setWindowIcon(self._icon)
        self.setStyleSheet(DARK_STYLESHEET)

        # Settings & runtime state
        self._settings_path = settings_path
        self._settings: AppSettings = (
            load_settings(settings_path) if settings_path else load_settings()
        )
        self._really_quit: bool = False
        self._signals = EngineSignals(self)
        self._listener: Optional[RawInputListener] = None
        self._bridge: Optional[ControllerBridge] = None
        self._blocker: Optional[KeyBlocker] = None
        self._running: bool = False
        self._capture_mode: Optional[str] = None  # None | "detect_device" | "bind_button" | "rebind_row" | "add_blocked_key"
        self._rebind_old_key: Optional[str] = None
        self._rebind_action: Optional[str] = None
        self._custom_blocked_vks: set[int] = {
            vk for vk in self._settings.custom_blocked_vks if vk not in NEVER_BLOCK_VKS
        }
        self._extra_candidate_vks: set[int] = set(self._custom_blocked_vks)
        self._selected_device_key: Optional[tuple[Optional[int], Optional[int], str]] = None
        self._devices: list[DeviceInfo] = []
        self._profiles: list[Profile] = []
        self._active_profile: Profile = Profile(name="Untitled", mode="xbox360")
        self._active_mode: str = self._settings.last_mode
        self._dirty_profile: bool = False

        # Wire thread-safe Qt signals
        self._signals.event_received.connect(self._on_raw_event_ui)
        self._signals.action_triggered.connect(self._on_action_ui)
        self._signals.unmapped_pressed.connect(self._on_unmapped_ui)
        self._signals.blocker_toggled.connect(self._on_blocker_toggled_ui)
        self._signals.failsafe_triggered.connect(self._on_failsafe_ui)
        self._signals.device_changed.connect(self._on_device_changed_ui)
        self._signals.engine_error.connect(self._on_engine_error_ui)

        # Build UI
        self._build_ui()
        self._tray: Optional[QSystemTrayIcon] = None
        if enable_tray and QSystemTrayIcon.isSystemTrayAvailable():
            self._build_tray()

        # Populate initial data & restore saved settings
        self._update_driver_badge()
        self._refresh_devices()
        self._reload_profiles(preferred_path=self._settings.last_profile)
        self._apply_saved_settings_to_ui()
        self._start_raw_listener()

        if self._settings.auto_start_controller:
            self._start_controller()

    # ------------------------------------------------------------------ UI setup

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header Bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 12, 20, 12)
        hl.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title = QLabel(f"{__app_name__} v{__version__}")
        title.setObjectName("AppTitle")
        subtitle = QLabel("Bluetooth TV Remote → Virtual Xbox 360 / DualShock 4 / PC Controller")
        subtitle.setObjectName("AppSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        hl.addLayout(title_col)
        hl.addStretch()

        self._driver_badge = QLabel("ViGEmBus: Checking...")
        self._driver_badge.setObjectName("BadgeIdle")
        self._driver_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self._driver_badge.mousePressEvent = self._on_driver_badge_click  # type: ignore[method-assign]
        hl.addWidget(self._driver_badge)

        self._status_badge = QLabel("STOPPED")
        self._status_badge.setObjectName("BadgeIdle")
        hl.addWidget(self._status_badge)

        self._start_btn = QPushButton("Start Controller")
        self._start_btn.setObjectName("PrimaryStart")
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.clicked.connect(self._toggle_running)
        hl.addWidget(self._start_btn)

        outer.addWidget(header)

        # Tabs
        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_dashboard_tab(), "Dashboard")
        self._tabs.addTab(self._build_mapper_tab(), "Button Mapper")
        self._tabs.addTab(self._build_blocked_keys_tab(), "Blocked Keys")
        self._tabs.addTab(self._build_devices_tab(), "Devices")
        self._tabs.addTab(self._build_log_tab(), "Live Log")
        self._tabs.addTab(self._build_settings_tab(), "Settings")
        outer.addWidget(self._tabs, 1)

    def _build_dashboard_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        top_row = QHBoxLayout()
        top_row.setSpacing(14)

        # Left card: Remote & Profile
        dev_card = _card()
        dc = QGridLayout(dev_card)
        dc.setContentsMargins(16, 14, 16, 14)
        dc.setHorizontalSpacing(10)
        dc.setVerticalSpacing(10)

        lbl_dev = QLabel("REMOTE DEVICE")
        lbl_dev.setObjectName("SectionTitle")
        dc.addWidget(lbl_dev, 0, 0, 1, 3)

        self._device_combo = QComboBox()
        self._device_combo.currentIndexChanged.connect(self._on_device_combo_changed)
        dc.addWidget(self._device_combo, 1, 0, 1, 2)

        self._detect_btn = QPushButton("Auto-Detect")
        self._detect_btn.setObjectName("CaptureBtn")
        self._detect_btn.setCheckable(True)
        self._detect_btn.clicked.connect(self._on_auto_detect_clicked)
        dc.addWidget(self._detect_btn, 1, 2)

        lbl_prof = QLabel("KEYMAP PROFILE")
        lbl_prof.setObjectName("SectionTitle")
        dc.addWidget(lbl_prof, 2, 0, 1, 3)

        self._profile_combo = QComboBox()
        self._profile_combo.currentIndexChanged.connect(self._on_profile_combo_changed)
        dc.addWidget(self._profile_combo, 3, 0, 1, 2)

        reload_btn = QPushButton("Reload")
        reload_btn.clicked.connect(lambda: self._reload_profiles())
        dc.addWidget(reload_btn, 3, 2)

        dc.setColumnStretch(0, 1)
        top_row.addWidget(dev_card, 3)

        # Right card: Output Mode & Options
        mode_card = _card()
        mc = QVBoxLayout(mode_card)
        mc.setContentsMargins(16, 14, 16, 14)
        mc.setSpacing(10)

        lbl_mode = QLabel("CONTROLLER MODE")
        lbl_mode.setObjectName("SectionTitle")
        mc.addWidget(lbl_mode)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self._mode_buttons: dict[str, QPushButton] = {}
        for mode_id, label in (
            ("xbox360", "Xbox 360"),
            ("ds4", "DualShock 4"),
            ("laptop", "Laptop Mouse"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("ModeBtn")
            btn.setProperty("mode", mode_id)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked, m=mode_id: self._select_mode(m))
            self._mode_buttons[mode_id] = btn
            mode_row.addWidget(btn)
        mc.addLayout(mode_row)

        self._dpad_stick_cb = QCheckBox("D-Pad acts as Left Analog Stick")
        self._dpad_stick_cb.toggled.connect(self._on_dpad_stick_toggled)
        mc.addWidget(self._dpad_stick_cb)

        blocker_row = QHBoxLayout()
        self._block_digits_cb = QCheckBox("Block Digits (0–9)")
        self._block_digits_cb.setToolTip(
            "Stops remote 1/2 from switching weapons in games while still firing Xbox/PS4 buttons (Ctrl+Shift+B pauses)."
        )
        self._block_digits_cb.toggled.connect(self._on_blocker_option_changed)
        self._block_keys_cb = QCheckBox("Block All Mapped")
        self._block_keys_cb.setToolTip(
            "Stops all mapped keyboard keys in the profile from reaching games (Ctrl+Shift+B pauses)."
        )
        self._block_keys_cb.toggled.connect(self._on_blocker_option_changed)
        self._block_custom_cb = QCheckBox("Custom List")
        self._block_custom_cb.setToolTip(
            "Use the exact per-key checklist configured in the Blocked Keys tab."
        )
        self._block_custom_cb.toggled.connect(self._on_blocker_option_changed)
        manage_blk_btn = QPushButton("Manage...")
        manage_blk_btn.setStyleSheet("padding: 4px 10px;")
        manage_blk_btn.clicked.connect(lambda: self._tabs.setCurrentIndex(2))
        blocker_row.addWidget(self._block_digits_cb)
        blocker_row.addWidget(self._block_keys_cb)
        blocker_row.addWidget(self._block_custom_cb)
        blocker_row.addWidget(manage_blk_btn)
        blocker_row.addStretch()
        mc.addLayout(blocker_row)

        self._blocker_hint = QLabel(
            "Key blocker: Off  •  Ctrl+Shift+B pause  •  Ctrl+Shift+Alt+R emergency stop"
        )
        self._blocker_hint.setObjectName("AppSubtitle")
        mc.addWidget(self._blocker_hint)

        top_row.addWidget(mode_card, 3)
        layout.addLayout(top_row)

        # Center card: Live Virtual Gamepad Visualizer
        viz_card = _card()
        vc = QVBoxLayout(viz_card)
        vc.setContentsMargins(16, 12, 16, 12)
        vc.setSpacing(6)

        viz_hdr = QHBoxLayout()
        viz_title = QLabel("LIVE INPUT VISUALIZER")
        viz_title.setObjectName("SectionTitle")
        self._last_input_lbl = QLabel("Waiting for remote input...")
        self._last_input_lbl.setObjectName("AppSubtitle")
        viz_hdr.addWidget(viz_title)
        viz_hdr.addStretch()
        viz_hdr.addWidget(self._last_input_lbl)
        vc.addLayout(viz_hdr)

        self._visualizer = GamepadVisualizer()
        vc.addWidget(self._visualizer, 1)
        layout.addWidget(viz_card, 1)

        return page

    def _build_mapper_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Add / Capture bar
        cap_card = _card()
        cc = QHBoxLayout(cap_card)
        cc.setContentsMargins(14, 12, 14, 12)
        cc.setSpacing(10)

        cc.addWidget(QLabel("Action:"))
        self._action_combo = QComboBox()
        self._action_combo.setMinimumWidth(180)
        cc.addWidget(self._action_combo)

        self._capture_btn = QPushButton("Capture Remote Button")
        self._capture_btn.setObjectName("CaptureBtn")
        self._capture_btn.setCheckable(True)
        self._capture_btn.clicked.connect(self._on_capture_bind_clicked)
        cc.addWidget(self._capture_btn)

        self._capture_status = QLabel("Select an action, click Capture, then press a button on your remote.")
        self._capture_status.setObjectName("AppSubtitle")
        cc.addWidget(self._capture_status, 1)
        layout.addWidget(cap_card)

        # Mappings table with inline action dropdown + per-row Rebind & Remove
        self._map_table = QTableWidget(0, 5)
        self._map_table.setHorizontalHeaderLabels(
            ["Binding Key", "Remote Label", "Mapped Action", "", ""]
        )
        self._map_table.setAlternatingRowColors(True)
        self._map_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._map_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._map_table.verticalHeader().setVisible(False)
        hdr = self._map_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._map_table, 1)

        # Profile actions bar
        save_row = QHBoxLayout()
        self._map_count_lbl = QLabel("0 mapping(s)")
        self._map_count_lbl.setObjectName("AppSubtitle")
        save_row.addWidget(self._map_count_lbl)
        save_row.addStretch()

        new_btn = QPushButton("New Profile")
        new_btn.clicked.connect(self._create_new_profile)
        del_btn = QPushButton("Delete Profile")
        del_btn.setObjectName("DangerBtn")
        del_btn.clicked.connect(self._delete_current_profile)
        save_btn = QPushButton("Save Profile")
        save_btn.clicked.connect(self._save_current_profile)
        save_as_btn = QPushButton("Save As...")
        save_as_btn.clicked.connect(self._save_profile_as)
        save_row.addWidget(new_btn)
        save_row.addWidget(del_btn)
        save_row.addWidget(save_btn)
        save_row.addWidget(save_as_btn)
        layout.addLayout(save_row)

        return page

    def _build_blocked_keys_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Status & Pause bar
        status_card = _card()
        sc = QHBoxLayout(status_card)
        sc.setContentsMargins(14, 12, 14, 12)
        sc.setSpacing(10)

        self._blk_status_lbl = QLabel(
            "Check any individual keys to suppress while playing. Swallowed keys still drive the virtual controller."
        )
        self._blk_status_lbl.setObjectName("AppSubtitle")
        sc.addWidget(self._blk_status_lbl, 1)

        self._blk_pause_btn = QPushButton("Pause Blocking")
        self._blk_pause_btn.clicked.connect(self._toggle_blocker_pause)
        self._blk_pause_btn.setEnabled(False)
        sc.addWidget(self._blk_pause_btn)
        layout.addWidget(status_card)

        # Presets + Capture/Add bar
        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)
        btn_digits = QPushButton("Preset: Digits (0–9)")
        btn_digits.clicked.connect(lambda: self._apply_blocked_preset("digits"))
        btn_nav = QPushButton("Preset: Arrows + Enter + Esc")
        btn_nav.clicked.connect(lambda: self._apply_blocked_preset("nav"))
        btn_mapped = QPushButton("Preset: All Profile Keys")
        btn_mapped.clicked.connect(lambda: self._apply_blocked_preset("mapped"))
        btn_clear = QPushButton("Clear All")
        btn_clear.setObjectName("DangerBtn")
        btn_clear.clicked.connect(lambda: self._apply_blocked_preset("clear"))
        controls_row.addWidget(btn_digits)
        controls_row.addWidget(btn_nav)
        controls_row.addWidget(btn_mapped)
        controls_row.addWidget(btn_clear)
        controls_row.addStretch()
        layout.addLayout(controls_row)

        add_card = _card()
        ac = QHBoxLayout(add_card)
        ac.setContentsMargins(14, 10, 14, 10)
        ac.setSpacing(10)
        self._blk_capture_btn = QPushButton("Capture Key from Remote")
        self._blk_capture_btn.setObjectName("CaptureBtn")
        self._blk_capture_btn.setCheckable(True)
        self._blk_capture_btn.clicked.connect(self._on_capture_blocked_key_clicked)
        ac.addWidget(self._blk_capture_btn)
        ac.addWidget(QLabel("Or add VK hex:"))
        self._blk_vk_input = QLineEdit()
        self._blk_vk_input.setPlaceholderText("e.g. 0x20 or 32")
        self._blk_vk_input.setMaximumWidth(130)
        ac.addWidget(self._blk_vk_input)
        add_btn = QPushButton("Add VK")
        add_btn.clicked.connect(self._on_add_blocked_vk_clicked)
        ac.addWidget(add_btn)
        self._blk_add_status = QLabel("")
        self._blk_add_status.setObjectName("AppSubtitle")
        ac.addWidget(self._blk_add_status, 1)
        layout.addWidget(add_card)

        # Per-key checkbox table
        self._blocked_table = QTableWidget(0, 5)
        self._blocked_table.setHorizontalHeaderLabels(
            ["Block", "VK Code", "Key Name", "Active Profile Action", ""]
        )
        self._blocked_table.setAlternatingRowColors(True)
        self._blocked_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._blocked_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._blocked_table.verticalHeader().setVisible(False)
        bh = self._blocked_table.horizontalHeader()
        bh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        bh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        bh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        bh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        bh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._blocked_table, 1)

        footer = QLabel(
            "Safety-protected (never blocked): Ctrl, Shift, Alt, Win, C, Tab, Delete, F1–F12  •  "
            "Pause: Ctrl+Shift+B  •  Emergency Stop: Ctrl+Shift+Alt+R"
        )
        footer.setObjectName("AppSubtitle")
        layout.addWidget(footer)

        return page

    def _build_devices_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        top = QHBoxLayout()
        info = QLabel("Connected HID Keyboard, Consumer Control & Vendor interfaces:")
        info.setObjectName("AppSubtitle")
        top.addWidget(info)
        top.addStretch()

        use_btn = QPushButton("Use Selected Device")
        use_btn.clicked.connect(self._use_selected_device_row)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self._refresh_devices)
        top.addWidget(use_btn)
        top.addWidget(refresh_btn)
        layout.addLayout(top)

        self._dev_table = QTableWidget(0, 6)
        self._dev_table.setHorizontalHeaderLabels(
            ["Type", "Connection", "VID:PID", "Handle", "Usage", "Name"]
        )
        self._dev_table.setAlternatingRowColors(True)
        self._dev_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._dev_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._dev_table.verticalHeader().setVisible(False)
        dh = self._dev_table.horizontalHeader()
        for col in range(5):
            dh.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self._dev_table, 1)

        return page

    def _build_log_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        bar = QHBoxLayout()
        self._show_releases_cb = QCheckBox("Show release events")
        self._show_releases_cb.setChecked(True)
        self._show_unmapped_cb = QCheckBox("Show unmapped buttons")
        self._show_unmapped_cb.setChecked(True)
        clear_btn = QPushButton("Clear Log")
        bar.addWidget(self._show_releases_cb)
        bar.addWidget(self._show_unmapped_cb)
        bar.addStretch()
        bar.addWidget(clear_btn)
        layout.addLayout(bar)

        self._log_view = QPlainTextEdit()
        self._log_view.setObjectName("LogView")
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumBlockCount(600)
        clear_btn.clicked.connect(self._log_view.clear)
        layout.addWidget(self._log_view, 1)

        return page

    def _build_settings_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        # Startup & Tray Card
        gen_card = _card()
        gc = QVBoxLayout(gen_card)
        gc.setContentsMargins(18, 16, 18, 16)
        gc.setSpacing(10)
        lbl_gen = QLabel("STARTUP & SYSTEM TRAY")
        lbl_gen.setObjectName("SectionTitle")
        gc.addWidget(lbl_gen)

        self._auto_start_cb = QCheckBox("Automatically start virtual controller when WandNova opens")
        self._min_to_tray_cb = QCheckBox("Minimize to system tray instead of exiting on window close")
        self._win_startup_cb = QCheckBox("Launch WandNova automatically when signing into Windows")
        self._win_startup_cb.toggled.connect(self._on_win_startup_toggled)
        gc.addWidget(self._auto_start_cb)
        gc.addWidget(self._min_to_tray_cb)
        gc.addWidget(self._win_startup_cb)
        layout.addWidget(gen_card)

        # Laptop Mouse Tuning Card
        mouse_card = _card()
        mg = QGridLayout(mouse_card)
        mg.setContentsMargins(18, 16, 18, 16)
        mg.setHorizontalSpacing(14)
        mg.setVerticalSpacing(12)
        lbl_mouse = QLabel("LAPTOP MOUSE & SCROLL SPEED")
        lbl_mouse.setObjectName("SectionTitle")
        mg.addWidget(lbl_mouse, 0, 0, 1, 3)

        mg.addWidget(QLabel("Cursor Speed:"), 1, 0)
        self._mouse_slider = QSlider(Qt.Orientation.Horizontal)
        self._mouse_slider.setRange(4, 40)
        self._mouse_slider.valueChanged.connect(self._on_mouse_speed_changed)
        self._mouse_val_lbl = QLabel("14 px")
        mg.addWidget(self._mouse_slider, 1, 1)
        mg.addWidget(self._mouse_val_lbl, 1, 2)

        mg.addWidget(QLabel("Scroll Speed:"), 2, 0)
        self._scroll_slider = QSlider(Qt.Orientation.Horizontal)
        self._scroll_slider.setRange(1, 10)
        self._scroll_slider.valueChanged.connect(self._on_scroll_speed_changed)
        self._scroll_val_lbl = QLabel("2")
        mg.addWidget(self._scroll_slider, 2, 1)
        mg.addWidget(self._scroll_val_lbl, 2, 2)
        mg.setColumnStretch(1, 1)
        layout.addWidget(mouse_card)

        # Utilities row
        util_row = QHBoxLayout()
        open_prof_btn = QPushButton("Open Profiles Folder")
        open_prof_btn.clicked.connect(self._open_profiles_folder)
        reset_btn = QPushButton("Reset Settings to Defaults")
        reset_btn.clicked.connect(self._reset_settings)
        util_row.addWidget(open_prof_btn)
        util_row.addWidget(reset_btn)
        util_row.addStretch()
        layout.addLayout(util_row)
        layout.addStretch()

        return page

    def _build_tray(self) -> None:
        tray = QSystemTrayIcon(self._icon, self)
        tray.setToolTip(f"{__app_name__} v{__version__}")
        menu = QMenu(self)

        show_act = QAction("Show WandNova", self)
        show_act.triggered.connect(self._restore_from_tray)
        self._tray_toggle_act = QAction("Start Controller", self)
        self._tray_toggle_act.triggered.connect(self._toggle_running)

        mode_menu = QMenu("Switch Mode", menu)
        for m_id, label in (
            ("xbox360", "Xbox 360"),
            ("ds4", "DualShock 4"),
            ("laptop", "Laptop Mouse"),
        ):
            act = QAction(label, mode_menu)
            act.triggered.connect(lambda _c=False, m=m_id: self._select_mode(m))
            mode_menu.addAction(act)

        quit_act = QAction("Quit", self)
        quit_act.triggered.connect(self._quit_app)

        menu.addAction(show_act)
        menu.addAction(self._tray_toggle_act)
        menu.addMenu(mode_menu)
        menu.addSeparator()
        menu.addAction(quit_act)

        tray.setContextMenu(menu)
        tray.activated.connect(
            lambda reason: self._restore_from_tray()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )
        tray.show()
        self._tray = tray

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _quit_app(self) -> None:
        self._really_quit = True
        self.close()

    # ------------------------------------------------------------------ Settings

    def _apply_saved_settings_to_ui(self) -> None:
        s = self._settings
        self._dpad_stick_cb.setChecked(s.dpad_as_left_stick)
        self._block_digits_cb.setChecked(s.block_digits)
        self._block_keys_cb.setChecked(s.block_keys)
        self._block_custom_cb.setChecked(s.block_custom)
        self._auto_start_cb.setChecked(s.auto_start_controller)
        self._min_to_tray_cb.setChecked(s.minimize_to_tray)
        self._win_startup_cb.blockSignals(True)
        self._win_startup_cb.setChecked(is_startup_enabled())
        self._win_startup_cb.blockSignals(False)
        self._show_releases_cb.setChecked(s.show_releases_log)
        self._show_unmapped_cb.setChecked(s.show_unmapped_log)
        self._mouse_slider.setValue(int(round(s.mouse_speed)))
        self._scroll_slider.setValue(int(round(s.scroll_speed)))
        self._select_mode(s.last_mode, from_profile=True)

    def _persist_settings(self) -> None:
        prof_path = ""
        if self._active_profile.source_path is not None:
            prof_path = str(self._active_profile.source_path)
        s = AppSettings(
            last_profile=prof_path or self._settings.last_profile,
            last_mode=self._active_mode,
            dpad_as_left_stick=self._dpad_stick_cb.isChecked(),
            block_digits=self._block_digits_cb.isChecked(),
            block_keys=self._block_keys_cb.isChecked(),
            block_custom=self._block_custom_cb.isChecked(),
            custom_blocked_vks=sorted(self._custom_blocked_vks),
            mouse_speed=float(self._mouse_slider.value()),
            scroll_speed=float(self._scroll_slider.value()),
            auto_start_controller=self._auto_start_cb.isChecked(),
            minimize_to_tray=self._min_to_tray_cb.isChecked(),
            show_releases_log=self._show_releases_cb.isChecked(),
            show_unmapped_log=self._show_unmapped_cb.isChecked(),
        )
        self._settings = s
        if self._settings_path is not None:
            save_settings(s, self._settings_path)
        else:
            save_settings(s)

    def _on_win_startup_toggled(self, checked: bool) -> None:
        ok = set_startup_enabled(checked)
        if not ok:
            self._append_log("Could not update Windows startup registry entry.")

    def _on_mouse_speed_changed(self, value: int) -> None:
        self._mouse_val_lbl.setText(f"{value} px")
        self._active_profile.settings.mouse_speed = float(value)
        if self._bridge is not None and isinstance(self._bridge.backend, LaptopBackend):
            self._bridge.backend.mouse_speed = float(value)

    def _on_scroll_speed_changed(self, value: int) -> None:
        self._scroll_val_lbl.setText(str(value))
        self._active_profile.settings.scroll_speed = float(value)
        if self._bridge is not None and isinstance(self._bridge.backend, LaptopBackend):
            self._bridge.backend.scroll_speed = float(value)

    def _open_profiles_folder(self) -> None:
        DEFAULT_PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(DEFAULT_PROFILES_DIR))  # type: ignore[attr-defined]

    def _reset_settings(self) -> None:
        self._settings = AppSettings()
        self._apply_saved_settings_to_ui()
        self._persist_settings()
        self._append_log("Settings reset to defaults.")

    # ------------------------------------------------------------------ Helpers

    def _append_log(self, text: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self._log_view.appendPlainText(f"[{ts}] {text}")

    def _update_driver_badge(self) -> None:
        status = check_vigembus()
        if status.installed:
            ver = f" v{status.version}" if status.version else ""
            self._driver_badge.setText(f"ViGEmBus OK{ver}")
            self._driver_badge.setObjectName("BadgeOk")
            self._driver_badge.setToolTip(status.details)
        else:
            self._driver_badge.setText("Install ViGEmBus ↗")
            self._driver_badge.setObjectName("BadgeWarn")
            self._driver_badge.setToolTip(
                f"ViGEmBus driver missing. Click to open {VIGEMBUS_DOWNLOAD_URL}"
            )
        self._driver_badge.style().unpolish(self._driver_badge)
        self._driver_badge.style().polish(self._driver_badge)

    def _on_driver_badge_click(self, _event: object) -> None:
        if not check_vigembus().installed:
            webbrowser.open(VIGEMBUS_DOWNLOAD_URL)

    def _refresh_devices(self) -> None:
        try:
            self._devices = list_devices()
        except OSError as exc:
            self._append_log(f"ERROR listing devices: {exc}")
            self._devices = []

        self._dev_table.setRowCount(len(self._devices))
        for row, dev in enumerate(self._devices):
            vals = (
                dev.device_type_name,
                dev.connection,
                dev.vid_pid,
                dev.handle_hex,
                dev.usage_label,
                dev.name,
            )
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, dev)
                self._dev_table.setItem(row, col, item)

        prev_key = self._selected_device_key
        groups: dict[tuple[Optional[int], Optional[int], str], list[DeviceInfo]] = {}
        for dev in self._devices:
            short_name = dev.name.split(" (", 1)[0].strip()
            key = (dev.vid, dev.pid, short_name if dev.vid is None else "")
            groups.setdefault(key, []).append(dev)

        self._device_combo.blockSignals(True)
        self._device_combo.clear()
        self._device_combo.addItem("Auto (Match Profile VID:PID)", None)
        restore_idx = 0
        for key, devs in groups.items():
            sample = devs[0]
            short_name = sample.name.split(" (", 1)[0].strip()
            count_note = f" [{len(devs)} interfaces]" if len(devs) > 1 else ""
            label = f"{short_name} — {sample.connection} ({sample.vid_pid}){count_note}"
            self._device_combo.addItem(label, key)
            if prev_key == key:
                restore_idx = self._device_combo.count() - 1
        self._device_combo.setCurrentIndex(restore_idx)
        self._device_combo.blockSignals(False)

    def _reload_profiles(self, preferred_path: str = "") -> None:
        self._profiles = list_profiles(DEFAULT_PROFILES_DIR)
        self._profile_combo.blockSignals(True)
        self._profile_combo.clear()
        for prof in self._profiles:
            fname = prof.source_path.name if prof.source_path else prof.name
            self._profile_combo.addItem(f"{prof.name} ({fname})", prof)
        self._profile_combo.blockSignals(False)

        if self._profiles:
            chosen_idx = 0
            pref_name = Path(preferred_path).name if preferred_path else "default_gamepad.json"
            for idx, prof in enumerate(self._profiles):
                if prof.source_path and (
                    str(prof.source_path) == preferred_path or prof.source_path.name == pref_name
                ):
                    chosen_idx = idx
                    break
            self._profile_combo.setCurrentIndex(chosen_idx)
            self._apply_profile(self._profiles[chosen_idx])
        else:
            self._apply_profile(Profile(name="Default Xbox 360", mode="xbox360"))

    def _apply_profile(self, profile: Profile) -> None:
        self._active_profile = profile
        self._dirty_profile = False
        self._dpad_stick_cb.blockSignals(True)
        self._dpad_stick_cb.setChecked(profile.settings.dpad_as_left_stick)
        self._dpad_stick_cb.blockSignals(False)
        self._select_mode(profile.mode, from_profile=True)
        self._refresh_action_combo()
        self._refresh_map_table()
        self._refresh_blocked_table()

        if profile.device.vid is not None and profile.device.pid is not None:
            for idx in range(1, self._device_combo.count()):
                key = self._device_combo.itemData(idx)
                if key and key[0] == profile.device.vid and key[1] == profile.device.pid:
                    self._device_combo.setCurrentIndex(idx)
                    break

        if self._bridge is not None:
            self._bridge.profile = profile
            self._bridge.set_dpad_as_left_stick(self._dpad_stick_cb.isChecked())
            self._sync_blocker()

    def _refresh_action_combo(self) -> None:
        current = self._action_combo.currentText()
        actions = LAPTOP_ACTIONS if self._active_mode == "laptop" else GAMEPAD_ACTIONS
        self._action_combo.clear()
        self._action_combo.addItems(actions)
        if current in actions:
            self._action_combo.setCurrentText(current)

    def _refresh_blocked_table(self) -> None:
        profile_vk_actions: dict[int, str] = {}
        for k, entry in self._active_profile.mappings.items():
            upper = k.strip().upper()
            if upper.startswith("KB:VK_0X"):
                try:
                    vk = int(upper[8:], 16)
                    profile_vk_actions[vk] = entry.action
                except ValueError:
                    continue

        candidate_vks = sorted(
            (set(DIGIT_VKS) | set(profile_vk_actions.keys()) | self._extra_candidate_vks)
            - NEVER_BLOCK_VKS
        )
        self._blocked_table.setRowCount(len(candidate_vks))
        for row, vk in enumerate(candidate_vks):
            cb_widget = QWidget()
            cb_layout = QHBoxLayout(cb_widget)
            cb_layout.setContentsMargins(10, 0, 10, 0)
            cb_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb = QCheckBox()
            cb.setChecked(vk in self._custom_blocked_vks)
            cb.toggled.connect(lambda checked, code=vk: self._on_blocked_vk_toggled(code, checked))
            cb_layout.addWidget(cb)
            self._blocked_table.setCellWidget(row, 0, cb_widget)

            self._blocked_table.setItem(row, 1, QTableWidgetItem(f"0x{vk:02X}"))
            self._blocked_table.setItem(row, 2, QTableWidgetItem(get_vk_name(vk)))
            self._blocked_table.setItem(
                row, 3, QTableWidgetItem(profile_vk_actions.get(vk, "—"))
            )

            if vk in self._extra_candidate_vks and vk not in DIGIT_VKS and vk not in profile_vk_actions:
                rm_btn = QPushButton("Remove")
                rm_btn.setObjectName("DangerBtn")
                rm_btn.clicked.connect(lambda _c=False, code=vk: self._remove_extra_blocked_vk(code))
                self._blocked_table.setCellWidget(row, 4, rm_btn)
            else:
                self._blocked_table.setItem(row, 4, QTableWidgetItem(""))

        self._update_blocker_status_text()

    def _on_blocked_vk_toggled(self, vk: int, checked: bool) -> None:
        if checked:
            self._custom_blocked_vks.add(vk)
        else:
            self._custom_blocked_vks.discard(vk)
        if not self._block_custom_cb.isChecked() and checked:
            self._block_custom_cb.blockSignals(True)
            self._block_custom_cb.setChecked(True)
            self._block_custom_cb.blockSignals(False)
        self._update_blocker_status_text()
        if self._running:
            self._sync_blocker()

    def _apply_blocked_preset(self, preset: str) -> None:
        if preset == "digits":
            self._custom_blocked_vks = set(DIGIT_VKS) - NEVER_BLOCK_VKS
        elif preset == "nav":
            self._custom_blocked_vks = {0x0D, 0x1B, 0x25, 0x26, 0x27, 0x28} - NEVER_BLOCK_VKS
        elif preset == "mapped":
            self._custom_blocked_vks = extract_profile_vks(self._active_profile.mappings.keys()) - NEVER_BLOCK_VKS
        elif preset == "clear":
            self._custom_blocked_vks.clear()
        self._block_custom_cb.blockSignals(True)
        self._block_custom_cb.setChecked(bool(self._custom_blocked_vks))
        self._block_custom_cb.blockSignals(False)
        self._refresh_blocked_table()
        if self._running:
            self._sync_blocker()
        self._append_log(f"Applied blocked-keys preset '{preset}' ({len(self._custom_blocked_vks)} key(s)).")

    def _on_capture_blocked_key_clicked(self, checked: bool) -> None:
        if checked:
            self._detect_btn.setChecked(False)
            self._detect_btn.setText("Auto-Detect")
            self._capture_btn.setChecked(False)
            self._capture_btn.setText("Capture Remote Button")
            self._capture_mode = "add_blocked_key"
            self._blk_capture_btn.setText("Press Remote Key...")
            self._blk_add_status.setText("Listening for next keyboard key press...")
        else:
            self._capture_mode = None
            self._blk_capture_btn.setText("Capture Key from Remote")
            self._blk_add_status.setText("")

    def _on_add_blocked_vk_clicked(self) -> None:
        raw = self._blk_vk_input.text().strip()
        if not raw:
            return
        try:
            vk = int(raw, 16) if raw.lower().startswith("0x") else int(raw, 0)
        except ValueError:
            self._blk_add_status.setText(f"Invalid VK code: {raw}")
            return
        if not (0 < vk < 256):
            self._blk_add_status.setText("VK code must be between 0x01 and 0xFF.")
            return
        if vk in NEVER_BLOCK_VKS:
            self._blk_add_status.setText(f"{get_vk_name(vk)} is safety-protected and cannot be blocked.")
            return
        self._extra_candidate_vks.add(vk)
        self._custom_blocked_vks.add(vk)
        self._block_custom_cb.blockSignals(True)
        self._block_custom_cb.setChecked(True)
        self._block_custom_cb.blockSignals(False)
        self._blk_vk_input.clear()
        self._blk_add_status.setText(f"Added {get_vk_name(vk)} (0x{vk:02X}) to blocked list.")
        self._refresh_blocked_table()
        if self._running:
            self._sync_blocker()

    def _remove_extra_blocked_vk(self, vk: int) -> None:
        self._extra_candidate_vks.discard(vk)
        self._custom_blocked_vks.discard(vk)
        self._refresh_blocked_table()
        if self._running:
            self._sync_blocker()

    def _toggle_blocker_pause(self) -> None:
        if self._blocker is None:
            return
        self._blocker.toggle()

    def _update_blocker_status_text(self) -> None:
        if self._blocker is not None and self._running:
            state = "ACTIVE" if self._blocker.enabled else "PAUSED"
            count = len(self._blocker.blocked_vks)
            self._blk_status_lbl.setText(f"Key Blocker: {state} ({count} key(s) managed)")
            self._blk_pause_btn.setEnabled(True)
            self._blk_pause_btn.setText("Pause Blocking" if self._blocker.enabled else "Resume Blocking")
        else:
            count = len(self._custom_blocked_vks)
            self._blk_status_lbl.setText(
                f"Custom list: {count} key(s) selected  •  Start controller to activate blocking."
            )
            self._blk_pause_btn.setEnabled(False)
            self._blk_pause_btn.setText("Pause Blocking")

    def _refresh_map_table(self) -> None:
        items = list(self._active_profile.mappings.items())
        actions = LAPTOP_ACTIONS if self._active_mode == "laptop" else GAMEPAD_ACTIONS
        self._map_table.setRowCount(len(items))
        for row, (key, entry) in enumerate(items):
            self._map_table.setItem(row, 0, QTableWidgetItem(key))
            self._map_table.setItem(row, 1, QTableWidgetItem(entry.label or "—"))

            # Inline dropdown for instant 1-click action editing
            act_combo = QComboBox()
            act_combo.addItems(actions)
            if entry.action not in actions:
                act_combo.addItem(entry.action)
            act_combo.setCurrentText(entry.action)
            act_combo.currentTextChanged.connect(
                lambda new_act, k=key: self._update_mapping_action(k, new_act)
            )
            self._map_table.setCellWidget(row, 2, act_combo)

            rebind_btn = QPushButton("Rebind")
            rebind_btn.clicked.connect(lambda _c=False, k=key: self._start_row_rebind(k))
            self._map_table.setCellWidget(row, 3, rebind_btn)

            del_btn = QPushButton("Remove")
            del_btn.setObjectName("DangerBtn")
            del_btn.clicked.connect(lambda _c=False, k=key: self._delete_mapping(k))
            self._map_table.setCellWidget(row, 4, del_btn)

        suffix = " (unsaved changes)" if self._dirty_profile else ""
        self._map_count_lbl.setText(f"{len(items)} mapping(s){suffix}")

    def _start_row_rebind(self, old_key: str) -> None:
        entry = self._active_profile.mappings.get(old_key)
        if entry is None:
            return
        self._detect_btn.setChecked(False)
        self._detect_btn.setText("Auto-Detect")
        self._capture_btn.setChecked(False)
        self._capture_btn.setText("Capture Remote Button")
        self._capture_mode = "rebind_row"
        self._rebind_old_key = old_key
        self._rebind_action = entry.action
        self._capture_status.setText(
            f"Rebinding [{entry.action}] (was {old_key}) — press the new button on your remote..."
        )

    def _update_mapping_action(self, binding_key: str, new_action: str) -> None:
        entry = self._active_profile.mappings.get(binding_key)
        if entry is None or entry.action == new_action:
            return
        entry.action = new_action.strip().upper()
        self._dirty_profile = True
        self._map_count_lbl.setText(
            f"{len(self._active_profile.mappings)} mapping(s) (unsaved changes)"
        )
        self._append_log(f"Updated {binding_key} -> {entry.action}")

    def _delete_mapping(self, binding_key: str) -> None:
        if binding_key in self._active_profile.mappings:
            del self._active_profile.mappings[binding_key]
            self._dirty_profile = True
            self._refresh_map_table()
            if self._running:
                self._sync_blocker()
            self._append_log(f"Removed mapping: {binding_key}")

    def _create_new_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "New Profile", "Profile name:")
        if not ok or not name.strip():
            return
        safe_slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in name.strip().lower())
        out_path = DEFAULT_PROFILES_DIR / f"{safe_slug}.json"
        new_prof = Profile(
            name=name.strip(),
            mode=self._active_mode,
            device=self._active_profile.device,
        )
        save_profile(new_prof, out_path)
        self._reload_profiles(preferred_path=str(out_path))
        self._append_log(f"Created new profile: {out_path.name}")

    def _delete_current_profile(self) -> None:
        path = self._active_profile.source_path
        if path is None or not path.is_file():
            return
        reply = QMessageBox.question(
            self,
            "Delete Profile",
            f"Delete profile '{self._active_profile.name}' ({path.name})?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            path.unlink()
            self._append_log(f"Deleted profile: {path.name}")
            self._reload_profiles()
        except OSError as exc:
            QMessageBox.warning(self, "Delete Failed", str(exc))

    def _select_mode(self, mode: str, *, from_profile: bool = False) -> None:
        self._active_mode = mode
        for m_id, btn in self._mode_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(m_id == mode)
            btn.blockSignals(False)
        self._visualizer.set_mode(mode)
        self._visualizer.set_dpad_as_stick(self._dpad_stick_cb.isChecked())
        self._refresh_action_combo()

        if not from_profile:
            self._active_profile.mode = mode
            self._refresh_map_table()
        if self._running and self._bridge is not None and self._bridge.active_mode != mode:
            if mode in ("xbox360", "ds4") and not check_vigembus().installed:
                QMessageBox.warning(
                    self,
                    "ViGEmBus Required",
                    f"Xbox 360 and DualShock 4 modes require ViGEmBus.\n\nDownload:\n{VIGEMBUS_DOWNLOAD_URL}",
                )
                return
            try:
                self._bridge.switch_mode(mode)
                self._visualizer.clear_pressed()
                self._sync_blocker()
                self._update_running_ui(True)
                self._append_log(f"Switched mode to {mode.upper()}")
            except RuntimeError as exc:
                self._signals.engine_error.emit(str(exc))

    # ------------------------------------------------------------------ Raw Input & Engine

    def _start_raw_listener(self) -> None:
        if self._listener is not None:
            return
        self._listener = RawInputListener(
            on_event=self._signals.event_received.emit,
            on_device_change=self._signals.device_changed.emit,
        )
        try:
            self._listener.start()
            usages = ", ".join(f"0x{p:02X}:0x{u:02X}" for p, u in self._listener.registered_usages)
            self._append_log(f"Raw Input listener ready ({usages})")
        except OSError as exc:
            self._append_log(f"ERROR starting Raw Input listener: {exc}")
            self._listener = None

    def _toggle_running(self) -> None:
        if self._running:
            self._stop_controller()
        else:
            self._start_controller()

    def _start_controller(self) -> None:
        if self._active_mode in ("xbox360", "ds4") and not check_vigembus().installed:
            QMessageBox.warning(
                self,
                "ViGEmBus Driver Missing",
                f"Virtual Xbox 360 / DualShock 4 emulation requires ViGEmBus.\n\n"
                f"Download from:\n{VIGEMBUS_DOWNLOAD_URL}",
            )
            return

        if self._listener is None:
            self._start_raw_listener()

        self._active_profile.settings.mouse_speed = float(self._mouse_slider.value())
        self._active_profile.settings.scroll_speed = float(self._scroll_slider.value())

        self._bridge = ControllerBridge(
            profile=self._active_profile,
            mode_override=self._active_mode,
            dpad_as_left_stick=self._dpad_stick_cb.isChecked(),
            on_action=lambda ev, bk, act, pr: self._signals.action_triggered.emit(
                bk, ev.key_name, act, pr
            ),
            on_unmapped=lambda ev, bk: self._signals.unmapped_pressed.emit(bk, ev.key_name),
        )
        try:
            self._bridge.start()
        except RuntimeError as exc:
            QMessageBox.critical(self, "Controller Error", str(exc))
            self._bridge = None
            return

        self._running = True
        self._sync_blocker()
        self._update_running_ui(True)
        self._append_log(
            f"Controller STARTED ({self._active_mode.upper()}) — profile: {self._active_profile.name}"
        )

    def _stop_controller(self) -> None:
        self._stop_blocker()
        if self._bridge is not None:
            self._bridge.suppressed_vks.clear()
            self._bridge.stop()
            self._bridge = None
        self._running = False
        self._visualizer.clear_pressed()
        self._update_running_ui(False)
        self._append_log("Controller STOPPED (virtual gamepad disconnected cleanly).")

    def _update_running_ui(self, running: bool) -> None:
        if running:
            self._status_badge.setText(f"ACTIVE • {self._active_mode.upper()}")
            self._status_badge.setObjectName("BadgeActive")
            self._start_btn.setText("Stop Controller")
            self._start_btn.setObjectName("PrimaryStop")
            if self._tray is not None:
                self._tray_toggle_act.setText("Stop Controller")
        else:
            self._status_badge.setText("STOPPED")
            self._status_badge.setObjectName("BadgeIdle")
            self._start_btn.setText("Start Controller")
            self._start_btn.setObjectName("PrimaryStart")
            if self._tray is not None:
                self._tray_toggle_act.setText("Start Controller")
        for widget in (self._status_badge, self._start_btn):
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def _stop_blocker(self) -> None:
        if self._blocker is not None:
            self._blocker.stop()
            self._blocker = None
        if self._bridge is not None:
            self._bridge.suppressed_vks.clear()
        self._blocker_hint.setText(
            "Key blocker: Off  •  Ctrl+Shift+B pause  •  Ctrl+Shift+Alt+R emergency stop"
        )
        self._update_blocker_status_text()

    def _sync_blocker(self) -> None:
        if not self._running or self._bridge is None:
            self._stop_blocker()
            return
        # Never block keyboard keys in Laptop Mouse / Media mode.
        if self._active_mode == "laptop":
            self._stop_blocker()
            self._blocker_hint.setText(
                "Key blocker: Disabled in Laptop Mouse mode (keys stay normal)"
            )
            self._blk_status_lbl.setText(
                "Key Blocker: Disabled in Laptop Mouse mode (only active in Xbox 360 / PlayStation modes)."
            )
            return
        want_digits = self._block_digits_cb.isChecked()
        want_all = self._block_keys_cb.isChecked()
        want_custom = self._block_custom_cb.isChecked()
        if not (want_digits or want_all or want_custom):
            self._stop_blocker()
            return

        target_vks: set[int] = set()
        if want_all:
            target_vks |= extract_profile_vks(self._active_profile.mappings.keys())
        if want_digits:
            target_vks |= set(DIGIT_VKS)
        if want_custom:
            target_vks |= set(self._custom_blocked_vks)

        if not target_vks:
            self._stop_blocker()
            return

        self._stop_blocker()
        self._blocker = KeyBlocker(
            target_vks,
            on_blocked_key=lambda ev: self._bridge.handle_event(ev, from_blocker=True)
            if self._bridge is not None
            else None,
            on_toggle=lambda on: self._signals.blocker_toggled.emit(on),
            on_failsafe=lambda: self._signals.failsafe_triggered.emit(),
            on_error=lambda msg: self._signals.engine_error.emit(msg),
        )
        try:
            self._blocker.start()
            self._bridge.suppressed_vks = set(self._blocker.blocked_vks)
            self._blocker_hint.setText(
                f"Key blocker: ACTIVE ({len(self._blocker.blocked_vks)} key(s))  •  "
                "Ctrl+Shift+B pause  •  Ctrl+Shift+Alt+R stop"
            )
            self._update_blocker_status_text()
        except OSError as exc:
            self._append_log(f"ERROR starting KeyBlocker: {exc}")
            self._blocker = None
            self._update_blocker_status_text()

    # ------------------------------------------------------------------ UI Slots

    def _on_raw_event_ui(self, event: InputEvent) -> None:
        if self._capture_mode == "detect_device":
            if event.device.handle == 0 or event.pressed is False:
                return
            self._capture_mode = None
            self._detect_btn.setChecked(False)
            self._detect_btn.setText("Auto-Detect")
            self._apply_detected_device(event.device)
            return

        if self._capture_mode == "bind_button":
            if event.device.handle == 0 or event.pressed is False:
                return
            if self._selected_device_key is not None:
                vid, pid, _ = self._selected_device_key
                if vid is not None and pid is not None and (
                    event.device.vid != vid or event.device.pid != pid
                ):
                    return
            action = self._action_combo.currentText()
            key = event_to_binding_key(event)
            self._active_profile.set_mapping(key, action, label=event.key_name)
            self._dirty_profile = True
            self._capture_mode = None
            self._capture_btn.setChecked(False)
            self._capture_btn.setText("Capture Remote Button")
            self._capture_status.setText(f"Bound {key} ({event.key_name}) → {action}")
            self._refresh_map_table()
            if self._running:
                self._sync_blocker()
            self._append_log(f"Mapped {key} ({event.key_name}) -> {action}")
            return

        if self._capture_mode == "rebind_row":
            if event.device.handle == 0 or event.pressed is False:
                return
            if self._selected_device_key is not None:
                vid, pid, _ = self._selected_device_key
                if vid is not None and pid is not None and (
                    event.device.vid != vid or event.device.pid != pid
                ):
                    return
            old_key = self._rebind_old_key
            action = self._rebind_action or ""
            new_key = event_to_binding_key(event)
            if old_key and old_key in self._active_profile.mappings and old_key != new_key:
                del self._active_profile.mappings[old_key]
            if action:
                self._active_profile.set_mapping(new_key, action, label=event.key_name)
            self._dirty_profile = True
            self._capture_mode = None
            self._rebind_old_key = None
            self._rebind_action = None
            self._capture_status.setText(f"Rebound {new_key} ({event.key_name}) → {action}")
            self._refresh_map_table()
            if self._running:
                self._sync_blocker()
            self._append_log(f"Rebound {old_key} -> {new_key} ({event.key_name}) => {action}")
            return

        if self._capture_mode == "add_blocked_key":
            if event.device.handle == 0 or event.pressed is False or event.kind != "keyboard":
                return
            vk = event.vkey
            self._capture_mode = None
            self._blk_capture_btn.setChecked(False)
            self._blk_capture_btn.setText("Capture Key from Remote")
            if vk is None or vk in NEVER_BLOCK_VKS:
                self._blk_add_status.setText("Key is safety-protected and cannot be blocked.")
                return
            self._extra_candidate_vks.add(vk)
            self._custom_blocked_vks.add(vk)
            self._block_custom_cb.blockSignals(True)
            self._block_custom_cb.setChecked(True)
            self._block_custom_cb.blockSignals(False)
            self._blk_add_status.setText(f"Captured & blocked {get_vk_name(vk)} (0x{vk:02X})")
            self._refresh_blocked_table()
            if self._running:
                self._sync_blocker()
            self._append_log(f"Added custom blocked key: {get_vk_name(vk)} (0x{vk:02X})")
            return

        if self._running and self._bridge is not None:
            self._bridge.handle_event(event)

    def _on_action_ui(self, binding_key: str, key_name: str, action: str, pressed: bool) -> None:
        self._visualizer.set_action_state(action, pressed)
        state = "PRESS" if pressed else "RELEASE"
        self._last_input_lbl.setText(f"{state}: {key_name}  →  {action}")
        if pressed or self._show_releases_cb.isChecked():
            self._append_log(f"[{state:<7}] {binding_key:<20} ({key_name}) -> {action}")

    def _on_unmapped_ui(self, binding_key: str, key_name: str) -> None:
        self._last_input_lbl.setText(f"UNMAPPED: {binding_key} ({key_name})")
        if self._show_unmapped_cb.isChecked():
            self._append_log(f"[UNMAP  ] {binding_key:<20} ({key_name})")

    def _on_blocker_toggled_ui(self, enabled: bool) -> None:
        if self._bridge is not None and self._blocker is not None:
            if enabled:
                self._bridge.suppressed_vks = set(self._blocker.blocked_vks)
                self._blocker_hint.setText(
                    f"Key blocker: ACTIVE ({len(self._blocker.blocked_vks)} key(s))  •  Ctrl+Shift+B to pause"
                )
            else:
                self._bridge.suppressed_vks.clear()
                self._blocker_hint.setText("Key blocker: PAUSED  •  Press Ctrl+Shift+B to resume")
        self._append_log(f"Key blocker {'ACTIVE' if enabled else 'PAUSED'} (Ctrl+Shift+B)")
        self._update_blocker_status_text()

    def _on_failsafe_ui(self) -> None:
        self._block_digits_cb.blockSignals(True)
        self._block_keys_cb.blockSignals(True)
        self._block_custom_cb.blockSignals(True)
        self._block_digits_cb.setChecked(False)
        self._block_keys_cb.setChecked(False)
        self._block_custom_cb.setChecked(False)
        self._block_digits_cb.blockSignals(False)
        self._block_keys_cb.blockSignals(False)
        self._block_custom_cb.blockSignals(False)
        self._stop_controller()
        self._last_input_lbl.setText("FAILSAFE: Engine stopped & keys restored")
        self._append_log("FAILSAFE (Ctrl+Shift+Alt+R): Key suppression paused and engine stopped.")

    def _on_device_changed_ui(self, handle: int, arrived: bool) -> None:
        self._append_log(f"Device {'connected' if arrived else 'disconnected'}: 0x{handle:X}")
        self._refresh_devices()

    def _on_engine_error_ui(self, message: str) -> None:
        self._append_log(f"ERROR: {message}")
        QMessageBox.critical(self, "WandNova Error", message)

    def _on_auto_detect_clicked(self, checked: bool) -> None:
        if checked:
            self._capture_btn.setChecked(False)
            self._capture_btn.setText("Capture Remote Button")
            self._capture_mode = "detect_device"
            self._detect_btn.setText("Press Remote...")
            self._last_input_lbl.setText("Press ANY button on your TV remote...")
        else:
            self._capture_mode = None
            self._detect_btn.setText("Auto-Detect")

    def _apply_detected_device(self, dev: DeviceInfo) -> None:
        short_name = dev.name.split(" (", 1)[0].strip()
        target_key = (dev.vid, dev.pid, short_name if dev.vid is None else "")
        self._selected_device_key = target_key
        self._active_profile.device = DeviceFilter(
            name=short_name,
            vid=dev.vid,
            pid=dev.pid,
            match_by="vid_pid" if dev.vid is not None and dev.pid is not None else "handle",
        )
        self._dirty_profile = True
        self._refresh_devices()
        self._last_input_lbl.setText(f"Locked: {short_name} ({dev.vid_pid})")
        self._append_log(f"Auto-detected remote: {short_name} ({dev.vid_pid}, {dev.handle_hex})")

    def _on_capture_bind_clicked(self, checked: bool) -> None:
        if checked:
            self._detect_btn.setChecked(False)
            self._detect_btn.setText("Auto-Detect")
            self._capture_mode = "bind_button"
            self._capture_btn.setText("Listening...")
            self._capture_status.setText(
                f"Press the remote button you want to bind to [{self._action_combo.currentText()}]..."
            )
        else:
            self._capture_mode = None
            self._capture_btn.setText("Capture Remote Button")

    def _on_device_combo_changed(self, idx: int) -> None:
        if idx < 0:
            return
        key = self._device_combo.itemData(idx)
        self._selected_device_key = key
        if key is not None:
            vid, pid, _ = key
            self._active_profile.device = DeviceFilter(
                name=self._device_combo.currentText().split(" — ", 1)[0],
                vid=vid,
                pid=pid,
                match_by="vid_pid" if vid is not None and pid is not None else "handle",
            )

    def _on_profile_combo_changed(self, idx: int) -> None:
        if idx < 0:
            return
        prof = self._profile_combo.itemData(idx)
        if isinstance(prof, Profile):
            self._apply_profile(prof)

    def _on_dpad_stick_toggled(self, checked: bool) -> None:
        self._active_profile.settings.dpad_as_left_stick = checked
        self._visualizer.set_dpad_as_stick(checked)
        if self._bridge is not None:
            self._bridge.set_dpad_as_left_stick(checked)

    def _on_blocker_option_changed(self) -> None:
        if self._running:
            self._sync_blocker()

    def _use_selected_device_row(self) -> None:
        row = self._dev_table.currentRow()
        if row < 0:
            return
        item = self._dev_table.item(row, 0)
        if item is None:
            return
        dev = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(dev, DeviceInfo):
            self._apply_detected_device(dev)
            self._tabs.setCurrentIndex(0)

    def _save_current_profile(self) -> None:
        target = self._active_profile.source_path
        if target is None:
            self._save_profile_as()
            return
        save_profile(self._active_profile, target)
        self._dirty_profile = False
        self._refresh_map_table()
        self._append_log(f"Saved profile to {target.name}")

    def _save_profile_as(self) -> None:
        DEFAULT_PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Save WandNova Profile",
            str(DEFAULT_PROFILES_DIR / f"custom_{self._active_mode}.json"),
            "JSON Profiles (*.json)",
        )
        if not path_str:
            return
        out = Path(path_str)
        if out.suffix.lower() != ".json":
            out = out.with_suffix(".json")
        self._active_profile.name = out.stem.replace("_", " ").title()
        save_profile(self._active_profile, out)
        self._dirty_profile = False
        self._reload_profiles(preferred_path=str(out))
        self._append_log(f"Saved profile as {out.name}")

    # ------------------------------------------------------------------ Shutdown

    def closeEvent(self, event: object) -> None:
        if (
            self._tray is not None
            and self._min_to_tray_cb.isChecked()
            and not self._really_quit
        ):
            event.ignore()  # type: ignore[attr-defined]
            self.hide()
            self._tray.showMessage(
                __app_name__,
                "WandNova is still running in the system tray.",
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
            return

        self._persist_settings()
        self._stop_controller()
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
        if self._tray is not None:
            self._tray.hide()
        super().closeEvent(event)  # type: ignore[arg-type]


def run_gui() -> int:
    """Launch the WandNova PySide6 desktop GUI."""
    app = QApplication.instance() or QApplication([])
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    window = MainWindow()
    window.show()
    return app.exec()

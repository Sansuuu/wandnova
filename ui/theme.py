"""Modern dark theme stylesheet (QSS) for the WandNova PySide6 desktop app."""

from __future__ import annotations

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #0F141C;
    color: #E6EDF3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QLabel, QCheckBox {
    background-color: transparent;
}

QFrame#Card {
    background-color: #161D27;
    border: 1px solid #263140;
    border-radius: 12px;
}

QFrame#HeaderBar {
    background-color: #131A24;
    border-bottom: 1px solid #263140;
}

QLabel#AppTitle {
    font-size: 20px;
    font-weight: 700;
    color: #F0F6FC;
    letter-spacing: 0.4px;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #8B9CB3;
}

QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 600;
    color: #A9B8CC;
    letter-spacing: 0.3px;
}

QLabel#BadgeOk {
    background-color: rgba(34, 197, 94, 0.16);
    color: #4ADE80;
    border: 1px solid rgba(34, 197, 94, 0.40);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeWarn {
    background-color: rgba(245, 158, 11, 0.16);
    color: #FBBF24;
    border: 1px solid rgba(245, 158, 11, 0.42);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeIdle {
    background-color: rgba(148, 163, 184, 0.14);
    color: #94A3B8;
    border: 1px solid rgba(148, 163, 184, 0.32);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#BadgeActive {
    background-color: rgba(56, 189, 248, 0.16);
    color: #38BDF8;
    border: 1px solid rgba(56, 189, 248, 0.45);
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
}

QPushButton {
    background-color: #1E2836;
    color: #E6EDF3;
    border: 1px solid #303E52;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #273447;
    border-color: #425570;
}

QPushButton:pressed {
    background-color: #1A2330;
}

QPushButton:disabled {
    background-color: #141A23;
    color: #56657A;
    border-color: #202936;
}

QPushButton#PrimaryStart {
    background-color: #16A34A;
    color: #FFFFFF;
    border: 1px solid #22C55E;
    padding: 8px 22px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#PrimaryStart:hover {
    background-color: #15803D;
}

QPushButton#PrimaryStop {
    background-color: #DC2626;
    color: #FFFFFF;
    border: 1px solid #EF4444;
    padding: 8px 22px;
    font-size: 13px;
    font-weight: 700;
}

QPushButton#PrimaryStop:hover {
    background-color: #B91C1C;
}

QPushButton#ModeBtn {
    background-color: #1B2431;
    border: 1px solid #2B3749;
    border-radius: 8px;
    padding: 8px 14px;
    color: #9FB0C7;
    font-weight: 600;
}

QPushButton#ModeBtn:hover {
    border-color: #465A76;
    color: #E6EDF3;
}

QPushButton#ModeBtn[mode="xbox360"]:checked {
    background-color: rgba(34, 197, 94, 0.20);
    border: 1px solid #22C55E;
    color: #4ADE80;
}

QPushButton#ModeBtn[mode="ds4"]:checked {
    background-color: rgba(59, 130, 246, 0.22);
    border: 1px solid #3B82F6;
    color: #60A5FA;
}

QPushButton#ModeBtn[mode="laptop"]:checked {
    background-color: rgba(6, 182, 212, 0.20);
    border: 1px solid #06B6D4;
    color: #22D3EE;
}

QPushButton#CaptureBtn {
    background-color: #0E7490;
    border: 1px solid #06B6D4;
    color: #ECFEFF;
}

QPushButton#CaptureBtn:hover {
    background-color: #0891B2;
}

QPushButton#CaptureBtn:checked {
    background-color: #B45309;
    border: 1px solid #F59E0B;
    color: #FFFBEB;
}

QPushButton#DangerBtn {
    background-color: #2A191C;
    border: 1px solid #5C2830;
    color: #F87171;
}

QPushButton#DangerBtn:hover {
    background-color: #3D1F25;
}

QComboBox, QLineEdit {
    background-color: #111821;
    color: #E6EDF3;
    border: 1px solid #2B3749;
    border-radius: 7px;
    padding: 6px 10px;
}

QComboBox:hover, QLineEdit:hover {
    border-color: #3D4F69;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #161D27;
    color: #E6EDF3;
    border: 1px solid #303E52;
    selection-background-color: #2563EB;
}

QCheckBox {
    spacing: 8px;
    color: #D7E1EC;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid #3B4C63;
    background-color: #111821;
}

QCheckBox::indicator:checked {
    background-color: #0EA5E9;
    border-color: #38BDF8;
}

QTabWidget::pane {
    border: none;
    background-color: #0F141C;
}

QTabBar::tab {
    background-color: #131A24;
    color: #8B9CB3;
    border: 1px solid transparent;
    border-bottom: 2px solid transparent;
    padding: 10px 18px;
    font-weight: 600;
}

QTabBar::tab:hover {
    color: #E6EDF3;
}

QTabBar::tab:selected {
    color: #38BDF8;
    border-bottom: 2px solid #38BDF8;
    background-color: #161D27;
}

QTableWidget {
    background-color: #121923;
    alternate-background-color: #151E29;
    gridline-color: #222D3C;
    border: 1px solid #263140;
    border-radius: 8px;
    color: #E6EDF3;
}

QHeaderView::section {
    background-color: #1A2330;
    color: #9FB0C7;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid #2A3749;
    font-weight: 600;
}

QTableWidget::item:selected {
    background-color: rgba(56, 189, 248, 0.22);
    color: #F0F6FC;
}

QPlainTextEdit#LogView {
    background-color: #0B0F16;
    border: 1px solid #263140;
    border-radius: 8px;
    color: #C7D5E5;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12px;
    padding: 8px;
}

QScrollBar:vertical {
    background: #0F141C;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #2C3A4E;
    min-height: 24px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #3F526D;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""

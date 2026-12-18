"""Thread-safe Qt signal bridge between WandNova core threads and PySide6 UI."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class EngineSignals(QObject):
    """Marshals background RawInputListener / KeyBlocker callbacks onto the UI thread."""

    event_received = Signal(object)  # InputEvent
    action_triggered = Signal(str, str, str, bool)  # (binding_key, key_name, action, pressed)
    unmapped_pressed = Signal(str, str)  # (binding_key, key_name)
    blocker_toggled = Signal(bool)  # enabled
    failsafe_triggered = Signal()  # Ctrl+Shift+Alt+R emergency stop
    device_changed = Signal(int, bool)  # (handle, arrived)
    engine_error = Signal(str)

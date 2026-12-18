"""Custom QPainter live visualizer for Xbox 360, DualShock 4, and Laptop modes."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

_ACTION_ALIASES = {
    "CROSS": "A",
    "CIRCLE": "B",
    "SQUARE": "X",
    "TRIANGLE": "Y",
    "L1": "LB",
    "R1": "RB",
    "L2": "LT",
    "R2": "RT",
    "L3": "LS",
    "R3": "RS",
    "SHARE": "BACK",
    "SELECT": "BACK",
    "VIEW": "BACK",
    "OPTIONS": "START",
    "MENU": "START",
    "PS": "GUIDE",
    "HOME": "GUIDE",
}


class GamepadVisualizer(QWidget):
    """Draws a live virtual controller whose buttons light up on press."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(420, 220)
        self.setMaximumHeight(280)
        self._mode: str = "xbox360"
        self._pressed: set[str] = set()
        self._dpad_as_stick: bool = False

    def set_mode(self, mode: str) -> None:
        self._mode = mode.lower()
        self.update()

    def set_dpad_as_stick(self, enabled: bool) -> None:
        self._dpad_as_stick = bool(enabled)
        self.update()

    def set_action_state(self, action: str, pressed: bool) -> None:
        upper = action.strip().upper()
        canon = _ACTION_ALIASES.get(upper, upper)
        if pressed:
            self._pressed.add(canon)
        else:
            self._pressed.discard(canon)
        self.update()

    def clear_pressed(self) -> None:
        self._pressed.clear()
        self.update()

    def _accent(self) -> QColor:
        if self._mode == "ds4":
            return QColor("#3B82F6")
        if self._mode == "laptop":
            return QColor("#06B6D4")
        return QColor("#22C55E")

    def _is_on(self, key: str) -> bool:
        return key in self._pressed

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        accent = self._accent()

        # Center drawing inside a logical 460x220 canvas.
        scale = min(w / 460.0, h / 220.0)
        painter.translate((w - 460.0 * scale) / 2.0, (h - 220.0 * scale) / 2.0)
        painter.scale(scale, scale)

        if self._mode == "laptop":
            self._paint_laptop(painter, accent)
        else:
            self._paint_gamepad(painter, accent)

    def _paint_gamepad(self, p: QPainter, accent: QColor) -> None:
        is_ds4 = self._mode == "ds4"

        # Triggers (LT/RT or L2/R2)
        self._draw_pill(p, QRectF(72, 10, 74, 22), "L2" if is_ds4 else "LT", self._is_on("LT"), accent)
        self._draw_pill(p, QRectF(314, 10, 74, 22), "R2" if is_ds4 else "RT", self._is_on("RT"), accent)

        # Bumpers (LB/RB or L1/R1)
        self._draw_pill(p, QRectF(62, 36, 94, 20), "L1" if is_ds4 else "LB", self._is_on("LB"), accent)
        self._draw_pill(p, QRectF(304, 36, 94, 20), "R1" if is_ds4 else "RB", self._is_on("RB"), accent)

        # Controller body silhouette
        body = QPainterPath()
        body.addRoundedRect(QRectF(45, 56, 370, 140), 58, 58)
        p.setPen(QPen(QColor("#2F3D52"), 2))
        p.setBrush(QBrush(QColor("#1B2431")))
        p.drawPath(body)

        # Subtle top glow strip
        p.setPen(QPen(accent if self._pressed else QColor("#29374A"), 2))
        p.drawLine(QPointF(160, 58), QPointF(300, 58))

        # Center buttons (BACK / GUIDE / START)
        self._draw_pill(
            p, QRectF(164, 92, 42, 18), "SH" if is_ds4 else "BK", self._is_on("BACK"), accent, 8
        )
        self._draw_circle(
            p,
            QPointF(230, 101),
            16,
            "PS" if is_ds4 else "X",
            self._is_on("GUIDE"),
            accent,
            QColor("#243144"),
            font_size=9,
        )
        self._draw_pill(
            p, QRectF(254, 92, 42, 18), "OP" if is_ds4 else "ST", self._is_on("START"), accent, 8
        )

        # Touchpad badge for DS4
        if is_ds4:
            self._draw_pill(
                p, QRectF(192, 65, 76, 18), "TOUCH", self._is_on("TOUCHPAD"), accent, 7
            )

        # Left D-Pad
        cx, cy = 118.0, 126.0
        self._draw_dpad_arm(p, QRectF(cx - 12, cy - 36, 24, 24), "▲", self._is_on("DPAD_UP"), accent)
        self._draw_dpad_arm(p, QRectF(cx - 12, cy + 12, 24, 24), "▼", self._is_on("DPAD_DOWN"), accent)
        self._draw_dpad_arm(p, QRectF(cx - 36, cy - 12, 24, 24), "◀", self._is_on("DPAD_LEFT"), accent)
        self._draw_dpad_arm(p, QRectF(cx + 12, cy - 12, 24, 24), "▶", self._is_on("DPAD_RIGHT"), accent)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#141B25"))
        p.drawRect(QRectF(cx - 12, cy - 12, 24, 24))

        # Left & Right Sticks (show tilt when D-Pad-as-Stick or stick actions fire)
        lx, ly = self._stick_offset("L")
        rx, ry = self._stick_offset("R")
        self._draw_stick(p, QPointF(182, 158), "L3" if is_ds4 else "LS", lx, ly, self._is_on("LS"), accent)
        self._draw_stick(p, QPointF(278, 158), "R3" if is_ds4 else "RS", rx, ry, self._is_on("RS"), accent)

        # Face Buttons (Xbox A/B/X/Y or DS4 ×/○/□/△)
        fcx, fcy = 342.0, 126.0
        if is_ds4:
            self._draw_circle(p, QPointF(fcx, fcy - 26), 15, "△", self._is_on("Y"), QColor("#22C55E"), QColor("#243144"))
            self._draw_circle(p, QPointF(fcx + 26, fcy), 15, "○", self._is_on("B"), QColor("#EF4444"), QColor("#243144"))
            self._draw_circle(p, QPointF(fcx, fcy + 26), 15, "×", self._is_on("A"), QColor("#3B82F6"), QColor("#243144"))
            self._draw_circle(p, QPointF(fcx - 26, fcy), 15, "□", self._is_on("X"), QColor("#EC4899"), QColor("#243144"))
        else:
            self._draw_circle(p, QPointF(fcx, fcy - 26), 15, "Y", self._is_on("Y"), QColor("#EAB308"), QColor("#243144"))
            self._draw_circle(p, QPointF(fcx + 26, fcy), 15, "B", self._is_on("B"), QColor("#EF4444"), QColor("#243144"))
            self._draw_circle(p, QPointF(fcx, fcy + 26), 15, "A", self._is_on("A"), QColor("#22C55E"), QColor("#243144"))
            self._draw_circle(p, QPointF(fcx - 26, fcy), 15, "X", self._is_on("X"), QColor("#3B82F6"), QColor("#243144"))

        # Mode label footer
        p.setPen(QColor("#6E819B"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        label = "DUALSHOCK 4 (PLAYSTATION)" if is_ds4 else "XBOX 360 (XINPUT)"
        if self._dpad_as_stick:
            label += "  •  D-PAD → LEFT STICK"
        p.drawText(QRectF(0, 198, 460, 20), Qt.AlignmentFlag.AlignCenter, label)

    def _paint_laptop(self, p: QPainter, accent: QColor) -> None:
        # Mouse illustration on left
        mouse_rect = QRectF(85, 34, 110, 148)
        p.setPen(QPen(QColor("#2F3D52"), 2))
        p.setBrush(QColor("#1B2431"))
        p.drawRoundedRect(mouse_rect, 46, 46)
        self._draw_pill(p, QRectF(96, 48, 41, 48), "L", self._is_on("MOUSE_LEFT"), accent, 10)
        self._draw_pill(p, QRectF(143, 48, 41, 48), "R", self._is_on("MOUSE_RIGHT"), accent, 10)
        self._draw_pill(p, QRectF(131, 62, 18, 28), "M", self._is_on("MOUSE_MIDDLE"), accent, 8)
        self._draw_pill(p, QRectF(104, 114, 72, 20), "SCR ↑", self._is_on("SCROLL_UP"), accent, 8)
        self._draw_pill(p, QRectF(104, 140, 72, 20), "SCR ↓", self._is_on("SCROLL_DOWN"), accent, 8)

        # Cursor D-pad on center-right
        cx, cy = 278.0, 96.0
        self._draw_dpad_arm(p, QRectF(cx - 14, cy - 42, 28, 26), "↑", self._is_on("MOUSE_UP"), accent)
        self._draw_dpad_arm(p, QRectF(cx - 14, cy + 16, 28, 26), "↓", self._is_on("MOUSE_DOWN"), accent)
        self._draw_dpad_arm(p, QRectF(cx - 44, cy - 13, 28, 26), "←", self._is_on("MOUSE_LEFT_MOVE"), accent)
        self._draw_dpad_arm(p, QRectF(cx + 16, cy - 13, 28, 26), "→", self._is_on("MOUSE_RIGHT_MOVE"), accent)

        # Media strip
        self._draw_pill(p, QRectF(348, 48, 74, 24), "VOL +", self._is_on("VOLUME_UP"), accent, 9)
        self._draw_pill(p, QRectF(348, 78, 74, 24), "VOL -", self._is_on("VOLUME_DOWN"), accent, 9)
        self._draw_pill(p, QRectF(348, 108, 74, 24), "MUTE", self._is_on("VOLUME_MUTE"), accent, 9)
        self._draw_pill(p, QRectF(348, 138, 74, 24), "PLAY/❚❚", self._is_on("MEDIA_PLAY_PAUSE"), accent, 8)

        p.setPen(QColor("#6E819B"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        p.drawText(QRectF(0, 198, 460, 20), Qt.AlignmentFlag.AlignCenter, "LAPTOP MOUSE & MEDIA MODE")

    def _stick_offset(self, stick: str) -> tuple[float, float]:
        dx = (1.0 if self._is_on(f"{stick}STICK_RIGHT") else 0.0) - (
            1.0 if self._is_on(f"{stick}STICK_LEFT") else 0.0
        )
        dy = (1.0 if self._is_on(f"{stick}STICK_DOWN") else 0.0) - (
            1.0 if self._is_on(f"{stick}STICK_UP") else 0.0
        )
        if stick == "L" and self._dpad_as_stick:
            dx += (1.0 if self._is_on("DPAD_RIGHT") else 0.0) - (
                1.0 if self._is_on("DPAD_LEFT") else 0.0
            )
            dy += (1.0 if self._is_on("DPAD_DOWN") else 0.0) - (
                1.0 if self._is_on("DPAD_UP") else 0.0
            )
        dx = max(-1.0, min(1.0, dx))
        dy = max(-1.0, min(1.0, dy))
        return dx * 8.0, dy * 8.0

    def _draw_stick(
        self,
        p: QPainter,
        center: QPointF,
        label: str,
        dx: float,
        dy: float,
        active: bool,
        accent: QColor,
    ) -> None:
        p.setPen(QPen(QColor("#36465C"), 2))
        p.setBrush(QColor("#111821"))
        p.drawEllipse(center, 22, 22)

        knob = QPointF(center.x() + dx, center.y() + dy)
        moved = abs(dx) > 0.1 or abs(dy) > 0.1
        p.setPen(QPen(accent if (active or moved) else QColor("#41546D"), 2))
        p.setBrush(accent if active else QColor("#243144"))
        p.drawEllipse(knob, 13, 13)

        p.setPen(QColor("#FFFFFF") if active else QColor("#9FB0C7"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(knob.x() - 14, knob.y() - 10, 28, 20), Qt.AlignmentFlag.AlignCenter, label)

    def _draw_pill(
        self,
        p: QPainter,
        rect: QRectF,
        label: str,
        active: bool,
        accent: QColor,
        font_size: int = 9,
    ) -> None:
        p.setPen(QPen(accent if active else QColor("#36465C"), 1.6))
        p.setBrush(accent if active else QColor("#243144"))
        p.drawRoundedRect(rect, 7, 7)
        p.setPen(QColor("#0B0F16") if active else QColor("#C6D3E3"))
        p.setFont(QFont("Segoe UI", font_size, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

    def _draw_dpad_arm(
        self,
        p: QPainter,
        rect: QRectF,
        glyph: str,
        active: bool,
        accent: QColor,
    ) -> None:
        p.setPen(QPen(accent if active else QColor("#344459"), 1.5))
        p.setBrush(accent if active else QColor("#141B25"))
        p.drawRoundedRect(rect, 5, 5)
        p.setPen(QColor("#0B0F16") if active else QColor("#8FA2BC"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, glyph)

    def _draw_circle(
        self,
        p: QPainter,
        center: QPointF,
        radius: float,
        label: str,
        active: bool,
        active_color: QColor,
        idle_color: QColor,
        font_size: int = 11,
    ) -> None:
        p.setPen(QPen(active_color if active else active_color.darker(155), 2))
        p.setBrush(active_color if active else idle_color)
        p.drawEllipse(center, radius, radius)
        p.setPen(QColor("#FFFFFF") if active else QColor("#DCE6F2"))
        p.setFont(QFont("Segoe UI", font_size, QFont.Weight.Bold))
        p.drawText(
            QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2),
            Qt.AlignmentFlag.AlignCenter,
            label,
        )

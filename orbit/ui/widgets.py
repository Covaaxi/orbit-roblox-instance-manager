"""Custom-painted building blocks: toggle, countdown ring, pills, toasts, logo…"""
from __future__ import annotations

import math

from PySide6.QtCore import (Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt,
                            QTimer, Signal)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QFont, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QRadialGradient, QIcon)
from PySide6.QtWidgets import (QAbstractButton, QFrame, QGraphicsDropShadowEffect,
                               QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from .theme import C, I, LEVEL_COLORS, display_font, icon_font, qc


# --------------------------------------------------------------------------- primitives
def label(text: str = "", obj: str | None = None, wrap: bool = False) -> QLabel:
    l = QLabel(text)
    if obj:
        l.setObjectName(obj)
    l.setWordWrap(wrap)
    return l


def icon_label(glyph: str, size: int = 14, color: str | None = None) -> QLabel:
    l = QLabel(glyph)
    l.setObjectName("Icon")
    f = QFont(icon_font())
    f.setPixelSize(size)
    l.setFont(f)
    if color:
        l.setStyleSheet(f"color: {color};")
    return l


def button(text: str, variant: str | None = None, glyph: str | None = None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if variant:
        b.setProperty("variant", variant)
    if glyph:
        b.setIcon(glyph_icon(glyph, C["text"] if variant != "primary" else "#ffffff",
                             C["danger"] if variant == "danger" else None))
        b.setIconSize(QSize(14, 14))
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)  # a stray Space/Enter must never fire an action
    if tip:
        b.setToolTip(tip)
    return b


def glyph_icon(glyph: str, color: str, override: str | None = None, px: int = 32) -> QIcon:
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    f = QFont(icon_font())
    f.setPixelSize(int(px * 0.8))
    p.setFont(f)
    p.setPen(QColor(override or color))
    p.drawText(pm.rect(), Qt.AlignCenter, glyph)
    p.end()
    return QIcon(pm)


class IconButton(QPushButton):
    def __init__(self, glyph: str, tip: str = "", size: int = 32, checkable: bool = False,
                 danger: bool = False):
        super().__init__(glyph)
        self.setObjectName("IconButton")
        self.setFixedSize(size, size)
        self.setToolTip(tip)
        self.setCheckable(checkable)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        if danger:
            self.setProperty("variant", "danger")


class Card(QFrame):
    def __init__(self, obj: str = "Card", padding: int = 18, spacing: int = 12, shadow: bool = False):
        super().__init__()
        self.setObjectName(obj)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(padding, padding, padding, padding)
        self.lay.setSpacing(spacing)
        if shadow:
            eff = QGraphicsDropShadowEffect(self)
            eff.setBlurRadius(40)
            eff.setOffset(0, 10)
            eff.setColor(QColor(0, 0, 0, 110))
            self.setGraphicsEffect(eff)


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {C['border']};")
    return f


# --------------------------------------------------------------------------- toggle switch
class Toggle(QAbstractButton):
    def __init__(self, checked: bool = False, width: int = 44, height: int = 24):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(width, height)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on: bool):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setCheckedSilently(self, on: bool):
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._pos = 1.0 if on else 0.0
        self.update()

    def get_knob(self) -> float:
        return self._pos

    def set_knob(self, v: float):
        self._pos = v
        self.update()

    knob = Property(float, get_knob, set_knob)

    def sizeHint(self):
        return self.size()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        off, on = qc("surface3"), qc("accent")
        t = self._pos
        bg = QColor(int(off.red() + (on.red() - off.red()) * t),
                    int(off.green() + (on.green() - off.green()) * t),
                    int(off.blue() + (on.blue() - off.blue()) * t))
        p.setPen(QPen(qc("border_hi") if t < 0.5 else bg, 1))
        p.setBrush(bg)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.left() + 3 + (r.width() - d - 6) * t
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))


# --------------------------------------------------------------------------- state pill
class Pill(QLabel):
    def __init__(self, text: str = "", color: str = C["muted"]):
        super().__init__()
        self.set(text, color)

    def set(self, text: str, color: str):
        c = QColor(color)
        self.setText(f"●  {text}")
        self.setStyleSheet(
            f"background: rgba({c.red()},{c.green()},{c.blue()},0.13); color: {color};"
            f"border: 1px solid rgba({c.red()},{c.green()},{c.blue()},0.30);"
            "border-radius: 11px; padding: 2px 10px; font-size: 11px; font-weight: 600;")


# --------------------------------------------------------------------------- avatar
class Avatar(QWidget):
    def __init__(self, text: str, color: str, size: int = 40):
        super().__init__()
        self.text, self.color = text, color
        self.setFixedSize(size, size)

    def set(self, text: str, color: str):
        self.text, self.color = text, color
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        base = QColor(self.color)
        g.setColorAt(0, base.lighter(125))
        g.setColorAt(1, base.darker(135))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, 12, 12)
        f = QFont(display_font())
        f.setPixelSize(int(self.height() * 0.42))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, self.text)


# --------------------------------------------------------------------------- logo
def paint_logo(p: QPainter, r: QRectF):
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, qc("accent"))
    g.setColorAt(1, qc("accent2"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(r, r.width() * 0.28, r.width() * 0.28)
    cx, cy = r.center().x(), r.center().y()
    s = r.width()
    p.setPen(QPen(QColor(255, 255, 255, 230), max(1.5, s * 0.07)))
    p.setBrush(Qt.NoBrush)
    p.save()
    p.translate(cx, cy)
    p.rotate(-28)
    p.drawEllipse(QRectF(-s * 0.36, -s * 0.16, s * 0.72, s * 0.32))
    p.restore()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawEllipse(QPointF(cx, cy), s * 0.13, s * 0.13)
    p.drawEllipse(QPointF(cx + s * 0.29, cy - s * 0.18), s * 0.055, s * 0.055)


class Logo(QWidget):
    def __init__(self, size: int = 34):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        paint_logo(p, QRectF(self.rect()).adjusted(1, 1, -1, -1))


def logo_icon(px: int = 64) -> QIcon:
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint_logo(p, QRectF(2, 2, px - 4, px - 4))
    p.end()
    return QIcon(pm)


# --------------------------------------------------------------------------- countdown ring
class CountdownRing(QWidget):
    def __init__(self, size: int = 220):
        super().__init__()
        self.setFixedSize(size, size)
        self.progress = 0.0      # 0..1 elapsed fraction
        self.main_text = "--:--"
        self.sub_text = "paused"
        self.active = False
        self.busy = False
        self._spin = 0
        self._t = QTimer(self)
        self._t.timeout.connect(self._tick)
        self._t.start(30)

    def _tick(self):
        if self.busy or self.active:
            self._spin = (self._spin + 3) % 360
            self.update()

    def set_state(self, progress: float, main: str, sub: str, active: bool, busy: bool = False):
        self.progress, self.main_text, self.sub_text = progress, main, sub
        self.active, self.busy = active, busy
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        thick = 12
        r = QRectF(thick, thick, w - 2 * thick, w - 2 * thick)

        # glow
        if self.active:
            glow = QRadialGradient(r.center(), w / 2)
            glow.setColorAt(0.55, qc("accent", 0))
            glow.setColorAt(0.75, qc("accent", 38))
            glow.setColorAt(1.0, qc("accent", 0))
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QRectF(self.rect()))

        # track
        p.setPen(QPen(qc("surface3"), thick, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(r)

        # ticks
        p.save()
        p.translate(r.center())
        for k in range(60):
            p.setPen(QPen(qc("border_hi") if k % 5 else qc("muted"), 1.4))
            a = math.radians(k * 6)
            r1 = w / 2 - thick - 12
            r2 = r1 - (8 if k % 5 == 0 else 4)
            p.drawLine(QPointF(math.sin(a) * r1, -math.cos(a) * r1), QPointF(math.sin(a) * r2, -math.cos(a) * r2))
        p.restore()

        # progress arc (remaining time)
        remaining = 1.0 - max(0.0, min(1.0, self.progress))
        if self.busy:
            grad = QConicalGradient(r.center(), -self._spin)
            grad.setColorAt(0, qc("accent2"))
            grad.setColorAt(0.5, qc("accent", 40))
            grad.setColorAt(1, qc("accent2"))
            p.setPen(QPen(QBrush(grad), thick, Qt.SolidLine, Qt.RoundCap))
            p.drawEllipse(r)
        elif remaining > 0 and self.active:
            grad = QConicalGradient(r.center(), 90)
            grad.setColorAt(0.0, qc("accent2"))
            grad.setColorAt(1.0 - remaining, qc("accent"))
            grad.setColorAt(1.0, qc("accent2"))
            p.setPen(QPen(QBrush(grad), thick, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r, 90 * 16, int(remaining * 360 * 16))
            # head dot
            ang = math.radians(90 + remaining * 360)
            hx = r.center().x() + math.cos(ang) * r.width() / 2
            hy = r.center().y() - math.sin(ang) * r.height() / 2
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("white"))
            p.drawEllipse(QPointF(hx, hy), thick * 0.32, thick * 0.32)

        # text
        f = QFont(display_font())
        f.setPixelSize(int(w * 0.19))
        f.setBold(True)
        p.setFont(f)
        p.setPen(qc("text") if self.active or self.busy else qc("muted"))
        p.drawText(QRectF(0, w * 0.30, w, w * 0.28), Qt.AlignCenter, self.main_text)
        f2 = QFont(display_font())
        f2.setPixelSize(int(w * 0.058))
        f2.setBold(True)
        f2.setLetterSpacing(QFont.AbsoluteSpacing, 1.2)
        p.setFont(f2)
        p.setPen(qc("accent2") if self.busy else qc("muted"))
        p.drawText(QRectF(0, w * 0.58, w, w * 0.1), Qt.AlignCenter, self.sub_text.upper())


# --------------------------------------------------------------------------- radar (empty state)
class Radar(QWidget):
    def __init__(self, size: int = 140):
        super().__init__()
        self.setFixedSize(size, size)
        self._a = 0
        t = QTimer(self)
        t.timeout.connect(self._tick)
        t.start(30)

    def _tick(self):
        if self.isVisible():
            self._a = (self._a + 2) % 360
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        R = self.width() / 2 - 2
        for k in (1.0, 0.68, 0.36):
            p.setPen(QPen(qc("border_hi"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, R * k, R * k)
        g = QConicalGradient(c, -self._a)
        g.setColorAt(0.0, qc("accent", 150))
        g.setColorAt(0.18, qc("accent", 0))
        g.setColorAt(1.0, qc("accent", 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(c, R, R)
        paint_logo(p, QRectF(c.x() - 18, c.y() - 18, 36, 36))


# --------------------------------------------------------------------------- stat card
class StatCard(QFrame):
    def __init__(self, glyph: str, title: str, color: str):
        super().__init__()
        self.setObjectName("Card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(14)
        badge = QLabel(glyph)
        badge.setObjectName("Icon")
        badge.setAlignment(Qt.AlignCenter)
        badge.setFixedSize(42, 42)
        c = QColor(color)
        f = QFont(icon_font())
        f.setPixelSize(18)
        badge.setFont(f)
        badge.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},0.14); color: {color};"
                            "border-radius: 12px;")
        lay.addWidget(badge)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = label(title.upper(), "MetricLabel")
        self.value = label("0", "BigNumber")
        self.sub = label("", "SectionHint")
        col.addWidget(self.title)
        col.addWidget(self.value)
        col.addWidget(self.sub)
        lay.addLayout(col, 1)

    def set(self, value: str, sub: str = ""):
        self.value.setText(value)
        self.sub.setText(sub)


# --------------------------------------------------------------------------- toast
class Toast(QFrame):
    def __init__(self, parent: QWidget, text: str, level: str = "info"):
        super().__init__(parent)
        color = LEVEL_COLORS.get(level, C["info"])
        self.setStyleSheet(f"""QFrame {{ background: {C['surface3']}; border: 1px solid {C['border_hi']};
                               border-left: 3px solid {color}; border-radius: 10px; }}
                               QLabel {{ background: transparent; border: none; }}""")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 16, 10)
        lay.setSpacing(10)
        glyph = {"success": I["check"], "warn": I["warn"], "error": I["warn"]}.get(level, I["info"])
        lay.addWidget(icon_label(glyph, 14, color))
        t = QLabel(text)
        t.setStyleSheet(f"color: {C['text']}; font-size: 12px;")
        lay.addWidget(t)
        self.adjustSize()
        eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(eff)
        self._fade = QPropertyAnimation(eff, b"opacity", self)
        self._fade.setDuration(220)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()
        QTimer.singleShot(3200, self._out)

    def _out(self):
        self._fade.setDirection(QPropertyAnimation.Backward)
        self._fade.finished.connect(self.deleteLater)
        self._fade.start()


class ToastHost:
    def __init__(self, parent: QWidget):
        self.parent = parent
        self.toasts: list[Toast] = []

    def show(self, text: str, level: str = "info"):
        t = Toast(self.parent, text, level)
        t.destroyed.connect(lambda *_: self._drop(t))
        self.toasts.append(t)
        t.show()
        t.raise_()
        self.layout()

    def _drop(self, t):
        if t in self.toasts:
            self.toasts.remove(t)
        self.layout()

    def layout(self):
        try:
            y = self.parent.height() - 22
        except RuntimeError:  # window already destroyed during shutdown
            return
        for t in reversed(self.toasts[-4:]):
            try:
                t.adjustSize()
                y -= t.height()
                t.move(self.parent.width() - t.width() - 22, y)
                y -= 8
            except RuntimeError:
                pass


class FlowGrid(QWidget):
    """Responsive grid that re-flows its children into as many columns as fit."""

    def __init__(self, min_col_width: int = 340, spacing: int = 14):
        super().__init__()
        from PySide6.QtWidgets import QGridLayout
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(spacing)
        self.min_col = min_col_width
        self.items: list[QWidget] = []
        self._cols = 0
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)

    def set_items(self, items: list[QWidget]):
        new = set(items)
        for w in self.items:
            self.grid.removeWidget(w)
            if w not in new:
                w.hide()  # filtered out — don't leave it floating in a gap
        self.items = items
        self._cols = 0
        self._reflow()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reflow()

    def _reflow(self):
        cols = max(1, self.width() // self.min_col)
        if cols == self._cols and all(self.grid.indexOf(w) >= 0 for w in self.items):
            return
        self._cols = cols
        for w in self.items:
            self.grid.removeWidget(w)
        for c in range(8):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        for k, w in enumerate(self.items):
            self.grid.addWidget(w, k // cols, k % cols)
            w.show()


# --------------------------------------------------------------------------- hotkey capture
_QT_NAMED = None


def _qt_key_token(key) -> str | None:
    """Qt key code -> a spec token ('H', '5', 'F7', 'Space'), or None."""
    global _QT_NAMED
    if Qt.Key_A <= key <= Qt.Key_Z:
        return chr(ord("A") + (key - Qt.Key_A))
    if Qt.Key_0 <= key <= Qt.Key_9:
        return chr(ord("0") + (key - Qt.Key_0))
    if Qt.Key_F1 <= key <= Qt.Key_F24:
        return f"F{1 + key - Qt.Key_F1}"
    if _QT_NAMED is None:
        _QT_NAMED = {
            Qt.Key_Space: "Space", Qt.Key_Return: "Enter", Qt.Key_Enter: "Enter",
            Qt.Key_Tab: "Tab", Qt.Key_Insert: "Insert", Qt.Key_Delete: "Delete",
            Qt.Key_Home: "Home", Qt.Key_End: "End", Qt.Key_PageUp: "PageUp",
            Qt.Key_PageDown: "PageDown", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
            Qt.Key_Left: "Left", Qt.Key_Right: "Right",
        }
    return _QT_NAMED.get(key)


class HotkeyEdit(QPushButton):
    """Click, then press a combination to rebind a global hotkey.

    Needs at least one modifier (Ctrl / Alt / Shift / Win) and supports letters,
    digits and the Function keys F1–F24.
    """
    changed = Signal(str)  # new spec, e.g. "Ctrl+Alt+F5"

    _BASE = (f"QPushButton#HotkeyEdit {{ background: {C['surface2']}; "
             f"border: 1px solid {C['border_hi']}; border-radius: 6px; padding: 4px 12px; "
             f"font-family: Consolas; font-size: 12px; color: {C['text2']}; }}"
             f"QPushButton#HotkeyEdit:hover {{ border-color: {C['accent']}; color: {C['text']}; }}")
    _CAPTURING = (f"QPushButton#HotkeyEdit {{ background: rgba(124,92,255,0.18); "
                  f"border: 1px solid {C['accent']}; border-radius: 6px; padding: 4px 12px; "
                  f"font-family: Consolas; font-size: 12px; color: {C['text']}; }}")

    def __init__(self, spec: str, display: str):
        super().__init__(display)
        self.setObjectName("HotkeyEdit")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setStyleSheet(self._BASE)
        self._spec = spec
        self._display = display
        self._capturing = False
        self.clicked.connect(self._start)

    def set_display(self, spec: str, display: str):
        self._spec, self._display = spec, display
        self.setText(display)

    def _start(self):
        if self._capturing:
            return
        self._capturing = True
        self.setText("Press a shortcut…  (Esc)")
        self.setStyleSheet(self._CAPTURING)
        self.grabKeyboard()

    def _stop(self):
        self._capturing = False
        self.releaseKeyboard()
        self.setStyleSheet(self._BASE)
        self.setText(self._display)

    def keyPressEvent(self, e):
        if not self._capturing:
            return super().keyPressEvent(e)
        key = e.key()
        if key in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift, Qt.Key_Meta, Qt.Key_AltGr):
            return  # a bare modifier — wait for the real key
        if key == Qt.Key_Escape:
            self._stop()
            return
        token = _qt_key_token(key)
        mods = e.modifiers()
        parts = []
        if mods & Qt.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.AltModifier:
            parts.append("Alt")
        if mods & Qt.ShiftModifier:
            parts.append("Shift")
        if mods & Qt.MetaModifier:
            parts.append("Win")
        if token and parts:
            spec = "+".join(parts + [token])
            self._stop()
            self.changed.emit(spec)
        else:
            # invalid (e.g. no modifier) — flash back without changing anything
            self._stop()

    def focusOutEvent(self, e):
        if self._capturing:
            self._stop()
        super().focusOutEvent(e)

"""Design tokens and the global Qt style sheet.

The tokens mirror the Figma style guide in design/orbit-design-tokens.json so
the design file and the app stay in sync.
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QFontDatabase

C = {
    "bg": "#0A0C11",
    "sidebar": "#0E1117",
    "surface": "#141821",
    "surface2": "#1A1F2B",
    "surface3": "#212736",
    "border": "#262D3C",
    "border_hi": "#343D52",
    "text": "#E9ECF4",
    "text2": "#B4BCCD",
    "muted": "#7D869A",
    "accent": "#7C5CFF",
    "accent_hi": "#9479FF",
    "accent2": "#22D3EE",
    "success": "#34D399",
    "warn": "#FBBF24",
    "danger": "#F87171",
    "info": "#60A5FA",
}

RADIUS = {"sm": 8, "md": 12, "lg": 16, "xl": 20}
LEVEL_COLORS = {"info": C["info"], "success": C["success"], "warn": C["warn"], "error": C["danger"]}
STATE_COLORS = {
    "Visible": C["success"], "Maximized": C["accent2"], "Minimized": C["warn"],
    "Hidden": C["muted"], "1×1": C["accent"], "Disconnected": C["danger"],
}
AVATAR_COLORS = ["#7C5CFF", "#22D3EE", "#F472B6", "#34D399", "#FBBF24", "#60A5FA", "#FB7185", "#A78BFA"]

# Snapshot of the stock palette so the UI color editor can reset. Colors the
# editor exposes (label, key) — a curated subset that drives most of the look.
DEFAULTS = dict(C)
EDITABLE_COLORS = [
    ("Accent", "accent"), ("Accent (hover)", "accent_hi"), ("Accent 2", "accent2"),
    ("Background", "bg"), ("Sidebar", "sidebar"), ("Surface", "surface"),
    ("Text", "text"), ("Muted text", "muted"),
    ("Success", "success"), ("Warning", "warn"), ("Danger", "danger"), ("Info", "info"),
]


def _recompute_derived() -> None:
    LEVEL_COLORS.update({"info": C["info"], "success": C["success"], "warn": C["warn"], "error": C["danger"]})
    STATE_COLORS.update({"Visible": C["success"], "Maximized": C["accent2"], "Minimized": C["warn"],
                         "Hidden": C["muted"], "1×1": C["accent"], "Disconnected": C["danger"]})


def apply_overrides(overrides: dict) -> None:
    """Merge saved custom colors into the live palette (mutates C in place so every
    `C[...]` reader sees them). Call before building the UI for a full apply."""
    for k, v in (overrides or {}).items():
        if k in C and isinstance(v, str) and v.strip():
            C[k] = v.strip()
    _recompute_derived()


def reset_colors() -> None:
    C.update(DEFAULTS)
    _recompute_derived()


_COMPACT = False


def set_compact(on: bool) -> None:
    """Denser UI: smaller base font + control heights. Read by stylesheet() at build
    time, so call before app.setStyleSheet(stylesheet()). Applies on restart."""
    global _COMPACT
    _COMPACT = bool(on)


def qc(name: str, alpha: int | None = None) -> QColor:
    c = QColor(C.get(name, name))
    if alpha is not None:
        c.setAlpha(alpha)
    return c


_ICON_FONT: str | None = None


def icon_font() -> str:
    global _ICON_FONT
    if _ICON_FONT is None:
        fams = set(QFontDatabase.families())
        _ICON_FONT = "Segoe Fluent Icons" if "Segoe Fluent Icons" in fams else "Segoe MDL2 Assets"
    return _ICON_FONT


def ui_font() -> str:
    fams = set(QFontDatabase.families())
    for f in ("Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", "Inter"):
        if f in fams:
            return f
    return "Sans Serif"


def display_font() -> str:
    fams = set(QFontDatabase.families())
    for f in ("Segoe UI Variable Display", "Segoe UI Variable", "Segoe UI"):
        if f in fams:
            return f
    return ui_font()


# Segoe Fluent Icons code points
I = {
    "home": "", "game": "", "timer": "", "speed": "",
    "history": "", "settings": "", "eye": "", "hide": "",
    "min": "", "max": "", "restore": "", "focus": "",
    "play": "", "pause": "", "refresh": "", "close": "",
    "undo": "", "tiles": "", "touch": "", "keyboard": "",
    "bolt": "", "more": "", "warn": "", "info": "",
    "check": "", "power": "", "pixel": "", "cascade": "",
    "resize": "", "memory": "", "cpu": "", "clock": "",
    "user": "", "save": "", "delete": "", "copy": "",
    "layers": "", "monitor": "", "leaf": "", "lock": "",
    "add": "", "people": "", "globe": "", "link": "",
    "key": "", "launch": "", "upload": "", "download": "",
    "edit": "", "tag": "", "shuffle": "", "shield": "",
    "signout": "", "person_add": "", "cookie": "", "search": "",
    "dice": "", "cake": "", "wand": "",
    "pin": "", "unpin": "", "drag": "", "up": "",
}


def stylesheet() -> str:
    f = ui_font()
    fs = 12 if _COMPACT else 13
    mh = 30 if _COMPACT else 34
    return f"""
* {{ font-family: '{f}'; color: {C['text']}; font-size: {fs}px; }}
QMainWindow, #Root {{ background: {C['bg']}; }}
#StickyHeader {{ background: {C['bg']}; border-bottom: 1px solid {C['border']}; }}
QToolTip {{ background: {C['surface3']}; color: {C['text']}; border: 1px solid {C['border_hi']};
           padding: 6px 8px; border-radius: 6px; }}

#Sidebar {{ background: {C['sidebar']}; border-right: 1px solid {C['border']}; }}
#NavButton {{ background: transparent; border: none; border-radius: 10px; text-align: left;
             padding: 0 12px; color: {C['text2']}; font-size: 13px; font-weight: 500; }}
#NavButton:hover {{ background: {C['surface']}; color: {C['text']}; }}
#NavButton:checked {{ background: {C['surface2']}; color: {C['text']}; }}

#PageTitle {{ font-family: '{display_font()}'; font-size: 26px; font-weight: 700; }}
#PageSubtitle {{ color: {C['muted']}; font-size: 13px; }}
#SectionTitle {{ font-size: 14px; font-weight: 600; }}
#SectionHint, #Muted {{ color: {C['muted']}; font-size: 12px; }}
#CardTitle {{ font-size: 15px; font-weight: 600; }}
#Metric {{ font-size: 12px; color: {C['text2']}; }}
#MetricLabel {{ font-size: 10px; color: {C['muted']}; font-weight: 600; letter-spacing: 0.6px; }}
#BigNumber {{ font-family: '{display_font()}'; font-size: 26px; font-weight: 700; }}

#Card {{ background: {C['surface']}; border: 1px solid {C['border']}; border-radius: {RADIUS['lg']}px; }}
#InstanceCard {{ background: {C['surface']}; border: 1px solid {C['border']}; border-radius: {RADIUS['lg']}px; }}
#InstanceCard:hover {{ border: 1px solid {C['border_hi']}; }}
#InstanceCard[drop="true"] {{ border: 1px solid {C['accent']}; background: {C['surface2']}; }}
#Inset {{ background: {C['surface2']}; border-radius: {RADIUS['md']}px; }}

QPushButton {{ background: {C['surface2']}; border: 1px solid {C['border']}; border-radius: 9px;
              padding: 0 14px; min-height: {mh}px; font-weight: 500; }}
QPushButton:hover {{ background: {C['surface3']}; border-color: {C['border_hi']}; }}
QPushButton:pressed {{ background: {C['border']}; }}
QPushButton:disabled {{ color: {C['muted']}; }}
QPushButton[variant="primary"] {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
              stop:0 {C['accent']}, stop:1 #5B7CFF); border: none; color: white; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
              stop:0 {C['accent_hi']}, stop:1 #6F8CFF); }}
QPushButton[variant="danger"] {{ background: rgba(248,113,113,0.10); border: 1px solid rgba(248,113,113,0.35);
              color: {C['danger']}; }}
QPushButton[variant="danger"]:hover {{ background: rgba(248,113,113,0.18); }}
QPushButton[variant="ghost"] {{ background: transparent; border: 1px solid transparent; color: {C['text2']}; }}
QPushButton[variant="ghost"]:hover {{ background: {C['surface2']}; color: {C['text']}; }}
QPushButton[variant="chip"] {{ min-height: 28px; padding: 0 12px; border-radius: 14px; font-size: 12px; }}
QPushButton[variant="chip"]:checked {{ background: rgba(124,92,255,0.18); border-color: {C['accent']}; color: white; }}

#IconButton {{ background: {C['surface2']}; border: 1px solid {C['border']}; border-radius: 9px;
              min-height: 0; padding: 0; font-family: '{icon_font()}'; font-size: 14px; }}
#IconButton:hover {{ background: {C['surface3']}; border-color: {C['border_hi']}; }}
#IconButton:checked {{ background: rgba(124,92,255,0.22); border-color: {C['accent']}; color: white; }}
#IconButton[variant="danger"]:hover {{ background: rgba(248,113,113,0.18); border-color: rgba(248,113,113,0.5);
              color: {C['danger']}; }}

#Icon {{ font-family: '{icon_font()}'; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {C['surface2']}; border: 1px solid {C['border']};
              border-radius: 9px; padding: 0 10px; min-height: {mh}px; selection-background-color: {C['accent']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {C['accent']}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: {C['surface2']}; border: 1px solid {C['border_hi']};
              selection-background-color: {C['surface3']}; outline: 0; padding: 4px; }}

QCheckBox {{ spacing: 10px; color: {C['text2']}; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {C['border_hi']};
              background: {C['surface2']}; }}
QCheckBox::indicator:checked {{ background: {C['accent']}; border-color: {C['accent']};
              image: none; }}

QSlider::groove:horizontal {{ height: 4px; background: {C['surface3']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {C['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}

QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {C['surface3']}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {C['border_hi']}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}

QListWidget {{ background: transparent; border: none; outline: 0; }}
QListWidget::item {{ padding: 0; border: none; }}

QMenu {{ background: {C['surface2']}; border: 1px solid {C['border_hi']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {C['surface3']}; }}
QMenu::separator {{ height: 1px; background: {C['border']}; margin: 5px 8px; }}

QInputDialog, QMessageBox, QDialog {{ background: {C['surface']}; }}
QProgressBar {{ background: {C['surface3']}; border: none; border-radius: 2px; max-height: 4px; }}
QProgressBar::chunk {{ border-radius: 2px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
              stop:0 {C['accent']}, stop:1 {C['accent2']}); }}
"""

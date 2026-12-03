"""The five pages of the app plus the instance card."""
from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIntValidator
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import win32 as w
from ..accounts import browser_choices
from ..antiafk import ACTIONS
from ..extras import (FASTFLAG_ALLOWLIST, FPS_CAP_FLAG, SETTINGS_FILE, apply_fastflags,
                      display_spec, hotkey_defs, is_allowlisted)
from ..instances import RobloxInstance
from .theme import (AVATAR_COLORS, C, EDITABLE_COLORS, I, LEVEL_COLORS, STATE_COLORS,
                    apply_overrides, icon_font, reset_colors, stylesheet)
from .widgets import (Avatar, Card, CountdownRing, FlowGrid, HotkeyEdit, IconButton, Pill, Radar,
                      StatCard, Toggle, button, hline, icon_label, label)

if TYPE_CHECKING:
    from .main_window import MainWindow


# Roblox launch locales (robloxLocale / gameLocale)
LOCALES = [
    ("English (US)", "en_us"), ("English (UK)", "en_gb"), ("Español", "es_es"),
    ("Português (BR)", "pt_br"), ("Français", "fr_fr"), ("Deutsch", "de_de"),
    ("Italiano", "it_it"), ("Polski", "pl_pl"), ("Türkçe", "tr_tr"),
    ("Русский", "ru_ru"), ("日本語", "ja_jp"), ("한국어", "ko_kr"),
    ("中文 (简体)", "zh_cn"), ("中文 (繁體)", "zh_tw"), ("ภาษาไทย", "th_th"),
    ("Tiếng Việt", "vi_vn"), ("Bahasa Indonesia", "id_id"),
]

# Preferred server regions for Smart join (label, code used only by Orbit's picker)
SERVER_REGIONS = [
    ("Auto (best ping)", "auto"), ("North America", "na"), ("South America", "sa"),
    ("Europe", "eu"), ("Asia", "as"), ("Oceania", "oc"),
]


# --------------------------------------------------------------------------- helpers
def fmt_ago(ts: float | None) -> str:
    if not ts:
        return "never"
    s = int(time.time() - ts)
    if s < 5:
        return "just now"
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60}m ago"
    if s < 86400:
        return f"{s // 3600}h {s % 3600 // 60}m ago"
    if s < 86400 * 30:
        return f"{s // 86400}d ago"
    return f"{s // (86400 * 30)}mo ago"


def fmt_dur(s: float) -> str:
    s = int(s)
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def fmt_clock(s: float) -> str:
    s = int(round(s))
    return f"{s // 60:02d}:{s % 60:02d}"


def page_header(title: str, subtitle: str, right: QWidget | None = None) -> QWidget:
    wdg = QWidget()
    lay = QHBoxLayout(wdg)
    lay.setContentsMargins(0, 0, 0, 0)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "PageTitle"))
    col.addWidget(label(subtitle, "PageSubtitle"))
    lay.addLayout(col, 1)
    if right:
        lay.addWidget(right, 0, Qt.AlignBottom)
    return wdg


def add_sticky_header(outer: QVBoxLayout, header: QWidget) -> None:
    """Pin a page header above the scrolling content as a sticky bar, so it stays
    in place while the list scrolls. The bar carries an opaque background + bottom
    border (#StickyHeader QSS) so content scrolls cleanly underneath it."""
    bar = QWidget()
    bar.setObjectName("StickyHeader")
    bl = QVBoxLayout(bar)
    bl.setContentsMargins(32, 20, 32, 14)
    bl.setSpacing(0)
    bl.addWidget(header)
    outer.insertWidget(0, bar)


def scroll_page() -> tuple[QScrollArea, QVBoxLayout]:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    inner = QWidget()
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(32, 28, 32, 32)
    lay.setSpacing(18)
    sa.setWidget(inner)
    return sa, lay


def setting_row(title: str, hint: str, control: QWidget) -> QWidget:
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 4, 0, 4)
    lay.setSpacing(16)
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "SectionTitle"))
    if hint:
        col.addWidget(label(hint, "SectionHint", wrap=True))
    lay.addLayout(col, 1)
    lay.addWidget(control, 0, Qt.AlignVCenter)
    return row


def card_header(glyph: str, title: str, hint: str = "", color: str = C["accent"]) -> QWidget:
    wdg = QWidget()
    lay = QHBoxLayout(wdg)
    lay.setContentsMargins(0, 0, 0, 4)
    lay.setSpacing(12)
    ic = icon_label(glyph, 16, color)
    ic.setFixedSize(34, 34)
    ic.setAlignment(Qt.AlignCenter)
    c = QColor(color)
    ic.setStyleSheet(ic.styleSheet() + f"background: rgba({c.red()},{c.green()},{c.blue()},0.14); border-radius: 10px;")
    lay.addWidget(ic)
    col = QVBoxLayout()
    col.setSpacing(1)
    col.addWidget(label(title, "CardTitle"))
    if hint:
        col.addWidget(label(hint, "SectionHint", wrap=True))
    lay.addLayout(col, 1)
    return wdg


# =========================================================================== instance card
class InstanceCard(QFrame):
    def __init__(self, app: "MainWindow", inst: RobloxInstance):
        super().__init__()
        self.app, self.inst = app, inst
        self.setObjectName("InstanceCard")
        self.setMinimumWidth(330)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        # header -----------------------------------------------------------
        head = QHBoxLayout()
        head.setSpacing(12)
        color = AVATAR_COLORS[(inst.index - 1) % len(AVATAR_COLORS)]
        self.avatar = Avatar(str(inst.index), color, 42)
        head.addWidget(self.avatar)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.name = label("", "CardTitle")
        self.name.setToolTip("Double-click to rename")
        self.sub = label("", "SectionHint")
        col.addWidget(self.name)
        col.addWidget(self.sub)
        head.addLayout(col, 1)
        self.pill = Pill()
        head.addWidget(self.pill, 0, Qt.AlignTop)
        root.addLayout(head)

        # metrics ----------------------------------------------------------
        inset = QFrame()
        inset.setObjectName("Inset")
        g = QGridLayout(inset)
        g.setContentsMargins(12, 10, 12, 10)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(2)
        self.m = {}
        for c, (key, title) in enumerate([("cpu", "CPU"), ("mem", "MEMORY"), ("res", "RESOLUTION"), ("up", "UPTIME")]):
            g.addWidget(label(title, "MetricLabel"), 0, c)
            v = label("–", "Metric")
            g.addWidget(v, 1, c)
            self.m[key] = v
        root.addWidget(inset)

        # anti-afk strip -----------------------------------------------------
        afk = QHBoxLayout()
        afk.setSpacing(10)
        afk.addWidget(icon_label(I["timer"], 13, C["muted"]))
        self.afk_text = label("", "SectionHint")
        afk.addWidget(self.afk_text, 1)
        afk.addWidget(label("Anti-AFK", "SectionHint"))
        self.afk_toggle = Toggle(inst.include_afk, 36, 20)
        self.afk_toggle.toggled.connect(self._afk_toggled)
        afk.addWidget(self.afk_toggle)
        root.addLayout(afk)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(4)
        root.addWidget(self.bar)

        # actions ------------------------------------------------------------
        acts = QHBoxLayout()
        acts.setSpacing(6)
        poke = button("Interact", "primary", I["touch"], "Focus this instance and send the anti-AFK input now")
        poke.setFixedHeight(32)
        poke.clicked.connect(lambda: self.app.interact([self.inst]))
        acts.addWidget(poke)
        acts.addStretch(1)
        self.btn_vis = IconButton(I["hide"], "Hide window")
        self.btn_vis.clicked.connect(self._toggle_vis)
        mk = [
            (I["focus"], "Bring to front", lambda: self.app.act("focus", [self.inst])),
            (I["min"], "Minimize", lambda: self.app.act("minimize", [self.inst])),
            (I["max"], "Maximize", lambda: self.app.act("maximize", [self.inst])),
            (I["pixel"], "Shrink to 1×1 pixel", lambda: self.app.act("tiny", [self.inst])),
        ]
        acts.addWidget(self.btn_vis)
        for glyph, tip, fn in mk:
            b = IconButton(glyph, tip)
            b.clicked.connect(fn)
            acts.addWidget(b)
        self.btn_render = IconButton(I["leaf"], "Disable 3D rendering (render saver)", checkable=True)
        self.btn_render.clicked.connect(lambda on: self.app.act("render_on" if on else "render_off", [self.inst]))
        acts.addWidget(self.btn_render)
        more = IconButton(I["more"], "More")
        more.clicked.connect(lambda: self._menu(more))
        acts.addWidget(more)
        root.addLayout(acts)
        self.refresh()

    # ------------------------------------------------------------------ events
    def mouseDoubleClickEvent(self, e):
        self._rename()

    def _rename(self):
        text, ok = QInputDialog.getText(self, "Rename instance", "Label (leave empty to use the Roblox username):",
                                        text=self.inst.label)
        if ok:
            self.app.manager.set_label(self.inst, text)
            self.app.save_settings()
            self.refresh()

    def _afk_toggled(self, on: bool):
        self.app.manager.set_include_afk(self.inst, on)
        self.app.save_settings()
        self.app.log("info", f"{self.inst.display_name} {'included in' if on else 'excluded from'} anti-AFK")

    def _toggle_vis(self):
        hidden = self.inst.hidden or not w.is_visible(self.inst.hwnd)
        self.app.act("show" if hidden else "hide", [self.inst])

    def _menu(self, anchor: QWidget):
        m = QMenu(self)
        m.addAction("Set resolution…", self._set_res)
        m.addAction("Rename…", self._rename)
        m.addAction("Restore window", lambda: self.app.act("restore_window", [self.inst]))
        m.addSeparator()
        m.addAction("Efficiency mode on", lambda: self.app.act("eco_on", [self.inst]))
        m.addAction("Efficiency mode off", lambda: self.app.act("eco_off", [self.inst]))
        m.addAction("Trim memory", lambda: self.app.act("trim", [self.inst]))
        m.addSeparator()
        m.addAction("Return to default", lambda: self.app.act("defaults", [self.inst]))
        m.addAction("Close Roblox client", lambda: self.app.kill([self.inst]))
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _set_res(self):
        cw, ch = self.inst.resolution
        text, ok = QInputDialog.getText(self, "Set resolution", "Render size as WIDTHxHEIGHT:",
                                        text=f"{cw}x{ch}")
        if ok:
            try:
                a, b = text.lower().replace("×", "x").replace(" ", "").split("x")[:2]
                self.app.manager.set_resolution(int(a), int(b), [self.inst])
                self.app.toast(f"{self.inst.display_name} → {int(a)}×{int(b)}", "success")
            except ValueError:
                self.app.toast("Use the format 1280x720", "warn")

    # ------------------------------------------------------------------ refresh
    def refresh(self):
        i = self.inst
        self.name.setText(i.display_name)
        bits = []
        if i.game_name:
            bits.append(i.game_name)
        elif i.place_id:
            bits.append(f"Place {i.place_id}")
        bits.append(f"PID {i.pid}")
        self.sub.setText("  ·  ".join(bits))
        self.avatar.set((i.display_name[:1] or "?").upper() if (i.label or i.username) else str(i.index),
                        self.avatar.color)
        if not w.is_window(i.hwnd):
            return
        state = i.state
        self.pill.set(state, STATE_COLORS.get(state, C["muted"]))
        self.m["cpu"].setText(f"{i.cpu:.1f}%")
        self.m["mem"].setText(f"{i.mem_mb:,.0f} MB")
        rw, rh = i.resolution
        self.m["res"].setText(f"{rw}×{rh}")
        self.m["up"].setText(fmt_dur(i.uptime))
        hidden = state == "Hidden"
        self.btn_vis.setText(I["eye"] if hidden else I["hide"])
        self.btn_vis.setToolTip("Show window" if hidden else "Hide window")
        self.btn_render.blockSignals(True)
        self.btn_render.setChecked(i.render_saver)
        self.btn_render.blockSignals(False)
        if self.afk_toggle.isChecked() != i.include_afk:
            self.afk_toggle.setCheckedSilently(i.include_afk)

        eng = self.app.engine
        left = eng.seconds_left()
        txt = f"Last interaction {fmt_ago(i.last_interaction)}"
        if i.interactions:
            txt += f" · {i.interactions}×"
        if i.last_error:
            txt = f"⚠ {i.last_error}"
        self.afk_text.setText(txt)
        if left is not None and i.include_afk:
            total = eng.interval_min * 60
            self.bar.setValue(int(1000 * (1 - left / total)) if total else 0)
        else:
            self.bar.setValue(0)


# =========================================================================== instances page
class InstancesPage(QWidget):
    def __init__(self, app: "MainWindow"):
        super().__init__()
        self.app = app
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa, lay = scroll_page()
        outer.addWidget(sa)

        scan = button("Rescan", "ghost", I["refresh"], "Look for Roblox clients now")
        scan.clicked.connect(app.rescan)
        add_sticky_header(outer, page_header("Instances", "Every Roblox client on this PC, found automatically.", scan))

        # stats ------------------------------------------------------------
        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.s_count = StatCard(I["game"], "Instances", C["accent"])
        self.s_afk = StatCard(I["timer"], "Next interaction", C["accent2"])
        self.s_mem = StatCard(I["memory"], "Memory in use", C["warn"])
        self.s_pokes = StatCard(I["touch"], "Interactions", C["success"])
        for s in (self.s_count, self.s_afk, self.s_mem, self.s_pokes):
            stats.addWidget(s, 1)
        lay.addLayout(stats)

        # bulk actions -------------------------------------------------------
        bulk = Card(padding=16, spacing=14)
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        r1.addWidget(label("ALL INSTANCES", "MetricLabel"))
        r1.addStretch(1)
        for text, glyph, key, tip in [
            ("Show", I["eye"], "show", "Show every hidden instance"),
            ("Hide", I["hide"], "hide", "Hide every instance from the screen and taskbar"),
            ("Minimize", I["min"], "minimize", "Minimize every instance"),
            ("Maximize", I["max"], "maximize", "Maximize every instance"),
            ("Tile", I["tiles"], "tile", "Arrange every instance in a grid"),
            ("Cascade", I["cascade"], "cascade", "Stack every instance at 800×600"),
        ]:
            b = button(text, None, glyph, tip)
            if key == "tile":
                b.clicked.connect(self._tile)
            else:
                b.clicked.connect(lambda _=False, k=key: app.act(k))
            r1.addWidget(b)
            if key == "tile":
                self.tile_size = QComboBox()
                self.tile_size.addItems(["Auto-fit", "640×480", "800×600", "1024×576",
                                         "1280×720", "1600×900", "1920×1080"])
                self.tile_size.setToolTip("Tile size — “Auto-fit” fills the screen; a fixed size "
                                          "makes every tile exactly that resolution.")
                cur = getattr(app.settings, "tile_mode", "Auto-fit")
                items = [self.tile_size.itemText(j) for j in range(self.tile_size.count())]
                self.tile_size.setCurrentText(cur if cur in items else "Auto-fit")
                self.tile_size.currentTextChanged.connect(self._tile_mode_changed)
                r1.addWidget(self.tile_size)
        bulk.lay.addLayout(r1)
        bulk.lay.addWidget(hline())

        r2 = QHBoxLayout()
        r2.setSpacing(8)
        r2.addWidget(icon_label(I["resize"], 14, C["muted"]))
        r2.addWidget(label("Resolution", "SectionTitle"))
        r2.addSpacing(6)
        s = app.settings
        self.res_w = QLineEdit(str(s.res_width))
        self.res_h = QLineEdit(str(s.res_height))
        for e in (self.res_w, self.res_h):
            e.setValidator(QIntValidator(1, 10000))
            e.setFixedWidth(74)
            e.setAlignment(Qt.AlignCenter)
        r2.addWidget(self.res_w)
        r2.addWidget(label("×", "Muted"))
        r2.addWidget(self.res_h)
        self.presets = QComboBox()
        self.presets.addItems(["Presets", "640 × 480", "800 × 600", "1024 × 576", "1280 × 720",
                               "1600 × 900", "1920 × 1080", "320 × 240", "1 × 1"])
        self.presets.currentIndexChanged.connect(self._preset)
        r2.addWidget(self.presets)
        apply_res = button("Apply to all", "primary", I["check"])
        apply_res.clicked.connect(self._apply_res)
        r2.addWidget(apply_res)
        r2.addStretch(1)
        tiny = button("1×1 all", None, I["pixel"], "Shrink every instance to a borderless 1×1 pixel window")
        tiny.clicked.connect(lambda: app.act("tiny"))
        r2.addWidget(tiny)
        rd = button("Return all to default", "danger", I["undo"],
                    "Undo every change Orbit made: size, position, visibility, priority, efficiency")
        rd.clicked.connect(lambda: app.act("defaults"))
        r2.addWidget(rd)
        bulk.lay.addLayout(r2)
        lay.addWidget(bulk)

        # grid / empty state -------------------------------------------------------
        self.grid = FlowGrid(360, 14)
        lay.addWidget(self.grid)
        self.empty = Card(padding=40, spacing=10)
        self.empty.lay.setAlignment(Qt.AlignCenter)
        radar = Radar(130)
        self.empty.lay.addWidget(radar, 0, Qt.AlignHCenter)
        t = label("Searching for Roblox…", "CardTitle")
        t.setAlignment(Qt.AlignCenter)
        h = label("Open Roblox and join any experience – it will appear here within a couple of seconds.",
                  "SectionHint", wrap=True)
        h.setAlignment(Qt.AlignCenter)
        self.empty.lay.addWidget(t)
        self.empty.lay.addWidget(h)
        lay.addWidget(self.empty)
        lay.addStretch(1)

    def _preset(self, idx: int):
        if idx <= 0:
            return
        a, b = self.presets.currentText().replace(" ", "").split("×")
        self.res_w.setText(a)
        self.res_h.setText(b)
        self.presets.setCurrentIndex(0)

    def _tile_mode_changed(self, text: str):
        self.app.settings.tile_mode = text
        self.app.save_settings()

    def _tile(self):
        mode = self.tile_size.currentText()
        if mode == "Auto-fit":
            self.app.act("tile")
            return
        try:
            wd, ht = (int(x) for x in mode.replace(" ", "").split("×"))
        except ValueError:
            self.app.act("tile")
            return
        self.app.act("tile", None, wd, ht)

    def _apply_res(self):
        try:
            wd, ht = int(self.res_w.text()), int(self.res_h.text())
        except ValueError:
            self.app.toast("Enter a width and height", "warn")
            return
        self.app.settings.res_width, self.app.settings.res_height = wd, ht
        self.app.save_settings()
        if wd == 1 and ht == 1:
            self.app.act("tiny")
        else:
            self.app.act("resolution", None, wd, ht)

    def set_cards(self, cards: list[InstanceCard]):
        self.grid.set_items(cards)
        self.grid.setVisible(bool(cards))
        self.empty.setVisible(not cards)

    def tick(self):
        insts = self.app.manager.all()
        self.s_count.set(str(len(insts)), f"{sum(1 for i in insts if i.state == 'Hidden')} hidden  ·  "
                                          f"{sum(1 for i in insts if i.render_saver)} render-saving")
        left = self.app.engine.seconds_left()
        if self.app.engine.running_now:
            self.s_afk.set("Now", "interacting…")
        elif left is None:
            self.s_afk.set("Off", "auto interaction paused")
        else:
            self.s_afk.set(fmt_clock(left), f"every {self.app.engine.interval_min:g} min")
        mem = sum(i.mem_mb for i in insts)
        self.s_mem.set(f"{mem / 1024:.1f} GB" if mem > 1024 else f"{mem:.0f} MB",
                       f"{sum(i.cpu for i in insts):.1f}% CPU total")
        self.s_pokes.set(str(sum(i.interactions for i in insts)), f"{self.app.engine.cycles} cycles this session")


# =========================================================================== anti-afk page
class AfkPage(QWidget):
    def __init__(self, app: "MainWindow"):
        super().__init__()
        self.app = app
        eng = app.engine
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa, lay = scroll_page()
        outer.addWidget(sa)
        lay.addWidget(page_header("Anti-AFK", "Roblox disconnects idle players after 20 minutes. Orbit keeps every "
                                              "instance active by briefly focusing it and sending an input."))

        top = QHBoxLayout()
        top.setSpacing(18)

        # left: timer card -----------------------------------------------------------
        tc = Card(padding=24, spacing=16)
        tc.setMinimumWidth(340)
        tc.lay.setAlignment(Qt.AlignHCenter)
        self.ring = CountdownRing(230)
        tc.lay.addWidget(self.ring, 0, Qt.AlignHCenter)
        tr = QHBoxLayout()
        tr.addWidget(label("Auto interaction", "SectionTitle"))
        tr.addStretch(1)
        self.toggle = Toggle(eng.enabled)
        self.toggle.toggled.connect(app.set_afk_enabled)
        tr.addWidget(self.toggle)
        tc.lay.addLayout(tr)
        br = QHBoxLayout()
        now = button("Interact now", "primary", I["touch"], "Manually interact with every included instance")
        now.clicked.connect(lambda: app.interact(None))
        br.addWidget(now, 1)
        reset = button("Reset timer", None, I["refresh"])
        reset.clicked.connect(self._reset)
        br.addWidget(reset, 1)
        tc.lay.addLayout(br)
        self.status = label("", "SectionHint", wrap=True)
        self.status.setAlignment(Qt.AlignCenter)
        tc.lay.addWidget(self.status)
        tc.lay.addStretch(1)
        top.addWidget(tc, 0)

        # right: settings --------------------------------------------------------------
        sc = Card(padding=22, spacing=10)
        sc.lay.addWidget(card_header(I["settings"], "Schedule & input", "How often and how Orbit interacts."))
        iv = QHBoxLayout()
        iv.setSpacing(6)
        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.25, 19.5)
        self.interval.setDecimals(1)
        self.interval.setSingleStep(0.5)
        self.interval.setSuffix(" min")
        self.interval.setValue(eng.interval_min)
        self.interval.setFixedWidth(100)
        self.interval.valueChanged.connect(self._interval)
        iv.addWidget(self.interval)
        self.chips = QButtonGroup(self)
        for m in (5, 10, 15, 18):
            c = button(f"{m}m", "chip")
            c.setCheckable(True)
            c.setChecked(abs(eng.interval_min - m) < 0.01)
            c.clicked.connect(lambda _=False, v=m: self.interval.setValue(v))
            self.chips.addButton(c)
            iv.addWidget(c)
        ivw = QWidget()
        ivw.setLayout(iv)
        iv.setContentsMargins(0, 0, 0, 0)
        sc.lay.addWidget(setting_row("Interval", "Default 10 minutes. Stay under 20 to avoid the idle kick.", ivw))

        jit = QHBoxLayout()
        self.jitter = QSlider(Qt.Horizontal)
        self.jitter.setRange(0, 120)
        self.jitter.setValue(int(eng.jitter_sec))
        self.jitter.setFixedWidth(160)
        self.jitter_lbl = label(f"±{int(eng.jitter_sec)}s", "Metric")
        self.jitter_lbl.setFixedWidth(44)
        self.jitter.valueChanged.connect(self._jitter)
        jit.addWidget(self.jitter)
        jit.addWidget(self.jitter_lbl)
        jw = QWidget()
        jw.setLayout(jit)
        jit.setContentsMargins(0, 0, 0, 0)
        sc.lay.addWidget(setting_row("Random jitter", "Varies each interval slightly so timing isn't robotic.", jw))
        sc.lay.addWidget(hline())

        sc.lay.addWidget(label("INPUT", "MetricLabel"))
        self.action_btns = QButtonGroup(self)
        ag = QGridLayout()
        ag.setSpacing(8)
        for k, (key, (title, desc)) in enumerate(ACTIONS.items()):
            b = QPushButton(f"{title}\n{desc}")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setProperty("variant", "chip")
            b.setStyleSheet("text-align: left; padding: 8px 12px; min-height: 44px; border-radius: 10px;")
            b.setChecked(eng.action == key)
            b.clicked.connect(lambda _=False, kk=key: self._action(kk))
            self.action_btns.addButton(b)
            ag.addWidget(b, k // 2, k % 2)
        sc.lay.addLayout(ag)
        self.custom = QLineEdit(eng.custom_key)
        self.custom.setPlaceholderText("e.g. space, e, shift")
        self.custom.setFixedWidth(150)
        self.custom.editingFinished.connect(self._custom)
        sc.lay.addWidget(setting_row("Custom key", "Used when “Custom key” is selected.", self.custom))
        sc.lay.addWidget(hline())

        self.chk_idle = Toggle(eng.wait_for_user_idle)
        self.chk_idle.toggled.connect(lambda v: self._set("wait_for_user_idle", "afk_wait_user_idle", v))
        sc.lay.addWidget(setting_row("Wait while I'm typing", "Delays scheduled interactions until you've stopped "
                                                            "using the keyboard/mouse for a moment.", self.chk_idle))
        self.chk_stealth = Toggle(eng.stealth)
        self.chk_stealth.toggled.connect(lambda v: self._set("stealth", "afk_stealth", v))
        sc.lay.addWidget(setting_row("Stealth for hidden windows", "Hidden instances are shown off-screen during "
                                                                  "the interaction, so nothing flashes.", self.chk_stealth))
        self.chk_focus = Toggle(eng.restore_focus)
        self.chk_focus.toggled.connect(lambda v: self._set("restore_focus", "afk_restore_focus", v))
        sc.lay.addWidget(setting_row("Give focus back", "Returns focus to the window you were using afterwards.",
                                     self.chk_focus))
        top.addWidget(sc, 1)
        lay.addLayout(top)

        # per-instance list -------------------------------------------------------------
        lc = Card(padding=20, spacing=6)
        lc.lay.addWidget(card_header(I["game"], "Per-instance", "Choose which instances are kept active.",
                                     C["accent2"]))
        self.rows_host = QVBoxLayout()
        self.rows_host.setSpacing(0)
        lc.lay.addLayout(self.rows_host)
        lay.addWidget(lc)
        lay.addStretch(1)
        self._rows: dict[int, tuple[QWidget, QLabel, QLabel, Toggle]] = {}

    # ------------------------------------------------------------------ handlers
    def _reset(self):
        self.app.engine.set_interval(self.app.engine.interval_min)
        self.app.toast("Timer reset", "info")

    def _interval(self, v: float):
        self.app.engine.set_interval(v)
        self.app.settings.afk_interval_min = v
        self.app.save_settings()
        for b in self.chips.buttons():
            b.setChecked(b.text() == f"{v:g}m")

    def _jitter(self, v: int):
        self.app.engine.jitter_sec = v
        self.jitter_lbl.setText(f"±{v}s")
        self.app.settings.afk_jitter_sec = v
        self.app.save_settings()

    def _action(self, key: str):
        self.app.engine.action = key
        self.app.settings.afk_action = key
        self.app.save_settings()

    def _custom(self):
        self.app.engine.custom_key = self.custom.text().strip() or "space"
        self.app.settings.afk_custom_key = self.app.engine.custom_key
        self.app.save_settings()

    def _set(self, attr: str, setting: str, v: bool):
        setattr(self.app.engine, attr, v)
        setattr(self.app.settings, setting, v)
        self.app.save_settings()

    # ------------------------------------------------------------------ live
    def rebuild_rows(self):
        insts = self.app.manager.all()
        pids = {i.pid for i in insts}
        for pid in list(self._rows):
            if pid not in pids:
                self._rows.pop(pid)[0].deleteLater()
        for i in insts:
            if i.pid in self._rows:
                continue
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(4, 10, 4, 10)
            rl.setSpacing(14)
            av = Avatar(str(i.index), AVATAR_COLORS[(i.index - 1) % len(AVATAR_COLORS)], 30)
            rl.addWidget(av)
            name = label(i.display_name, "SectionTitle")
            rl.addWidget(name, 1)
            info = label("", "SectionHint")
            rl.addWidget(info)
            poke = IconButton(I["touch"], "Interact with this instance now")
            poke.clicked.connect(lambda _=False, inst=i: self.app.interact([inst]))
            rl.addWidget(poke)
            tg = Toggle(i.include_afk, 36, 20)
            tg.toggled.connect(lambda v, inst=i: (self.app.manager.set_include_afk(inst, v), self.app.save_settings()))
            rl.addWidget(tg)
            self.rows_host.addWidget(row)
            self._rows[i.pid] = (row, name, info, tg)
        if not insts and not hasattr(self, "_empty_lbl"):
            self._empty_lbl = label("No instances yet.", "SectionHint")
            self.rows_host.addWidget(self._empty_lbl)
        if hasattr(self, "_empty_lbl"):
            self._empty_lbl.setVisible(not insts)

    def tick(self):
        eng = self.app.engine
        left = eng.seconds_left()
        if eng.running_now:
            self.ring.set_state(1.0, "•••", "interacting", True, busy=True)
            self.status.setText("Cycling through instances…")
        elif left is None:
            self.ring.set_state(0, fmt_clock(eng.interval_min * 60), "paused", False)
            self.status.setText("Auto interaction is off. Turn it on to keep instances active.")
        else:
            total = eng.interval_min * 60
            self.ring.set_state(1 - left / total if total else 0, fmt_clock(left), "until next", True)
            last = fmt_ago(eng.last_cycle) if eng.last_cycle else "not yet"
            self.status.setText(f"{eng.cycles} cycle(s) this session · last {last}")
        if self.toggle.isChecked() != eng.enabled:
            self.toggle.setCheckedSilently(eng.enabled)
        insts = {i.pid: i for i in self.app.manager.all()}
        for pid, (_, name, info, tg) in self._rows.items():
            i = insts.get(pid)
            if not i:
                continue
            name.setText(i.display_name)
            info.setText(f"{i.interactions}×  ·  {fmt_ago(i.last_interaction)}")
            if tg.isChecked() != i.include_afk:
                tg.setCheckedSilently(i.include_afk)


# =========================================================================== performance page
class PerformancePage(QWidget):
    def __init__(self, app: "MainWindow"):
        super().__init__()
        self.app = app
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa, lay = scroll_page()
        outer.addWidget(sa)
        lay.addWidget(page_header("Performance", "Run lots of instances without melting your PC."))

        grid = QGridLayout()
        grid.setSpacing(18)

        # render saver
        rc = Card(padding=22, spacing=12)
        rc.lay.addWidget(card_header(I["leaf"], "Disable 3D rendering",
                                     "Shrinks each viewport to a single pixel, turns on Windows efficiency mode and "
                                     "lowers priority. The game keeps running; the GPU has almost nothing to draw.",
                                     C["success"]))
        self.render_toggle = Toggle(False)
        self.render_toggle.toggled.connect(lambda v: app.act("render_on" if v else "render_off"))
        rc.lay.addWidget(setting_row("Render saver for all instances", "Turn off to bring rendering back.",
                                     self.render_toggle))
        self.auto_render = Toggle(False)
        rc.lay.addWidget(setting_row("Apply to new instances", "Newly detected clients start in render-saver mode.",
                                     self.auto_render))
        rc.lay.addStretch(1)
        grid.addWidget(rc, 0, 0)

        # process
        pc = Card(padding=22, spacing=12)
        pc.lay.addWidget(card_header(I["cpu"], "Process", "CPU scheduling for every Roblox client.", C["accent2"]))
        self.eco = Toggle(False)
        self.eco.toggled.connect(lambda v: app.act("eco_on" if v else "eco_off"))
        pc.lay.addWidget(setting_row("Efficiency mode", "Windows 11 EcoQoS – lower clocks, less heat.", self.eco))
        pr = QHBoxLayout()
        self.prio = QComboBox()
        self.prio.addItems(["Idle", "Below normal", "Normal", "Above normal", "High"])
        self.prio.setCurrentIndex(2)
        pr.addWidget(self.prio)
        ap = button("Apply")
        ap.clicked.connect(lambda: app.act("priority", None,
                                           self.prio.currentText().lower().replace(" ", "_")))
        pr.addWidget(ap)
        pw = QWidget()
        pw.setLayout(pr)
        pr.setContentsMargins(0, 0, 0, 0)
        pc.lay.addWidget(setting_row("Priority", "Applied to all instances.", pw))
        tm = button("Trim now", None, I["memory"])
        tm.clicked.connect(lambda: app.act("trim"))
        pc.lay.addWidget(setting_row("Trim memory", "Releases unused RAM back to Windows.", tm))
        pc.lay.addStretch(1)
        grid.addWidget(pc, 0, 1)

        # fps cap
        fc = Card(padding=22, spacing=12)
        fc.lay.addWidget(card_header(I["speed"], "FPS cap", "Sets DFIntTaskSchedulerTargetFps. This flag is NOT on "
                                     "Roblox's FastFlag allowlist, so a vanilla client ignores it — it only takes "
                                     "effect through a Bloxstrap / Fishstrap FPS unlocker.", C["warn"]))
        fr = QHBoxLayout()
        self.fps = QSpinBox()
        self.fps.setRange(1, 999)
        self.fps.setValue(app.settings.fps_cap)
        self.fps.setSuffix(" fps")
        self.fps.setFixedWidth(100)
        fr.addWidget(self.fps)
        fa = button("Apply", "primary")
        fa.clicked.connect(self._fps_apply)
        fr.addWidget(fa)
        fx = button("Remove", "ghost")
        fx.clicked.connect(self._fps_remove)
        fr.addWidget(fx)
        fw = QWidget()
        fw.setLayout(fr)
        fr.setContentsMargins(0, 0, 0, 0)
        fc.lay.addWidget(setting_row("Target framerate", "", fw))
        fc.lay.addStretch(1)
        grid.addWidget(fc, 1, 0)

        # multi instance
        mc = Card(padding=22, spacing=12)
        mc.lay.addWidget(card_header(I["layers"], "Multi-instance", "Lets you open more than one Roblox client. "
                                     "Turn it on before launching Roblox.", C["accent"]))
        self.multi = Toggle(app.multi.active)
        self.multi.toggled.connect(app.set_multi)
        mc.lay.addWidget(setting_row("Allow multiple clients", "Held for as long as Orbit is running.", self.multi))
        mc.lay.addStretch(1)
        grid.addWidget(mc, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        dc = Card(padding=22, spacing=12)
        dc.lay.addWidget(card_header(I["undo"], "Return everything to default",
                                     "Restores every instance's original window style, size, position and "
                                     "visibility, normal priority and turns efficiency mode off.", C["danger"]))
        rb = button("Return all to default", "danger", I["undo"])
        rb.clicked.connect(lambda: (app.act("defaults"), self.sync_toggles()))
        dc.lay.addWidget(rb, 0, Qt.AlignLeft)
        lay.addWidget(dc)
        lay.addStretch(1)

    def _fps_apply(self):
        self.app.settings.fps_cap = self.fps.value()
        self.app.settings.fastflags[FPS_CAP_FLAG] = self.fps.value()
        self.app.save_settings()
        n, msg = apply_fastflags(self.app.settings.fastflags)
        self.app.log("success" if n else "warn", msg)
        self.app.toast(msg, "success" if n else "warn")

    def _fps_remove(self):
        self.app.settings.fastflags.pop(FPS_CAP_FLAG, None)
        self.app.save_settings()
        n, msg = apply_fastflags(self.app.settings.fastflags)
        self.app.toast("FPS cap removed" if n else msg, "info")
        self.app.log("info", "FPS cap removed" if n else msg)

    def sync_toggles(self):
        insts = self.app.manager.all()
        self.render_toggle.setCheckedSilently(bool(insts) and all(i.render_saver for i in insts))
        self.eco.setCheckedSilently(bool(insts) and all(i.efficiency for i in insts))
        self.multi.setCheckedSilently(self.app.multi.active)


# =========================================================================== activity page
class ActivityPage(QWidget):
    def __init__(self, app: "MainWindow"):
        super().__init__()
        self.app = app
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 28, 32, 32)
        lay.setSpacing(18)
        right = QWidget()
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        ex = button("Export", "ghost", I["save"])
        ex.clicked.connect(self._export)
        cl = button("Clear", "ghost", I["delete"])
        cl.clicked.connect(lambda: (self.list.clear(), self.entries.clear()))
        rl.addWidget(ex)
        rl.addWidget(cl)
        lay.addWidget(page_header("Activity", "Everything Orbit has done this session.", right))
        card = Card(padding=8, spacing=0)
        self.list = QListWidget()
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        card.lay.addWidget(self.list)
        lay.addWidget(card, 1)
        self.entries: list[tuple[float, str, str]] = []

    def add(self, level: str, msg: str):
        ts = time.time()
        self.entries.append((ts, level, msg))
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(12, 8, 12, 8)
        rl.setSpacing(12)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background: {LEVEL_COLORS.get(level, C['info'])}; border-radius: 4px;")
        rl.addWidget(dot)
        t = label(time.strftime("%H:%M:%S", time.localtime(ts)), "Muted")
        t.setFixedWidth(64)
        rl.addWidget(t)
        rl.addWidget(label(msg), 1)
        item = QListWidgetItem()
        item.setSizeHint(row.sizeHint())
        self.list.insertItem(0, item)
        self.list.setItemWidget(item, row)
        while self.list.count() > 500:
            self.list.takeItem(self.list.count() - 1)

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export activity", "orbit-activity.txt", "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                for ts, lvl, msg in self.entries:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ts))} [{lvl.upper()}] {msg}\n")
            self.app.toast("Activity exported", "success")


# =========================================================================== settings page
class FastFlagEditorDialog(QDialog):
    """Raw JSON editor for the whole FastFlag set. Shows, live, which keys Roblox
    will actually honour (allowlisted) versus which it ignores — but never blocks
    off-list flags, since setting them carries no penalty."""

    def __init__(self, parent, flags: dict):
        super().__init__(parent)
        self.setWindowTitle("Raw FastFlags")
        self.setMinimumSize(460, 440)
        v = QVBoxLayout(self)
        v.addWidget(label("Edit the client FastFlags as JSON. Values are strings, e.g. \"True\" or \"60\".",
                          "SectionHint", wrap=True))
        self.edit = QPlainTextEdit()
        self.edit.setPlainText(json.dumps(flags, indent=2))
        self.edit.textChanged.connect(self._check)
        v.addWidget(self.edit, 1)
        self.status = label("", "SectionHint", wrap=True)
        v.addWidget(self.status)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._try_accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._parsed: dict | None = flags
        self._check()

    def _check(self):
        try:
            data = json.loads(self.edit.toPlainText() or "{}")
            if not isinstance(data, dict):
                raise ValueError("must be a JSON object")
            self._parsed = {str(k): v for k, v in data.items()}
        except Exception as e:
            self._parsed = None
            self.status.setText(f"⚠ Invalid JSON: {e}")
            self.status.setStyleSheet(f"color: {C['danger']};")
            return
        ignored = [k for k in self._parsed if not is_allowlisted(k)]
        if ignored:
            self.status.setText("Ignored by the client (not on Roblox's allowlist): " + ", ".join(ignored))
            self.status.setStyleSheet(f"color: {C['warn']};")
        else:
            self.status.setText("✓ All flags are on Roblox's allowlist and will take effect.")
            self.status.setStyleSheet(f"color: {C['success']};")

    def _try_accept(self):
        self._check()
        if self._parsed is None:
            return
        self.accept()

    def result_flags(self) -> dict | None:
        return self._parsed


class SettingsPage(QWidget):
    def __init__(self, app: "MainWindow"):
        super().__init__()
        self.app = app
        s = app.settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa, lay = scroll_page()
        outer.addWidget(sa)
        lay.addWidget(page_header("Settings", "Preferences are saved automatically."))

        gc = Card(padding=22, spacing=10)
        gc.lay.addWidget(card_header(I["settings"], "General"))
        self.scan = QDoubleSpinBox()
        self.scan.setRange(0.5, 30)
        self.scan.setSuffix(" s")
        self.scan.setValue(s.scan_interval_sec)
        self.scan.setFixedWidth(90)
        self.scan.valueChanged.connect(app.set_scan_interval)
        gc.lay.addWidget(setting_row("Scan interval", "How often Orbit looks for new or closed clients.", self.scan))
        t1 = Toggle(s.resolve_usernames)
        t1.toggled.connect(self._names)
        gc.lay.addWidget(setting_row("Show usernames & game names", "Looks up the account and experience name from "
                                     "Roblox's public API using the IDs in the client log.", t1))
        t2 = Toggle(s.minimize_to_tray)
        t2.toggled.connect(lambda v: self._save("minimize_to_tray", v))
        gc.lay.addWidget(setting_row("Close to tray", "Closing the window keeps Orbit running in the tray.", t2))
        t3 = Toggle(s.always_on_top)
        t3.toggled.connect(app.set_on_top)
        gc.lay.addWidget(setting_row("Always on top", "Keep Orbit above other windows.", t3))
        self.browser_combo = QComboBox()
        self._browser_kinds: list[str] = []
        for kind, lbl in browser_choices():
            self.browser_combo.addItem(lbl)
            self._browser_kinds.append(kind)
        cur = getattr(s, "browser", "auto")
        if cur in self._browser_kinds:
            self.browser_combo.setCurrentIndex(self._browser_kinds.index(cur))
        self.browser_combo.setFixedWidth(160)
        self.browser_combo.currentIndexChanged.connect(
            lambda i: self._save("browser", self._browser_kinds[i]))
        gc.lay.addWidget(setting_row(
            "External browser",
            "Used for “Open in browser” and browser login. Auto-detect picks the first installed. "
            "Supports Chrome, Edge, Brave, Vivaldi, Opera and Chromium.", self.browser_combo))
        t_refresh = Toggle(s.auto_refresh_cookies)
        t_refresh.toggled.connect(app.set_auto_refresh)
        gc.lay.addWidget(setting_row("Auto-refresh cookies", "Periodically rotate account cookies (no re-login) so "
                                     "sessions stay alive. Keeps valid cookies fresh; can't revive expired ones.",
                                     t_refresh))
        self.refresh_h = QDoubleSpinBox()
        self.refresh_h.setRange(1, 168); self.refresh_h.setSuffix(" h")
        self.refresh_h.setValue(s.refresh_interval_hours); self.refresh_h.setFixedWidth(90)
        self.refresh_h.valueChanged.connect(self._set_refresh_interval)
        gc.lay.addWidget(setting_row("Refresh interval", "How often to auto-refresh, when enabled.", self.refresh_h))
        self.locale = QComboBox()
        for lbl, code in LOCALES:
            self.locale.addItem(lbl, code)
        li = next((i for i, (_l, c) in enumerate(LOCALES) if c == getattr(s, "locale", "en_us")), 0)
        self.locale.setCurrentIndex(li); self.locale.setFixedWidth(200)
        self.locale.currentIndexChanged.connect(lambda i: self._save("locale", self.locale.itemData(i)))
        gc.lay.addWidget(setting_row("Launch language", "Language Orbit asks Roblox to start the client in.", self.locale))
        tcompact = Toggle(getattr(s, "compact", False))
        tcompact.toggled.connect(lambda v: (self._save("compact", v), self.app.toast("Restart Orbit to apply density", "info")))
        gc.lay.addWidget(setting_row("Compact mode", "Denser spacing (applies on restart).", tcompact))
        tstart = Toggle(getattr(s, "start_with_windows", False))
        tstart.toggled.connect(self._set_start_with_windows)
        gc.lay.addWidget(setting_row("Start with Windows", "Launch Orbit automatically when you sign in.", tstart))
        lay.addWidget(gc)

        self._build_engine_card(lay, s)

        # appearance / color editor -----------------------------------------
        apc = Card(padding=22, spacing=10)
        apc.lay.addWidget(card_header(I["settings"], "Appearance",
                                      "Customize interface colors. Accent updates live; restart to recolor everything.",
                                      C["accent2"]))
        self._swatches: dict[str, QPushButton] = {}
        cgrid = QGridLayout(); cgrid.setHorizontalSpacing(14); cgrid.setVerticalSpacing(8)
        for i2, (lbl, key) in enumerate(EDITABLE_COLORS):
            sw = QPushButton(); sw.setFixedSize(42, 24); sw.setCursor(Qt.PointingHandCursor)
            sw.setStyleSheet(f"background:{C[key]}; border:1px solid {C['border']}; border-radius:6px;")
            sw.clicked.connect(lambda _=False, k=key: self._pick_color(k))
            self._swatches[key] = sw
            cell = QHBoxLayout(); cell.setSpacing(8)
            cell.addWidget(sw); cell.addWidget(label(lbl, "SectionHint")); cell.addStretch(1)
            cwk = QWidget(); cwk.setLayout(cell)
            r, c = divmod(i2, 2)
            cgrid.addWidget(cwk, r, c)
        gwk = QWidget(); gwk.setLayout(cgrid); apc.lay.addWidget(gwk)
        apc.lay.addWidget(hline())
        self.theme_presets = QComboBox(); self.theme_presets.setMinimumWidth(170)
        self._reload_theme_presets()
        trow = QHBoxLayout(); trow.setSpacing(8); trow.addWidget(self.theme_presets, 1)
        for lbl, gl, fn in [("Load", I["download"], self._theme_load), ("Save as…", I["save"], self._theme_save),
                            ("Delete", I["delete"], self._theme_delete)]:
            b = button(lbl, "ghost" if lbl == "Delete" else None, gl); b.clicked.connect(fn); trow.addWidget(b)
        twk = QWidget(); twk.setLayout(trow); trow.setContentsMargins(0, 0, 0, 0)
        apc.lay.addWidget(setting_row("Theme presets", "Save your palette as a named theme and switch between them.", twk))
        rrc = QHBoxLayout(); rrc.addStretch(1)
        expb = button("Export…", "ghost", I["upload"]); expb.clicked.connect(self._theme_export)
        impb = button("Import…", "ghost", I["download"]); impb.clicked.connect(self._theme_import)
        resetc = button("Reset colors", "ghost", I["undo"]); resetc.clicked.connect(self._reset_colors)
        rrc.addWidget(expb); rrc.addWidget(impb); rrc.addWidget(resetc); apc.lay.addLayout(rrc)
        lay.addWidget(apc)

        hc = Card(padding=22, spacing=10)
        hc.lay.addWidget(card_header(I["keyboard"], "Global hotkeys", "Work even while Roblox is focused.",
                                     C["accent2"]))
        t4 = Toggle(s.hotkeys_enabled)
        t4.toggled.connect(app.set_hotkeys)
        hc.lay.addWidget(setting_row("Enable hotkeys", "", t4))
        hc.lay.addWidget(label("Click a shortcut, then press a new combination. Function keys (F1–F24) are "
                               "supported; each shortcut needs at least one of Ctrl / Alt / Shift / Win.",
                               "SectionHint", wrap=True))
        self.hotkey_edits: dict[str, HotkeyEdit] = {}
        for action, spec, desc in hotkey_defs(s.hotkeys):
            ed = HotkeyEdit(spec, display_spec(spec))
            ed.setMinimumWidth(180)
            ed.changed.connect(lambda newspec, a=action: self._set_hotkey(a, newspec))
            self.hotkey_edits[action] = ed
            hc.lay.addWidget(setting_row(desc, "", ed))
        reset = button("Reset to defaults", "ghost", I["undo"])
        reset.clicked.connect(self._reset_hotkeys)
        rr = QHBoxLayout(); rr.addStretch(1); rr.addWidget(reset)
        hc.lay.addLayout(rr)
        lay.addWidget(hc)

        ac = Card(padding=22, spacing=8)
        ac.lay.addWidget(card_header(I["info"], "About Orbit", "Roblox instance manager · v1.4.0", C["info"]))
        p = label(f"Settings file: {SETTINGS_FILE}", "SectionHint", wrap=True)
        p.setTextInteractionFlags(Qt.TextSelectableByMouse)
        ac.lay.addWidget(p)
        ac.lay.addWidget(label("Orbit is not affiliated with Roblox Corporation. It only moves windows, "
                               "changes process settings and sends keyboard input like you would.",
                               "SectionHint", wrap=True))
        lay.addWidget(ac)
        lay.addStretch(1)

    def _set_refresh_interval(self, v):
        self.app.settings.refresh_interval_hours = float(v)
        self.app.save_settings()
        if getattr(self.app.settings, "auto_refresh_cookies", False):
            self.app.set_auto_refresh(True)  # restart the timer with the new interval

    def _set_start_with_windows(self, on: bool):
        self._save("start_with_windows", bool(on))
        try:
            import sys
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
            if on:
                winreg.SetValueEx(key, "Orbit", 0, winreg.REG_SZ, f'"{sys.executable}"')
            else:
                try:
                    winreg.DeleteValue(key, "Orbit")
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
            self.app.toast("Start with Windows " + ("enabled" if on else "disabled"), "success")
        except Exception as e:
            self.app.toast(f"Couldn't update startup entry: {e}", "warn")

    # ---- engine settings / FastFlags ------------------------------------
    @property
    def _ff(self) -> dict:
        return self.app.settings.fastflags

    def _ff_bool(self, key: str) -> bool:
        return str(self._ff.get(key, "")).lower() in ("true", "1")

    def _ff_int(self, key: str, default: int) -> int:
        try:
            return int(self._ff.get(key, default))
        except (TypeError, ValueError):
            return default

    def _build_engine_card(self, lay, s):
        self._engine_loading = True
        ec = Card(padding=22, spacing=10)
        ec.lay.addWidget(card_header(I["speed"], "Engine settings & FastFlags",
                                     "Tweak the Roblox client's graphics. Orbit writes these to "
                                     "ClientAppSettings.json and they apply on the next launch. Only flags on "
                                     "Roblox's official allowlist actually take effect — the rest are ignored by "
                                     "the client (there's no penalty for setting them).", C["accent2"]))

        self.gfx_api = QComboBox(); self.gfx_api.setFixedWidth(170)
        for lbl, keys in [("Automatic", ()), ("Direct3D 11", ("FFlagDebugGraphicsPreferD3D11",)),
                          ("Vulkan", ("FFlagDebugGraphicsPreferVulkan",)),
                          ("OpenGL", ("FFlagDebugGraphicsPreferOpenGL",))]:
            self.gfx_api.addItem(lbl, keys)
        cur = next((i for i in range(self.gfx_api.count())
                    for k in (self.gfx_api.itemData(i) or ()) if self._ff_bool(k)), 0)
        self.gfx_api.setCurrentIndex(cur)
        self.gfx_api.currentIndexChanged.connect(self._ff_gfx_api)
        ec.lay.addWidget(setting_row("Graphics API", "Rendering backend. Vulkan/D3D11 can boost FPS on some GPUs.",
                                     self.gfx_api))

        self.tex_q = QComboBox(); self.tex_q.setFixedWidth(170)
        for lbl, lvl in [("Automatic", None), ("Lowest (0)", 0), ("Low (1)", 1), ("High (2)", 2), ("Max (3)", 3)]:
            self.tex_q.addItem(lbl, lvl)
        if self._ff_bool("DFFlagTextureQualityOverrideEnabled"):
            self.tex_q.setCurrentIndex(self._ff_int("DFIntTextureQualityOverride", 0) + 1)
        self.tex_q.currentIndexChanged.connect(self._ff_tex_q)
        ec.lay.addWidget(setting_row("Texture quality", "Force a texture detail level.", self.tex_q))

        self.msaa = QComboBox(); self.msaa.setFixedWidth(170)
        for lbl, n in [("Automatic", None), ("Off (1×)", 1), ("2×", 2), ("4×", 4), ("8×", 8)]:
            self.msaa.addItem(lbl, n)
        mv = self._ff.get("FIntDebugForceMSAASamples")
        if mv is not None:
            idx = next((i for i in range(self.msaa.count()) if self.msaa.itemData(i) == self._ff_int("FIntDebugForceMSAASamples", 1)), 0)
            self.msaa.setCurrentIndex(idx)
        self.msaa.currentIndexChanged.connect(self._ff_msaa)
        ec.lay.addWidget(setting_row("Anti-aliasing (MSAA)", "Force a multisampling level.", self.msaa))

        self.rquality = QSpinBox(); self.rquality.setRange(0, 21); self.rquality.setFixedWidth(170)
        self.rquality.setSpecialValueText("Automatic")
        self.rquality.setValue(self._ff_int("DFIntDebugFRMQualityLevelOverride", 0))
        self.rquality.valueChanged.connect(self._ff_rquality)
        ec.lay.addWidget(setting_row("Render quality level", "Overall graphics level 1–21 (0 = automatic). Lower = "
                                     "faster.", self.rquality))

        self.grass = QSpinBox(); self.grass.setRange(-1, 10000); self.grass.setFixedWidth(170)
        self.grass.setSpecialValueText("Automatic"); self.grass.setSuffix(" studs")
        self.grass.setValue(self._ff_int("FIntFRMMaxGrassDistance", -1))
        self.grass.valueChanged.connect(self._ff_grass)
        ec.lay.addWidget(setting_row("Max grass distance", "0 removes grass entirely; -1 (Automatic) leaves it to "
                                     "Roblox.", self.grass))

        self.t_voxel = Toggle(self._ff_bool("DFFlagDebugPauseVoxelizer"))
        self.t_voxel.toggled.connect(lambda v: self._ff_toggle("DFFlagDebugPauseVoxelizer", v))
        ec.lay.addWidget(setting_row("Freeze voxel shadows", "Pauses the voxel shadow baker — cheaper, flatter "
                                     "shadows.", self.t_voxel))
        self.t_sky = Toggle(self._ff_bool("FFlagDebugSkyGray"))
        self.t_sky.toggled.connect(lambda v: self._ff_toggle("FFlagDebugSkyGray", v))
        ec.lay.addWidget(setting_row("Flat gray sky", "Replaces the skybox with plain gray.", self.t_sky))
        self.t_dpi = Toggle(self._ff_bool("DFFlagDisableDPIScale"))
        self.t_dpi.toggled.connect(lambda v: self._ff_toggle("DFFlagDisableDPIScale", v))
        ec.lay.addWidget(setting_row("Disable DPI scaling", "Render at native resolution on high-DPI displays.", self.t_dpi))
        self.t_altenter = Toggle(self._ff_bool("FFlagHandleAltEnterFullscreenManually"))
        self.t_altenter.toggled.connect(lambda v: self._ff_toggle("FFlagHandleAltEnterFullscreenManually", v))
        ec.lay.addWidget(setting_row("Manual Alt+Enter fullscreen", "Handle the fullscreen toggle manually (fixes "
                                     "some multi-monitor setups).", self.t_altenter))

        ec.lay.addWidget(hline())
        # profiles
        self.ff_profiles = QComboBox(); self.ff_profiles.setMinimumWidth(170)
        self._reload_profiles()
        prow = QHBoxLayout(); prow.setSpacing(8)
        prow.addWidget(self.ff_profiles, 1)
        bload = button("Load", None, I["download"]); bload.clicked.connect(self._ff_load_profile)
        bsave = button("Save as…", None, I["save"]); bsave.clicked.connect(self._ff_save_profile)
        bdel = button("Delete", "ghost", I["delete"]); bdel.clicked.connect(self._ff_delete_profile)
        for b in (bload, bsave, bdel):
            prow.addWidget(b)
        pwk = QWidget(); pwk.setLayout(prow); prow.setContentsMargins(0, 0, 0, 0)
        ec.lay.addWidget(setting_row("Flag profiles", "Save the current flags as a named preset and switch between "
                                     "them.", pwk))

        brow = QHBoxLayout(); brow.setSpacing(8); brow.addStretch(1)
        braw = button("Advanced: raw editor…", "ghost", I["edit"]); braw.clicked.connect(self._ff_raw_editor)
        bapply = button("Apply to Roblox", "primary", I["check"]); bapply.clicked.connect(self._engine_apply)
        brow.addWidget(braw); brow.addWidget(bapply)
        ec.lay.addLayout(brow)
        lay.addWidget(ec)
        self._engine_loading = False

    # --- engine control handlers (no file write; Apply does that) ---
    def _ff_gfx_api(self, _i):
        if self._engine_loading:
            return
        for k in ("FFlagDebugGraphicsPreferD3D11", "FFlagDebugGraphicsPreferVulkan", "FFlagDebugGraphicsPreferOpenGL"):
            self._ff.pop(k, None)
        for k in (self.gfx_api.currentData() or ()):
            self._ff[k] = "True"
        self.app.save_settings()

    def _ff_tex_q(self, _i):
        if self._engine_loading:
            return
        lvl = self.tex_q.currentData()
        if lvl is None:
            self._ff.pop("DFFlagTextureQualityOverrideEnabled", None)
            self._ff.pop("DFIntTextureQualityOverride", None)
        else:
            self._ff["DFFlagTextureQualityOverrideEnabled"] = "True"
            self._ff["DFIntTextureQualityOverride"] = str(lvl)
        self.app.save_settings()

    def _ff_msaa(self, _i):
        if self._engine_loading:
            return
        n = self.msaa.currentData()
        if n is None:
            self._ff.pop("FIntDebugForceMSAASamples", None)
        else:
            self._ff["FIntDebugForceMSAASamples"] = str(n)
        self.app.save_settings()

    def _ff_rquality(self, v):
        if self._engine_loading:
            return
        if v <= 0:
            self._ff.pop("DFIntDebugFRMQualityLevelOverride", None)
        else:
            self._ff["DFIntDebugFRMQualityLevelOverride"] = str(v)
        self.app.save_settings()

    def _ff_grass(self, v):
        if self._engine_loading:
            return
        if v < 0:
            self._ff.pop("FIntFRMMaxGrassDistance", None)
            self._ff.pop("FIntFRMMinGrassDistance", None)
        else:
            self._ff["FIntFRMMaxGrassDistance"] = str(v)
            self._ff["FIntFRMMinGrassDistance"] = str(min(v, self._ff_int("FIntFRMMinGrassDistance", 0)))
        self.app.save_settings()

    def _ff_toggle(self, key: str, on: bool):
        if self._engine_loading:
            return
        if on:
            self._ff[key] = "True"
        else:
            self._ff.pop(key, None)
        self.app.save_settings()

    def _engine_apply(self):
        n, msg = apply_fastflags(self._ff)
        self.app.log("success" if n else "warn", msg)
        self.app.toast(msg, "success" if n else "warn")

    def _engine_resync(self):
        """Rebuild every control from the current flag dict (after loading a profile
        or the raw editor)."""
        self._engine_loading = True
        cur = next((i for i in range(self.gfx_api.count())
                    for k in (self.gfx_api.itemData(i) or ()) if self._ff_bool(k)), 0)
        self.gfx_api.setCurrentIndex(cur)
        self.tex_q.setCurrentIndex(self._ff_int("DFIntTextureQualityOverride", 0) + 1
                                   if self._ff_bool("DFFlagTextureQualityOverrideEnabled") else 0)
        midx = next((i for i in range(self.msaa.count())
                     if self.msaa.itemData(i) == self._ff.get("FIntDebugForceMSAASamples")
                     and self._ff.get("FIntDebugForceMSAASamples") is not None), 0)
        if "FIntDebugForceMSAASamples" in self._ff:
            midx = next((i for i in range(self.msaa.count())
                         if self.msaa.itemData(i) == self._ff_int("FIntDebugForceMSAASamples", 1)), 0)
        self.msaa.setCurrentIndex(midx)
        self.rquality.setValue(self._ff_int("DFIntDebugFRMQualityLevelOverride", 0))
        self.grass.setValue(self._ff_int("FIntFRMMaxGrassDistance", -1))
        self.t_voxel.setChecked(self._ff_bool("DFFlagDebugPauseVoxelizer"))
        self.t_sky.setChecked(self._ff_bool("FFlagDebugSkyGray"))
        self.t_dpi.setChecked(self._ff_bool("DFFlagDisableDPIScale"))
        self.t_altenter.setChecked(self._ff_bool("FFlagHandleAltEnterFullscreenManually"))
        # keep the FPS spin (on the Performance page) consistent next time it opens
        self._engine_loading = False

    def _reload_profiles(self):
        self.ff_profiles.blockSignals(True)
        self.ff_profiles.clear()
        names = sorted(self.app.settings.fastflag_profiles.keys())
        if names:
            self.ff_profiles.addItems(names)
        else:
            self.ff_profiles.addItem("— no saved profiles —")
        self.ff_profiles.blockSignals(False)

    def _ff_save_profile(self):
        name, ok = QInputDialog.getText(self, "Save flag profile", "Profile name:")
        name = (name or "").strip()
        if not ok or not name:
            return
        self.app.settings.fastflag_profiles[name] = dict(self._ff)
        self.app.save_settings()
        self._reload_profiles()
        self.ff_profiles.setCurrentText(name)
        self.app.toast(f"Saved profile “{name}”", "success")

    def _ff_load_profile(self):
        name = self.ff_profiles.currentText()
        prof = self.app.settings.fastflag_profiles.get(name)
        if not prof:
            self.app.toast("No profile selected", "warn")
            return
        self.app.settings.fastflags = dict(prof)
        self.app.save_settings()
        self._engine_resync()
        self.app.toast(f"Loaded “{name}” — click Apply to Roblox to write it", "info")

    def _ff_delete_profile(self):
        name = self.ff_profiles.currentText()
        if name in self.app.settings.fastflag_profiles:
            del self.app.settings.fastflag_profiles[name]
            self.app.save_settings()
            self._reload_profiles()
            self.app.toast(f"Deleted “{name}”", "info")

    def _ff_raw_editor(self):
        dlg = FastFlagEditorDialog(self, dict(self._ff))
        if dlg.exec() == QDialog.Accepted:
            new = dlg.result_flags()
            if new is not None:
                self.app.settings.fastflags = new
                self.app.save_settings()
                self._engine_resync()
                self.app.toast("Flags updated — click Apply to Roblox to write them", "info")

    def _pick_color(self, key: str):
        col = QColorDialog.getColor(QColor(C.get(key, "#ffffff")), self, f"Pick the “{key}” color")
        if not col.isValid():
            return
        hexv = col.name()
        tc = dict(getattr(self.app.settings, "theme_colors", {}))
        tc[key] = hexv
        self.app.settings.theme_colors = tc
        self.app.save_settings()
        C[key] = hexv
        apply_overrides(tc)
        self._swatches[key].setStyleSheet(f"background:{hexv}; border:1px solid {C['border']}; border-radius:6px;")
        self._reapply_style()

    def _reset_colors(self):
        self.app.settings.theme_colors = {}
        self.app.save_settings()
        reset_colors()
        for k, sw in self._swatches.items():
            sw.setStyleSheet(f"background:{C[k]}; border:1px solid {C['border']}; border-radius:6px;")
        self._reapply_style()

    def _reapply_style(self):
        from PySide6.QtWidgets import QApplication
        inst = QApplication.instance()
        if inst:
            inst.setStyleSheet(stylesheet())
        self.app.toast("Colors updated — restart Orbit to recolor everything", "info")

    def _refresh_swatches(self):
        for k, sw in self._swatches.items():
            sw.setStyleSheet(f"background:{C[k]}; border:1px solid {C['border']}; border-radius:6px;")

    def _apply_theme_colors(self, colors: dict):
        self.app.settings.theme_colors = dict(colors)
        self.app.save_settings()
        reset_colors()
        apply_overrides(colors)
        self._refresh_swatches()
        self._reapply_style()

    def _reload_theme_presets(self):
        self.theme_presets.blockSignals(True)
        self.theme_presets.clear()
        names = sorted(self.app.settings.theme_presets.keys())
        self.theme_presets.addItems(names or ["— no saved themes —"])
        self.theme_presets.blockSignals(False)

    def _theme_save(self):
        name, ok = QInputDialog.getText(self, "Save theme", "Theme name:")
        name = (name or "").strip()
        if not ok or not name:
            return
        self.app.settings.theme_presets[name] = dict(getattr(self.app.settings, "theme_colors", {}))
        self.app.save_settings()
        self._reload_theme_presets()
        self.theme_presets.setCurrentText(name)
        self.app.toast(f"Saved theme “{name}”", "success")

    def _theme_load(self):
        name = self.theme_presets.currentText()
        colors = self.app.settings.theme_presets.get(name)
        if colors is None:
            self.app.toast("No theme selected", "warn")
            return
        self._apply_theme_colors(colors)

    def _theme_delete(self):
        name = self.theme_presets.currentText()
        if name in self.app.settings.theme_presets:
            del self.app.settings.theme_presets[name]
            self.app.save_settings()
            self._reload_theme_presets()
            self.app.toast(f"Deleted “{name}”", "info")

    def _theme_export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export theme", "orbit-theme.json", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(getattr(self.app.settings, "theme_colors", {}), f, indent=2)
            self.app.toast("Theme exported", "success")
        except OSError as e:
            self.app.toast(f"Export failed: {e}", "error")

    def _theme_import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import theme", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                colors = json.load(f)
            if not isinstance(colors, dict):
                raise ValueError("not a theme file")
            valid_keys = {k for _l, k in EDITABLE_COLORS}
            colors = {k: v for k, v in colors.items() if k in valid_keys and isinstance(v, str)}
            self._apply_theme_colors(colors)
        except Exception as e:
            self.app.toast(f"Import failed: {e}", "error")

    def _set_hotkey(self, action: str, spec: str):
        hk = dict(self.app.settings.hotkeys)
        hk[action] = spec
        self.app.settings.hotkeys = hk
        self.app.save_settings()
        self.app.apply_hotkeys()
        self.hotkey_edits[action].set_display(spec, display_spec(spec))
        self.app.toast(f"Shortcut set to {display_spec(spec)}", "success")

    def _reset_hotkeys(self):
        self.app.settings.hotkeys = {}
        self.app.save_settings()
        self.app.apply_hotkeys()
        for action, spec, _desc in hotkey_defs({}):
            ed = self.hotkey_edits.get(action)
            if ed:
                ed.set_display(spec, display_spec(spec))
        self.app.toast("Hotkeys reset to defaults", "info")

    def _names(self, v: bool):
        self.app.manager.resolve_usernames = v
        self._save("resolve_usernames", v)

    def _save(self, key: str, v):
        setattr(self.app.settings, key, v)
        self.app.save_settings()

"""Render a 26-instance screenshot, plus a copy where every instance is hidden
and marked with a white outline. Uses made-up demo instances only.

Usage: python tools/make_screenshots_many.py docs/screenshots
"""
import os
import random
import sys
import time

sys.path.insert(0, os.getcwd())
from orbit import win32 as w

w.enable_dpi_awareness()
from orbit import extras

extras.Settings.save = lambda self: None  # never touch the real settings file
extras.Settings.load = classmethod(lambda cls: cls(multi_instance=True, hotkeys_enabled=True))

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from orbit.instances import InstanceManager, RobloxInstance

InstanceManager.refresh = lambda self: ([], [])  # no real detection
import orbit.ui.pages as _pages

_pages.SETTINGS_FILE = r"%APPDATA%\Orbit\settings.json"
from orbit.ui.main_window import MainWindow
from orbit.ui.pages import InstanceCard
from orbit.ui.theme import display_font, stylesheet, ui_font

N = 26
USERS = ["NovaRunner", "Builder_Mika", "PixelPanda_Alt", "FarmBot_01", "FarmBot_02", "FarmBot_03",
         "QuietOtter", "LunaByte", "Sk8rFox", "CometKid", "MossyMango", "TurboTaco", "AltAccount7",
         "BrickWizard", "ZeroGravityZed", "CloudHopper", "MapleMoth", "NeonNoodle", "ByteBadger",
         "FarmBot_04", "FarmBot_05", "GlitchGecko", "VelvetVolt", "RocketRaccoon_", "SnowySprout",
         "AltAccount12"]
GAMES = ["Tycoon Sandbox", "Obby Tower 2", "Fishing Simulator X", "Idle Mining Co.", "Pet Hatchery",
         "Lumber Valley", "Skyblock Isles", "Racing League", "Bakery Tycoon"]
RES = [(800, 600), (640, 480), (1024, 576), (800, 600), (1280, 720)]

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
rnd = random.Random(7)
app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setFont(QFont(ui_font(), 10))
app.setStyleSheet(stylesheet())

# Dummy top-level windows stand in for Roblox clients, parked far off-screen.
dummies = []
for k in range(N):
    d = QWidget()
    d.setWindowTitle(f"demo{k}")
    d.resize(*RES[k % len(RES)])
    d.move(-9000 - (k % 5) * 1400, -9000 - (k // 5) * 900)
    d.show()
    dummies.append(d)
app.processEvents()

win = MainWindow()
win.resize(1940, 1200)
win.show()
now = time.time()
m = win.manager
for k in range(N):
    inst = RobloxInstance(pid=40000 + k * 137, hwnd=int(dummies[k].winId()), exe="RobloxPlayerBeta.exe",
                          started=now - rnd.randint(900, 9000), index=k + 1)
    inst.username, inst.game_name = USERS[k], GAMES[k % len(GAMES)]
    inst.cpu, inst.mem_mb = rnd.uniform(0.4, 3.2), rnd.uniform(620, 1350)
    inst.interactions = rnd.randint(3, 14)
    inst.last_interaction = now - rnd.randint(40, 400)
    m.instances[inst.pid] = inst
    win.cards[inst.pid] = InstanceCard(win, inst)
win.p_instances.set_cards([win.cards[i.pid] for i in m.all()])
win.p_afk.rebuild_rows()
win.nav_count.setText(str(N))
win.engine.cycles, win.engine.last_cycle = 9, now - 120
win.engine.enabled, win.engine.next_run = True, now + 7 * 60 + 41


def full_grab(path: str, outline: bool = False):
    """Grab the window with the instances page expanded to its full height."""
    page = win.p_instances
    sa = page.findChild(_pages.QScrollArea)
    inner = sa.widget()
    for _ in range(8):  # grow until the whole page fits without scrolling
        app.processEvents()
        extra = inner.sizeHint().height() - sa.viewport().height()
        if extra <= 0:
            break
        win.resize(win.width(), win.height() + extra + 4)
    app.processEvents()
    img = win.grab().toImage()
    if outline:
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        dpr = img.devicePixelRatio()
        pen = QPen(QColor(255, 255, 255, 235), 2.5)
        pen.setStyle(Qt.DashLine)
        pen.setDashPattern([6, 4])
        for card in win.cards.values():
            tl = card.mapTo(win, QPoint(0, 0))
            r = QRectF(tl.x() + 1, tl.y() + 1, card.width() - 2, card.height() - 2)
            p.fillRect(QRectF(tl.x(), tl.y(), card.width(), card.height()), QColor(10, 12, 17, 120))
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 16, 16)
            # "HIDDEN" tag on the outline
            f = QFont(display_font())
            f.setPixelSize(11)
            f.setBold(True)
            f.setLetterSpacing(QFont.AbsoluteSpacing, 1.4)
            p.setFont(f)
            tag = QRectF(r.right() - 92, r.bottom() - 12, 74, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("white"))
            p.drawRoundedRect(tag, 11, 11)
            p.setPen(QColor("#0A0C11"))
            p.drawText(tag, Qt.AlignCenter, "HIDDEN")
        p.end()
    img.save(path)


def step1():
    win.nav_buttons[0].click()
    win._tick()
    QTimer.singleShot(600, lambda: (full_grab(f"{out}/instances-26.png"), step2()))


def step2():
    m.hide()  # hides the dummy windows, exactly like "Hide all"
    win.p_activity.add("info", f"Hid {N} instance(s)")
    win._tick()
    QTimer.singleShot(600, lambda: (full_grab(f"{out}/instances-26-hidden.png", outline=True), done()))


def done():
    win.engine.shutdown()
    os._exit(0)


QTimer.singleShot(1200, step1)
app.exec()

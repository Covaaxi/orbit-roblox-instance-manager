"""Render README screenshots with made-up demo instances (never a real Roblox client).

Usage: python tools/make_screenshots.py docs/screenshots
"""
import sys, os, time
sys.path.insert(0, os.getcwd())
from orbit import win32 as w; w.enable_dpi_awareness()
from orbit import extras, accounts
extras.Settings.save = lambda self: None            # never touch the real settings file
extras.Settings.load = classmethod(lambda cls: cls(multi_instance=True, hotkeys_enabled=True))
accounts.AccountStore.load = lambda self: None      # never read the real accounts file
accounts.AccountStore.save = lambda self: None
accounts.RobloxWeb.thumbnail_url = lambda self, uid: None   # no network for demo avatars
accounts.RobloxWeb.presence = lambda self, ids, cookie: {}  # keep the injected demo presence
from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QWidget
from orbit.instances import InstanceManager, RobloxInstance
InstanceManager.refresh = lambda self: ([], [])     # no real detection
import orbit.ui.pages as _pages
_pages.SETTINGS_FILE = r'%APPDATA%\Orbit\settings.json'
from orbit.ui.main_window import MainWindow
from orbit.ui.pages import InstanceCard
from orbit.accounts import Account
from orbit.ui.theme import stylesheet, ui_font

out = sys.argv[1]
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setFont(QFont(ui_font(), 10)); app.setStyleSheet(stylesheet())

# dummy windows standing in for Roblox clients, parked off-screen
dummies = []
for k, (cw, ch) in enumerate([(1280, 720), (800, 600), (800, 600), (1, 1)]):
    d = QWidget(); d.setWindowTitle(f"demo{k}"); d.resize(cw, ch); d.move(-6000 - k * 1500, -6000); d.show()
    dummies.append(d)
app.processEvents()

win = MainWindow(); win.resize(1320, 860); win.show()
now = time.time()
demo = [
    ("NovaRunner", "Tycoon Sandbox", 2.4, 1184, 3720, 7, None),
    ("Builder_Mika", "Obby Tower 2", 1.9, 1027, 2410, 6, None),
    ("PixelPanda_Alt", "Fishing Simulator X", 1.1, 862, 1890, 5, "hidden"),
    ("Farm Account 4", "Idle Mining Co.", 0.3, 410, 960, 4, "tiny"),
]
m = win.manager
for k, (user, game, cpu, mem, up, pokes, st) in enumerate(demo):
    d = dummies[k]
    inst = RobloxInstance(pid=40000 + k * 1111, hwnd=int(d.winId()), exe="RobloxPlayerBeta.exe",
                          started=now - up, index=k + 1)
    inst.username, inst.game_name, inst.place_id = user, game, str(1000000 + k)
    inst.cpu, inst.mem_mb, inst.interactions = cpu, mem, pokes
    inst.last_interaction = now - (95 + k * 40)
    if st == "hidden":
        w.show(inst.hwnd, w.SW_HIDE); inst.hidden = True
    if st == "tiny":
        m.set_tiny([inst]); inst.render_saver = True; inst.efficiency = True
    if k == 3:
        inst.include_afk = False
    m.instances[inst.pid] = inst
    win.cards[inst.pid] = InstanceCard(win, inst)
win.p_instances.set_cards([win.cards[i.pid] for i in m.all()])
win.p_afk.rebuild_rows()
win.nav_count.setText(str(len(demo)))
win.engine.cycles = 6
win.engine.last_cycle = now - 95
win.engine.enabled = True
win.engine.next_run = now + 6 * 60 + 23
win.p_activity.list.clear()
for lvl, msg in [("info", "Orbit started – scanning for Roblox clients"),
                 ("info", "Found NovaRunner (PID 40000)"), ("info", "Found Builder_Mika (PID 41111)"),
                 ("info", "Found PixelPanda_Alt (PID 42222)"), ("info", "Found Farm Account 4 (PID 43333)"),
                 ("success", "Auto interaction enabled – every 10 min"),
                 ("info", "Hid 1 instance(s)"),
                 ("info", "3D rendering disabled (render saver) on 1 instance(s)"),
                 ("success", "Scheduled interaction: 3/3 instance(s) poked"),
                 ("warn", "Farm Account 4 excluded from anti-AFK")]:
    win.p_activity.add(lvl, msg)
win.p_perf.sync_toggles()

# made-up demo accounts (no real IDs, cookies or games)
demo_accts = [
    ("300100200", "NovaRunner", "Main", "Primary account — trading hub", now - 60 * 8, "920587237", 2, "Tycoon Sandbox", "Mains"),
    ("300100201", "Builder_Mika", "Builder", "Studio & building tests", now - 3600 * 5, "606849621", 1, "", "Mains"),
    ("300100202", "FarmBot_01", "Farm 1", "afk coin farm", now - 86400 * 2, "", 0, "", "Farm"),
    ("300100203", "PixelPanda_Alt", "", "", now - 60 * 40, "537413528", 2, "Obby Tower 2", "Farm"),
    ("300100204", "QuietOtter", "Scout", "scouting alt", 0, "", 0, "", "Trading"),
    ("300100205", "LunaByte", "Trader", "limiteds trader", now - 3600 * 30, "2753915549", 1, "", "Trading"),
]
for uid, user, alias, desc, last, place, ptype, loc, group in demo_accts:
    a = Account(user_id=uid, username=user, display_name=user, cookie="x" * 320,
                alias=alias, description=desc, last_used=last, last_place_id=place, group=group)
    win.store.accounts[uid] = a
    if ptype:
        win.presence[uid] = {"userId": int(uid), "userPresenceType": ptype, "lastLocation": loc}
win.refresh_accounts_ui()

names = ["instances", "accounts", "antiafk", "performance", "activity", "settings"]
def snap(i=0):
    if i < len(names):
        win.nav_buttons[i].click(); win._tick()
        QTimer.singleShot(500, lambda: (win.grab().save(f"{out}/{names[i]}.png"), snap(i + 1)))
    else:
        win.engine.shutdown(); os._exit(0)
QTimer.singleShot(1200, snap)
app.exec()

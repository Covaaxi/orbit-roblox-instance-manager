"""Main window: sidebar navigation, page stack, tray icon and glue code."""
from __future__ import annotations

import ctypes
import threading
import time

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QStackedWidget, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from .. import accounts as accts
from .. import win32 as w
from ..accounts import Account, CaptchaRequired
from ..antiafk import AntiAFKEngine
from ..extras import HotkeyThread, MultiInstance, Settings, build_hotkeys
from ..instances import InstanceManager, RobloxInstance
from .accounts_page import AccountsPage
from .pages import (ActivityPage, AfkPage, InstanceCard, InstancesPage, PerformancePage,
                    SettingsPage)
from .theme import C, I, icon_font
from .widgets import Logo, ToastHost, icon_label, label, logo_icon


class Bridge(QObject):
    """Thread-safe hop from worker threads back to the GUI thread."""
    log = Signal(str, str)
    scanned = Signal(object, object)
    cycle_start = Signal()
    cycle_end = Signal(int, int)
    hotkey = Signal(str)
    toast = Signal(str, str)
    accounts = Signal()
    acct_login = Signal(object, str)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Orbit — Roblox Manager")
        self.setWindowIcon(logo_icon())
        self.resize(1320, 860)
        self.setMinimumSize(1060, 700)

        self.bridge = Bridge()
        self.bridge.log.connect(self._on_log)
        self.bridge.scanned.connect(self._on_scanned)
        self.bridge.cycle_start.connect(lambda: self.toast("Interacting with instances…", "info"))
        self.bridge.cycle_end.connect(self._on_cycle_end)
        self.bridge.hotkey.connect(self._on_hotkey)
        self.bridge.toast.connect(self.toast)
        self.bridge.accounts.connect(self.refresh_accounts_ui)
        self.bridge.acct_login.connect(self._on_login_result)

        self.settings = Settings.load()
        s = self.settings
        self.manager = InstanceManager(logger=self.bridge.log.emit)
        self.manager.labels = dict(s.labels)
        self.manager.afk_excluded = set(s.afk_excluded)
        self.manager.resolve_usernames = s.resolve_usernames

        self.engine = AntiAFKEngine(self.manager, self.bridge.log.emit)
        self.engine.interval_min = s.afk_interval_min
        self.engine.jitter_sec = s.afk_jitter_sec
        self.engine.action = s.afk_action
        self.engine.custom_key = s.afk_custom_key
        self.engine.wait_for_user_idle = s.afk_wait_user_idle
        self.engine.stealth = s.afk_stealth
        self.engine.restore_focus = s.afk_restore_focus
        self.engine.on_cycle_start = self.bridge.cycle_start.emit
        self.engine.on_cycle_end = self.bridge.cycle_end.emit

        self.store = accts.AccountStore(logger=self.bridge.log.emit)
        self.presence: dict[str, dict] = {}
        self._presence_counter = 0
        self._login_busy = False

        self.multi = MultiInstance()
        self.hotkeys: HotkeyThread | None = None
        self.cards: dict[int, InstanceCard] = {}
        self._scanning = False
        self._quitting = False

        self._build()
        self.toasts = ToastHost(self.centralWidget())
        self._build_tray()

        if s.multi_instance:
            self.set_multi(True, quiet=True)
        if s.hotkeys_enabled:
            self.set_hotkeys(True, quiet=True)
        if s.always_on_top:
            self.set_on_top(True)
        if s.afk_enabled:
            self.engine.set_enabled(True)
        self.p_perf.sync_toggles()

        self.scan_timer = QTimer(self)
        self.scan_timer.timeout.connect(self.rescan)
        self.scan_timer.start(int(s.scan_interval_sec * 1000))
        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._tick)
        self.ui_timer.start(500)
        self.log("info", "Orbit started – scanning for Roblox clients")
        self.store.load()
        self.refresh_accounts_ui()
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._auto_refresh_tick)
        if getattr(s, "auto_refresh_cookies", False):
            self.refresh_timer.start(int(max(1.0, s.refresh_interval_hours) * 3600 * 1000))
        QTimer.singleShot(50, self.rescan)
        QTimer.singleShot(800, self.refresh_presence)

    # ------------------------------------------------------------------ layout
    def _build(self):
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(232)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 22, 16, 18)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        brand.addWidget(Logo(36))
        bcol = QVBoxLayout()
        bcol.setSpacing(0)
        t = label("Orbit")
        t.setStyleSheet("font-size: 18px; font-weight: 700;")
        bcol.addWidget(t)
        bcol.addWidget(label("Roblox Manager", "SectionHint"))
        brand.addLayout(bcol, 1)
        sl.addLayout(brand)
        sl.addSpacing(22)
        sl.addWidget(label("  MENU", "MetricLabel"))
        sl.addSpacing(4)

        self.stack = QStackedWidget()
        self.p_instances = InstancesPage(self)
        self.p_accounts = AccountsPage(self)
        self.p_afk = AfkPage(self)
        self.p_perf = PerformancePage(self)
        self.p_activity = ActivityPage(self)
        self.p_settings = SettingsPage(self)
        self.nav = QButtonGroup(self)
        self.nav_buttons: list[QPushButton] = []
        for k, (glyph, text, page) in enumerate([
            (I["game"], "Instances", self.p_instances),
            (I["people"], "Accounts", self.p_accounts),
            (I["timer"], "Anti-AFK", self.p_afk),
            (I["speed"], "Performance", self.p_perf),
            (I["history"], "Activity", self.p_activity),
            (I["settings"], "Settings", self.p_settings),
        ]):
            self.stack.addWidget(page)
            b = QPushButton()
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setFixedHeight(40)
            b.setCursor(Qt.PointingHandCursor)
            bl = QHBoxLayout(b)
            bl.setContentsMargins(12, 0, 12, 0)
            bl.setSpacing(12)
            ic = icon_label(glyph, 15)
            ic.setAttribute(Qt.WA_TransparentForMouseEvents)
            tx = label(text)
            tx.setAttribute(Qt.WA_TransparentForMouseEvents)
            tx.setStyleSheet("font-weight: 500; background: transparent;")
            bl.addWidget(ic)
            bl.addWidget(tx, 1)
            if text in ("Instances", "Accounts"):
                badge = label("0")
                badge.setAttribute(Qt.WA_TransparentForMouseEvents)
                badge.setStyleSheet(f"background: {C['surface3']}; border-radius: 9px; padding: 1px 8px;"
                                    f"font-size: 11px; font-weight: 700; color: {C['text2']};")
                bl.addWidget(badge)
                if text == "Instances":
                    self.nav_count = badge
                else:
                    self.nav_count_acct = badge
            b.clicked.connect(lambda _=False, i=k: self.stack.setCurrentIndex(i))
            self.nav.addButton(b, k)
            self.nav_buttons.append(b)
            sl.addWidget(b)
        self.nav_buttons[0].setChecked(True)
        sl.addStretch(1)

        # sidebar status card
        self.side_status = QWidget()
        self.side_status.setStyleSheet(f"background: {C['surface']}; border: 1px solid {C['border']};"
                                       "border-radius: 12px;")
        ss = QVBoxLayout(self.side_status)
        ss.setContentsMargins(14, 12, 14, 12)
        ss.setSpacing(6)
        self.st_afk = label("")
        self.st_multi = label("")
        self.st_hot = label("")
        for x in (self.st_afk, self.st_multi, self.st_hot):
            x.setStyleSheet("border: none; background: transparent; font-size: 12px;")
            ss.addWidget(x)
        sl.addWidget(self.side_status)

        h.addWidget(side)
        h.addWidget(self.stack, 1)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(logo_icon(), self)
        self.tray.setToolTip("Orbit — Roblox Manager")
        m = QMenu()
        m.addAction("Open Orbit", self._show_from_tray)
        m.addSeparator()
        m.addAction("Interact with all now", lambda: self.interact(None))
        self.tray_afk = m.addAction("Pause auto interaction", lambda: self.set_afk_enabled(not self.engine.enabled))
        m.addSeparator()
        m.addAction("Show all", lambda: self.act("show"))
        m.addAction("Hide all", lambda: self.act("hide"))
        m.addAction("Minimize all", lambda: self.act("minimize"))
        m.addAction("Return all to default", lambda: self.act("defaults"))
        m.addSeparator()
        m.addAction("Quit Orbit", self.quit)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: self._show_from_tray() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def _show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------------ dark title bar
    def showEvent(self, e):
        super().showEvent(e)
        try:
            hwnd = int(self.winId())
            val = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
            # Windows 11 caption colour (BGR)
            col = ctypes.c_int(0x00110C0A)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(col), ctypes.sizeof(col))
        except Exception:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "toasts"):
            self.toasts.layout()

    def closeEvent(self, e):
        if self.settings.minimize_to_tray and not self._quitting and self.tray.isVisible():
            e.ignore()
            self.hide()
            if not getattr(self, "_tray_hint", False):
                self.tray.showMessage("Orbit is still running",
                                      "Anti-AFK keeps working in the background. Right-click the tray icon to quit.",
                                      QSystemTrayIcon.Information, 4000)
                self._tray_hint = True
            return
        self._shutdown()
        e.accept()
        QApplication.quit()

    def quit(self):
        self._quitting = True
        self._shutdown()
        QApplication.quit()

    def _shutdown(self):
        self.save_settings()
        self.engine.shutdown()
        if self.hotkeys:
            self.hotkeys.stop()
        self.multi.disable()
        self.tray.hide()

    # ------------------------------------------------------------------ helpers used by pages
    def log(self, level: str, msg: str):
        self.p_activity.add(level, msg)

    def _on_log(self, level: str, msg: str):
        self.log(level, msg)
        if level == "error":
            self.toast(msg, "error")

    def toast(self, msg: str, level: str = "info"):
        self.toasts.show(msg, level)

    def save_settings(self):
        s = self.settings
        s.labels = dict(self.manager.labels)
        s.afk_excluded = sorted(self.manager.afk_excluded)
        s.afk_enabled = self.engine.enabled
        try:
            s.save()
        except OSError as e:
            self.log("error", f"Could not save settings: {e}")

    # ------------------------------------------------------------------ scanning
    def rescan(self):
        if self._scanning:
            return
        self._scanning = True

        def work():
            try:
                added, removed = self.manager.refresh()
            except Exception as e:  # pragma: no cover
                added, removed = [], []
                self.bridge.log.emit("error", f"Scan failed: {e}")
            self.bridge.scanned.emit(added, removed)

        threading.Thread(target=work, daemon=True).start()

    def _on_scanned(self, added: list[RobloxInstance], removed: list[RobloxInstance]):
        self._scanning = False
        if not added and not removed and len(self.cards) == len(self.manager.instances):
            return
        for inst in removed:
            card = self.cards.pop(inst.pid, None)
            if card:
                card.setParent(None)
                card.deleteLater()
        for inst in added:
            self.cards[inst.pid] = InstanceCard(self, inst)
            if self.p_perf.auto_render.isChecked():
                self.manager.set_render_saver(True, [inst])
        if added:
            names = ", ".join(i.display_name for i in added)
            self.toast(f"Found {names}", "success")
        if removed:
            self.toast(f"{len(removed)} instance(s) closed", "warn")
        ordered = [self.cards[i.pid] for i in self.manager.all() if i.pid in self.cards]
        self.p_instances.set_cards(ordered)
        self.p_afk.rebuild_rows()
        self.nav_count.setText(str(len(ordered)))
        self.tray.setToolTip(f"Orbit — {len(ordered)} Roblox instance(s)")

    def set_scan_interval(self, sec: float):
        self.settings.scan_interval_sec = sec
        self.scan_timer.setInterval(int(sec * 1000))
        self.save_settings()

    # ------------------------------------------------------------------ actions
    def act(self, action: str, targets=None, *args):
        m = self.manager
        n_before = len(m.all()) if targets is None else len(targets)
        if n_before == 0:
            self.toast("No Roblox instances found", "warn")
            return
        fn = {
            "show": lambda: m.show(targets),
            "hide": lambda: m.hide(targets),
            "minimize": lambda: m.minimize(targets),
            "maximize": lambda: m.maximize(targets),
            "restore_window": lambda: (m.leave_tiny(targets), m.restore(targets))[1],
            "tile": lambda: m.tile(targets, cell=(args[0], args[1]) if len(args) >= 2 else None),
            "cascade": lambda: m.cascade(targets),
            "tiny": lambda: m.set_tiny(targets),
            "resolution": lambda: m.set_resolution(args[0], args[1], targets),
            "render_on": lambda: m.set_render_saver(True, targets),
            "render_off": lambda: m.set_render_saver(False, targets),
            "eco_on": lambda: m.set_efficiency(True, targets),
            "eco_off": lambda: m.set_efficiency(False, targets),
            "priority": lambda: m.set_priority(args[0], targets),
            "trim": lambda: m.trim_memory(targets),
            "defaults": lambda: m.restore_defaults(targets),
            "focus": lambda: int(m.focus(targets[0])),
        }[action]
        n = fn()
        words = {
            "show": "Shown", "hide": "Hidden", "minimize": "Minimized", "maximize": "Maximized",
            "restore_window": "Restored", "tile": "Tiled", "cascade": "Cascaded", "tiny": "Shrunk to 1×1",
            "render_on": "3D rendering disabled", "render_off": "3D rendering enabled",
            "eco_on": "Efficiency mode on", "eco_off": "Efficiency mode off", "priority": "Priority set",
            "trim": "Memory trimmed", "defaults": "Returned to default", "focus": "Focused",
        }
        if action != "focus":
            self.toast(f"{words[action]} · {n} instance(s)", "success" if n else "warn")
        if action in ("render_on", "render_off", "eco_on", "eco_off", "defaults"):
            self.p_perf.sync_toggles()
        self._tick()

    def interact(self, targets: list[RobloxInstance] | None):
        if not self.manager.all():
            self.toast("No Roblox instances found", "warn")
            return
        self.engine.run_now(targets)

    # ------------------------------------------------------------------ accounts
    def refresh_accounts_ui(self):
        self.p_accounts.rebuild()
        self.p_accounts.tick()
        if hasattr(self, "nav_count_acct"):
            self.nav_count_acct.setText(str(len(self.store.all())))

    def account_status(self, acc: Account) -> str:
        if not acc.valid:
            return "invalid"
        p = self.presence.get(acc.user_id)
        if p and p.get("userPresenceType") == 2:
            return "ingame"
        if self.is_running_locally(acc):
            return "running"
        if p:
            return {1: "online", 3: "studio", 0: "offline"}.get(p.get("userPresenceType"), "offline")
        return "unknown"

    def presence_location(self, acc: Account) -> str:
        p = self.presence.get(acc.user_id) or {}
        return p.get("lastLocation", "") if p.get("userPresenceType") == 2 else ""

    def is_running_locally(self, acc: Account) -> bool:
        return any(i.user_id == acc.user_id for i in self.manager.all())

    def refresh_presence(self):
        accs = self.store.all()
        cookie = next((a.cookie for a in accs if a.cookie and a.valid), "")
        if not cookie or not accs:
            return

        def work():
            try:
                pres = self.store.web.presence([a.user_id for a in accs], cookie)
                self.presence.update(pres)
            except Exception:
                pass
            self.bridge.accounts.emit()

        threading.Thread(target=work, daemon=True).start()

    def launch_account(self, acc: Account, place_id="", job_id="", access_code="", link_code=""):
        self.toast(f"Launching {acc.title}…", "info")
        locale = getattr(self.settings, "locale", "en_us")

        def work():
            try:
                self.store.web.launch(acc, place_id, job_id, access_code, link_code, locale=locale)
                self.store.save()
                self.bridge.toast.emit(f"Launched {acc.title}", "success")
                self.bridge.log.emit("success", f"Launched {acc.title}"
                                     + (f" → place {place_id}" if place_id else ""))
                self.bridge.accounts.emit()
            except Exception as e:
                self.bridge.log.emit("error", f"Launch failed for {acc.title}: {e}")

        threading.Thread(target=work, daemon=True).start()

    def smart_join(self, acc: Account, place_id: str, region: str = "auto"):
        """Pick a healthy, non-full server for `place_id` and launch `acc` into it.
        region "auto" uses the lowest reported ping; a specific region geolocates
        candidate servers (experimental, slower)."""
        self.toast(f"Finding a {'good' if region == 'auto' else region.upper()} server…", "info")
        locale = getattr(self.settings, "locale", "en_us")

        def work():
            try:
                web = self.store.web
                cookie = acc.cookie or next((a.cookie for a in self.store.all() if a.cookie and a.valid), "")
                job = None
                if region and region != "auto":
                    if not cookie:
                        self.bridge.toast.emit("Region picking needs a signed-in account — using best ping", "warn")
                    else:
                        job = web.pick_server_in_region(place_id, cookie, region,
                                                        log=lambda lvl, m: self.bridge.log.emit(lvl, m))
                        if not job:
                            self.bridge.toast.emit(f"No free {region.upper()} server found — using best ping", "warn")
                if not job:
                    job = web.pick_server(place_id, cookie=cookie)
                if not job:
                    self.bridge.toast.emit("No joinable (non-full) servers found for that place", "warn")
                    return
                web.launch(acc, place_id=place_id, job_id=job, locale=locale)
                self.store.save()
                msg = f"Launched {acc.title} into a non-full server"
                self.bridge.toast.emit(msg, "success")
                self.bridge.log.emit("success", f"{msg} (place {place_id}, job {job})")
                self.bridge.accounts.emit()
            except Exception as e:
                self.bridge.log.emit("error", f"Smart join failed for {acc.title}: {e}")
                self.bridge.toast.emit(f"Couldn't smart-join: {e}", "error")

        threading.Thread(target=work, daemon=True).start()

    def follow_into(self, acc: Account, target_uid: str | None = None,
                    username: str | None = None, label: str = ""):
        """Launch `acc` into the exact server another player is in — found via the
        presence API. `target_uid` for a managed account, or `username` to look one
        up first. Private servers are only joinable this way if `acc` has access."""
        self.toast(f"Finding {label or username or 'the'} server…", "info")

        def work():
            uid, name = target_uid, (label or username or "")
            try:
                if uid is None and username:
                    u = self.store.web.user_by_username(username)
                    if not u:
                        self.bridge.toast.emit(f"No Roblox user named “{username}”", "warn")
                        return
                    uid = str(u["id"]); name = u.get("displayName") or u.get("name") or username
                cookie = acc.cookie or next((a.cookie for a in self.store.all() if a.cookie and a.valid), "")
                if not cookie:
                    self.bridge.toast.emit("Need a signed-in account to look up presence", "warn")
                    return
                pres = (self.presence.get(uid) if uid in self.presence else None) \
                    or self.store.web.presence([uid], cookie).get(uid, {})
                ptype = pres.get("userPresenceType")
                place = str(pres.get("placeId") or "")
                job = str(pres.get("gameId") or "")
                root = str(pres.get("rootPlaceId") or "")
                if ptype != 2 or not (place or root):
                    self.bridge.toast.emit(f"{name or 'That player'} isn't in a joinable game right now", "warn")
                    return
                if place and job:
                    self.store.web.launch(acc, place_id=place, job_id=job)
                    msg = f"Joining {name or 'their'} server as {acc.title}"
                else:
                    self.store.web.launch(acc, place_id=place or root)
                    msg = (f"Joined {name or 'their'} game as {acc.title} — couldn't target their exact "
                           "server (their join privacy hides it)")
                self.store.save()
                self.bridge.toast.emit(msg, "success")
                self.bridge.log.emit("success", msg)
                self.bridge.accounts.emit()
            except Exception as e:
                self.bridge.log.emit("error", f"Follow/join failed: {e}")
                self.bridge.toast.emit(f"Couldn't join: {e}", "error")

        threading.Thread(target=work, daemon=True).start()

    def open_account_browser(self, acc: Account, url: str | None = None):
        """Open the account, signed in, in the user's external browser (Brave or
        the one chosen in Settings). `url` lands on a specific page, e.g. a
        private-server link to join — in a real browser, clicking Play launches
        the Roblox client natively."""
        if not acc.cookie:
            self.toast("This account has no saved cookie to sign in with", "warn")
            return
        self.toast(f"Opening {acc.title} in your browser…", "info")

        def work():
            ok, msg = accts.open_in_browser(acc, self.bridge.log.emit,
                                            prefer=getattr(self.settings, "browser", "auto"),
                                            url=url or "")
            self.store.save()
            self.bridge.toast.emit(msg, "success" if ok else "error")
            self.bridge.log.emit("info" if ok else "error", msg)

        threading.Thread(target=work, daemon=True).start()

    def open_signup_browser(self, fill: dict) -> bool:
        """Open Roblox's sign-up page pre-filled in the user's external browser and
        capture the new account's cookie once the person solves the captcha and
        submits. Returns False if no supported browser is installed."""
        prefer = getattr(self.settings, "browser", "auto")
        if not accts._find_browser(prefer):
            return False

        def done(acc, msg):
            if acc:
                self.bridge.acct_login.emit(acc, msg)
            else:
                self.bridge.log.emit("info", msg)

        threading.Thread(
            target=lambda: accts.signup_capture(self.store, fill, done, self.bridge.log.emit, prefer=prefer),
            daemon=True).start()
        self.log("info", "Opened pre-filled sign-up in your browser")
        return True

    def set_auto_refresh(self, on: bool):
        self.settings.auto_refresh_cookies = on
        self.save_settings()
        if on:
            hours = max(1.0, float(getattr(self.settings, "refresh_interval_hours", 12.0)))
            self.refresh_timer.start(int(hours * 3600 * 1000))
            self.log("info", f"Auto cookie-refresh every {hours:g}h")
        else:
            self.refresh_timer.stop()

    def _auto_refresh_tick(self):
        self.refresh_all_cookies(silent=True)

    def refresh_all_cookies(self, silent: bool = False):
        if not self.store.all():
            if not silent:
                self.toast("No accounts to refresh", "warn")
            return
        if not silent:
            self.toast("Refreshing cookies…", "info")

        def work():
            ok, fail = self.store.refresh_all()
            self.bridge.toast.emit(f"Cookies refreshed: {ok} updated, {fail} unchanged/failed",
                                   "success" if ok else "info")
            self.bridge.accounts.emit()

        threading.Thread(target=work, daemon=True).start()

    def refresh_account_async(self, acc: Account):
        def work():
            try:
                if self.store.refresh_account(acc):
                    self.bridge.toast.emit(f"Refreshed {acc.title}'s cookie", "success")
                else:
                    self.bridge.toast.emit(f"Couldn't refresh {acc.title} — cookie may be expired", "warn")
            except Exception as e:
                self.bridge.toast.emit(f"Refresh failed: {e}", "error")
            self.bridge.accounts.emit()

        threading.Thread(target=work, daemon=True).start()

    def start_browser_login(self):
        if self._login_busy:
            self.toast("A browser login is already open", "warn")
            return
        self._login_busy = True
        self.toast("Opening a browser — sign in to add the account", "info")
        prefer = getattr(self.settings, "browser", "auto")
        found = accts._find_browser(prefer)
        if not found:
            self._login_busy = False
            self.toast("Install a supported browser (Chrome, Edge, Brave, Vivaldi, Opera…) or paste a cookie instead", "warn")
            return

        def done(acc, msg):
            self.bridge.acct_login.emit(acc, msg)

        threading.Thread(target=lambda: accts.login_capture(self.store, done, self.bridge.log.emit, prefer=prefer),
                         daemon=True).start()

    def _on_login_result(self, acc, msg: str):
        self._login_busy = False
        if acc:
            self.toast(msg, "success")
            self.refresh_accounts_ui()
            self.refresh_presence()
        else:
            self.toast(msg, "warn")
        self.log("info", msg)

    def add_account_async(self, fn):
        def work():
            try:
                fn()
                self.bridge.toast.emit("Account added", "success")
                self.bridge.accounts.emit()
            except CaptchaRequired:
                self.bridge.toast.emit("Roblox wants a captcha — use “Log in (browser)” instead", "warn")
            except Exception as e:
                self.bridge.toast.emit(f"Could not add account: {e}", "error")

        threading.Thread(target=work, daemon=True).start()

    def import_accounts_async(self, text: str):
        def work():
            added, failed, msgs = self.store.import_text(text)
            for mmsg in msgs[:6]:
                self.bridge.log.emit("warn", mmsg)
            lvl = "success" if added and not failed else ("warn" if added else "error")
            self.bridge.toast.emit(f"Imported {added} account(s)"
                                   + (f", {failed} need attention" if failed else ""), lvl)
            self.bridge.accounts.emit()

        threading.Thread(target=work, daemon=True).start()

    def kill(self, targets: list[RobloxInstance]):
        names = ", ".join(t.display_name for t in targets)
        r = QMessageBox.question(self, "Close Roblox", f"Close {names}? Unsaved progress in that game will be lost.")
        if r == QMessageBox.Yes:
            self.manager.kill(targets)
            QTimer.singleShot(600, self.rescan)

    def set_afk_enabled(self, on: bool):
        self.engine.set_enabled(on)
        self.save_settings()
        self.toast(f"Auto interaction {'on' if on else 'paused'}", "success" if on else "info")
        self._tick()

    def _on_cycle_end(self, ok: int, total: int):
        self.toast(f"Interacted with {ok}/{total} instance(s)", "success" if ok == total else "warn")
        self._tick()

    def set_multi(self, on: bool, quiet: bool = False):
        if on:
            _, msg = self.multi.enable()
        else:
            self.multi.disable()
            msg = "Multi-instance disabled"
        self.settings.multi_instance = on
        self.save_settings()
        self.log("info", msg)
        if not quiet:
            self.toast(msg, "success" if on else "info")

    def set_hotkeys(self, on: bool, quiet: bool = False):
        if self.hotkeys:
            self.hotkeys.stop()
            self.hotkeys = None
        if on:
            self.hotkeys = HotkeyThread(build_hotkeys(self.settings.hotkeys), self.bridge.hotkey.emit)
            def check():
                if self.hotkeys and self.hotkeys.failed:
                    self.log("warn", f"Hotkeys in use by another app: {', '.join(self.hotkeys.failed)}")
            QTimer.singleShot(500, check)
        self.settings.hotkeys_enabled = on
        self.save_settings()
        if not quiet:
            self.toast(f"Global hotkeys {'on' if on else 'off'}", "info")

    def apply_hotkeys(self):
        """Re-register hotkeys after the bindings change (if they're enabled)."""
        if self.settings.hotkeys_enabled:
            self.set_hotkeys(True, quiet=True)

    def _on_hotkey(self, name: str):
        if name == "hide_all":
            self.act("hide")
        elif name == "show_all":
            self.act("show")
        elif name == "interact":
            self.interact(None)
        elif name == "restore":
            self.act("defaults")
        elif name == "toggle_afk":
            self.set_afk_enabled(not self.engine.enabled)

    def set_on_top(self, on: bool):
        self.settings.always_on_top = on
        self.save_settings()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()

    # ------------------------------------------------------------------ periodic UI refresh
    def _tick(self):
        page = self.stack.currentWidget()
        if page is self.p_instances:
            for c in self.cards.values():
                c.refresh()
        self.p_instances.tick()
        if page is self.p_afk:
            self.p_afk.tick()
        if page is self.p_accounts:
            self.p_accounts.tick()
        self._presence_counter += 1
        if self._presence_counter >= 60:  # ~ every 30 s (tick is 500 ms)
            self._presence_counter = 0
            self.refresh_presence()
        eng = self.engine
        left = eng.seconds_left()
        dot = lambda col: f"<span style='color:{col}'>●</span>"
        if eng.running_now:
            self.st_afk.setText(f"{dot(C['accent2'])}  Anti-AFK · interacting")
        elif left is None:
            self.st_afk.setText(f"{dot(C['muted'])}  Anti-AFK · paused")
        else:
            self.st_afk.setText(f"{dot(C['success'])}  Anti-AFK · {int(left) // 60:02d}:{int(left) % 60:02d}")
        self.st_multi.setText(f"{dot(C['success'] if self.multi.active else C['muted'])}  Multi-instance · "
                              f"{'on' if self.multi.active else 'off'}")
        self.st_hot.setText(f"{dot(C['success'] if self.hotkeys else C['muted'])}  Hotkeys · "
                            f"{'on' if self.hotkeys else 'off'}")
        self.tray_afk.setText("Pause auto interaction" if eng.enabled else "Resume auto interaction")

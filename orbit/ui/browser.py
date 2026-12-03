"""In-app browser, like Roblox Account Manager's embedded view.

Each account gets its own persistent Chromium profile (cookies/storage kept
under %APPDATA%\\Orbit\\webprofiles\\<uid>), so several accounts can be open at
once without signing each other out. The account's .ROBLOSECURITY cookie is
injected straight into that profile, so the window opens already signed in.

The same window powers assisted sign-up: it loads Roblox's own CreateAccount
page and fills the username / password / gender / birthday that Orbit generated.
The person still solves the CAPTCHA and presses Sign Up themselves — Orbit never
submits the form or touches the challenge. When a .ROBLOSECURITY cookie appears
(i.e. the account was created and signed in), Orbit captures it automatically.
"""
from __future__ import annotations

import json
import threading

try:
    from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtNetwork import QNetworkCookie
    HAS_WEBENGINE = True
except Exception:  # pragma: no cover - QtWebEngine not installed
    HAS_WEBENGINE = False

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtWidgets import (QHBoxLayout, QLineEdit, QMainWindow, QPushButton, QVBoxLayout,
                               QWidget)

from ..accounts import APP_DIR
from .theme import C
from .widgets import label

WEBPROFILE_DIR = APP_DIR / "webprofiles"

# keep windows alive (they are top-level, not parented)
_WINDOWS: list["BrowserWindow"] = []
# profiles must outlive their pages, and be reused per key
_PROFILES: dict[str, "QWebEngineProfile"] = {}

ROBLOX_HOME = "https://www.roblox.com/home"
SIGNUP_URL = "https://www.roblox.com/CreateAccount"


_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")


def _profile(key: str, persistent: bool = True) -> "QWebEngineProfile":
    """A persistent per-account profile (cached, cookies kept), or a fresh
    off-the-record one (for sign-up, so each attempt starts clean)."""
    if not persistent:
        prof = QWebEngineProfile()  # off the record — nothing is stored
        prof.setHttpUserAgent(_UA)
        return prof
    if key in _PROFILES:
        return _PROFILES[key]
    path = WEBPROFILE_DIR / key
    path.mkdir(parents=True, exist_ok=True)
    prof = QWebEngineProfile(f"orbit-{key}")
    prof.setPersistentStoragePath(str(path))
    prof.setCachePath(str(path / "cache"))
    prof.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
    prof.setHttpUserAgent(_UA)
    _PROFILES[key] = prof
    return prof


def _inject_cookie(profile: "QWebEngineProfile", value: str) -> None:
    c = QNetworkCookie(b".ROBLOSECURITY", value.encode())
    c.setDomain(".roblox.com")
    c.setPath("/")
    c.setSecure(True)
    c.setHttpOnly(True)
    profile.cookieStore().setCookie(c, QUrl("https://www.roblox.com"))


# JS that fills the fields Orbit can, the React-aware way. It never clicks
# Sign Up and never touches the captcha.
_FILL_JS = """
(function(u, p, g){
  function set(sel, val){
    var el = document.querySelector(sel);
    if(!el || !val) return false;
    var proto = window.HTMLInputElement.prototype;
    var setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
    setter.call(el, val);
    el.dispatchEvent(new Event('input', {bubbles:true}));
    el.dispatchEvent(new Event('change', {bubbles:true}));
    return true;
  }
  var okU = set('#signup-username', u);
  var okP = set('#signup-password', p);
  if(g){ var b = document.querySelector(g === 'Female' ? '#FemaleButton' : '#MaleButton'); if(b) b.click(); }
  return okU || okP;
})(%U, %P, %G);
"""


if HAS_WEBENGINE:
    class LaunchPage(QWebEnginePage):
        """A page that hands Roblox's own launch protocol to Windows.

        QtWebEngine blocks unknown URL schemes, so clicking a game's play button
        (which navigates to ``roblox-player:…``) does nothing by default. We catch
        that scheme and ShellExecute it, which starts the real Roblox client with
        exactly the join parameters Roblox's site resolved — the reliable way to
        join private servers and new-style share links.
        """
        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            scheme = url.scheme().lower()
            if scheme in ("roblox-player", "roblox", "roblox-studio"):
                try:
                    import ctypes
                    ctypes.windll.shell32.ShellExecuteW(None, "open", url.toString(), None, None, 1)
                except Exception:
                    pass
                return False
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class BrowserWindow(QMainWindow):
    def __init__(self, app, title: str, *, url: str = ROBLOX_HOME, profile_key: str = "",
                 cookie: str = "", fill: dict | None = None, on_cookie=None, persistent: bool = True,
                 pin_top: bool = False):
        super().__init__()
        self.app = app
        self._fill = fill
        self._on_cookie = on_cookie
        self._captured = False
        self.setWindowTitle(f"Orbit — {title}")
        self.resize(1180, 820)
        self.setStyleSheet(app.styleSheet())
        # the create-account window is always pinned above the main program;
        # other windows mirror the main window's "always on top" preference
        self._pin_top = pin_top
        if pin_top or getattr(getattr(app, "settings", None), "always_on_top", False):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        # keep a reference: an off-the-record profile is GC'd otherwise
        self._profile = _profile(profile_key or "_scratch", persistent=persistent)
        prof = self._profile
        if cookie:
            _inject_cookie(prof, cookie)
        self.view = QWebEngineView()
        self.view.setPage(LaunchPage(prof, self.view))

        root = QWidget(); self.setCentralWidget(root)
        lay = QVBoxLayout(root); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)

        bar = QWidget(); bar.setObjectName("BrowserBar")
        bar.setStyleSheet(f"#BrowserBar {{ background: {C['surface']}; border-bottom: 1px solid {C['border']}; }}")
        bl = QHBoxLayout(bar); bl.setContentsMargins(10, 8, 10, 8); bl.setSpacing(6)

        def navbtn(text, tip, fn):
            b = QPushButton(text); b.setToolTip(tip); b.setCursor(Qt.PointingHandCursor)
            b.setFixedSize(34, 32); b.setFocusPolicy(Qt.NoFocus)
            b.setStyleSheet(
                f"QPushButton {{ background: {C['surface2']}; color: {C['text2']}; border: 1px solid {C['border']}; "
                f"border-radius: 8px; font-size: 15px; }} QPushButton:hover {{ color: {C['text']}; "
                f"border-color: {C['accent']}; }}")
            b.clicked.connect(fn)
            return b

        back = navbtn("‹", "Back", self.view.back)
        fwd = navbtn("›", "Forward", self.view.forward)
        reload_b = navbtn("⟳", "Reload", self.view.reload)
        home = navbtn("⌂", "Roblox home", lambda: self.view.setUrl(QUrl(ROBLOX_HOME)))
        self.address = QLineEdit(); self.address.setReadOnly(True)
        self.address.setStyleSheet(
            f"QLineEdit {{ background: {C['surface2']}; color: {C['text2']}; border: 1px solid {C['border']}; "
            f"border-radius: 8px; padding: 5px 10px; }}")
        for w in (back, fwd, reload_b, home):
            bl.addWidget(w)
        bl.addWidget(self.address, 1)
        self.hint = label("", "SectionHint")
        bl.addWidget(self.hint)
        lay.addWidget(bar)
        lay.addWidget(self.view, 1)

        self.view.urlChanged.connect(lambda u: self.address.setText(u.toString()))
        self.view.loadFinished.connect(self._loaded)
        if on_cookie is not None:
            prof.cookieStore().cookieAdded.connect(self._cookie_added)
            self.hint.setText("Finish sign-up here — Orbit captures the account automatically")
        self.view.setUrl(QUrl(url))

        _WINDOWS.append(self)
        self.destroyed.connect(lambda: _WINDOWS.remove(self) if self in _WINDOWS else None)

    # ----- signup fill ----------------------------------------------------
    def _loaded(self, ok: bool):
        if ok and self._fill and "CreateAccount" in self.address.text():
            # React may still be mounting; try a couple of times
            for delay in (300, 1100, 2200):
                QTimer.singleShot(delay, self._do_fill)

    def _do_fill(self):
        f = self._fill or {}
        js = (_FILL_JS
              .replace("%U", json.dumps(f.get("username", "")))
              .replace("%P", json.dumps(f.get("password", "")))
              .replace("%G", json.dumps(f.get("gender", ""))))
        self.view.page().runJavaScript(js)

    # ----- capture --------------------------------------------------------
    def _cookie_added(self, cookie):
        if self._captured or self._on_cookie is None:
            return
        try:
            if bytes(cookie.name()) != b".ROBLOSECURITY":
                return
            value = bytes(cookie.value()).decode("utf-8", "ignore")
        except Exception:
            return
        if len(value) < 100:
            return
        self._captured = True
        self._on_cookie(value)


def set_windows_on_top(on: bool) -> None:
    """Keep every open in-app browser above (or not) other windows, following
    Orbit's 'always on top' setting. Windows pinned on top (the create-account
    window) stay above the main program regardless of the setting."""
    for win in list(_WINDOWS):
        try:
            want = on or getattr(win, "_pin_top", False)
            win.setWindowFlag(Qt.WindowStaysOnTopHint, want)
            win.show()  # re-applying the flag needs a re-show
        except Exception:
            pass


def open_account(app, acc, url: str | None = None) -> "BrowserWindow":
    """Open an account, signed in, in its own in-app browser window. Pass a url to
    land on a specific page (e.g. a private-server link to join)."""
    win = BrowserWindow(app, acc.title, profile_key=acc.user_id, cookie=acc.cookie,
                        url=url or ROBLOX_HOME)
    win.show(); win.raise_(); win.activateWindow()
    return win


def open_signup(app, fill: dict, on_cookie) -> "BrowserWindow":
    """Open Roblox's sign-up page in-app, pre-filled, and capture the result."""
    y, m, d = fill.get("birthday", (0, 0, 0))
    url = SIGNUP_URL
    if y and m and d:
        url += f"?birthday={y:04d}-{m:02d}-{d:02d}"
    win = BrowserWindow(app, "Create account", url=url, fill=fill, on_cookie=on_cookie,
                        persistent=False, pin_top=True)
    win.show(); win.raise_(); win.activateWindow()
    return win

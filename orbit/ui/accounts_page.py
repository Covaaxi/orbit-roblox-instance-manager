"""Accounts page: launch Roblox per account, join games, manage credentials,
and the assisted account-creation panel.
"""
from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, QObject, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QDrag, QFont, QImage, QIntValidator, QPainter, QPainterPath,
                           QPixmap)
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import accounts as A
from ..accounts import Account
from .pages import (SERVER_REGIONS, add_sticky_header, card_header, fmt_ago, page_header,
                    scroll_page, setting_row)
from .theme import AVATAR_COLORS, C, I, icon_font
from .widgets import (Avatar, Card, FlowGrid, IconButton, Pill, StatCard, Toggle, button, hline,
                      icon_label, label)

if TYPE_CHECKING:
    from .main_window import MainWindow

STATUS = {
    "ingame": ("In game", C["success"]),
    "online": ("Online", C["info"]),
    "studio": ("In Studio", C["accent"]),
    "offline": ("Offline", C["muted"]),
    "running": ("Running here", C["accent2"]),
    "invalid": ("Cookie expired", C["danger"]),
    "unknown": ("—", C["muted"]),
}


# --------------------------------------------------------------------------- avatar bus
class AvatarBus(QObject):
    ready = Signal(str, object)  # user_id, QImage

    def __init__(self, web: A.RobloxWeb):
        super().__init__()
        self.web = web
        self.cache: dict[str, QImage] = {}
        self._pending: set[str] = set()

    def request(self, user_id: str):
        if user_id in self.cache or user_id in self._pending:
            if user_id in self.cache:
                self.ready.emit(user_id, self.cache[user_id])
            return
        self._pending.add(user_id)

        def work():
            img = None
            try:
                url = self.web.thumbnail_url(user_id)
                if url:
                    import urllib.request
                    with urllib.request.urlopen(url, timeout=8) as r:
                        data = r.read()
                    qi = QImage()
                    qi.loadFromData(data)
                    if not qi.isNull():
                        img = qi
            except Exception:
                img = None
            self._pending.discard(user_id)
            if img is not None:
                self.cache[user_id] = img
                self.ready.emit(user_id, img)

        threading.Thread(target=work, daemon=True).start()


class AccountAvatar(QWidget):
    def __init__(self, acc: Account, size: int = 46):
        super().__init__()
        self.setFixedSize(size, size)
        self.acc = acc
        self.img: QImage | None = None
        self.color = AVATAR_COLORS[int(acc.user_id) % len(AVATAR_COLORS)] if acc.user_id.isdigit() else AVATAR_COLORS[0]

    def set_image(self, img: QImage):
        self.img = img
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        from PySide6.QtCore import QRectF
        r = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath()
        path.addRoundedRect(r, 13, 13)
        p.setClipPath(path)
        if self.img is not None:
            scaled = self.img.scaled(self.size() * self.devicePixelRatio(), Qt.KeepAspectRatioByExpanding,
                                     Qt.SmoothTransformation)
            p.fillRect(r, QColor(C["surface2"]))
            p.drawImage(r, scaled)
        else:
            from PySide6.QtGui import QLinearGradient
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            base = QColor(self.color)
            g.setColorAt(0, base.lighter(125))
            g.setColorAt(1, base.darker(135))
            p.fillPath(path, g)
            f = QFont(); f.setPixelSize(int(self.height() * 0.4)); f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignCenter, (self.acc.title[:1] or "?").upper())
        p.setClipping(False)
        p.setPen(QColor(255, 255, 255, 22))
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 13, 13)


# =========================================================================== account card
class AccountCard(QFrame):
    def __init__(self, app: "MainWindow", acc: Account):
        super().__init__()
        self.app, self.acc = app, acc
        self.setObjectName("InstanceCard")
        self.setMinimumWidth(340)
        self.setAcceptDrops(True)       # drag another card onto this one to reorder
        self._press_pos = None
        self.setToolTip("Drag to reorder · right-click for more")
        self.setCursor(Qt.OpenHandCursor)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(12)
        self.avatar = AccountAvatar(acc, 46)
        head.addWidget(self.avatar)
        col = QVBoxLayout(); col.setSpacing(1)
        namerow = QHBoxLayout(); namerow.setContentsMargins(0, 0, 0, 0); namerow.setSpacing(6)
        self.pin_badge = icon_label(I["pin"], 13, C["accent"])
        self.pin_badge.setToolTip("Pinned to top")
        self.pin_badge.setVisible(False)
        self.name = label(acc.title, "CardTitle")
        self.sub = label(acc.subtitle, "SectionHint")
        namerow.addWidget(self.pin_badge)
        namerow.addWidget(self.name)
        namerow.addStretch(1)
        col.addLayout(namerow)
        subrow = QHBoxLayout(); subrow.setContentsMargins(0, 0, 0, 0); subrow.setSpacing(6)
        subrow.addWidget(self.sub)
        self.group_chip = QLabel()
        self.group_chip.setStyleSheet(
            f"background: {C['surface2']}; color: {C['text2']}; border-radius: 7px; "
            f"padding: 1px 7px; font-size: 10px; font-weight: 600;")
        self.group_chip.setVisible(False)
        subrow.addWidget(self.group_chip)
        subrow.addStretch(1)
        col.addLayout(subrow)
        head.addLayout(col, 1)
        self.pill = Pill()
        head.addWidget(self.pill, 0, Qt.AlignTop)
        root.addLayout(head)

        self.desc = label("", "SectionHint", wrap=True)
        self.desc.setStyleSheet(f"color: {C['text2']}; font-style: italic;")
        root.addWidget(self.desc)

        inset = QFrame(); inset.setObjectName("Inset")
        g = QGridLayout(inset)
        g.setContentsMargins(12, 10, 12, 10)
        g.setHorizontalSpacing(8); g.setVerticalSpacing(2)
        self.m = {}
        for c, (k, t) in enumerate([("id", "USER ID"), ("last", "LAST PLAYED"), ("game", "LAST GAME")]):
            g.addWidget(label(t, "MetricLabel"), 0, c)
            v = label("–", "Metric"); self.m[k] = v
            g.addWidget(v, 1, c)
        g.setColumnStretch(2, 1)
        root.addWidget(inset)

        acts = QHBoxLayout(); acts.setSpacing(6)
        launch = button("Launch", "primary", I["launch"], "Launch Roblox signed in as this account")
        launch.setFixedHeight(32)
        launch.clicked.connect(self._launch_menu)
        browse = button("Browser", None, I["globe"], "Open this account in Orbit's browser")
        browse.setFixedHeight(32)
        browse.clicked.connect(self._open_browser)
        acts.addWidget(launch)
        acts.addWidget(browse)
        acts.addStretch(1)
        edit = IconButton(I["edit"], "Edit alias, group & description")
        edit.clicked.connect(self._edit); acts.addWidget(edit)
        more = IconButton(I["more"], "More")
        more.clicked.connect(lambda: self._more(more))
        acts.addWidget(more)
        root.addLayout(acts)
        self.refresh()

    # ------------------------------------------------------------------ drag to reorder
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press_pos = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press_pos is None or not (e.buttons() & Qt.LeftButton):
            return super().mouseMoveEvent(e)
        if (e.position().toPoint() - self._press_pos).manhattanLength() < 14:
            return
        self._press_pos = None
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-orbit-account", self.acc.user_id.encode())
        drag.setMimeData(mime)
        pm = self.grab()
        if pm.width() > 300:
            pm = pm.scaledToWidth(300, Qt.SmoothTransformation)
        drag.setPixmap(pm)
        drag.setHotSpot(pm.rect().center())
        drag.exec(Qt.MoveAction)

    def _set_drop(self, on: bool):
        self.setProperty("drop", "true" if on else None)
        self.style().unpolish(self); self.style().polish(self)

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasFormat("application/x-orbit-account") and \
                bytes(md.data("application/x-orbit-account")).decode() != self.acc.user_id:
            e.acceptProposedAction()
            self._set_drop(True)

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat("application/x-orbit-account"):
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._set_drop(False)

    def dropEvent(self, e):
        self._set_drop(False)
        md = e.mimeData()
        if not md.hasFormat("application/x-orbit-account"):
            return
        src = bytes(md.data("application/x-orbit-account")).decode()
        if src and src != self.acc.user_id:
            self.app.p_accounts.reorder_before(src, self.acc.user_id)
            e.acceptProposedAction()

    # ------------------------------------------------------------------ actions
    def _launch_menu(self):
        a = self.acc
        m = QMenu(self)
        m.addAction(icon(I["launch"]), "Launch (home / last)", lambda: self.app.launch_account(a))
        if a.last_place_id:
            m.addAction(icon(I["refresh"]), f"Rejoin last game ({a.last_place_id})",
                        lambda: self.app.launch_account(a, place_id=a.last_place_id, job_id=a.last_job_id))
        if a.last_link:
            m.addAction(icon(I["link"]), "Rejoin last private server",
                        lambda: self._rejoin_private())
        m.addSeparator()
        m.addAction(icon(I["game"]), "Join by Place ID…", lambda: self._join("place"))
        m.addAction(icon(I["globe"]), "Smart server (best / by region)…", lambda: self._join("smart"))
        m.addAction(icon(I["layers"]), "Join by Job ID…", lambda: self._join("job"))
        m.addAction(icon(I["link"]), "Join private server link…", lambda: self._join("private"))
        m.addSeparator()
        m.addAction(icon(I["people"]), "Join a player by username…", lambda: self._join("player"))
        if any(x.user_id != a.user_id for x in self.app.store.all()):
            m.addAction(icon(I["people"]), "Follow one of my accounts…", lambda: self._join("account"))
        m.exec(self.cursor().pos())

    def _rejoin_private(self):
        # browser join is the reliable path for private / share links
        a = self.acc
        if a.last_link.startswith("http"):
            self.app.open_account_browser(a, url=a.last_link)
        else:
            self._join("private")

    def _join(self, kind: str):
        dlg = JoinDialog(self, self.acc, kind)
        if dlg.exec() != QDialog.Accepted:
            return
        p = dlg.payload()
        a = self.acc
        a.last_join_kind = p["mode"]
        if p["mode"] == "player":
            name = p["username"]
            if name:
                self.app.follow_into(a, username=name, label=name)
        elif p["mode"] == "account":
            uid = p["uid"]
            if uid:
                self.app.follow_into(a, target_uid=uid, label=p.get("label", ""))
        elif p["mode"] == "smart":
            if p["place_id"]:
                self.app.settings.server_region = p.get("region", "auto")
                self.app.save_settings()
                self.app.store.save()
                self.app.smart_join(a, place_id=p["place_id"], region=p.get("region", "auto"))
            else:
                self.app.toast("Enter a Place ID for the smart server picker", "warn")
        elif p["mode"] == "private":
            a.last_link = p["raw"]
            self.app.store.save()
            if p["browser"] and p["raw"].startswith("http"):
                self.app.open_account_browser(a, url=p["raw"])
            elif p["place_id"]:
                self.app.launch_account(a, place_id=p["place_id"], job_id="",
                                        access_code=p["access_code"], link_code=p["link_code"])
            elif p["raw"].startswith("http"):
                self.app.open_account_browser(a, url=p["raw"])
            else:
                self.app.toast("Couldn't read that private-server link — paste the full share link", "warn")
        else:
            self.app.store.save()
            self.app.launch_account(a, **{k: v for k, v in p.items() if k != "mode"})

    def _open_browser(self):
        self.app.open_account_browser(self.acc)

    def _edit(self):
        dlg = EditDialog(self, self.acc)
        if dlg.exec() == QDialog.Accepted:
            self.acc.alias, self.acc.description = dlg.alias(), dlg.description()
            self.acc.group = dlg.group()
            self.app.store.save()
            self.app.refresh_accounts_ui()

    def _more(self, anchor):
        m = QMenu(self)
        if self.acc.pinned:
            m.addAction(icon(I["unpin"]), "Unpin", lambda: self._set_pinned(False))
        else:
            m.addAction(icon(I["pin"]), "Pin to top", lambda: self._set_pinned(True))
        m.addAction(icon(I["up"]), "Move to top", self._move_top)
        m.addSeparator()
        m.addAction("Copy cookie", lambda: (A._copy_clipboard(self.acc.cookie),
                                            self.app.toast("Cookie copied to clipboard", "info")))
        m.addAction("Re-check cookie", self._validate)
        m.addAction(icon(I["refresh"]), "Refresh cookie (no re-login)",
                    lambda: self.app.refresh_account_async(self.acc))
        m.addAction("Rejoin most recent", lambda: self.app.launch_account(
            self.acc, place_id=self.acc.last_place_id, job_id=self.acc.last_job_id)
            if self.acc.last_place_id else self.app.toast("No recent game for this account", "warn"))
        gm = m.addMenu("Move to group")
        for g in self.app.store.groups():
            act = gm.addAction(("✓ " if g == self.acc.group else "    ") + g,
                               lambda _=False, grp=g: self._set_group(grp))
        if self.app.store.groups():
            gm.addSeparator()
        gm.addAction("New group…", self._new_group)
        if self.acc.group:
            gm.addAction("Remove from group", lambda: self._set_group(""))
        m.addSeparator()
        m.addAction("Remove account", self._remove)
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _set_pinned(self, pinned: bool):
        self.app.store.set_pinned(self.acc, pinned)
        self.app.toast(f"{self.acc.title} {'pinned to top' if pinned else 'unpinned'}", "info")
        self.app.refresh_accounts_ui()

    def _move_top(self):
        self.app.store.move_to_top(self.acc)
        self.app.refresh_accounts_ui()

    def _set_group(self, group: str):
        self.app.store.set_group(self.acc, group)
        self.app.refresh_accounts_ui()

    def _new_group(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "New group", "Group name:")
        if ok and name.strip():
            self._set_group(name.strip())

    def _validate(self):
        def work():
            ok = self.app.store.refresh_validity(self.acc)
            self.app.bridge_accounts.emit()
            self.app.log("info" if ok else "warn",
                         f"{self.acc.title}: cookie {'valid' if ok else 'expired'}")
        threading.Thread(target=work, daemon=True).start()

    def _remove(self):
        if QMessageBox.question(self, "Remove account",
                                f"Remove {self.acc.title} from Orbit?\nThe account itself is not affected.") \
                == QMessageBox.Yes:
            self.app.store.remove(self.acc)
            self.app.refresh_accounts_ui()

    # ------------------------------------------------------------------ refresh
    def set_avatar(self, img):
        self.avatar.set_image(img)

    def refresh(self):
        a = self.acc
        self.name.setText(a.title)
        self.sub.setText(a.subtitle)
        self.pin_badge.setVisible(a.pinned)
        self.group_chip.setText(a.group)
        self.group_chip.setVisible(bool(a.group))
        self.desc.setText(a.description or "No description")
        self.desc.setVisible(True)
        self.m["id"].setText(a.user_id)
        self.m["last"].setText(fmt_ago(a.last_used) if a.last_used else "never")
        self.m["game"].setText(a.last_place_id or "—")
        status = self.app.account_status(a)
        text, color = STATUS.get(status, STATUS["unknown"])
        if status == "ingame":
            loc = self.app.presence_location(a)
            if loc:
                text = loc
        self.pill.set(text, color)


def icon(glyph: str):
    from .widgets import glyph_icon
    return glyph_icon(glyph, C["text2"])


# =========================================================================== dialogs
class BaseDialog(QDialog):
    def __init__(self, parent, title: str, width: int = 460):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.setStyleSheet(parent.window().styleSheet())
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(22, 20, 22, 18)
        self.root.setSpacing(14)
        self.root.addWidget(label(title, "PageTitle"))

    def add_buttons(self, ok_text="Save"):
        bb = QHBoxLayout()
        bb.addStretch(1)
        cancel = button("Cancel", "ghost"); cancel.clicked.connect(self.reject)
        ok = button(ok_text, "primary"); ok.clicked.connect(self.accept)
        ok.setDefault(True)
        bb.addWidget(cancel); bb.addWidget(ok)
        self.root.addLayout(bb)


def field(parent_layout, title, widget, hint=""):
    parent_layout.addWidget(label(title, "SectionTitle"))
    if hint:
        parent_layout.addWidget(label(hint, "SectionHint", wrap=True))
    parent_layout.addWidget(widget)


def field2(parent_layout, title, widget, hint="") -> QWidget:
    """Like field(), but wraps the label + control in one container so the whole
    row can be shown or hidden as a unit."""
    box = QWidget()
    col = QVBoxLayout(box); col.setContentsMargins(0, 0, 0, 0); col.setSpacing(4)
    col.addWidget(label(title, "SectionTitle"))
    if hint:
        col.addWidget(label(hint, "SectionHint", wrap=True))
    col.addWidget(widget)
    parent_layout.addWidget(box)
    return box


class EditDialog(BaseDialog):
    def __init__(self, parent, acc: Account):
        super().__init__(parent, "Edit account")
        self._alias = QLineEdit(acc.alias); self._alias.setPlaceholderText(acc.display_name or acc.username)
        self._desc = QPlainTextEdit(acc.description); self._desc.setFixedHeight(96)
        self._group = QComboBox(); self._group.setEditable(True)
        self._group.lineEdit().setPlaceholderText("No group")
        self._group.addItem("")
        for g in parent.app.store.groups():
            self._group.addItem(g)
        self._group.setCurrentText(acc.group)
        field(self.root, "Alias", self._alias, "A friendly name shown instead of the username.")
        field(self.root, "Group", self._group, "Organise accounts into folders — e.g. “Mains”, “Farm”, “Trading”.")
        field(self.root, "Description", self._desc, "Notes for yourself — what this account is for.")
        self.add_buttons()

    def alias(self): return self._alias.text().strip()
    def description(self): return self._desc.toPlainText().strip()
    def group(self): return self._group.currentText().strip()


class AddCookieDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Add by cookie")
        self._cookie = QPlainTextEdit(); self._cookie.setFixedHeight(90)
        self._cookie.setPlaceholderText("Paste the .ROBLOSECURITY cookie value")
        self._alias = QLineEdit()
        self._desc = QLineEdit()
        field(self.root, "Cookie", self._cookie, "The .ROBLOSECURITY value from a signed-in browser. Stored "
              "encrypted on this PC only.")
        field(self.root, "Alias (optional)", self._alias)
        field(self.root, "Description (optional)", self._desc)
        self.add_buttons("Add account")

    def values(self):
        return self._cookie.toPlainText().strip(), self._alias.text().strip(), self._desc.text().strip()


class AddUserPassDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Add by username : password")
        self._text = QPlainTextEdit(); self._text.setFixedHeight(120)
        self._text.setPlaceholderText("username:password\nuser2:pass2\n…  (one per line)")
        field(self.root, "Credentials", self._text,
              "One username:password per line. Roblox may require a captcha — those lines are reported so you "
              "can finish them with “Log in (browser)”. Passwords are stored encrypted on this PC only.")
        self.add_buttons("Add accounts")

    def text(self): return self._text.toPlainText()


class JoinDialog(BaseDialog):
    def __init__(self, parent, acc: Account, kind: str = "place"):
        super().__init__(parent, f"Launch {acc.title}")
        self.acc = acc
        kind = kind or acc.last_join_kind or "place"
        self.r_place = QRadioButton("Place ID")
        self.r_smart = QRadioButton("Smart server (best ping / by region)")
        self.r_job = QRadioButton("Place ID + Job ID (specific server)")
        self.r_priv = QRadioButton("Private server link")
        self.r_player = QRadioButton("Join a player by username")
        self.r_acct = QRadioButton("Follow one of my accounts (same server)")
        self._radios = {"place": self.r_place, "smart": self.r_smart, "job": self.r_job,
                        "private": self.r_priv, "player": self.r_player, "account": self.r_acct}
        self._radios.get(kind, self.r_place).setChecked(True)
        for r in self._radios.values():
            self.root.addWidget(r)
            r.toggled.connect(self._sync)

        self.place = QLineEdit(acc.last_place_id); self.place.setPlaceholderText("Place ID, e.g. 920587237")
        self.job = QLineEdit(acc.last_job_id); self.job.setPlaceholderText("Job ID (server GUID)")
        self.link = QLineEdit(acc.last_link)
        self.link.setPlaceholderText("Private-server share link, or …?privateServerLinkCode=…")
        self.username = QLineEdit(); self.username.setPlaceholderText("Their Roblox username")
        self.acct_combo = QComboBox()
        for a in parent.app.store.all():
            if a.user_id != acc.user_id:
                self.acct_combo.addItem(f"{a.title}  (@{a.username})", a.user_id)

        self.f_place = field2(self.root, "Place ID", self.place)
        self.region = QComboBox()
        for lbl, code in SERVER_REGIONS:
            self.region.addItem(lbl, code)
        pref = getattr(parent.app.settings, "server_region", "auto")
        ri = next((i for i in range(self.region.count()) if self.region.itemData(i) == pref), 0)
        self.region.setCurrentIndex(ri)
        self.f_region = field2(self.root, "Preferred region", self.region,
                               "Orbit picks a healthy, non-full server. “Auto” uses the lowest reported ping; a "
                               "specific region geolocates servers (experimental, slower). Uses the Place ID above.")
        self.f_job = field2(self.root, "Job ID", self.job)
        self.f_link = field2(self.root, "Private server / share link", self.link)
        self.use_browser = Toggle(True)
        self.f_browser = setting_row("Open in your browser (most reliable)", "Opens the link signed in as "
                                     "this account in your browser — click the server's play button to launch the client.", self.use_browser)
        self.root.addWidget(self.f_browser)
        self.f_user = field2(self.root, "Username", self.username,
                             "Joins the exact server they're in, when their join privacy allows it.")
        self.f_acct = field2(self.root, "Account", self.acct_combo,
                             "Joins the same server one of your other accounts is currently in.")
        self.add_buttons("Launch")
        self._sync()

    def _sync(self):
        m = self.mode()
        self.f_place.setVisible(m in ("place", "job", "smart"))
        self.f_region.setVisible(m == "smart")
        self.f_job.setVisible(m == "job")
        self.f_link.setVisible(m == "private")
        self.f_browser.setVisible(m == "private")
        self.f_user.setVisible(m == "player")
        self.f_acct.setVisible(m == "account")
        if m == "account" and self.acct_combo.count() == 0:
            self.acct_combo.addItem("— no other accounts —", "")
        self.adjustSize()

    def mode(self) -> str:
        for name, r in self._radios.items():
            if r.isChecked():
                return name
        return "place"

    def payload(self) -> dict:
        m = self.mode()
        if m == "private":
            place, link_code, access_code = _parse_private_link(self.link.text().strip())
            return {"mode": m, "place_id": place or self.place.text().strip(),
                    "link_code": link_code, "access_code": access_code,
                    "raw": self.link.text().strip(), "browser": self.use_browser.isChecked()}
        if m == "player":
            return {"mode": m, "username": self.username.text().strip()}
        if m == "account":
            return {"mode": m, "uid": self.acct_combo.currentData(),
                    "label": self.acct_combo.currentText().split("  (")[0]}
        if m == "job":
            return {"mode": m, "place_id": self.place.text().strip(), "job_id": self.job.text().strip()}
        if m == "smart":
            return {"mode": m, "place_id": self.place.text().strip(), "region": self.region.currentData()}
        return {"mode": m, "place_id": self.place.text().strip()}


class ExportDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Export accounts")
        self.fmt = QComboBox()
        self.fmt.addItems(["JSON (full)", "CSV (full)", "Cookies only (.txt)", "username:password (.txt)",
                           "Simple — Display - user:pass (.txt)"])
        field(self.root, "Format", self.fmt)
        self.inc_cookies = Toggle(True)
        self.inc_pw = Toggle(True)
        self.root.addWidget(setting_row("Include cookies", "", self.inc_cookies))
        self.root.addWidget(setting_row("Include passwords", "", self.inc_pw))
        warn = label("⚠ Exported cookies and passwords are plain text — anyone with the file can use the accounts.",
                     "SectionHint", wrap=True)
        warn.setStyleSheet(f"color: {C['warn']};")
        self.root.addWidget(warn)
        self.add_buttons("Choose file…")

    def choice(self):
        fmt = ["json", "csv", "cookies", "userpass", "simple"][self.fmt.currentIndex()]
        return fmt, self.inc_cookies.isChecked(), self.inc_pw.isChecked()


def _parse_private_link(url: str) -> tuple[str, str, str]:
    """Pull (place_id, link_code, access_code) out of a private-server / share link.

    Handles the legacy form ``…/games/<id>/…?privateServerLinkCode=<code>`` and the
    newer share form ``…/share?code=<code>&type=Server`` (and the roblox:// deep
    link). Codes are captured greedily and URL-decoded — the old
    ``[A-Za-z0-9]+`` regex truncated any code containing ``-`` or ``_``, which is
    why private joins silently failed.
    """
    import re
    import urllib.parse as _up
    url = url.strip()
    place = ""
    m = re.search(r"/games/(\d+)", url)
    if m:
        place = m.group(1)
    link_code = access_code = ""
    m = re.search(r"privateServerLinkCode=([^&#\s]+)", url)
    if m:
        link_code = _up.unquote(m.group(1))
    # newer share links: ?code=<token>&type=Server  (also roblox://…/share_links)
    if re.search(r"[?&]type=Server", url, re.I) or "share_links" in url or "/share" in url:
        m = re.search(r"[?&]code=([^&#\s]+)", url)
        if m:
            access_code = _up.unquote(m.group(1))
    # a bare code typed on its own
    if not (link_code or access_code) and url and "://" not in url and "/" not in url:
        if "-" in url:
            access_code = url
        else:
            link_code = url
    return place, link_code, access_code


# =========================================================================== create-account dialog
class CreateAccountDialog(BaseDialog):
    def __init__(self, app: "MainWindow"):
        super().__init__(app, "Create a new account", 560)
        self.app = app
        self.root.itemAt(0).widget().setText("Create a new account")
        sub = label("Orbit opens Roblox's own sign-up page in your browser and fills it in. You complete the "
                    "captcha and submit it yourself — then Orbit captures the new account. It never submits the "
                    "form or bypasses the captcha.",
                    "SectionHint", wrap=True)
        self.root.addWidget(sub)
        self.root.addWidget(hline())

        # username
        self.u_mode = QComboBox(); self.u_mode.addItems(["Random", "Choose myself"])
        self.username = QLineEdit()
        ur = QHBoxLayout(); ur.setContentsMargins(0, 0, 0, 0)
        ur.addWidget(self.username, 1)
        self.chk_letters = Toggle(True); self.chk_numbers = Toggle(True); self.chk_underscore = Toggle(True)
        self.root.addWidget(setting_row("Username", "", self.u_mode))
        self.root.addWidget(self.username)
        opts = QHBoxLayout()
        for lbl, tg in [("letters", self.chk_letters), ("numbers", self.chk_numbers), ("underscore", self.chk_underscore)]:
            cell = QHBoxLayout(); cell.setSpacing(6)
            cell.addWidget(tg); cell.addWidget(label(lbl, "SectionHint"))
            w = QWidget(); w.setLayout(cell); opts.addWidget(w)
        opts.addStretch(1)
        ow = QWidget(); ow.setLayout(opts); self.root.addWidget(ow)

        # password
        self.p_mode = QComboBox(); self.p_mode.addItems(["Random", "Choose myself"])
        self.password = QLineEdit()
        self.root.addWidget(setting_row("Password", "", self.p_mode))
        self.root.addWidget(self.password)

        # birthday + gender
        self.b_mode = QComboBox(); self.b_mode.addItems(["Automatic (21+)", "Choose myself (21+)"])
        self.root.addWidget(setting_row("Birthday", "Roblox gives 13+ accounts full chat; Orbit keeps it 21+.",
                                        self.b_mode))
        br = QHBoxLayout()
        self.b_year = QSpinBox(); self.b_year.setRange(1950, time.localtime().tm_year - 21)
        self.b_month = QSpinBox(); self.b_month.setRange(1, 12)
        self.b_day = QSpinBox(); self.b_day.setRange(1, 31)
        self.gender = QComboBox(); self.gender.addItems(["Unspecified", "Female", "Male"])
        for w in (QLabel("Y"), self.b_year, QLabel("M"), self.b_month, QLabel("D"), self.b_day):
            br.addWidget(w)
        br.addSpacing(10); br.addWidget(QLabel("Gender")); br.addWidget(self.gender)
        br.addStretch(1)
        bw = QWidget(); bw.setLayout(br); self.root.addWidget(bw)

        self.root.addWidget(hline())
        row = QHBoxLayout()
        gen = button("Generate", None, I["shuffle"]); gen.clicked.connect(self.generate)
        openb = button("Open sign-up in browser", "primary", I["globe"]); openb.clicked.connect(self._open_signup)
        row.addWidget(gen); row.addStretch(1); row.addWidget(openb)
        self.root.addLayout(row)
        cap = button("Created it in another browser? Capture via login", None, I["key"])
        cap.clicked.connect(self._capture)
        self.root.addWidget(cap)
        reset_b = button("Captcha keeps flagging? Reset the sign-up browser", "ghost", I["undo"])
        reset_b.setToolTip("Clears Orbit's capture-browser profile (fresh cookies/session) so the captcha stops looping.")
        reset_b.clicked.connect(self._reset_browser)
        self.root.addWidget(reset_b)
        close = QHBoxLayout(); close.addStretch(1)
        c = button("Close", "ghost"); c.clicked.connect(self.reject); close.addWidget(c)
        self.root.addLayout(close)

        self.u_mode.currentIndexChanged.connect(self._sync)
        self.p_mode.currentIndexChanged.connect(self._sync)
        self.b_mode.currentIndexChanged.connect(self._sync)
        # editing a generated value flips that field to "Choose myself"
        self.username.textEdited.connect(lambda _: self.u_mode.setCurrentIndex(1))
        self.password.textEdited.connect(lambda _: self.p_mode.setCurrentIndex(1))
        self.generate()

    def _sync(self):
        # username and password stay editable in both modes — editing one just
        # switches it to "Choose myself"; the toggles only shape what Generate rolls.
        rand_u = self.u_mode.currentIndex() == 0
        for t in (self.chk_letters, self.chk_numbers, self.chk_underscore):
            t.setEnabled(rand_u)
        manual_b = self.b_mode.currentIndex() == 1
        for w in (self.b_year, self.b_month, self.b_day):
            w.setEnabled(manual_b)

    def generate(self):
        self._sync()
        if self.u_mode.currentIndex() == 0:
            existing = {a.username for a in self.app.store.all()}
            self.username.setText(A.generate_username(
                self.chk_letters.isChecked(), self.chk_numbers.isChecked(),
                self.chk_underscore.isChecked(), existing))
        if self.p_mode.currentIndex() == 0:
            self.password.setText(A.generate_password())
        if self.b_mode.currentIndex() == 0:
            y, m, d = A.random_birthday_21_plus()
            self.b_year.setValue(y); self.b_month.setValue(m); self.b_day.setValue(d)

    def _open_signup(self):
        y, m, d = self.b_year.value(), self.b_month.value(), self.b_day.value()
        if not A.is_21_plus(y, m, d):
            self.app.toast("Birthday must be 21 or older", "warn")
            return
        username = self.username.text().strip()
        password = self.password.text()
        gender = self.gender.currentText() if self.gender.currentIndex() else ""
        fill = {"username": username, "password": password, "gender": gender, "birthday": (y, m, d)}
        # Open Roblox's sign-up page in the user's browser with every field filled,
        # then capture the account. You still solve the captcha and submit.
        if self.app.open_signup_browser(fill):
            A._copy_clipboard(password)
            self.app.toast("Opened sign-up in your browser and filled your details — solve the captcha, press "
                           "Sign Up, and Orbit captures the account automatically. (Password copied, just in case.)",
                           "info")
            self.app.log("info", f"Browser sign-up for “{username}”")
            self.accept()
            return
        # fallback: no supported browser for auto-fill — open the page plainly.
        A._copy_clipboard(password)
        import webbrowser
        webbrowser.open(A.signup_url(username, (y, m, d), gender))
        self.app.toast("No supported browser found for auto-fill — opened Roblox sign-up; password copied, so "
                       "paste the username and password yourself.", "warn")
        self.app.log("info", f"Opened external sign-up for “{username}” (no auto-fill)")

    def _capture(self):
        self.app.toast("After you finish sign-up, log in in the browser window to capture the account.", "info")
        self.app.start_browser_login()
        self.accept()

    def _reset_browser(self):
        n = A.reset_capture_browser()
        if n:
            self.app.toast(f"Reset the sign-up browser ({n} profile(s) cleared) — try “Open sign-up” again.", "success")
        else:
            self.app.toast("Sign-up browser was already clean. Close any open capture window first if the captcha persists.", "info")


# =========================================================================== accounts page
class AccountsPage(QWidget):
    def __init__(self, app: "MainWindow"):
        super().__init__()
        self.app = app
        self.cards: dict[str, AccountCard] = {}
        self._ordered: list[str] = []
        self.bus = AvatarBus(app.store.web)
        self.bus.ready.connect(self._on_avatar)

        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
        sa, lay = scroll_page()
        outer.addWidget(sa)

        right = QWidget(); rl = QHBoxLayout(right); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(8)
        add = button("Add account", "primary", I["add"]); add.clicked.connect(lambda: self._add_menu(add))
        create = button("Create account", None, I["person_add"]); create.clicked.connect(self._create)
        refresh = button("Refresh cookies", "ghost", I["refresh"])
        refresh.setToolTip("Rotate every account's cookie to a fresh one without re-logging in.")
        refresh.clicked.connect(lambda: self.app.refresh_all_cookies())
        exp = button("Export", "ghost", I["upload"]); exp.clicked.connect(self._export)
        for b in (create, refresh, exp, add):
            rl.addWidget(b)
        add_sticky_header(outer, page_header("Accounts", "Launch Roblox from any account, and keep them all in one place.", right))

        stats = QHBoxLayout(); stats.setSpacing(14)
        self.s_total = StatCard(I["people"], "Accounts", C["accent"])
        self.s_active = StatCard(I["game"], "Active now", C["success"])
        self.s_running = StatCard(I["monitor"], "Running here", C["accent2"])
        self.s_invalid = StatCard(I["shield"], "Need re-login", C["warn"])
        for s in (self.s_total, self.s_active, self.s_running, self.s_invalid):
            stats.addWidget(s, 1)
        lay.addLayout(stats)

        bar = QHBoxLayout(); bar.setSpacing(8)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search accounts…")
        self.search.addAction(_act_icon(I["search"]), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(lambda _: self._filter())
        self.search.setFixedWidth(260)
        bar.addWidget(self.search)
        self.group_filter = QComboBox(); self.group_filter.setMinimumWidth(150)
        self.group_filter.currentIndexChanged.connect(lambda _: self._filter())
        bar.addWidget(self.group_filter)
        bar.addStretch(1)
        refresh = button("Refresh status", "ghost", I["refresh"]); refresh.clicked.connect(app.refresh_presence)
        bar.addWidget(refresh)
        lay.addLayout(bar)

        self.grid = FlowGrid(360, 14)
        lay.addWidget(self.grid)

        self.empty = Card(padding=40, spacing=12)
        self.empty.lay.setAlignment(Qt.AlignCenter)
        self.empty.lay.addWidget(icon_label(I["people"], 40, C["muted"]), 0, Qt.AlignHCenter)
        t = label("No accounts yet", "CardTitle"); t.setAlignment(Qt.AlignCenter)
        h = label("Add an account by signing in, pasting a cookie, or username:password. "
                  "Everything is stored encrypted on this PC.", "SectionHint", wrap=True)
        h.setAlignment(Qt.AlignCenter); h.setMaximumWidth(420)
        self.empty.lay.addWidget(t); self.empty.lay.addWidget(h)
        er = QHBoxLayout()
        b1 = button("Log in (browser)", "primary", I["globe"]); b1.clicked.connect(app.start_browser_login)
        b2 = button("Paste cookie", None, I["cookie"]); b2.clicked.connect(self._add_cookie)
        er.addStretch(1); er.addWidget(b1); er.addWidget(b2); er.addStretch(1)
        self.empty.lay.addLayout(er)
        lay.addWidget(self.empty)
        lay.addStretch(1)

    # ------------------------------------------------------------------ add menu
    def _add_menu(self, anchor):
        m = QMenu(self)
        m.addAction(icon(I["globe"]), "Log in (browser)…", self.app.start_browser_login)
        m.addAction(icon(I["cookie"]), "Paste cookie…", self._add_cookie)
        m.addAction(icon(I["key"]), "Paste username:password…", self._add_userpass)
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _add_cookie(self):
        dlg = AddCookieDialog(self)
        if dlg.exec() == QDialog.Accepted:
            cookie, alias, desc = dlg.values()
            if cookie:
                self.app.add_account_async(lambda: self.app.store.add_by_cookie(cookie, alias, desc))

    def _add_userpass(self):
        dlg = AddUserPassDialog(self)
        if dlg.exec() == QDialog.Accepted and dlg.text().strip():
            text = dlg.text()
            self.app.import_accounts_async(text)

    def _create(self):
        CreateAccountDialog(self.app).exec()

    def _export(self):
        if not self.app.store.all():
            self.app.toast("No accounts to export", "warn")
            return
        dlg = ExportDialog(self)
        if dlg.exec() != QDialog.Accepted:
            return
        fmt, inc_c, inc_p = dlg.choice()
        ext = {"json": "json", "csv": "csv", "cookies": "txt", "userpass": "txt", "simple": "txt"}[fmt]
        path, _ = QFileDialog.getSaveFileName(self, "Export accounts", f"orbit-accounts.{ext}",
                                              f"*.{ext}")
        if path:
            try:
                self.app.store.export(path, fmt, inc_c, inc_p)
                self.app.toast(f"Exported {len(self.app.store.all())} account(s)", "success")
                self.app.log("success", f"Exported accounts to {path}")
            except Exception as e:
                self.app.toast(f"Export failed: {e}", "error")

    # ------------------------------------------------------------------ cards
    def rebuild(self):
        accs = self.app.store.all()
        ids = {a.user_id for a in accs}
        for uid in list(self.cards):
            if uid not in ids:
                self.cards.pop(uid).deleteLater()
        for a in accs:
            if a.user_id not in self.cards:
                self.cards[a.user_id] = AccountCard(self.app, a)
                self.bus.request(a.user_id)
        self._ordered = [a.user_id for a in accs]
        self._sync_group_filter()
        self._filter()

    def reorder_before(self, src_uid: str, target_uid: str):
        """Drop src just before target in the overall list, and persist it."""
        order = [a.user_id for a in self.app.store.all()]
        if src_uid not in order or target_uid not in order:
            return
        order.remove(src_uid)
        order.insert(order.index(target_uid), src_uid)
        self.app.store.reorder(order)
        self.app.refresh_accounts_ui()

    def _sync_group_filter(self):
        groups = self.app.store.groups()
        current = self.group_filter.currentData()
        self.group_filter.blockSignals(True)
        self.group_filter.clear()
        self.group_filter.addItem("All groups", None)
        for g in groups:
            self.group_filter.addItem(g, g)
        if any(not a.group for a in self.app.store.all()) and groups:
            self.group_filter.addItem("Ungrouped", "")
        idx = self.group_filter.findData(current)
        self.group_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.group_filter.setVisible(bool(groups))
        self.group_filter.blockSignals(False)

    def _filter(self):
        text = self.search.text().lower().strip()
        grp = self.group_filter.currentData()
        visible = []
        for uid in self._ordered:
            card = self.cards.get(uid)
            if card is None:
                continue
            a = card.acc
            hit = not text or text in a.title.lower() or text in a.username.lower() or \
                text in a.description.lower() or text in a.user_id or text in a.group.lower()
            if grp is not None:
                hit = hit and (a.group == grp)
            if hit:
                visible.append(card)
        # only the matching cards occupy the grid, so they reflow to the top-left
        self.grid.set_items(visible)
        self.grid.setVisible(bool(visible))
        self.empty.setVisible(not self.cards)

    def _on_avatar(self, uid: str, img):
        card = self.cards.get(uid)
        if card:
            card.set_avatar(img)

    def tick(self):
        accs = self.app.store.all()
        active = sum(1 for a in accs if self.app.account_status(a) in ("ingame", "online", "studio"))
        running = sum(1 for a in accs if self.app.account_status(a) == "running"
                      or self.app.is_running_locally(a))
        invalid = sum(1 for a in accs if not a.valid)
        self.s_total.set(str(len(accs)), f"{sum(1 for a in accs if a.cookie)} with cookies")
        self.s_active.set(str(active), "online on Roblox")
        self.s_running.set(str(running), "open on this PC")
        self.s_invalid.set(str(invalid), "cookie expired" if invalid else "all valid")
        for card in self.cards.values():
            card.refresh()


def _act_icon(glyph: str):
    from PySide6.QtGui import QAction
    from .widgets import glyph_icon
    return glyph_icon(glyph, C["muted"])

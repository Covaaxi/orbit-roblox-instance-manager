"""Roblox account manager: local encrypted storage, the web API Orbit needs,
and per-account game launching.

Everything here concerns the user's *own* accounts. Credentials never leave the
machine except in requests to Roblox's own servers (auth.roblox.com etc.), and
they are stored encrypted with Windows DPAPI, tied to the current Windows user.
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import random
import re
import string
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "Orbit"
ACCOUNTS_FILE = APP_DIR / "accounts.dat"
BROWSER_DIR = APP_DIR / "browsers"

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"

PRESENCE = {0: ("Offline", "offline"), 1: ("Online", "online"), 2: ("In game", "ingame"),
            3: ("In Studio", "studio")}


# =========================================================================== DPAPI
class _BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


def _to_blob(data: bytes) -> _BLOB:
    buf = ctypes.create_string_buffer(bytes(data), len(data))
    return _BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _from_blob(blob: _BLOB) -> bytes:
    return ctypes.string_at(blob.pbData, blob.cbData)


def dpapi_protect(data: bytes, entropy: bytes = b"Orbit.Accounts.v1") -> bytes:
    out = _BLOB()
    if not _crypt32.CryptProtectData(ctypes.byref(_to_blob(data)), "Orbit",
                                     ctypes.byref(_to_blob(entropy)), None, None,
                                     _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
        raise OSError(ctypes.get_last_error(), "CryptProtectData failed")
    try:
        return _from_blob(out)
    finally:
        _kernel32.LocalFree(out.pbData)


def dpapi_unprotect(data: bytes, entropy: bytes = b"Orbit.Accounts.v1") -> bytes:
    out = _BLOB()
    if not _crypt32.CryptUnprotectData(ctypes.byref(_to_blob(data)), None,
                                       ctypes.byref(_to_blob(entropy)), None, None,
                                       _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
        raise OSError(ctypes.get_last_error(), "CryptUnprotectData failed")
    try:
        return _from_blob(out)
    finally:
        _kernel32.LocalFree(out.pbData)


# =========================================================================== model
@dataclass
class Account:
    user_id: str
    username: str
    display_name: str = ""
    cookie: str = ""                 # .ROBLOSECURITY
    password: str = ""               # optional, if added by password
    alias: str = ""
    description: str = ""
    added: float = field(default_factory=time.time)
    last_used: float = 0.0
    last_place_id: str = ""
    last_job_id: str = ""
    last_link: str = ""              # last private-server / share link used
    last_join_kind: str = "place"    # which launch tab was used last
    group: str = ""
    pinned: bool = False             # floats to the top of the list
    order: float = 0.0               # manual sort position (drag / move-to-top)
    # transient (not persisted verbatim but fine to keep)
    valid: bool = True

    @property
    def title(self) -> str:
        return self.alias or self.display_name or self.username

    @property
    def subtitle(self) -> str:
        return f"@{self.username}" if (self.alias or self.display_name) else f"ID {self.user_id}"


class CaptchaRequired(Exception):
    """Raised when Roblox answers a password login with an Arkose challenge."""


class LoginError(Exception):
    pass


# =========================================================================== web api
class RobloxWeb:
    """Minimal Roblox web client. One instance is shared; it caches a CSRF token."""

    def __init__(self):
        self._csrf = ""
        self._lock = threading.Lock()

    # ---- low level -------------------------------------------------------
    def _request(self, method: str, url: str, cookie: str = "", csrf: str = "",
                 body: dict | None = None, extra: dict | None = None, timeout: float = 15):
        headers = {"User-Agent": UA, "Accept": "application/json"}
        if cookie:
            headers["Cookie"] = f".ROBLOSECURITY={cookie}"
        if csrf:
            headers["X-CSRF-TOKEN"] = csrf
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        else:
            data = None
        if extra:
            headers.update(extra)
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
            return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def csrf(self, cookie: str) -> str:
        """Fetch (and cache) an X-CSRF-TOKEN for this cookie."""
        with self._lock:
            status, headers, _ = self._request("POST", "https://auth.roblox.com/v2/logout", cookie=cookie)
            token = headers.get("x-csrf-token") or headers.get("X-CSRF-TOKEN") or ""
            if token:
                self._csrf = token
            return self._csrf

    # ---- account identity ------------------------------------------------
    def whoami(self, cookie: str) -> dict:
        """Returns {id, name, displayName} for the cookie, or raises LoginError."""
        status, _, body = self._request("GET", "https://users.roblox.com/v1/users/authenticated", cookie=cookie)
        if status != 200:
            raise LoginError("Cookie is invalid or expired")
        return json.loads(body)

    def user_by_username(self, username: str) -> dict | None:
        """Resolve a username to {id, name, displayName}, or None."""
        status, _, body = self._request(
            "POST", "https://users.roblox.com/v1/usernames/users",
            body={"usernames": [username], "excludeBannedUsers": False})
        if status != 200:
            return None
        data = json.loads(body).get("data") or []
        return data[0] if data else None

    def thumbnail_url(self, user_id: str) -> str | None:
        url = (f"https://thumbnails.roblox.com/v1/users/avatar-headshot"
               f"?userIds={user_id}&size=150x150&format=Png&isCircular=false")
        status, _, body = self._request("GET", url)
        if status != 200:
            return None
        data = json.loads(body).get("data") or []
        return data[0].get("imageUrl") if data else None

    def presence(self, user_ids: list[str], cookie: str) -> dict[str, dict]:
        if not user_ids:
            return {}
        csrf = self.csrf(cookie)
        status, _, body = self._request("POST", "https://presence.roblox.com/v1/presence/users",
                                        cookie=cookie, csrf=csrf,
                                        body={"userIds": [int(u) for u in user_ids]})
        if status != 200:
            return {}
        out = {}
        for p in json.loads(body).get("userPresences", []):
            out[str(p.get("userId"))] = p
        return out

    # ---- login -----------------------------------------------------------
    def login_password(self, username: str, password: str) -> str:
        """Attempt username/password login. Returns the .ROBLOSECURITY cookie.

        Roblox almost always answers with an Arkose (FunCaptcha) challenge now;
        when it does we raise CaptchaRequired so the UI can fall back to solving
        it in a real browser. We never try to defeat the challenge.
        """
        csrf = ""
        for attempt in range(2):
            status, headers, body = self._request(
                "POST", "https://auth.roblox.com/v2/login", csrf=csrf,
                body={"ctype": "Username", "cvalue": username, "password": password})
            if status == 403 and (headers.get("x-csrf-token") or headers.get("X-CSRF-TOKEN")) and attempt == 0:
                csrf = headers.get("x-csrf-token") or headers.get("X-CSRF-TOKEN")
                continue
            if status == 200:
                cookie = _extract_cookie(headers.get("Set-Cookie", ""))
                if cookie:
                    return cookie
                raise LoginError("Logged in but no cookie was returned")
            # challenge?
            if headers.get("rblx-challenge-id") or headers.get("rblx-challenge-type") or status in (403, 429):
                txt = body.decode("utf-8", "ignore").lower()
                if "captcha" in txt or "challenge" in txt or headers.get("rblx-challenge-id"):
                    raise CaptchaRequired()
                raise LoginError(_first_error(body) or f"Login failed (HTTP {status})")
            raise LoginError(_first_error(body) or f"Login failed (HTTP {status})")
        raise CaptchaRequired()

    # ---- launching -------------------------------------------------------
    def auth_ticket(self, cookie: str) -> str:
        csrf = self.csrf(cookie)
        status, headers, _ = self._request(
            "POST", "https://auth.roblox.com/v1/authentication-ticket/", cookie=cookie, csrf=csrf,
            body={}, extra={"Referer": "https://www.roblox.com/", "Origin": "https://www.roblox.com"})
        ticket = headers.get("rbx-authentication-ticket") or headers.get("Rbx-Authentication-Ticket")
        if not ticket:
            raise LoginError("Could not get an authentication ticket (cookie may be expired)")
        return ticket

    # ---- server browsing / region ---------------------------------------
    def list_servers(self, place_id: str, limit: int = 100, cookie: str = "") -> list[dict]:
        """Public running servers for a place: [{id, playing, maxPlayers, fps, ping}].

        `ping`/`fps` are server-reported averages (not *your* latency) and carry no
        region — but they're enough to avoid full or struggling servers. Pages up to
        `limit` entries. Returns [] on error."""
        out: list[dict] = []
        cursor = ""
        base = f"https://games.roblox.com/v1/games/{place_id}/servers/Public?limit=100"
        for _ in range(10):
            url = base + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else "")
            status, _h, body = self._request("GET", url, cookie=cookie)
            if status != 200:
                break
            try:
                data = json.loads(body)
            except Exception:
                break
            for s in data.get("data") or []:
                out.append({"id": s.get("id"), "playing": s.get("playing") or 0,
                            "maxPlayers": s.get("maxPlayers") or 0,
                            "fps": s.get("fps") or 0.0, "ping": s.get("ping") or 0})
                if len(out) >= limit:
                    return out
            cursor = data.get("nextPageCursor") or ""
            if not cursor:
                break
        return out

    def pick_server(self, place_id: str, cookie: str = "", prefer_empty: bool = True) -> str | None:
        """A healthy, non-full server's jobId for the place, or None.

        Drops full servers, prefers the lowest reported ping among those with a free
        slot and a sane fps. `prefer_empty` favours lighter servers on ties."""
        servers = self.list_servers(place_id, cookie=cookie)
        usable = [s for s in servers if s["maxPlayers"] and s["playing"] < s["maxPlayers"]]
        if not usable:
            return None

        def score(s):
            headroom = s["maxPlayers"] - s["playing"]
            fill = (s["playing"] / s["maxPlayers"]) if s["maxPlayers"] else 1.0
            # low ping first, then (optionally) emptier, then more headroom
            return (s["ping"] or 9999, fill if prefer_empty else -headroom, -headroom)

        usable.sort(key=score)
        return usable[0]["id"]

    def pick_server_in_region(self, place_id: str, cookie: str, region: str,
                              probe: int = 8, log=lambda *a: None) -> str | None:
        """A non-full server's jobId whose datacenter is in `region` (na/sa/eu/as/oc),
        or None. Geolocates up to `probe` candidate servers' IPs — gentle + slow, so
        this is the experimental region path. Falls back to None (caller uses best
        ping) when nothing matches."""
        want = _REGION_TO_CONTINENTS.get(region)
        if not want:
            return None
        servers = self.list_servers(place_id, cookie=cookie)
        usable = [s for s in servers if s["maxPlayers"] and s["playing"] < s["maxPlayers"]]
        usable.sort(key=lambda s: (s["ping"] or 9999, s["playing"]))
        cands = usable[:probe]
        ip_by_job = {}
        for s in cands:
            ip = self.resolve_server_ip(place_id, s["id"], cookie)
            if ip:
                ip_by_job[s["id"]] = ip
            time.sleep(0.4)   # be gentle on the join endpoint
        geo = geolocate_ips(list(ip_by_job.values()))
        for s in cands:
            ip = ip_by_job.get(s["id"])
            if ip and geo.get(ip, "") in want:
                log("info", f"Region match: server in {geo.get(ip)} ({ip})")
                return s["id"]
        return None

    def resolve_server_ip(self, place_id: str, job_id: str, cookie: str) -> str | None:
        """The datacenter IP of a specific server via the game-join negotiation, or
        None. Used (sparingly) to geolocate a server for region preference. Requires
        a valid cookie + CSRF. Call gently — this is the real join endpoint."""
        csrf = self.csrf(cookie)
        status, _h, body = self._request(
            "POST", "https://gamejoin.roblox.com/v1/join-game-instance", cookie=cookie, csrf=csrf,
            body={"placeId": int(place_id), "gameId": job_id, "gameJoinAttemptId": job_id},
            extra={"Referer": "https://www.roblox.com/", "Origin": "https://www.roblox.com",
                   "User-Agent": "Roblox/WinInet"})
        if status != 200:
            return None
        try:
            data = json.loads(body)
        except Exception:
            return None
        ip = ((data.get("joinScript") or {}).get("Udmux") or {}).get("Address") \
            or (data.get("joinScript") or {}).get("MachineAddress")
        return ip or None

    def build_launch_uri(self, ticket: str, place_id: str = "", job_id: str = "",
                         access_code: str = "", link_code: str = "", locale: str = "en_us") -> str:
        btid = random.randint(10_000_000, 1_000_000_000_000)
        base = "https://assetgame.roblox.com/game/PlaceLauncher.ashx"
        q = {"browserTrackerId": btid, "placeId": place_id, "isPlayTogetherGame": "false"}
        if access_code or link_code:
            q["request"] = "RequestPrivateGame"
            if access_code:
                q["accessCode"] = access_code
            if link_code:
                q["linkCode"] = link_code
        elif job_id:
            q["request"] = "RequestGameJob"
            q["gameId"] = job_id
        else:
            q["request"] = "RequestGame"
        launcher = base + "?" + urllib.parse.urlencode(q)
        parts = [
            "roblox-player:1",
            "launchmode:play",
            f"gameinfo:{ticket}",
            f"launchtime:{int(time.time() * 1000)}",
            f"placelauncherurl:{urllib.parse.quote(launcher, safe='')}",
            f"browsertrackerid:{btid}",
            f"robloxLocale:{locale or 'en_us'}",
            f"gameLocale:{locale or 'en_us'}",
            "channel:",
        ]
        return "+".join(parts)

    def launch(self, account: Account, place_id: str = "", job_id: str = "",
               access_code: str = "", link_code: str = "", locale: str = "en_us") -> None:
        ticket = self.auth_ticket(account.cookie)
        uri = self.build_launch_uri(ticket, place_id, job_id, access_code, link_code, locale=locale)
        account.last_used = time.time()
        if place_id:
            account.last_place_id = place_id
            account.last_job_id = job_id
        ctypes.windll.shell32.ShellExecuteW(None, "open", uri, None, None, 1)


def _extract_cookie(set_cookie: str) -> str:
    m = re.search(r"\.ROBLOSECURITY=([^;]+)", set_cookie or "")
    return m.group(1) if m else ""


def _first_error(body: bytes) -> str:
    try:
        errs = json.loads(body).get("errors") or []
        return errs[0].get("message", "") if errs else ""
    except Exception:
        return ""


# Orbit region code -> ip-api continentCode(s)
_REGION_TO_CONTINENTS = {
    "na": {"NA"}, "sa": {"SA"}, "eu": {"EU"}, "as": {"AS"}, "oc": {"OC"}, "af": {"AF"},
}


def geolocate_ips(ips: list[str]) -> dict[str, str]:
    """Map each IP to its continent code (NA/SA/EU/AS/OC/AF) via the free ip-api
    batch endpoint. Best-effort — returns {} on any failure. Sends only server IPs,
    never any user data."""
    uniq = [i for i in dict.fromkeys(ips) if i][:100]
    if not uniq:
        return {}
    try:
        req = urllib.request.Request(
            "http://ip-api.com/batch?fields=query,continentCode,status",
            data=json.dumps(uniq).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "Orbit"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read())
        return {d.get("query"): (d.get("continentCode") or "")
                for d in data if isinstance(d, dict) and d.get("status") == "success"}
    except Exception:
        return {}


# =========================================================================== store
class AccountStore:
    def __init__(self, logger=None):
        self.accounts: dict[str, Account] = {}   # user_id -> Account
        self._log = logger or (lambda lvl, msg: None)
        self.web = RobloxWeb()

    # ---- persistence -----------------------------------------------------
    def load(self) -> None:
        if not ACCOUNTS_FILE.exists():
            return
        try:
            raw = ACCOUNTS_FILE.read_bytes()
            data = json.loads(dpapi_unprotect(raw).decode("utf-8"))
            for a in data.get("accounts", []):
                known = {k: v for k, v in a.items() if k in Account.__dataclass_fields__}
                acc = Account(**known)
                self.accounts[acc.user_id] = acc
            self._seed_order()
            self._log("info", f"Loaded {len(self.accounts)} account(s)")
        except Exception as e:
            self._log("error", f"Could not read accounts file: {e}")

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "accounts": [asdict(a) for a in self.accounts.values()]}
        blob = dpapi_protect(json.dumps(payload).encode("utf-8"))
        tmp = ACCOUNTS_FILE.with_suffix(".tmp")
        tmp.write_bytes(blob)
        os.replace(tmp, ACCOUNTS_FILE)

    # ---- adding ----------------------------------------------------------
    def add_by_cookie(self, cookie: str, alias: str = "", description: str = "") -> Account:
        cookie = _clean_cookie(cookie)
        info = self.web.whoami(cookie)
        uid = str(info["id"])
        acc = self.accounts.get(uid) or Account(user_id=uid, username=info["name"],
                                                order=self._next_order())
        acc.username = info["name"]
        acc.display_name = info.get("displayName", "") or info["name"]
        acc.cookie = cookie
        acc.valid = True
        if alias:
            acc.alias = alias
        if description:
            acc.description = description
        self.accounts[uid] = acc
        self.save()
        self._log("success", f"Added {acc.title}")
        return acc

    def add_by_password(self, username: str, password: str, alias: str = "", description: str = "") -> Account:
        cookie = self.web.login_password(username, password)
        acc = self.add_by_cookie(cookie, alias, description)
        acc.password = password
        self.save()
        return acc

    # ---- cookie refresh --------------------------------------------------
    def refresh_account(self, acc: Account) -> bool:
        """Rotate one account's cookie to a fresh one without re-login. Updates
        and saves on success. Returns True if the cookie was refreshed."""
        if not acc.cookie:
            return False
        fresh = refresh_cookie(acc.cookie)
        if fresh and fresh != acc.cookie:
            acc.cookie = fresh
            acc.valid = True
            acc.last_used = time.time()
            self.save()
            self._log("success", f"Refreshed cookie for {acc.title}")
            return True
        return False

    def refresh_all(self) -> tuple[int, int]:
        """Refresh every account's cookie. Returns (refreshed, failed)."""
        ok = fail = 0
        for acc in list(self.accounts.values()):
            try:
                if self.refresh_account(acc):
                    ok += 1
                else:
                    fail += 1
            except Exception:
                fail += 1
        self._log("info", f"Cookie refresh: {ok} refreshed, {fail} unchanged/failed")
        return ok, fail

    def import_text(self, text: str) -> tuple[int, int, list[str]]:
        """Import many lines of `.ROBLOSECURITY` cookies or `username:password`.

        Returns (added, failed, messages). Password lines that hit a captcha are
        reported so the user can finish them in a browser.
        """
        added = failed = 0
        msgs: list[str] = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                if "_|WARNING:-DO-NOT-SHARE" in line or line.startswith(".ROBLOSECURITY") or len(line) > 200:
                    self.add_by_cookie(line)
                    added += 1
                elif ":" in line:
                    user, pwd = line.split(":", 1)
                    self.add_by_password(user.strip(), pwd.strip())
                    added += 1
                else:
                    failed += 1
                    msgs.append(f"Skipped unrecognised line: {line[:24]}…")
            except CaptchaRequired:
                failed += 1
                msgs.append(f"{line.split(':')[0][:20]}: needs a captcha — add it with “Log in (browser)”")
            except Exception as e:
                failed += 1
                msgs.append(f"{line[:20]}…: {e}")
        if added:
            self.save()
        return added, failed, msgs

    # ---- editing ---------------------------------------------------------
    def set_alias(self, acc: Account, alias: str) -> None:
        acc.alias = alias.strip()
        self.save()

    def set_description(self, acc: Account, desc: str) -> None:
        acc.description = desc.strip()
        self.save()

    def set_group(self, acc: Account, group: str) -> None:
        acc.group = group.strip()
        self.save()

    def groups(self) -> list[str]:
        """Distinct, non-empty group names, sorted."""
        return sorted({a.group.strip() for a in self.accounts.values() if a.group.strip()},
                      key=str.lower)

    # ---- ordering --------------------------------------------------------
    def _next_order(self) -> float:
        """An order value that puts a new account at the bottom of the list."""
        return max((a.order for a in self.accounts.values()), default=0.0) + 1.0

    def _seed_order(self) -> None:
        """First run after upgrading: give every account a stable order so the
        list keeps the grouping/alphabetical order people were used to, before
        manual drag-ordering takes over."""
        accs = list(self.accounts.values())
        if len(accs) > 1 and all(a.order == 0.0 for a in accs):
            for i, a in enumerate(sorted(accs, key=lambda x: (x.group.lower(), x.title.lower()))):
                a.order = float(i + 1)

    def set_pinned(self, acc: Account, pinned: bool) -> None:
        acc.pinned = bool(pinned)
        self.save()

    def move_to_top(self, acc: Account) -> None:
        acc.order = min((a.order for a in self.accounts.values()), default=0.0) - 1.0
        self.save()

    def reorder(self, ordered_ids: list[str]) -> None:
        """Assign sequential order values from a full list of user_ids."""
        for i, uid in enumerate(ordered_ids):
            a = self.accounts.get(uid)
            if a:
                a.order = float(i)
        self.save()

    def remove(self, acc: Account) -> None:
        self.accounts.pop(acc.user_id, None)
        self.save()
        self._log("warn", f"Removed {acc.title}")

    def refresh_validity(self, acc: Account) -> bool:
        try:
            info = self.web.whoami(acc.cookie)
            acc.username = info["name"]
            acc.display_name = info.get("displayName", "") or info["name"]
            acc.valid = True
        except Exception:
            acc.valid = False
        return acc.valid

    # ---- export ----------------------------------------------------------
    def all(self) -> list[Account]:
        # pinned first, then the manual order, then alphabetical as a tiebreak.
        return sorted(self.accounts.values(),
                      key=lambda a: (not a.pinned, a.order, a.title.lower()))

    def export(self, path: str, fmt: str, include_cookies: bool, include_passwords: bool) -> None:
        accs = self.all()
        p = Path(path)
        if fmt == "json":
            out = []
            for a in accs:
                d = {"user_id": a.user_id, "username": a.username, "display_name": a.display_name,
                     "alias": a.alias, "description": a.description, "group": a.group}
                if include_cookies:
                    d["cookie"] = a.cookie
                if include_passwords:
                    d["password"] = a.password
                out.append(d)
            p.write_text(json.dumps(out, indent=2), "utf-8")
        elif fmt == "csv":
            import csv
            cols = ["user_id", "username", "display_name", "alias", "description", "group"]
            if include_passwords:
                cols.append("password")
            if include_cookies:
                cols.append("cookie")
            with open(p, "w", newline="", encoding="utf-8") as f:
                wtr = csv.writer(f)
                wtr.writerow(cols)
                for a in accs:
                    wtr.writerow([getattr(a, c) for c in cols])
        elif fmt == "cookies":
            p.write_text("\n".join(a.cookie for a in accs if a.cookie), "utf-8")
        elif fmt == "userpass":
            p.write_text("\n".join(f"{a.username}:{a.password}" for a in accs if a.password), "utf-8")
        elif fmt == "simple":
            # [Display Name] - [Username]:[Password] — one per line, needs a password
            lines = []
            for a in accs:
                if not a.password:
                    continue
                display = a.display_name or a.username
                lines.append(f"{display} - {a.username}:{a.password}")
            p.write_text("\n".join(lines), "utf-8")


def _clean_cookie(cookie: str) -> str:
    cookie = cookie.strip()
    m = re.search(r"\.ROBLOSECURITY=([^;]+)", cookie)
    if m:
        cookie = m.group(1)
    return cookie.strip().strip('"')


# =========================================================================== open in browser
# Chromium-based browsers Orbit can drive over the DevTools protocol. Any of
# them accepts --remote-debugging-port, so cookie injection works the same way.
# Order here is the auto-detect priority. (kind, label, [candidate paths])
def _browser_defs() -> list[tuple[str, str, list[str]]]:
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pfx86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    return [
        ("chrome", "Chrome", [
            rf"{pf}\Google\Chrome\Application\chrome.exe",
            rf"{pfx86}\Google\Chrome\Application\chrome.exe",
            rf"{local}\Google\Chrome\Application\chrome.exe"]),
        ("edge", "Edge", [
            rf"{pfx86}\Microsoft\Edge\Application\msedge.exe",
            rf"{pf}\Microsoft\Edge\Application\msedge.exe"]),
        ("brave", "Brave", [
            rf"{pf}\BraveSoftware\Brave-Browser\Application\brave.exe",
            rf"{pfx86}\BraveSoftware\Brave-Browser\Application\brave.exe",
            rf"{local}\BraveSoftware\Brave-Browser\Application\brave.exe"]),
        ("vivaldi", "Vivaldi", [
            rf"{local}\Vivaldi\Application\vivaldi.exe",
            rf"{pf}\Vivaldi\Application\vivaldi.exe",
            rf"{pfx86}\Vivaldi\Application\vivaldi.exe"]),
        ("opera", "Opera", [
            rf"{local}\Programs\Opera\launcher.exe",
            rf"{local}\Programs\Opera\opera.exe"]),
        ("operagx", "Opera GX", [
            rf"{local}\Programs\Opera GX\launcher.exe",
            rf"{local}\Programs\Opera GX\opera.exe"]),
        ("chromium", "Chromium", [
            rf"{local}\Chromium\Application\chrome.exe",
            rf"{pf}\Chromium\Application\chrome.exe"]),
    ]


def _browser_candidates() -> list[tuple[str, str, str]]:
    """Installed supported browsers as (path, kind, label), in detect order."""
    found = []
    for kind, label, paths in _browser_defs():
        for p in paths:
            if os.path.exists(p):
                found.append((p, kind, label))
                break
    return found


def browser_choices() -> list[tuple[str, str]]:
    """(kind, label) for every installed supported browser — for the settings
    dropdown. Always starts with ('auto', 'Auto-detect')."""
    return [("auto", "Auto-detect")] + [(k, l) for _, k, l in _browser_candidates()]


def _find_browser(prefer: str = "") -> tuple[str, str] | None:
    """Returns (path, kind). If `prefer` names an installed supported browser,
    use it; otherwise fall back to the first one detected."""
    cands = _browser_candidates()
    if not cands:
        return None
    if prefer and prefer != "auto":
        for path, kind, _ in cands:
            if kind == prefer:
                return path, kind
    return cands[0][0], cands[0][1]


def reset_capture_browser() -> int:
    """Delete Orbit's capture-browser profiles (the `_login` profile and every
    `_signup_*` profile) so a captcha-flagged session starts completely clean —
    fresh cookies and storage. Profiles still locked by an open browser are left
    in place (the next sign-up uses a brand-new profile anyway). Returns how many
    profile folders were removed."""
    import shutil
    n = 0
    targets = list(BROWSER_DIR.glob("_signup_*"))
    login = BROWSER_DIR / "_login"
    if login.exists():
        targets.append(login)
    for d in targets:
        before = d.exists()
        shutil.rmtree(d, ignore_errors=True)
        if before and not d.exists():
            n += 1
    return n


def refresh_cookie(cookie: str) -> str | None:
    """Rotate a `.ROBLOSECURITY` cookie to a fresh one **without re-login**, using
    Roblox's authentication-ticket redeem flow (the same trick account managers
    use to keep sessions alive). Returns the new cookie string, or None if it
    couldn't be refreshed (e.g. the cookie is already invalid/expired).

    This never changes the password or signs anyone out — it just asks Roblox for
    a freshly-rotated session cookie for the same session.
    """
    import urllib.error as ue
    import urllib.request as ur
    cookie = _clean_cookie(cookie)
    if not cookie:
        return None
    base = {
        "User-Agent": UA,
        "Cookie": f".ROBLOSECURITY={cookie}",
        "Referer": "https://www.roblox.com/",
        "Origin": "https://www.roblox.com",
        "Content-Type": "application/json",
    }
    TICKET = "https://auth.roblox.com/v1/authentication-ticket/"
    REDEEM = "https://auth.roblox.com/v1/authentication-ticket/redeem"

    def post(url, headers, data=b"{}"):
        req = ur.Request(url, data=data, method="POST", headers=headers)
        try:
            return ur.urlopen(req, timeout=10)
        except ue.HTTPError as e:
            return e  # still exposes .headers

    try:
        # 1) a POST without the CSRF token returns 403 + the token to use
        r0 = post(TICKET, base)
        csrf = r0.headers.get("x-csrf-token")
        if not csrf:
            return None
        h = {**base, "X-CSRF-TOKEN": csrf}
        # 2) request an authentication ticket
        r1 = post(TICKET, h)
        ticket = r1.headers.get("rbx-authentication-ticket")
        if not ticket:
            return None
        # 3) redeem it — the response's Set-Cookie carries a fresh .ROBLOSECURITY
        r2 = post(REDEEM, {**h, "RBXAuthenticationNegotiation": "1"},
                  data=json.dumps({"authenticationTicket": ticket}).encode())
        for sc in (r2.headers.get_all("Set-Cookie") or []):
            m = re.search(r"\.ROBLOSECURITY=([^;]+)", sc)
            if m and len(m.group(1)) > 100 and "DELETED" not in m.group(1):
                return m.group(1)
    except Exception:
        return None
    return None


def open_in_browser(account: Account, log=lambda l, m: None, prefer: str = "",
                    url: str = "") -> tuple[bool, str]:
    """Open roblox.com signed in as this account, in its own browser profile.

    Uses the browser's DevTools protocol to set the account cookie, which is the
    only way to place an httpOnly cookie. Falls back to opening the profile and
    copying the cookie to the clipboard if the protocol handshake fails.
    `prefer` is a browser kind (chrome/edge/brave/…) or "auto". `url` lands on a
    specific page (e.g. a private-server link to join) instead of the home page.
    """
    import socket
    import subprocess

    found = _find_browser(prefer)
    if not found:
        return False, "No supported browser found (Chrome, Edge, Brave, Vivaldi, Opera, Chromium)"
    path, kind = found
    profile = BROWSER_DIR / account.user_id
    profile.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    args = [path, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
            "--no-first-run", "--no-default-browser-check", "--new-window", "about:blank"]
    try:
        subprocess.Popen(args, close_fds=True)
    except OSError as e:
        return False, f"Could not start {kind}: {e}"

    ws_url = None
    for _ in range(40):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1) as r:
                ws_url = json.loads(r.read()).get("webSocketDebuggerUrl")
            if ws_url:
                break
        except Exception:
            time.sleep(0.25)
    if not ws_url:
        _copy_clipboard(account.cookie)
        return True, f"Opened {kind}; cookie copied to clipboard (couldn't auto-sign-in)"

    try:
        ws = _MiniWS(ws_url)
        ws.call("Target.setDiscoverTargets", {"discover": True})
        # create a fresh tab we control
        res = ws.call("Target.createTarget", {"url": "about:blank"})
        target_id = res["result"]["targetId"]
        attach = ws.call("Target.attachToTarget", {"targetId": target_id, "flatten": True})
        session = attach["result"]["sessionId"]
        ws.call("Network.setCookie", {
            "name": ".ROBLOSECURITY", "value": account.cookie, "domain": ".roblox.com",
            "path": "/", "secure": True, "httpOnly": True, "sameSite": "Lax",
            "expires": time.time() + 86400 * 365,
        }, session=session)
        ws.call("Page.navigate", {"url": url or "https://www.roblox.com/home"}, session=session)
        ws.close()
        account.last_used = time.time()
        return True, f"Opened {account.title} in {kind}"
    except Exception as e:
        _copy_clipboard(account.cookie)
        return True, f"Opened {kind}; cookie copied to clipboard ({e})"


def _free_port() -> int:
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _copy_clipboard(text: str) -> None:
    try:
        import subprocess
        subprocess.run(["clip"], input=text.encode("utf-16"), check=False)
    except Exception:
        pass


def login_capture(store: "AccountStore", on_result, log=lambda l, m: None,
                  timeout: float = 300, stop_flag=None, prefer: str = "") -> None:
    """Open Roblox's login page in a browser, wait for the user to sign in
    (solving any captcha themselves), then capture the resulting cookie and add
    the account. Runs synchronously — call it on a worker thread.
    `prefer` is a browser kind (chrome/edge/brave/…) or "auto".
    """
    import subprocess

    found = _find_browser(prefer)
    if not found:
        on_result(None, "No supported browser found for login (Chrome, Edge, Brave, Vivaldi, Opera, Chromium)")
        return
    path, kind = found
    profile = BROWSER_DIR / "_login"
    profile.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    args = [path, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
            "--no-first-run", "--no-default-browser-check", "--new-window",
            "https://www.roblox.com/login"]
    try:
        subprocess.Popen(args, close_fds=True)
    except OSError as e:
        on_result(None, f"Could not start {kind}: {e}")
        return

    ws_url = None
    for _ in range(40):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1) as r:
                ws_url = json.loads(r.read()).get("webSocketDebuggerUrl")
            if ws_url:
                break
        except Exception:
            time.sleep(0.3)
    if not ws_url:
        on_result(None, f"Opened {kind}, but couldn't read its login cookie automatically")
        return

    log("info", "Waiting for you to sign in in the browser…")
    try:
        ws = _MiniWS(ws_url)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if stop_flag is not None and stop_flag():
                ws.close()
                on_result(None, "Browser login cancelled")
                return
            res = ws.call("Storage.getCookies", {})
            for c in res.get("result", {}).get("cookies", []):
                if c.get("name") == ".ROBLOSECURITY" and len(c.get("value", "")) > 100:
                    try:
                        acc = store.add_by_cookie(c["value"])
                        ws.close()
                        on_result(acc, f"Signed in as {acc.title}")
                        return
                    except Exception:
                        pass  # cookie not ready yet
            time.sleep(2)
        ws.close()
        on_result(None, "Login timed out — no sign-in detected")
    except Exception as e:
        on_result(None, f"Browser login failed: {e}")


# React-aware fill for Roblox's own sign-up page. Never clicks Sign Up and never
# touches the captcha — the human does that. Mirrors the old in-app _FILL_JS.
_SIGNUP_FILL_JS = """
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


def _attach_page(ws, url_hint: str):
    """Attach to a DevTools page target whose URL contains url_hint (else the
    first page), enable Runtime on it, and return the sessionId."""
    try:
        res = ws.call("Target.getTargets", {})
        targets = res.get("result", {}).get("targetInfos", [])
        page = next((t for t in targets if t.get("type") == "page" and url_hint in (t.get("url") or "")), None)
        if page is None:
            page = next((t for t in targets if t.get("type") == "page"), None)
        if page is None:
            return None
        att = ws.call("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True})
        session = att.get("result", {}).get("sessionId")
        if session:
            ws.call("Runtime.enable", {}, session=session)
        return session
    except Exception:
        return None


def signup_capture(store: "AccountStore", fill: dict, on_result, log=lambda l, m: None,
                   timeout: float = 420, stop_flag=None, prefer: str = "") -> None:
    """Open Roblox's sign-up page in the external browser with the fields already
    filled in (username, password, gender; birthday via the URL), wait for the
    person to solve the captcha and submit, then capture the new account's cookie.

    The human always solves the captcha and presses Sign Up — Orbit only pre-fills
    and never submits the form. Runs synchronously — call it on a worker thread.
    """
    import shutil
    import subprocess

    found = _find_browser(prefer)
    if not found:
        on_result(None, "No supported browser found for sign-up (Chrome, Edge, Brave, Vivaldi, Opera, Chromium)")
        return
    path, kind = found

    # Fresh profile each time so a previous sign-up's cookie can't be mistaken for
    # a new account. Prune old ones first (ignore any still locked / in use).
    for old in BROWSER_DIR.glob("_signup_*"):
        shutil.rmtree(old, ignore_errors=True)
    profile = BROWSER_DIR / f"_signup_{int(time.time())}"
    profile.mkdir(parents=True, exist_ok=True)

    y, m, d = fill.get("birthday", (0, 0, 0))
    url = signup_url(birthday=(y, m, d) if (y and m and d) else None)
    port = _free_port()
    args = [path, f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
            "--no-first-run", "--no-default-browser-check", "--new-window", url]
    try:
        subprocess.Popen(args, close_fds=True)
    except OSError as e:
        on_result(None, f"Could not start {kind}: {e}")
        return

    ws_url = None
    for _ in range(40):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1) as r:
                ws_url = json.loads(r.read()).get("webSocketDebuggerUrl")
            if ws_url:
                break
        except Exception:
            time.sleep(0.3)
    if not ws_url:
        on_result(None, f"Opened {kind}, but couldn't drive it to pre-fill the form")
        return

    js = (_SIGNUP_FILL_JS
          .replace("%U", json.dumps(fill.get("username", "")))
          .replace("%P", json.dumps(fill.get("password", "")))
          .replace("%G", json.dumps(fill.get("gender", ""))))

    log("info", "Filling the sign-up form — solve the captcha and press Sign Up…")
    try:
        ws = _MiniWS(ws_url)
        session = _attach_page(ws, "roblox")
        if session:
            # React may still be mounting; fill a few times
            for _ in range(6):
                try:
                    ws.call("Runtime.evaluate", {"expression": js, "returnByValue": True}, session=session)
                except Exception:
                    pass
                time.sleep(1.2)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if stop_flag is not None and stop_flag():
                ws.close()
                on_result(None, "Sign-up cancelled")
                return
            res = ws.call("Storage.getCookies", {})
            for c in res.get("result", {}).get("cookies", []):
                if c.get("name") == ".ROBLOSECURITY" and len(c.get("value", "")) > 100:
                    try:
                        acc = store.add_by_cookie(c["value"])
                        ws.close()
                        on_result(acc, f"Account created — added {acc.title}")
                        return
                    except Exception:
                        pass  # cookie not ready / not valid yet
            time.sleep(2)
        ws.close()
        on_result(None, "Sign-up timed out — no new account detected")
    except Exception as e:
        on_result(None, f"Sign-up capture failed: {e}")


class _MiniWS:
    """A tiny synchronous WebSocket client (stdlib only) for the DevTools protocol."""

    def __init__(self, url: str):
        import socket
        self._id = 0
        u = urllib.parse.urlparse(url)
        host, port = u.hostname, u.port or 80
        self.sock = socket.create_connection((host, port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {u.path or '/'} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        self._buf = b""
        while b"\r\n\r\n" not in self._buf:
            self._buf += self.sock.recv(4096)
        self._buf = self._buf.split(b"\r\n\r\n", 1)[1]

    def _send(self, payload: bytes) -> None:
        header = bytearray([0x81])  # FIN + text
        mask = os.urandom(4)
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += n.to_bytes(2, "big")
        else:
            header.append(0x80 | 127)
            header += n.to_bytes(8, "big")
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _recv(self) -> bytes:
        def read(n):
            while len(self._buf) < n:
                self._buf += self.sock.recv(4096)
            out, self._buf = self._buf[:n], self._buf[n:]
            return out
        b0, b1 = read(2)
        length = b1 & 0x7F
        if length == 126:
            length = int.from_bytes(read(2), "big")
        elif length == 127:
            length = int.from_bytes(read(8), "big")
        return read(length)

    def call(self, method: str, params: dict, session: str = "") -> dict:
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params}
        if session:
            msg["sessionId"] = session
        self._send(json.dumps(msg).encode())
        for _ in range(40):
            data = json.loads(self._recv())
            if data.get("id") == self._id:
                return data
        return {}

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


# =========================================================================== signup helper
ADJ = ["Swift", "Cosmic", "Shadow", "Golden", "Silent", "Crimson", "Frost", "Lunar", "Solar",
       "Turbo", "Hyper", "Mega", "Neon", "Pixel", "Cyber", "Electric", "Mystic", "Royal",
       "Savage", "Rapid", "Blazing", "Frozen", "Stealth", "Iron", "Steel", "Phantom", "Rogue",
       "Noble", "Vivid", "Prime", "Ultra", "Atomic", "Galactic", "Stellar", "Radiant", "Obsidian",
       "Emerald", "Scarlet", "Azure", "Onyx", "Molten", "Arctic", "Thunder", "Storm", "Ember",
       "Venom", "Toxic", "Feral", "Primal", "Ancient", "Eternal", "Infinite", "Spectral",
       "Quantum", "Chrome", "Diamond", "Platinum", "Titan", "Vortex", "Wild", "Dark", "Bright",
       "Grim", "Fierce", "Rabid", "Sly", "Bold", "Lone", "Elite", "Alpha", "Omega", "Astral"]
NOUN = ["Falcon", "Tiger", "Wolf", "Dragon", "Comet", "Raptor", "Phoenix", "Panther", "Viper",
        "Knight", "Ninja", "Pilot", "Ranger", "Hawk", "Fox", "Bear", "Shark", "Eagle",
        "Cobra", "Lynx", "Jaguar", "Falconer", "Hunter", "Wraith", "Specter", "Reaper", "Warden",
        "Titan", "Golem", "Griffin", "Hydra", "Kraken", "Basilisk", "Serpent", "Scorpion", "Rhino",
        "Bison", "Mammoth", "Stallion", "Puma", "Leopard", "Cheetah", "Owl", "Raven", "Crow",
        "Vulture", "Osprey", "Mantis", "Hornet", "Wasp", "Drake", "Wyvern", "Sentinel", "Guardian",
        "Vanguard", "Paladin", "Samurai", "Ronin", "Nomad", "Outlaw", "Bandit", "Marauder", "Pirate",
        "Captain", "Warlock", "Mage", "Templar", "Crusader", "Gladiator", "Warrior", "Rider"]


def generate_username(use_letters=True, use_numbers=True, use_underscore=True, existing=frozenset()) -> str:
    for _ in range(200):
        parts = []
        if use_letters:
            parts.append(random.choice(ADJ) + random.choice(NOUN))
        else:
            parts.append("".join(random.choice(string.digits) for _ in range(6)))
        if use_underscore and use_letters:
            parts.insert(1, "_")
        if use_numbers:
            parts.append(str(random.randint(1, 9999)))
        name = "".join(parts)[:20]
        if name.lower() not in {e.lower() for e in existing}:
            return name
    return "OrbitUser" + str(random.randint(1000, 9999999))


def generate_password(length: int = 14) -> str:
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, "!@#$%^&*-_?"]
    while True:
        chars = [random.choice(p) for p in pools]
        chars += [random.choice("".join(pools)) for _ in range(length - len(pools))]
        random.shuffle(chars)
        pw = "".join(chars)
        # Roblox rejects passwords that contain the obvious weak patterns
        if not re.search(r"(.)\1\1", pw):
            return pw


def random_birthday_21_plus() -> tuple[int, int, int]:
    """A random date of birth between 21 and 45 years ago. (year, month, day)"""
    today = time.localtime()
    age = random.randint(21, 45)
    year = today.tm_year - age
    month = random.randint(1, 12)
    day = random.randint(1, 28)
    return year, month, day


def is_21_plus(year: int, month: int, day: int) -> bool:
    t = time.localtime()
    age = t.tm_year - year - ((t.tm_mon, t.tm_mday) < (month, day))
    return age >= 21


def signup_url(username: str = "", birthday: tuple[int, int, int] | None = None, gender: str = "") -> str:
    """URL of Roblox's own sign-up page, pre-filled where the site allows it.

    Orbit never submits this form or solves the captcha — the person completes
    and verifies the account themselves. This only saves typing.
    """
    params = {}
    if username:
        params["username"] = username
    if birthday:
        y, m, d = birthday
        params["birthday"] = f"{y:04d}-{m:02d}-{d:02d}"
    if gender:
        params["gender"] = gender
    base = "https://www.roblox.com/CreateAccount"
    return base + ("?" + urllib.parse.urlencode(params) if params else "")

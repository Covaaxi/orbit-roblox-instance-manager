"""Roblox instance discovery, state tracking and window control."""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Iterable

import psutil

from . import win32 as w

ROBLOX_PROCESS_NAMES = {"robloxplayerbeta.exe", "windows10universal.exe"}
ROBLOX_WINDOW_CLASS = "WINDOWSCLIENT"

JOIN_RE = re.compile(r"Joining game '([0-9a-f-]+)' place (\d+)")
USERID_RE = re.compile(r"userid:(\d+)")
UNIVERSE_RE = re.compile(r"universeid:(\d+)")
DISCONNECT_RE = re.compile(r"(Disconnection Notification|Sending disconnect with reason|Lost connection)", re.I)


@dataclass
class Baseline:
    """How the window looked before Orbit touched it."""
    style: int
    placement: w.WINDOWPLACEMENT
    rect: tuple[int, int, int, int]
    priority: int | None


@dataclass
class RobloxInstance:
    pid: int
    hwnd: int
    exe: str
    started: float
    index: int = 0
    label: str = ""
    include_afk: bool = True
    baseline: Baseline | None = None

    # Live state flags managed by Orbit
    hidden: bool = False
    tiny: bool = False
    tiny_style_saved: int | None = None
    tiny_rect_saved: tuple[int, int, int, int] | None = None
    render_saver: bool = False
    efficiency: bool = False

    # Stats
    cpu: float = 0.0
    mem_mb: float = 0.0
    last_interaction: float | None = None
    interactions: int = 0
    last_error: str = ""

    # Session info from the client log
    log_path: str | None = None
    log_pos: int = 0
    user_id: str | None = None
    username: str | None = None
    place_id: str | None = None
    universe_id: str | None = None
    game_name: str | None = None
    disconnected: bool = False

    _proc: psutil.Process | None = field(default=None, repr=False)

    # ------------------------------------------------------------------ helpers
    @property
    def alive(self) -> bool:
        return w.is_window(self.hwnd) and psutil.pid_exists(self.pid)

    @property
    def display_name(self) -> str:
        if self.label:
            return self.label
        if self.username:
            return self.username
        return f"Instance {self.index}"

    @property
    def state(self) -> str:
        if self.disconnected:
            return "Disconnected"
        if self.hidden or not w.is_visible(self.hwnd):
            return "Hidden"
        if self.tiny:
            return "1×1"
        if w.is_minimized(self.hwnd):
            return "Minimized"
        if w.is_maximized(self.hwnd):
            return "Maximized"
        return "Visible"

    @property
    def resolution(self) -> tuple[int, int]:
        r = w.get_client_rect(self.hwnd)
        return r.width, r.height

    @property
    def uptime(self) -> float:
        return max(0.0, time.time() - self.started)


Logger = Callable[[str, str], None]  # (level, message)


class InstanceManager:
    """Finds Roblox clients and performs every window/process action on them."""

    def __init__(self, logger: Logger | None = None):
        self._lock = threading.RLock()
        self.instances: dict[int, RobloxInstance] = {}
        self.labels: dict[str, str] = {}          # user_id -> custom label (persisted)
        self.afk_excluded: set[str] = set()       # user_ids excluded from anti-AFK (persisted)
        self.resolve_usernames = True
        self._name_cache: dict[str, str] = {}
        self._log = logger or (lambda lvl, msg: None)
        self._next_index = 1

    # ------------------------------------------------------------------ discovery
    def _find_window(self, pid: int, windows_by_pid: dict[int, list[int]]) -> int | None:
        cands = windows_by_pid.get(pid, [])
        best = None
        for hwnd in cands:
            if w.class_name(hwnd) == ROBLOX_WINDOW_CLASS:
                return hwnd
            if w.window_title(hwnd) == "Roblox" and best is None:
                best = hwnd
        return best

    def refresh(self) -> tuple[list[RobloxInstance], list[RobloxInstance]]:
        """Rescan. Returns (added, removed)."""
        procs = []
        for p in psutil.process_iter(["pid", "name", "create_time"]):
            name = (p.info.get("name") or "").lower()
            if name in ROBLOX_PROCESS_NAMES:
                procs.append(p)

        windows_by_pid: dict[int, list[int]] = {}
        if procs:
            pids = {p.info["pid"] for p in procs}
            for hwnd in w.enum_windows():
                pid = w.window_pid(hwnd)
                if pid in pids:
                    windows_by_pid.setdefault(pid, []).append(hwnd)

        added, removed = [], []
        with self._lock:
            seen = set()
            for p in procs:
                pid = p.info["pid"]
                hwnd = self._find_window(pid, windows_by_pid)
                if not hwnd:
                    continue  # still launching
                seen.add(pid)
                inst = self.instances.get(pid)
                if inst is None:
                    inst = RobloxInstance(pid=pid, hwnd=hwnd, exe=p.info["name"],
                                          started=p.info.get("create_time") or time.time(),
                                          index=self._next_index, _proc=p)
                    self._next_index += 1
                    self._capture_baseline(inst)
                    try:
                        p.cpu_percent(None)
                    except psutil.Error:
                        pass
                    self.instances[pid] = inst
                    added.append(inst)
                    self._log("info", f"Found {inst.display_name} (PID {pid})")
                elif inst.hwnd != hwnd:
                    inst.hwnd = hwnd
            for pid in list(self.instances):
                if pid not in seen:
                    inst = self.instances.pop(pid)
                    removed.append(inst)
                    self._log("warn", f"{inst.display_name} (PID {pid}) closed")
        self._update_stats()
        return added, removed

    def _capture_baseline(self, inst: RobloxInstance) -> None:
        rect = w.get_rect(inst.hwnd).as_tuple()
        inst.baseline = Baseline(
            style=w.get_style(inst.hwnd),
            placement=w.get_placement(inst.hwnd),
            rect=rect,
            priority=w.get_priority(inst.pid),
        )

    def _update_stats(self) -> None:
        for inst in list(self.instances.values()):
            p = inst._proc
            if p is None:
                continue
            try:
                with p.oneshot():
                    inst.cpu = p.cpu_percent(None) / max(1, psutil.cpu_count() or 1)
                    inst.mem_mb = p.memory_info().rss / (1024 * 1024)
            except psutil.Error:
                pass
            self._scan_log(inst)

    # ------------------------------------------------------------------ client logs
    def _scan_log(self, inst: RobloxInstance) -> None:
        """Pull user / place info from the client log that the process holds open."""
        try:
            if inst.log_path is None and inst._proc is not None:
                for f in inst._proc.open_files():
                    if f.path.lower().endswith(".log") and "\\roblox\\logs\\" in f.path.lower():
                        inst.log_path = f.path
                        break
            if not inst.log_path:
                return
            with open(inst.log_path, "r", encoding="utf-8", errors="ignore") as fh:
                fh.seek(inst.log_pos)
                chunk = fh.read()
                inst.log_pos = fh.tell()
        except (OSError, psutil.Error):
            return
        if not chunk:
            return
        for m in JOIN_RE.finditer(chunk):
            inst.place_id = m.group(2)
            inst.disconnected = False
            inst.game_name = None
        if (m := USERID_RE.search(chunk)) and inst.user_id != m.group(1):
            inst.user_id = m.group(1)
            if inst.user_id in self.labels and not inst.label:
                inst.label = self.labels[inst.user_id]
            if inst.user_id in self.afk_excluded:
                inst.include_afk = False
            self._resolve_names(inst)
        if m := UNIVERSE_RE.search(chunk):
            if inst.universe_id != m.group(1):
                inst.universe_id = m.group(1)
                self._resolve_names(inst)
        if DISCONNECT_RE.search(chunk):
            if not inst.disconnected:
                inst.disconnected = True
                self._log("error", f"{inst.display_name} was disconnected from the game")

    def _resolve_names(self, inst: RobloxInstance) -> None:
        if not self.resolve_usernames:
            return

        def work():
            try:
                if inst.user_id and not inst.username:
                    key = "u" + inst.user_id
                    if key not in self._name_cache:
                        data = _get_json(f"https://users.roblox.com/v1/users/{inst.user_id}")
                        self._name_cache[key] = data.get("name") or ""
                    inst.username = self._name_cache[key] or None
                if inst.universe_id and not inst.game_name:
                    key = "g" + inst.universe_id
                    if key not in self._name_cache:
                        data = _get_json(f"https://games.roblox.com/v1/games?universeIds={inst.universe_id}")
                        items = data.get("data") or []
                        self._name_cache[key] = items[0].get("name", "") if items else ""
                    inst.game_name = self._name_cache[key] or None
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ queries
    def all(self) -> list[RobloxInstance]:
        with self._lock:
            return sorted(self.instances.values(), key=lambda i: i.index)

    def get(self, pid: int) -> RobloxInstance | None:
        return self.instances.get(pid)

    def set_label(self, inst: RobloxInstance, label: str) -> None:
        inst.label = label.strip()
        if inst.user_id:
            if inst.label:
                self.labels[inst.user_id] = inst.label
            else:
                self.labels.pop(inst.user_id, None)

    def set_include_afk(self, inst: RobloxInstance, include: bool) -> None:
        inst.include_afk = include
        if inst.user_id:
            (self.afk_excluded.discard if include else self.afk_excluded.add)(inst.user_id)

    # ------------------------------------------------------------------ helpers
    def _each(self, targets: Iterable[RobloxInstance] | None) -> list[RobloxInstance]:
        return [i for i in (self.all() if targets is None else targets) if w.is_window(i.hwnd)]

    def _leave_tiny(self, inst: RobloxInstance) -> None:
        if not inst.tiny:
            return
        if inst.tiny_style_saved is not None:
            w.set_style(inst.hwnd, inst.tiny_style_saved)
            w.frame_changed(inst.hwnd)
        if inst.tiny_rect_saved:
            l, t, r, b = inst.tiny_rect_saved
            w.set_pos(inst.hwnd, l, t, r - l, b - t, w.SWP_NOZORDER | w.SWP_FRAMECHANGED)
        inst.tiny = False
        inst.tiny_style_saved = None
        inst.tiny_rect_saved = None

    # ------------------------------------------------------------------ window actions
    def show(self, targets=None) -> int:
        n = 0
        for i in self._each(targets):
            w.show(i.hwnd, w.SW_SHOWNA if not w.is_minimized(i.hwnd) else w.SW_SHOWNOACTIVATE)
            i.hidden = False
            n += 1
        self._log("info", f"Showed {n} instance(s)")
        return n

    def hide(self, targets=None) -> int:
        n = 0
        for i in self._each(targets):
            w.show(i.hwnd, w.SW_HIDE)
            i.hidden = True
            n += 1
        self._log("info", f"Hid {n} instance(s)")
        return n

    def minimize(self, targets=None) -> int:
        n = 0
        for i in self._each(targets):
            w.show(i.hwnd, w.SW_SHOWMINNOACTIVE)
            i.hidden = False
            n += 1
        self._log("info", f"Minimized {n} instance(s)")
        return n

    def maximize(self, targets=None) -> int:
        n = 0
        for i in self._each(targets):
            self._leave_tiny(i)
            w.show(i.hwnd, w.SW_MAXIMIZE)
            i.hidden = False
            n += 1
        self._log("info", f"Maximized {n} instance(s)")
        return n

    def restore(self, targets=None) -> int:
        n = 0
        for i in self._each(targets):
            w.show(i.hwnd, w.SW_RESTORE)
            i.hidden = False
            n += 1
        return n

    def set_resolution(self, width: int, height: int, targets=None) -> int:
        """Resize so the *render area* (client area) is exactly width × height."""
        width, height = max(1, int(width)), max(1, int(height))
        n = 0
        for i in self._each(targets):
            self._leave_tiny(i)
            if i.hidden:
                w.show(i.hwnd, w.SW_SHOWNA)
                i.hidden = False
            if w.is_minimized(i.hwnd) or w.is_maximized(i.hwnd):
                w.show(i.hwnd, w.SW_RESTORE)
            ow, oh = w.outer_size_for_client(i.hwnd, width, height)
            r = w.get_rect(i.hwnd)
            w.set_pos(i.hwnd, r.left, r.top, ow, oh, w.SWP_NOZORDER)
            n += 1
        self._log("info", f"Set resolution {width}×{height} on {n} instance(s)")
        return n

    def set_tiny(self, targets=None, corner: bool = True) -> int:
        """Shrink to a borderless 1×1 pixel window (practically zero render cost)."""
        n = 0
        wa = w.work_area()
        for k, i in enumerate(self._each(targets)):
            if i.tiny:
                continue
            if w.is_minimized(i.hwnd) or w.is_maximized(i.hwnd):
                w.show(i.hwnd, w.SW_RESTORE)
            i.tiny_style_saved = w.get_style(i.hwnd)
            i.tiny_rect_saved = w.get_rect(i.hwnd).as_tuple()
            style = (i.tiny_style_saved & ~(w.WS_CAPTION | w.WS_THICKFRAME | w.WS_MAXIMIZE | w.WS_MINIMIZE)) | w.WS_POPUP
            w.set_style(i.hwnd, style)
            x = wa.right - 1 - k if corner else wa.left + k
            y = wa.bottom - 1
            w.set_pos(i.hwnd, x, y, 1, 1, w.SWP_FRAMECHANGED, insert_after=w.HWND_BOTTOM)
            if not i.hidden:
                w.show(i.hwnd, w.SW_SHOWNA)
            i.tiny = True
            n += 1
        self._log("info", f"Shrunk {n} instance(s) to 1×1")
        return n

    def leave_tiny(self, targets=None) -> int:
        n = 0
        for i in self._each(targets):
            if i.tiny:
                self._leave_tiny(i)
                n += 1
        return n

    def tile(self, targets=None, gap: int = 6, cell=None) -> int:
        """Arrange instances in a grid.

        cell=None  → auto-fit: cells sized to fill the work area (the default).
        cell=(w,h) → every tile's *render area* is exactly w×h; as many columns as
                     fit across the screen, rows wrap downward (may run past the
                     bottom if there are many — that's intended for a fixed size).
        """
        items = self._each(targets)
        if not items:
            return 0
        import math
        wa = w.work_area()
        if cell:
            cwc, chc = max(1, int(cell[0])), max(1, int(cell[1]))
            ow, oh = w.outer_size_for_client(items[0].hwnd, cwc, chc)
            cols = max(1, (wa.width + gap) // (ow + gap))
            rows = math.ceil(len(items) / cols)
            for idx, i in enumerate(items):
                self._leave_tiny(i)
                if i.hidden:
                    w.show(i.hwnd, w.SW_SHOWNA)
                    i.hidden = False
                if w.is_minimized(i.hwnd) or w.is_maximized(i.hwnd):
                    w.show(i.hwnd, w.SW_RESTORE)
                r, c = divmod(idx, cols)
                x = wa.left + gap + c * (ow + gap)
                y = wa.top + gap + r * (oh + gap)
                w.set_pos(i.hwnd, x, y, ow, oh, w.SWP_NOZORDER)
            self._log("info", f"Tiled {len(items)} instance(s) at {cwc}×{chc} ({cols} across)")
            return len(items)
        cols = math.ceil(math.sqrt(len(items)))
        rows = math.ceil(len(items) / cols)
        cw = (wa.width - gap * (cols + 1)) // cols
        ch = (wa.height - gap * (rows + 1)) // rows
        for idx, i in enumerate(items):
            self._leave_tiny(i)
            if i.hidden:
                w.show(i.hwnd, w.SW_SHOWNA)
                i.hidden = False
            if w.is_minimized(i.hwnd) or w.is_maximized(i.hwnd):
                w.show(i.hwnd, w.SW_RESTORE)
            r, c = divmod(idx, cols)
            x = wa.left + gap + c * (cw + gap)
            y = wa.top + gap + r * (ch + gap)
            w.set_pos(i.hwnd, x, y, cw, ch, w.SWP_NOZORDER)
        self._log("info", f"Tiled {len(items)} instance(s) in a {cols}×{rows} grid (auto-fit)")
        return len(items)

    def cascade(self, targets=None, step: int = 36) -> int:
        items = self._each(targets)
        wa = w.work_area()
        for k, i in enumerate(items):
            self._leave_tiny(i)
            if i.hidden:
                w.show(i.hwnd, w.SW_SHOWNA)
                i.hidden = False
            if w.is_minimized(i.hwnd) or w.is_maximized(i.hwnd):
                w.show(i.hwnd, w.SW_RESTORE)
            ow, oh = w.outer_size_for_client(i.hwnd, 800, 600)
            w.set_pos(i.hwnd, wa.left + 40 + k * step, wa.top + 40 + k * step, ow, oh)
        self._log("info", f"Cascaded {len(items)} instance(s)")
        return len(items)

    def focus(self, inst: RobloxInstance) -> bool:
        self._leave_tiny(inst)
        if inst.hidden or not w.is_visible(inst.hwnd):
            w.show(inst.hwnd, w.SW_SHOW)
            inst.hidden = False
        if w.is_minimized(inst.hwnd):
            w.show(inst.hwnd, w.SW_RESTORE)
        return w.force_foreground(inst.hwnd)

    def kill(self, targets) -> int:
        n = 0
        for i in list(targets):
            try:
                psutil.Process(i.pid).terminate()
                n += 1
                self._log("warn", f"Closed {i.display_name} (PID {i.pid})")
            except psutil.Error as e:
                self._log("error", f"Could not close PID {i.pid}: {e}")
        return n

    # ------------------------------------------------------------------ process / performance
    def set_priority(self, level: str, targets=None) -> int:
        cls = w.PRIORITY.get(level)
        if cls is None:
            return 0
        n = sum(1 for i in self._each(targets) if w.set_priority(i.pid, cls))
        self._log("info", f"Priority → {level.replace('_', ' ')} on {n} instance(s)")
        return n

    def set_efficiency(self, enabled: bool, targets=None) -> int:
        n = 0
        for i in self._each(targets):
            if w.set_efficiency_mode(i.pid, enabled):
                i.efficiency = enabled
                n += 1
        self._log("info", f"Efficiency mode {'on' if enabled else 'off'} for {n} instance(s)")
        return n

    def trim_memory(self, targets=None) -> int:
        n = sum(1 for i in self._each(targets) if w.trim_working_set(i.pid))
        self._log("info", f"Trimmed memory of {n} instance(s)")
        return n

    def set_render_saver(self, enabled: bool, targets=None) -> int:
        """'Disable 3D rendering': 1×1 borderless viewport + EcoQoS + low priority.

        An external program cannot call RunService:Set3dRenderingEnabled, so the
        closest real equivalent is to give the renderer a single pixel to draw and
        tell Windows to throttle the process.
        """
        items = self._each(targets)
        if enabled:
            self.set_tiny(items)
            for i in items:
                w.set_efficiency_mode(i.pid, True)
                w.set_priority(i.pid, w.PRIORITY["below_normal"])
                w.trim_working_set(i.pid)
                i.render_saver = True
                i.efficiency = True
            self._log("info", f"3D rendering disabled (render saver) on {len(items)} instance(s)")
        else:
            for i in items:
                self._leave_tiny(i)
                w.set_efficiency_mode(i.pid, False)
                prio = i.baseline.priority if i.baseline and i.baseline.priority else w.PRIORITY["normal"]
                w.set_priority(i.pid, prio)
                i.render_saver = False
                i.efficiency = False
            self._log("info", f"3D rendering re-enabled on {len(items)} instance(s)")
        return len(items)

    def restore_defaults(self, targets=None) -> int:
        """Undo everything Orbit did: style, size, position, visibility, priority, EcoQoS."""
        n = 0
        for i in self._each(targets):
            self._leave_tiny(i)
            b = i.baseline
            if b is not None:
                style = b.style
                l, t, r, btm = b.rect
                broken = not (style & w.WS_CAPTION) and (r - l) < 200
                if broken:
                    # Orbit started while the window was already shrunk – fall back to a sane window
                    style = (style & ~w.WS_POPUP) | w.WS_OVERLAPPEDWINDOW
                w.set_style(i.hwnd, style | w.WS_VISIBLE)
                w.frame_changed(i.hwnd)
                if broken:
                    wa = w.work_area()
                    ow, oh = w.outer_size_for_client(i.hwnd, 1280, 720)
                    w.show(i.hwnd, w.SW_SHOWNOACTIVATE)
                    w.set_pos(i.hwnd, wa.left + (wa.width - ow) // 2, wa.top + (wa.height - oh) // 2, ow, oh)
                else:
                    wp = w.WINDOWPLACEMENT()
                    ctypes_copy(wp, b.placement)
                    if wp.showCmd in (w.SW_HIDE, w.SW_SHOWMINIMIZED, w.SW_MINIMIZE, w.SW_SHOWMINNOACTIVE):
                        wp.showCmd = w.SW_SHOWNOACTIVATE
                    elif wp.showCmd == w.SW_SHOWNORMAL:
                        wp.showCmd = w.SW_SHOWNOACTIVATE
                    w.set_placement(i.hwnd, wp)
                w.set_priority(i.pid, b.priority or w.PRIORITY["normal"])
            else:
                w.show(i.hwnd, w.SW_RESTORE)
            w.set_efficiency_mode(i.pid, False)
            i.hidden = False
            i.render_saver = False
            i.efficiency = False
            n += 1
        self._log("success", f"Restored {n} instance(s) to their original state")
        return n


def ctypes_copy(dst, src) -> None:
    import ctypes
    ctypes.memmove(ctypes.addressof(dst), ctypes.addressof(src), ctypes.sizeof(src))


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Orbit-InstanceManager/1.0",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read().decode("utf-8"))

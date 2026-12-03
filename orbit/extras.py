"""Settings persistence, multi-instance unlock, FPS cap flag and global hotkeys."""
from __future__ import annotations

import ctypes
import json
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from . import win32 as w

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "Orbit"
SETTINGS_FILE = APP_DIR / "settings.json"


# --------------------------------------------------------------------------- settings
@dataclass
class Settings:
    afk_enabled: bool = False
    afk_interval_min: float = 10.0
    afk_jitter_sec: float = 20.0
    afk_action: str = "jump"
    afk_custom_key: str = "space"
    afk_wait_user_idle: bool = True
    afk_stealth: bool = True
    afk_restore_focus: bool = True
    scan_interval_sec: float = 2.0
    res_width: int = 800
    res_height: int = 600
    multi_instance: bool = True
    resolve_usernames: bool = True
    minimize_to_tray: bool = True
    always_on_top: bool = False
    hotkeys_enabled: bool = True
    fps_cap: int = 30
    labels: dict = field(default_factory=dict)
    afk_excluded: list = field(default_factory=list)

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(SETTINGS_FILE.read_text("utf-8"))
            known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
            return cls(**known)
        except Exception:
            return cls()

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), indent=2), "utf-8")


# --------------------------------------------------------------------------- multi-instance
class MultiInstance:
    """Roblox refuses to start a second client while its singleton objects exist.

    Creating (and holding) them first means every client Roblox starts finds
    them "taken" by someone else and runs anyway. Must be enabled *before* the
    first Roblox client is launched.
    """

    NAMES_MUTEX = ("ROBLOX_singletonMutex",)
    NAMES_EVENT = ("ROBLOX_singletonEvent",)

    def __init__(self):
        self._handles: list[int] = []

    @property
    def active(self) -> bool:
        return bool(self._handles)

    def enable(self) -> tuple[bool, str]:
        if self._handles:
            return True, "Already active"
        existed = False
        for n in self.NAMES_MUTEX:
            h, e = w.create_named_mutex(n)
            existed |= e
            if h:
                self._handles.append(h)
        for n in self.NAMES_EVENT:
            h, e = w.create_named_event(n)
            existed |= e
            if h:
                self._handles.append(h)
        if existed:
            return True, "Enabled – Roblox was already running, so restart clients that were opened before Orbit"
        return True, "Enabled – you can now open as many Roblox clients as you like"

    def disable(self) -> None:
        for h in self._handles:
            w.close_handle(h)
        self._handles.clear()


# --------------------------------------------------------------------------- FPS cap (fast flag)
def _roblox_version_dirs() -> list[Path]:
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    roots = [local / "Roblox" / "Versions", local / "Bloxstrap" / "Versions",
             local / "Fishstrap" / "Versions", local / "Voidstrap" / "Versions"]
    dirs = []
    for root in roots:
        if root.is_dir():
            dirs += [d for d in root.iterdir() if (d / "RobloxPlayerBeta.exe").exists()]
    return dirs


def set_fps_cap(fps: int | None) -> tuple[int, str]:
    """Writes DFIntTaskSchedulerTargetFps into every ClientAppSettings.json.

    Applies on the next client launch. Bootstrappers (Bloxstrap/Fishstrap) may
    overwrite this file – use their own FPS setting in that case.
    """
    dirs = _roblox_version_dirs()
    n = 0
    for d in dirs:
        cfg_dir = d / "ClientSettings"
        cfg = cfg_dir / "ClientAppSettings.json"
        try:
            data = json.loads(cfg.read_text("utf-8")) if cfg.exists() else {}
        except Exception:
            data = {}
        if fps:
            data["DFIntTaskSchedulerTargetFps"] = int(fps)
        else:
            data.pop("DFIntTaskSchedulerTargetFps", None)
        try:
            cfg_dir.mkdir(exist_ok=True)
            cfg.write_text(json.dumps(data, indent=2), "utf-8")
            n += 1
        except OSError:
            pass
    if not dirs:
        return 0, "No Roblox installation found"
    return n, (f"FPS cap {fps} written to {n} install(s) – restart clients to apply" if fps
               else f"FPS cap removed from {n} install(s)")


# --------------------------------------------------------------------------- global hotkeys
class HotkeyThread:
    """RegisterHotKey on a private thread with its own message loop."""

    WM_QUIT = 0x0012

    def __init__(self, bindings: dict[int, tuple[int, int, str]], callback: Callable[[str], None]):
        # bindings: id -> (modifiers, vk, action name)
        self.bindings = bindings
        self.callback = callback
        self._tid = 0
        self.failed: list[str] = []
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        self._tid = w.kernel32.GetCurrentThreadId()
        for hid, (mods, vk, name) in self.bindings.items():
            if not w.user32.RegisterHotKey(None, hid, mods | w.MOD_NOREPEAT, vk):
                self.failed.append(name)
        msg = w.MSG()
        while w.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == w.WM_HOTKEY and msg.wParam in self.bindings:
                self.callback(self.bindings[msg.wParam][2])
        for hid in self.bindings:
            w.user32.UnregisterHotKey(None, hid)

    def stop(self) -> None:
        if self._tid:
            w.user32.PostThreadMessageW(self._tid, self.WM_QUIT, 0, 0)


DEFAULT_HOTKEYS = {
    1: (w.MOD_CONTROL | w.MOD_ALT, ord("H"), "hide_all"),
    2: (w.MOD_CONTROL | w.MOD_ALT, ord("S"), "show_all"),
    3: (w.MOD_CONTROL | w.MOD_ALT, ord("I"), "interact"),
    4: (w.MOD_CONTROL | w.MOD_ALT, ord("R"), "restore"),
    5: (w.MOD_CONTROL | w.MOD_ALT, ord("A"), "toggle_afk"),
}

HOTKEY_LABELS = {
    "hide_all": ("Ctrl + Alt + H", "Hide all instances"),
    "show_all": ("Ctrl + Alt + S", "Show all instances"),
    "interact": ("Ctrl + Alt + I", "Interact with all now"),
    "restore": ("Ctrl + Alt + R", "Restore everything to default"),
    "toggle_afk": ("Ctrl + Alt + A", "Toggle auto interaction"),
}

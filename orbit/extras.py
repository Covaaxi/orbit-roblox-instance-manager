"""Settings persistence, multi-instance unlock, FPS cap flag and global hotkeys."""
from __future__ import annotations

import ctypes
import json
import os
import re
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
    tile_mode: str = "Auto-fit"   # "Auto-fit" or a "W×H" tile size
    multi_instance: bool = True
    resolve_usernames: bool = True
    minimize_to_tray: bool = True
    always_on_top: bool = False
    browser: str = "auto"   # preferred external browser kind, or "auto"
    auto_refresh_cookies: bool = False
    refresh_interval_hours: float = 12.0
    hotkeys_enabled: bool = True
    fps_cap: int = 30
    locale: str = "en_us"           # launch locale (robloxLocale / gameLocale)
    compact: bool = False           # denser UI spacing
    start_with_windows: bool = False
    server_region: str = "auto"     # preferred region for smart join, or "auto"
    labels: dict = field(default_factory=dict)
    afk_excluded: list = field(default_factory=list)
    hotkeys: dict = field(default_factory=dict)   # action -> spec, e.g. "Ctrl+Alt+F5"
    theme_colors: dict = field(default_factory=dict)   # color-key -> hex override
    theme_presets: dict = field(default_factory=dict)  # name -> {color-key: hex}
    fastflags: dict = field(default_factory=dict)      # Orbit-managed FastFlags (the live set)
    fastflag_profiles: dict = field(default_factory=dict)  # name -> {flag: value}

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


# --------------------------------------------------------------------------- FastFlags (engine settings)
def _roblox_version_dirs() -> list[Path]:
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    roots = [local / "Roblox" / "Versions", local / "Bloxstrap" / "Versions",
             local / "Fishstrap" / "Versions", local / "Voidstrap" / "Versions"]
    dirs = []
    for root in roots:
        if root.is_dir():
            dirs += [d for d in root.iterdir() if (d / "RobloxPlayerBeta.exe").exists()]
    return dirs


# The ONLY FastFlags Roblox honours when written to ClientAppSettings.json, per the
# official allowlist (announced 2025-09-29). A flag outside this set is silently
# ignored by the client — with no penalty for trying. Keep Orbit honest: only
# promise an effect for these. Roblox may change the list at any time.
# https://devforum.roblox.com/t/allowlist-for-local-client-configuration-via-fast-flags/3966569
FASTFLAG_ALLOWLIST = {
    "DFIntCSGLevelOfDetailSwitchingDistance",
    "DFIntCSGLevelOfDetailSwitchingDistanceL12",
    "DFIntCSGLevelOfDetailSwitchingDistanceL23",
    "DFIntCSGLevelOfDetailSwitchingDistanceL34",
    "FFlagHandleAltEnterFullscreenManually",
    "DFFlagTextureQualityOverrideEnabled",
    "DFIntTextureQualityOverride",
    "FIntDebugForceMSAASamples",
    "DFFlagDisableDPIScale",
    "FFlagDebugGraphicsPreferD3D11",
    "FFlagDebugGraphicsPreferVulkan",
    "FFlagDebugGraphicsPreferOpenGL",
    "FFlagDebugSkyGray",
    "DFFlagDebugPauseVoxelizer",
    "DFIntDebugFRMQualityLevelOverride",
    "FIntFRMMaxGrassDistance",
    "FIntFRMMinGrassDistance",
    "FIntGrassMovementReducedMotionFactor",
}

# The FPS-cap flag is NOT allowlisted — a vanilla client ignores it; it only works
# through a Bloxstrap/Fishstrap FPS unlocker. We still let users set it (no penalty)
# but the UI is honest about that. Orbit "manages" these keys in ClientAppSettings.json:
# applying Orbit's set strips any previously-managed key that is now unset, while
# leaving foreign keys (e.g. ones Bloxstrap wrote) untouched.
FPS_CAP_FLAG = "DFIntTaskSchedulerTargetFps"
ORBIT_MANAGED_FLAGS = FASTFLAG_ALLOWLIST | {FPS_CAP_FLAG}


def is_allowlisted(flag: str) -> bool:
    """True if Roblox's vanilla client will actually honour this flag."""
    return flag in FASTFLAG_ALLOWLIST


def read_fastflags() -> dict:
    """Current ClientAppSettings.json from the first install that has one (merged
    view). Returns {} if none exists yet."""
    for d in _roblox_version_dirs():
        cfg = d / "ClientSettings" / "ClientAppSettings.json"
        if cfg.exists():
            try:
                return json.loads(cfg.read_text("utf-8"))
            except Exception:
                pass
    return {}


def apply_fastflags(flags: dict) -> tuple[int, str]:
    """Write Orbit's managed FastFlags into every install's ClientAppSettings.json.

    Non-destructive to foreign keys: for each install we drop only Orbit-managed
    keys (and any key we're about to set), then merge in `flags`. Values that are
    None or "" are treated as "unset" and removed. Applies on the next launch.
    Bootstrappers (Bloxstrap/Fishstrap) rewrite this file on their own launch, so
    there set the flags in their menu instead.
    """
    clean = {k: v for k, v in (flags or {}).items() if v not in (None, "")}
    strip = ORBIT_MANAGED_FLAGS | set(clean)
    dirs = _roblox_version_dirs()
    n = 0
    for d in dirs:
        cfg_dir = d / "ClientSettings"
        cfg = cfg_dir / "ClientAppSettings.json"
        try:
            data = json.loads(cfg.read_text("utf-8")) if cfg.exists() else {}
        except Exception:
            data = {}
        for k in strip:
            data.pop(k, None)
        data.update(clean)
        try:
            cfg_dir.mkdir(exist_ok=True)
            cfg.write_text(json.dumps(data, indent=2), "utf-8")
            n += 1
        except OSError:
            pass
    if not dirs:
        return 0, "No Roblox installation found"
    return n, f"Saved {len(clean)} flag(s) to {n} install(s) — restart clients to apply"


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


# action, default shortcut spec, description — the order is the registration order
HOTKEY_DEFS = [
    ("hide_all", "Ctrl+Alt+H", "Hide all instances"),
    ("show_all", "Ctrl+Alt+S", "Show all instances"),
    ("interact", "Ctrl+Alt+I", "Interact with all now"),
    ("restore", "Ctrl+Alt+R", "Restore everything to default"),
    ("toggle_afk", "Ctrl+Alt+A", "Toggle auto interaction"),
]

_MODS = [("Ctrl", w.MOD_CONTROL), ("Alt", w.MOD_ALT), ("Shift", w.MOD_SHIFT), ("Win", w.MOD_WIN)]
_MOD_BY_NAME = {name.lower(): bit for name, bit in _MODS}

_NAMED_VKS = {
    "SPACE": 0x20, "ENTER": 0x0D, "RETURN": 0x0D, "TAB": 0x09, "ESC": 0x1B, "ESCAPE": 0x1B,
    "BACKSPACE": 0x08, "INSERT": 0x2D, "DELETE": 0x2E, "DEL": 0x2E, "HOME": 0x24, "END": 0x23,
    "PAGEUP": 0x21, "PAGEDOWN": 0x22, "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
    "PRINTSCREEN": 0x2C, "PAUSE": 0x13,
}
_VK_NAMES = {0x20: "Space", 0x0D: "Enter", 0x09: "Tab", 0x1B: "Esc", 0x08: "Backspace",
             0x2D: "Insert", 0x2E: "Delete", 0x24: "Home", 0x23: "End", 0x21: "PageUp",
             0x22: "PageDown", 0x26: "Up", 0x28: "Down", 0x25: "Left", 0x27: "Right",
             0x2C: "PrintScreen", 0x13: "Pause"}


def key_to_vk(token: str) -> int | None:
    """A single key token ('H', '5', 'F7', 'Space') -> Win32 virtual-key code."""
    t = token.strip().upper()
    if len(t) == 1 and (t.isalpha() or t.isdigit()):
        return ord(t)
    if re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", t):
        return 0x6F + int(t[1:])   # F1 = 0x70 … F24 = 0x87
    return _NAMED_VKS.get(t)


def vk_to_name(vk: int) -> str:
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if vk in _VK_NAMES:
        return _VK_NAMES[vk]
    if 0x30 <= vk <= 0x5A:
        return chr(vk)
    return f"0x{vk:02X}"


def parse_spec(spec: str):
    """'Ctrl+Alt+F5' -> (modifiers, vk); None if invalid or has no modifier."""
    if not spec:
        return None
    mods, vk = 0, None
    for part in re.split(r"\s*\+\s*", spec.strip()):
        if not part:
            continue
        bit = _MOD_BY_NAME.get(part.lower())
        if bit:
            mods |= bit
        else:
            vk = key_to_vk(part)
    if vk is None or mods == 0:
        return None
    return mods, vk


def format_spec(mods: int, vk: int) -> str:
    names = [name for name, bit in _MODS if mods & bit]
    names.append(vk_to_name(vk))
    return "+".join(names)


def display_spec(spec: str) -> str:
    """'Ctrl+Alt+F5' -> 'Ctrl + Alt + F5' for showing to the user."""
    return " + ".join(p for p in re.split(r"\s*\+\s*", spec.strip()) if p)


def hotkey_defs(custom: dict | None):
    """List of (action, spec, description), applying any custom overrides."""
    custom = custom or {}
    return [(action, (custom.get(action) or default), desc)
            for action, default, desc in HOTKEY_DEFS]


def build_hotkeys(custom: dict | None) -> dict:
    """id -> (modifiers, vk, action) for HotkeyThread, from custom + defaults."""
    custom = custom or {}
    bindings = {}
    for hid, (action, default, _desc) in enumerate(HOTKEY_DEFS, start=1):
        parsed = parse_spec(custom.get(action) or "") or parse_spec(default)
        if parsed:
            bindings[hid] = (parsed[0], parsed[1], action)
    return bindings

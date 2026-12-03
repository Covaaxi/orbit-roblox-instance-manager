"""Anti-AFK engine: cycles through instances, focuses each one and sends input.

Roblox kicks idle players after 20 minutes. Input is only accepted by the
focused window, so each instance is brought to the foreground for a fraction
of a second, given a harmless key press, then put back exactly as it was –
including the window the user was working in.
"""
from __future__ import annotations

import random
import threading
import time
from typing import Callable

from . import win32 as w
from .instances import InstanceManager, RobloxInstance

VK = {
    "space": 0x20, "w": 0x57, "s": 0x53, "a": 0x41, "d": 0x44,
    "i": 0x49, "o": 0x4F, "left": 0x25, "right": 0x27, "shift": 0x10,
}

ACTIONS: dict[str, tuple[str, str]] = {
    # key: (label, description)
    "jump": ("Jump", "Taps Space – the classic anti-AFK input"),
    "walk": ("Step forward && back", "Taps W then S, ends where it started"),
    "camera": ("Camera nudge", "Taps ← then → to rotate the camera and back"),
    "zoom": ("Zoom in && out", "Taps I then O"),
    "custom": ("Custom key", "Taps a key of your choice"),
}


class AntiAFKEngine:
    def __init__(self, manager: InstanceManager, logger: Callable[[str, str], None]):
        self.manager = manager
        self._log = logger
        self.enabled = False
        self.interval_min = 10.0
        self.jitter_sec = 20.0
        self.action = "jump"
        self.custom_key = "space"
        self.wait_for_user_idle = True
        self.user_idle_threshold = 2.5
        self.stealth = True
        self.restore_focus = True

        self.next_run: float | None = None
        self.running_now = False
        self.cycles = 0
        self.last_cycle: float | None = None
        self.on_cycle_start: Callable[[], None] = lambda: None
        self.on_cycle_end: Callable[[int, int], None] = lambda ok, total: None
        self.on_instance_done: Callable[[RobloxInstance, bool], None] = lambda inst, ok: None

        self._wake = threading.Event()
        self._run_now: list[list[RobloxInstance] | None] = []
        self._io_lock = threading.Lock()
        self._stop = False
        self._thread = threading.Thread(target=self._loop, name="anti-afk", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ control
    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.next_run = self._schedule() if enabled else None
        self._log("success" if enabled else "info",
                  f"Auto interaction {'enabled' if enabled else 'paused'}"
                  + (f" – every {self.interval_min:g} min" if enabled else ""))
        self._wake.set()

    def set_interval(self, minutes: float) -> None:
        self.interval_min = max(0.25, float(minutes))
        if self.enabled:
            self.next_run = self._schedule()
        self._wake.set()

    def run_now(self, targets: list[RobloxInstance] | None = None) -> None:
        self._run_now.append(targets)
        self._wake.set()

    def shutdown(self) -> None:
        self._stop = True
        self._wake.set()

    def seconds_left(self) -> float | None:
        if not self.enabled or self.next_run is None:
            return None
        return max(0.0, self.next_run - time.time())

    def _schedule(self) -> float:
        j = random.uniform(-self.jitter_sec, self.jitter_sec) if self.jitter_sec else 0.0
        return time.time() + max(10.0, self.interval_min * 60 + j)

    # ------------------------------------------------------------------ loop
    def _loop(self) -> None:
        while not self._stop:
            timeout = 1.0
            if self.enabled and self.next_run:
                timeout = max(0.05, min(1.0, self.next_run - time.time()))
            self._wake.wait(timeout)
            self._wake.clear()
            if self._stop:
                break
            while self._run_now:
                targets = self._run_now.pop(0)
                self._cycle(targets, manual=True)
            if self.enabled and self.next_run and time.time() >= self.next_run:
                self._cycle(None, manual=False)
                self.next_run = self._schedule()

    def _cycle(self, targets: list[RobloxInstance] | None, manual: bool) -> None:
        if targets is None:
            targets = [i for i in self.manager.all() if i.include_afk and not i.disconnected]
        targets = [i for i in targets if w.is_window(i.hwnd)]
        if not targets:
            if manual:
                self._log("warn", "No instances to interact with")
            return

        if self.wait_for_user_idle and not manual:
            waited = 0.0
            while w.idle_seconds() < self.user_idle_threshold and waited < 45:
                time.sleep(0.5)
                waited += 0.5
            if waited:
                self._log("info", f"Waited {waited:.0f}s for you to stop typing")

        self.running_now = True
        self.on_cycle_start()
        ok = 0
        with self._io_lock:
            prev = w.foreground_window()
            for inst in targets:
                success = self._interact(inst)
                ok += success
                self.on_instance_done(inst, success)
            if self.restore_focus and prev and w.is_window(prev):
                roblox_hwnds = {i.hwnd for i in self.manager.all()}
                if prev not in roblox_hwnds:
                    w.force_foreground(prev)
        self.cycles += 1
        self.last_cycle = time.time()
        self.running_now = False
        kind = "Manual" if manual else "Scheduled"
        level = "success" if ok == len(targets) else "warn"
        self._log(level, f"{kind} interaction: {ok}/{len(targets)} instance(s) poked")
        self.on_cycle_end(ok, len(targets))

    # ------------------------------------------------------------------ one instance
    def _interact(self, inst: RobloxInstance) -> bool:
        hwnd = inst.hwnd
        was_hidden = not w.is_visible(hwnd)
        was_min = w.is_minimized(hwnd)
        moved_from = None
        try:
            if was_hidden:
                if self.stealth and not inst.tiny:
                    # park the window off-screen so showing it doesn't flash
                    r = w.get_rect(hwnd)
                    moved_from = (r.left, r.top)
                    vs = w.virtual_screen()
                    w.set_pos(hwnd, vs.right + 200, vs.bottom + 200, 0, 0,
                              w.SWP_NOSIZE | w.SWP_NOZORDER)
                w.show(hwnd, w.SW_SHOWNA)
            elif was_min:
                w.show(hwnd, w.SW_SHOWNOACTIVATE)

            if not w.force_foreground(hwnd):
                inst.last_error = "Could not focus window"
                self._log("warn", f"{inst.display_name}: Windows refused focus, input skipped")
                return False
            time.sleep(0.12)  # let Roblox register the focus change
            self._send_action()
            time.sleep(0.05)
            inst.last_interaction = time.time()
            inst.interactions += 1
            inst.last_error = ""
            return True
        except Exception as e:  # pragma: no cover - defensive
            inst.last_error = str(e)
            self._log("error", f"{inst.display_name}: {e}")
            return False
        finally:
            if was_hidden:
                w.show(hwnd, w.SW_HIDE)
                if moved_from:
                    w.set_pos(hwnd, moved_from[0], moved_from[1], 0, 0, w.SWP_NOSIZE | w.SWP_NOZORDER)
            elif was_min:
                w.show(hwnd, w.SW_SHOWMINNOACTIVE)

    def _send_action(self) -> None:
        a = self.action
        if a == "jump":
            w.send_key(VK["space"], 0.08)
        elif a == "walk":
            w.send_key(VK["w"], 0.12)
            time.sleep(0.05)
            w.send_key(VK["s"], 0.12)
        elif a == "camera":
            w.send_key(VK["left"], 0.10)
            time.sleep(0.05)
            w.send_key(VK["right"], 0.10)
        elif a == "zoom":
            w.send_key(VK["i"], 0.08)
            time.sleep(0.05)
            w.send_key(VK["o"], 0.08)
        else:
            key = (self.custom_key or "space").lower()
            vk = VK.get(key)
            if vk is None and len(key) == 1:
                vk = ord(key.upper())
            w.send_key(vk or VK["space"], 0.08)

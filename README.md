# Orbit — Roblox Manager

A Windows desktop app (Python + PySide6) that manages Roblox from one place: it finds every
running client and controls them all, keeps them from being kicked for being AFK, and launches
and organises all of your accounts.

![Instances](docs/screenshots/instances.png)

<table>
<tr>
<td><img src="docs/screenshots/accounts.png" alt="Accounts"><br><b>Accounts</b> – launch any account, join games, live status</td>
<td><img src="docs/screenshots/antiafk.png" alt="Anti-AFK"><br><b>Anti-AFK</b> – countdown, interval, input type</td>
</tr>
<tr>
<td><img src="docs/screenshots/performance.png" alt="Performance"><br><b>Performance</b> – render saver, efficiency, FPS cap, multi-instance</td>
<td><img src="docs/screenshots/settings.png" alt="Settings"><br><b>Settings</b> – scan interval, tray, hotkeys</td>
</tr>
</table>

### 26 instances at once

<table>
<tr>
<td><img src="docs/screenshots/instances-26.png" alt="26 instances"><br><b>Before</b> – 26 clients running</td>
<td><img src="docs/screenshots/instances-26-hidden.png" alt="26 instances hidden"><br><b>After Hide all</b> – every window hidden (outlined)</td>
</tr>
</table>

<sub>Screenshots use made-up demo instances (`tools/make_screenshots.py`, `tools/make_screenshots_many.py`).</sub>

## Run

```powershell
python -m pip install -r requirements.txt
python main.py
```

Or double-click `run.bat`. Windows 10/11 only.

### Download the exe
Grab `Orbit.exe` from the **Releases** page – no Python needed.

### Build the exe yourself
Run `build.bat` (uses PyInstaller and `Orbit.spec`); the result is `dist\Orbit.exe`.

## Features

| Area | What it does |
|---|---|
| **Auto-detection** | Scans every 2 s (configurable) for `RobloxPlayerBeta.exe` windows. Reads the client log to show the **username, game name and place ID**, and flags **disconnects**. |
| **Anti-AFK** | Focuses each instance for a moment, sends an input, then puts everything back (hidden, minimized and 1×1 windows stay that way, and focus returns to your window). |
| **Auto interaction** | Runs on a timer, **10 min by default**, with optional random jitter. A countdown ring shows when it runs next. Waits while you're typing. |
| **Manual interaction** | "Interact now" for everything, or per instance. |
| **Input choice** | Jump (Space), step W/S, camera nudge ←/→, zoom I/O, or a custom key. |
| **Disable 3D rendering** | "Render saver": 1×1 borderless viewport + Windows efficiency mode + lower priority + memory trim. |
| **Resolution** | Sets the exact *render* (client) size on all instances or one. Presets included. |
| **1×1** | True 1×1 pixel window (borderless, so Windows' minimum size doesn't apply). |
| **Show / Hide / Minimize / Maximize all** | Plus Tile (grid) and Cascade. Hidden windows also leave the taskbar. |
| **Return to default** | Restores each window's original style, size, position and visibility, its priority, and turns efficiency mode off. |
| **Extras** | Multi-instance unlock, FPS cap (ClientAppSettings), process priority, efficiency mode, memory trim, rename instances, close a client, per-instance anti-AFK toggle, activity log with export, tray icon, global hotkeys, always-on-top. |

## Account manager

| Area | What it does |
|---|---|
| **Add accounts** | Three ways: **log in** in a real browser (you solve any captcha; Orbit captures the cookie), paste a **`.ROBLOSECURITY` cookie**, or paste **`username:password`** lines (bulk; lines that hit a captcha are flagged to finish in a browser). |
| **Local & encrypted** | All credentials are stored with **Windows DPAPI**, tied to your Windows user, in `%APPDATA%\Orbit\accounts.dat`. Nothing is sent anywhere except Roblox's own servers. |
| **Launch** | Start Roblox signed in as any account using an authentication ticket — no need to log out and back in. |
| **Join** | By **Place ID**, by **Place + Job ID** (a specific server), or by **private-server link**. **Rejoin** the most recent game per account. |
| **Live status** | Panels show which accounts are **Online / In game (with the game name) / running on this PC**, matched to your local instances by user ID. |
| **Open in browser** | Opens roblox.com signed in as the account, in its own browser profile (sets the cookie over the DevTools protocol; falls back to copying the cookie). |
| **Aliases & descriptions** | Give each account a friendly name and a note. |
| **Groups** | Sort accounts into folders (Mains, Farm, Trading…). A group chip on each card, a group filter, and cards cluster by group — built for large account lists. |
| **Export** | JSON or CSV (optionally with cookies/passwords), or plain cookie / `username:password` lists. |

### Creating accounts — and what Orbit will *not* do

Orbit has a **create-account helper**: it generates a username (letters / numbers / underscore
all optional), a strong password (or your own), and a **21+ birthday** (automatic or manual, with
a 21+ check) and gender, then opens **Roblox's own sign-up page** pre-filled so you finish it.

**Orbit does not automate account creation and does not bypass CAPTCHAs.** You complete the
captcha and submit the form yourself; Orbit then captures the new account via browser login.
Mass-generating accounts and defeating Roblox's bot-detection is against Roblox's Terms and is
deliberately not built.

### Global hotkeys
`Ctrl+Alt+H` hide all · `Ctrl+Alt+S` show all · `Ctrl+Alt+I` interact now ·
`Ctrl+Alt+R` return to default · `Ctrl+Alt+A` toggle auto interaction

## Notes & limits

* **"Disable 3D rendering"**: a program outside the game can't call Roblox's
  `RunService:Set3dRenderingEnabled`. Render saver gets the same result from outside: the GPU only draws
  one pixel and Windows throttles the process.
* **FPS cap** uses the `DFIntTaskSchedulerTargetFps` fast flag. Roblox now limits which fast flags it
  accepts, so newer clients may ignore it. Bloxstrap/Fishstrap can overwrite the file; use their FPS
  setting instead.
* **Multi-instance** must be on *before* the first client starts.
* Anti-AFK briefly takes focus; if you're typing it waits (up to 45 s) until you pause.
* Settings live in `%APPDATA%\Orbit\settings.json`; accounts in `%APPDATA%\Orbit\accounts.dat` (DPAPI-encrypted).
* **Browser login / open-in-browser** need Chrome or Edge installed.
* **Accounts & Roblox's Terms**: managing your own accounts with cookies is a grey area under Roblox's
  Terms of Service — use it at your own risk. Orbit never shares your credentials and only talks to
  Roblox's own servers. It does **not** create accounts automatically or bypass CAPTCHAs.

## Layout

```
main.py                   entry point
orbit/win32.py            ctypes Win32 layer (windows, input, process, kernel objects)
orbit/instances.py        detection, log parsing, all window/process actions
orbit/antiafk.py          timer + interaction engine (own thread)
orbit/accounts.py         DPAPI storage, Roblox web API, per-account launch, browser login, signup helper
orbit/extras.py           settings, multi-instance, FPS cap, global hotkeys
orbit/ui/theme.py         design tokens + style sheet (mirrors design/orbit-design-tokens.json)
orbit/ui/widgets.py       custom-painted controls (toggle, countdown ring, radar, toasts…)
orbit/ui/pages.py         Instances / Anti-AFK / Performance / Activity / Settings pages
orbit/ui/accounts_page.py Accounts page, account cards, add/join/edit/export + create dialogs
orbit/ui/main_window.py   window, tray, hotkeys, glue
```

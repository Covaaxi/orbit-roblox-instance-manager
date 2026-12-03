<div align="center">

<img src="design/orbit.ico" width="88" alt="Orbit logo">

# Orbit

### The all-in-one control room for Roblox

Run every client, launch every account, and never get AFK-kicked again — from one clean Windows app.

[![Download](https://img.shields.io/badge/⬇_Download_Orbit-6C5CE7?style=for-the-badge)](https://github.com/Covaaxi/orbit-roblox-instance-manager/releases/latest)
&nbsp;
[![Windows](https://img.shields.io/badge/Windows_10_&_11-0078D6?style=for-the-badge&logo=windows&logoColor=white)](#)
&nbsp;
![Price](https://img.shields.io/badge/Free-00B894?style=for-the-badge)

<br>

![Instances](docs/screenshots/instances.png)

</div>

<br>

## Why Orbit?

If you juggle more than one Roblox window, you already know the pain: a dozen clients eating your RAM, accounts getting kicked the moment you look away, and no simple way to launch the right account into the right game. **Orbit fixes all of it.** One window. Every instance. Every account. Fully in your control.

<br>

<table>
<tr>
<td width="33%" valign="top">

### 🛰️ Manage every instance
Auto-detects every Roblox client and controls them together — hide, show, tile, resize, or shrink to a single pixel to save your GPU.

</td>
<td width="33%" valign="top">

### 💤 Never get AFK-kicked
A gentle, automatic nudge keeps every window alive on a timer. A live countdown shows the next tap. Pauses while you type.

</td>
<td width="33%" valign="top">

### 👥 All your accounts, one click
Store accounts locally and launch any of them signed-in — straight into a place, a specific server, or a private link.

</td>
</tr>
</table>

<br>

## See it in action

<table>
<tr>
<td><img src="docs/screenshots/accounts.png" alt="Accounts"><br><b>Accounts</b> — launch any account, join games, groups & live status</td>
<td><img src="docs/screenshots/antiafk.png" alt="Anti-AFK"><br><b>Anti-AFK</b> — countdown, interval, input type</td>
</tr>
<tr>
<td><img src="docs/screenshots/performance.png" alt="Performance"><br><b>Performance</b> — render saver, efficiency mode, FPS cap</td>
<td><img src="docs/screenshots/settings.png" alt="Settings"><br><b>Settings</b> — scan interval, tray, global hotkeys</td>
</tr>
</table>

### Built to scale — 26 instances, zero clutter

<table>
<tr>
<td><img src="docs/screenshots/instances-26.png" alt="26 instances"><br><b>26 clients running</b></td>
<td><img src="docs/screenshots/instances-26-hidden.png" alt="26 instances hidden"><br><b>One click to hide them all</b> (outlined)</td>
</tr>
</table>

<sub>Screenshots use made-up demo data — not a real account or game.</sub>

<br>

## Everything Orbit does

### 🛰️ Instance manager
- **Auto-detection** — finds every `RobloxPlayerBeta.exe` and reads each client's **username, game and place ID**, and flags disconnects.
- **Hide · Show · Minimize · Maximize all**, plus **Tile** and **Cascade**. Hidden windows leave the taskbar too.
- **Render saver** — a 1×1 borderless viewport, Windows efficiency mode, lower priority and a memory trim, so idle clients barely touch your GPU.
- **Resolution control** — set the exact client size on all instances or one, with presets, down to a true **1×1 pixel**.
- **Return to default** — restores every window's original size, position, style, priority and visibility in one click.

### 💤 Anti-AFK
- **Automatic** on a timer (10 min by default) with optional jitter, and a **countdown ring** for the next run.
- **Interact now** for everything or per instance.
- **Choose the input** — jump, step, camera nudge, zoom, or a custom key.
- Briefly focuses a window, sends the input, then puts everything back exactly as it was. Waits while you're typing.

### 👥 Account manager
- **Add accounts** three ways — sign in through a real browser, paste a `.ROBLOSECURITY` cookie, or paste `username:password` in bulk.
- **Launch signed-in** as any account with an authentication ticket — no logging in and out.
- **Join anything** — by Place ID, by Place + Job ID (a specific server), by private-server or share link, **by another player's username**, or **follow one of your own accounts into the same server**. Your last place / server / private link is remembered per account, so **Rejoin** is one click.
- **Private servers that actually launch** — Orbit opens the link signed-in in its built-in browser and hands Roblox's own play button straight to the client, so private and new share links join reliably.
- **Groups** — sort accounts into folders (Mains, Farm, Trading…) with a group chip on each card and a group filter, built for big lists.
- **Your own order** — drag cards to arrange them, **pin** the ones you use most to the top, or “Move to top” from the menu. Filtering by group reflows the rest to fill the gap.
- **Live status** — see which accounts are Online, In game (with the game name), or running on this PC.
- **Built-in browser** — open any account signed-in inside Orbit's own browser window, each with its own isolated profile, so several accounts stay logged in at once.
- **Aliases, descriptions & export** (JSON, CSV, cookies, or `username:password`).

### ⚡ Power tools
Multi-instance unlock · FPS cap · process priority · efficiency mode · memory trim · **customizable global hotkeys** (rebind to any combo, Function keys F1–F24 included) · tray icon · always-on-top (the built-in browser follows it too) · activity log with export.

<br>

## 🔒 Your accounts stay yours

Everything is **stored on your PC only**, encrypted with **Windows DPAPI** and tied to your Windows login. Orbit never sends your credentials anywhere except Roblox's own servers.

<br>

## Get started

<div align="center">

### [⬇ Download the latest Orbit.exe](https://github.com/Covaaxi/orbit-roblox-instance-manager/releases/latest)

No installer, no Python — just download and run on Windows 10 or 11.

</div>

Prefer to run from source or build it yourself?

```powershell
python -m pip install -r requirements.txt
python main.py
```

Or build the exe with `build.bat` (PyInstaller + `Orbit.spec`) → `dist\Orbit.exe`.

<br>

## Good to know

- **Creating accounts** — Orbit generates a username, a strong password and a 21+ birthday (all editable), then opens **Roblox's own sign-up page inside its built-in browser** with those details filled in. You solve the CAPTCHA and press Sign Up yourself; Orbit then captures the new account automatically. It never submits the form, bypasses the CAPTCHA, or mass-creates accounts.
- **"Disable 3D rendering"** — a program outside the game can't call Roblox's rendering switch; render saver gets the same effect from outside (one drawn pixel + Windows throttling).
- **FPS cap** uses a fast flag newer clients may ignore; Bloxstrap/Fishstrap can override it.
- **Multi-instance** must be enabled *before* the first client starts.
- **Account tools & Roblox's Terms** — managing your own accounts via cookies is a grey area under Roblox's Terms of Service; use Orbit at your own risk.

<br>

<details>
<summary><b>Project layout</b> (for developers)</summary>

```
main.py                   entry point
orbit/win32.py            ctypes Win32 layer (windows, input, process, kernel objects)
orbit/instances.py        detection, log parsing, all window/process actions
orbit/antiafk.py          timer + interaction engine (own thread)
orbit/accounts.py         DPAPI storage, Roblox web API, per-account launch, browser login
orbit/extras.py           settings, multi-instance, FPS cap, global hotkeys
orbit/ui/                 PySide6 interface (theme, widgets, pages, account cards, window)
```

Built with Python + PySide6 (Qt 6). Settings live in `%APPDATA%\Orbit\settings.json`; accounts in `%APPDATA%\Orbit\accounts.dat` (DPAPI-encrypted).

</details>

<div align="center">
<sub>Orbit is a community tool and is not affiliated with or endorsed by Roblox Corporation.</sub>
</div>

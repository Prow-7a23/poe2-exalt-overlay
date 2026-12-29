<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_active.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_idle.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_idle.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay

**Path of Exile 2 (PoE 2) Exalted Orb Price Checker, Waystone & Rare Trade2 Overlay, Upgrade Finder, Craft Advisor, and Merchant Shop Tracker for Windows**

[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)
[![License: MIT](https://img.shields.io/github/license/akinba/poe2-exalt-overlay?color=blue)](LICENSE)
[![Discussions](https://img.shields.io/github/discussions/akinba/poe2-exalt-overlay?color=purple&label=Discussions)](https://github.com/akinba/poe2-exalt-overlay/discussions)

### ⬇️ [Download Windows Installer (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [Portable ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [All Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

> [!NOTE]
> **Up to `v1.18.0`:** Live 3-language UI (**Türkçe**, **English**, **简体中文**) plus **11 PoE 2 game client clipboard languages** (`EN/TR/FR/DE/PT/RU/TH/TW/ES/KR/JP`), **`S/A/B/C` item grading** & **`▲/▼` D4-style equipped delta**, **`< | = | >` comparison toggles**, **In-Game Stash Highlight & Heatmap + Reprice Ladder**, **250-char RegEx Builder**, **Jackpot Alerts & opt-in Quick Replies**, **`Client.txt` Session Tracker & Mini-HUD**, **Build Profile (PoB2 / `.build` import)**, **Trade Profit Ledger**, **Craft EV & Waystone/Tablet grading**, **`F5` Hideout/town hotkey**, **`poe2db.tw` economy fallback**, and a **SHA-256 Auto-Updater**.

---

## ✨ Key Features

### 1. In-Game Price Check Overlay (`Ctrl + D`)
- **Hybrid Pricing Engine**: Instantly prices Runes, Soul Cores, Currency, Fragments, Essences, Omens, and Uniques via the live **`poe.ninja`** PoE 2 Economy API (with automatic **`poe2db.tw`** fallback for Exchange categories when `poe.ninja` is unavailable), while pricing Rare/Magic gear, skill gems, and Waystones against official **`/api/trade2`** listings in **Exalted Orbs** (with Divine & Chaos cross-rates).
- **11 Official PoE 2 Game Client Languages**: Automatically detects and normalizes clipboard tooltips from **English, Turkish, French, German, Portuguese, Russian, Thai, Traditional Chinese, Spanish, Korean, and Japanese** PoE 2 clients.
- **Deep Gear & Weapon Parsing**: Computes **Quality-20 projected DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, Armour/Evasion/Energy Shield/Spirit, Rune sockets, exact affix tiers (`P T2`, `S T1`), duplicate explicit mod merging (`P+S`), and equipment-vs-map stat disambiguation.
- **`S/A/B/C` Grading & `▲/▼` D4 Compare**: Grades inspected gear (`S/A/B/C`) and shows compact **`▲/▼` delta** rows against your saved equipped item in that slot, plus a 1-line **Build Cap / Req / Spirit** check (`CAP BREAK!`, `REQ FAIL`, or `All Caps OK`).
- **`< | = | >` Comparison Toggles & Position Memory**: Toggle each filter row between minimum (`>`), exact (`=`), or maximum (`<`), match **210+ `Grants Skill` abilities** (`SKILL` badge), Traps (`weapon.trap`), fractured/desecrated/rune/crafted/enchant/sanctum modifiers, and reduced/less inversions; remembers your last overlay position automatically.
- **Waystone (`Tier 1–16`) & Magic Item Support**: Parses `Monster Level`, `Revives Available`, `Pack Size`, and `Waystone Drop Chance` into the **Map Summary** bar and queries Trade2 cleanly using `map.waystone` and integer `map_filters` (`TIER` / `MAP` badges with exact `T{n}` selector).
- **Hover Item Preview, `Trade ↗` & 1-Click `Hideout`**: Hover any listing for a non-focus-stealing PoE 2 **Item Preview Popup** (`P#`/`S#` tiers, artwork, sockets, colored stats, Gold fee, seller tag), with dedicated **`Trade ↗`** and **`Hideout` / `Whisper`** buttons.

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/en/overlay_rare.png" alt="Rare Bow Price Check Overlay" width="400"/>
      <br/>
      <sub><b>Rare Gear Overlay:</b> Q20 DPS summary, mod tiers (<code>P T1</code>/<code>P T2</code>), <code>&lt; | = | &gt;</code> toggles, live Trade2 listings with <code>Trade ↗</code> &amp; <code>Hideout</code> buttons.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/en/overlay_waystone.png" alt="Magic Waystone Price Check Overlay" width="400"/>
      <br/>
      <sub><b>Magic Waystone Overlay:</b> Map Summary bar, exact <code>T1</code> tier filter (<code>map_filters</code>), optional <code>MAP</code> modifiers &amp; clean matching.</sub>
    </td>
  </tr>
</table>
<br/>
<img src="docs/images/en/item_preview_popup.png" alt="PoE 2 Hover Item Preview Tooltip" width="500"/>
<br/>
<sub><b>Hover Item Preview Tooltip:</b> Non-activating PoE 2 item inspection showing artwork, rune sockets, colored damage stats, <code>P#</code>/<code>S#</code> tiers, Gold fee, and seller tag.</sub>
</div>

### 2. Instant Economy Pricing & Stack Calculator
- **One-Key Lookup**: Hover over any Rune, Soul Core, Currency orb, Fragment, Essence, Omen, or Unique and press **`Ctrl + D`** to view its per-unit Exalted value, stack total (`5x Total = 31.7 Ex`), Divine/Chaos equivalents, and a 7-day trend sparkline.
- **Unidentified Uniques**: Lists all possible Uniques sharing that base type alongside their Exalted price ranges.

<div align="center">
  <img src="docs/images/en/overlay_rune.png" alt="Adept Rune Stack Economy Overlay" width="480"/>
  <br/>
  <sub><b>Economy Overlay:</b> Live Exalted rate, stack multiplier total, 7-day sparkline trend, and one-click <code>~b/o</code> note copy.</sub>
</div>

### 3. Equipment Paperdoll, Upgrade Finder & Build Profile (`PoB2 / .build`)
- **Paperdoll & Per-Slot Gear Profile**: Manage equipped gear visually, copy any slot via `Ctrl + C` (or **Find Better** from the overlay), and filter live Trade2 upgrades by **Max Budget**, **Max Lv**, **Min Gain**, **Item / Weapon Name** autocomplete, and dual-mode **Custom Affix/Suffix Search Studio**.
- **Build Profile & PoB2 / `.build` Import**: Start from 6 presets (`Deadeye Lightning`, `Titan Slam`, `Witch Minions`, `Stormweaver ES`, `Invoker Crit`, `Custom`), import **PoB2** codes or PoE 2 `.build` files (supporting 3 weapon sets and `-60%` Elemental Resistance map penalty with `0%` Chaos penalty), sync from equipped gear, and enforce cap/attribute/Spirit safety directly in **Upgrade Finder** and the `Ctrl + D` overlay.
- **Pros & Cons Ranking + Hover Preview & Hideout**: Ranks candidates (`+58% Big Upgrade`) with cap-break warnings, full hover previews, and per-row **`Trade ↗`** / **`Hideout`** buttons.

<div align="center">
  <img src="docs/images/en/dashboard_upgrade.png" alt="Equipment Upgrade Finder Tab" width="840"/>
  <br/>
  <sub><b>Upgrade Finder Dashboard:</b> Constrain by budget, level, and build caps, preserve granted skills like <code>Grants Skill: Parry</code>, inspect previews, and jump straight to <code>Trade ↗</code> or <code>Hideout</code>.</sub>
</div>

### 4. Merchant Shop Tracker, Stash Heatmap, Reprice Ladder & Profit Ledger (`My Shop`)
- **In-Game Self-Listing Verdict (`Ctrl + D`)**: Checks your `Note: ~price / ~b/o` buyout against the live market median (**Very Low / Underpriced / Ideal / Slightly High / Very High**).
- **Bulk Shop Audit, In-Game Stash Highlight & Heatmap**: Scan active listings per stash tab (`Player#1234`, excluding your own account), project an **always-on-top Stash / Merchant Highlight & Heatmap** directly over your grid, and follow suggested **Reprice Ladder** steps for stale (`48h+`) listings.
- **Trade Profit Ledger (`Sales Ledger` sub-tab)**: Deduplicates repriced/moved items via SHA-256 content fingerprinting (up to `500` retained sales), tracks **Today / 7d / League / Net Profit / Avg Sell Time** in Exalted & Divine, lets you edit **Craft Cost (Ex)** per sale, and feeds realized profit into your **Session Tracker**.

<div align="center">
  <img src="docs/images/en/dashboard_shop.png" alt="Merchant Shop Tracker Dashboard" width="840"/>
  <br/>
  <sub><b>My Shop Dashboard:</b> Audit listed tabs, visualize Stash Heatmap &amp; Reprice Ladder steps, review velocity alerts, and track net profit in the Sales Ledger.</sub>
  <br/><br/>
  <img src="docs/images/en/overlay_shop_compare.png" alt="Self Listing Price Comparison Banner" width="400"/>
  <br/>
  <sub><b>Self-Listing Comparison Banner:</b> Instant comparison between your listed buyout (<code>95.0 Ex</code>) and the live market median.</sub>
</div>

### 5. Live Market Explorer & Customizable Layout (`Market Explorer`)
- **PoE 2 Economy Browser**: Search and filter across Currency, Runes, Soul Cores, Fragments, Essences, Omens, Abyssal Bones, and Uniques with 7-day trend changes and volume/listing counts.
- **Customizable & Persistent Layout**: Drag-resize table columns, split panes, and window dimensions; sizes persist automatically with **Reset Layout** anytime.

<div align="center">
  <img src="docs/images/en/dashboard_market.png" alt="PoE 2 Market Explorer Tab" width="840"/>
  <br/>
  <sub><b>Market Explorer:</b> Live Exalted/Divine/Chaos exchange rates and searchable PoE 2 categories.</sub>
</div>

### 6. Craft Advisor (`Craft Advisor`) — Craft EV & Waystone/Tablet Grading
- **One-Click Gear & Map Analysis**: Inspect open Prefix/Suffix slots, missing Quality (`%20`), empty Rune sockets, **unrevealed Desecrated Modifiers** (`Well of Souls`), and `Sanctified`/`Corrupted` locks.
- **Craft EV Comparison & Risk Warnings**: Compares `Normal / Greater (ilvl 35+) / Perfect (ilvl 50+) Exalted Orb` and current PoE 2 Omens (honestly flagging estimated Desecrated/unpublished weights as `Est./?`), warns on destructive `Chaos`/`Annul`/`Vaal` and low-`ilvl <= 35` upgrades, and includes dedicated **Waystone & Precursor Tablet** juice-vs-safety grading (`Exalt / Desecrate / Vaal / Run As-Is / Bulk-Sell`, including T15–T16 & 4-mod Corrupted Nexus checks).

<div align="center">
  <img src="docs/images/en/dashboard_craft.png" alt="Craft Advisor Tab Preview" width="840"/>
  <br/>
  <sub><b>Craft Advisor:</b> Prefix/Suffix slot count, Craft EV options, Waystone/Tablet grading, Well of Souls detection, and live Exalted costs.</sub>
</div>

### 7. 250-Char RegEx Builder, Jackpot Alerts & Quick Replies
- **RegEx Builder (`RegEx`)**: Assemble PoE 2 vendor/stash search strings with danger & loot chips (synced one-click from **Build Presets**), strictly enforcing the in-game **250-character** limit with instant clipboard copy.
- **Jackpot Alerts & Opt-In Quick Replies**: Get audio/visual alerts for high-value loot or trade whispers, and trigger optional **opt-in** whisper quick-reply snippets without automated spam.

### 8. `Client.txt` Session Tracker, `F5` Hideout, Dashboard Overlay (`F9`) & Mini-HUD
- **Session Tracker (`Session`)**: Incrementally tails PoE 2 `Client.txt` (rotation/truncation-safe, EN/TR + area-ID fallback for other clients) with portal re-entry deduplication to report **Active Map Timer, Maps/hr, Div/hr, Hideout %, Deaths, Levels Gained**, and recent zones.
- **In-Game Dashboard Overlay (`F9` / `Esc`) & Floating Mini-HUD**: Press **`F9`** over PoE 2 (**Windowed Fullscreen** / **Windowed**) for the Always-on-Top Dashboard; the draggable **Mini Bar** displays live compact Session Mini-HUD chips (`1 Div`, `Map timer`, `Maps/hr`, `Last sale`) and 1-click tab jumps.
- **`F5` Hideout / Town Hotkey**: Send `/hideout` cleanly with a single keypress when PoE 2 is focused, plus `Client.txt` last-town World Map helper.

<div align="center">
  <img src="docs/images/en/ingame_dock.png" alt="Floating In-Game Mini Bar Preview" width="520"/>
  <br/>
  <sub><b>Floating In-Game Mini Bar:</b> Auto-appears over PoE 2 — instant 1-click tab access, <code>F9</code> toggle, and optional Session Mini-HUD telemetry.</sub>
</div>

### 9. Live Multi-Language UI (`Türkçe / English / 简体中文`)
- Switch between **Turkish (`Türkçe`, default)**, **English**, and **Simplified Chinese (`简体中文`)** anytime in **Settings → `Dil / Language / 语言`** — every panel, overlay card, Mini Bar button, system tray menu, and analysis engine updates live without restarting.

<div align="center">
  <img src="docs/images/en/dashboard_settings.png" alt="Multi-Language Settings Tab" width="840"/>
  <br/>
  <sub><b>Settings Tab:</b> Live language selector, custom hotkeys, <code>Client.txt</code> path, Session Mini-HUD toggle, opacity sliders, and account configuration.</sub>
</div>

---

## 🚀 Quick Start (Windows 10 / 11)

> [!IMPORTANT]
> Set Path of Exile 2 Display Mode to **Windowed Fullscreen** or **Windowed**. Standard exclusive Fullscreen blocks desktop overlay windows from rendering on top of the game.

### Option 1: Windows Installer (`Setup.exe` — Recommended)
1. Download **`PoE2-Exalt-Overlay-Setup.exe`** from the [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) page.
2. Run the setup wizard — installs per-user into `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay` (**no admin/UAC prompt required**, clean `--onedir` layout without UPX, Start Menu / Desktop shortcuts, and uninstaller).
3. Hover over any item in PoE 2 and press **`Ctrl + D`**, press **`F9`** for the full Dashboard, or press **`F5`** for Hideout.
4. **Auto-Updater & What's New**: Checks GitHub Releases on startup (or manually in **Settings → Check for Updates**), verifies `SHA256SUMS.txt`, updates cleanly, relaunches itself, and displays a **What's New** summary.

### Option 2: Portable ZIP (`--onedir`)
- Download **`PoE2-Exalt-Overlay-Portable-Windows.zip`**, extract anywhere, and launch `PoE2-Exalt-Overlay.exe`.

### Option 3: Run from Source / Build Locally
- **Requirements**: Windows 10/11 and [Python 3.11 or 3.12+](https://www.python.org/downloads/) (*check "Add Python to PATH"*).
- **One-Click Launch**: Double-click `setup_and_run.bat` to create `.venv`, install dependencies, and launch the app.
- **Build Installer Locally**: Double-click `build_exe.bat` (builds `dist\PoE2-Exalt-Overlay\` and `dist\PoE2-Exalt-Overlay-Setup.exe` when Inno Setup 6 is installed).

---

## ⌨️ Hotkeys

| Hotkey | Action |
| :--- | :--- |
| **`Ctrl + D`** | Copies the hovered item inside PoE 2 and opens the price-check overlay. (Falls back to clipboard when PoE 2 is unfocused.) |
| **`Ctrl + Alt + D`** | Opens the official `pathofexile.com/trade2` search directly in your browser with the generated filters. |
| **`Ctrl + Shift + D`** | Opens the overlay in **Quick Search** mode to look up any Rune, Unique, or Currency without leaving the game. |
| **`F5`** | Sends `/hideout` cleanly inside PoE 2 (with `Client.txt` last-town World Map helper). |
| **`F9`** | Toggles the full Dashboard directly over PoE 2 without Alt+Tab. |
| **`Esc`** | Closes the price-check overlay or hides the In-Game Overlay Dashboard and returns focus to PoE 2. |

---

## 🛡️ GGG Terms of Service & Optional `POESESSID`

- **Compliant by Design**: Sends at most one standard copy shortcut (`Ctrl+Alt+C`, with `Ctrl+C` fallback) per user hotkey press. Does **not** read game memory, modify game files, automate clicks, or run unattended macros. Quick replies and `/hideout` are strictly user-initiated and opt-in.
- **Smart Rate-Limit Protection**: Inspects GGG `X-Rate-Limit-Ip` response headers, keeps a safety margin on every window, surfaces exact Trade2 HTTP error details, and informs you cleanly if a cooldown is needed.
- **Optional `POESESSID`**: Works out of the box without any session cookie. Only if Cloudflare/GGG restricts anonymous `/api/trade2` calls (`HTTP 403`) on your IP, you can either click **"Trade Site ↗"** or paste your browser `POESESSID` locally in **Settings** — stored only on your disk, never logged or shared.

## 🧪 Developer Tests

```bash
pytest -v
```

*(On Linux/headless environments, run `QT_QPA_PLATFORM=offscreen pytest -v`.)*

## 🔒 Security, Verification & License

- **Open Source & MIT Licensed**: Released under the [MIT License](LICENSE). You can inspect every line of code or build the `.exe` yourself via `build_exe.bat`.
- **Clean Packaging**: Built with PyInstaller `--onedir` (**no UPX compression**) to minimize antivirus false positives.
- **Verify Downloads (`SHA256SUMS.txt`)**: Every release ships a `SHA256SUMS.txt` checksum file. You can verify the installer on Windows PowerShell before running:
  ```powershell
  Get-FileHash .\PoE2-Exalt-Overlay-Setup.exe -Algorithm SHA256
  ```
- **VirusTotal & Windows SmartScreen**: Unsigned open-source installers may trigger Windows SmartScreen (*More info → Run anyway*). You can also upload the downloaded `.exe` or paste its SHA-256 hash on [VirusTotal](https://www.virustotal.com/) to inspect scan results independently.
- **Feedback, Questions & Feature Requests**: Join [GitHub Discussions](https://github.com/akinba/poe2-exalt-overlay/discussions) or open an [Issue](https://github.com/akinba/poe2-exalt-overlay/issues). If you find the overlay helpful, a ⭐ **Star** on GitHub helps other PoE 2 players discover it!

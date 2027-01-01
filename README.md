<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_active.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_idle.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_idle.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay

**Path of Exile 2 (PoE 2) Live Item Search & Zero-Latency Auto-Hideout Snipe (`⚡ Auto-Hideout`), PoE 2 1.0.1 Interactive Atlas Studio, Exalted Orb Price Checker, Upgrade Finder, Craft & Socketables Studio, and Merchant Shop Tracker for Windows**

[![Website](https://img.shields.io/badge/Website-akinba.github.io-D4A84B?logo=githubpages&logoColor=white)](https://akinba.github.io/poe2-exalt-overlay/)
[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)
[![License: MIT](https://img.shields.io/github/license/akinba/poe2-exalt-overlay?color=blue)](LICENSE)
[![Discussions](https://img.shields.io/github/discussions/akinba/poe2-exalt-overlay?color=purple&label=Discussions)](https://github.com/akinba/poe2-exalt-overlay/discussions)

### 🌐 [Official Website](https://akinba.github.io/poe2-exalt-overlay/) · ⬇️ [Download Windows Installer (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [Portable ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [All Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

> [!NOTE]
> **What's New in `v1.67.0`:** **Live Item Search & Zero-Latency Auto-Hideout Snipe (`⚡ Auto-Hideout`)** with Left Vertical Live Mini-Bar and live `POESESSID` Trade2 Validator, **Endgame Studio & PoE 2 1.0.1 Interactive Atlas Skill Trees** (all 7 trees + Conquerors of Wraeclast + Atlas Masters `Doryani` / `Hilda` / `Jado` + 79 mechanic loot items), **Zero-Client-ID Character Sync** (`poe.ninja`, PoB2 `.xml`, `.build`, live `Client.txt`), **Per-Character Isolated Gear Profiles & Real PoE 2 1.0 Paperdoll Icons**, **Amulet Anoint Visual Passive Tree Picker**, **Build DNA + Craft & Socketables Studio**, **12 Live UI Languages** + **11 PoE 2 client clipboard languages**, **Live PoE 2 News/Maintenance Ticker**, **1-Click SHA-256 Hot Data Pack Updates**, and **Windows Safe Mode (`--safe-mode`)**!

---

## ✨ Key Features

### 1. ⚡ Live Item Search & Zero-Latency Auto-Hideout Snipe (`⚡ Auto-Hideout`)

> **The Real PoE 2 Trade Problem:** On the official PoE 2 trade website, by the time a high-demand item appears in your browser, you read the price, and you click *Travel to Hideout*, **the item is already sold** to faster snipers.

**PoE2 Exalt Overlay solves this head-on:**
- **Multi-Watch Live Search Studio**: Monitor multiple items simultaneously over live **WebSocket streams** with an automatic **resilient poll fallback**. All saved watches persist across restarts and restore automatically on startup, with custom stat/roll filters, max Exalted/Divine price caps, unique roll ranges, 3-second audio + flashing visual drop alerts, and instant expired-listing detection.
- **⚡ Auto-Hideout Snipe Mode**: The millisecond a matching listing drops under your price cap, the overlay dispatches the official Trade2 whisper/hideout teleport **automatically over a warm connection**, **auto-confirms `in-demand` (`continue`) popups**, and engages a **6-second post-teleport cooldown shield** so you beat the rush cleanly without double-teleporting.
- **Left Vertical Live Search Mini-Bar**: An ultra-compact left-edge HUD showing live incoming drops right over PoE 2 with 1-click **`⚡ Hideout`** teleport. Open or dismiss it instantly in **5 ways**: `✕` button on the bar, top Mini-Bar icon, system tray menu, live checkbox in **Settings**, or automatic hiding while Settings/Dashboard is open.
- **Live `POESESSID` Trade2 Validator**: Validates your session health directly against `pathofexile2.com`, auto-saves valid cookies when you click **`✓ Check`**, and warns you immediately if your cookie expires so you never miss a drop silently.

<div align="center">
  <img src="docs/images/showcase/live_auto_hideout_snipe.png" alt="Live Item Search and Zero-Latency Auto-Hideout Snipe Studio" width="840"/>
  <br/>
  <sub><b>Live Search &amp; ⚡ Auto-Hideout Snipe Studio:</b> Multi-watch WebSocket monitoring, instant price/roll filters, auto-confirmed <code>in-demand</code> hideout teleports, and 6-second cooldown shield.</sub>
  <br/><br/>
  <img src="docs/images/showcase/live_vertical_dock_and_settings.png" alt="Left Vertical Live Search Mini-Bar and Live POESESSID Validator" width="840"/>
  <br/>
  <sub><b>Left Vertical Live Mini-Bar &amp; Live <code>POESESSID</code> Validator:</b> Ultra-compact left-edge live drop feed with 1-click <code>⚡ Hideout</code>, 5-way instant toggle, and real-time <code>pathofexile2.com</code> session health check.</sub>
</div>

---

### 2. 🗺️ Endgame Studio & PoE 2 1.0.1 Interactive Atlas Skill Trees
- **All 7 PoE 2 1.0.1 Atlas Trees**: Explore **Core Atlas, Abyss, Breach, Vaal Temple, Expedition, Ritual, and Delirium** on a smooth, interactive **zoom/pan constellation canvas** with a responsive **35% / 65% side-by-side layout** (node breakdown & path planner beside the full tree).
- **Conquerors of Wraeclast & Atlas Masters (`Doryani`, `Hilda`, `Jado`)**: Built-in seasonal Conquerors progression guide, complete **Atlas Masters** skill trees & encounter guides, and a searchable database of **79 mechanic loot items** with live Exalted/Divine market values.

<div align="center">
  <img src="docs/images/showcase/endgame_atlas_tree_studio.png" alt="PoE 2 1.0.1 Interactive Atlas Skill Tree Studio" width="840"/>
  <br/>
  <sub><b>Interactive Atlas Tree Studio:</b> All 7 PoE 2 1.0.1 Atlas trees on a zoom/pan constellation canvas with responsive 35%/65% side-by-side planning.</sub>
  <br/><br/>
  <img src="docs/images/showcase/endgame_atlas_masters.png" alt="Endgame Atlas Masters Doryani Hilda Jado Guide" width="840"/>
  <br/>
  <sub><b>Atlas Masters &amp; Conquerors Guide:</b> Dedicated <code>Doryani</code>, <code>Hilda</code>, and <code>Jado</code> skill trees, encounter breakdowns, and 79 mechanic loot items.</sub>
</div>

---

### 3. 💎 In-Game Price Check Overlay (`Ctrl + D`), Upgrade Finder, Character Sync & Multi-Character Gear Profiles

#### In-Game Price Check (`Ctrl + D`) & Instant Economy Lookup
- **Hybrid Pricing Engine**: Instantly prices Runes, Soul Cores, Currency, Fragments, Essences, Omens, and Uniques via **`poe.ninja`** (with automatic **`poe2db.tw`** fallback), while pricing Rare/Magic gear, skill gems, and Waystones against official **`/api/trade2`** listings in **Exalted Orbs** (plus Divine & Chaos cross-rates and stack totals like `5x Total = 31.7 Ex`).
- **Deep Gear & Waystone Parsing**: Computes **Quality-20 projected DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, Armour/Evasion/ES/Spirit, Rune sockets, affix tiers (`P T2`, `S T1`), **`S/A/B/C` grading**, **`▲/▼` D4-style equipped delta**, **`< | = | >` comparison toggles**, **210+ `Grants Skill`** matches, `Tier 1–16` Waystone `map_filters`, and non-focus-stealing **Hover Item Previews** with 1-click **`Trade ↗`** and **`Hideout`**.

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
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/en/item_preview_popup.png" alt="PoE 2 Hover Item Preview Tooltip" width="400"/>
      <br/>
      <sub><b>Hover Item Preview Tooltip:</b> Non-activating PoE 2 tooltip showing artwork, rune sockets, colored stats, <code>P#</code>/<code>S#</code> tiers, Gold fee, and seller tag.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/en/overlay_rune.png" alt="Adept Rune Stack Economy Overlay" width="400"/>
      <br/>
      <sub><b>Economy Overlay:</b> Live Exalted rate, stack multiplier total, 7-day sparkline trend, and one-click <code>~b/o</code> note copy.</sub>
    </td>
  </tr>
</table>
</div>

#### Zero-Client-ID Character Sync, Multi-Character Paperdoll, Upgrade Finder & Anoint Tree Picker
- **Zero-Client-ID Character Sync**: Automatically syncs your characters, gear, and skills from **`poe.ninja`**, local **PoB2 `.xml`** / in-game **`.build`** files, and real-time **`Client.txt`** active character & level detection — no OAuth Client ID setup required.
- **Per-Character Isolated Gear Profiles & Real PoE 2 1.0 Paperdoll Icons**: Every character keeps its own paperdoll gear safely separated. Full **11 PoE 2 client language** normalization (including Turkish nominative/plural base normalization such as `Topaz Yüzük`, `Dengeli Uzun Kılıç`, etc.) resolves items directly to **real PoE 2 1.0 2D item art**.
- **Upgrade Finder & Build Caps**: Filter live Trade2 upgrades by **Max Budget**, **Max Lv**, **Min Gain**, **Item / Weapon Name**, and custom Affix/Suffix Studio while enforcing `-60%` Elemental Resistance map penalties, attributes, and Spirit caps.
- **Amulet Anoint Visual Passive Tree Picker**: Browse, search, and select Amulet Anoint notables directly on an interactive visual Passive Tree picker with instant Distilled Emotion recipe & Exalted cost calculation.

<div align="center">
  <img src="docs/images/en/dashboard_upgrade.png" alt="Equipment Upgrade Finder Tab" width="840"/>
  <br/>
  <sub><b>Upgrade Finder &amp; Per-Character Paperdoll:</b> Constrain by budget, level, and build caps, preserve granted skills, inspect previews, and jump straight to <code>Trade ↗</code> or <code>Hideout</code>.</sub>
  <br/><br/>
  <img src="docs/images/showcase/amulet_anoint_tree_picker.png" alt="Amulet Anoint Visual Passive Tree Picker" width="840"/>
  <br/>
  <sub><b>Amulet Anoint Visual Passive Tree Picker:</b> Pick notables visually on the passive tree with instant Distilled Emotion recipes and live market costs.</sub>
</div>

---

### 4. 🔨 Build DNA, Craft & Socketables (Rune / Soul Core / Idol) Studio
- **Build-Aware Craft Plans & EV Comparison**: Analyzes open Prefix/Suffix slots, missing Quality (`%20`), empty sockets, **unrevealed Desecrated Modifiers (`Well of Souls`)**, and `Sanctified`/`Corrupted` locks. Compares `Normal / Greater (ilvl 35+) / Perfect (ilvl 50+) Exalted Orb` and PoE 2 Omens against your Build DNA, plus **Waystone & Precursor Tablet** juice-vs-safety grading (`Exalt / Desecrate / Vaal / Run As-Is / Bulk-Sell`).
- **Socketables (Rune / Soul Core / Idol) Cost & Value Simulator**: Simulate socket combinations on weapons, armour, and gear to compare live DPS/defence gain per Exalted spent before committing a single Rune, Soul Core, or Idol.

<div align="center">
  <img src="docs/images/showcase/craft_socketables_studio.png" alt="Craft and Socketables Rune Soul Core Idol Studio" width="840"/>
  <br/>
  <sub><b>Craft &amp; Socketables Studio:</b> Build-aware craft plans paired with the Rune / Soul Core / Idol cost-to-value simulator.</sub>
  <br/><br/>
  <img src="docs/images/en/dashboard_craft.png" alt="Craft Advisor Tab Preview" width="840"/>
  <br/>
  <sub><b>Craft Advisor:</b> Prefix/Suffix slot count, Craft EV options, Waystone/Tablet grading, Well of Souls detection, and live Exalted costs.</sub>
</div>

---

### 5. 🌐 12 UI Languages, Live PoE 2 News/Maintenance Ticker & Zero-Reinstall Hot Data Updater
- **12 Live UI Languages**: Switch instantly without restarting between **Türkçe (`TR`), English (`EN`), 简体中文 (`ZH`), 繁體中文 (`ZH-TW`), Deutsch (`DE`), Español (`ES`), Français (`FR`), 日本語 (`JA`), 한국어 (`KO`), Português (`PT`), Русский (`RU`), and ไทย (`TH`)** — alongside **11 PoE 2 game client clipboard languages** (`EN/TR/FR/DE/PT/RU/TH/TW/ES/KR/JP`).
- **Live PoE 2 News & Maintenance Ticker**: Stay ahead of patch notes, server restarts, and maintenance windows directly inside the Dashboard header.
- **1-Click SHA-256 Hot Data Pack Updates**: Receive updated PoE 2 1.0.x Atlas trees, item bases, unique tables, and craft data in seconds via **SHA-256 verified Hot Data Packs** — no full `.exe` reinstall required.

---

### 6. 🏪 Merchant Shop Tracker, Stash Heatmap, Profit Ledger, Market Explorer & Session Mini-HUD
- **Merchant Shop Tracker (`My Shop`)**: Instant self-listing verdict on `Ctrl + D`, bulk stash tab audit, **always-on-top Stash / Merchant Highlight & Heatmap**, **Reprice Ladder** for stale (`48h+`) items, and **Trade Profit Ledger** (`500` deduplicated sales with Craft Cost editing and Today / 7d / League net profit).
- **Live Market Explorer (`Market Explorer`)**: Search Currency, Runes, Soul Cores, Fragments, Essences, Omens, Abyssal Bones, and Uniques with 7-day sparklines and customizable persistent column layouts.
- **250-Char RegEx Builder, Jackpot Alerts & Session Tracker (`Client.txt`)**: Build 250-char vendor/stash RegEx strings synced from Build Presets, track **Active Map Timer, Maps/hr, Div/hr, Hideout %, Deaths, Levels Gained**, and use **`F5` Hideout** / **`F9` In-Game Dashboard** / draggable **Mini Bar**.

<div align="center">
  <img src="docs/images/en/dashboard_shop.png" alt="Merchant Shop Tracker Dashboard" width="840"/>
  <br/>
  <sub><b>My Shop Dashboard:</b> Audit listed tabs, visualize Stash Heatmap &amp; Reprice Ladder steps, and track net profit in the Sales Ledger.</sub>
  <br/><br/>
  <table>
    <tr>
      <td align="center" width="50%">
        <img src="docs/images/en/overlay_shop_compare.png" alt="Self Listing Price Comparison Banner" width="400"/>
        <br/>
        <sub><b>Self-Listing Comparison:</b> Instant comparison between your listed buyout and the live market median.</sub>
      </td>
      <td align="center" width="50%">
        <img src="docs/images/en/ingame_dock.png" alt="Floating In-Game Mini Bar Preview" width="400"/>
        <br/>
        <sub><b>Floating In-Game Mini Bar:</b> Auto-appears over PoE 2 — instant tab access, <code>F9</code> toggle, and Session Mini-HUD telemetry.</sub>
      </td>
    </tr>
  </table>
  <br/>
  <img src="docs/images/en/dashboard_market.png" alt="PoE 2 Market Explorer Tab" width="840"/>
  <br/>
  <sub><b>Market Explorer:</b> Live Exalted/Divine/Chaos exchange rates and searchable PoE 2 categories.</sub>
  <br/><br/>
  <img src="docs/images/en/dashboard_settings.png" alt="Multi-Language Settings Tab" width="840"/>
  <br/>
  <sub><b>Settings Tab:</b> 12-language live selector, custom hotkeys, <code>Client.txt</code> path, Session Mini-HUD &amp; Vertical Dock toggles, opacity sliders, and account setup.</sub>
</div>

---

## 🚀 Quick Start (Windows 10 / 11)

> [!IMPORTANT]
> Set Path of Exile 2 Display Mode to **Windowed Fullscreen** or **Windowed**. Standard exclusive Fullscreen blocks desktop overlay windows from rendering on top of the game.

### Option 1: Windows Installer (`Setup.exe` — Recommended)
1. Download **`PoE2-Exalt-Overlay-Setup.exe`** from the [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) page.
2. Run the setup wizard — installs per-user into `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay` (**no admin/UAC prompt required**, clean `--onedir` layout without UPX, Start Menu / Desktop shortcuts including **Safe Mode**, and uninstaller).
3. Hover over any item in PoE 2 and press **`Ctrl + D`**, press **`F9`** for the full Dashboard, or press **`F5`** for Hideout.
4. **Auto-Updater & Hot Data Packs**: Checks GitHub Releases on startup (or manually in **Settings → Check for Updates**), verifies `SHA256SUMS.txt`, updates cleanly, and supports 1-click Hot Data Pack refreshes without reinstalling.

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

## 🛡️ GGG Terms of Service & `POESESSID`

- **Compliant by Design**: Sends at most one standard copy shortcut (`Ctrl+Alt+C`, with `Ctrl+C` fallback) per user hotkey press. Does **not** read game memory, modify game files, automate clicks, or run unattended macros. Quick replies and `/hideout` are strictly user-initiated and opt-in.
- **Smart Rate-Limit Protection**: Inspects GGG `X-Rate-Limit-Ip` response headers, keeps a safety margin on every window, surfaces exact Trade2 HTTP error details, and informs you cleanly if a cooldown is needed.
- **`POESESSID` & Live Trade2 Validator**: Price checking works out of the box without any session cookie. For **Live Search WebSockets**, **`⚡ Auto-Hideout`**, or when Cloudflare/GGG restricts anonymous `/api/trade2` calls (`HTTP 403`), paste your browser `POESESSID` in **Settings** and click **`✓ Check`** to validate directly against `pathofexile2.com` and auto-save it locally — stored only on your disk, never logged or shared.

## 🧪 Developer Tests

```bash
pytest -v
```

*(On Linux/headless environments, run `QT_QPA_PLATFORM=offscreen pytest -v`.)*

---

## 🔒 Windows Security, Corporate/Work PC Troubleshooting & Safe Mode

- **Open Source & MIT Licensed**: Released under the [MIT License](LICENSE). You can inspect every line of code or build the `.exe` yourself via `build_exe.bat`.
- **Clean Packaging**: Built with PyInstaller `--onedir` (**no UPX compression**) to minimize antivirus false positives.
- **Verify Downloads (`SHA256SUMS.txt`)**: Every release ships a `SHA256SUMS.txt` checksum file. Verify on Windows PowerShell before running:
  ```powershell
  Get-FileHash .\PoE2-Exalt-Overlay-Setup.exe -Algorithm SHA256
  ```
- **VirusTotal & Windows SmartScreen**: Unsigned open-source installers may trigger Windows SmartScreen (*More info → Run anyway*). You can also verify the `.exe` or its SHA-256 hash on [VirusTotal](https://www.virustotal.com/).

### 🛠️ Troubleshooting: `.exe` Blocked or Won't Open on a Work / Corporate PC
If Windows or a corporate/work laptop blocks the `.exe` or the window fails to appear:
1. **Unblock Windows Mark-of-the-Web (MOTW)**: Right-click the downloaded `.exe` → **Properties → check "Unblock" → Apply**, or run in PowerShell:
   ```powershell
   Unblock-File .\PoE2-Exalt-Overlay-Setup.exe
   ```
2. **Launch in Safe Mode (`--safe-mode`)**: On work laptops, Remote Desktop (RDP), or older integrated GPU drivers, launch **Start Menu → PoE2 Exalt Overlay (Safe Mode)** (which runs with `--safe-mode --dashboard`, software rendering, and disabled GPU acceleration).
3. **Inspect Startup Diagnostics**: Check exact startup or crash details in:
   - `%LOCALAPPDATA%\PoE2ExaltOverlay\logs\startup.log`
   - `%LOCALAPPDATA%\PoE2ExaltOverlay\logs\crash.log`
4. **Corporate EDR / Smart App Control / AppLocker**: Because this is an unsigned open-source `.exe`, strict corporate EDR tools, Windows **Smart App Control**, or **AppLocker** policies may block execution until your IT administrator allowlists the binary — in that case, you can run transparently from Python source via **`setup_and_run.bat`**.

- **Feedback, Questions & Feature Requests**: Join [GitHub Discussions](https://github.com/akinba/poe2-exalt-overlay/discussions) or open an [Issue](https://github.com/akinba/poe2-exalt-overlay/issues). If you find the overlay helpful, a ⭐ **Star** on GitHub helps other PoE 2 players discover it!

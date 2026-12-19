<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_active.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_idle.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_idle.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay

**Path of Exile 2 (PoE 2) Exalted Orb Price Checker, Waystone & Rare Trade2 Overlay, Upgrade Finder, Craft Advisor, and Merchant Shop Tracker for Windows**

[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)

### ⬇️ [Download Windows Installer (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [Portable ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [All Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

> [!NOTE]
> **Multi-Language UI (`v1.6.0+`), `poe2db.tw` Fallback (`v1.6.1+`) & Hover Preview + 1-Click Hideout (`v1.7.0+`):** The entire desktop application (Dashboard, `Ctrl + D` Overlay, Floating Mini Bar, Tray Menu, Craft Advisor, Shop Tracker, and Upgrade Finder) supports **Turkish (`Türkçe`, default)**, **English**, and **Simplified Chinese (`简体中文`)**, switchable live anytime from **Settings → `Dil / Language / 语言`**. Hovering any listing opens a full PoE 2-style **Item Preview Tooltip** (`P#`/`S#` tiers, colored properties, sockets & fees), with dedicated **`Trade ↗`** and **`Hideout` / `Whisper`** action buttons. Whenever **`poe.ninja`** is unreachable, the economy client automatically falls back to **`poe2db.tw`**.

---

## ✨ Key Features

### 1. In-Game Price Check Overlay (`Ctrl + D`)
- **Hybrid Pricing Engine**: Instantly prices Runes, Soul Cores, Currency, Fragments, Essences, Omens, and Uniques via the live **`poe.ninja`** PoE 2 Economy API (with automatic **`poe2db.tw`** fallback for Exchange categories when `poe.ninja` is unavailable), while pricing Rare/Magic gear, skill gems, and Waystones against official **`/api/trade2`** listings in **Exalted Orbs** (with Divine & Chaos cross-rates).
- **Deep Gear & Weapon Parsing**: Computes **Quality-20 projected DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, Armour/Evasion/Energy Shield/Spirit, Rune sockets, and exact affix tiers (`P T2`, `S T1`).
- **`Grants Skill` & Special Modifiers**: Automatically matches `Grants Skill: Parry` and **210+ PoE 2 `skill.*` abilities** (`SKILL` badge), fractured/desecrated prefixes (`FRAC`, `DESC`), and reduced-value mod inversions.
- **Waystone (`Tier 1–16`) & Magic Item Support**: Parses `Monster Level`, `Revives Available`, `Pack Size`, and `Waystone Drop Chance` into the **Map Summary** bar and queries Trade2 cleanly using `map.waystone` and integer `map_filters` (`TIER` / `MAP` badges with exact `T{n}` selector) so decorated Magic names such as `Waystone (Tier 1) of Drought` never trigger HTTP 400 errors.
- **Hover Item Preview, `Trade ↗` & 1-Click `Hideout` (`v1.7.0+`)**: Move the mouse over any listed item to display a non-focus-stealing PoE 2 **Item Preview Popup** with artwork, rune sockets, colored element stats, explicit/fractured/desecrated tiers (`P#`/`S#`), gold fee, and seller name; click **`Trade ↗`** to open that listing on the official Trade site or **`Hideout` / `Whisper`** to travel directly to the seller's Hideout (when `POESESSID` is configured in Settings) or copy the whisper text.

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/en/overlay_rare.png" alt="Rare Bow Price Check Overlay" width="400"/>
      <br/>
      <sub><b>Rare Gear Overlay:</b> Q20 DPS summary, mod tiers (<code>P T1</code>/<code>P T2</code>), live Trade2 listings with dedicated <code>Trade ↗</code> &amp; <code>Hideout</code> buttons.</sub>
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
<sub><b>Hover Item Preview Tooltip (v1.7.0+):</b> Non-activating PoE 2 item inspection showing artwork, rune sockets, colored damage stats, <code>P#</code>/<code>S#</code> tiers, Gold fee, and seller tag.</sub>
</div>

### 2. Instant Economy Pricing & Stack Calculator
- **One-Key Lookup**: Hover over any Rune, Soul Core, Currency orb, Fragment, Essence, Omen, or Unique and press **`Ctrl + D`** to view its per-unit Exalted value, stack total (`5x Total = 31.7 Ex`), Divine/Chaos equivalents, and a 7-day trend sparkline.
- **Unidentified Uniques**: Lists all possible Uniques sharing that base type alongside their Exalted price ranges.

<div align="center">
  <img src="docs/images/en/overlay_rune.png" alt="Adept Rune Stack Economy Overlay" width="480"/>
  <br/>
  <sub><b>Economy Overlay:</b> Live Exalted rate, stack multiplier total, 7-day sparkline trend, and one-click <code>~b/o</code> note copy.</sub>
</div>

### 3. Equipment Upgrade Finder (`Upgrade Finder`)
- **Per-Slot Gear Profile**: Copy your equipped Weapon, Offhand, Body Armour, Helmet, Gloves, Boots, Rings, Amulet, or Belt with `Ctrl + C` (or click **Find Better** directly inside the overlay) to save it into your gear profile.
- **Budget, Level & Item/Weapon Name Search**: Filter live Trade2 upgrades by **Max Budget** (`Exalted (Eq.)`, `Exalted Only`, `Divine`, or `Chaos`), **Max Lv**, **Min Gain** (`+10%`, `+20%`, `+35%`), **Item / Weapon Name** (`Flourished Longsword`, `Balanced Longsword`, Uniques, or partial keywords via PoE 2 1.0 autocomplete), and **Granted Skills**.
- **Pros & Cons Ranking + Hover Preview & Hideout**: Ranks candidates (`+58% Big Upgrade`), lets you hover any candidate row for its full item preview tooltip, and provides per-row & bottom **`Trade ↗`** and **`Travel to Hideout`** action buttons.

<div align="center">
  <img src="docs/images/en/dashboard_upgrade.png" alt="Equipment Upgrade Finder Tab" width="840"/>
  <br/>
  <sub><b>Upgrade Finder Dashboard:</b> Constrain by budget and level, preserve granted skills like <code>Grants Skill: Parry</code>, inspect candidate previews, and jump straight to <code>Trade ↗</code> or <code>Hideout</code>.</sub>
</div>

### 4. Merchant Shop Tracker & Instant Self-Listing Check (`My Shop`)
- **In-Game Self-Listing Verdict (`Ctrl + D`)**: Checking an item inside your own Merchant Shop or Public Stash reads its `Note: ~price / ~b/o` buyout and compares it against the live market median with a clear verdict banner (**Very Low / Underpriced / Ideal / Slightly High / Very High**).
- **Bulk Shop Audit**: Enter your PoE account name (`Player#1234`) to scan active listings per stash tab, price Uniques/Runes/Currency instantly, price Rare items via Trade2 (automatically excluding your own account), flag stale items (`48h+`), and warn when fast sales suggest an item was priced too low.

<div align="center">
  <img src="docs/images/en/dashboard_shop.png" alt="Merchant Shop Tracker Dashboard" width="840"/>
  <br/>
  <sub><b>My Shop Dashboard:</b> Audit all listed tabs, spot underpriced or stale items, and review sold-item velocity alerts.</sub>
  <br/><br/>
  <img src="docs/images/en/overlay_shop_compare.png" alt="Self Listing Price Comparison Banner" width="400"/>
  <br/>
  <sub><b>Self-Listing Comparison Banner:</b> Instant comparison between your listed buyout (<code>95.0 Ex</code>) and the live market median.</sub>
</div>

### 5. Live Market Explorer & Customizable Layout (`Market Explorer`)
- **PoE 2 Economy Browser**: Search and filter across Currency, Runes, Soul Cores, Fragments, Essences, Omens, Abyssal Bones, and Uniques with 7-day trend changes and volume/listing counts.
- **Customizable & Persistent Layout**: Drag-resize table columns, split panes, and window dimensions; sizes are saved automatically and can be restored anytime via **Reset Layout**.

<div align="center">
  <img src="docs/images/en/dashboard_market.png" alt="PoE 2 Market Explorer Tab" width="840"/>
  <br/>
  <sub><b>Market Explorer:</b> Live Exalted/Divine/Chaos exchange rates and searchable PoE 2 categories.</sub>
</div>

### 6. Craft Advisor (`Craft Advisor`) — Step-by-Step Currency & Abyss Planner
- **One-Click Gear Analysis**: Paste any weapon, armour, shield, ring, amulet, jewel, or Waystone (`Ctrl + C`) directly into **Craft Advisor** (or click **Craft Advice** inside the `Ctrl + D` overlay or **Upgrade Finder**) to inspect open Prefix/Suffix affix slots, missing Quality (`%20`), empty Rune sockets, and **unrevealed Desecrated Modifiers** (`Well of Souls`).
- **Live Exalted Costs & Risk Filter**: Orders free/safe foundational steps (`Well of Souls`, `Blacksmith's Whetstone` / `Armourer's Scrap`, `Artificer's Orb`, best-value Runes, `Exalted Orb`, `Abyssal Bones`) ahead of high-cost/risky options (`Perfect Essence`, `Chaos Orb`, `Omen of Abyssal Echoes`, `Omen of Light`, `Omen of Whittling`, `Vaal Orb`) with live currency pricing and automatic leveling waste warnings.

<div align="center">
  <img src="docs/images/en/dashboard_craft.png" alt="Craft Advisor Tab Preview" width="840"/>
  <br/>
  <sub><b>Craft Advisor:</b> Prefix/Suffix slot count, Quality/Socket deficit, Well of Souls detection, safe foundational cost, and live currency recommendations.</sub>
</div>

### 7. Alt+Tab-Free In-Game Dashboard Overlay (`F9` / `Esc`) & Floating Mini Bar
- **In-Game Dashboard Overlay (`Overlay: ON`)**: While playing PoE 2 (**Windowed Fullscreen** or **Windowed**), press **`F9`** to toggle the full Dashboard directly over the game as an Always-on-Top window with configurable opacity; press **`Esc`** or click **`Return to Game (Esc)`** to hide the panel and restore focus immediately to Path of Exile 2.
- **Draggable Floating Mini Bar**: Automatically appears near the top of the screen when PoE 2 is focused and hides when you switch away; jump directly to `Market`, `Shop`, `Upgrade`, `Craft`, or `F9` with one click, drag to reposition, or collapse with **`« / »`**.

<div align="center">
  <img src="docs/images/en/ingame_dock.png" alt="Floating In-Game Mini Bar Preview" width="520"/>
  <br/>
  <sub><b>Floating In-Game Mini Bar:</b> Auto-appears over PoE 2 — instant 1-click access to <code>Market</code>, <code>Shop</code>, <code>Upgrade</code>, <code>Craft</code>, and <code>F9</code> toggle.</sub>
</div>

### 8. Live Multi-Language UI (`Türkçe / English / 简体中文`)
- Switch between **Turkish (`Türkçe`, default)**, **English**, and **Simplified Chinese (`简体中文`)** anytime in **Settings → `Dil / Language / 语言`** — every panel, overlay card, Mini Bar button, system tray menu, and craft/shop analysis engine updates instantaneously without restarting.

<div align="center">
  <img src="docs/images/en/dashboard_settings.png" alt="Multi-Language Settings Tab" width="840"/>
  <br/>
  <sub><b>Settings Tab:</b> Live language selector, custom hotkeys, overlay/dashboard opacity sliders, and account configuration.</sub>
</div>

---

## 🚀 Quick Start (Windows 10 / 11)

> [!IMPORTANT]
> Set Path of Exile 2 Display Mode to **Windowed Fullscreen** or **Windowed**. Standard exclusive Fullscreen blocks desktop overlay windows from rendering on top of the game.

### Option 1: Windows Installer (`Setup.exe` — Recommended)
1. Download **`PoE2-Exalt-Overlay-Setup.exe`** from the [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) page.
2. Run the setup wizard — it installs per-user into `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay` (**no admin/UAC prompt required**, clean `--onedir` layout without UPX to minimize antivirus false positives, plus Start Menu / Desktop shortcuts and a clean uninstaller).
3. Hover over any item in PoE 2 and press **`Ctrl + D`**, or press **`F9`** anytime to open the Dashboard over the game.
4. **Auto-Updates & What's New**: The app checks GitHub Releases on startup (or manually in **Settings → Check for Updates**), verifies `SHA256SUMS.txt`, updates cleanly, relaunches itself, and displays a **What's New** summary.

### Option 2: Portable ZIP (`--onedir`)
- Download **`PoE2-Exalt-Overlay-Portable-Windows.zip`**, extract anywhere, and launch `PoE2-Exalt-Overlay.exe`.

### Option 3: Run from Source / Build Locally
- **Requirements**: Windows 10/11 and [Python 3.11 or 3.12+](https://www.python.org/downloads/) (*check "Add Python to PATH"*).
- **One-Click Launch**: Double-click `setup_and_run.bat` to create `.venv`, install `PySide6` & `httpx`, and launch the app.
- **Build Installer Locally**: Double-click `build_exe.bat` (builds `dist\PoE2-Exalt-Overlay\` and `dist\PoE2-Exalt-Overlay-Setup.exe` when Inno Setup 6 is installed).

---

## ⌨️ Hotkeys

| Hotkey | Action |
| :--- | :--- |
| **`Ctrl + D`** | Copies the hovered item inside PoE 2 and opens the price-check overlay. (Falls back to current clipboard text when PoE 2 is unfocused.) |
| **`Ctrl + Alt + D`** | Opens the official `pathofexile.com/trade2` search directly in your browser with the generated filters. |
| **`Ctrl + Shift + D`** | Opens the overlay in **Quick Search** mode to look up any Rune, Unique, or Currency without leaving the game. |
| **`F9`** | Toggles the full Dashboard (`Market`, `My Shop`, `Upgrade Finder`, `Craft Advisor`) directly over PoE 2 without Alt+Tab. |
| **`Esc`** | Closes the price-check overlay or hides the In-Game Overlay Dashboard and returns focus to PoE 2. |

---

## 🛡️ GGG Terms of Service & Optional `POESESSID`

- **Compliant by Design**: Sends at most one standard copy shortcut (`Ctrl+Alt+C`, with `Ctrl+C` fallback) per user hotkey press. Does **not** read game memory, modify game files, automate clicks, or send macros.
- **Smart Rate-Limit Protection**: Inspects GGG `X-Rate-Limit-Ip` response headers, keeps a safety margin on every window, surfaces exact Trade2 HTTP error details, and informs you cleanly if a cooldown is needed.
- **Optional `POESESSID`**: Works out of the box without any session cookie. Only if Cloudflare/GGG restricts anonymous `/api/trade2` calls (`HTTP 403`) on your IP, you can either click **"Trade Site ↗"** or paste your browser `POESESSID` locally in the **Settings** tab — stored only on your disk, never logged or shared.

## 🧪 Developer Tests

```bash
pytest -v
```

*(On Linux/headless environments, run `QT_QPA_PLATFORM=offscreen pytest -v`.)*

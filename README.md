<div align="center">

# PoE2 Exalt Overlay

**Path of Exile 2 (PoE 2) Exalted Orb Price Checker, Waystone & Rare Trade2 Overlay, Upgrade Finder, and Merchant Shop Tracker for Windows**

**Path of Exile 2 (PoE 2) Exalted Orb Odaklı Fiyat Sorgulama Overlay'i, Waystone/Trade2 Arama, Yükseltme Bulucu ve Dükkan Takip Aracı**

**《流放之路 2》(PoE 2) Windows 端崇高石 (Exalted Orb) 实时查价悬浮窗、引路石/Trade2 检索、装备提升查找器与商店定价监控工具**

[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)

<br/>

**[🇬🇧 English](#english)** · **[🇹🇷 Türkçe](#turkce)** ([Tam Sayfa / Standalone](README.tr.md)) · **[🇨🇳 简体中文](#chinese)** ([完整页面 / Standalone](README.zh-CN.md))

<br/>

### ⬇️ [Download Latest Windows Executable (`PoE2-Exalt-Overlay.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

<a id="english"></a>

## 🇬🇧 English Documentation

> [!NOTE]
> **Multi-Language UI (`v1.6.0+`) & Automatic `poe2db.tw` Economy Fallback (`v1.6.1+`):** The entire desktop application (Dashboard, Ctrl+D Overlay, In-Game Floating Mini Bar, Tray menu, Craft Advisor, Shop Tracker, and Upgrade Finder) supports **Turkish (`Türkçe`, default)**, **English**, and **Simplified Chinese (`简体中文`)**, switchable live at any time from **Settings → `Dil / Language / 语言`**. All item names, explicit/implicit mods, granted skills, runes, currency, and Waystones copied from the **English Path of Exile 2 client** are parsed and queried natively. Whenever **`poe.ninja`** is unreachable or blocked by a network filter, the economy client automatically falls back to **`poe2db.tw`** (`Currency`, `Runes`, `Soul Cores`, `Fragments`, `Essences`, `Omens`, `Abyss`, `Expedition`, `Uncut Gems`, `Idols`) so Market Explorer, Divine/Chaos/Exalted rates, Craft Advisor live costs, and `Ctrl+D` economy lookups keep working seamlessly.

### ✨ Key Features

#### 1. In-Game Price Check Overlay (`Ctrl + D`)
- **Hybrid Pricing Engine**: Instantly prices Runes, Soul Cores, Currency, Fragments, Essences, Omens, and Uniques via the live **`poe.ninja`** PoE 2 Economy API (with automatic **`poe2db.tw`** fallback for Exchange categories when `poe.ninja` is unavailable), while pricing Rare/Magic gear, skill gems, and Waystones against official **`/api/trade2`** listings in **Exalted Orbs** (with Divine & Chaos cross-rates).
- **Deep Gear & Weapon Parsing**: Computes **Quality-20 projected DPS** (`Total DPS`, `Q20 DPS`, `pDPS`, `eDPS`), Crit/APS, Armour/Evasion/Energy Shield/Spirit, Rune sockets, and exact affix tiers (`P T2`, `S T1`).
- **`Grants Skill` & Special Modifiers**: Automatically matches `Grants Skill: Parry` and **210+ PoE 2 `skill.*` abilities** (`SKILL` badge), fractured/desecrated prefixes (`FRAC`, `DESC`), and reduced-value mod inversions.
- **Waystone (`Tier 1–16`) & Magic Item Support**: Parses `Monster Level`, `Revives Available`, `Pack Size`, and `Waystone Drop Chance` into a **Map Summary** bar (`Harita Özeti`) and queries Trade2 cleanly using the `map.waystone` category and integer `map_filters` (`TIER` / `MAP` badges with exact `T{n}` selector) so decorated Magic names such as `Waystone (Tier 1) of Drought` never fail with HTTP 400.

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/overlay_rare.png" alt="Rare Bow Price Check Overlay" width="400"/>
      <br/>
      <sub><b>Rare Gear Overlay:</b> Q20 DPS summary, mod tiers (<code>P T1</code>/<code>P T2</code>), live Trade2 Exalted listings & instant seller links.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/overlay_waystone.png" alt="Magic Waystone Price Check Overlay" width="400"/>
      <br/>
      <sub><b>Magic Waystone Overlay:</b> Map Summary bar, exact <code>T1</code> tier filter (<code>map_filters</code>), optional <code>MAP</code> filters & clean mod matching.</sub>
    </td>
  </tr>
</table>
</div>

#### 2. Instant Economy Pricing & Stack Calculator
- **One-Key Lookup**: Hover over any Rune, Soul Core, Currency orb, Fragment, Essence, Omen, or Unique and press `Ctrl + D` to see its per-unit Exalted value, stack total (`5x Toplam = 31.7 Ex`), Divine/Chaos equivalents, and a 7-day trend sparkline.
- **Unidentified Uniques**: Lists all possible Uniques sharing that base type alongside their Exalted price ranges.

<div align="center">
  <img src="docs/images/overlay_rune.png" alt="Adept Rune Stack Economy Overlay" width="480"/>
  <br/>
  <sub><b>Economy Overlay:</b> Live <code>poe.ninja</code> Exalted rate, stack multiplier total, 7-day sparkline trend, and one-click <code>~b/o</code> note copy.</sub>
</div>

#### 3. Equipment Upgrade Finder (`Yükseltme Bul`)
- **Per-Slot Gear Profile**: Copy your equipped Weapon, Offhand, Body Armour, Helmet, Gloves, Boots, Rings, Amulet, or Belt with `Ctrl + C` (or click **Daha İyisini Bul** directly inside the overlay) to save it into your gear profile.
- **Budget, Level & Weapon/Item Name Search**: Filter live Trade2 upgrades by **Max Budget** (`Exalted Eq.`, `Exalted Only`, `Divine`, or `Chaos`), **Max Character Level**, **Minimum Gain %** (`+10%`, `+20%`, `+35%`), **Weapon/Item Name** (`Flourished Longsword`, `Balanced Longsword`, Uniques, or partial names like `Longsword` via PoE 2 1.0 autocomplete), and **Granted Skills**.
- **Pros & Cons Ranking Table**: Ranks candidates (`+58% Big Upgrade`) and compares DPS, defences, Life, and Elemental Resistances line by line with direct seller Trade2 links.

<div align="center">
  <img src="docs/images/dashboard_upgrade.png" alt="Equipment Upgrade Finder Tab" width="820"/>
  <br/>
  <sub><b>Upgrade Finder Dashboard:</b> Constrain by budget and level, preserve required skills like <code>Grants Skill: Parry</code>, and compare stat gains.</sub>
</div>

#### 4. Merchant Shop Tracker & Instant Self-Listing Check (`Dükkanım`)
- **In-Game Self-Listing Verdict (`Ctrl + D`)**: Checking an item inside your own Merchant Shop or Public Stash reads its `Note: ~price / ~b/o` value and compares it against the live market median with a clear verdict banner (**Severely Underpriced / Underpriced / Ideal / Slightly High / Overpriced**).
- **Bulk Shop Audit**: Enter your PoE account name (`Player#1234`) to scan active listings per stash tab, price Uniques/Runes/Currency via `poe.ninja`, price Rare items via Trade2 (automatically excluding your own account), flag stale items (`48h+`), and warn when fast sales suggest an item was priced too low.

<div align="center">
  <img src="docs/images/dashboard_shop.png" alt="Merchant Shop Tracker Dashboard" width="820"/>
  <br/>
  <sub><b>Shop Tracker Dashboard:</b> Audit all listed tabs, spot underpriced/stale items, and review sold-item velocity alerts.</sub>
  <br/><br/>
  <img src="docs/images/overlay_shop_compare.png" alt="Self Listing Price Comparison Banner" width="400"/>
  <br/>
  <sub><b>Self-Listing Comparison Banner:</b> Instant comparison between your listed buyout (<code>95.0 Ex</code>) and market median (<code>195.8 Ex</code>).</sub>
</div>

#### 5. Live Market Explorer & Resizable Layout
- **PoE 2 Economy Browser**: Search and filter across Currency, Runes, Soul Cores, Fragments, Unique Weapons/Armour/Jewellery, and more with 7-day trend metrics and volume/listing counts.
- **Customizable & Persistent Layout**: Drag-resize table columns, split panes, and the dashboard window; sizes are saved automatically and can be restored anytime via **Düzeni Sıfırla** (Reset Layout).

<div align="center">
  <img src="docs/images/dashboard_market.png" alt="PoE 2 Market Explorer Tab" width="820"/>
  <br/>
  <sub><b>Market Explorer:</b> Live Exalted/Divine/Chaos exchange rates and searchable <code>poe.ninja</code> PoE 2 categories.</sub>
</div>

#### 6. Craft Advisor (`Craft Önerisi`) — Step-by-Step Currency & Abyss Planner
- **One-Click Gear Analysis**: Paste any weapon, armour, shield, ring, amulet, jewel, or Waystone (`Ctrl + C`) directly into **Craft Önerisi** (or click **Craft Önerisi** inside the `Ctrl + D` overlay / **Yükseltme Bul**) to inspect open Prefix/Suffix affix slots, missing Quality (`%20`), empty Rune sockets, and **unrevealed Desecrated Modifiers** (`Well of Souls`).
- **Live Exalted Costs & Risk Filter**: Orders safe foundational steps (`Well of Souls`, `Blacksmith's Whetstone` / `Armourer's Scrap`, `Artificer's Orb`, best-value Runes, `Exalted Orb`, `Abyssal Bones`) ahead of risky/endgame options (`Perfect Essence`, `Chaos Orb`, `Omen of Abyssal Echoes`, `Omen of Light`, `Omen of Whittling`, `Vaal Orb`) with live `poe.ninja` prices and automatic leveling cost warnings.

<div align="center">
  <img src="docs/images/dashboard_craft.png" alt="Craft Advisor Tab Preview" width="820"/>
  <br/>
  <sub><b>Craft Advisor:</b> Prefix/Suffix slot count, Quality/Socket deficit, Well of Souls detection, safe total cost, and live currency/omen recommendations.</sub>
</div>

#### 7. Alt+Tab-Free In-Game Dashboard Overlay (`F9` / `Esc`) & Floating Mini Bar
- **In-Game Dashboard Overlay (`Oyun Üstü: AÇIK`)**: While playing PoE 2 (**Windowed Fullscreen** or **Windowed**), press **`F9`** to toggle the full Dashboard (`Dükkanım`, `Yükseltme Bul`, `Craft Önerisi`, `Piyasa Gezgini`) directly over the game as an Always-on-Top window with configurable opacity; press **`Esc`** or click **`Oyuna Dön (Esc)`** to hide the panel and immediately return focus to Path of Exile 2.
- **Draggable Floating Mini Bar**: Automatically appears near the top of the screen whenever PoE 2 is focused and hides when you switch to a browser or desktop app; open any tab with one click, drag to reposition, or collapse with **`« / »`**.

<div align="center">
  <img src="docs/images/ingame_dock.png" alt="Floating In-Game Mini Bar Preview" width="520"/>
  <br/>
  <sub><b>Floating In-Game Mini Bar:</b> Auto-appears over PoE 2 — instant 1-click access to <code>Piyasa</code>, <code>Dükkanım</code>, <code>Yükseltme</code>, <code>Craft</code>, and <code>F9</code> panel toggle.</sub>
</div>

---

### 🚀 Quick Start (Windows 10 / 11)

> [!IMPORTANT]
> Set Path of Exile 2 Display Mode to **Windowed Fullscreen** or **Windowed**. Standard exclusive Fullscreen blocks desktop overlay windows from rendering on top of the game.

#### Option 1: Standalone Single-File `.exe` (Recommended)
1. Download **`PoE2-Exalt-Overlay.exe`** from the [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) page.
2. Run `PoE2-Exalt-Overlay.exe` — the Dashboard and system tray icon launch automatically (no Python installation required).
3. Hover over any item in PoE 2 and press **`Ctrl + D`**, or press **`F9`** anytime to bring up the full Dashboard over the game.

#### Option 2: Run from Source / Build `.exe` Locally
- **Requirements**: Windows 10/11 and [Python 3.11 or 3.12+](https://www.python.org/downloads/) (*check "Add Python to PATH"*).
- **One-Click Launch**: Double-click `setup_and_run.bat` to automatically create `.venv`, install `PySide6` & `httpx`, and start the app.
- **Build Portable `.exe`**: Double-click `build_exe.bat` to bundle `dist\PoE2-Exalt-Overlay.exe` via PyInstaller.

---

### ⌨️ Hotkeys

| Hotkey | Action |
| :--- | :--- |
| **`Ctrl + D`** | Copies the hovered item inside PoE 2 and opens the price-check overlay. (Falls back to current clipboard text when PoE 2 is unfocused.) |
| **`Ctrl + Alt + D`** | Opens the official `pathofexile.com/trade2` search directly in your browser with the generated filters. |
| **`Ctrl + Shift + D`** | Opens the overlay in **Quick Search** mode to look up any Rune, Unique, or Currency without leaving the game. |
| **`F9`** | Toggles the full Dashboard (`Dükkanım`, `Yükseltme Bul`, `Craft Önerisi`, `Piyasa Gezgini`) directly over PoE 2 without Alt+Tab. |
| **`Esc`** | Closes the price-check overlay or hides the In-Game Overlay Dashboard and returns focus to PoE 2. |

---

### 🛡️ GGG Terms of Service & Optional `POESESSID`

- **Compliant by Design**: Sends at most one standard copy shortcut (`Ctrl+Alt+C`, with `Ctrl+C` fallback) per user hotkey press. Does **not** read game memory, modify game files, automate clicks, or send macros.
- **Smart Rate-Limit Protection**: Inspects GGG `X-Rate-Limit-Ip` response headers, keeps a safety margin on every window, surfaces exact Trade2 HTTP error details, and informs you cleanly if a cooldown is needed.
- **Optional `POESESSID`**: Works out of the box without any session cookie. Only if Cloudflare/GGG restricts anonymous `/api/trade2` calls (`HTTP 403`) on your IP, you can either click **"Trade Sitesinde Aç ↗"** or paste your browser `POESESSID` locally in the Settings tab (`Ayarlar`) — stored only on your disk, never logged or shared.

### 🧪 Developer Tests

```bash
pytest -v
```

*(On Linux/headless environments, run `QT_QPA_PLATFORM=offscreen pytest -v`.)*

[⬆ Back to Top](#poe2-exalt-overlay)

---

<a id="turkce"></a>

## 🇹🇷 Türkçe Dokümantasyon

> 💡 Türkçe tam sayfa görünümü için [README.tr.md](README.tr.md) dosyasını da açabilirsiniz.

> [!NOTE]
> **Çoklu Dil Desteği (`v1.6.0+`) & Otomatik `poe2db.tw` Yedek Kaynağı (`v1.6.1+`):** Uygulamanın tüm arayüzü, analiz motorları ve bildirimleri **Türkçe (varsayılan)**, **English** ve **简体中文 (Basitleştirilmiş Çince)** dillerini destekler; **Ayarlar → `Dil / Language / 语言`** menüsünden oyunu kapatmadan anlık değiştirebilirsiniz. Ayrıca **`poe.ninja`** erişilemez veya ağ tarafından engelli olduğunda uygulama otomatik olarak **`poe2db.tw`** ekonomi tablolarına (`Currency`, `Runes`, `Soul Cores`, `Fragments`, `Essences`, `Omens`, `Abyss`) geçer; böylece Piyasa Gezgini, Currency kurları, Craft Önerisi canlı maliyetleri ve `Ctrl+D` ekonomi sorguları kesintisiz çalışır.

**PoE2 Exalt Overlay**, **Path of Exile 2** oyuncuları için geliştirilmiş; silah, zırh, takı, **Rune**, **Soul Core**, Currency, Fragment, Omen, Essence, Unique ve **Waystone** eşyalarının değerini doğrudan oyun üzerinde **Exalted Orb** (Divine ve Chaos çapraz kurlarıyla birlikte) cinsinden sorgulayan açık kaynaklı bir masaüstü overlay ve piyasa aracıdır.

### ✨ Öne Çıkan Özellikler

#### 1. Oyun İçi Anlık Fiyat Sorgulama Overlay'i (`Ctrl + D`)
- **Hibrit Fiyatlandırma Motoru**: Rune, Soul Core, Currency, Fragment, Essence, Omen ve Unique eşyaları **`poe.ninja`** PoE 2 Economy API (erişilemezse Currency/Exchange kategorileri için otomatik **`poe2db.tw`** yedeği) üzerinden anlık çeker; Rare/Magic ekipman, beceri taşları (Gem) ve Waystone'ları ise resmi **`/api/trade2`** ilanları üzerinden canlı Exalted fiyatlarıyla sorgular.
- **Detaylı Eşya & DPS Analizi**: **Q20 projeksiyonlu DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, savunma değerleri (`Armour`, `Evasion`, `Energy Shield`, `Spirit`), Rune soketleri ve mod tier bilgilerini (`P T2`, `S T1`) otomatik çıkarır.
- **`Grants Skill: Parry` ve Özel Modlar**: Silah/kalkan üzerindeki **`Grants Skill: Parry`** ve **210+ PoE 2 `skill.*` yeteneğini** (`SKILL` rozeti) ile `{ Fractured Prefix Modifier ... }` gibi çok kelimeli başlıkları eksiksiz tanır.
- **Waystone (`Tier 1–16`) & Magic Eşya Desteği**: `Waystone (Tier 1) of Drought` gibi Magic ekli haritalarda `Monster Level`, `Revives Available`, `Pack Size` ve `Waystone Drop Chance` değerlerini **Harita Özeti** çubuğunda gösterir; Trade2 `map.waystone` kategorisi ve `map_filters` (`TIER` / `MAP` rozetleri + `T{n}` tam tier seçici) ile **HTTP 400** hatası olmadan arama yapar.

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/overlay_rare.png" alt="Rare Yay Fiyat Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Nadir Eşya Overlay'i:</b> Q20 DPS özeti, mod tier'ları (<code>P T1</code>/<code>P T2</code>) ve canlı Trade2 Exalted ilan tablosu.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/overlay_waystone.png" alt="Magic Waystone Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Magic Waystone Overlay'i:</b> Harita Özeti çubuğu, tam <code>T1</code> tier seçimi (<code>map_filters</code>) ve gizlenen ekipman yükseltme butonu.</sub>
    </td>
  </tr>
</table>
</div>

#### 2. Anlık Ekonomi Fiyatları & Stack Hesaplayıcı
- **Tek Tuşla Ekonomi Özeti**: Rune, Soul Core, Currency, Fragment, Essence veya Unique üzerinde `Ctrl + D` yaptığınızda birim Exalted fiyatını, yığın toplamını (`5x Toplam = 31.7 Ex`), Divine/Chaos karşılığını ve 7 günlük trend grafiğini gösterir.
- **Tanımsız (Unidentified) Unique'ler**: Aynı taban eşyaya sahip olası tüm Unique'leri ve Exalted fiyat aralıklarını tablo halinde listeler.

<div align="center">
  <img src="docs/images/overlay_rune.png" alt="Adept Rune Stack Overlay Önizlemesi" width="480"/>
  <br/>
  <sub><b>Ekonomi Overlay'i:</b> Canlı <code>poe.ninja</code> Exalted fiyatı, stack toplamı, 7 günlük trend ve tek tıkla <code>~b/o</code> notu kopyalama.</sub>
</div>

#### 3. Yükseltme Bul — Bütçeye ve Seviyeye Göre Ekipman Geliştirme
- **Slot Bazlı Ekipman Profili**: Oyun içinde kullandığınız silah, kalkan, zırh, kask, eldiven, bot veya takı üzerinde `Ctrl + C` yapıp **Panodan Ekle** butonuna basarak (ya da overlay içindeki **Daha İyisini Bul** butonuyla) profilinize kaydedin.
- **Bütçe, Seviye & Eşya/Silah Adı Filtresi**: Maksimum bütçenizi (`Exalted Eşdeğer`, `Sadece Exalted`, `Divine` veya `Chaos`), karakterinizin **Maks. Lv** sınırını, minimum gelişim yüzdesini (`+10%`, `+20%`, `+35%`), **Eşya / Silah Adı** kutusunu (`Flourished Longsword`, `Balanced Longsword`, Unique veya kısmi `Longsword` aramaları için PoE 2 1.0 otomatik tamamlama) ve seviyeli beceri modlarını seçin.
- **Artı / Eksi Kıyaslama Tablosu**: Trade2'deki adayları `+58% Büyük Yükseltme` gibi skorlarla sıralar; DPS, savunma, Maks. Can ve Elemental Direnç değişimlerini satır satır kıyaslayıp tek tıkla satıcı sayfasını açar.

<div align="center">
  <img src="docs/images/dashboard_upgrade.png" alt="Yükseltme Bul Sekmesi Önizlemesi" width="820"/>
  <br/>
  <sub><b>Yükseltme Bul Paneli:</b> Bütçe ve seviye sınırı belirleyin, <code>Grants Skill: Parry</code> gibi becerileri koruyun ve adayları artı/eksileriyle kıyaslayın.</sub>
</div>

#### 4. Dükkanım (Merchant Shop) Satış Takibi & Kendi Fiyatını Kıyaslama
- **Oyun İçi Anlık İlan Kıyaslama (`Ctrl + D`)**: Merchant Shop veya Public Stash sekmenizde satışa koyduğunuz eşyanın üzerinde `Ctrl + D` yaptığınızda `Note: ~price / ~b/o` fiyatınızı okur; piyasa medyanına göre **Çok Düşük / Düşük / İdeal / Biraz Pahalı / Çok Pahalı** şeridini önerilen Exalted fiyatıyla gösterir.
- **Toplu Dükkan Denetimi**: Hesap adınızı (`OyuncuAdi#1234`) girerek tüm aktif ilanlarınızı sekme bazında tarayabilir; 48 saati aşan bayat ilanları ve çok hızlı satıldığı için *"ucuza koymuş olabileceğiniz"* eşyaları görebilirsiniz.

<div align="center">
  <img src="docs/images/dashboard_shop.png" alt="Dükkanım Satış Takibi Sekmesi" width="820"/>
  <br/>
  <sub><b>Dükkanım Kontrol Paneli:</b> Tüm satış sekmelerinizi tarayın, pahalı/ucuz/bayat ilanları ve son satış hızı uyarılarını inceleyin.</sub>
  <br/><br/>
  <img src="docs/images/overlay_shop_compare.png" alt="Kendi İlan Fiyatını Piyasa ile Kıyaslama" width="400"/>
  <br/>
  <sub><b>Anlık Fiyat Kıyaslama Şeridi:</b> Kendi ilan fiyatınız (<code>95.0 Ex</code>) ile piyasa medyanı (<code>195.8 Ex</code>) arasındaki fark anında vurgulanır.</sub>
</div>

#### 5. Piyasa Gezgini & Kişiselleştirilebilir Arayüz
- **Canlı Piyasa Gezgini**: Currency, Rune, Soul Core, Fragment ve Unique kategorilerinde arama yapın; Exalted/Divine/Chaos değerlerini ve 7 günlük değişimleri tek tabloda takip edin.
- **Sürükle-Bırak Kolonlar & Düzeni Sıfırla**: Tüm tablo sütunları, panel bölücüleri (*splitter*) ve pencere boyutları sürükleyerek özelleştirilebilir, otomatik hatırlanır ve üstteki **Düzeni Sıfırla** butonuyla tek tıkla sıfırlanır.

<div align="center">
  <img src="docs/images/dashboard_market.png" alt="Piyasa Gezgini Sekmesi Önizlemesi" width="820"/>
  <br/>
  <sub><b>Piyasa Gezgini:</b> Canlı Divine/Chaos/Exalted kurları ve filtrelenebilir <code>poe.ninja</code> PoE 2 piyasa listesi.</sub>
</div>

#### 6. Craft Önerisi — Adım Adım Currency, Abyss & Omen Rehberi
- **Otomatik Slot & Mod Analizi**: Oyun içinde `Ctrl + C` ile kopyaladığınız (veya `Ctrl + D` overlay / **Yükseltme Bul** üzerinden gönderdiğiniz) silah, zırh, takı veya Waystone'un açık Prefix/Suffix mod yuvalarını, eksik Quality (`%20`), boş Rune soketi ve **açılmamış Desecrated Mod** (`Well of Souls`) durumunu analiz eder (`Sanctified` / `Corrupted` kilitlerini tanır).
- **Canlı Exalted Maliyeti & Risk Filtresi**: Önce ücretsiz/güvenli adımları (`Well of Souls`, `Whetstone` / `Scrap`, `Artificer's Orb`, en fiyat/performans Rünler, `Exalted Orb`, `Abyssal Bone`), ardından riskli veya pahalı endgame seçeneklerini (`Perfect Essence`, `Chaos Orb`, `Omen of Abyssal Echoes`, `Omen of Light`, `Vaal Orb`) canlı `poe.ninja` fiyatlarıyla sıralar ve seviye atlama (leveling) eşyalarında gereksiz masrafa karşı uyarır.

<div align="center">
  <img src="docs/images/dashboard_craft.png" alt="Craft Önerisi Sekmesi Önizlemesi" width="820"/>
  <br/>
  <sub><b>Craft Önerisi Paneli:</b> Açık Prefix/Suffix sayısı, Quality/Soket eksiği, Well of Souls algılama, güvenli temel maliyet ve canlı currency önerileri.</sub>
</div>

#### 7. Alt+Tab'sız Oyun Üstü Panel (`F9` / `Esc`) & Yüzer Hızlı Çubuk
- **Oyun Üstü Kontrol Paneli (`Oyun Üstü: AÇIK`)**: PoE 2 (**Windowed Fullscreen** / **Windowed**) içindeyken **`F9`** tuşuna basarak tam Kontrol Panelini (`Dükkanım`, `Yükseltme Bul`, `Craft Önerisi`, `Piyasa Gezgini`) Always-on-Top ve ayarlanabilir şeffaflıkla oyunun üzerine açabilirsiniz; **`Esc`** veya **`Oyuna Dön (Esc)`** butonu paneli gizleyip odağı doğrudan oyuna geri verir.
- **Sürüklenebilir Oyun İçi Hızlı Çubuk (Mini Bar)**: PoE 2 ön plandayken ekranın üstünde otomatik görünür, tarayıcıya veya masaüstüne geçtiğinizde gizlenir; tek tıkla istediğiniz sekmeyi açabilir, tutup taşıyabilir veya **`« / »`** ile daraltabilirsiniz.

<div align="center">
  <img src="docs/images/ingame_dock.png" alt="Oyun İçi Yüzer Hızlı Çubuk Önizlemesi" width="520"/>
  <br/>
  <sub><b>Oyun İçi Hızlı Çubuk:</b> PoE 2 üzerindeyken otomatik belirir — tek tıkla <code>Piyasa</code>, <code>Dükkanım</code>, <code>Yükseltme</code>, <code>Craft</code> ve <code>F9</code> geçişi.</sub>
</div>

---

### 🚀 Windows Kurulum ve Hızlı Başlangıç

> [!IMPORTANT]
> Path of Exile 2 görüntü ayarını **Windowed Fullscreen (Kenarlıksız Tam Ekran)** veya **Windowed** yapın. Normal Fullscreen modunda hiçbir overlay penceresi oyunun üstünde görünmez.

#### Seçenek 1: Tek Dosya `.exe` İle Çalıştırma (Önerilen)
1. [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) sayfasından güncel **`PoE2-Exalt-Overlay.exe`** dosyasını indirin.
2. Dosyaya çift tıklayın; Kontrol Paneli ve sistem tepsisi (tray) simgesi Python kurulumu gerektirmeden açılır.
3. Oyun içinde bir eşyanın üzerine gelip **`Ctrl + D`** tuşlarına veya tüm sekmeleri oyun üstünde açmak için **`F9`** tuşuna basın.

#### Seçenek 2: Kaynak Koddan Çalıştırma veya Yerel `.exe` Üretme
- **Gereksinimler**: Windows 10/11 ve [Python 3.11 veya 3.12+](https://www.python.org/downloads/) (*"Add Python to PATH"* işaretli olmalı).
- **Tek Tıkla Başlat**: `setup_and_run.bat` dosyasına çift tıklayın; `.venv` ortamını kurar ve uygulamayı başlatır.
- **Taşınabilir `.exe` Üret**: `build_exe.bat` dosyasına çift tıklayarak `dist\PoE2-Exalt-Overlay.exe` çıktısını alabilirsiniz.

---

### ⌨️ Kısayollar

| Kısayol | İşlev |
| :--- | :--- |
| **`Ctrl + D`** | Oyun içinde farenin altındaki eşyayı kopyalar ve fiyat overlay'ini açar. (Oyun odakta değilse panodaki son metni sorgular.) |
| **`Ctrl + Alt + D`** | Oluşturulan filtrelerle resmi `pathofexile.com/trade2` aramasını doğrudan tarayıcıda açar. |
| **`Ctrl + Shift + D`** | Oyundan çıkmadan Rune, Unique veya Currency aramak için **Hızlı Ara** modunda overlay'i açar. |
| **`F9`** | Alt+Tab yapmadan tam Kontrol Panelini (`Dükkanım`, `Yükseltme Bul`, `Craft Önerisi`, `Piyasa Gezgini`) oyun üzerinde açar / gizler. |
| **`Esc`** | Açık fiyat overlay'ini veya Oyun Üstü Modundaki Kontrol Panelini kapatır ve odağı PoE 2'ye geri verir. |

---

### 🛡️ GGG Kuralları (ToS) ve Opsiyonel `POESESSID`

- **Tam ToS Uyumu**: Her kısayol basışında yalnızca tek bir kopyalama eylemi (`Ctrl+Alt+C`, gerekirse `Ctrl+C`) gönderilir. Oyun belleği okunmaz, istemci dosyalarına dokunulmaz, otomatik tıklama veya makro yapılmaz.
- **Akıllı Hız Limiti (Rate Limit) Koruması**: GGG `X-Rate-Limit-Ip` başlıklarını okur, güvenlik payı bırakır ve Trade2 HTTP hatalarının sunucu nedenini anlaşılır şekilde gösterir.
- **Opsiyonel `POESESSID`**: Varsayılan olarak çerez gerekmeden çalışır. Eğer GGG/Cloudflare IP adresinizde canlı `/api/trade2` isteklerini (`HTTP 403`) engellerse **"Trade Sitesinde Aç ↗"** butonunu kullanabilir veya **Ayarlar** sekmesinden kendi `POESESSID` çerezinizi yerel olarak ekleyebilirsiniz (yalnızca kendi diskinizde saklanır, asla paylaşılmaz).

### 🧪 Geliştirici Testleri

```bash
pytest -v
```

*(Linux/headless ortamda arayüz testleri için `QT_QPA_PLATFORM=offscreen pytest -v` kullanın.)*

[⬆ Başa Dön](#poe2-exalt-overlay)

---

<a id="chinese"></a>

## 🇨🇳 简体中文文档

> 💡 如需独立完整中文页面，请访问 [README.zh-CN.md](README.zh-CN.md)。

> [!NOTE]
> **多语言界面支持 (`v1.6.0+`) 与 `poe2db.tw` 自动备用数据源 (`v1.6.1+`)：** 整个桌面端界面（主控面板、Ctrl+D 悬浮窗、游戏内悬浮快捷条、系统托盘菜单以及商店/提升/制作引擎）原生支持 **简体中文**、**English** 与 **Türkçe（土耳其语，默认）**，可随时在 **设置 → `Dil / Language / 语言`** 中实时切换。当 **`poe.ninja`** 无法访问或被网络拦截时，应用会自动切换至 **`poe2db.tw`** 经济行情页作为备用数据源，确保崇高石/神圣石/混沌石汇率、通货/符文/精华/预兆/深渊骨头查价、制作建议实时成本与市集浏览正常运行。

### ✨ 核心功能

#### 1. 游戏内实时查价悬浮窗 (`Ctrl + D`)
- **混合精准估价引擎**：符文 (Rune)、灵魂核心 (Soul Core)、通货 (Currency)、碎片 (Fragment)、精华 (Essence)、预兆 (Omen) 与暗金装备通过 **`poe.ninja`** PoE 2 经济接口实时获取崇高石均价（`poe.ninja` 不可用时通货及市集分类自动回退至 **`poe2db.tw`**）；稀有/魔法装备、技能宝石及 **引路石 (Waystone)** 直接请求官方 **`/api/trade2`** 实时挂单价格（同步显示神圣石与混沌石换算）。
- **深度装备与 DPS 解析**：自动计算 **20% 品质投影 DPS** (`Total DPS`、`Q20`、`pDPS`、`eDPS`)、暴击率/攻速、护甲/闪避/能量护盾/精魂 (Spirit)、符文插槽以及精确词缀阶级 (`P T2`、`S T1`)。
- **`Grants Skill` 与特殊词缀识别**：完整支持 `Grants Skill: Parry` 等 **210+ 种 PoE 2 `skill.*` 技能**（`SKILL` 标签）、破裂词缀 (`Fractured`) 及降低类词缀反向匹配。
- **引路石 (`Waystone T1–16`) 与魔法物品支持**：自动解析 `Monster Level`、`Revives Available`、`Pack Size`、`Waystone Drop Chance` 并展示在 **地图摘要栏 (`Harita Özeti`)** 中；查询 Trade2 时自动归类至 `map.waystone` 与整数 `map_filters`（`TIER` / `MAP` 标签与 `T{n}` 精确阶级选择），彻底解决如 `Waystone (Tier 1) of Drought` 触发 HTTP 400 的问题。

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/overlay_rare.png" alt="稀有弓查价悬浮窗预览" width="400"/>
      <br/>
      <sub><b>稀有装备悬浮窗：</b>展示 Q20 DPS 汇总、词缀阶级 (<code>P T1</code>/<code>P T2</code>) 与 Trade2 实时崇高石挂单列表。</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/overlay_waystone.png" alt="魔法引路石查价悬浮窗预览" width="400"/>
      <br/>
      <sub><b>魔法引路石悬浮窗：</b>顶部地图摘要栏、精确 <code>T1</code> 阶级过滤 (<code>map_filters</code>) 与可选 <code>MAP</code> 加成词缀。</sub>
    </td>
  </tr>
</table>
</div>

#### 2. 通货/暗金实时行情与堆叠计算
- **一键市集报价**：鼠标悬停在符文、灵魂核心、通货、碎片或暗金物品上按下 `Ctrl + D`，立即显示单价、堆叠总价 (`5x Toplam = 31.7 Ex`)、7 天价格走势图以及快捷复制一口价备注 (`~b/o`)。
- **未鉴定暗金范围查询**：自动列出同基底所有可能开出的暗金装备及对应崇高石价格区间。

<div align="center">
  <img src="docs/images/overlay_rune.png" alt="符文堆叠行情悬浮窗" width="480"/>
  <br/>
  <sub><b>通货行情悬浮窗：</b>实时 <code>poe.ninja</code> 崇高石价格、堆叠总价、7 天趋势曲线与一键复制定价备注。</sub>
</div>

#### 3. 装备提升搜索 (`Yükseltme Bul`)
- **分部位保存当前装备**：在游戏中对着身上的武器、副手、胸甲、头盔、手套、鞋子、戒指或护身符按 `Ctrl + C` 粘贴导入（或在悬浮窗点击 **Daha İyisini Bul**）。
- **按预算、等级与武器/物品名称筛选**：自由设定 **最大预算**（崇高石等价 / 仅崇高石 / 神圣石 / 混沌石）、**最高角色等级限制**、**最小提升幅度**（`+10%` / `+20%` / `+35%`），并可通过 **物品 / 武器名称 (`Eşya / Silah Adı`)** 自动补全直接检索 `Flourished Longsword`、`Balanced Longsword`、暗金名称或模糊关键字（如 `Longsword`）以及带等级的赋予技能词缀。
- **优缺点直观对比表**：自动按性价比排序候选装备（如 `+58% 大幅提升`），逐行对比 DPS、防御属性、最大生命和元素抗性增减，支持一键跳转 Trade2 卖家页面。

<div align="center">
  <img src="docs/images/dashboard_upgrade.png" alt="装备提升搜索面板" width="820"/>
  <br/>
  <sub><b>装备提升搜索面板：</b>限制预算与等级上限、保留核心赋予技能，并清晰查看每项属性的增减对比。</sub>
</div>

#### 4. 商店定价监控与自助比价 (`Dükkanım`)
- **游戏内自查定价 (`Ctrl + D`)**：对准你自己市集摊位或公开仓库页中已标价 (`Note: ~price / ~b/o`) 的物品按 `Ctrl + D`，立即与市场中位价对比并给出直观评级提示（**严重偏低 / 偏低 / 合理 / 略贵 / 偏高**）。
- **全店摊位批量巡检**：输入你的 PoE 账号名（如 `Player#1234`），一键拉取所有售卖页签的在售物品，自动对比市价（Trade2 查询时自动排除你自己），标记超过 48 小时的滞销挂单，并在物品极快售出时提醒是否标价过低。

<div align="center">
  <img src="docs/images/dashboard_shop.png" alt="商店定价监控面板" width="820"/>
  <br/>
  <sub><b>商店定价监控面板：</b>批量审计所有货架页签，一眼定位低价漏卖、高价滞销与快速成交物品。</sub>
  <br/><br/>
  <img src="docs/images/overlay_shop_compare.png" alt="个人标价与市场中位价对比横幅" width="400"/>
  <br/>
  <sub><b>自查比价横幅：</b>直接将你的当前标价 (<code>95.0 Ex</code>) 与市场中位价 (<code>195.8 Ex</code>) 进行对比并给出建议标价。</sub>
</div>

#### 5. 实时市集浏览器与可自定义布局
- **PoE 2 全品类行情浏览**：快速检索通货、符文、灵魂核心、碎片、暗金武器/护甲/饰品等所有 `poe.ninja` 分类，查看 7 日涨跌幅与交易量。
- **自由调整界面布局**：所有表格列宽、分栏分隔条 (Splitter) 及窗口大小均可拖拽调节并自动保存，点击顶部 **Düzeni Sıfırla** 可随时一键恢复默认布局。

<div align="center">
  <img src="docs/images/dashboard_market.png" alt="PoE 2 市集浏览器界面" width="820"/>
  <br/>
  <sub><b>市集浏览器：</b>实时崇高石/神圣石/混沌石汇率与可检索的 <code>poe.ninja</code> 全品类行情表。</sub>
</div>

#### 6. 制作建议 (`Craft Önerisi`) — 分步通货、深渊与预兆规划
- **一键分析装备潜力**：通过游戏内 `Ctrl + C` 粘贴（或直接点击 `Ctrl + D` 悬浮窗 / **Yükseltme Bul** 中的 **Craft Önerisi** 按钮），自动识别当前装备剩余前后缀空位、缺失品质（`%20`）、空余符文插槽以及**未揭示的亵渎词缀**（`Well of Souls`）与锁定状态（`Sanctified` / `Corrupted`）。
- **实时崇高石成本与风险过滤**：自动将零成本与安全步骤（`Well of Souls` 揭示、磨刀石/护甲片、工匠石、高性价比符文、崇高石、深渊骨头）排在前面，同时结合 `poe.ninja` 实时报价列出高成本/高风险选项（`Perfect Essence`、`Chaos Orb`、`Omen of Abyssal Echoes`、`Omen of Light`、`Vaal Orb`）并对练级过渡装备发出防浪费提示。

<div align="center">
  <img src="docs/images/dashboard_craft.png" alt="制作建议界面预览" width="820"/>
  <br/>
  <sub><b>制作建议面板：</b>前后缀空位统计、品质与插槽缺口、灵魂之井检测、安全基础成本及实时通货/预兆推荐表。</sub>
</div>

#### 7. 免 Alt+Tab 游戏内覆盖控制面板 (`F9` / `Esc`) 与悬浮快捷工具条
- **游戏内覆盖模式 (`Oyun Üstü: AÇIK`)**：在《流放之路 2》（**无边框窗口** / **窗口模式**）中按下 **`F9`** 即可直接在游戏画面上方置顶弹出完整主控面板（我的商店、装备提升、制作建议、市集浏览器），支持在设置页调节透明度；按 **`Esc`** 或点击 **`Oyuna Dön (Esc)`** 可隐藏面板并将焦点立即交还游戏窗口。
- **可拖动悬浮快捷条 (Floating Mini Bar)**：当《流放之路 2》处于前台时自动浮现在屏幕上方，切到浏览器或其他桌面软件时自动隐藏；可单手点击直达各个功能页，支持拖动定位以及 **`« / »`** 折叠收起。

<div align="center">
  <img src="docs/images/ingame_dock.png" alt="游戏内悬浮快捷条预览" width="520"/>
  <br/>
  <sub><b>游戏内悬浮快捷条：</b>仅在 PoE 2 处于前台时自动显示 — 一键呼出 <code>Piyasa</code>、<code>Dükkanım</code>、<code>Yükseltme</code>、<code>Craft</code> 与 <code>F9</code> 面板开关。</sub>
</div>

---

### 🚀 快速开始 (Windows 10 / 11)

> [!IMPORTANT]
> 请务必将《流放之路 2》的显示模式设置为 **无边框窗口模式 (Windowed Fullscreen)** 或 **窗口模式 (Windowed)**。独占全屏模式下任何桌面悬浮窗都无法显示在游戏画面之上。

#### 方案 1：直接运行单文件 `.exe`（推荐）
1. 前往 [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) 下载最新的 **`PoE2-Exalt-Overlay.exe`**。
2. 双击运行即可启动主控面板与系统托盘图标（无需安装 Python 环境）。
3. 在游戏中将鼠标悬停在任意物品上按 **`Ctrl + D`** 查价，或按 **`F9`** 在游戏上方随时开关完整控制面板。

#### 方案 2：从源码运行或本地打包 `.exe`
- **环境要求**：Windows 10/11 与 [Python 3.11 或 3.12+](https://www.python.org/downloads/)（安装时勾选 *"Add Python to PATH"*）。
- **一键启动**：双击 `setup_and_run.bat`，脚本会自动创建 `.venv`、安装 `PySide6` 与 `httpx` 并启动程序。
- **本地打包单文件 `.exe`**：双击 `build_exe.bat` 即可通过 PyInstaller 生成 `dist\PoE2-Exalt-Overlay.exe`。

---

### ⌨️ 快捷键说明

| 快捷键 | 功能说明 |
| :--- | :--- |
| **`Ctrl + D`** | 在游戏内复制鼠标悬停物品文本并弹出查价悬浮窗（若游戏未处于前台，则直接查询剪贴板文本）。 |
| **`Ctrl + Alt + D`** | 根据当前勾选的词缀条件，直接在浏览器打开官方 `pathofexile.com/trade2` 搜索页面。 |
| **`Ctrl + Shift + D`** | 打开**快速搜索**模式悬浮窗，无需切出游戏即可查询符文、暗金或通货价格。 |
| **`F9`** | 免切出游戏直接置顶展开或隐藏完整主控面板（商店监控、装备提升、制作建议、市集浏览器）。 |
| **`Esc`** | 关闭当前查价悬浮窗或隐藏游戏内覆盖主控面板，并将焦点返回给 PoE 2 窗口。 |

---

### 🛡️ GGG 服务条款合规与可选 `POESESSID`

- **严格遵守 GGG 开发者规范**：每次按下快捷键仅发送一次标准复制按键（`Ctrl+Alt+C`，必要时回退为 `Ctrl+C`）。绝不读取游戏内存、绝不修改客户端文件、不包含任何自动点击或宏操作。
- **智能限流保护**：实时读取官方 API 返回的 `X-Rate-Limit-Ip` 限流头并预留安全余量，同时在发生 HTTP 错误时直接展示官方详细报错原因。
- **可选 `POESESSID`**：默认无需任何登录 Cookie 即可使用。仅当 Cloudflare/GGG 对你的 IP 限制匿名 `/api/trade2` 请求（返回 `HTTP 403`）时，才可在设置页面（`Ayarlar`）本地填入浏览器 Cookie 或点击页面按钮直接跳转到官方 Trade2 网页搜索（Cookie 仅保存在本地配置文件中，绝不上传或写入日志）。

### 🧪 开发者测试

```bash
pytest -v
```

*（在 Linux 或无图形界面环境下运行测试请使用 `QT_QPA_PLATFORM=offscreen pytest -v`。）*

[⬆ 返回顶部](#poe2-exalt-overlay)

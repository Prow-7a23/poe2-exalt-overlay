<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_idle.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_active.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_idle.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay (Türkçe)

**Path of Exile 2 (PoE 2) Exalted Orb Odaklı Oyun İçi Fiyat Sorgulama Overlay'i, Waystone & Trade2 Arama, Yükseltme Bulucu, Craft Rehberi ve Dükkan Takip Aracı**

[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)

### ⬇️ [Windows Kurulum Sihirbazı İndir (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [Taşınabilir ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [Sürümler](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

**PoE2 Exalt Overlay**, **Path of Exile 2** için geliştirilmiş; silah, zırh, takı, **Rune**, **Soul Core**, Currency, Fragment, Omen, Essence, Unique ve **Waystone** eşyalarının değerini doğrudan oyun üzerinde **Exalted Orb** (Divine ve Chaos çapraz kurlarıyla birlikte) cinsinden sorgulayan açık kaynaklı bir masaüstü overlay ve piyasa aracıdır.

> [!NOTE]
> **Çoklu Dil (`v1.6.0+`), `poe2db.tw` Yedek (`v1.6.1+`) & Eşya Önizleme + Tek Tık Hideout (`v1.7.0+`):** Tüm arayüz ve motorlar **Türkçe (varsayılan)**, **English** ve **简体中文** destekler; **Ayarlar → `Dil / Language / 语言`** üzerinden canlı değişir. Bulunan ilanların üzerine geldiğinizde odağı oyundan çalmayan PoE 2 tarzı **Eşya Önizleme Penceresi** (`P#`/`S#` tier'ları, renkli statlar, soketler & Gold ücret) açılır; satırdaki **`Trade ↗`** veya **`Hideout` / `Fısıltı`** butonlarıyla tek tıkla siteye gidebilir ya da doğrudan satıcının Hideout'una geçebilirsiniz. **`poe.ninja`** engellendiğinde ekonomi verileri otomatik olarak **`poe2db.tw`**'den çekilir.

---

## ✨ Öne Çıkan Özellikler

### 1. Oyun İçi Anlık Fiyat Sorgulama Overlay'i (`Ctrl + D`)
- **Hibrit Fiyatlandırma Motoru**: Rune, Soul Core, Currency, Fragment, Essence, Omen ve Unique eşyaları **`poe.ninja`** PoE 2 Economy API (erişilemezse Currency/Exchange kategorileri için otomatik **`poe2db.tw`** yedeği) üzerinden anlık çeker; Rare/Magic ekipman, beceri taşları (Gem) ve Waystone'ları ise resmi **`/api/trade2`** ilanları üzerinden canlı Exalted fiyatlarıyla sorgular.
- **Detaylı Eşya & DPS Analizi**: **Q20 projeksiyonlu DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, savunma değerleri (`Armour`, `Evasion`, `Energy Shield`, `Spirit`), Rune soketleri ve mod tier bilgilerini (`P T2`, `S T1`) otomatik çıkarır.
- **`Grants Skill: Parry` ve Özel Modlar**: Silah/kalkan üzerindeki **`Grants Skill: Parry`** ve **210+ PoE 2 `skill.*` yeteneğini** (`SKILL` rozeti) ile `{ Fractured Prefix Modifier ... }` gibi çok kelimeli başlıkları eksiksiz tanır.
- **Waystone (`Tier 1–16`) & Magic Eşya Desteği**: `Waystone (Tier 1) of Drought` gibi Magic ekli haritalarda `Monster Level`, `Revives Available`, `Pack Size` ve `Waystone Drop Chance` değerlerini **Harita Özeti** çubuğunda gösterir; Trade2 `map.waystone` kategorisi ve `map_filters` (`TIER` / `MAP` rozetleri + `T{n}` tam tier seçici) ile **HTTP 400** hatası olmadan arama yapar.
- **Üzerine Gelince Önizleme, `Trade ↗` & Tek Tık `Hideout` (`v1.7.0+`)**: Canlı ilan satırlarının üzerine geldiğinizde eşya ikonu, soket rünleri, renkli hasar/savunma verileri, `P#`/`S#` mod tier'ları, Gold ücreti ve satıcı bilgisiyle PoE 2 tarzı önizleme açılır; **`Trade ↗`** butonuyla ilanı tarayıcıda görüntüleyin veya **`Hideout` / `Fısıltı`** butonuyla (Ayarlar'da `POESESSID` tanımlıysa doğrudan `/api/trade2/whisper` üzerinden) satıcının Hideout'una geçin.

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/tr/overlay_rare.png" alt="Rare Yay Fiyat Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Nadir Eşya Overlay'i:</b> Q20 DPS özeti, mod tier'ları (<code>P T1</code>/<code>P T2</code>) ve satır içi <code>Trade ↗</code> / <code>Hideout</code> butonlu canlı ilan tablosu.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/tr/overlay_waystone.png" alt="Magic Waystone Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Magic Waystone Overlay'i:</b> Harita Özeti çubuğu, tam <code>T1</code> tier seçimi (<code>map_filters</code>) ve temiz mod eşleştirme.</sub>
    </td>
  </tr>
</table>
<br/>
<img src="docs/images/tr/item_preview_popup.png" alt="PoE 2 Eşya Önizleme Popup Görünümü" width="500"/>
<br/>
<sub><b>Üzerine Gelince Eşya Önizleme (v1.7.0+):</b> İlan satırının üzerine gelince açılan, odağı oyundan çalmayan PoE 2 tooltip önizlemesi (<code>P#</code>/<code>S#</code> tier, renkli statlar, soketler &amp; Gold ücret).</sub>
</div>

### 2. Anlık Ekonomi Fiyatları & Stack Hesaplayıcı
- **Tek Tuşla Ekonomi Özeti**: Rune, Soul Core, Currency, Fragment, Essence veya Unique üzerinde **`Ctrl + D`** yaptığınızda birim Exalted fiyatını, yığın toplamını (`5x Toplam = 31.7 Ex`), Divine/Chaos karşılığını ve 7 günlük trend grafiğini gösterir.
- **Tanımsız (Unidentified) Unique'ler**: Aynı taban eşyaya sahip olası tüm Unique'leri ve Exalted fiyat aralıklarını tablo halinde listeler.

<div align="center">
  <img src="docs/images/tr/overlay_rune.png" alt="Adept Rune Stack Overlay Önizlemesi" width="480"/>
  <br/>
  <sub><b>Ekonomi Overlay'i:</b> Canlı Exalted fiyatı, stack toplamı, 7 günlük trend ve tek tıkla <code>~b/o</code> notu kopyalama.</sub>
</div>

### 3. Yükseltme Bul — Bütçeye ve Seviyeye Göre Ekipman Geliştirme
- **Slot Bazlı Ekipman Profili**: Oyun içinde kullandığınız silah, kalkan, zırh, kask, eldiven, bot veya takı üzerinde `Ctrl + C` yapıp **Panodan Ekle (Ctrl+C)** butonuna basarak (ya da overlay içindeki **Daha İyisini Bul** butonuyla) profilinize kaydedin.
- **Bütçe, Seviye & Eşya/Silah Adı Filtresi**: Maksimum bütçenizi (`Exalted Eşdeğer`, `Sadece Exalted`, `Divine` veya `Chaos`), karakterinizin **Maks. Lv** sınırını, minimum gelişim yüzdesini (`+10%`, `+20%`, `+35%`), **Eşya / Silah Adı** kutusunu (`Flourished Longsword`, `Balanced Longsword`, Unique veya kısmi `Longsword` aramaları için PoE 2 1.0 otomatik tamamlama) ve seviyeli beceri modlarını seçin.
- **Artı / Eksi Kıyaslama Tablosu + Önizleme & Hideout**: Trade2'deki adayları `+58% Büyük Yükseltme` gibi skorlarla sıralar; satır üzerine gelince zengin eşya önizlemesi gösterir ve satır içi / alt panel **`Trade ↗`** ve **`Seçili Hideout'a Git`** butonlarıyla anında işlem yapmanızı sağlar.

<div align="center">
  <img src="docs/images/tr/dashboard_upgrade.png" alt="Yükseltme Bul Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Yükseltme Bul Paneli:</b> Bütçe ve seviye sınırı belirleyin, <code>Grants Skill: Parry</code> gibi becerileri koruyun, adayları önizleyip tek tıkla <code>Trade ↗</code> veya <code>Hideout</code> butonlarını kullanın.</sub>
</div>

### 4. Dükkanım (Merchant Shop) Satış Takibi & Kendi Fiyatını Kıyaslama
- **Oyun İçi Anlık İlan Kıyaslama (`Ctrl + D`)**: Merchant Shop veya Public Stash sekmenizde satışa koyduğunuz eşyanın üzerinde `Ctrl + D` yaptığınızda `Note: ~price / ~b/o` fiyatınızı okur; piyasa medyanına göre **Çok Düşük! / Düşük / İdeal / Biraz Pahalı / Çok Pahalı** şeridini önerilen Exalted fiyatıyla gösterir.
- **Toplu Dükkan Denetimi**: Hesap adınızı (`OyuncuAdi#1234`) girerek tüm aktif ilanlarınızı sekme bazında tarayabilir; 48 saati aşan bayat ilanları ve çok hızlı satıldığı için *"ucuza koymuş olabileceğiniz"* eşyaları görebilirsiniz.

<div align="center">
  <img src="docs/images/tr/dashboard_shop.png" alt="Dükkanım Satış Takibi Sekmesi" width="840"/>
  <br/>
  <sub><b>Dükkanım Kontrol Paneli:</b> Tüm satış sekmelerinizi tarayın, pahalı/ucuz/bayat ilanları ve son satış hızı uyarılarını inceleyin.</sub>
  <br/><br/>
  <img src="docs/images/tr/overlay_shop_compare.png" alt="Kendi İlan Fiyatını Piyasa ile Kıyaslama" width="400"/>
  <br/>
  <sub><b>Anlık Fiyat Kıyaslama Şeridi:</b> Kendi ilan fiyatınız (<code>95.0 Ex</code>) ile piyasa medyanı arasındaki fark anında vurgulanır.</sub>
</div>

### 5. Piyasa Gezgini & Kişiselleştirilebilir Arayüz
- **Canlı Piyasa Gezgini**: Currency, Rune, Soul Core, Fragment, Essence, Omen, Abyss ve Unique kategorilerinde arama yapın; Exalted/Divine/Chaos değerlerini ve 7 günlük değişimleri tek tabloda takip edin.
- **Sürükle-Bırak Kolonlar & Düzeni Sıfırla**: Tüm tablo sütunları, panel bölücüleri (*splitter*) ve pencere boyutları sürükleyerek özelleştirilebilir, otomatik hatırlanır ve üstteki **Düzeni Sıfırla** butonuyla tek tıkla sıfırlanır.

<div align="center">
  <img src="docs/images/tr/dashboard_market.png" alt="Piyasa Gezgini Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Piyasa Gezgini:</b> Canlı Divine/Chaos/Exalted kurları ve filtrelenebilir PoE 2 piyasa listesi.</sub>
</div>

### 6. Craft Önerisi — Adım Adım Currency, Abyss & Omen Rehberi
- **Otomatik Slot & Mod Analizi**: Oyun içinde `Ctrl + C` ile kopyaladığınız (veya `Ctrl + D` overlay / **Yükseltme Bul** üzerinden gönderdiğiniz) silah, zırh, takı veya Waystone'un açık Prefix/Suffix mod yuvalarını, eksik Quality (`%20`), boş Rune soketi ve **açılmamış Desecrated Mod** (`Well of Souls`) durumunu analiz eder (`Sanctified` / `Corrupted` kilitlerini tanır).
- **Canlı Exalted Maliyeti & Risk Filtresi**: Önce ücretsiz/güvenli adımları (`Well of Souls`, `Whetstone` / `Scrap`, `Artificer's Orb`, en fiyat/performans Rünler, `Exalted Orb`, `Abyssal Bone`), ardından riskli veya pahalı endgame seçeneklerini (`Perfect Essence`, `Chaos Orb`, `Omen of Abyssal Echoes`, `Omen of Light`, `Vaal Orb`) canlı fiyatlarla sıralar ve seviye atlama (leveling) eşyalarında gereksiz masrafa karşı uyarır.

<div align="center">
  <img src="docs/images/tr/dashboard_craft.png" alt="Craft Önerisi Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Craft Önerisi Paneli:</b> Açık Prefix/Suffix sayısı, Quality/Soket eksiği, Well of Souls algılama, güvenli temel maliyet ve canlı currency önerileri.</sub>
</div>

### 7. Alt+Tab'sız Oyun Üstü Panel (`F9` / `Esc`) & Yüzer Hızlı Çubuk
- **Oyun Üstü Kontrol Paneli (`Oyun Üstü: AÇIK`)**: PoE 2 (**Windowed Fullscreen** / **Windowed**) içindeyken **`F9`** tuşuna basarak tam Kontrol Panelini (`Piyasa Gezgini`, `Dükkanım`, `Yükseltme Bul`, `Craft Önerisi`) Always-on-Top ve ayarlanabilir şeffaflıkla oyunun üzerine açabilirsiniz; **`Esc`** veya **`Oyuna Dön (Esc)`** butonu paneli gizleyip odağı doğrudan oyuna geri verir.
- **Sürüklenebilir Oyun İçi Hızlı Çubuk (Mini Bar)**: PoE 2 ön plandayken ekranın üstünde otomatik görünür, tarayıcıya veya masaüstüne geçtiğinizde gizlenir; tek tıkla istediğiniz sekmeyi açabilir, tutup taşıyabilir veya **`« / »`** ile daraltabilirsiniz.

<div align="center">
  <img src="docs/images/tr/ingame_dock.png" alt="Oyun İçi Yüzer Hızlı Çubuk Önizlemesi" width="520"/>
  <br/>
  <sub><b>Oyun İçi Hızlı Çubuk:</b> PoE 2 üzerindeyken otomatik belirir — tek tıkla <code>Piyasa</code>, <code>Dükkanım</code>, <code>Yükseltme</code>, <code>Craft</code> ve <code>F9</code> geçişi.</sub>
</div>

### 8. Canlı Çoklu Dil Desteği (`Türkçe / English / 简体中文`)
- **Ayarlar → `Dil / Language / 语言`** menüsünden **Türkçe (varsayılan)**, **English** ve **简体中文** arasında yeniden başlatma gerekmeden anlık geçiş yapabilirsiniz; tüm sekmeler, overlay kartları, Hızlı Çubuk, tepsi menüsü ve analiz motorları anında güncellenir.

<div align="center">
  <img src="docs/images/tr/dashboard_settings.png" alt="Çoklu Dil Ayarlar Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Ayarlar Sekmesi:</b> Canlı dil seçici, kısayol özelleştirme, saydamlık ayarları ve hesap/lig yapılandırması.</sub>
</div>

---

## 🚀 Windows Kurulum ve Hızlı Başlangıç

> [!IMPORTANT]
> Path of Exile 2 görüntü ayarını **Windowed Fullscreen (Kenarlıksız Tam Ekran)** veya **Windowed** yapın. Normal Fullscreen modunda hiçbir overlay penceresi oyunun üstünde görünmez.

### Seçenek 1: Windows Kurulum Sihirbazı (`Setup.exe` — Önerilen)
1. [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) sayfasından güncel **`PoE2-Exalt-Overlay-Setup.exe`** dosyasını indirin.
2. Kurulumu çalıştırın — yönetici izni (UAC) istemeden `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay` dizinine kurulur. Antivirüs yanlış uyarılarını azaltmak için UPX ve `%TEMP%`'e açılan `--onefile` yerine temiz **`--onedir` + Inno Setup** yapısı kullanılır (Başlat Menüsü / Masaüstü kısayolu ve temiz Kaldırıcı dahil).
3. Oyun içinde bir eşyanın üzerine gelip **`Ctrl + D`** tuşlarına veya tüm sekmeleri oyun üstünde açmak için **`F9`** tuşuna basın.
4. **Otomatik Güncelleme & Yenilikler**: Uygulama açılışta (veya **Ayarlar → Güncellemeleri Kontrol Et** ile) yeni sürümü kontrol eder, `SHA256SUMS.txt` doğrulaması yapar, kurup otomatik yeniden başlatır ve açılışta **Yenilikler & Düzeltmeler** penceresini gösterir.

### Seçenek 2: Taşınabilir ZIP (`--onedir`)
- **`PoE2-Exalt-Overlay-Portable-Windows.zip`** arşivini istediğiniz klasöre çıkarıp `PoE2-Exalt-Overlay.exe` dosyasını çalıştırın.

### Seçenek 3: Kaynak Koddan Çalıştırma veya Yerel Kurulum Üretme
- **Gereksinimler**: Windows 10/11 ve [Python 3.11 veya 3.12+](https://www.python.org/downloads/) (*"Add Python to PATH"* işaretli olmalı).
- **Tek Tıkla Başlat**: `setup_and_run.bat` dosyasına çift tıklayın; `.venv` ortamını kurar ve uygulamayı başlatır.
- **Yerel Kurulum Üret**: `build_exe.bat` dosyasına çift tıklayarak `dist\PoE2-Exalt-Overlay\` ve (Inno Setup 6 kuruluysa) `dist\PoE2-Exalt-Overlay-Setup.exe` çıktısını alabilirsiniz.

---

## ⌨️ Kısayollar

| Kısayol | İşlev |
| :--- | :--- |
| **`Ctrl + D`** | Oyun içinde farenin altındaki eşyayı kopyalar ve fiyat overlay'ini açar. (Oyun odakta değilse panodaki son metni sorgular.) |
| **`Ctrl + Alt + D`** | Oluşturulan filtrelerle resmi `pathofexile.com/trade2` aramasını doğrudan tarayıcıda açar. |
| **`Ctrl + Shift + D`** | Oyundan çıkmadan Rune, Unique veya Currency aramak için **Hızlı Ara** modunda overlay'i açar. |
| **`F9`** | Alt+Tab yapmadan tam Kontrol Panelini (`Piyasa Gezgini`, `Dükkanım`, `Yükseltme Bul`, `Craft Önerisi`) oyun üzerinde açar / gizler. |
| **`Esc`** | Açık fiyat overlay'ini veya Oyun Üstü Modundaki Kontrol Panelini kapatır ve odağı PoE 2'ye geri verir. |

---

## 🛡️ GGG Kuralları (ToS) ve Opsiyonel `POESESSID`

- **Tam ToS Uyumu**: Her kısayol basışında yalnızca tek bir kopyalama eylemi (`Ctrl+Alt+C`, gerekirse `Ctrl+C`) gönderilir. Oyun belleği okunmaz, istemci dosyalarına dokunulmaz, otomatik tıklama veya makro yapılmaz.
- **Akıllı Hız Limiti (Rate Limit) Koruması**: GGG `X-Rate-Limit-Ip` başlıklarını okur, güvenlik payı bırakır ve Trade2 HTTP hatalarının sunucu nedenini anlaşılır şekilde gösterir.
- **Opsiyonel `POESESSID`**: Varsayılan olarak çerez gerekmeden çalışır. Eğer GGG/Cloudflare IP adresinizde canlı `/api/trade2` isteklerini (`HTTP 403`) engellerse **"Trade Sitesinde Aç ↗"** butonunu kullanabilir veya **Ayarlar** sekmesinden kendi `POESESSID` çerezinizi yerel olarak ekleyebilirsiniz (yalnızca kendi diskinizde saklanır, asla paylaşılmaz).

## 🧪 Geliştirici Testleri

```bash
pytest -v
```

*(Linux/headless ortamda arayüz testleri için `QT_QPA_PLATFORM=offscreen pytest -v` kullanın.)*

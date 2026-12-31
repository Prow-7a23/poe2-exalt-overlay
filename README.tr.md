<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_idle.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_active.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_idle.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay (Türkçe)

**Path of Exile 2 (PoE 2) Canlı Eşya Takibi & Sıfır Gecikmeli Otomatik Hideout (`⚡ Oto-Hideout`), PoE 2 1.0.1 İnteraktif Atlas Stüdyosu, Exalted Orb Fiyat Sorgulama, Yükseltme Bulucu, Craft & Soketlenebilirler Stüdyosu ve Dükkan Takip Aracı**

[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)
[![Lisans: MIT](https://img.shields.io/github/license/akinba/poe2-exalt-overlay?color=blue)](LICENSE)
[![Discussions](https://img.shields.io/github/discussions/akinba/poe2-exalt-overlay?color=purple&label=Discussions)](https://github.com/akinba/poe2-exalt-overlay/discussions)

### ⬇️ [Windows Kurulum Sihirbazı İndir (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [Taşınabilir ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [Sürümler](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

**PoE2 Exalt Overlay**, **Path of Exile 2** için geliştirilmiş; canlı Trade2 eşya takibi ve sıfır gecikmeli **⚡ Oto-Hideout** ışınlanma, PoE 2 1.0.1 interaktif Atlas ağaçları, doğrudan oyun üzerinde **Exalted Orb** (Divine ve Chaos çapraz kurlarıyla) fiyat sorgulama, karakter senkronizasyonu, Craft & Soketlenebilirler simülatörü ve Dükkan Takibi sunan açık kaynaklı bir Windows masaüstü aracıdır.

> [!NOTE]
> **`v1.67.0` Güncel Özellik Özeti:** **Canlı Eşya Takibi & Sıfır Gecikmeli Otomatik Hideout (`⚡ Oto-Hideout`)**, Sol Dikey Canlı Mini Çubuk ve canlı `POESESSID` Trade2 doğrulayıcısı; **Oyun Sonu Stüdyosu & PoE 2 1.0.1 İnteraktif Atlas Ağaçları** (7 ağaç + Conquerors of Wraeclast + Atlas Ustaları `Doryani` / `Hilda` / `Jado` + 79 mekanik ganimet eşyası); **Client-ID Gerektirmeyen Karakter Senkronizasyonu** (`poe.ninja`, PoB2 `.xml`, `.build`, canlı `Client.txt`); **Karakter Bazlı İzole Ekipman Profilleri & Gerçek PoE 2 1.0 Paperdoll İkonları**; **Amulet Anoint Görsel Pasif Ağaç Seçici**; **Build DNA + Craft & Soketlenebilirler Stüdyosu**; **12 Canlı Arayüz Dili** + **11 PoE 2 istemci dili**; **Canlı PoE 2 Haber/Bakım Şeridi**; **Tek Tık SHA-256 Sıcak Veri Paketi Güncelleyici** ve **Windows Güvenli Mod (`--safe-mode`)**!

---

## ✨ Öne Çıkan Özellikler

### 1. ⚡ Canlı Eşya Takibi & Sıfır Gecikmeli Otomatik Hideout (`⚡ Oto-Hideout`)

> **Gerçek PoE 2 Ticaret Sorunu:** Resmi PoE 2 trade sitesinde aranan bir eşya listelendiğinde, tarayıcıda ilanı görüp *Travel to Hideout* butonuna tıklayana kadar **eşya çoktan satılmış olur!**

**PoE2 Exalt Overlay bunu kökten çözer:**
- **Çoklu Takip Canlı Arama Stüdyosu**: Birden fazla eşyayı aynı anda canlı **WebSocket akışı** ve kesintiye dayanıklı **otomatik poll yedeği** ile izleyin. Kaydedilen tüm takipler uygulama açılışında otomatik geri yüklenir; özel stat/roll ve maksimum Exalted/Divine fiyat limitleri, Unique roll aralıkları, 3 saniyelik sesli + yanıp sönen görsel uyarılar ve süresi dolan/satılan ilan tespiti dahildir.
- **⚡ Oto-Hideout Snipe Modu**: Fiyat limitinizin altında eşleşen bir ilan düştüğü milisaniyede, sıcak bağlantı üzerinden resmi Trade2 fısıltı/hideout ışınlanmasını **otomatik gönderir**, **`in-demand` (`continue`) onay pencerelerini otomatik geçer** ve üst üste çift ışınlanmayı önleyen **6 saniyelik ışınlanma sonrası soğuma kalkanı** ile kalabalıktan önce satıcının hideout'una ulaşmanızı sağlar.
- **Sol Dikey Canlı Arama Mini Çubuğu**: Oyun ekranının sol kenarında yer kaplamadan anlık düşen ilanları ve tek tık **`⚡ Hideout`** butonunu gösterir. **5 farklı yolla** anında açılıp kapatılabilir: çubuk üzerindeki `✕` butonu, üst Mini Çubuk ikonu, sistem tepsisi (tray) menüsü, **Ayarlar**'daki canlı onay kutusu ve Ayarlar/Kontrol Paneli açıkken otomatik gizlenme.
- **Canlı `POESESSID` Trade2 Doğrulayıcı**: Oturum sağlığınızı doğrudan `pathofexile2.com` üzerinden test eder, **`✓ Kontrol Et`** butonuna bastığınızda geçerli çerezi otomatik kaydeder ve çerezinizin süresi dolduğunda sizi anında uyarır.

<div align="center">
  <img src="docs/images/showcase/live_auto_hideout_snipe.png" alt="Canlı Eşya Takibi ve Sıfır Gecikmeli Oto-Hideout Stüdyosu" width="840"/>
  <br/>
  <sub><b>Canlı Arama &amp; ⚡ Oto-Hideout Stüdyosu:</b> Çoklu WebSocket takibi, anlık fiyat/roll filtreleri, otomatik <code>in-demand</code> onaylı hideout ışınlanması ve 6 saniyelik soğuma kalkanı.</sub>
  <br/><br/>
  <img src="docs/images/showcase/live_vertical_dock_and_settings.png" alt="Sol Dikey Canlı Arama Mini Çubuğu ve POESESSID Doğrulayıcı" width="840"/>
  <br/>
  <sub><b>Sol Dikey Canlı Mini Çubuk &amp; Canlı <code>POESESSID</code> Doğrulayıcı:</b> Tek tık <code>⚡ Hideout</code> sunan ince sol kenar çubuğu, 5 yönlü anlık aç/kapa ve canlı <code>pathofexile2.com</code> oturum kontrolü.</sub>
</div>

---

### 2. 🗺️ Oyun Sonu Stüdyosu & PoE 2 1.0.1 İnteraktif Atlas Ağaçları
- **Tüm 7 PoE 2 1.0.1 Atlas Ağacı**: **Core Atlas, Abyss, Breach, Vaal Temple, Expedition, Ritual ve Delirium** ağaçlarının tamamı akıcı **yakınlaştırma/kaydırma (zoom/pan) takımyıldız tuvali** üzerinde, esnek **%35 / %65 yan yana görünümle** (sol tarafta düğüm/rota özeti, sağda tam ağaç) sunulur.
- **Conquerors of Wraeclast & Atlas Ustaları (`Doryani`, `Hilda`, `Jado`)**: Sezonluk Conquerors of Wraeclast ilerleme rehberi, eksiksiz **Atlas Ustaları** beceri ağaçları ve karşılaşma rehberleri ile canlı Exalted/Divine fiyatlarına sahip **79 mekanik ganimet eşyası** veritabanı.

<div align="center">
  <img src="docs/images/showcase/endgame_atlas_tree_studio.png" alt="PoE 2 1.0.1 İnteraktif Atlas Ağacı Stüdyosu" width="840"/>
  <br/>
  <sub><b>İnteraktif Atlas Ağacı Stüdyosu:</b> 7 PoE 2 1.0.1 Atlas ağacının tamamı yakınlaştırılabilir tuval ve %35/%65 yan yana planlama düzeniyle.</sub>
  <br/><br/>
  <img src="docs/images/showcase/endgame_atlas_masters.png" alt="Atlas Ustaları Doryani Hilda Jado Rehberi" width="840"/>
  <br/>
  <sub><b>Atlas Ustaları &amp; Conquerors Rehberi:</b> <code>Doryani</code>, <code>Hilda</code> ve <code>Jado</code> beceri ağaçları, karşılaşma rehberleri ve 79 mekanik ganimet eşyası.</sub>
</div>

---

### 3. 💎 Oyun İçi Fiyat Sorgulama (`Ctrl + D`), Yükseltme Bul, Karakter Senkronizasyonu & Çoklu Ekipman Profilleri

#### Oyun İçi Fiyat Sorgulama (`Ctrl + D`) & Anlık Ekonomi Özeti
- **Hibrit Fiyatlandırma Motoru**: Rune, Soul Core, Currency, Fragment, Essence, Omen ve Unique eşyaları **`poe.ninja`** (erişilemezse otomatik **`poe2db.tw`** yedeği) üzerinden anlık çeker; Rare/Magic ekipman, beceri taşları ve Waystone'ları resmi **`/api/trade2`** ilanlarıyla canlı **Exalted Orb** (Divine/Chaos karşılığı ve `5x Toplam = 31.7 Ex` stack hesabı dahil) cinsinden sorgular.
- **Detaylı Eşya & Waystone Analizi**: **Q20 projeksiyonlu DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, savunma/Spirit değerleri, Rune soketleri, mod tier'ları (`P T2`, `S T1`), **`S/A/B/C` derecelendirme**, **`▲/▼` D4 tarzı fark**, **`< | = | >` karşılaştırma anahtarları**, **210+ `Grants Skill`**, `Tier 1–16` Waystone `map_filters` ve odağı oyundan çalmayan **Üzerine Gelince Önizleme** ile tek tık **`Trade ↗`** / **`Hideout`**.

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/tr/overlay_rare.png" alt="Rare Yay Fiyat Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Nadir Eşya Overlay'i:</b> Q20 DPS özeti, mod tier'ları (<code>P T1</code>/<code>P T2</code>), <code>&lt; | = | &gt;</code> anahtarları ve <code>Trade ↗</code> / <code>Hideout</code> butonlu canlı ilan tablosu.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/tr/overlay_waystone.png" alt="Magic Waystone Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Magic Waystone Overlay'i:</b> Harita Özeti çubuğu, tam <code>T1</code> tier seçimi (<code>map_filters</code>) ve temiz mod eşleştirme.</sub>
    </td>
  </tr>
</table>
<br/>
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/tr/item_preview_popup.png" alt="PoE 2 Eşya Önizleme Popup Görünümü" width="400"/>
      <br/>
      <sub><b>Üzerine Gelince Eşya Önizleme:</b> Odağı oyundan çalmayan PoE 2 tooltip önizlemesi (<code>P#</code>/<code>S#</code> tier, renkli statlar, soketler &amp; Gold ücret).</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/tr/overlay_rune.png" alt="Adept Rune Stack Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Ekonomi Overlay'i:</b> Canlı Exalted fiyatı, stack toplamı, 7 günlük trend ve tek tıkla <code>~b/o</code> notu kopyalama.</sub>
    </td>
  </tr>
</table>
</div>

#### Client-ID Gerektirmeyen Karakter Senkronizasyonu, Çoklu Ekipman Profilleri, Yükseltme Bul & Anoint Seçici
- **Client-ID Gerektirmeyen Karakter Senkronizasyonu**: OAuth/Client-ID kurulumuna gerek kalmadan **`poe.ninja`**, yerel **PoB2 `.xml`** / oyun içi **`.build`** dosyaları ve gerçek zamanlı **`Client.txt`** aktif karakter & seviye algılaması ile karakter ve yeteneklerinizi otomatik senkronize eder.
- **Karakter Bazlı İzole Ekipman Profilleri & Gerçek PoE 2 1.0 Paperdoll İkonları**: Her karakter kendi paperdoll ekipman profilini güvenle ayrı saklar. Türkçe yalın/çoğul taban eşya normalizasyonu (`Topaz Yüzük`, `Dengeli Uzun Kılıç` vb.) + **11 PoE 2 istemci dili** eşleştirmesi sayesinde eşyalar doğrudan **gerçek PoE 2 1.0 2D eşya görselleriyle** görüntülenir.
- **Yükseltme Bul & Build Limitleri**: **Maks. Bütçe**, **Maks. Lv**, **Min. Gelişim**, **Eşya / Silah Adı** ve özel Affix/Suffix Stüdyosu ile canlı Trade2 yükseltmelerini arayın; `-60%` Elemental direnç cezası, stat ve Spirit sınırlarını otomatik koruyun.
- **Amulet Anoint Görsel Pasif Ağaç Seçici**: Amulet Anoint düğümlerini doğrudan görsel Pasif Ağaç üzerinde arayıp seçin; gerekli Distilled Emotion tarifini ve anlık Exalted maliyetini tek bakışta görün.

<div align="center">
  <img src="docs/images/tr/dashboard_upgrade.png" alt="Yükseltme Bul Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Yükseltme Bul &amp; Karakter Paperdoll Paneli:</b> Bütçe, seviye ve build cap sınırı belirleyin, granted skill'leri koruyun ve tek tıkla <code>Trade ↗</code> veya <code>Hideout</code> butonlarını kullanın.</sub>
  <br/><br/>
  <img src="docs/images/showcase/amulet_anoint_tree_picker.png" alt="Amulet Anoint Görsel Pasif Ağaç Seçici" width="840"/>
  <br/>
  <sub><b>Amulet Anoint Görsel Pasif Ağaç Seçici:</b> Pasif ağaç üzerinden görsel düğüm seçimi, Distilled Emotion tarifi ve canlı piyasa maliyeti.</sub>
</div>

---

### 4. 🔨 Build DNA, Craft & Soketlenebilirler (Rune / Soul Core / Idol) Stüdyosu
- **Build Odaklı Craft Planları & Craft EV**: Açık Prefix/Suffix yuvalarını, eksik Quality (`%20`), boş soketleri, **açılmamış Desecrated Mod (`Well of Souls`)** ve `Sanctified`/`Corrupted` kilitlerini inceler. `Normal / Greater (ilvl 35+) / Perfect (ilvl 50+) Exalted Orb` ve PoE 2 Omen seçeneklerini Build DNA'nıza göre karşılaştırır; **Waystone & Precursor Tablet** için özel juice/güvenlik derecelendirmesi (`Exalt / Desecrate / Vaal / Run As-Is / Bulk-Sell`) sunar.
- **Soketlenebilirler (Rune / Soul Core / Idol) Maliyet & Değer Simülatörü**: Silah, zırh ve ekipmanlarınıza soket takmadan önce farklı Rune, Soul Core ve Idol kombinasyonlarının Exalted başına DPS/savunma getirisini canlı simüle edin.

<div align="center">
  <img src="docs/images/showcase/craft_socketables_studio.png" alt="Craft ve Soketlenebilirler Rune Soul Core Idol Stüdyosu" width="840"/>
  <br/>
  <sub><b>Craft &amp; Soketlenebilirler Stüdyosu:</b> Build odaklı craft planları ve Rune / Soul Core / Idol maliyet-değer simülatörü.</sub>
  <br/><br/>
  <img src="docs/images/tr/dashboard_craft.png" alt="Craft Önerisi Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Craft Önerisi Paneli:</b> Açık Prefix/Suffix sayısı, Craft EV karşılaştırması, Waystone/Tablet derecelendirmesi, Well of Souls algılama ve canlı currency maliyetleri.</sub>
</div>

---

### 5. 🌐 12 Arayüz Dili, Canlı PoE 2 Haber/Bakım Şeridi & Yeniden Kurulumsuz Sıcak Veri Güncelleyici
- **12 Canlı Arayüz Dili**: Yeniden başlatma gerekmeden **Türkçe (`TR`), English (`EN`), 简体中文 (`ZH`), 繁體中文 (`ZH-TW`), Deutsch (`DE`), Español (`ES`), Français (`FR`), 日本語 (`JA`), 한국어 (`KO`), Português (`PT`), Русский (`RU`) ve ไทย (`TH`)** arasında anında geçiş yapın — ayrıca **11 resmi PoE 2 istemci dili** (`EN/TR/FR/DE/PT/RU/TH/TW/ES/KR/JP`) pano ayrıştırması tam desteklenir.
- **Canlı PoE 2 Haber & Bakım Şeridi**: Yama notlarını, sunucu yeniden başlatmalarını ve bakım duyurularını doğrudan Kontrol Paneli üst şeridinden takip edin.
- **Tek Tık SHA-256 Sıcak Veri Paketi Güncelleyici**: Yeni PoE 2 1.0.x Atlas ağaçları, eşya tabanları, Unique tabloları ve craft verilerini **SHA-256 doğrulamalı Sıcak Veri Paketleri** ile `.exe`'yi yeniden kurmadan saniyeler içinde güncelleyin.

---

### 6. 🏪 Dükkanım, Depo Heatmap, Satış Kâr Defteri, Piyasa Gezgini & Oturum Mini-HUD
- **Dükkanım (`My Shop`)**: `Ctrl + D` ile anlık kendi ilan kıyaslama, toplu sekme denetimi, oyun içi **Depo/Merchant Vurgulama & Heatmap**, bayat (`48s+`) ilanlar için **Reprice Ladder** ve **Satış Kâr Defteri** (`500` tekilleştirilmiş satış, düzenlenebilir Craft Maliyeti, Bugün / 7 Gün / Lig net kâr).
- **Canlı Piyasa Gezgini**: Currency, Rune, Soul Core, Fragment, Essence, Omen, Abyss ve Unique kategorilerinde 7 günlük trend grafikleri ve kalıcı sürükle-bırak sütun düzeni.
- **250 Karakter RegEx Oluşturucu, Jackpot Uyarıları & `Client.txt` Oturum Takibi**: Build Önayarıyla tek tık senkronize 250 karakterlik RegEx üretin; **Aktif Harita Süresi, Harita/sa, Div/sa, Hideout %, Ölüm, Seviye** verilerini takip edin; **`F5` Hideout**, **`F9` Oyun Üstü Panel** ve yüzer **Mini Bar** ile oyundan çıkmadan çalışın.

<div align="center">
  <img src="docs/images/tr/dashboard_shop.png" alt="Dükkanım Satış Takibi Sekmesi" width="840"/>
  <br/>
  <sub><b>Dükkanım Kontrol Paneli:</b> Satış sekmelerini tarayın, Depo Heatmap &amp; Reprice Ladder önerilerini görün ve Satış Defterinde net kârı izleyin.</sub>
  <br/><br/>
  <table>
    <tr>
      <td align="center" width="50%">
        <img src="docs/images/tr/overlay_shop_compare.png" alt="Kendi İlan Fiyatını Piyasa ile Kıyaslama" width="400"/>
        <br/>
        <sub><b>Anlık Fiyat Kıyaslama Şeridi:</b> Kendi ilan fiyatınız ile piyasa medyanı arasındaki fark anında vurgulanır.</sub>
      </td>
      <td align="center" width="50%">
        <img src="docs/images/tr/ingame_dock.png" alt="Oyun İçi Yüzer Hızlı Çubuk Önizlemesi" width="400"/>
        <br/>
        <sub><b>Oyun İçi Hızlı Çubuk:</b> PoE 2 üzerindeyken otomatik belirir — tek tıkla sekmeler, <code>F9</code> geçişi ve Session Mini-HUD.</sub>
      </td>
    </tr>
  </table>
  <br/>
  <img src="docs/images/tr/dashboard_market.png" alt="Piyasa Gezgini Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Piyasa Gezgini:</b> Canlı Divine/Chaos/Exalted kurları ve filtrelenebilir PoE 2 piyasa listesi.</sub>
  <br/><br/>
  <img src="docs/images/tr/dashboard_settings.png" alt="Çoklu Dil Ayarlar Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Ayarlar Sekmesi:</b> 12 dilli canlı seçici, kısayollar, <code>Client.txt</code> yolu, Session Mini-HUD &amp; Dikey Çubuk anahtarları, saydamlık ve hesap yapılandırması.</sub>
</div>

---

## 🚀 Windows Kurulum ve Hızlı Başlangıç

> [!IMPORTANT]
> Path of Exile 2 görüntü ayarını **Windowed Fullscreen (Kenarlıksız Tam Ekran)** veya **Windowed** yapın. Normal Fullscreen modunda hiçbir overlay penceresi oyunun üstünde görünmez.

### Seçenek 1: Windows Kurulum Sihirbazı (`Setup.exe` — Önerilen)
1. [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) sayfasından güncel **`PoE2-Exalt-Overlay-Setup.exe`** dosyasını indirin.
2. Yönetici izni (UAC) istemeden `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay` dizinine kurulur (UPX'siz temiz `--onedir` + Inno Setup yapısı ve Başlat Menüsü **Safe Mode** kısayolu).
3. Eşya üzerinde **`Ctrl + D`**, tüm sekmeler için **`F9`**, Hideout için **`F5`** tuşuna basın.
4. **Otomatik Güncelleyici & Sıcak Veri Paketleri**: Açılışta (veya **Ayarlar → Güncellemeleri Kontrol Et**) `SHA256SUMS.txt` doğrulamasıyla güncellenir ve yeniden kurulum gerektirmeyen Sıcak Veri Paketlerini tek tıkla indirir.

### Seçenek 2: Taşınabilir ZIP (`--onedir`)
- **`PoE2-Exalt-Overlay-Portable-Windows.zip`** arşivini istediğiniz klasöre çıkarıp `PoE2-Exalt-Overlay.exe` dosyasını çalıştırın.

### Seçenek 3: Kaynak Koddan Çalıştırma veya Yerel Kurulum Üretme
- **Gereksinimler**: Windows 10/11 ve [Python 3.11 veya 3.12+](https://www.python.org/downloads/) (*"Add Python to PATH"* işaretli olmalı).
- **Tek Tıkla Başlat**: `setup_and_run.bat` dosyasına çift tıklayın.
- **Yerel Kurulum Üret**: `build_exe.bat` dosyasına çift tıklayın (`dist\PoE2-Exalt-Overlay\` ve Inno Setup 6 kuruluysa `dist\PoE2-Exalt-Overlay-Setup.exe`).

---

## ⌨️ Kısayollar

| Kısayol | İşlev |
| :--- | :--- |
| **`Ctrl + D`** | Oyun içinde farenin altındaki eşyayı kopyalar ve fiyat overlay'ini açar. |
| **`Ctrl + Alt + D`** | Oluşturulan filtrelerle resmi `pathofexile.com/trade2` aramasını tarayıcıda açar. |
| **`Ctrl + Shift + D`** | Rune, Unique veya Currency aramak için **Hızlı Ara** modunda overlay'i açar. |
| **`F5`** | PoE 2 odaktayken `/hideout` gönderir (`Client.txt` son kasaba yardımcısı dahil). |
| **`F9`** | Alt+Tab yapmadan tam Kontrol Panelini oyun üzerinde açar / gizler. |
| **`Esc`** | Açık fiyat overlay'ini veya Oyun Üstü Panelini kapatır ve odağı PoE 2'ye geri verir. |

---

## 🛡️ GGG Kuralları (ToS) ve `POESESSID`

- **Tam ToS Uyumu**: Her kısayol basışında yalnızca tek bir kopyalama eylemi (`Ctrl+Alt+C`, gerekirse `Ctrl+C`) gönderilir. Oyun belleği okunmaz, istemci dosyalarına dokunulmaz, otomatik tıklama veya kontrolsüz makro yapılmaz. Hızlı yanıtlar ve `/hideout` tamamen kullanıcı tetiklemelidir (opt-in).
- **Akıllı Hız Limiti (Rate Limit) Koruması**: GGG `X-Rate-Limit-Ip` başlıklarını okur, güvenlik payı bırakır ve Trade2 HTTP hatalarının sunucu nedenini anlaşılır şekilde gösterir.
- **`POESESSID` & Canlı Trade2 Doğrulayıcı**: Normal fiyat sorgulama varsayılan olarak çerez gerekmeden çalışır. **Canlı Arama WebSocket**, **`⚡ Oto-Hideout`** veya `HTTP 403` durumlarında tarayıcı `POESESSID` çerezinizi **Ayarlar**'a yapıştırıp **`✓ Kontrol Et`** ile doğrudan `pathofexile2.com` üzerinde doğrulayarak yalnızca yerel diskinize kaydedebilirsiniz — asla loglanmaz veya paylaşılmaz.

## 🧪 Geliştirici Testleri

```bash
pytest -v
```

*(Linux/headless ortamda arayüz testleri için `QT_QPA_PLATFORM=offscreen pytest -v` kullanın.)*

---

## 🔒 Windows Güvenliği, Kurumsal/İş Bilgisayarı Sorun Giderme ve Güvenli Mod

- **Açık Kaynak & MIT Lisansı**: Proje [MIT License](LICENSE) ile yayınlanmıştır; kaynak kodunu inceleyebilir veya `build_exe.bat` ile kendi `.exe` dosyanı derleyebilirsin.
- **Temiz Paketleme**: Antivirüs yanlış uyarılarını azaltmak için PyInstaller `--onedir` (**UPX sıkıştırması olmadan**) kullanılır.
- **İndirmeyi Doğrula (`SHA256SUMS.txt`)**: Her sürümde `SHA256SUMS.txt` dosyası yer alır. Windows PowerShell üzerinden kurulum dosyasını doğrulayabilirsin:
  ```powershell
  Get-FileHash .\PoE2-Exalt-Overlay-Setup.exe -Algorithm SHA256
  ```
- **VirusTotal & Windows SmartScreen**: Kod imzasız açık kaynak kurulum dosyalarında Windows SmartScreen uyarısı çıkabilir (*Ek bilgi → Yine de çalıştır*). Dilersen `.exe` dosyasını veya SHA-256 özetini [VirusTotal](https://www.virustotal.com/) üzerinde bağımsız olarak kontrol edebilirsin.

### 🛠️ Sorun Giderme: İş / Kurumsal Bilgisayarda `.exe` Engelleniyor veya Açılmıyorsa
Windows veya kurumsal/iş bilgisayarınız `.exe` dosyasını engelliyor ya da pencere açılmıyorsa şu adımları izleyin:
1. **Windows Mark-of-the-Web (Engellemeyi Kaldır)**: İndirilen `.exe` dosyasına sağ tıklayın → **Özellikler (Properties) → Engellemeyi kaldır (Unblock) → Uygula**, veya PowerShell'de şu komutu çalıştırın:
   ```powershell
   Unblock-File .\PoE2-Exalt-Overlay-Setup.exe
   ```
2. **Güvenli Modda Başlatın (`--safe-mode`)**: İş laptoplarında, Uzak Masaüstü (RDP) ortamında veya tümleşik GPU sürücülerinde **Başlat Menüsü → PoE2 Exalt Overlay (Safe Mode)** kısayolunu kullanın (`--safe-mode --dashboard` ile yazılım tabanlı çizimle açılır).
3. **Başlangıç Günlüklerini Kontrol Edin**: Kesin açılış veya çökme teşhisi için şu log dosyalarına bakın:
   - `%LOCALAPPDATA%\PoE2ExaltOverlay\logs\startup.log`
   - `%LOCALAPPDATA%\PoE2ExaltOverlay\logs\crash.log`
4. **Kurumsal EDR / Smart App Control / AppLocker**: Kod imzasız açık kaynak bir `.exe` olduğundan, katı kurumsal EDR yazılımları, Windows **Smart App Control** veya **AppLocker** politikaları BT (IT) ekibiniz izin verene kadar çalıştırmayı engelleyebilir — bu durumda uygulamayı doğrudan Python kaynak kodundan **`setup_and_run.bat`** ile şeffaf biçimde çalıştırabilirsiniz.

- **Soru, Öneri ve Geri Bildirim**: [GitHub Discussions](https://github.com/akinba/poe2-exalt-overlay/discussions) sayfasına yazabilir veya [Issue](https://github.com/akinba/poe2-exalt-overlay/issues) açabilirsin. İşine yaradıysa GitHub'da ⭐ **Star** vermen diğer PoE 2 oyuncularının uygulamayı bulmasına yardımcı olur!

<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_idle.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_active.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_idle.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay (Türkçe)

**Path of Exile 2 (PoE 2) için Canlı Eşya Takibi & Otomatik Hideout (`⚡ Oto-Hideout`), PoE 2 1.0.1 Etkileşimli Atlas Ağaçları, Oyun İçi Exalted Fiyat Sorgulama, Yükseltme Bulucu, Craft & Rune/Soul Core/Idol Rehberi ve Dükkan Takip Aracı**

[![Web Sitesi](https://img.shields.io/badge/Web%20Sitesi-akinba.github.io-D4A84B?logo=githubpages&logoColor=white)](https://akinba.github.io/poe2-exalt-overlay/)
[![Release](https://img.shields.io/github/v/release/akinba/poe2-exalt-overlay?color=E6B84C&label=Release)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/akinba/poe2-exalt-overlay/total?color=3DDC84&label=Downloads)](https://github.com/akinba/poe2-exalt-overlay/releases/latest)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![UI](https://img.shields.io/badge/UI-PySide6-41CD52)
[![Lisans: MIT](https://img.shields.io/github/license/akinba/poe2-exalt-overlay?color=blue)](LICENSE)
[![Discussions](https://img.shields.io/github/discussions/akinba/poe2-exalt-overlay?color=purple&label=Discussions)](https://github.com/akinba/poe2-exalt-overlay/discussions)

### 🌐 [Tanıtım Web Sitesi](https://akinba.github.io/poe2-exalt-overlay/) · ⬇️ [Windows Kurulum Sihirbazı İndir (`PoE2-Exalt-Overlay-Setup.exe`)](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Setup.exe) · [Taşınabilir ZIP](https://github.com/akinba/poe2-exalt-overlay/releases/latest/download/PoE2-Exalt-Overlay-Portable-Windows.zip) · [Sürümler](https://github.com/akinba/poe2-exalt-overlay/releases/latest)

</div>

---

**PoE2 Exalt Overlay**, **Path of Exile 2** oyuncuları için geliştirilmiş açık kaynaklı bir Windows masaüstü yardımcı aracıdır. Canlı Trade2 eşya takibi ve **⚡ Oto-Hideout** ile uygun fiyatlı eşyalara diğer oyunculardan önce yetişmenizi sağlar; buna ek olarak PoE 2 1.0.1 etkileşimli Atlas ağaçları, doğrudan oyun üzerinde **Exalted Orb** (Divine ve Chaos karşılıklarıyla) fiyat sorgulama, otomatik karakter takibi, Craft / Rune simülatörü ve Dükkan satış takibini tek pencerede toplar.

> [!NOTE]
> **`v1.67.0` Öne Çıkanlar:** **Canlı Eşya Takibi & Otomatik Hideout (`⚡ Oto-Hideout`)**, Sol Dikey Canlı Mini Çubuk ve canlı `POESESSID` oturum kontrolü · **Oyun Sonu (Endgame) & PoE 2 1.0.1 Etkileşimli Atlas Ağaçları** (7 ağaç + Conquerors of Wraeclast + Atlas Ustaları `Doryani` / `Hilda` / `Jado` + etkinliklerden düşen 79 özel eşya) · **Kurulumsuz Otomatik Karakter Senkronizasyonu** (`poe.ninja`, PoB2 `.xml`, `.build`, canlı `Client.txt`) · **Her Karakter İçin Ayrı Ekipman Profili & Gerçek PoE 2 1.0 Eşya Görselleri** · **Kolye Anoint Görsel Pasif Ağaç Seçici** · **Build Odaklı Craft & Rune / Soul Core / Idol Simülatörü** · **12 Arayüz Dili** + **11 PoE 2 İstemci Dili** · **Canlı PoE 2 Haber/Bakım Şeridi** · **Yeniden Kurulumsuz Veri Güncelleme** ve **Windows Güvenli Mod (`--safe-mode`)**!

---

## ✨ Öne Çıkan Özellikler

### 1. ⚡ Canlı Eşya Takibi & Otomatik Hideout (`⚡ Oto-Hideout`)

> **PoE 2 ticaretinde en büyük sorun:** Resmi PoE 2 trade sitesinde uygun fiyatlı bir eşya düştüğünde, tarayıcıda ilanı görüp *Travel to Hideout* butonuna basana kadar **eşya çoktan satılmış olur!**

**PoE2 Exalt Overlay ile diğer oyuncuların önüne geçin:**
- **Çoklu Canlı Eşya Takibi**: Aynı anda birden fazla eşyayı canlı **WebSocket** bağlantısıyla takip edin; bağlantı kopsa bile devreye giren otomatik tarama yedeği sayesinde hiçbir ilanı kaçırmazsınız. Kaydettiğiniz takipler uygulama açıldığında geri gelir; özel stat/roll aralıkları, maksimum Exalted/Divine fiyat sınırı, Unique roll filtreleri, 3 saniyelik sesli + yanıp sönen uyarı ve satılan/süresi dolan ilan tespiti dahildir.
- **⚡ Oto-Hideout (Otomatik Işınlanma)**: Belirlediğiniz fiyat sınırının altında eşleşen bir eşya listelendiği anda, hazır bekleyen bağlantı üzerinden doğrudan Trade2 hideout ışınlanma isteğini **otomatik gönderir**. Yoğun talep gören eşyalarda çıkan **`in-demand` (`continue`) onayını otomatik geçer** ve üst üste çift ışınlanmayı önleyen **6 saniyelik bekleme korumasıyla** tepki sürenizi beklemeden satıcının hideout'una ulaşmanızı sağlar.
- **Sol Dikey Canlı Arama Çubuğu**: Oyun ekranının sol kenarında çok az yer kaplayarak yeni düşen eşyaları ve tek tık **`⚡ Hideout`** butonunu gösterir. **5 farklı yerden** tek tıkla açıp kapatabilirsiniz: çubuk üzerindeki `✕` butonu, üst Mini Çubuktaki kısayol, sistem tepsisi (tray) menüsü, **Ayarlar**'daki anlık seçenek ve Kontrol Paneli/Ayarlar açıkken otomatik gizlenme.
- **Canlı `POESESSID` Oturum Kontrolü**: Çerezinizin geçerliliğini doğrudan `pathofexile2.com` üzerinde test eder; **`✓ Kontrol Et`** tuşuna bastığınızda geçerli çerezi otomatik kaydeder, süresi dolduğunda ise sizi anında uyarır.

<div align="center">
  <img src="docs/images/showcase/live_auto_hideout_snipe.png" alt="Canlı Eşya Takibi ve Otomatik Hideout Penceresi" width="840"/>
  <br/>
  <sub><b>Canlı Eşya Takibi &amp; ⚡ Oto-Hideout:</b> Çoklu WebSocket takibi, fiyat/roll filtreleri, otomatik <code>in-demand</code> onaylı hideout ışınlanması ve 6 saniyelik bekleme koruması.</sub>
  <br/><br/>
  <img src="docs/images/showcase/live_vertical_dock_and_settings.png" alt="Sol Dikey Canlı Arama Çubuğu ve POESESSID Kontrolü" width="840"/>
  <br/>
  <sub><b>Sol Dikey Canlı Çubuk &amp; Canlı <code>POESESSID</code> Kontrolü:</b> Tek tık <code>⚡ Hideout</code> sunan ince sol kenar çubuğu, 5 farklı yerden aç/kapat ve canlı <code>pathofexile2.com</code> oturum testi.</sub>
</div>

---

### 2. 🗺️ Oyun Sonu (Endgame) Rehberi & PoE 2 1.0.1 Etkileşimli Atlas Ağaçları
- **Tüm 7 PoE 2 1.0.1 Atlas Ağacı**: **Ana Atlas (Core), Abyss, Breach, Vaal Temple, Expedition, Ritual ve Delirium** ağaçlarının tamamı oyun içi görünüme yakın, **yakınlaştırılıp kaydırılabilen etkileşimli harita** üzerinde sunulur. Esnek **%35 / %65 yan yana düzen** sayesinde solda Atlas ağacını, sağda ise düğüm açıklamalarını ve önerilen rotaları rahatça inceleyebilirsiniz.
- **Conquerors of Wraeclast & Atlas Ustaları (`Doryani`, `Hilda`, `Jado`)**: Güncel sezon mekaniği rehberi, her ustanın kendi yetenek ağacı ve karşılaşma koşulları ile etkinliklerden düşen **79 özel eşyanın** canlı Exalted/Divine fiyat listesi.

<div align="center">
  <img src="docs/images/showcase/endgame_atlas_tree_studio.png" alt="PoE 2 1.0.1 Etkileşimli Atlas Ağacı" width="840"/>
  <br/>
  <sub><b>Etkileşimli Atlas Ağaçları:</b> 7 PoE 2 1.0.1 Atlas ağacının tamamı yakınlaştırılabilir harita ve %35/%65 yan yana açıklama düzeniyle.</sub>
  <br/><br/>
  <img src="docs/images/showcase/endgame_atlas_masters.png" alt="Atlas Ustaları Doryani Hilda Jado Rehberi" width="840"/>
  <br/>
  <sub><b>Atlas Ustaları &amp; Conquerors Rehberi:</b> <code>Doryani</code>, <code>Hilda</code> ve <code>Jado</code> yetenek ağaçları, karşılaşma rehberleri ve etkinlik ganimet listesi.</sub>
</div>

---

### 3. 💎 Oyun İçi Fiyat Sorgulama (`Ctrl + D`), Yükseltme Bul & Otomatik Karakter Profilleri

#### Oyun İçi Fiyat Sorgulama (`Ctrl + D`) & Anlık Ekonomi Özeti
- **Hibrit Fiyat Motoru**: Rune, Soul Core, Currency, Fragment, Essence, Omen ve Unique eşyaları **`poe.ninja`** (erişilemezse otomatik **`poe2db.tw`** yedeği) üzerinden anında çeker; Rare/Magic ekipman, beceri taşları ve Waystone'ları resmi **`/api/trade2`** ilanlarıyla canlı **Exalted Orb** (Divine/Chaos karşılığı ve `5x Toplam = 31.7 Ex` yığın hesabı dahil) cinsinden sorgular.
- **Detaylı Eşya & Waystone Analizi**: **Q20 projeksiyonlu DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, savunma/Spirit değerleri, Rune soketleri, mod tier'ları (`P T2`, `S T1`), **`S/A/B/C` derecelendirme**, **`▲/▼` fark göstergesi**, **`< | = | >` karşılaştırma anahtarları**, **210+ `Grants Skill`**, `Tier 1–16` Waystone filtreleri ve odağı oyundan çalmayan **Üzerine Gelince Önizleme** ile tek tık **`Trade ↗`** / **`Hideout`**.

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
        <sub><b>Ekonomi Overlay'i:</b> Canlı Exalted fiyatı, yığın toplamı, 7 günlük trend ve tek tıkla <code>~b/o</code> notu kopyalama.</sub>
      </td>
    </tr>
  </table>
</div>

#### Otomatik Karakter Senkronizasyonu, Karakter Bazlı Ekipman Profilleri, Yükseltme Bul & Anoint Seçici
- **Kurulumsuz Karakter Senkronizasyonu**: GGG geliştirici Client ID'si gerekmeden **`poe.ninja`**, bilgisayarınızdaki **PoB2 `.xml`** / oyun içi **`.build`** dosyaları ve canlı **`Client.txt`** takibiyle oynadığınız karakteri, seviyesini ve yeteneklerini otomatik algılar.
- **Her Karakter İçin Ayrı Ekipman Profili & Gerçek PoE 2 1.0 Görselleri**: Açtığınız her yeni karakterin giydiği eşyalar kendi profilinde ayrı tutulur; yeni karakter eklediğinizde diğer karakterlerin eşyaları silinmez. Türkçe oyun istemcisiyle tam uyum (`Topaz Yüzük`, `Dengeli Uzun Kılıç` vb.) ve **11 PoE 2 istemci dili** desteği sayesinde tüm eşyalar **gerçek PoE 2 1.0 2D görselleriyle** görünür.
- **Yükseltme Bul & Build Limitleri**: **Maks. Bütçe**, **Maks. Lv**, **Min. Gelişim**, **Eşya / Silah Adı** ve özel Affix/Suffix arama alanıyla canlı Trade2 yükseltmelerini bulun; `-60%` Elemental direnç cezasını, stat ve Spirit sınırlarını otomatik koruyun.
- **Kolye Anoint Görsel Pasif Ağaç Seçici**: Kolyeye ekleyeceğiniz Anoint düğümünü doğrudan görsel Pasif Ağaç üzerinde arayıp seçin; gereken Distilled Emotion tarifini ve güncel Exalted maliyetini anında görün.

<div align="center">
  <img src="docs/images/tr/dashboard_upgrade.png" alt="Yükseltme Bul Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Yükseltme Bul &amp; Karakter Ekipman Paneli:</b> Bütçe, seviye ve build sınırlarını belirleyin, eşyadan gelen yetenekleri (<code>Grants Skill</code>) koruyun ve tek tıkla <code>Trade ↗</code> veya <code>Hideout</code> butonlarını kullanın.</sub>
  <br/><br/>
  <img src="docs/images/showcase/amulet_anoint_tree_picker.png" alt="Kolye Anoint Görsel Pasif Ağaç Seçici" width="840"/>
  <br/>
  <sub><b>Kolye Anoint Görsel Pasif Ağaç Seçici:</b> Pasif ağaç üzerinden görsel düğüm seçimi, Distilled Emotion tarifi ve canlı piyasa maliyeti.</sub>
</div>

---

### 4. 🔨 Build Odaklı Craft Rehberi & Rune / Soul Core / Idol Simülatörü
- **Build DNA'ya Göre Craft Önerileri**: Açık Prefix/Suffix yuvalarını, eksik Quality (`%20`), boş soketleri, **açılmamış Desecrated Mod (`Well of Souls`)** ve `Sanctified`/`Corrupted` durumlarını analiz eder. `Normal / Greater (ilvl 35+) / Perfect (ilvl 50+) Exalted Orb` ve PoE 2 Omen seçeneklerini kendi build'inize göre kıyaslar; **Waystone & Precursor Tablet** için verimlilik ve risk derecelendirmesi (`Exalt / Desecrate / Vaal / Run As-Is / Bulk-Sell`) sunar.
- **Rune, Soul Core & Idol Maliyet-Değer Simülatörü**: Eşyanıza soket takmadan önce farklı Rune, Soul Core ve Idol seçeneklerinin maliyetini ve DPS/savunma getirisini canlı olarak karşılaştırın.

<div align="center">
  <img src="docs/images/showcase/craft_socketables_studio.png" alt="Craft ve Rune Soul Core Idol Simülatörü" width="840"/>
  <br/>
  <sub><b>Craft &amp; Rune / Soul Core / Idol Simülatörü:</b> Build odaklı craft planları ve soket maliyet-değer karşılaştırması.</sub>
  <br/><br/>
  <img src="docs/images/tr/dashboard_craft.png" alt="Craft Önerisi Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Craft Önerisi Paneli:</b> Açık Prefix/Suffix sayısı, Craft EV karşılaştırması, Waystone/Tablet derecelendirmesi, Well of Souls algılama ve canlı currency maliyetleri.</sub>
</div>

---

### 5. 🌐 12 Arayüz Dili, Canlı PoE 2 Haber/Bakım Şeridi & Yeniden Kurulumsuz Veri Güncelleme
- **12 Arayüz Dili**: Yeniden başlatma gerekmeden **Türkçe (`TR`), English (`EN`), 简体中文 (`ZH`), 繁體中文 (`ZH-TW`), Deutsch (`DE`), Español (`ES`), Français (`FR`), 日本語 (`JA`), 한국어 (`KO`), Português (`PT`), Русский (`RU`) ve ไทย (`TH`)** arasında anında geçiş yapın. Ayrıca **11 resmi PoE 2 istemci dili** (`EN/TR/FR/DE/PT/RU/TH/TW/ES/KR/JP`) ile kopyalanan eşyalar otomatik tanınır.
- **Canlı PoE 2 Haber & Bakım Şeridi**: Yama notlarını, sunucu yeniden başlatmalarını ve bakım duyurularını doğrudan Kontrol Paneli üst şeridinden takip edin.
- **Yeniden Kurulumsuz Veri Güncelleme**: Yeni PoE 2 1.0.x Atlas ağaçları, eşya tabanları, Unique tabloları ve craft verilerini **SHA-256 doğrulamalı veri paketleriyle** `.exe`'yi yeniden kurmadan tek tıkla güncelleyin.

---

### 6. 🏪 Dükkanım, Depo Heatmap, Satış Kâr Defteri, Piyasa Gezgini & Oturum Mini-HUD
- **Dükkanım (`My Shop`)**: `Ctrl + D` ile kendi ilanınızı piyasa medyanıyla kıyaslayın, satış sekmelerini topluca tarayın, oyun içi **Depo/Merchant Vurgulama & Heatmap** görün, uzun süredir satılmayan (`48s+`) ilanlar için kademeli **Reprice Ladder** önerisi alın ve **Satış Kâr Defteri**nde (`500` satış geçmişi, tekrar sayım korumalı, düzenlenebilir Craft Maliyeti, Bugün / 7 Gün / Lig net kâr) kazancınızı izleyin.
- **Canlı Piyasa Gezgini**: Currency, Rune, Soul Core, Fragment, Essence, Omen, Abyss ve Unique kategorilerinde 7 günlük fiyat grafikleri ve hatırlanan sürükle-bırak sütun düzeni.
- **250 Karakter RegEx Oluşturucu, Jackpot Uyarıları & `Client.txt` Oturum Takibi**: Build Önayarıyla tek tık senkronize 250 karakterlik RegEx üretin; **Aktif Harita Süresi, Harita/sa, Div/sa, Hideout %, Ölüm, Seviye** istatistiklerini takip edin; **`F5` Hideout**, **`F9` Oyun Üstü Panel** ve oyun içi **Hızlı Çubuk (Mini Bar)** ile oyundan çıkmadan işlem yapın.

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
        <img src="docs/images/tr/ingame_dock.png" alt="Oyun İçi Hızlı Çubuk Önizlemesi" width="400"/>
        <br/>
        <sub><b>Oyun İçi Hızlı Çubuk:</b> PoE 2 üzerindeyken otomatik belirir — tek tıkla sekmeler, <code>F9</code> geçişi ve Oturum Mini-HUD.</sub>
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
  <sub><b>Ayarlar Sekmesi:</b> 12 dilli canlı seçici, kısayollar, <code>Client.txt</code> yolu, Mini-HUD &amp; Sol Dikey Çubuk seçenekleri, saydamlık ve hesap ayarları.</sub>
</div>

---

## 🚀 Windows Kurulum ve Hızlı Başlangıç

> [!IMPORTANT]
> Path of Exile 2 görüntü ayarını **Windowed Fullscreen (Kenarlıksız Tam Ekran)** veya **Windowed** yapın. Normal Fullscreen modunda hiçbir overlay penceresi oyunun üstünde görünmez.

### Seçenek 1: Windows Kurulum Sihirbazı (`Setup.exe` — Önerilen)
1. [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) sayfasından güncel **`PoE2-Exalt-Overlay-Setup.exe`** dosyasını indirin.
2. Yönetici izni (UAC) istemeden `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay` dizinine kurulur (UPX'siz temiz `--onedir` + Inno Setup yapısı ve Başlat Menüsü **Safe Mode** kısayolu).
3. Eşya üzerinde **`Ctrl + D`**, tüm sekmeler için **`F9`**, Hideout için **`F5`** tuşuna basın.
4. **Otomatik Güncelleyici & Veri Paketleri**: Açılışta (veya **Ayarlar → Güncellemeleri Kontrol Et**) `SHA256SUMS.txt` doğrulamasıyla yeni sürümü kurar; yeniden kurulum gerektirmeyen veri paketlerini tek tıkla indirir.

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
- **`POESESSID` & Canlı Oturum Doğrulama**: Normal fiyat sorgulama varsayılan olarak çerez gerekmeden çalışır. **Canlı Eşya Takibi (WebSocket)**, **`⚡ Oto-Hideout`** veya `HTTP 403` durumlarında tarayıcı `POESESSID` çerezinizi **Ayarlar**'a yapıştırıp **`✓ Kontrol Et`** ile doğrudan `pathofexile2.com` üzerinde doğrulayarak yalnızca yerel diskinize kaydedebilirsiniz — asla loglanmaz veya paylaşılmaz.

## 🧪 Geliştirici Testleri

```bash
pytest -v
```

*(Linux/headless ortamda arayüz testleri için `QT_QPA_PLATFORM=offscreen pytest -v` kullanın.)*

---

## 🔒 Windows Güvenliği, İş Bilgisayarı Sorun Giderme ve Güvenli Mod

- **Açık Kaynak & MIT Lisansı**: Proje [MIT License](LICENSE) ile yayınlanmıştır; kaynak kodunu inceleyebilir veya `build_exe.bat` ile kendi `.exe` dosyanı derleyebilirsin.
- **Temiz Paketleme**: Antivirüs yanlış uyarılarını azaltmak için PyInstaller `--onedir` (**UPX sıkıştırması olmadan**) kullanılır.
- **İndirmeyi Doğrula (`SHA256SUMS.txt`)**: Her sürümde `SHA256SUMS.txt` dosyası yer alır. Windows PowerShell üzerinden kurulum dosyasını doğrulayabilirsin:
  ```powershell
  Get-FileHash .\PoE2-Exalt-Overlay-Setup.exe -Algorithm SHA256
  ```
- **VirusTotal & Windows SmartScreen**: Kod imzasız açık kaynak kurulum dosyalarında Windows SmartScreen uyarısı çıkabilir (*Ek bilgi → Yine de çalıştır*). Dilersen `.exe` dosyasını veya SHA-256 özetini [VirusTotal](https://www.virustotal.com/) üzerinde bağımsız olarak kontrol edebilirsin.

### 🛠️ Sorun Giderme: İş / Kurumsal Bilgisayarda `.exe` Engelleniyor veya Açılmıyorsa
Windows veya iş bilgisayarınız `.exe` dosyasını engelliyor ya da çift tıklayınca pencere açılmıyorsa şu adımları izleyin:
1. **Windows Engellemesini Kaldırın (Mark-of-the-Web)**: İndirilen `.exe` dosyasına sağ tıklayın → **Özellikler (Properties) → Engellemeyi kaldır (Unblock) → Uygula**, veya PowerShell'de şu komutu çalıştırın:
   ```powershell
   Unblock-File .\PoE2-Exalt-Overlay-Setup.exe
   ```
2. **Güvenli Modda Başlatın (`--safe-mode`)**: İş laptoplarında, Uzak Masaüstü (RDP) bağlantısında veya tümleşik ekran kartı sürücülerinde **Başlat Menüsü → PoE2 Exalt Overlay (Safe Mode)** kısayolunu kullanın (`--safe-mode --dashboard` ile ekran kartı sürücüsüne takılmadan yazılım moduyla açılır).
3. **Başlangıç Günlüklerini Kontrol Edin**: Açılış veya çökme nedenini net görmek için şu dosyalara bakın:
   - `%LOCALAPPDATA%\PoE2ExaltOverlay\logs\startup.log`
   - `%LOCALAPPDATA%\PoE2ExaltOverlay\logs\crash.log`
4. **Kurumsal EDR / Smart App Control / AppLocker**: Kod imzasız açık kaynak bir `.exe` olduğundan, katı kurumsal güvenlik yazılımları, Windows **Smart App Control** veya **AppLocker** politikaları IT ekibiniz izin verene kadar çalıştırmayı engelleyebilir — bu durumda uygulamayı doğrudan Python kaynak kodundan **`setup_and_run.bat`** ile şeffaf biçimde çalıştırabilirsiniz.

- **Soru, Öneri ve Geri Bildirim**: [GitHub Discussions](https://github.com/akinba/poe2-exalt-overlay/discussions) sayfasına yazabilir veya [Issue](https://github.com/akinba/poe2-exalt-overlay/issues) açabilirsin. İşine yaradıysa GitHub'da ⭐ **Star** vermen diğer PoE 2 oyuncularının uygulamayı bulmasına yardımcı olur!

<div align="center">

<a href="README.md"><img src="docs/images/tabs/en_idle.svg" alt="English" height="40"/></a>&nbsp;<a href="README.tr.md"><img src="docs/images/tabs/tr_active.svg" alt="Türkçe" height="40"/></a>&nbsp;<a href="README.zh-CN.md"><img src="docs/images/tabs/zh_idle.svg" alt="简体中文" height="40"/></a>

# PoE2 Exalt Overlay (Türkçe)

**Path of Exile 2 (PoE 2) Exalted Orb Odaklı Oyun İçi Fiyat Sorgulama Overlay'i, Waystone & Trade2 Arama, Yükseltme Bulucu, Craft Rehberi ve Dükkan Takip Aracı**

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

**PoE2 Exalt Overlay**, **Path of Exile 2** için geliştirilmiş; silah, zırh, takı, **Rune**, **Soul Core**, Currency, Fragment, Omen, Essence, Unique ve **Waystone** eşyalarının değerini doğrudan oyun üzerinde **Exalted Orb** (Divine ve Chaos çapraz kurlarıyla birlikte) cinsinden sorgulayan açık kaynaklı bir masaüstü overlay ve piyasa aracıdır.

> [!NOTE]
> **`v1.18.0` Güncel Özellik Özeti:** Canlı 3 arayüz dili (**Türkçe**, **English**, **简体中文**) + **11 resmi PoE 2 istemci dili** (`EN/TR/FR/DE/PT/RU/TH/TW/ES/KR/JP`), **`S/A/B/C` derecelendirme** ve **`▲/▼` D4 tarzı fark**, **`< | = | >` karşılaştırma anahtarları**, **Oyun İçi Depo Vurgulama & Heatmap + Reprice Ladder**, **250 karakterlik RegEx Oluşturucu**, **Jackpot Uyarıları & isteğe bağlı Hızlı Yanıtlar**, **`Client.txt` Oturum Takibi & Mini-HUD**, **Build Profili (PoB2 / `.build` içe aktarım)**, **Satış Kâr Defteri (Profit Ledger)**, **Craft EV & Waystone/Tablet derecelendirme**, **`F5` Hideout/kasaba kısayolu**, **`poe2db.tw` ekonomi yedeği** ve **SHA-256 Otomatik Güncelleyici**.

---

## ✨ Öne Çıkan Özellikler

### 1. Oyun İçi Anlık Fiyat Sorgulama Overlay'i (`Ctrl + D`)
- **Hibrit Fiyatlandırma Motoru**: Rune, Soul Core, Currency, Fragment, Essence, Omen ve Unique eşyaları **`poe.ninja`** PoE 2 Economy API (erişilemezse Exchange kategorileri için otomatik **`poe2db.tw`** yedeği) üzerinden anlık çeker; Rare/Magic ekipman, beceri taşları (Gem) ve Waystone'ları resmi **`/api/trade2`** ilanları üzerinden canlı Exalted fiyatlarıyla sorgular.
- **11 Resmi PoE 2 İstemci Dili**: **İngilizce, Türkçe, Fransızca, Almanca, Portekizce, Rusça, Tayca, Geleneksel Çince, İspanyolca, Korece ve Japonca** oyun istemcilerinden kopyalanan eşya metinlerini otomatik algılar ve normalleştirir.
- **Detaylı Eşya & DPS Analizi**: **Q20 projeksiyonlu DPS** (`Total DPS`, `Q20`, `pDPS`, `eDPS`), Crit/APS, savunma değerleri (`Armour`, `Evasion`, `Energy Shield`, `Spirit`), Rune soketleri, mod tier'ları (`P T2`, `S T1`), çift explicit mod birleştirme (`P+S`) ve ekipman/harita stat ayrıştırması yapar.
- **`S/A/B/C` Derecelendirme & `▲/▼` D4 Kıyaslama**: Eşyayı `S/A/B/C` ile puanlar, takılı eşyaya göre **`▲/▼` fark** satırlarını ve tek satırlık **Build Cap / Req / Spirit** durumunu (`CAP BREAK!`, `REQ FAIL`, `All Caps OK`) gösterir.
- **`< | = | >` Karşılaştırma Anahtarları & Konum Hafızası**: Her filtre satırını minimum (`>`), eşit (`=`) veya maksimum (`<`) yapın; **210+ `Grants Skill` yeteneğini**, Tuzakları (`weapon.trap`), `fractured`/`desecrated`/`rune`/`enchant`/`crafted`/`sanctum` modlarını ve `reduced`/`less` ters çevrimlerini destekler; son pencere konumunu otomatik hatırlar.
- **Waystone (`Tier 1–16`) & Magic Eşya Desteği**: `Monster Level`, `Revives Available`, `Pack Size` ve `Waystone Drop Chance` değerlerini **Harita Özeti** çubuğunda gösterir; `map.waystone` ve tam sayı `map_filters` (`TIER` / `MAP` rozetleri + `T{n}` seçici) ile temiz sorgular üretir.
- **Üzerine Gelince Önizleme, `Trade ↗` & Tek Tık `Hideout`**: İlan satırlarının üzerine geldiğinizde odağı oyundan çalmayan PoE 2 önizlemesi (`P#`/`S#` tier'ları, ikon, soketler, Gold ücret, satıcı adı) açılır; **`Trade ↗`** ve **`Hideout` / `Fısıltı`** butonlarıyla tek tıkla işlem yapılır.

<div align="center">
<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/tr/overlay_rare.png" alt="Rare Yay Fiyat Overlay Önizlemesi" width="400"/>
      <br/>
      <sub><b>Nadir Eşya Overlay'i:</b> Q20 DPS özeti, mod tier'ları (<code>P T1</code>/<code>P T2</code>), <code>&lt; | = | &gt;</code> anahtarları ve satır içi <code>Trade ↗</code> / <code>Hideout</code> butonlu canlı ilan tablosu.</sub>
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
<sub><b>Üzerine Gelince Eşya Önizleme:</b> İlan satırının üzerine gelince açılan, odağı oyundan çalmayan PoE 2 tooltip önizlemesi (<code>P#</code>/<code>S#</code> tier, renkli statlar, soketler &amp; Gold ücret).</sub>
</div>

### 2. Anlık Ekonomi Fiyatları & Stack Hesaplayıcı
- **Tek Tuşla Ekonomi Özeti**: Rune, Soul Core, Currency, Fragment, Essence veya Unique üzerinde **`Ctrl + D`** yaptığınızda birim Exalted fiyatını, yığın toplamını (`5x Toplam = 31.7 Ex`), Divine/Chaos karşılığını ve 7 günlük trend grafiğini gösterir.
- **Tanımsız (Unidentified) Unique'ler**: Aynı taban eşyaya sahip olası tüm Unique'leri ve Exalted fiyat aralıklarını tablo halinde listeler.

<div align="center">
  <img src="docs/images/tr/overlay_rune.png" alt="Adept Rune Stack Overlay Önizlemesi" width="480"/>
  <br/>
  <sub><b>Ekonomi Overlay'i:</b> Canlı Exalted fiyatı, stack toplamı, 7 günlük trend ve tek tıkla <code>~b/o</code> notu kopyalama.</sub>
</div>

### 3. Ekipman Paperdoll, Yükseltme Bul & Build Profili (`PoB2 / .build`)
- **Paperdoll & Slot Bazlı Profil**: Ekipmanlarınızı görsel olarak yönetin, `Ctrl + C` (veya overlay'deki **Daha İyisini Bul**) ile kaydedin; **Maks. Bütçe**, **Maks. Lv**, **Min. Gelişim**, **Eşya / Silah Adı** otomatik tamamlama ve çift modlu **Özel Affix/Suffix Arama Stüdyosu** ile filtreleyin.
- **Build Profili & PoB2 / `.build` İçe Aktarım**: 6 başlangıç önayarı (`Deadeye Lightning`, `Titan Slam`, `Witch Minions`, `Stormweaver ES`, `Invoker Crit`, `Custom`), **PoB2** kodu ve `.build` dosyası desteği (3 silah seti, `-60%` Elemental direnç cezası, `0%` Kaos cezası), takılı eşyalardan senkronizasyon ve **Yükseltme Bul** / overlay içinde canlı cap/req/Spirit kontrolü.
- **Artı / Eksi Kıyaslama Tablosu + Önizleme & Hideout**: Adayları puanlayıp cap-break uyarılarını, önizlemeleri ve tek tık **`Trade ↗`** / **`Hideout`** butonlarını sunar.

<div align="center">
  <img src="docs/images/tr/dashboard_upgrade.png" alt="Yükseltme Bul Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Yükseltme Bul Paneli:</b> Bütçe, seviye ve build cap sınırı belirleyin, <code>Grants Skill: Parry</code> gibi becerileri koruyun, adayları önizleyip tek tıkla <code>Trade ↗</code> veya <code>Hideout</code> butonlarını kullanın.</sub>
</div>

### 4. Dükkanım, Depo Heatmap, Reprice Ladder & Satış Kâr Defteri (`Dükkanım`)
- **Oyun İçi Anlık İlan Kıyaslama (`Ctrl + D`)**: `Note: ~price / ~b/o` fiyatınızı piyasa medyanına göre (**Çok Düşük! / Düşük / İdeal / Biraz Pahalı / Çok Pahalı**) değerlendirir.
- **Toplu Denetim, Depo Vurgulama & Heatmap + Reprice Ladder**: Tüm aktif ilanları sekme bazında tarar (`OyuncuAdi#1234`), oyun içi **Depo/Merchant Vurgulama & Heatmap** çizer ve bayat (`48s+`) ilanlar için kademeli **Reprice Ladder** fiyat önerileri üretir.
- **Satış Kâr Defteri (Profit Ledger)**: SHA-256 içerik parmak izi ile fiyat değiştirilen/taşınan ilanların yanlışlıkla satıldı sayılmasını önler (`500` satış geçmişi), **Bugün / 7 Gün / Lig / Net Kâr / Ort. Satış Süresi** metriklerini Ex & Div cinsinden hesaplar, düzenlenebilir **Craft Maliyeti (Ex)** alanı sunar ve gerçekleşen kârı **Oturum Takibi**ne aktarır.

<div align="center">
  <img src="docs/images/tr/dashboard_shop.png" alt="Dükkanım Satış Takibi Sekmesi" width="840"/>
  <br/>
  <sub><b>Dükkanım Kontrol Paneli:</b> Satış sekmelerini tarayın, Depo Heatmap &amp; Reprice Ladder önerilerini görün ve Satış Defterinde net kârı izleyin.</sub>
  <br/><br/>
  <img src="docs/images/tr/overlay_shop_compare.png" alt="Kendi İlan Fiyatını Piyasa ile Kıyaslama" width="400"/>
  <br/>
  <sub><b>Anlık Fiyat Kıyaslama Şeridi:</b> Kendi ilan fiyatınız (<code>95.0 Ex</code>) ile piyasa medyanı arasındaki fark anında vurgulanır.</sub>
</div>

### 5. Piyasa Gezgini & Kişiselleştirilebilir Arayüz
- **Canlı Piyasa Gezgini**: Currency, Rune, Soul Core, Fragment, Essence, Omen, Abyss ve Unique kategorilerinde arama yapın; Exalted/Divine/Chaos değerlerini ve 7 günlük değişimleri tek tabloda takip edin.
- **Sürükle-Bırak Kolonlar & Düzeni Sıfırla**: Tablo sütunları, panel bölücüleri ve pencere boyutları otomatik hatırlanır, tek tıkla **Düzeni Sıfırla** ile geri alınır.

<div align="center">
  <img src="docs/images/tr/dashboard_market.png" alt="Piyasa Gezgini Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Piyasa Gezgini:</b> Canlı Divine/Chaos/Exalted kurları ve filtrelenebilir PoE 2 piyasa listesi.</sub>
</div>

### 6. Craft Önerisi — Craft EV & Waystone/Tablet Derecelendirme
- **Otomatik Slot & Mod Analizi**: Açık Prefix/Suffix yuvalarını, eksik Quality (`%20`), boş Rune soketi ve **açılmamış Desecrated Mod** (`Well of Souls`) durumunu (`Sanctified` / `Corrupted` kilitleri dahil) inceler.
- **Craft EV & Risk Uyarıları**: `Normal / Greater (ilvl 35+) / Perfect (ilvl 50+) Exalted Orb` ve güncel PoE 2 Omen seçeneklerini canlı fiyatlarla karşılaştırır (yayınlanmamış/Desecrated ağırlıkları dürüstçe `Est./?` olarak işaretler); `Chaos`/`Annul`/`Vaal` ve düşük `ilvl <= 35` yükseltme risklerini uyarır; **Waystone & Precursor Tablet** için özel juice/güvenlik derecelendirmesi (`Exalt / Desecrate / Vaal / Run As-Is / Bulk-Sell`, T15–T16 ve 4-mod Corrupted Nexus dahil) sunar.

<div align="center">
  <img src="docs/images/tr/dashboard_craft.png" alt="Craft Önerisi Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Craft Önerisi Paneli:</b> Açık Prefix/Suffix sayısı, Craft EV karşılaştırması, Waystone/Tablet derecelendirmesi, Well of Souls algılama ve canlı currency maliyetleri.</sub>
</div>

### 7. 250 Karakter RegEx Oluşturucu, Jackpot Uyarıları & Hızlı Yanıtlar
- **RegEx Oluşturucu (`RegEx`)**: Satıcı ve depo aramaları için tehlike/ganimet çiplerinden oyun içi **250 karakter** sınırına uyan RegEx dizeleri üretir (**Build Önayarı** ile tek tık senkronize).
- **Jackpot Uyarıları & İsteğe Bağlı Hızlı Yanıtlar**: Değerli düşüş/mesajlarda sesli-görsel uyarı verir ve tamamen kullanıcı kontrollü (opt-in) hızlı yanıt şablonları sunar.

### 8. `Client.txt` Oturum Takibi, `F5` Hideout, Oyun Üstü Panel (`F9`) & Mini-HUD
- **Oturum Takibi (`Oturum`)**: `Client.txt` dosyasını bayt-offset ile artımlı okur (EN/TR + bölge-ID yedeği, log döndürme güvenli, portal dönüşünde çift sayım korumalı) ve **Aktif Harita Süresi, Harita/sa, Div/sa, Hideout %, Ölüm, Seviye** istatistiklerini gösterir.
- **Oyun Üstü Kontrol Paneli (`F9` / `Esc`) & Yüzer Mini-HUD**: **`F9`** ile paneli oyunun üzerine açın; **Mini Bar** üzerinde isteğe bağlı canlı Session Mini-HUD çipleri (`1 Div`, `Harita süresi`, `Harita/sa`, `Son satış`) görüntülenir.
- **`F5` Hideout / Kasaba Kısayolu**: Tek tuşla `/hideout` gönderir ve `Client.txt` üzerinden son kasaba bilgisini sağlar.

<div align="center">
  <img src="docs/images/tr/ingame_dock.png" alt="Oyun İçi Yüzer Hızlı Çubuk Önizlemesi" width="520"/>
  <br/>
  <sub><b>Oyun İçi Hızlı Çubuk:</b> PoE 2 üzerindeyken otomatik belirir — tek tıkla sekmeler, <code>F9</code> geçişi ve isteğe bağlı Session Mini-HUD.</sub>
</div>

### 9. Canlı Çoklu Dil Desteği (`Türkçe / English / 简体中文`)
- **Ayarlar → `Dil / Language / 语言`** menüsünden **Türkçe (varsayılan)**, **English** ve **简体中文** arasında yeniden başlatma gerekmeden anlık geçiş yapabilirsiniz.

<div align="center">
  <img src="docs/images/tr/dashboard_settings.png" alt="Çoklu Dil Ayarlar Sekmesi Önizlemesi" width="840"/>
  <br/>
  <sub><b>Ayarlar Sekmesi:</b> Canlı dil seçici, kısayollar, <code>Client.txt</code> yolu, Session Mini-HUD anahtarı, saydamlık ayarları ve hesap/lig yapılandırması.</sub>
</div>

---

## 🚀 Windows Kurulum ve Hızlı Başlangıç

> [!IMPORTANT]
> Path of Exile 2 görüntü ayarını **Windowed Fullscreen (Kenarlıksız Tam Ekran)** veya **Windowed** yapın. Normal Fullscreen modunda hiçbir overlay penceresi oyunun üstünde görünmez.

### Seçenek 1: Windows Kurulum Sihirbazı (`Setup.exe` — Önerilen)
1. [GitHub Releases](https://github.com/akinba/poe2-exalt-overlay/releases/latest) sayfasından güncel **`PoE2-Exalt-Overlay-Setup.exe`** dosyasını indirin.
2. Yönetici izni (UAC) istemeden `%LOCALAPPDATA%\Programs\PoE2 Exalt Overlay` dizinine kurulur (UPX'siz temiz `--onedir` + Inno Setup yapısı).
3. Eşya üzerinde **`Ctrl + D`**, tüm sekmeler için **`F9`**, Hideout için **`F5`** tuşuna basın.
4. **Otomatik Güncelleyici & Yenilikler**: Açılışta (veya **Ayarlar → Güncellemeleri Kontrol Et**) `SHA256SUMS.txt` doğrulamasıyla yeni sürümü kurup yeniden başlatır ve **Yenilikler & Düzeltmeler** özetini gösterir.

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

## 🛡️ GGG Kuralları (ToS) ve Opsiyonel `POESESSID`

- **Tam ToS Uyumu**: Her kısayol basışında yalnızca tek bir kopyalama eylemi (`Ctrl+Alt+C`, gerekirse `Ctrl+C`) gönderilir. Oyun belleği okunmaz, istemci dosyalarına dokunulmaz, otomatik tıklama veya kontrolsüz makro yapılmaz. Hızlı yanıtlar ve `/hideout` tamamen kullanıcı tetiklemelidir (opt-in).
- **Akıllı Hız Limiti (Rate Limit) Koruması**: GGG `X-Rate-Limit-Ip` başlıklarını okur, güvenlik payı bırakır ve Trade2 HTTP hatalarının sunucu nedenini anlaşılır şekilde gösterir.
- **Opsiyonel `POESESSID`**: Varsayılan olarak çerez gerekmeden çalışır. `HTTP 403` durumunda **"Trade Sitesinde Aç ↗"** butonunu kullanabilir veya **Ayarlar**'dan kendi `POESESSID` çerezinizi yalnızca yerel diskinizde saklayabilirsiniz.

## 🧪 Geliştirici Testleri

```bash
pytest -v
```

*(Linux/headless ortamda arayüz testleri için `QT_QPA_PLATFORM=offscreen pytest -v` kullanın.)*

## 🔒 Güvenlik, Doğrulama ve Lisans

- **Açık Kaynak & MIT Lisansı**: Proje [MIT License](LICENSE) ile yayınlanmıştır; kaynak kodunu inceleyebilir veya `build_exe.bat` ile kendi `.exe` dosyanı derleyebilirsin.
- **Temiz Paketleme**: Antivirüs yanlış uyarılarını azaltmak için PyInstaller `--onedir` (**UPX sıkıştırması olmadan**) kullanılır.
- **İndirmeyi Doğrula (`SHA256SUMS.txt`)**: Her sürümde `SHA256SUMS.txt` dosyası yer alır. Windows PowerShell üzerinden kurulum dosyasını doğrulayabilirsin:
  ```powershell
  Get-FileHash .\PoE2-Exalt-Overlay-Setup.exe -Algorithm SHA256
  ```
- **VirusTotal & Windows SmartScreen**: Kod imzasız açık kaynak kurulum dosyalarında Windows SmartScreen uyarısı çıkabilir (*Ek bilgi → Yine de çalıştır*). Dilersen `.exe` dosyasını veya SHA-256 özetini [VirusTotal](https://www.virustotal.com/) üzerinde bağımsız olarak kontrol edebilirsin.
- **Soru, Öneri ve Geri Bildirim**: [GitHub Discussions](https://github.com/akinba/poe2-exalt-overlay/discussions) sayfasına yazabilir veya [Issue](https://github.com/akinba/poe2-exalt-overlay/issues) açabilirsin. İşine yaradıysa GitHub'da ⭐ **Star** vermen diğer PoE 2 oyuncularının uygulamayı bulmasına yardımcı olur!

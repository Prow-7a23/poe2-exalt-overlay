# PoE2 Exalt Overlay

**Path of Exile 2** için oyun içi **Exalted Orb** odaklı anlık fiyat sorgulama (price-check) overlay ve piyasa gezgini uygulaması.

Silah, zırh, takı, **Rune**, **Soul Core**, Currency, Fragment, Essence, Omen ve Unique eşyaların değerini **Exalted Orb** cinsinden (Divine & Chaos çapraz kurlarıyla birlikte) doğrudan oyun üzerinde gösterir.

---

## Özellikler

- **Hibrit Fiyatlandırma Motoru**:
  - **Rune, Soul Core, Currency, Fragment, Essence, Omen, Unique**: `poe.ninja` PoE 2 Economy API üzerinden anlık Exalted Orb fiyatı, 7 günlük trend grafiği (sparkline) ve stack toplamı (`5x = ... Exalted`).
  - **Rare / Magic Silah, Zırh ve Takılar**: Eşyanın tüm modlarını, tier bilgilerini (`P T2`, `S T1`), **Q20 projeksiyonlu DPS** (`pDPS`, `eDPS`, `Total DPS`) ve savunma değerlerini (`Armour`, `Evasion`, `Energy Shield`, `Spirit`) ayrıştırır. Önemli modları otomatik seçer ve resmi `/api/trade2` üzerinden canlı Exalted ilanlarını çeker.
  - **Tanımsız (Unidentified) Unique'ler**: Aynı taban eşyaya sahip olası tüm Unique'leri ve Exalted fiyat aralıklarını listeler.
- **Oyun İçi Overlay & Kontrol Paneli**:
  - **Windowed Fullscreen** modunda oyun üstünde açılan, sürüklenebilir, yarı saydam, koyu obsidian + Exalted Altın temalı arayüz.
  - Sistem tepsisi (Tray) simgesinden erişilen Kontrol Paneli: **Piyasa Gezgini**, **Test & Pano Sorgula**, **Geçmiş** ve **Ayarlar**.
- **Akıllı Hız Limiti (Rate Limit) Koruması**: GGG Trade2 API limit başlıklarını (`X-Rate-Limit-Ip`) okur, her pencerede güvenlik payı bırakır ve ban/engel riskine karşı beklenmesi gereken süreyi Türkçe bildirir.

---

## Windows Kurulum ve Hızlı Başlangıç

### Gereksinimler
- Windows 10 / 11
- [Python 3.11 veya 3.12+](https://www.python.org/downloads/) (Kurulumda *"Add Python to PATH"* seçeneğini işaretleyin)
- Path of Exile 2 görüntü ayarını **Windowed Fullscreen (Kenarlıksız Tam Ekran)** veya **Windowed** yapın *(Normal Fullscreen modunda hiçbir overlay penceresi oyunun üstünde görünmez)*.

### 1. Tek Tıkla Çalıştırma
Klasördeki `setup_and_run.bat` dosyasına çift tıklayın:
- Otomatik olarak `.venv` sanal ortamını oluşturur,
- `PySide6` ve `httpx` paketlerini kurar,
- Uygulamayı ve sistem tepsisi (tray) kontrol panelini başlatır.

### 2. Tek Dosya `.exe` Oluşturma (İsteğe Bağlı)
Kendi bilgisayarınızda taşınabilir tek bir `.exe` üretmek için `build_exe.bat` dosyasına çift tıklayın:
- Çıktı: `dist\PoE2-Exalt-Overlay.exe`
- Alternatif olarak GitHub'a yüklediğinizde `.github/workflows/build-windows.yml` iş akışı Windows üzerinde otomatik `.exe` derler.

---

## Kısayollar

| Kısayol | İşlev |
| :--- | :--- |
| **`Ctrl + D`** | Oyun içinde farenin altındaki eşyayı kopyalar ve fiyat overlay'ini açar. (Oyun aktif değilse panodaki son metni sorgular.) |
| **`Ctrl + Alt + D`** | Eşya için oluşturulan filtrelerle resmi `pathofexile.com/trade2` aramasını doğrudan tarayıcıda açar. |
| **`Ctrl + Shift + D`** | Hızlı Arama modunda overlay'i açar (oyundan çıkmadan Rune/Unique ismi yazarak Exalted fiyatına bakabilirsiniz). |
| **`Esc`** | Açık overlay penceresini kapatır ve odağı oyuna geri verir. |

---

## GGG Kuralları (ToS) ve `POESESSID` Hakkında

- **GGG Geliştirici Kurallarına Tam Uyum**:
  - Tek kısayol basışında yalnızca tek bir kopyalama eylemi (`Ctrl+Alt+C`, gerekirse `Ctrl+C`) gönderilir.
  - Oyun belleği okunmaz, istemci dosyalarına müdahale edilmez, otomatik tıklama/makro yapılmaz.
- **Opsiyonel `POESESSID`**:
  - Varsayılan olarak oturum çerezi gerekmeden çalışır (`poe.ninja` + anonim Trade2 aramaları + resmi Trade2 tarayıcı linki).
  - Eğer GGG/Cloudflare IP adresinizde canlı `/api/trade2` sorgularını kısıtlar (`HTTP 403`) ise, **"Resmi Trade Sitesinde Aç ↗"** butonunu kullanabilir veya **Ayarlar** sekmesinden tarayıcınızdaki `POESESSID` çerezini yerel olarak ekleyebilirsiniz. Çerez yalnızca yerel ayar dosyanızda tutulur ve asla loglanmaz.

---

## Geliştirici Testleri

```bash
pytest -v
```
Linux/headless ortamda arayüz testleri için `QT_QPA_PLATFORM=offscreen` kullanılır.

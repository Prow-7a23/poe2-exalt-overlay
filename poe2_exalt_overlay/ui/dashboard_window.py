"""Kontrol Paneli penceresi: Piyasa Gezgini, Test/Pano Sorgulama, Geçmiş ve Ayarlar."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..economy_client import ALL_EXCHANGE_CATEGORIES, ALL_STASH_CATEGORIES, CATEGORY_LABELS_TR
from ..models import (
    CurrencyRates,
    EconomyQuote,
    ShopItemAudit,
    ShopScanResult,
    SoldShopEvent,
)
from ..samples import SAMPLES
from .theme import create_exalt_icon, format_b_o, format_divine, format_exalted


_VERDICT_COLORS: dict[str, str] = {
    "very_low": "#F46060",
    "low": "#F39C4F",
    "fair": "#3DDC84",
    "high": "#6EA8FE",
    "very_high": "#D17CF2",
    "stale": "#E6B84C",
    "pending": "#8E97AD",
}


class DashboardWindow(QMainWindow):
    """Sistem tepsisinden veya başlangıçta açılan yönetim penceresi."""

    refresh_requested = Signal(bool)  # include_all_categories
    check_text_requested = Signal(str)
    open_quote_requested = Signal(object)
    open_trade_url_requested = Signal(str)
    market_filter_changed = Signal(str, str, bool)  # query, category, include_all
    settings_saved = Signal(dict)

    shop_scan_requested = Signal(str)
    shop_audit_item_requested = Signal(object)
    shop_batch_audit_requested = Signal(list)
    shop_batch_stop_requested = Signal()
    shop_open_overlay_requested = Signal(object)
    shop_open_site_requested = Signal(str)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._market_rows: list[EconomyQuote] = []
        self._history_entries: list[dict] = []
        self._shop_scan_result: ShopScanResult | None = None
        self._filtered_shop_items: list[ShopItemAudit] = []
        self._shop_batch_running: bool = False

        self.setWindowTitle("PoE2 Exalt Overlay — Kontrol Paneli")
        self.setWindowIcon(create_exalt_icon())
        self.resize(1020, 700)

        self._build_ui()
        self.load_config_into_ui(config)

    def _make_kpi_card(self, caption: str, initial_val: str, color: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("SurfaceCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(2)
        cap = QLabel(caption)
        cap.setStyleSheet("color:#8E97AD;font-size:11px;background:transparent;")
        val = QLabel(initial_val)
        val.setStyleSheet(f"color:{color};font-size:15px;font-weight:700;background:transparent;")
        lay.addWidget(cap)
        lay.addWidget(val)
        return card, val

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(14, 12, 14, 12)
        main_lay.setSpacing(10)

        # Üst başlık
        hdr = QFrame()
        hdr.setObjectName("GoldCard")
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(14, 10, 14, 10)
        hdr_lay.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(create_exalt_icon(36).pixmap(36, 36))
        icon_lbl.setStyleSheet("background:transparent;")
        hdr_lay.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        t_lbl = QLabel("PoE2 Exalt Overlay")
        t_lbl.setStyleSheet("font-size:16px;font-weight:700;color:#F3CA63;background:transparent;")
        self.ticker_lbl = QLabel("Piyasa verisi yükleniyor...")
        self.ticker_lbl.setStyleSheet("color:#B5BED4;font-size:12px;background:transparent;")
        title_box.addWidget(t_lbl)
        title_box.addWidget(self.ticker_lbl)
        hdr_lay.addLayout(title_box, 1)

        self.league_badge = QLabel("Lig: —")
        self.league_badge.setObjectName("GoldPill")
        hdr_lay.addWidget(self.league_badge)

        self.refresh_btn = QPushButton("Verileri Yenile")
        self.refresh_btn.setObjectName("GoldButton")
        self.refresh_btn.clicked.connect(lambda: self.refresh_requested.emit(self.all_cats_chk.isChecked()))
        hdr_lay.addWidget(self.refresh_btn)

        main_lay.addWidget(hdr)

        # Sekmeler
        self.tabs = QTabWidget()
        main_lay.addWidget(self.tabs, 1)

        # --- Sekme 1: Piyasa Gezgini ---
        market_tab = QWidget()
        m_lay = QVBoxLayout(market_tab)
        m_lay.setContentsMargins(10, 10, 10, 10)
        m_lay.setSpacing(8)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)

        self.cat_combo = QComboBox()
        self.cat_combo.addItem("Tüm Kategoriler", "ALL")
        for cat in ALL_EXCHANGE_CATEGORIES + ALL_STASH_CATEGORIES:
            self.cat_combo.addItem(CATEGORY_LABELS_TR.get(cat, cat), cat)
        self.cat_combo.currentIndexChanged.connect(self._emit_market_filter)
        ctrl_row.addWidget(self.cat_combo)

        self.market_search = QLineEdit()
        self.market_search.setPlaceholderText("Eşya, Rune, Soul Core veya Unique ara...")
        self.market_search.textChanged.connect(self._emit_market_filter)
        ctrl_row.addWidget(self.market_search, 1)

        self.all_cats_chk = QCheckBox("Tüm Ek Kategoriler")
        self.all_cats_chk.setToolTip("Uncut Gem'ler, Expedition, Abyss, Tabletler dahil")
        self.all_cats_chk.toggled.connect(self._emit_market_filter)
        ctrl_row.addWidget(self.all_cats_chk)

        self.show_overlay_btn = QPushButton("Overlay'de Göster")
        self.show_overlay_btn.clicked.connect(self._open_selected_market_row)
        ctrl_row.addWidget(self.show_overlay_btn)

        m_lay.addLayout(ctrl_row)

        self.market_table = QTableWidget(0, 7)
        self.market_table.setHorizontalHeaderLabels([
            "Eşya", "Kategori", "Exalted", "Divine", "Chaos", "7 Gün", "Hacim / İlan"
        ])
        self.market_table.setAlternatingRowColors(True)
        self.market_table.verticalHeader().setVisible(False)
        self.market_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.market_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.market_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 7):
            self.market_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.market_table.cellDoubleClicked.connect(lambda r, _c: self._open_market_row(r))
        m_lay.addWidget(self.market_table, 1)

        self.tabs.addTab(market_tab, "Piyasa Gezgini")

        # --- Sekme 2: Dükkanım (Satış Takibi) ---
        shop_tab = QWidget()
        sh_lay = QVBoxLayout(shop_tab)
        sh_lay.setContentsMargins(10, 10, 10, 10)
        sh_lay.setSpacing(8)

        shop_ctrl = QHBoxLayout()
        shop_ctrl.setSpacing(8)
        acct_lbl = QLabel("PoE Hesap Adı:")
        acct_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        shop_ctrl.addWidget(acct_lbl)

        self.shop_account_edit = QLineEdit()
        self.shop_account_edit.setPlaceholderText("Örn: OyuncuAdi#1234 (Trade profilindeki #etiket ile)")
        self.shop_account_edit.setMinimumWidth(220)
        self.shop_account_edit.textChanged.connect(self._sync_shop_to_settings_account)
        shop_ctrl.addWidget(self.shop_account_edit, 1)

        self.shop_scan_btn = QPushButton("Dükkanımı Tara")
        self.shop_scan_btn.setObjectName("GoldButton")
        self.shop_scan_btn.clicked.connect(self._on_scan_shop_clicked)
        shop_ctrl.addWidget(self.shop_scan_btn)

        self.shop_batch_btn = QPushButton("Rare'ları Kıyasla")
        self.shop_batch_btn.setToolTip("Henüz piyasası çekilmemiş Rare eşyaları Trade2 API hız sınırına uyarak sırayla kıyaslar")
        self.shop_batch_btn.clicked.connect(self._on_batch_audit_clicked)
        shop_ctrl.addWidget(self.shop_batch_btn)

        self.shop_tab_combo = QComboBox()
        self.shop_tab_combo.addItem("Tüm Sekmeler", "ALL")
        self.shop_tab_combo.currentIndexChanged.connect(self._render_shop_table)
        shop_ctrl.addWidget(self.shop_tab_combo)

        self.shop_site_btn = QPushButton("Sitede Aç ↗")
        self.shop_site_btn.clicked.connect(
            lambda: self.shop_open_site_requested.emit(self.shop_account_edit.text().strip())
        )
        shop_ctrl.addWidget(self.shop_site_btn)
        sh_lay.addLayout(shop_ctrl)

        # KPI Özet Şeridi
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        c1, self.kpi_total_val = self._make_kpi_card("Aktif İlan & Toplam Değer", "0 ilan · —", "#F3CA63")
        c2, self.kpi_under_val = self._make_kpi_card("Ucuza Koyulanlar", "0 ilan", "#F46060")
        c3, self.kpi_over_val = self._make_kpi_card("Pahalı / Bayat İlanlar", "0 ilan", "#D17CF2")
        c4, self.kpi_sold_val = self._make_kpi_card("Son Satılanlar", "0 satış", "#3DDC84")
        for c in (c1, c2, c3, c4):
            kpi_row.addWidget(c, 1)
        sh_lay.addLayout(kpi_row)

        # Bilgilendirme / Uyarı / Hata şeridi
        self.shop_status_banner = QFrame()
        self.shop_status_banner.setObjectName("WarningBanner")
        ssb_lay = QHBoxLayout(self.shop_status_banner)
        ssb_lay.setContentsMargins(10, 6, 10, 6)
        self.shop_status_lbl = QLabel(
            "İpucu: Hesap adınızı (#1234 dahil) girip 'Dükkanımı Tara'ya basın veya oyun içinde Merchant Shop "
            "eşyasının üzerinde Ctrl+D yaparak 'Senin Fiyatın vs Piyasa' kıyaslamasını anında görün."
        )
        self.shop_status_lbl.setWordWrap(True)
        self.shop_status_lbl.setStyleSheet("color:#F3CA63;background:transparent;font-size:11px;")
        ssb_lay.addWidget(self.shop_status_lbl)
        sh_lay.addWidget(self.shop_status_banner)

        # Ana Dükkan Tablosu
        self.shop_table = QTableWidget(0, 8)
        self.shop_table.setHorizontalHeaderLabels([
            "Sekme", "Eşya", "Koyduğun", "Piyasa (Ex)", "Fark", "Durum", "Süre", "Önerilen"
        ])
        self.shop_table.setAlternatingRowColors(True)
        self.shop_table.verticalHeader().setVisible(False)
        self.shop_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.shop_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.shop_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in (0, 2, 3, 4, 5, 6, 7):
            self.shop_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.shop_table.cellDoubleClicked.connect(lambda r, _c: self._open_shop_row_overlay(r))
        sh_lay.addWidget(self.shop_table, 1)

        # Satır Aksiyon Çubuğu
        shop_act = QHBoxLayout()
        shop_act.setSpacing(8)
        self.shop_compare_row_btn = QPushButton("Seçiliyi Kıyasla (Trade2)")
        self.shop_compare_row_btn.clicked.connect(self._compare_selected_shop_row)
        shop_act.addWidget(self.shop_compare_row_btn)

        self.shop_overlay_row_btn = QPushButton("Overlay'de Aç && Mod Seç")
        self.shop_overlay_row_btn.clicked.connect(self._open_selected_shop_overlay)
        shop_act.addWidget(self.shop_overlay_row_btn)

        self.shop_copy_bo_btn = QPushButton("Önerilen ~b/o Kopyala")
        self.shop_copy_bo_btn.clicked.connect(self._copy_selected_shop_suggested)
        shop_act.addWidget(self.shop_copy_bo_btn)

        self.shop_open_item_trade_btn = QPushButton("Benzer İlanlar ↗")
        self.shop_open_item_trade_btn.clicked.connect(self._open_selected_shop_item_trade)
        shop_act.addWidget(self.shop_open_item_trade_btn)

        shop_act.addStretch(1)
        hint_lbl = QLabel("Çift tıkla: Overlay'de aç")
        hint_lbl.setStyleSheet("color:#8E97AD;font-size:11px;background:transparent;")
        shop_act.addWidget(hint_lbl)
        sh_lay.addLayout(shop_act)

        # Satılan / Kalkan Eşyalar Bölümü
        sold_hdr = QLabel("Son Satılan / Dükkanınızdan Kalkan Eşyalar (Tarama Karşılaştırması)")
        sold_hdr.setStyleSheet("color:#CFD6E6;font-size:12px;font-weight:700;background:transparent;padding-top:2px;")
        sh_lay.addWidget(sold_hdr)

        self.sold_table = QTableWidget(0, 5)
        self.sold_table.setHorizontalHeaderLabels([
            "Eşya", "Sekme", "Liste Fiyatı", "Süre", "Satış Hızı Yorumu"
        ])
        self.sold_table.setAlternatingRowColors(True)
        self.sold_table.verticalHeader().setVisible(False)
        self.sold_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sold_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sold_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.sold_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.sold_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.sold_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.sold_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.sold_table.setFixedHeight(112)
        sh_lay.addWidget(self.sold_table)

        self.tabs.addTab(shop_tab, "Dükkanım (Satış Takibi)")

        # --- Sekme 3: Test & Pano Sorgula ---
        test_tab = QWidget()
        t_lay = QVBoxLayout(test_tab)
        t_lay.setContentsMargins(10, 10, 10, 10)
        t_lay.setSpacing(8)

        sample_info = QLabel("Örnek Path of Exile 2 eşyalarından birini seçin veya oyundan Ctrl+C metni yapıştırın:")
        sample_info.setStyleSheet("color:#B5BED4;background:transparent;")
        t_lay.addWidget(sample_info)

        btn_grid = QGridLayout()
        btn_grid.setSpacing(6)
        for i, (label, (_slug, text)) in enumerate(SAMPLES.items()):
            b = QPushButton(label)
            b.clicked.connect(lambda _chk=False, txt=text: self._load_sample(txt))
            btn_grid.addWidget(b, i // 3, i % 3)
        t_lay.addLayout(btn_grid)

        self.item_text_edit = QPlainTextEdit()
        self.item_text_edit.setPlaceholderText("Path of Exile 2 eşya metnini buraya yapıştırın (Ctrl+C / Ctrl+Alt+C)...")
        t_lay.addWidget(self.item_text_edit, 1)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        paste_btn = QPushButton("Panodan Yapıştır && Sorgula")
        paste_btn.clicked.connect(self._paste_and_check)
        act_row.addWidget(paste_btn)

        check_btn = QPushButton("Fiyatı Sorgula (Overlay Aç)")
        check_btn.setObjectName("GoldButton")
        check_btn.clicked.connect(self._check_editor_text)
        act_row.addWidget(check_btn)
        act_row.addStretch(1)
        t_lay.addLayout(act_row)

        self.tabs.addTab(test_tab, "Test && Pano Sorgula")

        # --- Sekme 4: Geçmiş ---
        hist_tab = QWidget()
        h_lay = QVBoxLayout(hist_tab)
        h_lay.setContentsMargins(10, 10, 10, 10)
        h_lay.setSpacing(8)

        self.hist_table = QTableWidget(0, 5)
        self.hist_table.setHorizontalHeaderLabels(["Zaman", "Eşya", "Tür", "Exalted", "Lig"])
        self.hist_table.setAlternatingRowColors(True)
        self.hist_table.verticalHeader().setVisible(False)
        self.hist_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.hist_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.hist_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in (0, 2, 3, 4):
            self.hist_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.hist_table.cellDoubleClicked.connect(self._on_history_double_click)
        h_lay.addWidget(self.hist_table, 1)

        self.tabs.addTab(hist_tab, "Geçmiş")

        # --- Sekme 5: Ayarlar ---
        settings_tab = QWidget()
        s_lay = QVBoxLayout(settings_tab)
        s_lay.setContentsMargins(14, 12, 14, 12)
        s_lay.setSpacing(10)

        warn_box = QFrame()
        warn_box.setObjectName("WarningBanner")
        wb_lay = QVBoxLayout(warn_box)
        wb_lay.setContentsMargins(10, 8, 10, 8)
        wb_lbl = QLabel(
            "Önemli Windows Notu: Oyun içi overlay penceresinin Path of Exile 2 üzerinde görünebilmesi için "
            "oyunu Graphics ayarlarından 'Windowed Fullscreen' (Kenarlıksız Tam Ekran) modunda çalıştırın."
        )
        wb_lbl.setWordWrap(True)
        wb_lbl.setStyleSheet("color:#F3CA63;background:transparent;")
        wb_lay.addWidget(wb_lbl)
        s_lay.addWidget(warn_box)

        form = QFormLayout()
        form.setSpacing(10)

        self.league_combo = QComboBox()
        self.league_combo.addItem("Otomatik (Güncel Challenge Ligi)", "auto")
        form.addRow("Lig:", self.league_combo)

        self.hk_check_edit = QLineEdit()
        self.hk_trade_edit = QLineEdit()
        self.hk_quick_edit = QLineEdit()
        form.addRow("Fiyat Sorgulama Kısayolu:", self.hk_check_edit)
        form.addRow("Tarayıcıda Trade Aç Kısayolu:", self.hk_trade_edit)
        form.addRow("Hızlı Arama Kısayolu:", self.hk_quick_edit)

        op_row = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(45, 100)
        self.opacity_val_lbl = QLabel("94%")
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_val_lbl.setText(f"{v}%"))
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_val_lbl)
        form.addRow("Overlay Saydamlığı:", op_row)

        self.instant_only_chk = QCheckBox("Trade2 aramalarında varsayılan olarak sadece Anında Alım (Instant Buyout) göster")
        form.addRow("Ticaret Tipi:", self.instant_only_chk)

        self.roll_ratio_spin = QDoubleSpinBox()
        self.roll_ratio_spin.setRange(50.0, 100.0)
        self.roll_ratio_spin.setSuffix("%")
        self.roll_ratio_spin.setDecimals(0)
        form.addRow("Otomatik Min Mod Oranı:", self.roll_ratio_spin)

        self.account_name_edit = QLineEdit()
        self.account_name_edit.setPlaceholderText("Örn: OyuncuAdi#1234 — Dükkanım (Satış Takibi) için")
        self.account_name_edit.textChanged.connect(self._sync_settings_to_shop_account)
        form.addRow("PoE Hesap Adı:", self.account_name_edit)

        self.poesessid_edit = QLineEdit()
        self.poesessid_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.poesessid_edit.setPlaceholderText("Opsiyonel — Yalnızca HTTP 403 kısıtlaması yaşarsanız girin")
        form.addRow("POESESSID (Opsiyonel):", self.poesessid_edit)

        self.show_start_chk = QCheckBox("Uygulama açıldığında Kontrol Panelini göster")
        form.addRow("Başlangıç:", self.show_start_chk)

        s_lay.addLayout(form)

        save_row = QHBoxLayout()
        self.save_btn = QPushButton("Ayarları Kaydet")
        self.save_btn.setObjectName("GoldButton")
        self.save_btn.clicked.connect(self._save_settings)
        self.save_status_lbl = QLabel("")
        self.save_status_lbl.setStyleSheet("color:#3DDC84;background:transparent;")
        save_row.addWidget(self.save_btn)
        save_row.addWidget(self.save_status_lbl)
        save_row.addStretch(1)
        s_lay.addLayout(save_row)
        s_lay.addStretch(1)

        self.tabs.addTab(settings_tab, "Ayarlar")

    def _sync_shop_to_settings_account(self, text: str) -> None:
        if self.account_name_edit.text() != text:
            self.account_name_edit.blockSignals(True)
            self.account_name_edit.setText(text)
            self.account_name_edit.blockSignals(False)

    def _sync_settings_to_shop_account(self, text: str) -> None:
        if self.shop_account_edit.text() != text:
            self.shop_account_edit.blockSignals(True)
            self.shop_account_edit.setText(text)
            self.shop_account_edit.blockSignals(False)

    def open_shop_tab(self) -> None:
        self.tabs.setCurrentIndex(1)
        self.show()
        self.raise_()
        self.activateWindow()

    def set_leagues(self, leagues: list[dict[str, str]], active_league: str) -> None:
        self.league_combo.blockSignals(True)
        self.league_combo.clear()
        self.league_combo.addItem(f"Otomatik (Güncel: {active_league})", "auto")
        for lg in leagues:
            self.league_combo.addItem(lg["name"], lg["id"])
        idx = self.league_combo.findData(self.config.league)
        if idx >= 0:
            self.league_combo.setCurrentIndex(idx)
        self.league_combo.blockSignals(False)

    def set_rates_header(self, rates: CurrencyRates) -> None:
        self.league_badge.setText(f"Lig: {rates.league}")
        div_txt = f"1 Divine = {rates.exalted_per_divine:.1f} Exalted" if rates.exalted_per_divine > 0 else "Divine kuru yok"
        chaos_txt = f"1 Chaos = {rates.exalted_per_chaos:.1f} Exalted" if rates.exalted_per_chaos > 0 else ""
        parts = [div_txt]
        if chaos_txt:
            parts.append(chaos_txt)
        parts.append("Veri: poe.ninja + Trade2")
        self.ticker_lbl.setText("  ·  ".join(parts))

    def set_market_rows(self, quotes: list[EconomyQuote]) -> None:
        self._market_rows = list(quotes)
        self.market_table.setRowCount(len(quotes))
        for r, q in enumerate(quotes):
            name_txt = f"{q.name} ({q.base_type})" if q.base_type and q.base_type != q.name else q.name
            self.market_table.setItem(r, 0, QTableWidgetItem(name_txt))
            self.market_table.setItem(r, 1, QTableWidgetItem(CATEGORY_LABELS_TR.get(q.category, q.category)))

            ex_item = QTableWidgetItem(format_exalted(q.exalted_value))
            ex_item.setForeground(QColor("#F3CA63"))
            self.market_table.setItem(r, 2, ex_item)

            self.market_table.setItem(r, 3, QTableWidgetItem(format_divine(q.divine_value)))
            self.market_table.setItem(r, 4, QTableWidgetItem(f"{q.chaos_value:.1f} C" if q.chaos_value > 0 else "—"))

            chg_txt = "—" if q.change_7d is None else f"{'+' if q.change_7d > 0 else ''}{q.change_7d:.1f}%"
            chg_item = QTableWidgetItem(chg_txt)
            if q.change_7d is not None:
                chg_item.setForeground(QColor("#3DDC84" if q.change_7d >= 0 else "#F46060"))
            self.market_table.setItem(r, 5, chg_item)

            if q.listing_count is not None:
                vol_txt = f"{q.listing_count} ilan"
            elif q.volume_exalted is not None:
                vol_txt = f"{q.volume_exalted:,.0f} Ex hacim"
            else:
                vol_txt = "—"
            self.market_table.setItem(r, 6, QTableWidgetItem(vol_txt))

    def set_history(self, entries: list[dict]) -> None:
        self._history_entries = list(entries)
        self.hist_table.setRowCount(len(entries))
        for r, h in enumerate(entries):
            self.hist_table.setItem(r, 0, QTableWidgetItem(str(h.get("time", ""))))
            self.hist_table.setItem(r, 1, QTableWidgetItem(str(h.get("title", ""))))
            self.hist_table.setItem(r, 2, QTableWidgetItem(str(h.get("rarity", ""))))
            ex_item = QTableWidgetItem(str(h.get("price", "—")))
            ex_item.setForeground(QColor("#F3CA63"))
            self.hist_table.setItem(r, 3, ex_item)
            self.hist_table.setItem(r, 4, QTableWidgetItem(str(h.get("league", ""))))

    # --- Dükkanım (Satış Takibi) Yardımcıları ---

    def set_shop_status(self, message: str, kind: str = "warning") -> None:
        if not message:
            self.shop_status_banner.hide()
            return
        obj = "ErrorBanner" if kind == "error" else "WarningBanner"
        self.shop_status_banner.setObjectName(obj)
        self.shop_status_banner.style().unpolish(self.shop_status_banner)
        self.shop_status_banner.style().polish(self.shop_status_banner)
        color = "#F48B8B" if kind == "error" else "#F3CA63"
        self.shop_status_lbl.setStyleSheet(f"color:{color};background:transparent;font-size:11px;")
        self.shop_status_lbl.setText(message)
        self.shop_status_banner.show()

    def set_shop_scan_busy(self, busy: bool, status_msg: str = "") -> None:
        self.shop_scan_btn.setEnabled(not busy)
        self.shop_scan_btn.setText("Taranıyor..." if busy else "Dükkanımı Tara")
        if status_msg:
            self.set_shop_status(status_msg, kind="warning")

    def set_shop_batch_busy(self, busy: bool, status_msg: str = "") -> None:
        self._shop_batch_running = busy
        self.shop_batch_btn.setText("Durdur" if busy else "Rare'ları Kıyasla")
        if status_msg:
            self.set_shop_status(status_msg, kind="warning")

    def set_shop_result(self, result: ShopScanResult) -> None:
        self._shop_scan_result = result
        self.set_shop_scan_busy(False)

        if result.error:
            self.set_shop_status(result.error, kind="error")
        elif result.warning:
            self.set_shop_status(result.warning, kind="warning")
        else:
            pending_cnt = sum(1 for a in result.items if a.market_exalted is None)
            if result.items and pending_cnt > 0:
                self.set_shop_status(
                    f"{len(result.items)} ilan bulundu ({result.league}). {pending_cnt} Rare/Magic eşya için 'Rare'ları Kıyasla' veya çift tık ile Trade2 fiyatı çekebilirsiniz.",
                    kind="warning",
                )
            elif result.items:
                self.set_shop_status("", kind="warning")

        cur_tab = self.shop_tab_combo.currentData() or "ALL"
        self.shop_tab_combo.blockSignals(True)
        self.shop_tab_combo.clear()
        self.shop_tab_combo.addItem("Tüm Sekmeler", "ALL")
        for tab_name in result.tabs:
            self.shop_tab_combo.addItem(f"Sekme: {tab_name}", tab_name)
        idx = self.shop_tab_combo.findData(cur_tab)
        if idx >= 0:
            self.shop_tab_combo.setCurrentIndex(idx)
        self.shop_tab_combo.blockSignals(False)

        self._refresh_shop_kpis()
        self._render_shop_table()
        self._render_sold_table(result.sold_events)

    def update_shop_audit_row(self, updated: ShopItemAudit) -> None:
        if self._shop_scan_result is None:
            return
        selected_id = self._selected_listing_id()
        for i, item in enumerate(self._shop_scan_result.items):
            if item.listing_id == updated.listing_id:
                self._shop_scan_result.items[i] = updated
                break
        self._refresh_shop_kpis()
        self._render_shop_table(preserve_listing_id=selected_id)

    def _refresh_shop_kpis(self) -> None:
        res = self._shop_scan_result
        if res is None:
            return
        total_val = sum(a.listed_exalted for a in res.items if a.listed_exalted > 0)
        under_cnt = sum(1 for a in res.items if a.verdict in ("very_low", "low"))
        over_stale_cnt = sum(1 for a in res.items if a.verdict in ("high", "very_high") or a.stale)
        sold_cnt = len(res.sold_events)

        val_str = format_exalted(total_val) if total_val > 0 else "0 Ex"
        self.kpi_total_val.setText(f"{len(res.items)} ilan · {val_str}")
        self.kpi_under_val.setText(f"{under_cnt} ilan")
        self.kpi_over_val.setText(f"{over_stale_cnt} ilan")
        self.kpi_sold_val.setText(f"{sold_cnt} satış")

    def _selected_listing_id(self) -> str:
        row = self.shop_table.currentRow()
        if 0 <= row < len(self._filtered_shop_items):
            return self._filtered_shop_items[row].listing_id
        return ""

    def _render_shop_table(self, _idx: int = 0, preserve_listing_id: str = "") -> None:
        res = self._shop_scan_result
        if res is None:
            self._filtered_shop_items = []
            self.shop_table.setRowCount(0)
            return

        selected_tab = self.shop_tab_combo.currentData() or "ALL"
        filtered = [
            a for a in res.items
            if selected_tab == "ALL" or a.tab_name == selected_tab
        ]
        self._filtered_shop_items = filtered
        self.shop_table.setRowCount(len(filtered))

        row_to_select = -1
        for r, a in enumerate(filtered):
            if preserve_listing_id and a.listing_id == preserve_listing_id:
                row_to_select = r

            self.shop_table.setItem(r, 0, QTableWidgetItem(a.tab_name))

            title_item = QTableWidgetItem(a.item.display_title)
            if a.note:
                title_item.setToolTip(a.note)
            self.shop_table.setItem(r, 1, title_item)

            amt = int(a.listed_amount) if a.listed_amount == int(a.listed_amount) else a.listed_amount
            listed_txt = format_exalted(a.listed_exalted) if a.listed_currency == "exalted" else f"{amt} {a.listed_currency} ({format_exalted(a.listed_exalted)})"
            listed_item = QTableWidgetItem(listed_txt)
            listed_item.setForeground(QColor("#F3CA63"))
            self.shop_table.setItem(r, 2, listed_item)

            if a.market_exalted is not None and a.market_exalted > 0:
                mkt_txt = format_exalted(a.market_exalted)
            elif a.market_source == "none":
                mkt_txt = "Eşleşme yok"
            else:
                mkt_txt = "Bekliyor"
            mkt_item = QTableWidgetItem(mkt_txt)
            if a.note:
                mkt_item.setToolTip(a.note)
            self.shop_table.setItem(r, 3, mkt_item)

            if a.diff_pct is not None:
                sign = "+" if a.diff_pct > 0 else ""
                diff_item = QTableWidgetItem(f"{sign}{a.diff_pct:.0f}%")
                diff_item.setForeground(QColor(_VERDICT_COLORS.get(a.verdict, "#CFD6E6")))
            else:
                diff_item = QTableWidgetItem("—")
            self.shop_table.setItem(r, 4, diff_item)

            v_lbl = a.verdict_label + (" (48sa+)" if a.stale and a.verdict != "stale" else "")
            v_item = QTableWidgetItem(v_lbl)
            v_item.setForeground(QColor(_VERDICT_COLORS.get(a.verdict, "#8E97AD")))
            if a.note:
                v_item.setToolTip(a.note)
            self.shop_table.setItem(r, 5, v_item)

            age_item = QTableWidgetItem(a.age_text)
            if a.stale:
                age_item.setForeground(QColor("#E6B84C"))
            self.shop_table.setItem(r, 6, age_item)

            sug_txt = format_exalted(a.suggested_exalted) if a.suggested_exalted else "—"
            sug_item = QTableWidgetItem(sug_txt)
            if a.suggested_exalted:
                sug_item.setForeground(QColor("#3DDC84"))
            self.shop_table.setItem(r, 7, sug_item)

        if row_to_select >= 0:
            self.shop_table.selectRow(row_to_select)

    def _render_sold_table(self, events: list[SoldShopEvent]) -> None:
        self.sold_table.setRowCount(len(events))
        for r, ev in enumerate(events):
            self.sold_table.setItem(r, 0, QTableWidgetItem(ev.title))
            self.sold_table.setItem(r, 1, QTableWidgetItem(ev.tab_name))
            price_txt = format_exalted(ev.listed_exalted) if ev.listed_exalted > 0 else ev.listed_raw
            p_item = QTableWidgetItem(price_txt)
            p_item.setForeground(QColor("#F3CA63"))
            self.sold_table.setItem(r, 2, p_item)
            self.sold_table.setItem(r, 3, QTableWidgetItem(ev.duration_text))
            hint_item = QTableWidgetItem(ev.speed_hint)
            if "hızlı" in ev.speed_hint.lower():
                hint_item.setForeground(QColor("#F39C4F" if "ucuza" in ev.speed_hint.lower() else "#3DDC84"))
            self.sold_table.setItem(r, 4, hint_item)

    def _selected_shop_audit(self) -> ShopItemAudit | None:
        row = self.shop_table.currentRow()
        if row < 0 and self._filtered_shop_items:
            row = 0
        if 0 <= row < len(self._filtered_shop_items):
            return self._filtered_shop_items[row]
        return None

    def _on_scan_shop_clicked(self) -> None:
        acct = self.shop_account_edit.text().strip()
        self.shop_scan_requested.emit(acct)

    def _on_batch_audit_clicked(self) -> None:
        if self._shop_batch_running:
            self.shop_batch_stop_requested.emit()
            return
        if not self._shop_scan_result:
            self.set_shop_status("Önce 'Dükkanımı Tara' ile mevcut ilanlarınızı çekin.", kind="warning")
            return
        pending = [
            a for a in self._filtered_shop_items
            if a.market_exalted is None and a.market_source != "none"
        ]
        if not pending:
            self.set_shop_status("Tüm görünen ilanlar zaten piyasa ile kıyaslandı.", kind="warning")
            return
        self.shop_batch_audit_requested.emit(pending)

    def _compare_selected_shop_row(self) -> None:
        audit = self._selected_shop_audit()
        if audit:
            self.set_shop_status(f"'{audit.item.display_title}' Trade2'de kıyaslanıyor...", kind="warning")
            self.shop_audit_item_requested.emit(audit)

    def _open_selected_shop_overlay(self) -> None:
        audit = self._selected_shop_audit()
        if audit:
            self.shop_open_overlay_requested.emit(audit)

    def _open_shop_row_overlay(self, row: int) -> None:
        if 0 <= row < len(self._filtered_shop_items):
            self.shop_open_overlay_requested.emit(self._filtered_shop_items[row])

    def _copy_selected_shop_suggested(self) -> None:
        audit = self._selected_shop_audit()
        if not audit:
            return
        target_ex = audit.suggested_exalted or audit.market_exalted or audit.listed_exalted
        if target_ex and target_ex > 0:
            bo = format_b_o(target_ex)
            QApplication.clipboard().setText(bo)
            self.shop_copy_bo_btn.setText(f"Kopyalandı: {bo} ✓")
            QTimer.singleShot(1400, lambda: self.shop_copy_bo_btn.setText("Önerilen ~b/o Kopyala"))

    def _open_selected_shop_item_trade(self) -> None:
        audit = self._selected_shop_audit()
        if audit and audit.trade_url:
            self.open_trade_url_requested.emit(audit.trade_url)

    def load_config_into_ui(self, cfg: AppConfig) -> None:
        self.config = cfg
        self.hk_check_edit.setText(cfg.hotkey_price_check)
        self.hk_trade_edit.setText(cfg.hotkey_open_trade)
        self.hk_quick_edit.setText(cfg.hotkey_quick_search)
        self.opacity_slider.setValue(int(round(cfg.overlay_opacity * 100)))
        self.instant_only_chk.setChecked(cfg.instant_buyout_only)
        self.roll_ratio_spin.setValue(round(cfg.min_roll_ratio * 100))
        self.account_name_edit.setText(cfg.account_name)
        self.shop_account_edit.setText(cfg.account_name)
        self.poesessid_edit.setText(cfg.poesessid)
        self.show_start_chk.setChecked(cfg.show_dashboard_on_start)
        self.set_history(cfg.history)

    def _emit_market_filter(self) -> None:
        cat = self.cat_combo.currentData() or "ALL"
        self.market_filter_changed.emit(
            self.market_search.text(),
            str(cat),
            self.all_cats_chk.isChecked(),
        )

    def _open_market_row(self, row: int) -> None:
        if 0 <= row < len(self._market_rows):
            self.open_quote_requested.emit(self._market_rows[row])

    def _open_selected_market_row(self) -> None:
        row = self.market_table.currentRow()
        if row < 0 and self._market_rows:
            row = 0
        self._open_market_row(row)

    def _load_sample(self, text: str) -> None:
        self.item_text_edit.setPlainText(text)
        self.check_text_requested.emit(text)

    def _paste_and_check(self) -> None:
        clip = QApplication.clipboard().text()
        if clip.strip():
            self.item_text_edit.setPlainText(clip)
            self.check_text_requested.emit(clip)

    def _check_editor_text(self) -> None:
        txt = self.item_text_edit.toPlainText().strip()
        if txt:
            self.check_text_requested.emit(txt)

    def _on_history_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._history_entries):
            raw = self._history_entries[row].get("raw_text")
            url = self._history_entries[row].get("trade_url")
            if raw:
                self.check_text_requested.emit(raw)
            elif url:
                self.open_trade_url_requested.emit(url)

    def _save_settings(self) -> None:
        payload = {
            "league": self.league_combo.currentData() or "auto",
            "hotkey_price_check": self.hk_check_edit.text().strip() or "Ctrl+D",
            "hotkey_open_trade": self.hk_trade_edit.text().strip() or "Ctrl+Alt+D",
            "hotkey_quick_search": self.hk_quick_edit.text().strip() or "Ctrl+Shift+D",
            "overlay_opacity": self.opacity_slider.value() / 100.0,
            "instant_buyout_only": self.instant_only_chk.isChecked(),
            "min_roll_ratio": self.roll_ratio_spin.value() / 100.0,
            "account_name": self.account_name_edit.text().strip(),
            "poesessid": self.poesessid_edit.text().strip(),
            "show_dashboard_on_start": self.show_start_chk.isChecked(),
        }
        self.settings_saved.emit(payload)
        self.save_status_lbl.setText("Ayarlar kaydedildi ✓")

"""Kontrol Paneli penceresi: Piyasa Gezgini, Test/Pano Sorgulama, Geçmiş ve Ayarlar."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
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
from ..models import CurrencyRates, EconomyQuote
from ..samples import SAMPLES
from .theme import create_exalt_icon, format_divine, format_exalted


class DashboardWindow(QMainWindow):
    """Sistem tepsisinden veya başlangıçta açılan yönetim penceresi."""

    refresh_requested = Signal(bool)  # include_all_categories
    check_text_requested = Signal(str)
    open_quote_requested = Signal(object)
    open_trade_url_requested = Signal(str)
    market_filter_changed = Signal(str, str, bool)  # query, category, include_all
    settings_saved = Signal(dict)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._market_rows: list[EconomyQuote] = []
        self._history_entries: list[dict] = []

        self.setWindowTitle("PoE2 Exalt Overlay — Kontrol Paneli")
        self.setWindowIcon(create_exalt_icon())
        self.resize(980, 650)

        self._build_ui()
        self.load_config_into_ui(config)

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

        # --- Sekme 2: Test & Pano Sorgula ---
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
        paste_btn = QPushButton("Panodan Yapıştır & Sorgula")
        paste_btn.clicked.connect(self._paste_and_check)
        act_row.addWidget(paste_btn)

        check_btn = QPushButton("Fiyatı Sorgula (Overlay Aç)")
        check_btn.setObjectName("GoldButton")
        check_btn.clicked.connect(self._check_editor_text)
        act_row.addWidget(check_btn)
        act_row.addStretch(1)
        t_lay.addLayout(act_row)

        self.tabs.addTab(test_tab, "Test && Pano Sorgula")

        # --- Sekme 3: Geçmiş ---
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

        # --- Sekme 4: Ayarlar ---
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

    def load_config_into_ui(self, cfg: AppConfig) -> None:
        self.config = cfg
        self.hk_check_edit.setText(cfg.hotkey_price_check)
        self.hk_trade_edit.setText(cfg.hotkey_open_trade)
        self.hk_quick_edit.setText(cfg.hotkey_quick_search)
        self.opacity_slider.setValue(int(round(cfg.overlay_opacity * 100)))
        self.instant_only_chk.setChecked(cfg.instant_buyout_only)
        self.roll_ratio_spin.setValue(round(cfg.min_roll_ratio * 100))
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
            "poesessid": self.poesessid_edit.text().strip(),
            "show_dashboard_on_start": self.show_start_chk.isChecked(),
        }
        self.settings_saved.emit(payload)
        self.save_status_lbl.setText("Ayarlar kaydedildi ✓")

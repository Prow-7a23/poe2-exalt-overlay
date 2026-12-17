"""Oyun içi sürüklenebilir, yarı saydam Exalted fiyat overlay penceresi."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..i18n import category_label, t
from ..models import (
    CurrencyRates,
    EconomyQuote,
    PriceCheckContext,
    TradeFilterRow,
    TradeListing,
    TradeSearchResult,
)
from ..shop_tracker import evaluate_pricing_verdict
from ..trade_client import convert_to_exalted
from .item_preview_popup import ItemPreviewPopup
from .sparkline import SparklineWidget
from .theme import (
    format_b_o,
    format_divine,
    format_exalted,
    format_exalted_full,
    rarity_color,
)


class _FilterRowWidget(QWidget):
    """Tek bir mod/istatistik filtre satırı."""

    changed = Signal()

    def __init__(self, row: TradeFilterRow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row = row
        self.setMinimumHeight(26)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(6)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(row.enabled)
        self.checkbox.setEnabled(bool(row.stat_id or row.filter_kind))
        self.checkbox.toggled.connect(self._on_changed)
        layout.addWidget(self.checkbox)

        tag_text = row.tier_tag or row.origin_tag
        self.tag_lbl = QLabel(tag_text)
        self.tag_lbl.setFixedWidth(46)
        self.tag_lbl.setFixedHeight(20)
        self.tag_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if row.origin_tag == "RUNE":
            self.tag_lbl.setStyleSheet(
                "background:#242E3D;border:1px solid #486B99;border-radius:3px;color:#7CC4FF;font-size:10px;font-weight:700;"
            )
        elif row.origin_tag == "TIER":
            self.tag_lbl.setStyleSheet(
                "background:#2E2118;border:1px solid #9B6B2E;border-radius:3px;color:#F8C165;font-size:10px;font-weight:700;"
            )
        elif row.origin_tag == "MAP":
            self.tag_lbl.setStyleSheet(
                "background:#192B29;border:1px solid #356E66;border-radius:3px;color:#7CE0D2;font-size:10px;font-weight:700;"
            )
        elif row.origin_tag == "SKILL" or row.label.startswith("Grants Skill:"):
            self.tag_lbl.setStyleSheet(
                "background:#261D36;border:1px solid #6E4A9E;border-radius:3px;color:#D0B2FF;font-size:10px;font-weight:700;"
            )
        elif row.origin_tag == "PSD":
            self.tag_lbl.setStyleSheet(
                "background:#2E2514;border:1px solid #8A6B29;border-radius:3px;color:#F3CA63;font-size:10px;font-weight:700;"
            )
        elif row.is_key_mod:
            self.tag_lbl.setStyleSheet(
                "background:#2B2314;border:1px solid #7A6024;border-radius:3px;color:#F3CA63;font-size:10px;font-weight:700;"
            )
        else:
            self.tag_lbl.setStyleSheet(
                "background:#1D2230;border:1px solid #2F384E;border-radius:3px;color:#9DA7BE;font-size:10px;font-weight:600;"
            )
        layout.addWidget(self.tag_lbl)

        self.text_lbl = QLabel(row.label)
        self.text_lbl.setToolTip(row.label)
        self.text_lbl.setWordWrap(False)
        muted_notes = {
            t("stat.note.in_dps"),
            t("stat.note.in_defence"),
            "DPS içinde",
            "Savunma içinde",
        }
        if row.is_low_value or row.note in muted_notes:
            self.text_lbl.setStyleSheet("color:#747D94;background:transparent;")
        elif row.is_key_mod:
            self.text_lbl.setStyleSheet("color:#F5E8C4;font-weight:500;background:transparent;")
        else:
            self.text_lbl.setStyleSheet("color:#D4DAE8;background:transparent;")
        layout.addWidget(self.text_lbl, 1)

        if row.note:
            note_lbl = QLabel(row.note)
            note_lbl.setStyleSheet("color:#7F89A3;font-size:10px;background:transparent;")
            layout.addWidget(note_lbl)

        self.min_spin: QDoubleSpinBox | None = None
        if row.value is not None and row.filter_kind != "corrupted":
            spin = QDoubleSpinBox()
            if row.filter_kind == "map_tier":
                spin.setRange(1.0, 20.0)
                spin.setPrefix("T")
            else:
                spin.setRange(-99999.0, 99999.0)
                spin.setPrefix("≥")
            spin.setDecimals(1 if abs(row.value) < 100 and row.value != int(row.value) else 0)
            spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            spin.setFixedWidth(62)
            spin.setFixedHeight(22)
            spin.setValue(row.min_val if row.min_val is not None else row.value)
            spin.valueChanged.connect(self._on_changed)
            layout.addWidget(spin)
            self.min_spin = spin

    def _on_changed(self) -> None:
        self.row.enabled = self.checkbox.isChecked()
        if self.min_spin is not None:
            val = float(self.min_spin.value())
            self.row.min_val = val
            if self.row.filter_kind == "map_tier":
                self.row.max_val = val
        self.changed.emit()


class OverlayWindow(QWidget):
    """Path of Exile 2 üzerinde açılan frameless fiyat sorgulama overlay penceresi."""

    trade_search_requested = Signal(object, list, bool, bool, bool)
    open_trade_url_requested = Signal(str)
    quick_search_query_changed = Signal(str)
    quick_item_selected = Signal(object)
    find_upgrade_requested = Signal(object)
    craft_advice_requested = Signal(object)
    hideout_travel_requested = Signal(object)
    closed_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("PoE2 Exalt Overlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(620)
        self.setMinimumHeight(260)
        self.setMaximumHeight(820)

        self._ctx: PriceCheckContext | None = None
        self._last_trade_result: TradeSearchResult | None = None
        self._last_instant_default: bool = True
        self._last_shop_hint: tuple[float | None, int] | None = None
        self._filter_widgets: list[_FilterRowWidget] = []
        self._current_listings: list[TradeListing] = []
        self._row_hideout_buttons: list[tuple[TradeListing, QPushButton]] = []
        self._preview_row: int = -1
        self._preview_popup = ItemPreviewPopup()
        self._quick_results: list[EconomyQuote] = []
        self._last_bo_text: str = "~b/o 1 exalted"
        self._drag_offset: QPoint | None = None
        self.url_builder = None

        self._build_ui()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self.root = QFrame()
        self.root.setObjectName("OverlayRoot")
        outer.addWidget(self.root)

        root_lay = QVBoxLayout(self.root)
        root_lay.setContentsMargins(14, 10, 14, 12)
        root_lay.setSpacing(8)

        # 1. Üst başlık çubuğu (sürüklenebilir)
        self.header_bar = QWidget()
        self.header_bar.setStyleSheet("background:transparent;")
        self.header_bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        hdr_lay = QHBoxLayout(self.header_bar)
        hdr_lay.setContentsMargins(0, 0, 0, 2)
        hdr_lay.setSpacing(8)

        self.rarity_stripe = QFrame()
        self.rarity_stripe.setFixedWidth(4)
        self.rarity_stripe.setFixedHeight(44)
        self.rarity_stripe.setStyleSheet("background:#E6B84C;border-radius:2px;")
        hdr_lay.addWidget(self.rarity_stripe)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)

        self.title_lbl = QLabel("PoE2 Exalt Overlay")
        self.title_lbl.setStyleSheet("font-size:15px;font-weight:700;color:#F3CA63;background:transparent;")
        top_row.addWidget(self.title_lbl, 1)

        self.tab_price_btn = QPushButton("Fiyat")
        self.tab_price_btn.setObjectName("ChipButton")
        self.tab_price_btn.setCheckable(True)
        self.tab_price_btn.setChecked(True)
        self.tab_price_btn.setMinimumHeight(24)
        self.tab_price_btn.clicked.connect(lambda: self._switch_page(0))
        top_row.addWidget(self.tab_price_btn)

        self.tab_quick_btn = QPushButton("Hızlı Ara")
        self.tab_quick_btn.setObjectName("ChipButton")
        self.tab_quick_btn.setCheckable(True)
        self.tab_quick_btn.setMinimumHeight(24)
        self.tab_quick_btn.clicked.connect(lambda: self._switch_page(1))
        top_row.addWidget(self.tab_quick_btn)

        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("IconCloseBtn")
        self.close_btn.setToolTip("Kapat (Esc)")
        self.close_btn.clicked.connect(self._handle_close)
        top_row.addWidget(self.close_btn)
        title_col.addLayout(top_row)

        sub_row = QHBoxLayout()
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.setSpacing(8)
        self.subtitle_lbl = QLabel("Eşya üzerinde Ctrl+D ile fiyat sorgulayın")
        self.subtitle_lbl.setObjectName("MutedLabel")
        self.subtitle_lbl.setStyleSheet("font-size:11px;color:#8E97AD;background:transparent;")
        sub_row.addWidget(self.subtitle_lbl)
        sub_row.addStretch(1)

        self.league_pill = QLabel("Lig")
        self.league_pill.setObjectName("GoldPill")
        self.league_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        sub_row.addWidget(self.league_pill)
        title_col.addLayout(sub_row)
        hdr_lay.addLayout(title_col, 1)

        root_lay.addWidget(self.header_bar)

        # 2. Görünümler: price_page ve quick_page (QStackedWidget yükseklik şişmesini önler)
        self.root_lay = root_lay

        # --- SAYFA 0: Fiyat ---
        price_page = QWidget()
        price_page.setStyleSheet("background:transparent;")
        price_lay = QVBoxLayout(price_page)
        price_lay.setContentsMargins(0, 0, 0, 0)
        price_lay.setSpacing(8)

        # Hero Kartı
        self.hero_card = QFrame()
        self.hero_card.setObjectName("GoldCard")
        self.hero_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        hero_lay = QVBoxLayout(self.hero_card)
        hero_lay.setContentsMargins(12, 10, 12, 10)
        hero_lay.setSpacing(8)

        hero_top = QHBoxLayout()
        hero_top.setSpacing(10)

        hero_left = QVBoxLayout()
        hero_left.setSpacing(6)
        self.hero_caption_lbl = QLabel("Piyasa Değeri (Exalted Orb)")
        self.hero_caption_lbl.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
        self.hero_caption_lbl.setMinimumHeight(18)
        hero_left.addWidget(self.hero_caption_lbl)

        self.hero_value_lbl = QLabel("—")
        self.hero_value_lbl.setObjectName("GoldHeroValue")
        self.hero_value_lbl.setMinimumHeight(38)
        hero_left.addWidget(self.hero_value_lbl)

        pills_row = QHBoxLayout()
        pills_row.setSpacing(6)
        self.stack_pill = QLabel("")
        self.stack_pill.setObjectName("GoldPill")
        self.stack_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.stack_pill.setMinimumHeight(26)
        self.stack_pill.hide()
        pills_row.addWidget(self.stack_pill)

        self.cross_pill = QLabel("")
        self.cross_pill.setObjectName("BadgePill")
        self.cross_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.cross_pill.setMinimumHeight(26)
        pills_row.addWidget(self.cross_pill)
        pills_row.addStretch(1)
        hero_left.addLayout(pills_row)
        hero_top.addLayout(hero_left, 1)

        spark_col = QVBoxLayout()
        spark_col.setSpacing(2)
        self.sparkline = SparklineWidget()
        spark_col.addWidget(self.sparkline)
        self.trend_lbl = QLabel("")
        self.trend_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.trend_lbl.setStyleSheet("font-size:11px;font-weight:600;background:transparent;")
        spark_col.addWidget(self.trend_lbl)
        self.spark_container = QWidget()
        self.spark_container.setStyleSheet("background:transparent;")
        self.spark_container.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.spark_container.setLayout(spark_col)
        hero_top.addWidget(self.spark_container)

        hero_lay.addLayout(hero_top)

        # Silah DPS / Zırh Özet şeridi
        self.gear_summary_lbl = QLabel("")
        self.gear_summary_lbl.setWordWrap(True)
        self.gear_summary_lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.gear_summary_lbl.setStyleSheet(
            "background:#121620;border:1px solid #262E40;border-radius:5px;padding:6px 8px;color:#CFD6E6;font-size:11px;"
        )
        self.gear_summary_lbl.hide()
        hero_lay.addWidget(self.gear_summary_lbl)

        # Aksiyon Butonları (b/o kopyala + trade aç + upgrade + craft)
        hero_btns = QHBoxLayout()
        hero_btns.setSpacing(5)
        self.copy_bo_btn = QPushButton("~b/o Kopyala")
        self.copy_bo_btn.setFixedHeight(28)
        self.copy_bo_btn.clicked.connect(self._copy_bo_note)
        hero_btns.addWidget(self.copy_bo_btn)

        self.open_trade_hero_btn = QPushButton("Trade ↗")
        self.open_trade_hero_btn.setFixedHeight(28)
        self.open_trade_hero_btn.setToolTip("Trade2'de ilanları tarayıcıda aç")
        self.open_trade_hero_btn.clicked.connect(self._emit_open_trade_url)
        hero_btns.addWidget(self.open_trade_hero_btn)

        self.find_upgrade_btn = QPushButton("Daha İyisini Bul")
        self.find_upgrade_btn.setFixedHeight(28)
        self.find_upgrade_btn.setToolTip("Bu eşyadan bütçenize göre daha iyisini Trade2'de ara")
        self.find_upgrade_btn.clicked.connect(self._emit_find_upgrade)
        self.find_upgrade_btn.hide()
        hero_btns.addWidget(self.find_upgrade_btn)

        self.craft_advice_btn = QPushButton("Craft Önerisi")
        self.craft_advice_btn.setFixedHeight(28)
        self.craft_advice_btn.setToolTip("Bu eşyaya hangi currency / omen / rune uygulanacağını analiz et")
        self.craft_advice_btn.clicked.connect(self._emit_craft_advice)
        self.craft_advice_btn.hide()
        hero_btns.addWidget(self.craft_advice_btn)
        hero_btns.addStretch(1)
        hero_lay.addLayout(hero_btns)

        price_lay.addWidget(self.hero_card)

        # Dükkan Kendi Fiyat Kıyaslama Bannerı (Note: ~price / ~b/o varsa)
        self.my_price_banner = QFrame()
        self.my_price_banner.setObjectName("MyPriceBanner")
        self.my_price_banner.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        mp_lay = QHBoxLayout(self.my_price_banner)
        mp_lay.setContentsMargins(10, 7, 10, 7)
        mp_lay.setSpacing(8)
        self.my_price_lbl = QLabel("")
        self.my_price_lbl.setWordWrap(True)
        self.my_price_lbl.setStyleSheet("background:transparent;font-size:12px;font-weight:600;color:#E7EAF2;")
        mp_lay.addWidget(self.my_price_lbl, 1)
        self.my_verdict_pill = QLabel("")
        self.my_verdict_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.my_verdict_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.my_verdict_pill.setMinimumHeight(24)
        mp_lay.addWidget(self.my_verdict_pill)
        self.my_price_banner.hide()
        price_lay.addWidget(self.my_price_banner)

        # Tanımsız Unique Adayları Kartı
        self.unid_card = QFrame()
        self.unid_card.setObjectName("SurfaceCard")
        self.unid_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        unid_lay = QVBoxLayout(self.unid_card)
        unid_lay.setContentsMargins(10, 8, 10, 8)
        unid_lay.setSpacing(4)
        self.unid_hdr_lbl = QLabel(t("overlay.unid.hdr"))
        self.unid_hdr_lbl.setStyleSheet("color:#E57A35;font-weight:700;background:transparent;")
        unid_lay.addWidget(self.unid_hdr_lbl)
        self.unid_table = QTableWidget(0, 3)
        self.unid_table.setHorizontalHeaderLabels(["Unique Adı", "Exalted", "Divine"])
        self.unid_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.unid_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.unid_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.unid_table.verticalHeader().setVisible(False)
        self.unid_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.unid_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.unid_table.setFixedHeight(150)
        unid_lay.addWidget(self.unid_table)
        self.unid_card.hide()
        price_lay.addWidget(self.unid_card)

        # Filtre & Mod Paneli (Rare / Unique için)
        self.filter_card = QFrame()
        self.filter_card.setObjectName("SurfaceCard")
        self.filter_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        flt_lay = QVBoxLayout(self.filter_card)
        flt_lay.setContentsMargins(10, 8, 10, 8)
        flt_lay.setSpacing(6)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(5)
        self.chip_base = QPushButton("Taban Eşya")
        self.chip_base.setObjectName("ChipButton")
        self.chip_base.setCheckable(True)
        self.chip_base.setFixedHeight(24)
        self.chip_base.toggled.connect(self._refresh_trade_url_preview)
        chips_row.addWidget(self.chip_base)

        self.chip_instant = QPushButton("Anında Alım")
        self.chip_instant.setObjectName("ChipButton")
        self.chip_instant.setCheckable(True)
        self.chip_instant.setChecked(True)
        self.chip_instant.setFixedHeight(24)
        self.chip_instant.toggled.connect(self._refresh_trade_url_preview)
        chips_row.addWidget(self.chip_instant)

        self.chip_match_all = QPushButton("Tüm Modlar")
        self.chip_match_all.setObjectName("ChipButton")
        self.chip_match_all.setCheckable(True)
        self.chip_match_all.setFixedHeight(24)
        self.chip_match_all.toggled.connect(self._refresh_trade_url_preview)
        chips_row.addWidget(self.chip_match_all)
        chips_row.addStretch(1)
        flt_lay.addLayout(chips_row)

        self.mods_scroll = QScrollArea()
        self.mods_scroll.setObjectName("ModsScroll")
        self.mods_scroll.setWidgetResizable(True)
        self.mods_scroll.setFixedHeight(155)
        self.mods_scroll.setStyleSheet(
            "QScrollArea#ModsScroll { background-color: #131722; border: 1px solid #232A3B; border-radius: 5px; }"
        )
        self.mods_scroll.viewport().setStyleSheet("background-color: #131722;")
        self.mods_container = QWidget()
        self.mods_container.setStyleSheet("background:transparent;")
        self.mods_layout = QVBoxLayout(self.mods_container)
        self.mods_layout.setContentsMargins(0, 0, 0, 0)
        self.mods_layout.setSpacing(3)
        self.mods_scroll.setWidget(self.mods_container)
        flt_lay.addWidget(self.mods_scroll)

        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self.search_live_btn = QPushButton("Canlı Exalted İlanlarını Ara")
        self.search_live_btn.setObjectName("GoldButton")
        self.search_live_btn.setFixedHeight(30)
        self.search_live_btn.setStyleSheet(
            "QPushButton { background-color: #B98B2E; border: 1px solid #E6B84C; color: #0C0E14; font-weight: 700; border-radius: 6px; }"
            "QPushButton:hover { background-color: #D4A43C; }"
            "QPushButton:disabled { background-color: #4A3B1E; border-color: #5B4824; color: #8E846C; }"
        )
        self.search_live_btn.clicked.connect(self._on_search_clicked)
        search_row.addWidget(self.search_live_btn, 1)

        self.open_trade_flt_btn = QPushButton("Trade Sitesi ↗")
        self.open_trade_flt_btn.setFixedHeight(30)
        self.open_trade_flt_btn.clicked.connect(self._emit_open_trade_url)
        search_row.addWidget(self.open_trade_flt_btn)
        flt_lay.addLayout(search_row)

        price_lay.addWidget(self.filter_card)

        # Uyarı / Hata Bannerı
        self.status_banner = QFrame()
        self.status_banner.setObjectName("WarningBanner")
        self.status_banner.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        sb_lay = QHBoxLayout(self.status_banner)
        sb_lay.setContentsMargins(10, 6, 10, 6)
        self.status_banner_lbl = QLabel("")
        self.status_banner_lbl.setWordWrap(True)
        self.status_banner_lbl.setStyleSheet("background:transparent;font-size:11px;")
        sb_lay.addWidget(self.status_banner_lbl)
        self.status_banner.hide()
        price_lay.addWidget(self.status_banner)

        # Canlı İlanlar Tablosu
        self.listings_card = QFrame()
        self.listings_card.setObjectName("SurfaceCard")
        self.listings_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        lst_lay = QVBoxLayout(self.listings_card)
        lst_lay.setContentsMargins(8, 6, 8, 8)
        lst_lay.setSpacing(4)

        self.listings_hdr_lbl = QLabel("Canlı İlanlar (Satıcıya tıklayarak sitede açın)")
        self.listings_hdr_lbl.setStyleSheet("color:#9DA7BE;font-size:11px;font-weight:600;background:transparent;")
        lst_lay.addWidget(self.listings_hdr_lbl)

        self.listings_table = QTableWidget(0, 6)
        self.listings_table.setHorizontalHeaderLabels(
            ["Exalted", "Orijinal", "Tip", "Süre", "Satıcı", "İşlem"]
        )
        self.listings_table.setAlternatingRowColors(True)
        self.listings_table.verticalHeader().setVisible(False)
        self.listings_table.verticalHeader().setDefaultSectionSize(30)
        self.listings_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.listings_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.listings_table.setMouseTracking(True)
        self.listings_table.viewport().setMouseTracking(True)
        self.listings_table.viewport().installEventFilter(self)
        self.listings_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.listings_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.listings_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.listings_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.listings_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.listings_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.listings_table.setColumnWidth(5, 150)
        self.listings_table.setFixedHeight(140)
        self.listings_table.cellEntered.connect(self._on_listing_cell_entered)
        self.listings_table.cellDoubleClicked.connect(self._on_listing_clicked)
        lst_lay.addWidget(self.listings_table)
        self.listings_card.hide()
        price_lay.addWidget(self.listings_card)

        self.price_page = price_page
        self.root_lay.addWidget(price_page)

        # --- SAYFA 1: Hızlı Arama ---
        quick_page = QWidget()
        quick_page.setStyleSheet("background:transparent;")
        quick_page.setFixedHeight(360)
        q_lay = QVBoxLayout(quick_page)
        q_lay.setContentsMargins(0, 0, 0, 0)
        q_lay.setSpacing(8)

        self.quick_info_lbl = QLabel(t("overlay.quick.info"))
        self.quick_info_lbl.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
        q_lay.addWidget(self.quick_info_lbl)

        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText(t("overlay.quick.ph"))
        self.quick_input.textChanged.connect(self.quick_search_query_changed.emit)
        q_lay.addWidget(self.quick_input)

        self.quick_table = QTableWidget(0, 4)
        self.quick_table.setHorizontalHeaderLabels(
            [
                t("overlay.quick.col.item"),
                t("overlay.quick.col.cat"),
                t("overlay.quick.col.ex"),
                t("overlay.quick.col.chg"),
            ]
        )
        self.quick_table.setAlternatingRowColors(True)
        self.quick_table.verticalHeader().setVisible(False)
        self.quick_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.quick_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.quick_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.quick_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.quick_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.quick_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.quick_table.cellClicked.connect(self._on_quick_row_clicked)
        q_lay.addWidget(self.quick_table, 1)

        quick_page.hide()
        self.quick_page = quick_page
        self.root_lay.addWidget(quick_page)

    def retranslate_ui(self) -> None:
        was_quick = self.quick_page.isVisible()
        base_chk = self.chip_base.isChecked()
        inst_chk = self.chip_instant.isChecked()
        all_chk = self.chip_match_all.isChecked()
        last_tr = self._last_trade_result
        last_shop = self._last_shop_hint

        self.tab_price_btn.setText(t("overlay.tab.price"))
        self.tab_quick_btn.setText(t("overlay.tab.quick"))
        self.close_btn.setToolTip(t("overlay.close_tip"))
        self.open_trade_hero_btn.setText(t("overlay.btn.open_trade"))
        self.open_trade_hero_btn.setToolTip(t("overlay.tip.open_trade"))
        self.find_upgrade_btn.setText(t("overlay.btn.find_upgrade"))
        self.find_upgrade_btn.setToolTip(t("overlay.tip.find_upgrade"))
        self.craft_advice_btn.setText(t("overlay.btn.craft_advice"))
        self.craft_advice_btn.setToolTip(t("overlay.tip.craft_advice"))

        self.unid_hdr_lbl.setText(t("overlay.unid.hdr"))
        self.unid_table.setHorizontalHeaderLabels(
            [t("overlay.unid.col.name"), t("overlay.unid.col.ex"), t("overlay.unid.col.div")]
        )
        self.chip_base.setText(t("overlay.chip.base"))
        self.chip_instant.setText(t("overlay.chip.instant"))
        self.chip_match_all.setText(t("overlay.chip.match_all"))
        self.search_live_btn.setText(
            t("overlay.btn.search_live") if self.search_live_btn.isEnabled() else t("overlay.btn.searching")
        )
        self.open_trade_flt_btn.setText(t("overlay.btn.trade_site"))
        self.listings_hdr_lbl.setText(t("overlay.listings.hdr"))
        self.listings_table.setHorizontalHeaderLabels(
            [
                t("overlay.listings.col.ex"),
                t("overlay.listings.col.orig"),
                t("overlay.listings.col.type"),
                t("overlay.listings.col.age"),
                t("overlay.listings.col.seller"),
                t("overlay.listings.col.actions"),
            ]
        )
        self.quick_info_lbl.setText(t("overlay.quick.info"))
        self.quick_input.setPlaceholderText(t("overlay.quick.ph"))
        self.quick_table.setHorizontalHeaderLabels(
            [
                t("overlay.quick.col.item"),
                t("overlay.quick.col.cat"),
                t("overlay.quick.col.ex"),
                t("overlay.quick.col.chg"),
            ]
        )

        if self._ctx is not None:
            self.set_context(self._ctx, instant_buyout_default=self._last_instant_default)
            for chip, state in (
                (self.chip_base, base_chk),
                (self.chip_instant, inst_chk),
                (self.chip_match_all, all_chk),
            ):
                chip.blockSignals(True)
                chip.setChecked(state)
                chip.blockSignals(False)
            if last_shop is not None:
                self.show_shop_market_hint(*last_shop)
            if last_tr is not None:
                self.set_trade_result(last_tr)
        else:
            self.subtitle_lbl.setText(t("overlay.sub.default"))
            self.league_pill.setText(t("overlay.pill.league"))
            self.hero_caption_lbl.setText(t("overlay.hero.caption"))
            self.copy_bo_btn.setText(t("overlay.btn.copy_bo_default"))

        if self._quick_results:
            self.set_quick_results(self._quick_results)
        if was_quick:
            self._switch_page(1)
        else:
            self._resize_to_content()

    def _resize_to_content(self) -> None:
        self.setMinimumHeight(0)
        self.setMaximumHeight(860)
        self.hero_card.setMinimumHeight(0)
        self.filter_card.setMinimumHeight(0)
        for w in (
            self.hero_card,
            self.my_price_banner,
            self.unid_card,
            self.filter_card,
            self.status_banner,
            self.listings_card,
            self.price_page,
            self.quick_page,
            self.root,
            self,
        ):
            lay = w.layout()
            if lay is not None:
                lay.invalidate()
                lay.activate()
        outer = self.layout()
        w_avail = self.width()
        h_for_w = outer.heightForWidth(w_avail) if outer.hasHeightForWidth() else 0
        target_h = max(outer.sizeHint().height(), outer.minimumSize().height(), h_for_w) + 6
        self.resize(w_avail, max(190, min(840, target_h)))

    def _switch_page(self, idx: int) -> None:
        self.price_page.setVisible(idx == 0)
        self.quick_page.setVisible(idx == 1)
        self.tab_price_btn.setChecked(idx == 0)
        self.tab_quick_btn.setChecked(idx == 1)
        if idx == 1:
            self.quick_input.setFocus()
            self.quick_search_query_changed.emit(self.quick_input.text())
        self._resize_to_content()

    def open_quick_search(self) -> None:
        self._switch_page(1)
        self.show_near_cursor(None)

    def _update_my_price_banner(self, market_exalted: float | None) -> None:
        if not self._ctx or self._ctx.item.listed_price is None or self._ctx.item.listed_price <= 0:
            self.my_price_banner.hide()
            return

        item = self._ctx.item
        listed_cur = item.listed_currency or "exalted"
        listed_ex = convert_to_exalted(item.listed_price, listed_cur, self._ctx.rates)
        if listed_ex > 0:
            listed_str = format_exalted(listed_ex)
        else:
            amt = int(item.listed_price) if item.listed_price == int(item.listed_price) else item.listed_price
            listed_str = f"{amt} {listed_cur}"

        if market_exalted is None or market_exalted <= 0 or listed_ex <= 0:
            self.my_price_banner.setStyleSheet(
                "QFrame#MyPriceBanner { background-color: #181E2B; border: 1px solid #4E5D7E; border-radius: 6px; }"
            )
            self.my_price_lbl.setText(t("overlay.mp.waiting", listed=listed_str))
            self.my_verdict_pill.setText(t("overlay.mp.waiting_badge"))
            self.my_verdict_pill.setStyleSheet(
                "background-color:#263147;color:#CFD6E6;border-radius:4px;padding:3px 9px;font-size:11px;font-weight:700;"
            )
            self.my_price_banner.show()
            return

        verdict, _lbl, diff_pct, suggested, _stale = evaluate_pricing_verdict(listed_ex, market_exalted)
        styles = {
            "very_low": (
                "#35161A",
                "#E05252",
                "#E05252",
                "#FFFFFF",
                t("overlay.mp.badge.very_low"),
                t("overlay.mp.suggested", price=format_exalted(suggested)),
            ),
            "low": (
                "#322212",
                "#E59A35",
                "#E59A35",
                "#111111",
                t("overlay.mp.badge.low"),
                t("overlay.mp.suggested", price=format_exalted(suggested)),
            ),
            "fair": (
                "#13291E",
                "#3DDC84",
                "#3DDC84",
                "#0C1510",
                t("overlay.mp.badge.fair"),
                t("overlay.mp.fair_hint"),
            ),
            "high": (
                "#182336",
                "#6EA8FE",
                "#6EA8FE",
                "#0C121D",
                t("overlay.mp.badge.high"),
                t("overlay.mp.suggested", price=format_exalted(suggested)),
            ),
            "very_high": (
                "#2C1930",
                "#D17CF2",
                "#D17CF2",
                "#140B17",
                t("overlay.mp.badge.very_high"),
                t("overlay.mp.suggested", price=format_exalted(suggested)),
            ),
        }
        bg, brd, p_bg, p_fg, badge_txt, hint = styles.get(
            verdict,
            ("#181E2B", "#4E5D7E", "#4E5D7E", "#FFFFFF", t("overlay.mp.badge.info"), ""),
        )
        sign = "+" if diff_pct is not None and diff_pct > 0 else ""
        diff_txt = f"({sign}{diff_pct:.0f}%)" if diff_pct is not None else ""
        self.my_price_banner.setStyleSheet(
            f"QFrame#MyPriceBanner {{ background-color: {bg}; border: 1px solid {brd}; border-radius: 6px; }}"
        )
        self.my_price_lbl.setText(
            t(
                "overlay.mp.line",
                listed=listed_str,
                market=format_exalted(market_exalted),
                diff=diff_txt,
                hint=hint,
            )
        )
        self.my_verdict_pill.setText(badge_txt)
        self.my_verdict_pill.setStyleSheet(
            f"background-color:{p_bg};color:{p_fg};border-radius:4px;padding:3px 9px;font-size:11px;font-weight:700;"
        )
        self.my_price_banner.show()

    def show_shop_market_hint(self, market_exalted: float | None, sample_size: int = 0) -> None:
        """Dükkanım sekmesinden açılan eşyada bilinen Trade2 piyasa medyanını gösterir."""
        if not self._ctx:
            return
        self._last_shop_hint = (market_exalted, sample_size)
        if market_exalted and market_exalted > 0 and not self._ctx.economy_quote:
            self.hero_caption_lbl.setText(
                t("overlay.shop_cap_n", n=sample_size) if sample_size > 0 else t("overlay.shop_cap")
            )
            self.hero_value_lbl.setText(f"~{format_exalted_full(market_exalted)}")
            self._last_bo_text = format_b_o(market_exalted, self._ctx.rates)
            self.copy_bo_btn.setText(self._compact_bo_btn_text())
            self.copy_bo_btn.show()
        self._update_my_price_banner(market_exalted)
        self._resize_to_content()

    def set_context(self, ctx: PriceCheckContext, instant_buyout_default: bool = True) -> None:
        self._ctx = ctx
        self._last_instant_default = instant_buyout_default
        self._last_trade_result = None
        self._last_shop_hint = None
        self._current_listings.clear()
        self.listings_table.setRowCount(0)
        self.listings_card.hide()
        self.status_banner.hide()
        self.unid_card.hide()
        self.my_price_banner.hide()
        self.search_live_btn.setEnabled(True)
        self.search_live_btn.setText(t("overlay.btn.search_live"))
        self._switch_page(0)

        item = ctx.item
        col = rarity_color(item.rarity)
        self.rarity_stripe.setStyleSheet(f"background:{col};border-radius:2px;")
        full_title = item.name or item.base_type or t("overlay.item_fallback")
        self.title_lbl.setText(full_title)
        self.title_lbl.setToolTip(full_title)
        self.title_lbl.setStyleSheet(f"font-size:15px;font-weight:700;color:{col};background:transparent;")

        meta_parts: list[str] = []
        if item.base_type and item.base_type != (item.name or ""):
            meta_parts.append(item.base_type)
        elif item.item_class:
            meta_parts.append(item.item_class)
        if item.item_level is not None:
            meta_parts.append(f"iLvl {item.item_level}")
        if item.quality > 0:
            meta_parts.append(f"Q+{item.quality}%")
        if item.rune_sockets > 0:
            meta_parts.append(t("overlay.sockets_meta", n=item.rune_sockets))
        if item.corrupted:
            meta_parts.append("Corrupted")
        self.subtitle_lbl.setText(" · ".join(meta_parts) or item.rarity)
        self.league_pill.setText(ctx.league)

        # Silah veya zırh özet çubuğu
        if item.weapon:
            w = item.weapon
            parts = [t("overlay.wpn.total", val=w.total_dps)]
            if item.quality < 20:
                parts.append(f"Q20: {w.total_dps_q20:.1f}")
            if w.phys_dps > 0:
                parts.append(f"pDPS: {w.phys_dps:.1f}")
            if w.ele_dps > 0:
                parts.append(f"eDPS: {w.ele_dps:.1f}")
            if w.crit_chance > 0:
                parts.append(f"Crit: {w.crit_chance:.2f}%")
            parts.append(f"APS: {w.aps:.2f}")
            self.gear_summary_lbl.setText("  |  ".join(parts))
            self.gear_summary_lbl.show()
        elif item.armour:
            a = item.armour
            parts = []
            if a.armour > 0:
                parts.append(f"Armour: {int(a.armour)}")
            if a.evasion > 0:
                parts.append(f"Evasion: {int(a.evasion)}")
            if a.energy_shield > 0:
                parts.append(f"Energy Shield: {int(a.energy_shield)}")
            if a.block_chance > 0:
                parts.append(f"Block: {a.block_chance:.0f}%")
            if a.spirit > 0:
                parts.append(f"Spirit: {int(a.spirit)}")
            if parts:
                self.gear_summary_lbl.setText("  |  ".join(parts))
                self.gear_summary_lbl.show()
            else:
                self.gear_summary_lbl.hide()
        elif item.waystone_tier is not None or "Waystone" in item.item_class or "Tablet" in item.item_class:
            w_parts: list[str] = []
            if item.waystone_tier is not None:
                w_parts.append(f"Tier {item.waystone_tier}")
            if item.monster_level is not None:
                w_parts.append(f"Monster Lv {item.monster_level}")
            if item.waystone_revives is not None:
                w_parts.append(t("overlay.map.revives", n=item.waystone_revives))
            if item.waystone_pack_size:
                w_parts.append(f"Pack +{item.waystone_pack_size}%")
            if item.waystone_drop_chance:
                w_parts.append(f"Drop +{item.waystone_drop_chance}%")
            if item.waystone_rarity:
                w_parts.append(f"Rarity +{item.waystone_rarity}%")
            if w_parts:
                self.gear_summary_lbl.setText(t("overlay.map.summary") + "  •  ".join(w_parts))
                self.gear_summary_lbl.show()
            else:
                self.gear_summary_lbl.hide()
        else:
            self.gear_summary_lbl.hide()

        # Hero değerleri
        self.stack_pill.hide()
        if ctx.mode == "economy" and ctx.economy_quote:
            q = ctx.economy_quote
            self.hero_caption_lbl.setText(t("overlay.eco.cap", src=q.source or "poe.ninja", cat=category_label(q.category)))
            self.hero_value_lbl.setText(format_exalted_full(q.exalted_value))
            if item.stack_size > 1:
                tot = q.exalted_value * item.stack_size
                self.stack_pill.setText(t("overlay.eco.stack", n=item.stack_size, tot=format_exalted(tot)))
                self.stack_pill.show()
                self._last_bo_text = format_b_o(tot, ctx.rates)
            else:
                self._last_bo_text = format_b_o(q.exalted_value, ctx.rates)
            self.cross_pill.setText(f"≈ {format_divine(q.divine_value)}  ·  ≈ {q.chaos_value:.1f} Chaos")
            self._set_sparkline(q.sparkline, q.change_7d)
            self.spark_container.show()
            self.copy_bo_btn.setText(self._compact_bo_btn_text())
            self.copy_bo_btn.show()
            self.filter_card.hide()
        elif ctx.mode == "unidentified_unique":
            self.hero_caption_lbl.setText(t("overlay.unid.cap"))
            cands = ctx.unidentified_candidates
            if cands:
                lo = min(c.exalted_value for c in cands)
                hi = max(c.exalted_value for c in cands)
                if abs(hi - lo) < 0.01:
                    self.hero_value_lbl.setText(format_exalted_full(hi))
                else:
                    self.hero_value_lbl.setText(f"{format_exalted(lo)} – {format_exalted(hi)}")
                self.unid_table.setRowCount(len(cands))
                for r, c in enumerate(cands):
                    self.unid_table.setItem(r, 0, QTableWidgetItem(c.name))
                    ex_item = QTableWidgetItem(format_exalted(c.exalted_value))
                    ex_item.setForeground(QColor("#F3CA63"))
                    self.unid_table.setItem(r, 1, ex_item)
                    self.unid_table.setItem(r, 2, QTableWidgetItem(format_divine(c.divine_value)))
                self.unid_card.show()
            else:
                self.hero_value_lbl.setText(t("overlay.unid.not_found"))
            self.cross_pill.setText(f"1 Divine = {ctx.rates.exalted_per_divine:.1f} Ex")
            self.spark_container.hide()
            self.copy_bo_btn.hide()
            self.filter_card.hide()
        elif ctx.mode == "unique":
            q = ctx.economy_quote
            if q:
                self.hero_caption_lbl.setText(t("overlay.uniq.avg_cap"))
                self.hero_value_lbl.setText(format_exalted_full(q.exalted_value))
                self.cross_pill.setText(
                    t(
                        "overlay.uniq.avg_cross",
                        div=format_divine(q.divine_value),
                        cnt=q.listing_count or "?",
                    )
                )
                self._set_sparkline(q.sparkline, q.change_7d)
                self.spark_container.show()
                self._last_bo_text = format_b_o(q.exalted_value, ctx.rates)
                self.copy_bo_btn.setText(self._compact_bo_btn_text())
                self.copy_bo_btn.show()
            else:
                self.hero_caption_lbl.setText(t("overlay.uniq.roll_cap"))
                self.hero_value_lbl.setText(t("overlay.uniq.roll_val"))
                self.cross_pill.setText(f"1 Divine = {ctx.rates.exalted_per_divine:.1f} Ex")
                self.spark_container.hide()
                self.copy_bo_btn.hide()
            self.filter_card.show()
            self._populate_filters(ctx.filter_rows, use_base=True, instant_only=instant_buyout_default)
        else:
            # Rare / Magic / Normal / Cut Gem
            self.hero_caption_lbl.setText(t("overlay.rare.cap"))
            self.hero_value_lbl.setText(t("overlay.rare.val"))
            self.cross_pill.setText(
                f"1 Divine = {ctx.rates.exalted_per_divine:.1f} Ex  ·  1 Chaos = {ctx.rates.exalted_per_chaos:.1f} Ex"
            )
            self.spark_container.hide()
            self.copy_bo_btn.hide()
            self.filter_card.show()
            self._populate_filters(
                ctx.filter_rows,
                use_base=(item.rarity == "Normal"),
                instant_only=instant_buyout_default,
            )

        non_gear_classes = {
            "Waystones",
            "Maps",
            "Precursor Tablets",
            "Tablets",
            "Tablet",
            "Map Fragments",
            "Pinnacle Keys",
            "Relics",
            "Sanctum Relics",
        }
        is_equippable_gear = (
            ctx.mode in ("trade_rare", "unique")
            and item.waystone_tier is None
            and item.item_class not in non_gear_classes
            and item.rarity not in ("Gem", "Currency")
            and "Gem" not in item.item_class
        )
        self.find_upgrade_btn.setVisible(is_equippable_gear)
        is_craftable_item = (
            is_equippable_gear
            or (
                ctx.mode == "trade_rare"
                and item.rarity not in ("Currency", "Gem")
                and "Gem" not in item.item_class
            )
        )
        self.craft_advice_btn.setVisible(is_craftable_item)
        initial_market = ctx.economy_quote.exalted_value if ctx.economy_quote else None
        self._update_my_price_banner(initial_market)
        self._resize_to_content()

    def set_economy_quote_preview(self, quote_obj: EconomyQuote, rates: CurrencyRates) -> None:
        """Hızlı arama veya Piyasa Gezgininden seçilen eşyayı overlay'de gösterir."""
        from ..models import ParsedItem

        fake_item = ParsedItem(
            raw_text=quote_obj.name,
            item_class=quote_obj.category,
            rarity="Unique" if quote_obj.category.startswith("Unique") else "Currency",
            name=quote_obj.name,
            base_type=quote_obj.base_type,
            corrupted=quote_obj.corrupted,
        )
        ctx = PriceCheckContext(
            item=fake_item,
            league=rates.league,
            rates=rates,
            economy_quote=quote_obj,
            trade_url=f"https://www.pathofexile.com/trade2/search/poe2/{rates.league}",
            mode="economy",
        )
        self.set_context(ctx)

    def _set_sparkline(self, points: list[float | None], change_pct: float | None) -> None:
        self.sparkline.set_data(points, change_pct)
        if change_pct is None:
            self.trend_lbl.setText("")
        else:
            sign = "+" if change_pct > 0 else ""
            col = "#3DDC84" if change_pct >= 0 else "#F46060"
            self.trend_lbl.setText(t("overlay.trend_7d", sign=sign, pct=change_pct))
            self.trend_lbl.setStyleSheet(f"color:{col};font-size:11px;font-weight:700;background:transparent;")

    def _populate_filters(
        self,
        rows: list[TradeFilterRow],
        use_base: bool,
        instant_only: bool,
    ) -> None:
        while self.mods_layout.count():
            child = self.mods_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._filter_widgets.clear()

        self.chip_base.blockSignals(True)
        self.chip_instant.blockSignals(True)
        self.chip_match_all.blockSignals(True)
        self.chip_base.setChecked(use_base)
        self.chip_instant.setChecked(instant_only)
        self.chip_match_all.setChecked(False)
        self.chip_base.blockSignals(False)
        self.chip_instant.blockSignals(False)
        self.chip_match_all.blockSignals(False)

        for row in rows:
            fw = _FilterRowWidget(row, self.mods_container)
            fw.changed.connect(self._refresh_trade_url_preview)
            self.mods_layout.addWidget(fw)
            self._filter_widgets.append(fw)
        self.mods_layout.addStretch(1)

    def _refresh_trade_url_preview(self) -> None:
        if self._ctx and self.url_builder is not None:
            rows = [fw.row for fw in self._filter_widgets]
            self._ctx.trade_url = self.url_builder(
                self._ctx,
                rows,
                self.chip_base.isChecked(),
                self.chip_match_all.isChecked(),
                self.chip_instant.isChecked(),
            )

    def _on_search_clicked(self) -> None:
        if not self._ctx:
            return
        self.search_live_btn.setEnabled(False)
        self.search_live_btn.setText(t("overlay.btn.searching"))
        self.status_banner.hide()
        rows = [fw.row for fw in self._filter_widgets]
        self.trade_search_requested.emit(
            self._ctx,
            rows,
            self.chip_base.isChecked(),
            self.chip_match_all.isChecked(),
            self.chip_instant.isChecked(),
        )

    def set_trade_result(self, result: TradeSearchResult) -> None:
        self._last_trade_result = result
        self.search_live_btn.setEnabled(True)
        self.search_live_btn.setText(t("overlay.btn.search_live"))
        if self._ctx:
            self._ctx.trade_url = result.trade_url

        if result.error:
            self.status_banner.setObjectName("ErrorBanner")
            self.status_banner.style().unpolish(self.status_banner)
            self.status_banner.style().polish(self.status_banner)
            self.status_banner_lbl.setText(result.error)
            self.status_banner.show()
            self.listings_card.hide()
            self._resize_to_content()
            return

        if result.warning:
            self.status_banner.setObjectName("WarningBanner")
            self.status_banner.style().unpolish(self.status_banner)
            self.status_banner.style().polish(self.status_banner)
            self.status_banner_lbl.setText(result.warning)
            self.status_banner.show()
        else:
            self.status_banner.hide()

        self._current_listings = list(result.listings)
        if result.median_exalted is not None:
            self.hero_caption_lbl.setText(
                t("overlay.live.cap", total=result.total, sellers=result.unique_seller_count)
            )
            self.hero_value_lbl.setText(f"~{format_exalted_full(result.median_exalted)}")
            min_txt = format_exalted(result.min_exalted)
            max_txt = format_exalted(result.max_exalted)
            div_txt = (
                format_divine(result.median_exalted / self._ctx.rates.exalted_per_divine)
                if (self._ctx and self._ctx.rates.exalted_per_divine > 0)
                else "—"
            )
            self.cross_pill.setText(
                t("overlay.live.cross", min=min_txt, div=div_txt, max=max_txt)
            )
            self._last_bo_text = format_b_o(result.suggested_exalted or result.median_exalted)
            self.copy_bo_btn.setText(self._compact_bo_btn_text())
            self.copy_bo_btn.show()

        self._row_hideout_buttons.clear()
        self._hide_item_preview()
        self.listings_table.setRowCount(len(result.listings))
        for r, lst in enumerate(result.listings):
            ex_item = QTableWidgetItem(format_exalted(lst.exalted_value))
            ex_item.setForeground(QColor("#F3CA63"))
            self.listings_table.setItem(r, 0, ex_item)

            orig_amt = int(lst.original_amount) if lst.original_amount == int(lst.original_amount) else lst.original_amount
            self.listings_table.setItem(r, 1, QTableWidgetItem(f"{orig_amt} {lst.original_currency}"))

            tip_txt = t("overlay.sale.instant") if lst.sale_type == "securable" else t("overlay.sale.whisper")
            tip_item = QTableWidgetItem(tip_txt)
            tip_item.setForeground(QColor("#3DDC84" if lst.sale_type == "securable" else "#AEB7CC"))
            self.listings_table.setItem(r, 2, tip_item)

            self.listings_table.setItem(r, 3, QTableWidgetItem(lst.age_text))
            self.listings_table.setItem(r, 4, QTableWidgetItem(lst.seller))
            self.listings_table.setCellWidget(r, 5, self._build_listing_actions_widget(r, lst))

        if result.listings:
            self.listings_card.show()
        else:
            self.listings_card.hide()

        self._update_my_price_banner(result.median_exalted)
        self._resize_to_content()

    def _build_listing_actions_widget(self, row: int, lst: TradeListing) -> QWidget:
        wrap = QWidget()
        wrap.setStyleSheet("background:transparent;")
        wrap.setProperty("listing_row", row)
        wrap.setMouseTracking(True)
        wrap.installEventFilter(self)

        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(4)

        trade_btn = QPushButton(t("overlay.btn.row_trade"))
        trade_btn.setObjectName("RowTradeBtn")
        trade_btn.setFixedHeight(22)
        trade_btn.setToolTip(t("overlay.tip.row_trade"))
        trade_btn.setProperty("listing_row", row)
        trade_btn.setMouseTracking(True)
        trade_btn.installEventFilter(self)
        trade_btn.clicked.connect(
            lambda _=False, url=lst.seller_url: self.open_trade_url_requested.emit(url) if url else None
        )
        lay.addWidget(trade_btn)

        is_securable = lst.sale_type == "securable" or bool(lst.hideout_token)
        if lst.continue_token:
            ho_txt = t("overlay.btn.row_confirm")
            ho_tip = t("overlay.tip.row_hideout")
            ho_obj = "RowHideoutBtn"
        elif is_securable:
            ho_txt = t("overlay.btn.row_hideout")
            ho_tip = t("overlay.tip.row_hideout")
            ho_obj = "RowHideoutBtn"
        else:
            ho_txt = t("overlay.btn.row_whisper")
            ho_tip = t("overlay.tip.row_whisper")
            ho_obj = "RowWhisperBtn"

        ho_btn = QPushButton(ho_txt)
        ho_btn.setObjectName(ho_obj)
        ho_btn.setFixedHeight(22)
        ho_btn.setToolTip(ho_tip)
        ho_btn.setProperty("listing_row", row)
        ho_btn.setMouseTracking(True)
        ho_btn.installEventFilter(self)
        ho_btn.clicked.connect(lambda _=False, target=lst, b=ho_btn: self._on_listing_hideout_clicked(target, b))
        lay.addWidget(ho_btn)

        self._row_hideout_buttons.append((lst, ho_btn))
        return wrap

    def _on_listing_hideout_clicked(self, listing: TradeListing, _btn: QPushButton) -> None:
        self.status_banner.setObjectName("WarningBanner")
        self.status_banner.style().unpolish(self.status_banner)
        self.status_banner.style().polish(self.status_banner)
        self.status_banner_lbl.setText(t("trade.action.sending", seller=listing.seller))
        self.status_banner.show()
        self._resize_to_content()
        self.hideout_travel_requested.emit(listing)

    def show_action_feedback(self, message: str, kind: str = "warning", listing: TradeListing | None = None) -> None:
        obj = "SuccessBanner" if kind == "success" else ("ErrorBanner" if kind == "error" else "WarningBanner")
        self.status_banner.setObjectName(obj)
        self.status_banner.style().unpolish(self.status_banner)
        self.status_banner.style().polish(self.status_banner)
        self.status_banner_lbl.setText(message)
        self.status_banner.show()
        if listing is not None:
            for item_lst, btn in self._row_hideout_buttons:
                if item_lst is listing or (listing.listing_id and item_lst.listing_id == listing.listing_id):
                    if item_lst.continue_token:
                        btn.setText(t("overlay.btn.row_confirm"))
                    else:
                        is_sec = item_lst.sale_type == "securable" or bool(item_lst.hideout_token)
                        btn.setText(t("overlay.btn.row_hideout") if is_sec else t("overlay.btn.row_whisper"))
        self._resize_to_content()

    def _on_listing_cell_entered(self, row: int, _col: int) -> None:
        self._show_listing_preview(row)

    def _show_listing_preview(self, row: int) -> None:
        if not (0 <= row < len(self._current_listings)):
            self._hide_item_preview()
            return
        if self._preview_row == row and self._preview_popup.isVisible():
            return
        self._preview_row = row
        lst = self._current_listings[row]
        vp = self.listings_table.viewport()
        y_pos = self.listings_table.rowViewportPosition(row)
        row_h = self.listings_table.rowHeight(row) or 30
        global_y = vp.mapToGlobal(QPoint(0, y_pos)).y()
        anchor_rect = QRect(self.frameGeometry().left(), global_y, self.frameGeometry().width(), row_h)
        self._preview_popup.show_for_listing(lst, anchor_rect)

    def _hide_item_preview(self) -> None:
        self._preview_row = -1
        if hasattr(self, "_preview_popup"):
            self._preview_popup.hide_preview()

    def eventFilter(self, watched, event) -> bool:
        etype = event.type()
        if watched is self.listings_table.viewport():
            if etype == QEvent.Type.MouseMove:
                idx = self.listings_table.indexAt(event.position().toPoint())
                if idx.isValid():
                    self._show_listing_preview(idx.row())
                else:
                    self._hide_item_preview()
            elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
                vp = self.listings_table.viewport()
                if not vp.rect().contains(vp.mapFromGlobal(QCursor.pos())):
                    self._hide_item_preview()
        elif watched is not None and watched.property("listing_row") is not None:
            if etype in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                row_val = watched.property("listing_row")
                if isinstance(row_val, int):
                    self._show_listing_preview(row_val)
            elif etype == QEvent.Type.Leave:
                vp = self.listings_table.viewport()
                if not vp.rect().contains(vp.mapFromGlobal(QCursor.pos())):
                    self._hide_item_preview()
        return super().eventFilter(watched, event)

    def set_quick_results(self, quotes: list[EconomyQuote]) -> None:
        self._quick_results = list(quotes[:25])
        self.quick_table.setRowCount(len(self._quick_results))
        for r, q in enumerate(self._quick_results):
            self.quick_table.setItem(r, 0, QTableWidgetItem(q.name))
            self.quick_table.setItem(r, 1, QTableWidgetItem(category_label(q.category)))
            ex_item = QTableWidgetItem(format_exalted(q.exalted_value))
            ex_item.setForeground(QColor("#F3CA63"))
            self.quick_table.setItem(r, 2, ex_item)
            chg_txt = "—" if q.change_7d is None else f"{'+' if q.change_7d > 0 else ''}{q.change_7d:.1f}%"
            chg_item = QTableWidgetItem(chg_txt)
            if q.change_7d is not None:
                chg_item.setForeground(QColor("#3DDC84" if q.change_7d >= 0 else "#F46060"))
            self.quick_table.setItem(r, 3, chg_item)

    def _on_quick_row_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._quick_results):
            self.quick_item_selected.emit(self._quick_results[row])

    def _on_listing_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._current_listings):
            url = self._current_listings[row].seller_url
            if url:
                self.open_trade_url_requested.emit(url)

    def _compact_bo_btn_text(self) -> str:
        short = (
            self._last_bo_text
            .replace("~b/o ", "~")
            .replace(" exalted", " ex")
            .replace(" divine", " div")
            .replace(" chaos", " c")
        )
        self.copy_bo_btn.setToolTip(t("overlay.bo.tip", bo=self._last_bo_text))
        return t("overlay.bo.btn", short=short)

    def _copy_bo_note(self) -> None:
        QApplication.clipboard().setText(self._last_bo_text)
        self.copy_bo_btn.setText(t("overlay.bo.copied"))
        QTimer.singleShot(1400, lambda: self.copy_bo_btn.setText(self._compact_bo_btn_text()))

    def _emit_open_trade_url(self) -> None:
        if self._ctx and self._ctx.trade_url:
            self.open_trade_url_requested.emit(self._ctx.trade_url)

    def _emit_find_upgrade(self) -> None:
        if self._ctx and self._ctx.item:
            self.find_upgrade_requested.emit(self._ctx.item)

    def _emit_craft_advice(self) -> None:
        if self._ctx and self._ctx.item:
            self.craft_advice_requested.emit(self._ctx.item)

    def _handle_close(self) -> None:
        self._hide_item_preview()
        self.hide()
        self.closed_requested.emit()

    def show_near_cursor(self, cursor_pos: tuple[int, int] | None) -> None:
        self._hide_item_preview()
        self._resize_to_content()
        screen = QGuiApplication.primaryScreen()
        if cursor_pos is not None:
            pt = QPoint(cursor_pos[0] + 18, cursor_pos[1] - 30)
            target_screen = QGuiApplication.screenAt(QPoint(cursor_pos[0], cursor_pos[1]))
            if target_screen:
                screen = target_screen
        else:
            geom = screen.availableGeometry() if screen else None
            pt = QPoint(
                (geom.center().x() - self.width() // 2) if geom else 200,
                (geom.center().y() - self.height() // 2) if geom else 120,
            )

        if screen:
            avail = screen.availableGeometry()
            x = max(avail.left() + 8, min(pt.x(), avail.right() - self.width() - 8))
            y = max(avail.top() + 8, min(pt.y(), avail.bottom() - self.height() - 8))
            self.move(x, y)

        self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._resize_to_content()

    def hideEvent(self, event) -> None:
        self._hide_item_preview()
        super().hideEvent(event)

    def leaveEvent(self, event) -> None:
        self._hide_item_preview()
        super().leaveEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._handle_close()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 56:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

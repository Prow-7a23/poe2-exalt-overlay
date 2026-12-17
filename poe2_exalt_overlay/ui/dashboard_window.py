"""Kontrol Paneli penceresi: Piyasa Gezgini, Test/Pano Sorgulama, Geçmiş ve Ayarlar."""

from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QCursor, QGuiApplication, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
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
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..economy_client import ALL_EXCHANGE_CATEGORIES, ALL_STASH_CATEGORIES
from ..i18n import (
    SUPPORTED_LANGUAGES,
    category_label,
    craft_budget_label,
    craft_risk_label,
    sample_label,
    set_language,
    shop_verdict_label,
    slot_label,
    t,
    upgrade_verdict_label,
)
from ..models import (
    CraftPlanResult,
    CraftRecommendation,
    CurrencyRates,
    EconomyQuote,
    ModOrigin,
    ParsedItem,
    ShopItemAudit,
    ShopScanResult,
    SoldShopEvent,
    TradeFilterRow,
    TradeListing,
    UpgradeCandidate,
    UpgradeSearchOptions,
    UpgradeSearchResult,
)
from ..samples import SAMPLES
from ..upgrade_finder import SLOT_ORDER, summarize_equipped_item
from ..win_hook import IS_WINDOWS, set_window_topmost
from .item_preview_popup import ItemPreviewPopup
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

_UPGRADE_VERDICT_COLORS: dict[str, str] = {
    "big_upgrade": "#3DDC84",
    "upgrade": "#7CE8A6",
    "sidegrade": "#F3CA63",
    "uncertain": "#9DA7BE",
}

_CRAFT_RISK_COLORS: dict[str, str] = {
    "safe": "#3DDC84",
    "medium": "#F3CA63",
    "high": "#F46060",
}

_CRAFT_BUDGET_COLORS: dict[str, str] = {
    "budget": "#7CE8A6",
    "mid": "#6EA8FE",
    "endgame": "#D17CF2",
}


class _UpgradeFilterRowWidget(QWidget):
    """Yükseltme araması için kompakt mod/istatistik filtre satırı."""

    def __init__(self, row: TradeFilterRow, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row = row
        self.setMinimumHeight(24)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 1, 4, 1)
        lay.setSpacing(6)

        self.checkbox = QCheckBox()
        self.checkbox.setChecked(row.enabled)
        self.checkbox.setEnabled(bool(row.stat_id or row.filter_kind))
        self.checkbox.setToolTip(row.note if row.note and not (row.stat_id or row.filter_kind) else t("dash.upg.flt_tip"))
        self.checkbox.toggled.connect(self._on_changed)
        lay.addWidget(self.checkbox)

        tag_lbl = QLabel(row.tier_tag or row.origin_tag)
        tag_lbl.setFixedWidth(48)
        tag_lbl.setFixedHeight(18)
        tag_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if row.origin_tag == "SKILL":
            tag_lbl.setStyleSheet(
                "background:#1B2730;border:1px solid #C89B3C;border-radius:3px;color:#6FE7D8;font-size:10px;font-weight:700;"
            )
        elif row.is_key_mod:
            tag_lbl.setStyleSheet(
                "background:#242B3D;border:1px solid #39445F;border-radius:3px;color:#F3CA63;font-size:10px;font-weight:700;"
            )
        else:
            tag_lbl.setStyleSheet(
                "background:#1D2230;border:1px solid #2F384E;border-radius:3px;color:#9DA7BE;font-size:10px;font-weight:600;"
            )
        lay.addWidget(tag_lbl)

        text_lbl = QLabel(row.label)
        text_lbl.setToolTip(row.label)
        text_lbl.setStyleSheet("color:#D4DAE8;background:transparent;font-size:11px;")
        lay.addWidget(text_lbl, 1)

        if row.note:
            note_lbl = QLabel(row.note)
            note_lbl.setStyleSheet("color:#7E879E;background:transparent;font-size:10px;")
            lay.addWidget(note_lbl)

        self.min_spin: QDoubleSpinBox | None = None
        if row.value is not None and row.filter_kind != "corrupted":
            spin = QDoubleSpinBox()
            spin.setRange(-99999.0, 99999.0)
            spin.setDecimals(1 if abs(row.value) < 100 and row.value != int(row.value) else 0)
            spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            spin.setFixedWidth(64)
            spin.setFixedHeight(20)
            spin.setPrefix("≥")
            spin.setValue(row.min_val if row.min_val is not None else row.value)
            spin.valueChanged.connect(self._on_changed)
            lay.addWidget(spin)
            self.min_spin = spin

    def _on_changed(self) -> None:
        self.row.enabled = self.checkbox.isChecked()
        if self.min_spin is not None:
            self.row.min_val = float(self.min_spin.value())


class DashboardWindow(QMainWindow):
    """Sistem tepsisinden veya başlangıçta açılan yönetim penceresi."""

    _DEFAULT_WINDOW_SIZE = (1180, 730)
    _DEFAULT_SPLITTER_SIZES: dict[str, list[int]] = {
        "upg_h": [232, 796],
        "upg_v": [118, 360],
        "shop_v": [330, 128],
        "craft_h": [295, 733],
        "craft_v": [335, 165],
    }
    _DEFAULT_TABLE_WIDTHS: dict[str, list[int]] = {
        "market": [310, 140, 105, 95, 95, 78, 140],
        "shop": [68, 290, 102, 102, 76, 128, 60, 118],
        "sold": [240, 78, 106, 66, 480],
        "gear_list": [76, 124],
        "upg_results": [56, 104, 136, 116, 148, 38, 92, 148],
        "craft_steps": [34, 100, 155, 42, 114, 96, 178],
        "history": [76, 380, 96, 136, 260],
    }

    refresh_requested = Signal(bool)  # include_all_categories
    check_text_requested = Signal(str)
    open_quote_requested = Signal(object)
    open_trade_url_requested = Signal(str)
    market_filter_changed = Signal(str, str, bool)  # query, category, include_all
    settings_saved = Signal(dict)
    layout_changed = Signal(dict)

    shop_scan_requested = Signal(str)
    shop_audit_item_requested = Signal(object)
    shop_batch_audit_requested = Signal(list)
    shop_batch_stop_requested = Signal()
    shop_open_overlay_requested = Signal(object)
    shop_open_site_requested = Signal(str)

    upgrade_paste_gear_requested = Signal()
    upgrade_load_sample_requested = Signal()
    upgrade_remove_gear_requested = Signal(str)
    upgrade_gear_selected = Signal(str, float, str)  # slot, min_gain_pct, primary_metric
    upgrade_search_requested = Signal(object, list, object)  # ParsedItem, rows, UpgradeSearchOptions
    upgrade_open_trade_requested = Signal(object, list, object)
    upgrade_hideout_requested = Signal(object)  # TradeListing
    upgrade_send_to_craft_requested = Signal(object)  # ParsedItem

    craft_paste_requested = Signal()
    craft_load_sample_requested = Signal()
    craft_gear_selected = Signal(str)  # slot name
    craft_options_changed = Signal(object, str, str)  # ParsedItem, budget_mode, goal
    craft_send_to_upgrade_requested = Signal(object)  # ParsedItem
    craft_refresh_prices_requested = Signal()

    overlay_mode_toggled = Signal(bool)
    hidden_to_game_requested = Signal()
    language_changed = Signal(str)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        set_language(config.language)
        self._overlay_mode: bool = bool(config.dashboard_overlay_mode)
        self._market_rows: list[EconomyQuote] = []
        self._history_entries: list[dict] = []
        self._shop_scan_result: ShopScanResult | None = None
        self._filtered_shop_items: list[ShopItemAudit] = []
        self._shop_batch_running: bool = False
        self._last_rates: CurrencyRates | None = None
        self._last_leagues: list[dict[str, str]] = []
        self._last_active_league: str = ""
        self._last_upgrade_result: UpgradeSearchResult | None = None
        self._settings_form_labels: dict[str, QLabel] = {}
        self._sample_btns: list[tuple[str, QPushButton]] = []
        self._shop_status_is_default: bool = True
        self._upg_status_is_default: bool = True
        self._craft_status_is_default: bool = True

        self._equipped_gear: dict[str, ParsedItem] = {}
        self._selected_gear_slot: str = ""
        self._upgrade_current_item: ParsedItem | None = None
        self._upgrade_filter_widgets: list[_UpgradeFilterRowWidget] = []
        self._upgrade_candidates: list[UpgradeCandidate] = []
        self._upg_row_hideout_buttons: list[tuple[TradeListing, QPushButton]] = []
        self._upg_preview_row: int = -1
        self._upg_preview_popup = ItemPreviewPopup()

        self._craft_current_item: ParsedItem | None = None
        self._craft_plan: CraftPlanResult | None = None
        self._craft_visible_recs: list[CraftRecommendation] = []

        self._restoring_layout: bool = True
        self._managed_splitters: dict[str, QSplitter] = {}
        self._managed_tables: dict[str, QTableWidget] = {}
        self._layout_save_timer = QTimer(self)
        self._layout_save_timer.setSingleShot(True)
        self._layout_save_timer.setInterval(350)
        self._layout_save_timer.timeout.connect(self._emit_layout_changed)

        self.setWindowTitle(t("dash.title"))
        self.setWindowIcon(create_exalt_icon())
        self.resize(*self._DEFAULT_WINDOW_SIZE)

        self._build_ui()
        self.tabs.currentChanged.connect(lambda _idx: self._hide_upgrade_preview())
        self.load_config_into_ui(config)
        self.apply_ui_layout(config.ui_layout)
        self._restoring_layout = False

    def _make_kpi_card(self, caption: str, initial_val: str, color: str) -> tuple[QFrame, QLabel, QLabel]:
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
        return card, cap, val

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
        hdr_lay.setContentsMargins(12, 9, 12, 9)
        hdr_lay.setSpacing(8)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(create_exalt_icon(34).pixmap(34, 34))
        icon_lbl.setStyleSheet("background:transparent;")
        hdr_lay.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.brand_lbl = QLabel(t("dash.brand"))
        self.brand_lbl.setStyleSheet("font-size:16px;font-weight:700;color:#F3CA63;background:transparent;")
        self.ticker_lbl = QLabel(t("dash.ticker.loading"))
        self.ticker_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.ticker_lbl.setStyleSheet("color:#B5BED4;font-size:12px;background:transparent;")
        title_box.addWidget(self.brand_lbl)
        title_box.addWidget(self.ticker_lbl)
        hdr_lay.addLayout(title_box, 1)

        self.league_badge = QLabel(t("dash.league_badge", league="—"))
        self.league_badge.setObjectName("GoldPill")
        hdr_lay.addWidget(self.league_badge)

        self.overlay_mode_btn = QPushButton(t("dash.btn.overlay_on"))
        self.overlay_mode_btn.setObjectName("ChipButton")
        self.overlay_mode_btn.setCheckable(True)
        self.overlay_mode_btn.setChecked(self._overlay_mode)
        self.overlay_mode_btn.setToolTip(t("dash.tip.overlay_mode"))
        self.overlay_mode_btn.clicked.connect(self._on_overlay_mode_btn_clicked)
        hdr_lay.addWidget(self.overlay_mode_btn)

        self.hide_to_game_btn = QPushButton(t("dash.btn.hide_to_game"))
        self.hide_to_game_btn.setToolTip(t("dash.tip.hide_to_game"))
        self.hide_to_game_btn.clicked.connect(self.hide_to_game)
        hdr_lay.addWidget(self.hide_to_game_btn)

        self.refresh_btn = QPushButton(t("dash.btn.refresh"))
        self.refresh_btn.setObjectName("GoldButton")
        self.refresh_btn.clicked.connect(lambda: self.refresh_requested.emit(self.all_cats_chk.isChecked()))
        hdr_lay.addWidget(self.refresh_btn)

        self.reset_layout_btn = QPushButton(t("dash.btn.reset_layout"))
        self.reset_layout_btn.setToolTip(t("dash.tip.reset_layout"))
        self.reset_layout_btn.clicked.connect(self.reset_ui_layout)
        hdr_lay.addWidget(self.reset_layout_btn)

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
        self.cat_combo.addItem(t("cat.ALL"), "ALL")
        for cat in ALL_EXCHANGE_CATEGORIES + ALL_STASH_CATEGORIES:
            self.cat_combo.addItem(category_label(cat), cat)
        self.cat_combo.currentIndexChanged.connect(self._emit_market_filter)
        ctrl_row.addWidget(self.cat_combo)

        self.market_search = QLineEdit()
        self.market_search.setPlaceholderText(t("dash.mkt.ph"))
        self.market_search.textChanged.connect(self._emit_market_filter)
        ctrl_row.addWidget(self.market_search, 1)

        self.all_cats_chk = QCheckBox(t("dash.mkt.all_cats"))
        self.all_cats_chk.setToolTip(t("dash.mkt.all_cats_tip"))
        self.all_cats_chk.toggled.connect(self._emit_market_filter)
        ctrl_row.addWidget(self.all_cats_chk)

        self.show_overlay_btn = QPushButton(t("dash.mkt.show_overlay"))
        self.show_overlay_btn.clicked.connect(self._open_selected_market_row)
        ctrl_row.addWidget(self.show_overlay_btn)

        m_lay.addLayout(ctrl_row)

        self.market_table = QTableWidget(0, 7)
        self.market_table.setHorizontalHeaderLabels([
            t("dash.mkt.col.item"),
            t("dash.mkt.col.cat"),
            t("dash.mkt.col.ex"),
            t("dash.mkt.col.div"),
            t("dash.mkt.col.chaos"),
            t("dash.mkt.col.chg"),
            t("dash.mkt.col.vol"),
        ])
        self.market_table.setAlternatingRowColors(True)
        self.market_table.verticalHeader().setVisible(False)
        self.market_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.market_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._configure_resizable_table("market", self.market_table)
        self.market_table.cellDoubleClicked.connect(lambda r, _c: self._open_market_row(r))
        m_lay.addWidget(self.market_table, 1)

        self.tabs.addTab(market_tab, t("dash.tab.market"))

        # --- Sekme 2: Dükkanım (Satış Takibi) ---
        shop_tab = QWidget()
        sh_lay = QVBoxLayout(shop_tab)
        sh_lay.setContentsMargins(10, 10, 10, 10)
        sh_lay.setSpacing(8)

        shop_ctrl = QHBoxLayout()
        shop_ctrl.setSpacing(8)
        self.shop_acct_lbl = QLabel(t("dash.shop.acct_lbl"))
        self.shop_acct_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        shop_ctrl.addWidget(self.shop_acct_lbl)

        self.shop_account_edit = QLineEdit()
        self.shop_account_edit.setPlaceholderText(t("dash.shop.acct_ph"))
        self.shop_account_edit.setMinimumWidth(220)
        self.shop_account_edit.textChanged.connect(self._sync_shop_to_settings_account)
        shop_ctrl.addWidget(self.shop_account_edit, 1)

        self.shop_scan_btn = QPushButton(t("dash.shop.scan"))
        self.shop_scan_btn.setObjectName("GoldButton")
        self.shop_scan_btn.clicked.connect(self._on_scan_shop_clicked)
        shop_ctrl.addWidget(self.shop_scan_btn)

        self.shop_batch_btn = QPushButton(t("dash.shop.batch"))
        self.shop_batch_btn.setToolTip(t("dash.shop.batch_tip"))
        self.shop_batch_btn.clicked.connect(self._on_batch_audit_clicked)
        shop_ctrl.addWidget(self.shop_batch_btn)

        self.shop_tab_combo = QComboBox()
        self.shop_tab_combo.addItem(t("dash.shop.all_tabs"), "ALL")
        self.shop_tab_combo.currentIndexChanged.connect(self._render_shop_table)
        shop_ctrl.addWidget(self.shop_tab_combo)

        self.shop_site_btn = QPushButton(t("dash.shop.site"))
        self.shop_site_btn.clicked.connect(
            lambda: self.shop_open_site_requested.emit(self.shop_account_edit.text().strip())
        )
        shop_ctrl.addWidget(self.shop_site_btn)
        sh_lay.addLayout(shop_ctrl)

        # KPI Özet Şeridi
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        c1, self.kpi_total_cap, self.kpi_total_val = self._make_kpi_card(
            t("dash.shop.kpi.total_cap"), t("dash.shop.kpi.total_init"), "#F3CA63"
        )
        c2, self.kpi_under_cap, self.kpi_under_val = self._make_kpi_card(
            t("dash.shop.kpi.under_cap"), t("dash.shop.kpi.zero_items"), "#F46060"
        )
        c3, self.kpi_over_cap, self.kpi_over_val = self._make_kpi_card(
            t("dash.shop.kpi.over_cap"), t("dash.shop.kpi.zero_items"), "#D17CF2"
        )
        c4, self.kpi_sold_cap, self.kpi_sold_val = self._make_kpi_card(
            t("dash.shop.kpi.sold_cap"), t("dash.shop.kpi.zero_sales"), "#3DDC84"
        )
        for c in (c1, c2, c3, c4):
            kpi_row.addWidget(c, 1)
        sh_lay.addLayout(kpi_row)

        # Bilgilendirme / Uyarı / Hata şeridi
        self.shop_status_banner = QFrame()
        self.shop_status_banner.setObjectName("WarningBanner")
        ssb_lay = QHBoxLayout(self.shop_status_banner)
        ssb_lay.setContentsMargins(10, 6, 10, 6)
        self.shop_status_lbl = QLabel(t("dash.shop.hint_default"))
        self.shop_status_lbl.setWordWrap(True)
        self.shop_status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.shop_status_lbl.setStyleSheet("color:#F3CA63;background:transparent;font-size:11px;")
        ssb_lay.addWidget(self.shop_status_lbl)
        sh_lay.addWidget(self.shop_status_banner)

        # Ana Dükkan & Son Satılanlar (Dikey Splitter ile Boyutlandırılabilir)
        shop_top = QWidget()
        shop_top.setMinimumHeight(150)
        shop_top_lay = QVBoxLayout(shop_top)
        shop_top_lay.setContentsMargins(0, 0, 0, 0)
        shop_top_lay.setSpacing(8)

        self.shop_table = QTableWidget(0, 8)
        self.shop_table.setHorizontalHeaderLabels([
            t("dash.shop.col.tab"),
            t("dash.shop.col.item"),
            t("dash.shop.col.listed"),
            t("dash.shop.col.market"),
            t("dash.shop.col.diff"),
            t("dash.shop.col.status"),
            t("dash.shop.col.age"),
            t("dash.shop.col.sug"),
        ])
        self.shop_table.setAlternatingRowColors(True)
        self.shop_table.verticalHeader().setVisible(False)
        self.shop_table.verticalHeader().setDefaultSectionSize(38)
        self.shop_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.shop_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._configure_resizable_table("shop", self.shop_table)
        self.shop_table.cellDoubleClicked.connect(lambda r, _c: self._open_shop_row_overlay(r))
        shop_top_lay.addWidget(self.shop_table, 1)

        # Satır Aksiyon Çubuğu
        shop_act = QHBoxLayout()
        shop_act.setSpacing(8)
        self.shop_compare_row_btn = QPushButton(t("dash.shop.btn.cmp"))
        self.shop_compare_row_btn.clicked.connect(self._compare_selected_shop_row)
        shop_act.addWidget(self.shop_compare_row_btn)

        self.shop_overlay_row_btn = QPushButton(t("dash.shop.btn.ovl"))
        self.shop_overlay_row_btn.clicked.connect(self._open_selected_shop_overlay)
        shop_act.addWidget(self.shop_overlay_row_btn)

        self.shop_copy_bo_btn = QPushButton(t("dash.shop.btn.copy_bo"))
        self.shop_copy_bo_btn.clicked.connect(self._copy_selected_shop_suggested)
        shop_act.addWidget(self.shop_copy_bo_btn)

        self.shop_open_item_trade_btn = QPushButton(t("dash.shop.btn.similar"))
        self.shop_open_item_trade_btn.clicked.connect(self._open_selected_shop_item_trade)
        shop_act.addWidget(self.shop_open_item_trade_btn)

        shop_act.addStretch(1)
        self.shop_dbl_hint_lbl = QLabel(t("dash.shop.dbl_hint"))
        self.shop_dbl_hint_lbl.setStyleSheet("color:#8E97AD;font-size:11px;background:transparent;")
        shop_act.addWidget(self.shop_dbl_hint_lbl)
        shop_top_lay.addLayout(shop_act)

        # Satılan / Kalkan Eşyalar Bölümü
        sold_bottom = QWidget()
        sold_bottom.setMinimumHeight(86)
        sold_bottom_lay = QVBoxLayout(sold_bottom)
        sold_bottom_lay.setContentsMargins(0, 4, 0, 0)
        sold_bottom_lay.setSpacing(6)

        self.sold_hdr_lbl = QLabel(t("dash.shop.sold_hdr"))
        self.sold_hdr_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.sold_hdr_lbl.setStyleSheet("color:#CFD6E6;font-size:12px;font-weight:700;background:transparent;padding-top:2px;")
        sold_bottom_lay.addWidget(self.sold_hdr_lbl)

        self.sold_table = QTableWidget(0, 5)
        self.sold_table.setHorizontalHeaderLabels([
            t("dash.shop.sold.col.item"),
            t("dash.shop.sold.col.tab"),
            t("dash.shop.sold.col.price"),
            t("dash.shop.sold.col.dur"),
            t("dash.shop.sold.col.hint"),
        ])
        self.sold_table.setAlternatingRowColors(True)
        self.sold_table.verticalHeader().setVisible(False)
        self.sold_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sold_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._configure_resizable_table("sold", self.sold_table)
        self.sold_table.setMinimumHeight(60)
        sold_bottom_lay.addWidget(self.sold_table, 1)

        self.shop_v_splitter = QSplitter(Qt.Orientation.Vertical)
        self.shop_v_splitter.addWidget(shop_top)
        self.shop_v_splitter.addWidget(sold_bottom)
        self._register_splitter("shop_v", self.shop_v_splitter)
        sh_lay.addWidget(self.shop_v_splitter, 1)

        self.tabs.addTab(shop_tab, t("dash.tab.shop"))

        # --- Sekme 3: Yükseltme Bul (Ekipmanım) ---
        upgrade_tab = QWidget()
        up_main = QHBoxLayout(upgrade_tab)
        up_main.setContentsMargins(10, 10, 10, 10)
        up_main.setSpacing(8)

        # Sol Panel: Giydiğim Eşyalarım
        left_card = QFrame()
        left_card.setObjectName("SurfaceCard")
        left_card.setMinimumWidth(180)
        left_lay = QVBoxLayout(left_card)
        left_lay.setContentsMargins(10, 10, 10, 10)
        left_lay.setSpacing(8)

        self.upg_left_hdr_lbl = QLabel(t("dash.upg.left_hdr"))
        self.upg_left_hdr_lbl.setStyleSheet("color:#F3CA63;font-size:13px;font-weight:700;background:transparent;")
        left_lay.addWidget(self.upg_left_hdr_lbl)

        self.upg_left_hint_lbl = QLabel(t("dash.upg.left_hint"))
        self.upg_left_hint_lbl.setWordWrap(True)
        self.upg_left_hint_lbl.setStyleSheet("color:#8E97AD;font-size:11px;background:transparent;")
        left_lay.addWidget(self.upg_left_hint_lbl)

        self.gear_list_table = QTableWidget(0, 2)
        self.gear_list_table.setHorizontalHeaderLabels([
            t("dash.upg.gear_col.slot"),
            t("dash.upg.gear_col.item"),
        ])
        self.gear_list_table.setAlternatingRowColors(True)
        self.gear_list_table.verticalHeader().setVisible(False)
        self.gear_list_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.gear_list_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._configure_resizable_table("gear_list", self.gear_list_table)
        self.gear_list_table.verticalHeader().setDefaultSectionSize(42)
        self.gear_list_table.cellClicked.connect(self._on_gear_table_clicked)
        left_lay.addWidget(self.gear_list_table, 1)

        self.upg_paste_btn = QPushButton(t("dash.upg.paste_btn"))
        self.upg_paste_btn.setObjectName("GoldButton")
        self.upg_paste_btn.clicked.connect(self.upgrade_paste_gear_requested.emit)
        left_lay.addWidget(self.upg_paste_btn)

        left_sub_btns = QHBoxLayout()
        left_sub_btns.setSpacing(6)
        self.upg_sample_btn = QPushButton(t("dash.upg.sample_btn"))
        self.upg_sample_btn.setToolTip(t("dash.upg.sample_tip"))
        self.upg_sample_btn.clicked.connect(self.upgrade_load_sample_requested.emit)
        left_sub_btns.addWidget(self.upg_sample_btn, 1)

        self.upg_remove_btn = QPushButton(t("dash.upg.remove_btn"))
        self.upg_remove_btn.clicked.connect(self._on_remove_gear_clicked)
        left_sub_btns.addWidget(self.upg_remove_btn)
        left_lay.addLayout(left_sub_btns)

        # Sağ Panel: Bütçe & Kriter + Sonuçlar
        right_panel = QWidget()
        right_panel.setMinimumWidth(380)
        right_col = QVBoxLayout(right_panel)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(8)

        crit_card = QFrame()
        crit_card.setObjectName("GoldCard")
        crit_lay = QVBoxLayout(crit_card)
        crit_lay.setContentsMargins(10, 9, 10, 9)
        crit_lay.setSpacing(7)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        self.upg_budget_lbl = QLabel(t("dash.upg.budget_lbl"))
        self.upg_budget_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        row1.addWidget(self.upg_budget_lbl)

        self.upg_budget_spin = QDoubleSpinBox()
        self.upg_budget_spin.setRange(0.0, 100000.0)
        self.upg_budget_spin.setDecimals(1)
        self.upg_budget_spin.setValue(20.0)
        self.upg_budget_spin.setFixedWidth(84)
        row1.addWidget(self.upg_budget_spin)

        self.upg_currency_combo = QComboBox()
        self.upg_currency_combo.addItem(t("dash.upg.cur.ex_eq"), "exalted_eq")
        self.upg_currency_combo.addItem(t("dash.upg.cur.ex_only"), "exalted")
        self.upg_currency_combo.addItem(t("dash.upg.cur.div"), "divine")
        self.upg_currency_combo.addItem(t("dash.upg.cur.chaos"), "chaos")
        row1.addWidget(self.upg_currency_combo)

        self.upg_lvl_lbl = QLabel(t("dash.upg.max_lvl_lbl"))
        self.upg_lvl_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        row1.addWidget(self.upg_lvl_lbl)

        self.upg_max_lvl_spin = QSpinBox()
        self.upg_max_lvl_spin.setRange(0, 100)
        self.upg_max_lvl_spin.setSpecialValueText(t("dash.upg.unlimited"))
        self.upg_max_lvl_spin.setFixedWidth(98)
        self.upg_max_lvl_spin.setToolTip(t("dash.upg.max_lvl_tip"))
        self.upg_max_lvl_spin.valueChanged.connect(self._sync_upg_lvl_to_settings)
        row1.addWidget(self.upg_max_lvl_spin)

        self.upg_gain_lbl = QLabel(t("dash.upg.min_gain_lbl"))
        self.upg_gain_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        row1.addWidget(self.upg_gain_lbl)

        self.upg_gain_combo = QComboBox()
        self.upg_gain_combo.addItem("+10%", 10.0)
        self.upg_gain_combo.addItem("+20%", 20.0)
        self.upg_gain_combo.addItem("+35%", 35.0)
        self.upg_gain_combo.addItem(t("dash.upg.gain.ge0"), 0.0)
        self.upg_gain_combo.currentIndexChanged.connect(self._emit_upgrade_criteria_refresh)
        row1.addWidget(self.upg_gain_combo)
        row1.addStretch(1)
        crit_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.upg_metric_lbl = QLabel(t("dash.upg.metric_lbl"))
        self.upg_metric_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        row2.addWidget(self.upg_metric_lbl)

        self.upg_metric_combo = QComboBox()
        self.upg_metric_combo.addItem(t("dash.upg.metric.auto"), "auto")
        self.upg_metric_combo.addItem(t("dash.upg.metric.dps"), "dps")
        self.upg_metric_combo.addItem(t("dash.upg.metric.pdps"), "pdps")
        self.upg_metric_combo.addItem(t("dash.upg.metric.edps"), "edps")
        self.upg_metric_combo.addItem(t("dash.upg.metric.defence"), "defence")
        self.upg_metric_combo.addItem(t("dash.upg.metric.life_res"), "life_res")
        self.upg_metric_combo.currentIndexChanged.connect(self._emit_upgrade_criteria_refresh)
        row2.addWidget(self.upg_metric_combo)

        self.upg_sort_lbl = QLabel(t("dash.upg.sort_lbl"))
        self.upg_sort_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        row2.addWidget(self.upg_sort_lbl)

        self.upg_sort_combo = QComboBox()
        self.upg_sort_combo.addItem(t("dash.upg.sort.best"), "best_in_budget")
        self.upg_sort_combo.addItem(t("dash.upg.sort.cheap"), "cheapest_upgrade")
        row2.addWidget(self.upg_sort_combo)

        self.upg_instant_chk = QCheckBox(t("dash.upg.instant_chk"))
        self.upg_instant_chk.setChecked(True)
        row2.addWidget(self.upg_instant_chk)

        self.upg_uniques_chk = QCheckBox(t("dash.upg.uniques_chk"))
        self.upg_uniques_chk.setChecked(True)
        row2.addWidget(self.upg_uniques_chk)

        self.upg_same_base_chk = QCheckBox(t("dash.upg.same_base_chk"))
        self.upg_same_base_chk.toggled.connect(self._on_same_base_toggled)
        row2.addWidget(self.upg_same_base_chk)
        row2.addStretch(1)
        crit_lay.addLayout(row2)

        row_name = QHBoxLayout()
        row_name.setSpacing(8)
        self.upg_name_lbl = QLabel(t("dash.upg.name_lbl"))
        self.upg_name_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        row_name.addWidget(self.upg_name_lbl)

        self.upg_name_combo = QComboBox()
        self.upg_name_combo.setEditable(True)
        self.upg_name_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.upg_name_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.upg_name_combo.setMinimumWidth(220)
        name_edit = self.upg_name_combo.lineEdit()
        if name_edit is not None:
            name_edit.setPlaceholderText(t("dash.upg.name_ph"))
            name_edit.setClearButtonEnabled(True)
        self._upg_catalog_names: list[str] = []
        self._upg_name_completer = QCompleter([], self)
        self._upg_name_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._upg_name_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._upg_name_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.upg_name_combo.setCompleter(self._upg_name_completer)
        row_name.addWidget(self.upg_name_combo, 1)

        self.upg_fill_base_btn = QPushButton(t("dash.upg.fill_base_btn"))
        self.upg_fill_base_btn.setToolTip(t("dash.upg.fill_base_tip"))
        self.upg_fill_base_btn.clicked.connect(self._on_fill_base_name_clicked)
        row_name.addWidget(self.upg_fill_base_btn)
        crit_lay.addLayout(row_name)

        row3 = QHBoxLayout()
        row3.setSpacing(8)
        self.upg_item_summary_lbl = QLabel(t("dash.upg.summary_empty"))
        self.upg_item_summary_lbl.setWordWrap(True)
        self.upg_item_summary_lbl.setMinimumWidth(120)
        self.upg_item_summary_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.upg_item_summary_lbl.setStyleSheet("color:#F5E8C4;font-size:12px;font-weight:600;background:transparent;")
        row3.addWidget(self.upg_item_summary_lbl, 1)

        self.upg_search_btn = QPushButton(t("dash.upg.search_btn"))
        self.upg_search_btn.setObjectName("GoldButton")
        self.upg_search_btn.clicked.connect(self._on_upgrade_search_clicked)
        row3.addWidget(self.upg_search_btn)

        self.upg_open_site_btn = QPushButton(t("dash.upg.open_site_btn"))
        self.upg_open_site_btn.clicked.connect(self._on_upgrade_open_site_clicked)
        row3.addWidget(self.upg_open_site_btn)

        self.upg_to_craft_btn = QPushButton(t("dash.upg.to_craft_btn"))
        self.upg_to_craft_btn.setToolTip(t("dash.upg.to_craft_tip"))
        self.upg_to_craft_btn.clicked.connect(self._on_upgrade_to_craft_clicked)
        row3.addWidget(self.upg_to_craft_btn)
        crit_lay.addLayout(row3)

        right_col.addWidget(crit_card)

        self.upg_status_banner = QFrame()
        self.upg_status_banner.setObjectName("WarningBanner")
        usb_lay = QHBoxLayout(self.upg_status_banner)
        usb_lay.setContentsMargins(10, 5, 10, 5)
        self.upg_status_lbl = QLabel(t("dash.upg.status_default"))
        self.upg_status_lbl.setWordWrap(True)
        self.upg_status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.upg_status_lbl.setStyleSheet("color:#F3CA63;background:transparent;font-size:11px;")
        usb_lay.addWidget(self.upg_status_lbl)
        right_col.addWidget(self.upg_status_banner)

        # Seçili kriter filtreleri ve Bulunan Yükseltmeler (Dikey & Yatay Splitter ile Boyutlandırılabilir)
        self.upg_filters_scroll = QScrollArea()
        self.upg_filters_scroll.setObjectName("UpgradeFiltersScroll")
        self.upg_filters_scroll.setWidgetResizable(True)
        self.upg_filters_scroll.setMinimumHeight(56)
        self.upg_filters_scroll.setStyleSheet(
            "QScrollArea#UpgradeFiltersScroll { background-color: #131722; border: 1px solid #232A3B; border-radius: 5px; }"
        )
        self.upg_filters_scroll.viewport().setStyleSheet("background-color: #131722;")
        self.upg_filters_container = QWidget()
        self.upg_filters_container.setStyleSheet("background:transparent;")
        self.upg_filters_layout = QVBoxLayout(self.upg_filters_container)
        self.upg_filters_layout.setContentsMargins(2, 2, 2, 2)
        self.upg_filters_layout.setSpacing(2)
        self.upg_filters_scroll.setWidget(self.upg_filters_container)

        # Bulunan Yükseltmeler Tablosu
        self.upg_results_table = QTableWidget(0, 8)
        self.upg_results_table.setHorizontalHeaderLabels([
            t("dash.upg.col.price"),
            t("dash.upg.col.gain"),
            t("dash.upg.col.cand"),
            t("dash.upg.col.primary"),
            t("dash.upg.col.diff"),
            t("dash.upg.col.lvl"),
            t("dash.upg.col.seller"),
            t("dash.upg.col.actions"),
        ])
        self.upg_results_table.setAlternatingRowColors(True)
        self.upg_results_table.verticalHeader().setVisible(False)
        self.upg_results_table.verticalHeader().setDefaultSectionSize(40)
        self.upg_results_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.upg_results_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.upg_results_table.setMouseTracking(True)
        self.upg_results_table.viewport().setMouseTracking(True)
        self.upg_results_table.viewport().installEventFilter(self)
        self._configure_resizable_table("upg_results", self.upg_results_table)
        self.upg_results_table.setMinimumHeight(140)
        self.upg_results_table.cellEntered.connect(self._on_upgrade_cell_entered)
        self.upg_results_table.cellClicked.connect(self._on_upgrade_row_clicked)
        self.upg_results_table.cellDoubleClicked.connect(self._on_upgrade_row_double_clicked)

        self.upg_v_splitter = QSplitter(Qt.Orientation.Vertical)
        self.upg_v_splitter.addWidget(self.upg_filters_scroll)
        self.upg_v_splitter.addWidget(self.upg_results_table)
        self._register_splitter("upg_v", self.upg_v_splitter)
        right_col.addWidget(self.upg_v_splitter, 1)

        # Alt Kıyaslama Çubuğu
        diff_card = QFrame()
        diff_card.setObjectName("SurfaceCard")
        diff_lay = QHBoxLayout(diff_card)
        diff_lay.setContentsMargins(10, 6, 10, 6)
        diff_lay.setSpacing(8)
        self.upg_diff_lbl = QLabel(t("dash.upg.diff_default"))
        self.upg_diff_lbl.setWordWrap(True)
        self.upg_diff_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.upg_diff_lbl.setStyleSheet("color:#CFD6E6;font-size:11px;background:transparent;")
        diff_lay.addWidget(self.upg_diff_lbl, 1)
        self.upg_hideout_btn = QPushButton(t("dash.upg.hideout_btn"))
        self.upg_hideout_btn.setToolTip(t("dash.upg.hideout_tip"))
        self.upg_hideout_btn.setStyleSheet(
            "QPushButton { background-color: #132C20; border: 1px solid #2F8A5B; border-radius: 5px; "
            "padding: 5px 10px; color: #6EE7A8; font-weight: 700; }"
            "QPushButton:hover { background-color: #1A3B2B; border-color: #3DDC84; color: #B4F8D2; }"
        )
        self.upg_hideout_btn.clicked.connect(self._hideout_selected_upgrade_listing)
        diff_lay.addWidget(self.upg_hideout_btn)
        self.upg_open_listing_btn = QPushButton(t("dash.upg.open_listing_btn"))
        self.upg_open_listing_btn.clicked.connect(self._open_selected_upgrade_listing)
        diff_lay.addWidget(self.upg_open_listing_btn)
        right_col.addWidget(diff_card)

        self.upg_h_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.upg_h_splitter.addWidget(left_card)
        self.upg_h_splitter.addWidget(right_panel)
        self._register_splitter("upg_h", self.upg_h_splitter)
        up_main.addWidget(self.upg_h_splitter, 1)
        self.tabs.addTab(upgrade_tab, t("dash.tab.upgrade"))

        # --- Sekme 4: Craft Önerisi ---
        craft_tab = QWidget()
        cr_main = QVBoxLayout(craft_tab)
        cr_main.setContentsMargins(10, 10, 10, 10)
        cr_main.setSpacing(8)

        cr_ctrl = QFrame()
        cr_ctrl.setObjectName("GoldCard")
        cr_ctrl_lay = QVBoxLayout(cr_ctrl)
        cr_ctrl_lay.setContentsMargins(10, 8, 10, 8)
        cr_ctrl_lay.setSpacing(6)

        cr_r1 = QHBoxLayout()
        cr_r1.setSpacing(8)
        self.craft_paste_btn = QPushButton(t("dash.craft.paste_btn"))
        self.craft_paste_btn.setObjectName("GoldButton")
        self.craft_paste_btn.clicked.connect(self.craft_paste_requested.emit)
        cr_r1.addWidget(self.craft_paste_btn)

        self.craft_gear_combo = QComboBox()
        self.craft_gear_combo.addItem(t("dash.craft.gear_placeholder"), "")
        self.craft_gear_combo.setMinimumWidth(220)
        self.craft_gear_combo.currentIndexChanged.connect(self._on_craft_gear_combo_changed)
        cr_r1.addWidget(self.craft_gear_combo, 1)

        self.craft_sample_btn = QPushButton(t("dash.craft.sample_btn"))
        self.craft_sample_btn.setToolTip(t("dash.craft.sample_tip"))
        self.craft_sample_btn.clicked.connect(self.craft_load_sample_requested.emit)
        cr_r1.addWidget(self.craft_sample_btn)

        self.craft_to_upgrade_btn = QPushButton(t("dash.craft.to_upgrade_btn"))
        self.craft_to_upgrade_btn.setToolTip(t("dash.craft.to_upgrade_tip"))
        self.craft_to_upgrade_btn.clicked.connect(self._on_craft_to_upgrade_clicked)
        cr_r1.addWidget(self.craft_to_upgrade_btn)
        cr_ctrl_lay.addLayout(cr_r1)

        cr_r2 = QHBoxLayout()
        cr_r2.setSpacing(8)
        self.craft_goal_lbl = QLabel(t("dash.craft.goal_lbl"))
        self.craft_goal_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        cr_r2.addWidget(self.craft_goal_lbl)

        self.craft_goal_combo = QComboBox()
        self.craft_goal_combo.addItem(t("dash.craft.goal.auto"), "auto")
        self.craft_goal_combo.addItem(t("dash.craft.goal.phys_dps"), "phys_dps")
        self.craft_goal_combo.addItem(t("dash.craft.goal.ele_dps"), "ele_dps")
        self.craft_goal_combo.addItem(t("dash.craft.goal.caster"), "caster")
        self.craft_goal_combo.addItem(t("dash.craft.goal.defence"), "defence")
        self.craft_goal_combo.addItem(t("dash.craft.goal.life_res"), "life_res")
        self.craft_goal_combo.currentIndexChanged.connect(self._emit_craft_options_changed)
        cr_r2.addWidget(self.craft_goal_combo)

        self.craft_budget_lbl = QLabel(t("dash.craft.budget_lbl"))
        self.craft_budget_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        cr_r2.addWidget(self.craft_budget_lbl)

        self.craft_budget_combo = QComboBox()
        self.craft_budget_combo.addItem(t("dash.craft.budget.auto"), "auto")
        self.craft_budget_combo.addItem(t("dash.craft.budget.budget"), "budget")
        self.craft_budget_combo.addItem(t("dash.craft.budget.mid"), "mid")
        self.craft_budget_combo.addItem(t("dash.craft.budget.endgame"), "endgame")
        self.craft_budget_combo.currentIndexChanged.connect(self._emit_craft_options_changed)
        cr_r2.addWidget(self.craft_budget_combo)

        self.craft_show_expensive_chk = QCheckBox(t("dash.craft.show_expensive"))
        self.craft_show_expensive_chk.setChecked(True)
        self.craft_show_expensive_chk.setToolTip(t("dash.craft.show_expensive_tip"))
        self.craft_show_expensive_chk.toggled.connect(lambda _chk: self._render_craft_table())
        cr_r2.addWidget(self.craft_show_expensive_chk)
        cr_r2.addStretch(1)

        self.craft_refresh_btn = QPushButton(t("dash.craft.refresh_btn"))
        self.craft_refresh_btn.clicked.connect(self.craft_refresh_prices_requested.emit)
        cr_r2.addWidget(self.craft_refresh_btn)
        cr_ctrl_lay.addLayout(cr_r2)

        cr_main.addWidget(cr_ctrl)

        # Sol Özet & Sağ Adımlar (Yatay Splitter ile Boyutlandırılabilir)
        cr_left = QFrame()
        cr_left.setObjectName("SurfaceCard")
        cr_left.setMinimumWidth(230)
        cr_left_lay = QVBoxLayout(cr_left)
        cr_left_lay.setContentsMargins(10, 10, 10, 10)
        cr_left_lay.setSpacing(8)

        self.craft_item_title_lbl = QLabel(t("dash.craft.no_item_title"))
        self.craft_item_title_lbl.setWordWrap(True)
        self.craft_item_title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.craft_item_title_lbl.setStyleSheet("color:#F3CA63;font-size:14px;font-weight:700;background:transparent;")
        cr_left_lay.addWidget(self.craft_item_title_lbl)

        self.craft_item_meta_lbl = QLabel(t("dash.craft.no_item_meta"))
        self.craft_item_meta_lbl.setWordWrap(True)
        self.craft_item_meta_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.craft_item_meta_lbl.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
        cr_left_lay.addWidget(self.craft_item_meta_lbl)

        cr_kpi_grid = QGridLayout()
        cr_kpi_grid.setSpacing(6)
        k1, self.craft_kpi_slots_cap, self.craft_kpi_slots = self._make_kpi_card(
            t("dash.craft.kpi.slots"), "—", "#7CE8A6"
        )
        k2, self.craft_kpi_quality_cap, self.craft_kpi_quality = self._make_kpi_card(
            t("dash.craft.kpi.quality"), "—", "#6EA8FE"
        )
        k3, self.craft_kpi_sockets_cap, self.craft_kpi_sockets = self._make_kpi_card(
            t("dash.craft.kpi.sockets"), "—", "#F3CA63"
        )
        k4, self.craft_kpi_desecrated_cap, self.craft_kpi_desecrated = self._make_kpi_card(
            t("dash.craft.kpi.abyss"), "—", "#D17CF2"
        )
        cr_kpi_grid.addWidget(k1, 0, 0)
        cr_kpi_grid.addWidget(k2, 0, 1)
        cr_kpi_grid.addWidget(k3, 1, 0)
        cr_kpi_grid.addWidget(k4, 1, 1)
        cr_left_lay.addLayout(cr_kpi_grid)

        self.craft_verdict_card = QFrame()
        self.craft_verdict_card.setObjectName("GoldCard")
        cv_lay = QVBoxLayout(self.craft_verdict_card)
        cv_lay.setContentsMargins(10, 8, 10, 8)
        cv_lay.setSpacing(4)
        self.craft_verdict_cap_lbl = QLabel(t("dash.craft.verdict_cap"))
        self.craft_verdict_cap_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;font-weight:600;background:transparent;")
        cv_lay.addWidget(self.craft_verdict_cap_lbl)
        self.craft_verdict_lbl = QLabel("—")
        self.craft_verdict_lbl.setWordWrap(True)
        self.craft_verdict_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.craft_verdict_lbl.setStyleSheet("color:#F5E8C4;font-size:12px;font-weight:700;background:transparent;")
        cv_lay.addWidget(self.craft_verdict_lbl)
        self.craft_safe_cost_lbl = QLabel(t("dash.craft.safe_cost_init"))
        self.craft_safe_cost_lbl.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        cv_lay.addWidget(self.craft_safe_cost_lbl)
        cr_left_lay.addWidget(self.craft_verdict_card)

        self.craft_mods_hdr_lbl = QLabel(t("dash.craft.mods_hdr"))
        self.craft_mods_hdr_lbl.setStyleSheet("color:#CFD6E6;font-size:11px;font-weight:700;background:transparent;")
        cr_left_lay.addWidget(self.craft_mods_hdr_lbl)

        craft_mods_scroll = QScrollArea()
        craft_mods_scroll.setObjectName("CraftModsScroll")
        craft_mods_scroll.setWidgetResizable(True)
        craft_mods_scroll.setStyleSheet(
            "QScrollArea#CraftModsScroll { background-color: #131722; border: 1px solid #232A3B; border-radius: 5px; }"
        )
        craft_mods_scroll.viewport().setStyleSheet("background-color: #131722;")
        self.craft_mods_lbl = QLabel(t("dash.craft.mods_empty"))
        self.craft_mods_lbl.setWordWrap(True)
        self.craft_mods_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.craft_mods_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.craft_mods_lbl.setStyleSheet("color:#CFD6E6;font-size:11px;padding:6px;background:transparent;")
        craft_mods_scroll.setWidget(self.craft_mods_lbl)
        cr_left_lay.addWidget(craft_mods_scroll, 1)

        cr_right = QWidget()
        cr_right.setMinimumWidth(400)
        cr_right_lay = QVBoxLayout(cr_right)
        cr_right_lay.setContentsMargins(0, 0, 0, 0)
        cr_right_lay.setSpacing(8)

        self.craft_warning_banner = QFrame()
        self.craft_warning_banner.setObjectName("WarningBanner")
        cwb_lay = QHBoxLayout(self.craft_warning_banner)
        cwb_lay.setContentsMargins(10, 6, 10, 6)
        self.craft_warning_lbl = QLabel(t("dash.craft.warn_default"))
        self.craft_warning_lbl.setWordWrap(True)
        self.craft_warning_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.craft_warning_lbl.setStyleSheet("color:#F3CA63;background:transparent;font-size:11px;")
        cwb_lay.addWidget(self.craft_warning_lbl)
        cr_right_lay.addWidget(self.craft_warning_banner)

        self.craft_table = QTableWidget(0, 7)
        self.craft_table.setHorizontalHeaderLabels([
            t("dash.craft.col.num"),
            t("dash.craft.col.phase"),
            t("dash.craft.col.curr"),
            t("dash.craft.col.qty"),
            t("dash.craft.col.price"),
            t("dash.craft.col.risk"),
            t("dash.craft.col.summary"),
        ])
        self.craft_table.setAlternatingRowColors(True)
        self.craft_table.setWordWrap(True)
        self.craft_table.verticalHeader().setVisible(False)
        self.craft_table.verticalHeader().setDefaultSectionSize(44)
        self.craft_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.craft_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._configure_resizable_table("craft_steps", self.craft_table)
        self.craft_table.setMinimumHeight(140)
        self.craft_table.cellClicked.connect(self._on_craft_row_clicked)
        self.craft_table.cellDoubleClicked.connect(self._on_craft_row_double_clicked)

        craft_detail_card = QFrame()
        craft_detail_card.setObjectName("SurfaceCard")
        craft_detail_card.setMinimumHeight(105)
        cdc_lay = QVBoxLayout(craft_detail_card)
        cdc_lay.setContentsMargins(10, 8, 10, 8)
        cdc_lay.setSpacing(5)

        cdc_hdr = QHBoxLayout()
        cdc_hdr.setSpacing(8)
        self.craft_detail_title_lbl = QLabel(t("dash.craft.detail_title"))
        self.craft_detail_title_lbl.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        cdc_hdr.addWidget(self.craft_detail_title_lbl, 1)

        self.craft_lookup_market_btn = QPushButton(t("dash.craft.lookup_btn"))
        self.craft_lookup_market_btn.clicked.connect(self._on_craft_lookup_market_clicked)
        cdc_hdr.addWidget(self.craft_lookup_market_btn)
        cdc_lay.addLayout(cdc_hdr)

        self.craft_detail_body_lbl = QLabel(t("dash.craft.detail_body"))
        self.craft_detail_body_lbl.setWordWrap(True)
        self.craft_detail_body_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.craft_detail_body_lbl.setStyleSheet("color:#D4DAE8;font-size:11px;background:transparent;")
        cdc_lay.addWidget(self.craft_detail_body_lbl)

        self.craft_detail_warn_lbl = QLabel("")
        self.craft_detail_warn_lbl.setWordWrap(True)
        self.craft_detail_warn_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.craft_detail_warn_lbl.setStyleSheet("color:#F48B8B;font-size:11px;font-weight:600;background:transparent;")
        self.craft_detail_warn_lbl.hide()
        cdc_lay.addWidget(self.craft_detail_warn_lbl)
        cdc_lay.addStretch(1)

        self.craft_v_splitter = QSplitter(Qt.Orientation.Vertical)
        self.craft_v_splitter.addWidget(self.craft_table)
        self.craft_v_splitter.addWidget(craft_detail_card)
        self._register_splitter("craft_v", self.craft_v_splitter)
        cr_right_lay.addWidget(self.craft_v_splitter, 1)

        self.craft_h_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.craft_h_splitter.addWidget(cr_left)
        self.craft_h_splitter.addWidget(cr_right)
        self._register_splitter("craft_h", self.craft_h_splitter)
        cr_main.addWidget(self.craft_h_splitter, 1)

        self.tabs.addTab(craft_tab, t("dash.tab.craft"))

        # --- Sekme 5: Test & Pano Sorgula ---
        test_tab = QWidget()
        t_lay = QVBoxLayout(test_tab)
        t_lay.setContentsMargins(10, 10, 10, 10)
        t_lay.setSpacing(8)

        self.test_sample_info_lbl = QLabel(t("dash.test.info"))
        self.test_sample_info_lbl.setWordWrap(True)
        self.test_sample_info_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.test_sample_info_lbl.setStyleSheet("color:#B5BED4;background:transparent;")
        t_lay.addWidget(self.test_sample_info_lbl)

        btn_grid = QGridLayout()
        btn_grid.setSpacing(6)
        self._sample_btns.clear()
        for i, (label, (slug, text)) in enumerate(SAMPLES.items()):
            b = QPushButton(sample_label(slug, label))
            b.clicked.connect(lambda _chk=False, txt=text: self._load_sample(txt))
            btn_grid.addWidget(b, i // 3, i % 3)
            self._sample_btns.append((slug, b))
        t_lay.addLayout(btn_grid)

        self.item_text_edit = QPlainTextEdit()
        self.item_text_edit.setPlaceholderText(t("dash.test.ph"))
        t_lay.addWidget(self.item_text_edit, 1)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.test_paste_btn = QPushButton(t("dash.test.paste_btn"))
        self.test_paste_btn.clicked.connect(self._paste_and_check)
        act_row.addWidget(self.test_paste_btn)

        self.test_check_btn = QPushButton(t("dash.test.check_btn"))
        self.test_check_btn.setObjectName("GoldButton")
        self.test_check_btn.clicked.connect(self._check_editor_text)
        act_row.addWidget(self.test_check_btn)
        act_row.addStretch(1)
        t_lay.addLayout(act_row)

        self.tabs.addTab(test_tab, t("dash.tab.test"))

        # --- Sekme 6: Geçmiş ---
        hist_tab = QWidget()
        h_lay = QVBoxLayout(hist_tab)
        h_lay.setContentsMargins(10, 10, 10, 10)
        h_lay.setSpacing(8)

        self.hist_table = QTableWidget(0, 5)
        self.hist_table.setHorizontalHeaderLabels([
            t("dash.hist.col.time"),
            t("dash.hist.col.item"),
            t("dash.hist.col.type"),
            t("dash.hist.col.ex"),
            t("dash.hist.col.league"),
        ])
        self.hist_table.setAlternatingRowColors(True)
        self.hist_table.verticalHeader().setVisible(False)
        self.hist_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.hist_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._configure_resizable_table("history", self.hist_table)
        self.hist_table.cellDoubleClicked.connect(self._on_history_double_click)
        h_lay.addWidget(self.hist_table, 1)

        self.tabs.addTab(hist_tab, t("dash.tab.history"))

        # --- Sekme 7: Ayarlar ---
        settings_tab = QWidget()
        st_outer = QVBoxLayout(settings_tab)
        st_outer.setContentsMargins(0, 0, 0, 0)

        settings_scroll = QScrollArea()
        settings_scroll.setObjectName("SettingsScroll")
        settings_scroll.setWidgetResizable(True)
        settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        settings_scroll.viewport().setObjectName("SettingsViewport")
        settings_scroll.setStyleSheet(
            "QScrollArea#SettingsScroll { background: transparent; border: none; } "
            "QWidget#SettingsViewport { background: transparent; } "
            "QWidget#SettingsInner { background: transparent; }"
        )

        settings_inner = QWidget()
        settings_inner.setObjectName("SettingsInner")
        s_lay = QVBoxLayout(settings_inner)
        s_lay.setContentsMargins(12, 8, 12, 8)
        s_lay.setSpacing(6)

        warn_box = QFrame()
        warn_box.setObjectName("WarningBanner")
        wb_lay = QVBoxLayout(warn_box)
        wb_lay.setContentsMargins(10, 6, 10, 6)
        self.settings_win_note_lbl = QLabel(t("dash.set.win_note"))
        self.settings_win_note_lbl.setWordWrap(True)
        self.settings_win_note_lbl.setStyleSheet("color:#F3CA63;background:transparent;")
        wb_lay.addWidget(self.settings_win_note_lbl)
        s_lay.addWidget(warn_box)

        form = QFormLayout()
        form.setSpacing(5)
        self._settings_form_labels.clear()

        def _add_form_row(key: str, field: QWidget | QHBoxLayout) -> None:
            lbl = QLabel(t(key))
            lbl.setStyleSheet("background:transparent;")
            self._settings_form_labels[key] = lbl
            form.addRow(lbl, field)

        self.lang_combo = QComboBox()
        for code, disp in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(disp, code)
        self.lang_combo.currentIndexChanged.connect(self._on_language_combo_changed)
        _add_form_row("dash.set.lbl.language", self.lang_combo)

        self.league_combo = QComboBox()
        self.league_combo.addItem(t("dash.set.league_auto"), "auto")
        _add_form_row("dash.set.lbl.league", self.league_combo)

        self.hk_check_edit = QLineEdit()
        self.hk_trade_edit = QLineEdit()
        self.hk_quick_edit = QLineEdit()
        self.hk_dashboard_edit = QLineEdit()
        _add_form_row("dash.set.lbl.hk_check", self.hk_check_edit)
        _add_form_row("dash.set.lbl.hk_trade", self.hk_trade_edit)
        _add_form_row("dash.set.lbl.hk_quick", self.hk_quick_edit)
        _add_form_row("dash.set.lbl.hk_dash", self.hk_dashboard_edit)

        op_row = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(45, 100)
        self.opacity_val_lbl = QLabel("94%")
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_val_lbl.setText(f"{v}%"))
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_val_lbl)
        _add_form_row("dash.set.lbl.ovl_opac", op_row)

        self.dash_overlay_chk = QCheckBox(t("dash.set.chk.dash_ovl"))
        _add_form_row("dash.set.lbl.dash_ovl", self.dash_overlay_chk)

        dop_row = QHBoxLayout()
        self.dash_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.dash_opacity_slider.setRange(55, 100)
        self.dash_opacity_val_lbl = QLabel("95%")
        self.dash_opacity_slider.valueChanged.connect(lambda v: self.dash_opacity_val_lbl.setText(f"{v}%"))
        dop_row.addWidget(self.dash_opacity_slider, 1)
        dop_row.addWidget(self.dash_opacity_val_lbl)
        _add_form_row("dash.set.lbl.dash_opac", dop_row)

        self.ingame_dock_chk = QCheckBox(t("dash.set.chk.dock"))
        _add_form_row("dash.set.lbl.dock", self.ingame_dock_chk)

        self.instant_only_chk = QCheckBox(t("dash.set.chk.instant"))
        _add_form_row("dash.set.lbl.instant", self.instant_only_chk)

        self.roll_ratio_spin = QDoubleSpinBox()
        self.roll_ratio_spin.setRange(50.0, 100.0)
        self.roll_ratio_spin.setSuffix("%")
        self.roll_ratio_spin.setDecimals(0)
        _add_form_row("dash.set.lbl.roll", self.roll_ratio_spin)

        self.char_level_spin = QSpinBox()
        self.char_level_spin.setRange(0, 100)
        self.char_level_spin.setSpecialValueText(t("dash.set.char_lvl_zero"))
        self.char_level_spin.valueChanged.connect(self._sync_settings_lvl_to_upg)
        _add_form_row("dash.set.lbl.char_lvl", self.char_level_spin)

        self.account_name_edit = QLineEdit()
        self.account_name_edit.setPlaceholderText(t("dash.set.acct_ph"))
        self.account_name_edit.textChanged.connect(self._sync_settings_to_shop_account)
        _add_form_row("dash.set.lbl.acct", self.account_name_edit)

        self.poesessid_edit = QLineEdit()
        self.poesessid_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.poesessid_edit.setPlaceholderText(t("dash.set.poesessid_ph"))
        _add_form_row("dash.set.lbl.poesessid", self.poesessid_edit)

        self.show_start_chk = QCheckBox(t("dash.set.chk.start"))
        _add_form_row("dash.set.lbl.start", self.show_start_chk)

        s_lay.addLayout(form)

        save_row = QHBoxLayout()
        save_row.setSpacing(8)
        self.save_btn = QPushButton(t("dash.set.save_btn"))
        self.save_btn.setObjectName("GoldButton")
        self.save_btn.clicked.connect(self._save_settings)
        self.settings_reset_layout_btn = QPushButton(t("dash.set.reset_btn"))
        self.settings_reset_layout_btn.setToolTip(t("dash.set.reset_tip"))
        self.settings_reset_layout_btn.clicked.connect(self.reset_ui_layout)
        self.save_status_lbl = QLabel("")
        self.save_status_lbl.setStyleSheet("color:#3DDC84;background:transparent;")
        save_row.addWidget(self.save_btn)
        save_row.addWidget(self.settings_reset_layout_btn)
        save_row.addWidget(self.save_status_lbl)
        save_row.addStretch(1)
        s_lay.addLayout(save_row)
        s_lay.addStretch(1)

        settings_scroll.setWidget(settings_inner)
        st_outer.addWidget(settings_scroll)
        self.tabs.addTab(settings_tab, t("dash.tab.settings"))

    @staticmethod
    def _set_combo_labels(combo: QComboBox, mapping: dict[Any, str]) -> None:
        cur_data = combo.currentData()
        combo.blockSignals(True)
        for i in range(combo.count()):
            data = combo.itemData(i)
            if data in mapping:
                combo.setItemText(i, mapping[data])
        idx = combo.findData(cur_data)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _on_language_combo_changed(self, _idx: int = 0) -> None:
        raw_lang = str(self.lang_combo.currentData() or "tr")
        normalized = set_language(raw_lang)
        if normalized != self.config.language:
            self.config.language = normalized
        self.retranslate_ui()
        self.language_changed.emit(normalized)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(t("dash.title"))
        self.brand_lbl.setText(t("dash.brand"))
        self.overlay_mode_btn.setText(
            t("dash.btn.overlay_on") if self._overlay_mode else t("dash.btn.overlay_off")
        )
        self.overlay_mode_btn.setToolTip(t("dash.tip.overlay_mode"))
        self.hide_to_game_btn.setText(t("dash.btn.hide_to_game"))
        self.hide_to_game_btn.setToolTip(t("dash.tip.hide_to_game"))
        self.refresh_btn.setText(t("dash.btn.refresh"))
        self.reset_layout_btn.setText(t("dash.btn.reset_layout"))
        self.reset_layout_btn.setToolTip(t("dash.tip.reset_layout"))

        if self._last_rates is not None:
            self.set_rates_header(self._last_rates)
        else:
            self.ticker_lbl.setText(t("dash.ticker.loading"))
            self.league_badge.setText(t("dash.league_badge", league="—"))

        tab_keys = (
            "dash.tab.market",
            "dash.tab.shop",
            "dash.tab.upgrade",
            "dash.tab.craft",
            "dash.tab.test",
            "dash.tab.history",
            "dash.tab.settings",
        )
        for idx, key in enumerate(tab_keys):
            if idx < self.tabs.count():
                self.tabs.setTabText(idx, t(key))

        # Market Explorer tab
        cat_data = self.cat_combo.currentData() or "ALL"
        self.cat_combo.blockSignals(True)
        self.cat_combo.clear()
        self.cat_combo.addItem(t("cat.ALL"), "ALL")
        for cat in ALL_EXCHANGE_CATEGORIES + ALL_STASH_CATEGORIES:
            self.cat_combo.addItem(category_label(cat), cat)
        cat_idx = self.cat_combo.findData(cat_data)
        if cat_idx >= 0:
            self.cat_combo.setCurrentIndex(cat_idx)
        self.cat_combo.blockSignals(False)

        self.market_search.setPlaceholderText(t("dash.mkt.ph"))
        self.all_cats_chk.setText(t("dash.mkt.all_cats"))
        self.all_cats_chk.setToolTip(t("dash.mkt.all_cats_tip"))
        self.show_overlay_btn.setText(t("dash.mkt.show_overlay"))
        self.market_table.setHorizontalHeaderLabels([
            t("dash.mkt.col.item"),
            t("dash.mkt.col.cat"),
            t("dash.mkt.col.ex"),
            t("dash.mkt.col.div"),
            t("dash.mkt.col.chaos"),
            t("dash.mkt.col.chg"),
            t("dash.mkt.col.vol"),
        ])
        if self._market_rows:
            self.set_market_rows(self._market_rows)

        # Shop Tracker tab
        self.shop_acct_lbl.setText(t("dash.shop.acct_lbl"))
        self.shop_account_edit.setPlaceholderText(t("dash.shop.acct_ph"))
        self.shop_scan_btn.setText(
            t("dash.shop.scan") if self.shop_scan_btn.isEnabled() else t("dash.shop.scanning")
        )
        self.shop_batch_btn.setText(t("dash.shop.stop") if self._shop_batch_running else t("dash.shop.batch"))
        self.shop_batch_btn.setToolTip(t("dash.shop.batch_tip"))
        self.shop_site_btn.setText(t("dash.shop.site"))
        self.kpi_total_cap.setText(t("dash.shop.kpi.total_cap"))
        self.kpi_under_cap.setText(t("dash.shop.kpi.under_cap"))
        self.kpi_over_cap.setText(t("dash.shop.kpi.over_cap"))
        self.kpi_sold_cap.setText(t("dash.shop.kpi.sold_cap"))
        self.shop_table.setHorizontalHeaderLabels([
            t("dash.shop.col.tab"),
            t("dash.shop.col.item"),
            t("dash.shop.col.listed"),
            t("dash.shop.col.market"),
            t("dash.shop.col.diff"),
            t("dash.shop.col.status"),
            t("dash.shop.col.age"),
            t("dash.shop.col.sug"),
        ])
        self.shop_compare_row_btn.setText(t("dash.shop.btn.cmp"))
        self.shop_overlay_row_btn.setText(t("dash.shop.btn.ovl"))
        self.shop_copy_bo_btn.setText(t("dash.shop.btn.copy_bo"))
        self.shop_open_item_trade_btn.setText(t("dash.shop.btn.similar"))
        self.shop_dbl_hint_lbl.setText(t("dash.shop.dbl_hint"))
        self.sold_hdr_lbl.setText(t("dash.shop.sold_hdr"))
        self.sold_table.setHorizontalHeaderLabels([
            t("dash.shop.sold.col.item"),
            t("dash.shop.sold.col.tab"),
            t("dash.shop.sold.col.price"),
            t("dash.shop.sold.col.dur"),
            t("dash.shop.sold.col.hint"),
        ])
        if self._shop_scan_result is not None:
            self.set_shop_result(self._shop_scan_result)
        else:
            if self.shop_tab_combo.count() > 0:
                self.shop_tab_combo.setItemText(0, t("dash.shop.all_tabs"))
            self.kpi_total_val.setText(t("dash.shop.kpi.total_init"))
            self.kpi_under_val.setText(t("dash.shop.kpi.zero_items"))
            self.kpi_over_val.setText(t("dash.shop.kpi.zero_items"))
            self.kpi_sold_val.setText(t("dash.shop.kpi.zero_sales"))
            if self._shop_status_is_default:
                self.shop_status_lbl.setText(t("dash.shop.hint_default"))

        # Upgrade Finder tab
        self.upg_left_hdr_lbl.setText(t("dash.upg.left_hdr"))
        self.upg_left_hint_lbl.setText(t("dash.upg.left_hint"))
        self.gear_list_table.setHorizontalHeaderLabels([
            t("dash.upg.gear_col.slot"),
            t("dash.upg.gear_col.item"),
        ])
        self.upg_paste_btn.setText(t("dash.upg.paste_btn"))
        self.upg_sample_btn.setText(t("dash.upg.sample_btn"))
        self.upg_sample_btn.setToolTip(t("dash.upg.sample_tip"))
        self.upg_remove_btn.setText(t("dash.upg.remove_btn"))
        self.upg_budget_lbl.setText(t("dash.upg.budget_lbl"))
        self._set_combo_labels(
            self.upg_currency_combo,
            {
                "exalted_eq": t("dash.upg.cur.ex_eq"),
                "exalted": t("dash.upg.cur.ex_only"),
                "divine": t("dash.upg.cur.div"),
                "chaos": t("dash.upg.cur.chaos"),
            },
        )
        self.upg_lvl_lbl.setText(t("dash.upg.max_lvl_lbl"))
        self.upg_max_lvl_spin.setSpecialValueText(t("dash.upg.unlimited"))
        self.upg_max_lvl_spin.setToolTip(t("dash.upg.max_lvl_tip"))
        self.upg_gain_lbl.setText(t("dash.upg.min_gain_lbl"))
        self._set_combo_labels(self.upg_gain_combo, {0.0: t("dash.upg.gain.ge0")})
        self.upg_metric_lbl.setText(t("dash.upg.metric_lbl"))
        self._set_combo_labels(
            self.upg_metric_combo,
            {
                "auto": t("dash.upg.metric.auto"),
                "dps": t("dash.upg.metric.dps"),
                "pdps": t("dash.upg.metric.pdps"),
                "edps": t("dash.upg.metric.edps"),
                "defence": t("dash.upg.metric.defence"),
                "life_res": t("dash.upg.metric.life_res"),
            },
        )
        self.upg_sort_lbl.setText(t("dash.upg.sort_lbl"))
        self._set_combo_labels(
            self.upg_sort_combo,
            {
                "best_in_budget": t("dash.upg.sort.best"),
                "cheapest_upgrade": t("dash.upg.sort.cheap"),
            },
        )
        self.upg_instant_chk.setText(t("dash.upg.instant_chk"))
        self.upg_uniques_chk.setText(t("dash.upg.uniques_chk"))
        self.upg_same_base_chk.setText(t("dash.upg.same_base_chk"))
        self.upg_name_lbl.setText(t("dash.upg.name_lbl"))
        name_edit = self.upg_name_combo.lineEdit()
        if name_edit is not None:
            name_edit.setPlaceholderText(t("dash.upg.name_ph"))
        self.upg_fill_base_btn.setText(t("dash.upg.fill_base_btn"))
        self.upg_fill_base_btn.setToolTip(t("dash.upg.fill_base_tip"))
        self.upg_search_btn.setText(
            t("dash.upg.search_btn") if self.upg_search_btn.isEnabled() else t("dash.upg.searching_btn")
        )
        self.upg_open_site_btn.setText(t("dash.upg.open_site_btn"))
        self.upg_to_craft_btn.setText(t("dash.upg.to_craft_btn"))
        self.upg_to_craft_btn.setToolTip(t("dash.upg.to_craft_tip"))
        self.upg_results_table.setHorizontalHeaderLabels([
            t("dash.upg.col.price"),
            t("dash.upg.col.gain"),
            t("dash.upg.col.cand"),
            t("dash.upg.col.primary"),
            t("dash.upg.col.diff"),
            t("dash.upg.col.lvl"),
            t("dash.upg.col.seller"),
            t("dash.upg.col.actions"),
        ])
        self.upg_open_listing_btn.setText(t("dash.upg.open_listing_btn"))
        self.upg_hideout_btn.setText(t("dash.upg.hideout_btn"))
        self.upg_hideout_btn.setToolTip(t("dash.upg.hideout_tip"))
        for fw in self._upgrade_filter_widgets:
            fw.checkbox.setToolTip(
                fw.row.note if fw.row.note and not (fw.row.stat_id or fw.row.filter_kind) else t("dash.upg.flt_tip")
            )
        if self._equipped_gear:
            self.set_equipped_gear(self._equipped_gear, selected_slot=self._selected_gear_slot)
        if self._upgrade_current_item is not None:
            sum_str = summarize_equipped_item(self._upgrade_current_item)
            self.upg_item_summary_lbl.setText(
                t("dash.upg.summary_sel", title=self._upgrade_current_item.display_title, summary=sum_str)
            )
        else:
            self.upg_item_summary_lbl.setText(t("dash.upg.summary_empty"))
        if self._last_upgrade_result is not None:
            self.set_upgrade_result(self._last_upgrade_result)
        else:
            if self._upg_status_is_default:
                self.upg_status_lbl.setText(t("dash.upg.status_default"))
            self.upg_diff_lbl.setText(t("dash.upg.diff_default"))

        # Craft Advisor tab
        self.craft_paste_btn.setText(t("dash.craft.paste_btn"))
        if not self._equipped_gear and self.craft_gear_combo.count() > 0:
            self.craft_gear_combo.setItemText(0, t("dash.craft.gear_placeholder"))
        self.craft_sample_btn.setText(t("dash.craft.sample_btn"))
        self.craft_sample_btn.setToolTip(t("dash.craft.sample_tip"))
        self.craft_to_upgrade_btn.setText(t("dash.craft.to_upgrade_btn"))
        self.craft_to_upgrade_btn.setToolTip(t("dash.craft.to_upgrade_tip"))
        self.craft_goal_lbl.setText(t("dash.craft.goal_lbl"))
        self._set_combo_labels(
            self.craft_goal_combo,
            {
                "auto": t("dash.craft.goal.auto"),
                "phys_dps": t("dash.craft.goal.phys_dps"),
                "ele_dps": t("dash.craft.goal.ele_dps"),
                "caster": t("dash.craft.goal.caster"),
                "defence": t("dash.craft.goal.defence"),
                "life_res": t("dash.craft.goal.life_res"),
            },
        )
        self.craft_budget_lbl.setText(t("dash.craft.budget_lbl"))
        self._set_combo_labels(
            self.craft_budget_combo,
            {
                "auto": t("dash.craft.budget.auto"),
                "budget": t("dash.craft.budget.budget"),
                "mid": t("dash.craft.budget.mid"),
                "endgame": t("dash.craft.budget.endgame"),
            },
        )
        self.craft_show_expensive_chk.setText(t("dash.craft.show_expensive"))
        self.craft_show_expensive_chk.setToolTip(t("dash.craft.show_expensive_tip"))
        self.craft_refresh_btn.setText(t("dash.craft.refresh_btn"))
        self.craft_kpi_slots_cap.setText(t("dash.craft.kpi.slots"))
        self.craft_kpi_quality_cap.setText(t("dash.craft.kpi.quality"))
        self.craft_kpi_sockets_cap.setText(t("dash.craft.kpi.sockets"))
        self.craft_kpi_desecrated_cap.setText(t("dash.craft.kpi.abyss"))
        self.craft_verdict_cap_lbl.setText(t("dash.craft.verdict_cap"))
        self.craft_mods_hdr_lbl.setText(t("dash.craft.mods_hdr"))
        self.craft_table.setHorizontalHeaderLabels([
            t("dash.craft.col.num"),
            t("dash.craft.col.phase"),
            t("dash.craft.col.curr"),
            t("dash.craft.col.qty"),
            t("dash.craft.col.price"),
            t("dash.craft.col.risk"),
            t("dash.craft.col.summary"),
        ])
        self.craft_lookup_market_btn.setText(t("dash.craft.lookup_btn"))
        if self._craft_plan is not None:
            self.set_craft_plan(self._craft_plan)
        else:
            self.craft_item_title_lbl.setText(t("dash.craft.no_item_title"))
            self.craft_item_meta_lbl.setText(t("dash.craft.no_item_meta"))
            self.craft_safe_cost_lbl.setText(t("dash.craft.safe_cost_init"))
            self.craft_mods_lbl.setText(t("dash.craft.mods_empty"))
            self.craft_detail_title_lbl.setText(t("dash.craft.detail_title"))
            self.craft_detail_body_lbl.setText(t("dash.craft.detail_body"))
            if self._craft_status_is_default:
                self.craft_warning_lbl.setText(t("dash.craft.warn_default"))

        # Test & History tabs
        self.test_sample_info_lbl.setText(t("dash.test.info"))
        for slug, btn in self._sample_btns:
            btn.setText(sample_label(slug, btn.text()))
        self.item_text_edit.setPlaceholderText(t("dash.test.ph"))
        self.test_paste_btn.setText(t("dash.test.paste_btn"))
        self.test_check_btn.setText(t("dash.test.check_btn"))
        self.hist_table.setHorizontalHeaderLabels([
            t("dash.hist.col.time"),
            t("dash.hist.col.item"),
            t("dash.hist.col.type"),
            t("dash.hist.col.ex"),
            t("dash.hist.col.league"),
        ])

        # Settings tab
        self.settings_win_note_lbl.setText(t("dash.set.win_note"))
        for key, lbl in self._settings_form_labels.items():
            lbl.setText(t(key))
        if self._last_leagues:
            self.set_leagues(self._last_leagues, self._last_active_league)
        elif self.league_combo.count() > 0:
            self.league_combo.setItemText(0, t("dash.set.league_auto"))
        self.dash_overlay_chk.setText(t("dash.set.chk.dash_ovl"))
        self.ingame_dock_chk.setText(t("dash.set.chk.dock"))
        self.instant_only_chk.setText(t("dash.set.chk.instant"))
        self.char_level_spin.setSpecialValueText(t("dash.set.char_lvl_zero"))
        self.account_name_edit.setPlaceholderText(t("dash.set.acct_ph"))
        self.poesessid_edit.setPlaceholderText(t("dash.set.poesessid_ph"))
        self.show_start_chk.setText(t("dash.set.chk.start"))
        self.save_btn.setText(t("dash.set.save_btn"))
        self.settings_reset_layout_btn.setText(t("dash.set.reset_btn"))
        self.settings_reset_layout_btn.setToolTip(t("dash.set.reset_tip"))
        self.save_status_lbl.setText("")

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

    def _sync_upg_lvl_to_settings(self, val: int) -> None:
        if self.char_level_spin.value() != val:
            self.char_level_spin.blockSignals(True)
            self.char_level_spin.setValue(val)
            self.char_level_spin.blockSignals(False)

    def _sync_settings_lvl_to_upg(self, val: int) -> None:
        if self.upg_max_lvl_spin.value() != val:
            self.upg_max_lvl_spin.blockSignals(True)
            self.upg_max_lvl_spin.setValue(val)
            self.upg_max_lvl_spin.blockSignals(False)

    def open_shop_tab(self) -> None:
        self.tabs.setCurrentIndex(1)
        self.show()
        self.raise_()
        self.activateWindow()

    def open_upgrade_tab(self) -> None:
        self.tabs.setCurrentIndex(2)
        self.show()
        self.raise_()
        self.activateWindow()

    def open_craft_tab(self) -> None:
        self.tabs.setCurrentIndex(3)
        self.show()
        self.raise_()
        self.activateWindow()

    def open_market_search_for(self, query: str) -> None:
        self.tabs.setCurrentIndex(0)
        if not self.all_cats_chk.isChecked():
            self.all_cats_chk.setChecked(True)
        self.cat_combo.setCurrentIndex(0)
        self.market_search.setText(query)
        self.show()
        self.raise_()
        self.activateWindow()

    def set_leagues(self, leagues: list[dict[str, str]], active_league: str) -> None:
        self._last_leagues = list(leagues)
        self._last_active_league = active_league
        self.league_combo.blockSignals(True)
        self.league_combo.clear()
        self.league_combo.addItem(t("dash.set.league_cur", league=active_league), "auto")
        for lg in leagues:
            self.league_combo.addItem(lg["name"], lg["id"])
        idx = self.league_combo.findData(self.config.league)
        if idx >= 0:
            self.league_combo.setCurrentIndex(idx)
        self.league_combo.blockSignals(False)

    def set_rates_header(self, rates: CurrencyRates) -> None:
        self._last_rates = rates
        self.league_badge.setText(t("dash.league_badge", league=rates.league))
        div_txt = (
            f"1 Div = {rates.exalted_per_divine:.1f} Ex"
            if rates.exalted_per_divine > 0
            else t("dash.ticker.no_div")
        )
        chaos_txt = f"1 Chaos = {rates.exalted_per_chaos:.1f} Ex" if rates.exalted_per_chaos > 0 else ""
        parts = [div_txt]
        if chaos_txt:
            parts.append(chaos_txt)
        src = getattr(rates, "source", "poe.ninja") or "poe.ninja"
        src_label = t("dash.ticker.fallback_tag") if src == "poe2db.tw" else src
        parts.append(f"{src_label} + Trade2")
        self.ticker_lbl.setText(" · ".join(parts))

    def set_market_rows(self, quotes: list[EconomyQuote]) -> None:
        self._market_rows = list(quotes)
        self.market_table.setRowCount(len(quotes))
        for r, q in enumerate(quotes):
            name_txt = f"{q.name} ({q.base_type})" if q.base_type and q.base_type != q.name else q.name
            self.market_table.setItem(r, 0, QTableWidgetItem(name_txt))
            self.market_table.setItem(r, 1, QTableWidgetItem(category_label(q.category)))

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
                vol_txt = t("dash.mkt.listings", n=q.listing_count)
            elif q.volume_exalted is not None:
                vol_txt = t("dash.mkt.volume", vol=f"{q.volume_exalted:,.0f}")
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

    def set_shop_status(self, message: str, kind: str = "warning", is_default: bool = False) -> None:
        self._shop_status_is_default = is_default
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
        self.shop_scan_btn.setText(t("dash.shop.scanning") if busy else t("dash.shop.scan"))
        if status_msg:
            self.set_shop_status(status_msg, kind="warning")

    def set_shop_batch_busy(self, busy: bool, status_msg: str = "") -> None:
        self._shop_batch_running = busy
        self.shop_batch_btn.setText(t("dash.shop.stop") if busy else t("dash.shop.batch"))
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
                    t(
                        "dash.shop.hint_pending",
                        total=len(result.items),
                        league=result.league,
                        pending=pending_cnt,
                    ),
                    kind="warning",
                )
            elif result.items:
                self.set_shop_status("", kind="warning")

        cur_tab = self.shop_tab_combo.currentData() or "ALL"
        self.shop_tab_combo.blockSignals(True)
        self.shop_tab_combo.clear()
        self.shop_tab_combo.addItem(t("dash.shop.all_tabs"), "ALL")
        for tab_name in result.tabs:
            self.shop_tab_combo.addItem(t("dash.shop.tab_prefix", name=tab_name), tab_name)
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
        self.kpi_total_val.setText(f"{t('dash.shop.kpi.items_n', n=len(res.items))} · {val_str}")
        self.kpi_under_val.setText(t("dash.shop.kpi.items_n", n=under_cnt))
        self.kpi_over_val.setText(t("dash.shop.kpi.items_n", n=over_stale_cnt))
        self.kpi_sold_val.setText(t("dash.shop.kpi.sales_n", n=sold_cnt))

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
                mkt_txt = t("dash.shop.no_match")
            else:
                mkt_txt = t("dash.shop.pending")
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

            v_lbl = shop_verdict_label(a.verdict) + (
                t("dash.shop.stale_tag") if a.stale and a.verdict != "stale" else ""
            )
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
            if ev.duration_hours is not None and ev.duration_hours < 2.0:
                hint_item.setForeground(QColor("#F39C4F" if ev.duration_hours < 0.25 else "#3DDC84"))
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
            self.set_shop_status(t("dash.shop.need_scan"), kind="warning")
            return
        pending = [
            a for a in self._filtered_shop_items
            if a.market_exalted is None and a.market_source != "none"
        ]
        if not pending:
            self.set_shop_status(t("dash.shop.all_audited"), kind="warning")
            return
        self.shop_batch_audit_requested.emit(pending)

    def _compare_selected_shop_row(self) -> None:
        audit = self._selected_shop_audit()
        if audit:
            self.set_shop_status(t("dash.shop.auditing_one", title=audit.item.display_title), kind="warning")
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
            self.shop_copy_bo_btn.setText(t("dash.shop.btn.copied_bo", bo=bo))
            QTimer.singleShot(1400, lambda: self.shop_copy_bo_btn.setText(t("dash.shop.btn.copy_bo")))

    def _open_selected_shop_item_trade(self) -> None:
        audit = self._selected_shop_audit()
        if audit and audit.trade_url:
            self.open_trade_url_requested.emit(audit.trade_url)

    # --- Yükseltme Bul (Ekipmanım) Yardımcıları ---

    def set_upgrade_status(self, message: str, kind: str = "warning", is_default: bool = False) -> None:
        self._upg_status_is_default = is_default
        if not message:
            self.upg_status_banner.hide()
            return
        if kind == "error":
            obj, color = "ErrorBanner", "#F48B8B"
        elif kind == "success":
            obj, color = "SuccessBanner", "#6EE7A8"
        else:
            obj, color = "WarningBanner", "#F3CA63"
        self.upg_status_banner.setObjectName(obj)
        self.upg_status_banner.style().unpolish(self.upg_status_banner)
        self.upg_status_banner.style().polish(self.upg_status_banner)
        self.upg_status_lbl.setStyleSheet(f"color:{color};background:transparent;font-size:11px;")
        self.upg_status_lbl.setText(message)
        self.upg_status_banner.show()

    def set_upgrade_busy(self, busy: bool, status_msg: str = "") -> None:
        self.upg_search_btn.setEnabled(not busy)
        self.upg_search_btn.setText(t("dash.upg.searching_btn") if busy else t("dash.upg.search_btn"))
        if status_msg:
            self.set_upgrade_status(status_msg, kind="warning")

    def set_item_name_catalog(self, names: list[str]) -> None:
        self._upg_catalog_names = list(names)
        comp = QCompleter(self._upg_catalog_names, self)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._upg_name_completer = comp
        if hasattr(self, "upg_name_combo"):
            self.upg_name_combo.setCompleter(comp)

    def _on_fill_base_name_clicked(self) -> None:
        if self._upgrade_current_item and self._upgrade_current_item.base_type:
            self.upg_name_combo.setCurrentText(self._upgrade_current_item.base_type)

    def _on_same_base_toggled(self, checked: bool) -> None:
        if not self._upgrade_current_item or not self._upgrade_current_item.base_type:
            return
        cur_txt = self.upg_name_combo.currentText().strip()
        base = self._upgrade_current_item.base_type
        if checked and not cur_txt:
            self.upg_name_combo.setCurrentText(base)
        elif not checked and cur_txt.lower() == base.lower():
            self.upg_name_combo.setCurrentIndex(-1)
            self.upg_name_combo.setEditText("")

    def current_upgrade_options(self) -> UpgradeSearchOptions:
        max_lvl = int(self.upg_max_lvl_spin.value())
        return UpgradeSearchOptions(
            max_budget=float(self.upg_budget_spin.value()),
            budget_currency=str(self.upg_currency_combo.currentData() or "exalted_eq"),  # type: ignore[arg-type]
            max_level=max_lvl if max_lvl > 0 else None,
            min_gain_pct=float(self.upg_gain_combo.currentData() if self.upg_gain_combo.currentData() is not None else 10.0),
            primary_metric=str(self.upg_metric_combo.currentData() or "auto"),  # type: ignore[arg-type]
            sort_mode=str(self.upg_sort_combo.currentData() or "best_in_budget"),  # type: ignore[arg-type]
            instant_only=self.upg_instant_chk.isChecked(),
            include_uniques=self.upg_uniques_chk.isChecked(),
            same_base_only=self.upg_same_base_chk.isChecked(),
            name_query=self.upg_name_combo.currentText().strip(),
        )

    def set_equipped_gear(self, gear_map: dict[str, ParsedItem], selected_slot: str = "") -> None:
        self._equipped_gear = dict(gear_map)
        ordered = [s for s in SLOT_ORDER if s in gear_map] + [k for k in gear_map if k not in SLOT_ORDER]
        self.gear_list_table.setRowCount(len(ordered))
        row_to_select = -1
        for r, slot in enumerate(ordered):
            it = gear_map[slot]
            s_item = QTableWidgetItem(slot_label(slot))
            s_item.setData(Qt.ItemDataRole.UserRole, slot)
            s_item.setForeground(QColor("#F3CA63"))
            self.gear_list_table.setItem(r, 0, s_item)

            sum_txt = f"{it.name or it.base_type}\n{summarize_equipped_item(it)}"
            self.gear_list_table.setItem(r, 1, QTableWidgetItem(sum_txt))
            if selected_slot and slot == selected_slot:
                row_to_select = r

        if row_to_select < 0 and ordered:
            row_to_select = 0
        if row_to_select >= 0:
            self.gear_list_table.selectRow(row_to_select)
            self._selected_gear_slot = ordered[row_to_select]
        else:
            self._selected_gear_slot = ""
            self._upgrade_current_item = None
            self.upg_item_summary_lbl.setText(t("dash.upg.summary_empty"))
            self.upg_name_combo.clear()
            self.upg_name_combo.setCurrentIndex(-1)
            self.upg_name_combo.setEditText("")
            self._clear_upgrade_filters()

        if hasattr(self, "craft_gear_combo"):
            prev_slot = str(self.craft_gear_combo.currentData() or "")
            self.craft_gear_combo.blockSignals(True)
            self.craft_gear_combo.clear()
            self.craft_gear_combo.addItem(t("dash.craft.gear_placeholder"), "")
            for slot in ordered:
                it = gear_map[slot]
                self.craft_gear_combo.addItem(f"{slot_label(slot)}: {it.display_title}", slot)
            idx = self.craft_gear_combo.findData(prev_slot)
            if idx >= 0:
                self.craft_gear_combo.setCurrentIndex(idx)
            self.craft_gear_combo.blockSignals(False)

    def set_upgrade_item_context(
        self,
        item: ParsedItem,
        filter_rows: list[TradeFilterRow],
        suggested_names: list[str] | None = None,
    ) -> None:
        prev_item = self._upgrade_current_item
        same_item = (
            prev_item is not None
            and prev_item.base_type == item.base_type
            and prev_item.name == item.name
        )
        self._upgrade_current_item = item
        sum_str = summarize_equipped_item(item)
        self.upg_item_summary_lbl.setText(
            t("dash.upg.summary_sel", title=item.display_title, summary=sum_str)
        )

        self.upg_name_combo.blockSignals(True)
        prev_text = self.upg_name_combo.currentText().strip()
        self.upg_name_combo.clear()
        if suggested_names:
            self.upg_name_combo.addItems(suggested_names)
            if not self._upg_catalog_names:
                comp = QCompleter(list(suggested_names), self)
                comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                comp.setFilterMode(Qt.MatchFlag.MatchContains)
                comp.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
                self._upg_name_completer = comp
                self.upg_name_combo.setCompleter(comp)
        if self.upg_same_base_chk.isChecked() and item.base_type:
            self.upg_name_combo.setCurrentText(item.base_type)
        elif same_item and prev_text:
            self.upg_name_combo.setCurrentText(prev_text)
        else:
            self.upg_name_combo.setCurrentIndex(-1)
            self.upg_name_combo.setEditText("")
        self.upg_name_combo.blockSignals(False)

        self._clear_upgrade_filters()
        for row in filter_rows:
            fw = _UpgradeFilterRowWidget(row, self.upg_filters_container)
            self.upg_filters_layout.addWidget(fw)
            self._upgrade_filter_widgets.append(fw)
        self.upg_filters_layout.addStretch(1)

    def _clear_upgrade_filters(self) -> None:
        while self.upg_filters_layout.count():
            child = self.upg_filters_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._upgrade_filter_widgets.clear()

    def set_upgrade_result(self, result: UpgradeSearchResult) -> None:
        self._last_upgrade_result = result
        self.set_upgrade_busy(False)
        self._upgrade_candidates = list(result.candidates)
        if result.error:
            self.set_upgrade_status(result.error, kind="error")
        elif result.warning:
            self.set_upgrade_status(result.warning, kind="warning")
        elif not result.candidates:
            self.set_upgrade_status(t("dash.upg.no_results"), kind="warning")
        else:
            better_cnt = sum(1 for c in result.candidates if c.verdict in ("big_upgrade", "upgrade"))
            self.set_upgrade_status(
                t(
                    "dash.upg.found",
                    total=result.total,
                    cand=len(result.candidates),
                    better=better_cnt,
                ),
                kind="warning",
            )

        self._upg_row_hideout_buttons.clear()
        self._hide_upgrade_preview()
        self.upg_results_table.setRowCount(len(result.candidates))
        for r, cand in enumerate(result.candidates):
            lst = cand.listing
            amt = int(lst.original_amount) if lst.original_amount == int(lst.original_amount) else lst.original_amount
            p_txt = format_exalted(lst.exalted_value) if lst.original_currency == "exalted" else f"{amt} {lst.original_currency}\n({format_exalted(lst.exalted_value)})"
            p_item = QTableWidgetItem(p_txt)
            p_item.setForeground(QColor("#F3CA63"))
            self.upg_results_table.setItem(r, 0, p_item)

            v_lbl = upgrade_verdict_label(cand.verdict)
            if cand.primary_gain_pct is not None:
                sign = "+" if cand.primary_gain_pct > 0 else ""
                gain_txt = f"{sign}{cand.primary_gain_pct:.0f}% {v_lbl}"
            else:
                gain_txt = v_lbl
            g_item = QTableWidgetItem(gain_txt)
            g_item.setForeground(QColor(_UPGRADE_VERDICT_COLORS.get(cand.verdict, "#9DA7BE")))
            self.upg_results_table.setItem(r, 1, g_item)

            it_title = cand.item.display_title
            self.upg_results_table.setItem(r, 2, QTableWidgetItem(it_title))

            val_txt = f"{cand.candidate_primary:.1f}" if cand.candidate_primary != int(cand.candidate_primary) else f"{int(cand.candidate_primary)}"
            cur_txt = f"{cand.current_primary:.1f}" if cand.current_primary != int(cand.current_primary) else f"{int(cand.current_primary)}"
            old_txt = t("dash.upg.old_val", val=cur_txt)
            self.upg_results_table.setItem(r, 3, QTableWidgetItem(f"{cand.primary_label}: {val_txt}\n{old_txt}"))

            parts: list[str] = []
            if cand.pros:
                parts.append("✓ " + ", ".join(cand.pros[:3]))
            if cand.cons:
                parts.append("✗ " + ", ".join(cand.cons[:2]))
            diff_summary = "  |  ".join(parts) or "—"
            self.upg_results_table.setItem(r, 4, QTableWidgetItem(diff_summary))

            lv_txt = f"Lv{cand.item.req_level}" if cand.item.req_level else (f"iLv{lst.item_level}" if lst.item_level else "—")
            self.upg_results_table.setItem(r, 5, QTableWidgetItem(lv_txt))

            s_item = QTableWidgetItem(f"{lst.seller} ({lst.age_text})")
            self.upg_results_table.setItem(r, 6, s_item)
            self.upg_results_table.setCellWidget(r, 7, self._build_upgrade_actions_widget(r, lst))

        if result.candidates:
            self.upg_results_table.selectRow(0)
            self._on_upgrade_row_clicked(0, 0)
        else:
            self.upg_diff_lbl.setText(t("dash.upg.diff_none"))
            if hasattr(self, "upg_hideout_btn"):
                self.upg_hideout_btn.setText(t("dash.upg.hideout_btn"))

    def _build_upgrade_actions_widget(self, row: int, lst: TradeListing) -> QWidget:
        wrap = QWidget()
        wrap.setStyleSheet("background:transparent;")
        wrap.setProperty("upg_row", row)
        wrap.setMouseTracking(True)
        wrap.installEventFilter(self)

        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(4)

        trade_btn = QPushButton(t("overlay.btn.row_trade"))
        trade_btn.setObjectName("RowTradeBtn")
        trade_btn.setFixedHeight(24)
        trade_btn.setToolTip(t("overlay.tip.row_trade"))
        trade_btn.setProperty("upg_row", row)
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
        ho_btn.setFixedHeight(24)
        ho_btn.setToolTip(ho_tip)
        ho_btn.setProperty("upg_row", row)
        ho_btn.setMouseTracking(True)
        ho_btn.installEventFilter(self)
        ho_btn.clicked.connect(lambda _=False, target=lst: self._on_upgrade_hideout_clicked(target))
        lay.addWidget(ho_btn)

        self._upg_row_hideout_buttons.append((lst, ho_btn))
        return wrap

    def _on_upgrade_hideout_clicked(self, listing: TradeListing) -> None:
        self.set_upgrade_status(t("trade.action.sending", seller=listing.seller), kind="warning")
        self.upgrade_hideout_requested.emit(listing)

    def set_upgrade_action_feedback(self, message: str, kind: str = "warning", listing: TradeListing | None = None) -> None:
        self.set_upgrade_status(message, kind=kind)
        if listing is not None:
            for item_lst, btn in self._upg_row_hideout_buttons:
                if item_lst is listing or (listing.listing_id and item_lst.listing_id == listing.listing_id):
                    if item_lst.continue_token:
                        btn.setText(t("overlay.btn.row_confirm"))
                    else:
                        is_sec = item_lst.sale_type == "securable" or bool(item_lst.hideout_token)
                        btn.setText(t("overlay.btn.row_hideout") if is_sec else t("overlay.btn.row_whisper"))
        row = self.upg_results_table.currentRow()
        if 0 <= row < len(self._upgrade_candidates) and hasattr(self, "upg_hideout_btn"):
            sel = self._upgrade_candidates[row].listing
            if sel.continue_token:
                self.upg_hideout_btn.setText(t("overlay.btn.row_confirm"))
            elif sel.sale_type == "securable" or bool(sel.hideout_token):
                self.upg_hideout_btn.setText(t("dash.upg.hideout_btn"))
            else:
                self.upg_hideout_btn.setText(t("overlay.btn.row_whisper"))

    def _on_upgrade_cell_entered(self, row: int, _col: int) -> None:
        self._show_upgrade_preview(row)

    def _show_upgrade_preview(self, row: int) -> None:
        if not (0 <= row < len(self._upgrade_candidates)):
            self._hide_upgrade_preview()
            return
        if self._upg_preview_row == row and self._upg_preview_popup.isVisible():
            return
        self._upg_preview_row = row
        lst = self._upgrade_candidates[row].listing
        vp = self.upg_results_table.viewport()
        y_pos = self.upg_results_table.rowViewportPosition(row)
        row_h = self.upg_results_table.rowHeight(row) or 40
        g_tl = vp.mapToGlobal(QPoint(0, y_pos))
        screen = QGuiApplication.screenAt(g_tl) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        win_rect = self.frameGeometry()
        if win_rect.right() + 490 <= avail.right() or win_rect.left() - 490 >= avail.left():
            anchor_rect = QRect(win_rect.left(), g_tl.y(), win_rect.width(), row_h)
        else:
            cand_w = sum(
                self.upg_results_table.columnWidth(c)
                for c in range(min(3, self.upg_results_table.columnCount()))
            )
            anchor_rect = QRect(g_tl.x(), g_tl.y(), min(vp.width(), max(280, cand_w)), row_h)
        self._upg_preview_popup.show_for_listing(lst, anchor_rect)

    def _hide_upgrade_preview(self) -> None:
        self._upg_preview_row = -1
        if hasattr(self, "_upg_preview_popup"):
            self._upg_preview_popup.hide_preview()

    def eventFilter(self, watched, event) -> bool:
        etype = event.type()
        if hasattr(self, "upg_results_table") and watched is self.upg_results_table.viewport():
            if etype == QEvent.Type.MouseMove:
                idx = self.upg_results_table.indexAt(event.position().toPoint())
                if idx.isValid():
                    self._show_upgrade_preview(idx.row())
                else:
                    self._hide_upgrade_preview()
            elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
                vp = self.upg_results_table.viewport()
                if not vp.rect().contains(vp.mapFromGlobal(QCursor.pos())):
                    self._hide_upgrade_preview()
        elif watched is not None and watched.property("upg_row") is not None:
            if etype in (QEvent.Type.Enter, QEvent.Type.MouseMove):
                row_val = watched.property("upg_row")
                if isinstance(row_val, int):
                    self._show_upgrade_preview(row_val)
            elif etype == QEvent.Type.Leave:
                vp = self.upg_results_table.viewport()
                if not vp.rect().contains(vp.mapFromGlobal(QCursor.pos())):
                    self._hide_upgrade_preview()
        return super().eventFilter(watched, event)

    def _on_gear_table_clicked(self, row: int, _col: int) -> None:
        item_cell = self.gear_list_table.item(row, 0)
        if not item_cell:
            return
        slot = str(item_cell.data(Qt.ItemDataRole.UserRole) or item_cell.text())
        self._selected_gear_slot = slot
        self._emit_upgrade_criteria_refresh()

    def _emit_upgrade_criteria_refresh(self, _idx: int = 0) -> None:
        if not self._selected_gear_slot:
            return
        min_gain = float(self.upg_gain_combo.currentData() if self.upg_gain_combo.currentData() is not None else 10.0)
        metric = str(self.upg_metric_combo.currentData() or "auto")
        self.upgrade_gear_selected.emit(self._selected_gear_slot, min_gain, metric)

    def _on_remove_gear_clicked(self) -> None:
        if self._selected_gear_slot:
            self.upgrade_remove_gear_requested.emit(self._selected_gear_slot)

    def _on_upgrade_search_clicked(self) -> None:
        if not self._upgrade_current_item:
            self.set_upgrade_status(t("dash.upg.need_gear"), kind="warning")
            return
        rows = [fw.row for fw in self._upgrade_filter_widgets]
        opts = self.current_upgrade_options()
        self.set_upgrade_busy(True, t("dash.upg.searching_msg"))
        self.upgrade_search_requested.emit(self._upgrade_current_item, rows, opts)

    def _on_upgrade_open_site_clicked(self) -> None:
        if not self._upgrade_current_item:
            return
        rows = [fw.row for fw in self._upgrade_filter_widgets]
        opts = self.current_upgrade_options()
        self.upgrade_open_trade_requested.emit(self._upgrade_current_item, rows, opts)

    def _on_upgrade_row_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._upgrade_candidates)):
            return
        cand = self._upgrade_candidates[row]
        segs: list[str] = []
        for d in cand.deltas[:6]:
            sign = "+" if d.delta > 0 else ""
            d_str = f"{sign}{d.delta:.1f}" if d.delta != int(d.delta) else f"{sign}{int(d.delta)}"
            c0 = f"{d.current_val:.1f}" if d.current_val != int(d.current_val) else f"{int(d.current_val)}"
            c1 = f"{d.candidate_val:.1f}" if d.candidate_val != int(d.candidate_val) else f"{int(d.candidate_val)}"
            segs.append(f"{d.label}: {c0}→{c1}{d.unit} ({d_str}{d.unit})")
        tip = t("dash.upg.sale_instant") if cand.listing.sale_type == "securable" else t("dash.upg.sale_whisper")
        self.upg_diff_lbl.setText(
            f"[{tip}] {cand.item.display_title}:  "
            + ("  |  ".join(segs) or upgrade_verdict_label(cand.verdict))
        )
        if hasattr(self, "upg_hideout_btn"):
            if cand.listing.continue_token:
                self.upg_hideout_btn.setText(t("overlay.btn.row_confirm"))
            elif cand.listing.sale_type == "securable" or bool(cand.listing.hideout_token):
                self.upg_hideout_btn.setText(t("dash.upg.hideout_btn"))
            else:
                self.upg_hideout_btn.setText(t("overlay.btn.row_whisper"))

    def _on_upgrade_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._upgrade_candidates):
            url = self._upgrade_candidates[row].listing.seller_url
            if url:
                self.open_trade_url_requested.emit(url)

    def _open_selected_upgrade_listing(self) -> None:
        row = self.upg_results_table.currentRow()
        if row < 0 and self._upgrade_candidates:
            row = 0
        self._on_upgrade_row_double_clicked(row, 0)

    def _hideout_selected_upgrade_listing(self) -> None:
        row = self.upg_results_table.currentRow()
        if row < 0 and self._upgrade_candidates:
            row = 0
        if 0 <= row < len(self._upgrade_candidates):
            self._on_upgrade_hideout_clicked(self._upgrade_candidates[row].listing)

    def _on_upgrade_to_craft_clicked(self) -> None:
        if not self._upgrade_current_item:
            self.set_upgrade_status(t("dash.upg.need_gear"), kind="warning")
            return
        self.upgrade_send_to_craft_requested.emit(self._upgrade_current_item)

    # --- Craft Önerisi Yardımcıları ---

    def set_craft_status(self, message: str, kind: str = "warning", is_default: bool = False) -> None:
        self._craft_status_is_default = is_default
        if not message:
            self.craft_warning_banner.hide()
            return
        obj = "ErrorBanner" if kind == "error" else "WarningBanner"
        self.craft_warning_banner.setObjectName(obj)
        self.craft_warning_banner.style().unpolish(self.craft_warning_banner)
        self.craft_warning_banner.style().polish(self.craft_warning_banner)
        color = "#F48B8B" if kind == "error" else "#F3CA63"
        self.craft_warning_lbl.setStyleSheet(f"color:{color};background:transparent;font-size:11px;")
        self.craft_warning_lbl.setText(message)
        self.craft_warning_banner.show()

    def current_craft_options(self) -> tuple[str, str]:
        budget = str(self.craft_budget_combo.currentData() or "auto")
        goal = str(self.craft_goal_combo.currentData() or "auto")
        return budget, goal

    def _on_craft_gear_combo_changed(self, _idx: int = 0) -> None:
        slot = str(self.craft_gear_combo.currentData() or "")
        if slot:
            self.craft_gear_selected.emit(slot)

    def _emit_craft_options_changed(self, _idx: int = 0) -> None:
        if self._craft_current_item is None:
            return
        budget, goal = self.current_craft_options()
        self.craft_options_changed.emit(self._craft_current_item, budget, goal)

    def _on_craft_to_upgrade_clicked(self) -> None:
        if self._craft_current_item is None:
            self.set_craft_status(t("dash.craft.need_item"), kind="warning")
            return
        self.craft_send_to_upgrade_requested.emit(self._craft_current_item)

    def set_craft_plan(self, plan: CraftPlanResult) -> None:
        self._craft_plan = plan
        self._craft_current_item = plan.analysis.item
        an = plan.analysis
        it = an.item

        self.craft_item_title_lbl.setText(it.display_title)
        meta_parts = [it.rarity or "—", it.item_class or t("overlay.item_fallback")]
        if it.req_level:
            meta_parts.append(f"Req Lv {it.req_level}")
        if it.item_level:
            meta_parts.append(f"iLv {it.item_level}")
        if plan.league:
            meta_parts.append(plan.league)
        self.craft_item_meta_lbl.setText(" · ".join(meta_parts))

        if an.max_affixes > 0:
            approx = "" if an.affix_counts_exact else "~"
            slots_txt = t(
                "dash.craft.slots_val",
                approx=approx,
                occ=an.occupied_affixes,
                maxa=an.max_affixes,
                open=an.open_affixes,
            )
        else:
            slots_txt = it.rarity or "—"
        self.craft_kpi_slots.setText(slots_txt)
        self.craft_kpi_slots.setStyleSheet(
            f"color:{'#7CE8A6' if an.open_affixes > 0 else '#F3CA63'};font-size:15px;font-weight:700;background:transparent;"
        )

        q_txt = f"%{an.current_quality} / %{an.max_quality}" if an.max_quality > 0 else t("dash.craft.none")
        self.craft_kpi_quality.setText(q_txt)
        s_txt = (
            t(
                "dash.craft.sock_val",
                cur=an.current_sockets,
                maxs=an.max_sockets,
                filled=an.filled_rune_mods,
            )
            if an.max_sockets > 0
            else t("dash.craft.none")
        )
        self.craft_kpi_sockets.setText(s_txt)

        if an.is_locked:
            st_txt = t("dash.craft.st.locked")
            st_col = "#F46060"
        elif an.unrevealed_desecrated:
            st_txt = t("dash.craft.st.well")
            st_col = "#6FE7D8"
        elif an.has_desecrated:
            st_txt = "Desecrated ✓"
            st_col = "#D17CF2"
        elif an.has_fractured:
            st_txt = "Fractured ✓"
            st_col = "#F3CA63"
        else:
            st_txt = t("dash.craft.st.ready")
            st_col = "#3DDC84"
        self.craft_kpi_desecrated.setText(st_txt)
        self.craft_kpi_desecrated.setStyleSheet(f"color:{st_col};font-size:14px;font-weight:700;background:transparent;")

        self.craft_verdict_lbl.setText(plan.verdict_headline or "—")
        if plan.safe_total_ex > 0:
            self.craft_safe_cost_lbl.setText(
                t("dash.craft.safe_cost_val", cost=format_exalted(plan.safe_total_ex))
            )
        elif an.is_locked:
            self.craft_safe_cost_lbl.setText(t("dash.craft.safe_cost_locked"))
        else:
            self.craft_safe_cost_lbl.setText(t("dash.craft.safe_cost_free"))

        # Mod ve öne çıkan stat özeti (RichText)
        html_lines: list[str] = []
        for hl in an.highlights:
            html_lines.append(f"<div style='color:#F3CA63;margin-bottom:3px;'>• {html.escape(hl)}</div>")
        if an.max_affixes > 0:
            side_note = (
                t("dash.craft.affix_dist", pre=an.prefix_count, suf=an.suffix_count)
                + (t("craft.affix_unk", unk=an.unknown_side_count) if an.unknown_side_count else "")
                + (" (Ctrl+Alt+C)" if an.affix_counts_exact else t("dash.craft.affix_est"))
            )
            html_lines.append(f"<div style='color:#9DA7BE;margin-bottom:6px;'>{side_note}</div>")
        origin_badges = {
            ModOrigin.IMPLICIT: ("IMP", "#6FE7D8"),
            ModOrigin.FRACTURED: ("FRAC", "#F3CA63"),
            ModOrigin.DESECRATED: ("DESEC", "#70E69A"),
            ModOrigin.CRAFTED: ("CRAFT", "#7DAFFF"),
            ModOrigin.RUNE: ("RUNE", "#D17CF2"),
            ModOrigin.ENCHANT: ("ENCH", "#E59A35"),
            ModOrigin.EXPLICIT: ("EXP", "#B5BED4"),
        }
        for mod in it.mods:
            tag, col = origin_badges.get(mod.origin, ("EXP", "#B5BED4"))
            tier_txt = f" T{mod.tier}" if mod.tier else ""
            html_lines.append(
                f"<div style='margin-bottom:2px;'><span style='color:{col};font-weight:700;'>[{tag}{tier_txt}]</span> "
                f"<span style='color:#DCE2F0;'>{html.escape(mod.clean_text)}</span></div>"
            )
        if an.unrevealed_desecrated:
            html_lines.append(
                f"<div style='margin-top:4px;color:#70E69A;font-weight:700;'>{html.escape(t('dash.craft.unrev_row'))}</div>"
            )
        self.craft_mods_lbl.setText("".join(html_lines) or t("dash.craft.no_mods"))

        if plan.warnings:
            self.set_craft_status("  |  ".join(plan.warnings), kind="error" if an.is_locked else "warning")
        else:
            self.craft_warning_banner.hide()

        self._render_craft_table()

    def _render_craft_table(self) -> None:
        plan = self._craft_plan
        if plan is None:
            self._craft_visible_recs = []
            self.craft_table.setRowCount(0)
            return

        show_expensive = self.craft_show_expensive_chk.isChecked()
        filtered = [
            r
            for r in plan.recommendations
            if show_expensive or (r.risk != "high" and r.budget_tier != "endgame" and (r.unit_price_ex is None or r.unit_price_ex <= 50.0))
        ]
        self._craft_visible_recs = filtered
        self.craft_table.setRowCount(len(filtered))

        for row_idx, rec in enumerate(filtered):
            num_item = QTableWidgetItem(str(rec.step_order))
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.craft_table.setItem(row_idx, 0, num_item)

            phase_item = QTableWidgetItem(rec.phase_label)
            phase_item.setForeground(QColor(_CRAFT_BUDGET_COLORS.get(rec.budget_tier, "#CFD6E6")))
            self.craft_table.setItem(row_idx, 1, phase_item)

            cur_item = QTableWidgetItem(rec.currency_name)
            cur_item.setForeground(QColor("#F3CA63"))
            self.craft_table.setItem(row_idx, 2, cur_item)

            qty_item = QTableWidgetItem(f"{rec.quantity}x")
            qty_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.craft_table.setItem(row_idx, 3, qty_item)

            is_free = rec.unit_price_ex == 0.0 and rec.currency_name == "Well of Souls"
            if is_free:
                cost_txt = t("dash.craft.free")
            elif rec.total_cost_ex is not None:
                if rec.quantity > 1 and rec.unit_price_ex is not None:
                    cost_txt = f"{format_exalted(rec.total_cost_ex)} ({rec.unit_price_ex:.1f} ea)"
                else:
                    cost_txt = format_exalted(rec.total_cost_ex)
            else:
                cost_txt = "—"
            cost_item = QTableWidgetItem(cost_txt)
            cost_item.setForeground(QColor("#3DDC84" if is_free else "#F3CA63"))
            self.craft_table.setItem(row_idx, 4, cost_item)

            risk_item = QTableWidgetItem(
                f"{craft_risk_label(rec.risk)} · {craft_budget_label(rec.budget_tier)}"
            )
            risk_item.setForeground(QColor(_CRAFT_RISK_COLORS.get(rec.risk, "#CFD6E6")))
            self.craft_table.setItem(row_idx, 5, risk_item)

            summary = rec.action_title or rec.why
            if rec.warning:
                summary += f"  ⚠ {rec.warning}"
            sum_item = QTableWidgetItem(summary)
            sum_item.setToolTip(
                rec.why + (t("dash.craft.tip_warn", warn=rec.warning) if rec.warning else "")
            )
            self.craft_table.setItem(row_idx, 6, sum_item)

        if filtered:
            self.craft_table.selectRow(0)
            self._on_craft_row_clicked(0, 0)
        else:
            self.craft_detail_title_lbl.setText(t("dash.craft.no_steps_title"))
            self.craft_detail_body_lbl.setText(t("dash.craft.no_steps_body"))
            self.craft_detail_warn_lbl.hide()

    def _on_craft_row_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._craft_visible_recs)):
            return
        rec = self._craft_visible_recs[row]
        self.craft_detail_title_lbl.setText(
            t(
                "dash.craft.detail_sel",
                step=rec.step_order,
                curr=rec.currency_name,
                qty=rec.quantity,
                title=rec.action_title,
            )
        )
        body = rec.why
        if rec.synergy_with:
            body += t("dash.craft.detail_syn", syn=rec.synergy_with)
        self.craft_detail_body_lbl.setText(body)
        if rec.warning:
            self.craft_detail_warn_lbl.setText(t("dash.craft.detail_warn", warn=rec.warning))
            self.craft_detail_warn_lbl.show()
        else:
            self.craft_detail_warn_lbl.hide()

    def _on_craft_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._craft_visible_recs):
            rec = self._craft_visible_recs[row]
            if rec.currency_name and rec.currency_name != "Well of Souls":
                self.open_market_search_for(rec.currency_name)

    def _on_craft_lookup_market_clicked(self) -> None:
        row = self.craft_table.currentRow()
        if row < 0 and self._craft_visible_recs:
            row = 0
        self._on_craft_row_double_clicked(row, 0)

    def is_overlay_mode(self) -> bool:
        return bool(self._overlay_mode)

    def set_overlay_mode(self, enabled: bool, opacity: float | None = None) -> None:
        self._overlay_mode = bool(enabled)
        if opacity is not None:
            target_opacity = max(0.55, min(1.0, float(opacity)))
        else:
            target_opacity = max(0.55, min(1.0, float(getattr(self.config, "dashboard_opacity", 0.95))))

        flags = self.windowFlags()
        has_top = bool(flags & Qt.WindowType.WindowStaysOnTopHint)
        if has_top != self._overlay_mode:
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self._overlay_mode)
            if was_visible:
                self.show()

        if IS_WINDOWS and self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            set_window_topmost(int(self.winId()), self._overlay_mode)

        self.setWindowOpacity(target_opacity if self._overlay_mode else 1.0)
        self.overlay_mode_btn.blockSignals(True)
        self.overlay_mode_btn.setChecked(self._overlay_mode)
        self.overlay_mode_btn.setText(
            t("dash.btn.overlay_on") if self._overlay_mode else t("dash.btn.overlay_off")
        )
        self.overlay_mode_btn.blockSignals(False)
        self.hide_to_game_btn.setVisible(self._overlay_mode)

    def _on_overlay_mode_btn_clicked(self, checked: bool) -> None:
        self.set_overlay_mode(checked)
        self.overlay_mode_toggled.emit(bool(checked))

    def hide_to_game(self) -> None:
        self.flush_ui_layout()
        self.hide()
        self.hidden_to_game_requested.emit()

    def load_config_into_ui(self, cfg: AppConfig) -> None:
        self.config = cfg
        lang_idx = self.lang_combo.findData(cfg.language)
        self.lang_combo.blockSignals(True)
        if lang_idx >= 0:
            self.lang_combo.setCurrentIndex(lang_idx)
        self.lang_combo.blockSignals(False)
        set_language(cfg.language)

        self.hk_check_edit.setText(cfg.hotkey_price_check)
        self.hk_trade_edit.setText(cfg.hotkey_open_trade)
        self.hk_quick_edit.setText(cfg.hotkey_quick_search)
        self.hk_dashboard_edit.setText(cfg.hotkey_toggle_dashboard)
        self.opacity_slider.setValue(int(round(cfg.overlay_opacity * 100)))
        self.dash_overlay_chk.setChecked(cfg.dashboard_overlay_mode)
        self.dash_opacity_slider.setValue(int(round(cfg.dashboard_opacity * 100)))
        self.ingame_dock_chk.setChecked(cfg.show_ingame_dock)
        self.instant_only_chk.setChecked(cfg.instant_buyout_only)
        self.roll_ratio_spin.setValue(round(cfg.min_roll_ratio * 100))
        self.char_level_spin.setValue(cfg.character_level)
        self.upg_max_lvl_spin.setValue(cfg.character_level)
        self.upg_budget_spin.setValue(cfg.upgrade_budget)
        cur_idx = self.upg_currency_combo.findData(cfg.upgrade_budget_currency)
        if cur_idx >= 0:
            self.upg_currency_combo.setCurrentIndex(cur_idx)
        self.account_name_edit.setText(cfg.account_name)
        self.shop_account_edit.setText(cfg.account_name)
        self.poesessid_edit.setText(cfg.poesessid)
        self.show_start_chk.setChecked(cfg.show_dashboard_on_start)
        self.set_history(cfg.history)
        self.set_overlay_mode(cfg.dashboard_overlay_mode, opacity=cfg.dashboard_opacity)
        self.retranslate_ui()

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
            "language": str(self.lang_combo.currentData() or "tr"),
            "league": self.league_combo.currentData() or "auto",
            "hotkey_price_check": self.hk_check_edit.text().strip() or "Ctrl+D",
            "hotkey_open_trade": self.hk_trade_edit.text().strip() or "Ctrl+Alt+D",
            "hotkey_quick_search": self.hk_quick_edit.text().strip() or "Ctrl+Shift+D",
            "hotkey_toggle_dashboard": self.hk_dashboard_edit.text().strip() or "F9",
            "overlay_opacity": self.opacity_slider.value() / 100.0,
            "dashboard_overlay_mode": self.dash_overlay_chk.isChecked(),
            "dashboard_opacity": self.dash_opacity_slider.value() / 100.0,
            "show_ingame_dock": self.ingame_dock_chk.isChecked(),
            "instant_buyout_only": self.instant_only_chk.isChecked(),
            "min_roll_ratio": self.roll_ratio_spin.value() / 100.0,
            "character_level": int(self.char_level_spin.value()),
            "upgrade_budget": float(self.upg_budget_spin.value()),
            "upgrade_budget_currency": str(self.upg_currency_combo.currentData() or "exalted_eq"),
            "account_name": self.account_name_edit.text().strip(),
            "poesessid": self.poesessid_edit.text().strip(),
            "show_dashboard_on_start": self.show_start_chk.isChecked(),
        }
        self.set_overlay_mode(
            bool(payload["dashboard_overlay_mode"]),
            opacity=float(payload["dashboard_opacity"]),
        )
        self.settings_saved.emit(payload)
        self.save_status_lbl.setText(t("dash.set.saved_ok"))

    def _configure_resizable_table(self, key: str, table: QTableWidget) -> None:
        header = table.horizontalHeader()
        header.setMinimumSectionSize(36)
        header.setStretchLastSection(False)
        for col in range(table.columnCount()):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        widths = self._DEFAULT_TABLE_WIDTHS.get(key, [])
        for col in range(min(len(widths), table.columnCount())):
            table.setColumnWidth(col, widths[col])
        header.sectionResized.connect(self._on_section_resized)
        self._managed_tables[key] = table

    def _register_splitter(self, key: str, splitter: QSplitter) -> None:
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)
        sizes = self._DEFAULT_SPLITTER_SIZES.get(key)
        if sizes:
            splitter.setSizes(list(sizes))
        splitter.splitterMoved.connect(self._on_splitter_moved)
        self._managed_splitters[key] = splitter

    def _on_section_resized(self, _index: int, _old_size: int, _new_size: int) -> None:
        self._schedule_layout_save()

    def _on_splitter_moved(self, _pos: int, _index: int) -> None:
        self._schedule_layout_save()

    def _schedule_layout_save(self) -> None:
        if self._restoring_layout:
            return
        self._layout_save_timer.start()

    def _emit_layout_changed(self) -> None:
        payload = self.capture_ui_layout()
        self.config.ui_layout = payload
        self.layout_changed.emit(payload)

    def capture_ui_layout(self) -> dict[str, Any]:
        prev_splitters = dict((self.config.ui_layout or {}).get("splitters") or {})
        splitters_out: dict[str, list[int]] = {}
        for key, sp in self._managed_splitters.items():
            sizes = [int(s) for s in sp.sizes()]
            if len(sizes) == sp.count() and sum(sizes) > 0 and all(s > 0 for s in sizes):
                splitters_out[key] = sizes
            elif isinstance(prev_splitters.get(key), list) and len(prev_splitters[key]) == sp.count():
                splitters_out[key] = [max(40, int(x)) for x in prev_splitters[key]]
        out: dict[str, Any] = {
            "window_size": [max(720, int(self.width())), max(480, int(self.height()))],
            "maximized": bool(self.isMaximized()),
            "splitters": splitters_out,
            "tables": {
                key: [max(36, int(tbl.columnWidth(c))) for c in range(tbl.columnCount())]
                for key, tbl in self._managed_tables.items()
            },
        }
        prev_dock_pos = (self.config.ui_layout or {}).get("dock_pos")
        if isinstance(prev_dock_pos, (list, tuple)) and len(prev_dock_pos) == 2:
            out["dock_pos"] = [int(prev_dock_pos[0]), int(prev_dock_pos[1])]
        prev_overlay = (self.config.ui_layout or {}).get("overlay")
        if isinstance(prev_overlay, dict) and prev_overlay:
            out["overlay"] = dict(prev_overlay)
        return out

    def apply_ui_layout(self, layout: dict[str, Any] | None) -> None:
        data = layout if isinstance(layout, dict) else {}
        prev = self._restoring_layout
        self._restoring_layout = True
        try:
            win_sz = data.get("window_size")
            if isinstance(win_sz, (list, tuple)) and len(win_sz) == 2:
                try:
                    w = max(720, int(win_sz[0]))
                    h = max(480, int(win_sz[1]))
                    self.resize(w, h)
                except (TypeError, ValueError):
                    self.resize(*self._DEFAULT_WINDOW_SIZE)
            else:
                self.resize(*self._DEFAULT_WINDOW_SIZE)

            if data.get("maximized"):
                self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

            splitters_cfg = data.get("splitters") if isinstance(data.get("splitters"), dict) else {}
            for key, sp in self._managed_splitters.items():
                raw_sizes = splitters_cfg.get(key)
                if (
                    isinstance(raw_sizes, (list, tuple))
                    and len(raw_sizes) == sp.count()
                    and all(isinstance(x, (int, float)) and int(x) > 0 for x in raw_sizes)
                ):
                    sp.setSizes([max(40, int(x)) for x in raw_sizes])
                else:
                    default_sizes = self._DEFAULT_SPLITTER_SIZES.get(key)
                    if default_sizes:
                        sp.setSizes(list(default_sizes))

            tables_cfg = data.get("tables") if isinstance(data.get("tables"), dict) else {}
            for key, tbl in self._managed_tables.items():
                header = tbl.horizontalHeader()
                for col in range(tbl.columnCount()):
                    header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
                raw_widths = tables_cfg.get(key)
                widths = (
                    raw_widths
                    if isinstance(raw_widths, (list, tuple)) and len(raw_widths) == tbl.columnCount()
                    else self._DEFAULT_TABLE_WIDTHS.get(key, [])
                )
                for col in range(min(len(widths), tbl.columnCount())):
                    try:
                        tbl.setColumnWidth(col, max(36, int(widths[col])))
                    except (TypeError, ValueError):
                        pass
        finally:
            self._restoring_layout = prev

    def flush_ui_layout(self) -> None:
        if self._layout_save_timer.isActive():
            self._layout_save_timer.stop()
            self._emit_layout_changed()

    def reset_ui_layout(self) -> None:
        self._layout_save_timer.stop()
        prev = self._restoring_layout
        self._restoring_layout = True
        try:
            if self.isMaximized():
                self.showNormal()
            self.config.ui_layout = {}
            self.apply_ui_layout({})
        finally:
            self._restoring_layout = prev
        self.layout_changed.emit({})
        self.reset_layout_btn.setText(t("dash.btn.reset_done"))
        QTimer.singleShot(1800, lambda: self.reset_layout_btn.setText(t("dash.btn.reset_layout")))
        self.save_status_lbl.setText(t("dash.save_reset_ok"))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not self._restoring_layout and self.isVisible():
            self._schedule_layout_save()

    def hideEvent(self, event) -> None:
        self._hide_upgrade_preview()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._hide_upgrade_preview()
        self.flush_ui_layout()
        super().closeEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self._overlay_mode:
            event.accept()
            self.hide_to_game()
            return
        super().keyPressEvent(event)


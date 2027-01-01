"""PoE 2 Ascendancy & Trial Finder tab widget (Sekhema / Chaos / Sanctum Relics)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...ascendancy import (
    ASCENDANCY_PRESETS,
    ASCENDANCY_STAGES,
    RELIC_TARGETS,
    AscendancyPreset,
    AscendancySearchOptions,
    AscendancySearchResult,
    TrialAssessment,
    TrialKind,
)
from ...i18n import t
from ...models import TradeListing
from ..theme import DarkDoubleSpinBox, DarkSpinBox, format_exalted

# Column indices for results table
_COL_PRICE = 0
_COL_TYPE = 1
_COL_NAME = 2
_COL_AREA_LV = 3
_COL_TRIALS = 4
_COL_POINTS = 5
_COL_REWARD = 6
_COL_VERDICT = 7
_COL_FEE = 8
_COL_AGE = 9
_COL_SELLER = 10
_COL_ACT = 11

# Default widths (px) preventing ellipsis truncation while leaving every column user-resizable.
DEFAULT_RESULTS_COL_WIDTHS: tuple[int, ...] = (82, 72, 132, 52, 44, 66, 122, 74, 56, 50, 104, 134)

_MODE_ORDER: tuple[tuple[TrialKind, str], ...] = (
    ("barya", "dash.asc.mode.barya"),
    ("ultimatum", "dash.asc.mode.ultimatum"),
    ("relic", "dash.asc.mode.relic"),
)

_CURRENCY_OPTIONS: tuple[tuple[str, str], ...] = (
    ("exalted_eq", "dash.asc.cur.ex_eq"),
    ("exalted", "dash.asc.cur.ex_only"),
    ("divine", "dash.asc.cur.div"),
    ("chaos", "dash.asc.cur.chaos"),
    ("chance", "dash.asc.cur.chance"),
    ("alch", "dash.asc.cur.alch"),
    ("regal", "dash.asc.cur.regal"),
    ("vaal", "dash.asc.cur.vaal"),
)

_SORT_OPTIONS: tuple[tuple[str, str], ...] = (
    ("price_asc", "dash.asc.sort.price_asc"),
    ("price_desc", "dash.asc.sort.price_desc"),
    ("ilvl_desc", "dash.asc.sort.ilvl_desc"),
    ("newest", "dash.asc.sort.newest"),
    ("profit_desc", "dash.asc.sort.profit_desc"),
)

# Maps backend AscendancyPreset.key -> (label_i18n_key, tip_i18n_key, sort_override)
_PRESET_UI_META: dict[str, tuple[str, str, str]] = {
    "barya_asc2": ("dash.asc.preset.barya_2nd", "dash.asc.preset.tip.barya_2nd", "price_asc"),
    "barya_asc3": ("dash.asc.preset.barya_3rd", "dash.asc.preset.tip.barya_3rd", "price_asc"),
    "barya_asc4": ("dash.asc.preset.barya_4th", "dash.asc.preset.tip.barya_4th", "price_asc"),
    "ult_asc2": ("dash.asc.preset.ult_2nd", "dash.asc.preset.tip.ult_2nd", "price_asc"),
    "ult_asc3": ("dash.asc.preset.ult_3rd", "dash.asc.preset.tip.ult_3rd", "price_asc"),
    "ult_asc4": ("dash.asc.preset.ult_4th", "dash.asc.preset.tip.ult_4th", "price_asc"),
    "ult_profit": ("dash.asc.preset.ult_profit", "dash.asc.preset.tip.ult_profit", "profit_desc"),
    "relic_honour_res": ("dash.asc.preset.relic_honour_res", "dash.asc.preset.tip.relic_honour_res", "price_asc"),
    "relic_max_honour": ("dash.asc.preset.relic_max_honour", "dash.asc.preset.tip.relic_max_honour", "price_asc"),
    "relic_farmer": ("dash.asc.preset.relic_farm", "dash.asc.preset.tip.relic_farm", "price_asc"),
}

_STAGE_UI_META: tuple[tuple[str, str, str], ...] = (
    ("dash.asc.prog.pts_tag1", "dash.asc.prog.row1", "#9DA7BE"),
    ("dash.asc.prog.pts_tag2", "dash.asc.prog.row2", "#6EA8FE"),
    ("dash.asc.prog.pts_tag3", "dash.asc.prog.row3", "#3DDC84"),
    ("dash.asc.prog.pts_tag4", "dash.asc.prog.row4", "#F3CA63"),
)

_RELIC_UI_META: dict[str, tuple[str, str]] = {
    "honour_res": ("dash.asc.relic.honour_res", "dash.asc.relic.honour_res_note"),
    "max_honour": ("dash.asc.relic.max_honour", "dash.asc.relic.max_honour_note"),
    "boss_damage": ("dash.asc.relic.boss_dmg", "dash.asc.relic.boss_dmg_note"),
    "movement_speed": ("dash.asc.relic.move_spd", "dash.asc.relic.move_spd_note"),
    "merchant_choices": ("dash.asc.relic.merchant", "dash.asc.relic.merchant_note"),
    "sacred_water": ("dash.asc.relic.water", "dash.asc.relic.water_note"),
    "relic_quantity": ("dash.asc.relic.relic_qty", "dash.asc.relic.relic_qty_note"),
}

_VERDICT_META: dict[str, tuple[str, str, str]] = {
    "SAFE": ("dash.asc.verdict.safe", "#3DDC84", "#112A20"),
    "CAUTION": ("dash.asc.verdict.caution", "#F3CA63", "#2A2013"),
    "DANGER": ("dash.asc.verdict.danger", "#F46060", "#2A1518"),
}

_STATUS_STYLES: dict[str, str] = {
    "muted": "color:#8E97AD;background:transparent;font-size:11px;",
    "info": "color:#6EA8FE;background:transparent;font-size:11px;font-weight:600;",
    "ok": "color:#3DDC84;background:transparent;font-size:11px;font-weight:600;",
    "warning": "color:#F3CA63;background:transparent;font-size:11px;font-weight:600;",
    "error": "color:#F48B8B;background:transparent;font-size:11px;font-weight:600;",
}


def _normalize_verdict(raw: str) -> str:
    up = (raw or "").strip().upper()
    if up in ("SAFE", "CAUTION", "DANGER"):
        return up
    if up in ("LOW", "GOOD", "OK"):
        return "SAFE"
    if up in ("HIGH", "RISKY", "BAD"):
        return "DANGER"
    return "CAUTION"


def _fmt_price_cell(listing: TradeListing | None) -> str:
    if listing is None:
        return "—"
    orig_cur = (listing.original_currency or "").strip().lower()
    if listing.original_amount and orig_cur and orig_cur not in ("exalted", "ex", "exa", "exalted orb"):
        cur_short = {
            "divine": "Div",
            "chaos": "C",
            "chance": "Ch",
            "alch": "Alc",
            "regal": "Reg",
            "vaal": "Vaal",
        }.get(orig_cur, orig_cur.capitalize()[:4])
        return f"{listing.original_amount:g} {cur_short}"
    if listing.exalted_value and listing.exalted_value > 0:
        return format_exalted(listing.exalted_value)
    if listing.original_amount:
        cur = (listing.original_currency or "").strip().capitalize()
        return f"{listing.original_amount:g} {cur}".strip()
    return "—"


class AscendancyTabWidget(QWidget):
    """Standalone PoE 2 Ascendancy & Trial Finder tab."""

    search_requested = Signal(object)  # AscendancySearchOptions
    open_trade_requested = Signal(object)  # AscendancySearchOptions
    live_search_requested = Signal(object)  # AscendancySearchOptions
    open_trade_url_requested = Signal(str)
    hideout_requested = Signal(object)  # TradeListing

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mode: TrialKind = "barya"
        self._active_preset_key: str = ""
        self._active_name_query: str = "Djinn Barya"
        self._busy: bool = False
        self._last_result: AscendancySearchResult | None = None
        self._rows: list[tuple[TradeListing, TrialAssessment | None]] = []
        self._last_trade_url: str = ""
        self._status_is_default: bool = True
        self._status_kind: str = "muted"
        self._mode_buttons: dict[str, QPushButton] = {}
        self._preset_buttons: dict[str, QPushButton] = {}
        self._prog_tag_labels: list[tuple[QLabel, str]] = []
        self._prog_body_labels: list[tuple[QLabel, str]] = []
        self._relic_checks: dict[str, QCheckBox] = {}
        self._relic_notes: dict[str, QLabel] = {}
        self._synced_char: Any | None = None

        self._build_ui()
        self.retranslate()
        self._update_mode_controls()
        self._update_relic_check_count()
        self._render_selected_detail(None)

    # --- UI construction ---

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(5)

        # 1. Header + Mode Switcher Card
        hdr_card = QFrame()
        hdr_card.setObjectName("GoldCard")
        hdr_lay = QHBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(10, 5, 10, 5)
        hdr_lay.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(1)
        self.header_lbl = QLabel()
        hfont = QFont(self.header_lbl.font())
        hfont.setPointSize(max(11, hfont.pointSize() + 1))
        hfont.setBold(True)
        self.header_lbl.setFont(hfont)
        self.header_lbl.setStyleSheet("color:#F3CA63;background:transparent;")
        self.sub_header_lbl = QLabel()
        self.sub_header_lbl.setObjectName("MutedLabel")
        self.sub_header_lbl.setStyleSheet("color:#8E97AD;font-size:11px;background:transparent;")
        self.sub_header_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_col.addWidget(self.header_lbl)
        title_col.addWidget(self.sub_header_lbl)
        hdr_lay.addLayout(title_col, 1)

        self.char_sync_btn = QPushButton("")
        self.char_sync_btn.setObjectName("GoldOutlineBtn")
        self.char_sync_btn.setFixedHeight(24)
        self.char_sync_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.char_sync_btn.clicked.connect(self._on_apply_synced_char_preset)
        self.char_sync_btn.hide()
        hdr_lay.addWidget(self.char_sync_btn)

        mode_frame = QFrame()
        mode_frame.setObjectName("ModeSwitchFrame")
        mf_lay = QHBoxLayout(mode_frame)
        mf_lay.setContentsMargins(2, 2, 2, 2)
        mf_lay.setSpacing(2)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        for idx, (mode_key, _label_key) in enumerate(_MODE_ORDER):
            btn = QPushButton()
            btn.setObjectName("ModeTabBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if mode_key == "barya":
                btn.setChecked(True)
            btn.clicked.connect(lambda _checked=False, mk=mode_key: self.set_mode(mk))
            self._mode_group.addButton(btn, idx)
            self._mode_buttons[mode_key] = btn
            mf_lay.addWidget(btn)
        hdr_lay.addWidget(mode_frame)

        self.count_pill = QLabel("0")
        self.count_pill.setObjectName("GoldPill")
        hdr_lay.addWidget(self.count_pill)
        root.addWidget(hdr_card)

        # 2. 1-Click Ascendancy Presets Strip (compact 2x5 grid matching ASCENDANCY_PRESETS)
        presets_card = QFrame()
        presets_card.setObjectName("SurfaceCard")
        presets_outer = QVBoxLayout(presets_card)
        presets_outer.setContentsMargins(10, 5, 10, 6)
        presets_outer.setSpacing(4)

        self.presets_lbl = QLabel()
        self.presets_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;font-weight:700;background:transparent;")
        presets_outer.addWidget(self.presets_lbl)

        self._presets_grid = QGridLayout()
        self._presets_grid.setContentsMargins(0, 0, 0, 0)
        self._presets_grid.setHorizontalSpacing(5)
        self._presets_grid.setVerticalSpacing(4)
        self._preset_btn_list: list[QPushButton] = []
        for idx, preset in enumerate(ASCENDANCY_PRESETS):
            btn = QPushButton()
            btn.setObjectName("QuickStatChip")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _checked=False, p=preset: self._apply_preset(p))
            self._preset_buttons[preset.key] = btn
            self._preset_btn_list.append(btn)
            r, c = divmod(idx, 5)
            self._presets_grid.addWidget(btn, r, c)
        for c in range(5):
            self._presets_grid.setColumnStretch(c, 1)
        self._preset_cols = 5
        presets_outer.addLayout(self._presets_grid)
        root.addWidget(presets_card)

        # 3. Search Filter Bar (wraps into stacked sub-rows when narrow)
        flt_card = QFrame()
        flt_card.setObjectName("SurfaceCard")
        flt_lay = QVBoxLayout(flt_card)
        flt_lay.setContentsMargins(10, 6, 10, 6)
        flt_lay.setSpacing(5)

        self._flt_row1_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._flt_row1_box.setSpacing(6)

        r1_left = QHBoxLayout()
        r1_left.setContentsMargins(0, 0, 0, 0)
        r1_left.setSpacing(5)

        self.area_lv_lbl = QLabel()
        self.area_lv_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        r1_left.addWidget(self.area_lv_lbl)

        self.min_area_spin = DarkSpinBox()
        self.min_area_spin.setRange(0, 100)
        self.min_area_spin.setFixedWidth(84)
        r1_left.addWidget(self.min_area_spin)

        dash_area = QLabel("–")
        dash_area.setStyleSheet("color:#7E879E;background:transparent;")
        r1_left.addWidget(dash_area)

        self.max_area_spin = DarkSpinBox()
        self.max_area_spin.setRange(0, 100)
        self.max_area_spin.setFixedWidth(84)
        r1_left.addWidget(self.max_area_spin)

        r1_left.addSpacing(4)

        self.trials_lbl = QLabel()
        self.trials_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        r1_left.addWidget(self.trials_lbl)

        self.min_trials_spin = DarkSpinBox()
        self.min_trials_spin.setRange(0, 10)
        self.min_trials_spin.setFixedWidth(82)
        r1_left.addWidget(self.min_trials_spin)

        dash_trials = QLabel("–")
        dash_trials.setStyleSheet("color:#7E879E;background:transparent;")
        r1_left.addWidget(dash_trials)

        self.max_trials_spin = DarkSpinBox()
        self.max_trials_spin.setRange(0, 10)
        self.max_trials_spin.setFixedWidth(82)
        r1_left.addWidget(self.max_trials_spin)
        r1_left.addStretch(1)

        r1_right = QHBoxLayout()
        r1_right.setContentsMargins(0, 0, 0, 0)
        r1_right.setSpacing(5)

        self.budget_lbl = QLabel()
        self.budget_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        r1_right.addWidget(self.budget_lbl)

        self.min_budget_spin = DarkDoubleSpinBox()
        self.min_budget_spin.setRange(0.0, 100000.0)
        self.min_budget_spin.setDecimals(1)
        self.min_budget_spin.setValue(0.0)
        self.min_budget_spin.setFixedWidth(84)
        r1_right.addWidget(self.min_budget_spin)

        dash_budget = QLabel("–")
        dash_budget.setStyleSheet("color:#7E879E;background:transparent;")
        r1_right.addWidget(dash_budget)

        self.budget_spin = DarkDoubleSpinBox()
        self.budget_spin.setRange(0.0, 100000.0)
        self.budget_spin.setDecimals(1)
        self.budget_spin.setValue(0.0)
        self.budget_spin.setFixedWidth(94)
        r1_right.addWidget(self.budget_spin)

        self.currency_combo = QComboBox()
        for code, _k in _CURRENCY_OPTIONS:
            self.currency_combo.addItem("", code)
        self.currency_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.currency_combo.setMinimumContentsLength(6)
        self.currency_combo.setMinimumWidth(78)
        r1_right.addWidget(self.currency_combo)

        self.instant_chk = QCheckBox()
        self.instant_chk.setChecked(True)
        r1_right.addWidget(self.instant_chk)
        r1_right.addStretch(1)

        self._flt_row1_box.addLayout(r1_left)
        self._flt_row1_box.addLayout(r1_right, 1)
        flt_lay.addLayout(self._flt_row1_box)

        self._flt_row2_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._flt_row2_box.setSpacing(6)

        r2_left = QHBoxLayout()
        r2_left.setContentsMargins(0, 0, 0, 0)
        r2_left.setSpacing(6)

        self.reward_lbl = QLabel()
        self.reward_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        r2_left.addWidget(self.reward_lbl)

        self.reward_edit = QLineEdit()
        self.reward_edit.setClearButtonEnabled(True)
        self.reward_edit.returnPressed.connect(self._on_search_clicked)
        r2_left.addWidget(self.reward_edit, 1)

        r2_right = QHBoxLayout()
        r2_right.setContentsMargins(0, 0, 0, 0)
        r2_right.setSpacing(6)

        self.sort_lbl = QLabel()
        self.sort_lbl.setStyleSheet("color:#CFD6E6;font-weight:600;background:transparent;")
        r2_right.addWidget(self.sort_lbl)

        self.sort_combo = QComboBox()
        for code, _k in _SORT_OPTIONS:
            self.sort_combo.addItem("", code)
        self.sort_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.sort_combo.setMinimumContentsLength(10)
        self.sort_combo.setMinimumWidth(116)
        r2_right.addWidget(self.sort_combo)

        self.search_btn = QPushButton()
        self.search_btn.setObjectName("GoldButton")
        self.search_btn.setMinimumWidth(78)
        self.search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_btn.clicked.connect(self._on_search_clicked)
        r2_right.addWidget(self.search_btn)

        self.open_trade_btn = QPushButton()
        self.open_trade_btn.setObjectName("GoldOutlineBtn")
        self.open_trade_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_trade_btn.clicked.connect(self._on_open_trade_clicked)
        r2_right.addWidget(self.open_trade_btn)

        self.open_live_btn = QPushButton()
        self.open_live_btn.setObjectName("GoldOutlineBtn")
        self.open_live_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_live_btn.clicked.connect(self._on_live_search_clicked)
        r2_right.addWidget(self.open_live_btn)

        self._flt_row2_box.addLayout(r2_left, 1)
        self._flt_row2_box.addLayout(r2_right)
        flt_lay.addLayout(self._flt_row2_box)

        self.status_lbl = QLabel()
        self.status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.status_lbl.setStyleSheet(_STATUS_STYLES["muted"])
        flt_lay.addWidget(self.status_lbl)

        root.addWidget(flt_card)

        # 4. Compact Split Body: Left Results Table | Right Guide & Relic Prep Panel
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)

        # Left: Results table card
        left_card = QFrame()
        left_card.setObjectName("SurfaceCard")
        left_lay = QVBoxLayout(left_card)
        left_lay.setContentsMargins(6, 6, 6, 6)
        left_lay.setSpacing(4)

        self.results_table = QTableWidget(0, 12)
        self.results_table.setAlternatingRowColors(True)
        self.results_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.results_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.results_table.verticalHeader().setVisible(False)
        self.results_table.verticalHeader().setDefaultSectionSize(28)
        self.results_table.setMinimumHeight(120)
        self.results_table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.results_table.itemSelectionChanged.connect(self._on_selection_changed)

        hdr = self.results_table.horizontalHeader()
        hdr.setMinimumSectionSize(36)
        hdr.setStretchLastSection(False)
        for col in range(self.results_table.columnCount()):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        for col, width in enumerate(DEFAULT_RESULTS_COL_WIDTHS):
            self.results_table.setColumnWidth(col, width)
        left_lay.addWidget(self.results_table, 1)

        self.empty_hint_lbl = QLabel()
        self.empty_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint_lbl.setStyleSheet("color:#7E879E;font-size:11px;padding:4px;background:transparent;")
        left_lay.addWidget(self.empty_hint_lbl)

        # Right: Scrollable Guide & Prep Panel (keeps Dashboard minimumSizeHint.height() <= 660)
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.setMinimumWidth(272)
        right_scroll.setMinimumHeight(120)

        right_body = QWidget()
        right_body.setStyleSheet("background:transparent;")
        right_lay = QVBoxLayout(right_body)
        right_lay.setContentsMargins(2, 0, 4, 0)
        right_lay.setSpacing(6)

        self.guide_hdr_lbl = QLabel()
        self.guide_hdr_lbl.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        right_lay.addWidget(self.guide_hdr_lbl)

        # Box 1: Selected Row Risk & Profit Box
        detail_card = QFrame()
        detail_card.setObjectName("GoldCard")
        det_lay = QVBoxLayout(detail_card)
        det_lay.setContentsMargins(8, 5, 8, 5)
        det_lay.setSpacing(2)

        det_hdr_row = QHBoxLayout()
        self.detail_hdr_lbl = QLabel()
        self.detail_hdr_lbl.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
        det_hdr_row.addWidget(self.detail_hdr_lbl, 1)

        self.detail_verdict_pill = QLabel("—")
        self.detail_verdict_pill.setObjectName("BadgePill")
        self.detail_verdict_pill.setVisible(False)
        det_hdr_row.addWidget(self.detail_verdict_pill)
        det_lay.addLayout(det_hdr_row)

        self.detail_title_lbl = QLabel()
        self.detail_title_lbl.setWordWrap(True)
        self.detail_title_lbl.setStyleSheet("color:#E7EAF2;font-size:11px;font-weight:600;background:transparent;")
        det_lay.addWidget(self.detail_title_lbl)

        self.detail_metrics_lbl = QLabel()
        self.detail_metrics_lbl.setWordWrap(True)
        self.detail_metrics_lbl.setStyleSheet("color:#B5BED4;font-size:10px;background:transparent;")
        self.detail_metrics_lbl.setVisible(False)
        det_lay.addWidget(self.detail_metrics_lbl)

        self.detail_tags_lbl = QLabel()
        self.detail_tags_lbl.setWordWrap(True)
        self.detail_tags_lbl.setStyleSheet("color:#F48B8B;font-size:10px;background:transparent;")
        self.detail_tags_lbl.setVisible(False)
        det_lay.addWidget(self.detail_tags_lbl)

        self.detail_tips_lbl = QLabel()
        self.detail_tips_lbl.setWordWrap(True)
        self.detail_tips_lbl.setStyleSheet("color:#A6B0C6;font-size:10px;background:transparent;")
        self.detail_tips_lbl.setVisible(False)
        det_lay.addWidget(self.detail_tips_lbl)

        right_lay.addWidget(detail_card)

        # Box 2: Ascendancy Progression Tracker (driven by ASCENDANCY_STAGES)
        prog_card = QFrame()
        prog_card.setObjectName("SurfaceCard")
        prog_lay = QVBoxLayout(prog_card)
        prog_lay.setContentsMargins(8, 5, 8, 5)
        prog_lay.setSpacing(3)

        self.prog_hdr_lbl = QLabel()
        self.prog_hdr_lbl.setStyleSheet("color:#CFD6E6;font-size:11px;font-weight:700;background:transparent;")
        prog_lay.addWidget(self.prog_hdr_lbl)

        for idx, stage in enumerate(ASCENDANCY_STAGES):
            tag_key, row_key, color_hex = _STAGE_UI_META[idx]
            r_lay = QHBoxLayout()
            r_lay.setSpacing(5)
            tag_lbl = QLabel()
            tag_lbl.setFixedWidth(60)
            tag_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tag_lbl.setStyleSheet(
                f"background:#1B202E;border:1px solid {color_hex};border-radius:3px;"
                f"color:{color_hex};font-size:10px;font-weight:700;padding:1px 2px;"
            )
            tag_lbl.setToolTip(
                f"Sekhema: {stage['sekhema_boss']} · Chaos: {stage['chaos_boss']}"
            )
            body_lbl = QLabel()
            body_lbl.setWordWrap(True)
            body_lbl.setStyleSheet("color:#CFD6E6;font-size:10px;background:transparent;")
            r_lay.addWidget(tag_lbl, 0, Qt.AlignmentFlag.AlignTop)
            r_lay.addWidget(body_lbl, 1)
            prog_lay.addLayout(r_lay)
            self._prog_tag_labels.append((tag_lbl, tag_key))
            self._prog_body_labels.append((body_lbl, row_key))

        right_lay.addWidget(prog_card)

        # Box 3: Sekhema Relic Checklist (driven by RELIC_TARGETS)
        relic_card = QFrame()
        relic_card.setObjectName("SurfaceCard")
        relic_lay = QVBoxLayout(relic_card)
        relic_lay.setContentsMargins(8, 5, 8, 5)
        relic_lay.setSpacing(2)

        relic_hdr_row = QHBoxLayout()
        self.relic_hdr_lbl = QLabel()
        self.relic_hdr_lbl.setStyleSheet("color:#CFD6E6;font-size:11px;font-weight:700;background:transparent;")
        relic_hdr_row.addWidget(self.relic_hdr_lbl, 1)

        self.relic_count_pill = QLabel(f"0/{len(RELIC_TARGETS)}")
        self.relic_count_pill.setObjectName("BadgePill")
        relic_hdr_row.addWidget(self.relic_count_pill)
        relic_lay.addLayout(relic_hdr_row)

        for target in RELIC_TARGETS:
            rkey = str(target["key"])
            chk = QCheckBox()
            chk.setStyleSheet("color:#D4DAE8;font-size:10px;font-weight:600;background:transparent;")
            chk.setToolTip(f"{target['stat_hint']} ({target['target_value']})")
            chk.toggled.connect(self._update_relic_check_count)
            note = QLabel()
            note.setWordWrap(True)
            note.setStyleSheet("color:#8E97AD;font-size:9px;padding-left:20px;background:transparent;")
            relic_lay.addWidget(chk)
            relic_lay.addWidget(note)
            self._relic_checks[rkey] = chk
            self._relic_notes[rkey] = note

        right_lay.addWidget(relic_card)
        right_lay.addStretch(1)

        right_scroll.setWidget(right_body)

        self.main_splitter.addWidget(left_card)
        self.main_splitter.addWidget(right_scroll)
        self.main_splitter.setStretchFactor(0, 3)
        self.main_splitter.setStretchFactor(1, 2)
        self.main_splitter.setSizes([720, 340])
        root.addWidget(self.main_splitter, 1)

    # --- Public API ---

    def set_mode(self, mode: str) -> None:
        normalized: TrialKind = mode if mode in ("barya", "ultimatum", "relic") else "barya"  # type: ignore[assignment]
        self._mode = normalized
        if normalized == "barya":
            self._active_name_query = "Djinn Barya"
        elif normalized == "ultimatum":
            self._active_name_query = "Inscribed Ultimatum"
        else:
            self._active_name_query = ""
        btn = self._mode_buttons.get(normalized)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self._update_mode_controls()

    def current_mode(self) -> TrialKind:
        return self._mode

    def build_search_options(self) -> AscendancySearchOptions:
        """Build AscendancySearchOptions matching poe2_exalt_overlay.ascendancy."""
        min_area = int(self.min_area_spin.value()) or None
        max_area = int(self.max_area_spin.value()) or None
        min_trials = int(self.min_trials_spin.value()) or None
        max_trials = int(self.max_trials_spin.value()) or None
        min_budget = float(self.min_budget_spin.value()) if self.min_budget_spin.value() > 0 else 0.0
        max_budget = float(self.budget_spin.value()) if self.budget_spin.value() > 0 else 0.0
        currency = str(self.currency_combo.currentData() or "exalted_eq")
        instant = bool(self.instant_chk.isChecked())
        reward_query = self.reward_edit.text().strip()
        sort_mode = str(self.sort_combo.currentData() or "price_asc")

        return AscendancySearchOptions(
            kind=self._mode,
            min_area_level=min_area,
            max_area_level=max_area,
            min_trials=None if self._mode == "relic" else min_trials,
            max_trials=None if self._mode == "relic" else max_trials,
            min_budget=min_budget,
            max_budget=max_budget,
            budget_currency=currency,
            instant_only=instant,
            sort_mode=sort_mode,
            name_query=self._active_name_query,
            reward_query=reward_query,
        )

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self.search_btn.setEnabled(not self._busy)
        self.search_btn.setText(t("dash.asc.searching_btn") if self._busy else t("dash.asc.search_btn"))
        if self._busy:
            self.set_status(t("dash.asc.status.searching"), kind="info")

    def set_status(self, text: str, kind: str = "muted") -> None:
        self._status_is_default = False
        self._status_kind = kind if kind in _STATUS_STYLES else "muted"
        self.status_lbl.setText(text)
        self.status_lbl.setStyleSheet(_STATUS_STYLES[self._status_kind])

    def set_result(self, result: AscendancySearchResult | Any) -> None:
        """Populate results table and status bar from AscendancySearchResult."""
        self.set_busy(False)
        self._last_result = result
        if result is None:
            self._rows = []
            self._last_trade_url = ""
            self.results_table.setRowCount(0)
            self.count_pill.setText("0")
            self.empty_hint_lbl.setVisible(True)
            self._render_selected_detail(None)
            return

        self._last_trade_url = getattr(result, "trade_url", "") or ""
        err = getattr(result, "error", None)
        if err:
            self._rows = []
            self.results_table.setRowCount(0)
            self.count_pill.setText("0")
            self.empty_hint_lbl.setVisible(True)
            self.set_status(t("app.asc.search_err", err=err), kind="error")
            self._render_selected_detail(None)
            return

        listings: list[TradeListing] = list(getattr(result, "listings", None) or [])
        raw_assessments = getattr(result, "assessments", None) or {}
        paired: list[tuple[TradeListing, TrialAssessment | None]] = []
        for idx, lst in enumerate(listings):
            key = lst.listing_id or f"row_{idx}"
            assessment = raw_assessments.get(key) if isinstance(raw_assessments, dict) else None
            paired.append((lst, assessment))

        self._rows = paired
        self._render_table()

        total = int(getattr(result, "total", len(paired)) or len(paired))
        league = str(getattr(result, "league", "") or "—")
        warning = getattr(result, "warning", None)
        self.count_pill.setText(str(len(paired)))
        if paired:
            status_txt = t("dash.asc.status.results", shown=len(paired), total=total, league=league)
            if warning:
                status_txt = f"{status_txt} · {warning}"
            self.set_status(status_txt, kind="ok")
            self.results_table.selectRow(0)
        else:
            empty_txt = t("dash.asc.status.empty")
            if warning:
                empty_txt = f"{empty_txt} · {warning}"
            self.set_status(empty_txt, kind="warning")
            self._render_selected_detail(None)

    def set_synced_character(self, char: Any | None) -> None:
        self._synced_char = char
        self._refresh_char_sync_btn()

    def _on_apply_synced_char_preset(self) -> None:
        ch = self._synced_char
        if ch is None or not hasattr(ch, "recommended_ascendancy_preset"):
            return
        pkey = ch.recommended_ascendancy_preset()
        for preset in ASCENDANCY_PRESETS:
            if preset.key == pkey:
                self._apply_preset(preset)
                break

    def _refresh_char_sync_btn(self) -> None:
        ch = self._synced_char
        if ch is None or not getattr(ch, "name", ""):
            self.char_sync_btn.hide()
            return
        pkey = ch.recommended_ascendancy_preset() if hasattr(ch, "recommended_ascendancy_preset") else "barya_asc3"
        meta = _PRESET_UI_META.get(pkey)
        preset_lbl = t(meta[0]) if meta else pkey
        hdr = getattr(ch, "header_label", lambda: ch.name)()
        self.char_sync_btn.setText(f"👤 {hdr} → {preset_lbl}")
        self.char_sync_btn.show()

    def retranslate(self) -> None:
        """Retranslate all UI strings for the active language."""
        self.header_lbl.setText(t("dash.asc.hdr"))
        self.sub_header_lbl.setText(t("dash.asc.sub_hdr"))
        self._refresh_char_sync_btn()

        for mode_key, label_key in _MODE_ORDER:
            if mode_key in self._mode_buttons:
                self._mode_buttons[mode_key].setText(t(label_key))

        self.presets_lbl.setText(t("dash.asc.presets_lbl"))
        for preset in ASCENDANCY_PRESETS:
            btn = self._preset_buttons.get(preset.key)
            meta = _PRESET_UI_META.get(preset.key)
            if btn is not None and meta is not None:
                lbl_key, tip_key, _sort = meta
                btn.setText(t(lbl_key))
                btn.setToolTip(t(tip_key))

        self.area_lv_lbl.setText(t("dash.asc.area_lv_lbl"))
        self.min_area_spin.setSpecialValueText(t("dash.asc.min_ph"))
        self.max_area_spin.setSpecialValueText(t("dash.asc.max_ph"))
        self.trials_lbl.setText(t("dash.asc.trials_lbl"))
        self.min_trials_spin.setSpecialValueText(t("dash.asc.min_ph"))
        self.max_trials_spin.setSpecialValueText(t("dash.asc.max_ph"))
        self.budget_lbl.setText(t("dash.asc.budget_range_lbl"))
        self.min_budget_spin.setSpecialValueText(t("dash.asc.min_budget_ph"))
        self.budget_spin.setSpecialValueText(t("dash.asc.budget_unlimited"))

        for idx, (_code, key) in enumerate(_CURRENCY_OPTIONS):
            self.currency_combo.setItemText(idx, t(key))

        self.instant_chk.setText(t("dash.asc.instant_chk"))
        self.instant_chk.setToolTip(t("dash.asc.instant_tip"))
        self.reward_lbl.setText(t("dash.asc.reward_lbl"))
        self._update_mode_controls()

        self.sort_lbl.setText(t("dash.asc.sort_lbl"))
        for idx, (_code, key) in enumerate(_SORT_OPTIONS):
            self.sort_combo.setItemText(idx, t(key))

        self.search_btn.setText(t("dash.asc.searching_btn") if self._busy else t("dash.asc.search_btn"))
        self.open_trade_btn.setText(t("dash.asc.open_trade_btn"))
        self.open_trade_btn.setToolTip(t("dash.asc.open_trade_tip"))
        self.open_live_btn.setText(t("dash.asc.live_search_btn"))
        self.open_live_btn.setToolTip(t("dash.asc.live_search_tip"))

        self.results_table.setHorizontalHeaderLabels([
            t("dash.asc.col.price"),
            t("dash.asc.col.type"),
            t("dash.asc.col.name"),
            t("dash.asc.col.area_lv"),
            t("dash.asc.col.trials"),
            t("dash.asc.col.points"),
            t("dash.asc.col.reward"),
            t("dash.asc.col.verdict"),
            t("dash.asc.col.fee"),
            t("dash.asc.col.age"),
            t("dash.asc.col.seller"),
            t("dash.asc.col.act"),
        ])
        self.empty_hint_lbl.setText(t("dash.asc.table_empty"))

        self.guide_hdr_lbl.setText(t("dash.asc.guide.hdr"))
        self.detail_hdr_lbl.setText(t("dash.asc.detail.hdr"))
        self.prog_hdr_lbl.setText(t("dash.asc.prog.hdr"))
        for lbl, key in self._prog_tag_labels:
            lbl.setText(t(key))
        for lbl, key in self._prog_body_labels:
            lbl.setText(t(key))

        self.relic_hdr_lbl.setText(t("dash.asc.relic.hdr"))
        for target in RELIC_TARGETS:
            rkey = str(target["key"])
            meta = _RELIC_UI_META.get(rkey)
            if meta is not None:
                lbl_key, note_key = meta
                self._relic_checks[rkey].setText(t(lbl_key))
                self._relic_notes[rkey].setText(t(note_key))
        self._update_relic_check_count()

        if self._status_is_default:
            self.status_lbl.setText(t("dash.asc.status.ready"))
            self.status_lbl.setStyleSheet(_STATUS_STYLES["muted"])
        elif self._last_result is not None and not getattr(self._last_result, "error", None):
            warning = getattr(self._last_result, "warning", None)
            if self._rows:
                total = int(getattr(self._last_result, "total", len(self._rows)) or len(self._rows))
                league = str(getattr(self._last_result, "league", "") or "—")
                status_txt = t("dash.asc.status.results", shown=len(self._rows), total=total, league=league)
            else:
                status_txt = t("dash.asc.status.empty")
            if warning:
                status_txt = f"{status_txt} · {warning}"
            self.status_lbl.setText(status_txt)

        if self._rows:
            cur_row = self.results_table.currentRow()
            self._render_table()
            if 0 <= cur_row < len(self._rows):
                self.results_table.selectRow(cur_row)
                self._render_selected_detail(self._rows[cur_row])
            else:
                self._render_selected_detail(None)
        else:
            self._render_selected_detail(None)

    def retranslate_ui(self) -> None:
        """Alias matching DashboardWindow's tab convention."""
        self.retranslate()

    # --- Internal helpers ---

    def _update_mode_controls(self) -> None:
        is_relic = self._mode == "relic"
        self.min_trials_spin.setEnabled(not is_relic)
        self.max_trials_spin.setEnabled(not is_relic)
        self.trials_lbl.setEnabled(not is_relic)
        self.reward_edit.setPlaceholderText(
            t("dash.asc.reward_ph_relic") if is_relic else t("dash.asc.reward_ph")
        )

    def _update_relic_check_count(self) -> None:
        done = sum(1 for chk in self._relic_checks.values() if chk.isChecked())
        total = len(self._relic_checks)
        self.relic_count_pill.setText(t("dash.asc.relic.check_count", done=done, total=total))

    def _apply_preset(self, preset: AscendancyPreset) -> None:
        self._active_preset_key = preset.key
        for other_key, btn in self._preset_buttons.items():
            btn.setChecked(other_key == preset.key)

        self.set_mode(preset.kind)
        self._active_name_query = preset.name_query
        self.min_area_spin.setValue(int(preset.min_area_level or 0))
        self.max_area_spin.setValue(int(preset.max_area_level or 0))
        self.min_trials_spin.setValue(int(preset.min_trials or 0))
        self.max_trials_spin.setValue(int(preset.max_trials or 0))
        self.reward_edit.setText(
            preset.default_relic_stats[0] if preset.default_relic_stats else ""
        )

        meta = _PRESET_UI_META.get(preset.key)
        sort_by = meta[2] if meta is not None else "price_asc"
        s_idx = self.sort_combo.findData(sort_by)
        if s_idx >= 0:
            self.sort_combo.setCurrentIndex(s_idx)

        self._on_search_clicked()

    def _on_search_clicked(self) -> None:
        opts = self.build_search_options()
        self.set_busy(True)
        self.search_requested.emit(opts)

    def _on_open_trade_clicked(self) -> None:
        opts = self.build_search_options()
        self.open_trade_requested.emit(opts)

    def _on_live_search_clicked(self) -> None:
        opts = self.build_search_options()
        self.live_search_requested.emit(opts)

    def _row_info(self, listing: TradeListing, assessment: TrialAssessment | None) -> dict[str, Any]:
        parsed = listing.parsed_item
        item_type = (assessment.kind if assessment is not None else self._mode) or self._mode
        name = (
            listing.item_name
            or (parsed.display_title if parsed is not None else "")
            or "—"
        )
        area_lv = (
            assessment.area_level
            if assessment is not None and assessment.area_level is not None
            else (parsed.area_level if parsed is not None and parsed.area_level is not None else listing.item_level)
        )
        trials = (
            assessment.num_trials
            if assessment is not None and assessment.num_trials is not None
            else (parsed.num_trials if parsed is not None else None)
        )
        points = assessment.asc_points_eligible if assessment is not None else 0
        reward = assessment.reward_text if assessment is not None else ""
        sacrifice = assessment.sacrifice_text if assessment is not None else ""
        est_profit = assessment.estimated_profit_ex if assessment is not None else None

        mods_summary = ""
        if parsed is not None and parsed.mods:
            mods_summary = " · ".join(
                (m.clean_text or m.raw_text) for m in parsed.mods[:2] if (m.clean_text or m.raw_text)
            )
        reward_or_mods = reward or mods_summary or "—"

        verdict = _normalize_verdict(assessment.verdict if assessment is not None else "SAFE")
        danger_tags = list(assessment.danger_tags) if assessment is not None else []
        tips = list(assessment.tips) if assessment is not None else []

        return {
            "listing": listing,
            "parsed": parsed,
            "item_type": item_type,
            "name": name,
            "area_lv": area_lv,
            "trials": trials,
            "points": points,
            "reward": reward,
            "sacrifice": sacrifice,
            "reward_or_mods": reward_or_mods,
            "est_profit": est_profit,
            "verdict": verdict,
            "danger_tags": danger_tags,
            "tips": tips,
            "seller": listing.seller or "—",
        }

    def _type_short_label(self, item_type: str) -> str:
        low = (item_type or "").lower()
        if "ult" in low or "chaos" in low:
            return t("dash.asc.type.ultimatum")
        if "relic" in low:
            return t("dash.asc.type.relic")
        return t("dash.asc.type.barya")

    def _render_table(self) -> None:
        self.results_table.setRowCount(len(self._rows))
        self.empty_hint_lbl.setVisible(len(self._rows) == 0)
        for row_idx, (listing, assessment) in enumerate(self._rows):
            info = self._row_info(listing, assessment)

            price_item = QTableWidgetItem(_fmt_price_cell(listing))
            price_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            price_item.setForeground(QBrush(QColor("#F3CA63")))
            if listing.original_amount and listing.original_currency:
                tip = f"{listing.original_amount:g} {listing.original_currency}"
                if listing.exalted_value and listing.exalted_value > 0:
                    tip += f" (≈ {format_exalted(listing.exalted_value)})"
                price_item.setToolTip(tip)
            self.results_table.setItem(row_idx, _COL_PRICE, price_item)

            type_item = QTableWidgetItem(self._type_short_label(info["item_type"]))
            type_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            type_item.setForeground(QBrush(QColor("#9DA7BE")))
            self.results_table.setItem(row_idx, _COL_TYPE, type_item)

            name_item = QTableWidgetItem(info["name"])
            name_item.setToolTip(info["name"])
            name_item.setForeground(QBrush(QColor("#E7EAF2")))
            self.results_table.setItem(row_idx, _COL_NAME, name_item)

            lv_txt = f"Lv {info['area_lv']}" if info["area_lv"] else "—"
            lv_item = QTableWidgetItem(lv_txt)
            lv_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.results_table.setItem(row_idx, _COL_AREA_LV, lv_item)

            tr_txt = str(info["trials"]) if info["trials"] else "—"
            tr_item = QTableWidgetItem(tr_txt)
            tr_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.results_table.setItem(row_idx, _COL_TRIALS, tr_item)

            pts_val = int(info["points"] or 0)
            pts_txt = t("dash.asc.pts_fmt", pts=pts_val) if pts_val > 0 else t("dash.asc.pts_none")
            pts_item = QTableWidgetItem(pts_txt)
            pts_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if pts_val >= 8:
                pts_item.setForeground(QBrush(QColor("#F3CA63")))
            elif pts_val > 0:
                pts_item.setForeground(QBrush(QColor("#3DDC84")))
            self.results_table.setItem(row_idx, _COL_POINTS, pts_item)

            rew_item = QTableWidgetItem(info["reward_or_mods"])
            rew_item.setToolTip(info["reward_or_mods"])
            self.results_table.setItem(row_idx, _COL_REWARD, rew_item)

            v_key, v_fg, v_bg = _VERDICT_META[info["verdict"]]
            v_item = QTableWidgetItem(t(v_key))
            v_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            v_item.setForeground(QBrush(QColor(v_fg)))
            v_item.setBackground(QBrush(QColor(v_bg)))
            self.results_table.setItem(row_idx, _COL_VERDICT, v_item)

            fee_txt = f"{listing.gold_fee:,}" if listing.gold_fee else "—"
            fee_item = QTableWidgetItem(fee_txt)
            fee_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            fee_item.setForeground(QBrush(QColor("#D4B56A" if listing.gold_fee else "#6C758C")))
            self.results_table.setItem(row_idx, _COL_FEE, fee_item)

            age_txt = (listing.age_text or "").strip() or "—"
            age_item = QTableWidgetItem(age_txt)
            age_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            age_item.setForeground(QBrush(QColor("#9DA7BE")))
            self.results_table.setItem(row_idx, _COL_AGE, age_item)

            seller_item = QTableWidgetItem(info["seller"])
            seller_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            seller_item.setForeground(QBrush(QColor("#B5BED4")))
            self.results_table.setItem(row_idx, _COL_SELLER, seller_item)

            act_w = QWidget()
            act_lay = QHBoxLayout(act_w)
            act_lay.setContentsMargins(3, 2, 3, 2)
            act_lay.setSpacing(3)

            trade_url = listing.seller_url or self._last_trade_url
            trade_btn = QPushButton(t("dash.asc.btn.trade"))
            trade_btn.setObjectName("RowTradeBtn")
            trade_btn.setFixedHeight(22)
            trade_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            trade_btn.setEnabled(bool(trade_url))
            trade_btn.clicked.connect(
                lambda _c=False, u=trade_url: self.open_trade_url_requested.emit(u) if u else None
            )
            act_lay.addWidget(trade_btn)

            is_sec = listing.sale_type == "securable" or bool(listing.hideout_token)
            ho_btn = QPushButton(t("dash.asc.btn.hideout") if is_sec else t("dash.asc.btn.whisper"))
            ho_btn.setObjectName("RowHideoutBtn" if is_sec else "RowWhisperBtn")
            ho_btn.setFixedHeight(22)
            ho_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if is_sec:
                ho_btn.setToolTip(t("dash.asc.tip.hideout_btn"))
            ho_btn.clicked.connect(
                lambda _c=False, lst=listing: self.hideout_requested.emit(lst)
            )
            act_lay.addWidget(ho_btn)

            self.results_table.setCellWidget(row_idx, _COL_ACT, act_w)

    def _on_selection_changed(self) -> None:
        row = self.results_table.currentRow()
        if 0 <= row < len(self._rows):
            self._render_selected_detail(self._rows[row])
        else:
            self._render_selected_detail(None)

    def _render_selected_detail(self, entry: tuple[TradeListing, TrialAssessment | None] | None) -> None:
        if entry is None:
            self.detail_verdict_pill.setVisible(False)
            self.detail_title_lbl.setText(t("dash.asc.detail.empty"))
            self.detail_metrics_lbl.setVisible(False)
            self.detail_tags_lbl.setVisible(False)
            self.detail_tips_lbl.setVisible(False)
            return

        listing, assessment = entry
        info = self._row_info(listing, assessment)
        v_key, v_fg, v_bg = _VERDICT_META[info["verdict"]]
        self.detail_verdict_pill.setText(t(v_key))
        self.detail_verdict_pill.setStyleSheet(
            f"background:{v_bg};border:1px solid {v_fg};border-radius:4px;"
            f"padding:2px 6px;color:{v_fg};font-size:10px;font-weight:700;"
        )
        self.detail_verdict_pill.setVisible(True)

        lv_str = f" · Lv {info['area_lv']}" if info["area_lv"] else ""
        tr_str = f" · {info['trials']}T" if info["trials"] else ""
        pts_str = f" · {t('dash.asc.pts_fmt', pts=info['points'])}" if info["points"] else ""
        self.detail_title_lbl.setText(f"{info['name']}{lv_str}{tr_str}{pts_str}")

        metric_lines: list[str] = [
            t("dash.asc.detail.cost", val=_fmt_price_cell(listing))
        ]
        if info["reward"]:
            metric_lines.append(t("dash.asc.detail.reward", val=info["reward"]))
        if info["sacrifice"]:
            metric_lines.append(t("dash.asc.detail.sacrifice", val=info["sacrifice"]))
        if info["est_profit"] is not None:
            sign = "+" if float(info["est_profit"]) > 0 else ""
            metric_lines.append(
                t("dash.asc.detail.profit", val=f"{sign}{float(info['est_profit']):.1f} Ex")
            )
        self.detail_metrics_lbl.setText("\n".join(metric_lines))
        self.detail_metrics_lbl.setVisible(True)

        if info["danger_tags"]:
            self.detail_tags_lbl.setText(
                f"{t('dash.asc.detail.dangers')}: " + ", ".join(info["danger_tags"])
            )
            self.detail_tags_lbl.setStyleSheet("color:#F48B8B;font-size:10px;font-weight:600;background:transparent;")
        else:
            self.detail_tags_lbl.setText(t("dash.asc.detail.no_dangers"))
            self.detail_tags_lbl.setStyleSheet("color:#3DDC84;font-size:10px;background:transparent;")
        self.detail_tags_lbl.setVisible(True)

        tip_lines: list[str] = []
        if info["tips"]:
            tip_lines.append(f"{t('dash.asc.detail.tips')}: " + " · ".join(info["tips"]))
        parsed = info["parsed"]
        if parsed is not None and parsed.mods and not info["reward"]:
            mod_txts = [(m.clean_text or m.raw_text) for m in parsed.mods[:4] if (m.clean_text or m.raw_text)]
            if mod_txts:
                tip_lines.append(f"{t('dash.asc.detail.mods')}: " + " | ".join(mod_txts))
        if tip_lines:
            self.detail_tips_lbl.setText("\n".join(tip_lines))
            self.detail_tips_lbl.setVisible(True)
        else:
            self.detail_tips_lbl.setVisible(False)

    def apply_responsive_width(self, width: int) -> None:
        if hasattr(self, "_flt_row1_box"):
            d1 = QBoxLayout.Direction.TopToBottom if width < 960 else QBoxLayout.Direction.LeftToRight
            if self._flt_row1_box.direction() != d1:
                self._flt_row1_box.setDirection(d1)
        if hasattr(self, "_flt_row2_box"):
            d2 = QBoxLayout.Direction.TopToBottom if width < 780 else QBoxLayout.Direction.LeftToRight
            if self._flt_row2_box.direction() != d2:
                self._flt_row2_box.setDirection(d2)
        if hasattr(self, "_presets_grid") and hasattr(self, "_preset_btn_list"):
            cols = 5 if width >= 880 else 2
            if getattr(self, "_preset_cols", 5) != cols:
                self._preset_cols = cols
                while self._presets_grid.count():
                    self._presets_grid.takeAt(0)
                for c in range(5):
                    self._presets_grid.setColumnStretch(c, 0)
                for idx, btn in enumerate(self._preset_btn_list):
                    r, c = divmod(idx, cols)
                    self._presets_grid.addWidget(btn, r, c)
                for c in range(cols):
                    self._presets_grid.setColumnStretch(c, 1)
        if hasattr(self, "main_splitter"):
            sp_orient = Qt.Orientation.Vertical if width < 880 else Qt.Orientation.Horizontal
            if self.main_splitter.orientation() != sp_orient:
                self.main_splitter.setOrientation(sp_orient)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.apply_responsive_width(self.width())


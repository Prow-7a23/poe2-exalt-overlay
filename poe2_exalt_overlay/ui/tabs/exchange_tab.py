"""PoE 2 Currency Exchange Route Finder, Manual Ange Flip ROI & Momentum Radar tab."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...exchange_calc import (
    ConversionRoute,
    FlipOpportunity,
    best_conversion_route,
    compute_flip_radar,
    compute_manual_ange_flip,
    currency_display_label,
)
from ...i18n import category_label, t
from ...models import CurrencyRates, EconomyQuote
from ..theme import DarkDoubleSpinBox, DarkSpinBox, format_exalted

_CURRENCY_OPTIONS: tuple[tuple[str, str], ...] = (
    ("exalted", "Ex"),
    ("divine", "Div"),
    ("chaos", "Chaos"),
)

_COL_ITEM = 0
_COL_CAT = 1
_COL_EX = 2
_COL_CHG = 3
_COL_VOL = 4
_COL_SCORE = 5

_COL_HEADER_KEYS = (
    "dash.exchange.col.item",
    "dash.exchange.col.cat",
    "dash.exchange.col.ex",
    "dash.exchange.col.chg",
    "dash.exchange.col.vol",
    "dash.exchange.col.score",
)


def _fmt_amount(val: float, currency_key: str) -> str:
    label = currency_display_label(currency_key)
    if val >= 1000:
        return f"{val:,.1f} {label}"
    if val >= 10:
        return f"{val:.2f} {label}"
    if val >= 1:
        return f"{val:.3f} {label}"
    return f"{val:.4f} {label}"


def _fmt_rate(val: float) -> str:
    if val >= 100:
        return f"{val:,.2f}"
    if val >= 1:
        return f"{val:.3f}"
    return f"{val:.5f}"


def _fmt_volume(val: float) -> str:
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}k"
    return f"{val:,.0f}"


def _fmt_ex_signed(val: float) -> str:
    sign = "+" if val > 0 else ("-" if val < 0 else "")
    mag = abs(val)
    if mag >= 1000:
        return f"{sign}{mag:,.1f} Ex"
    if mag >= 10:
        return f"{sign}{mag:.2f} Ex"
    return f"{sign}{mag:.2f} Ex"


class _MetricTile(QFrame):
    """Compact dark KPI tile for the manual Ange flip calculator."""

    def __init__(self, *, gold_accent: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GoldCard" if gold_accent else "SurfaceCard")
        self.setStyleSheet(
            "QFrame#GoldCard { background-color: #1D1B17; border: 1px solid #6E5623; border-radius: 6px; }"
            "QFrame#SurfaceCard { background-color: #11151E; border: 1px solid #262E42; border-radius: 6px; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(2)

        self.title_lbl = QLabel()
        self.title_lbl.setObjectName("MutedLabel")
        self.title_lbl.setStyleSheet("background: transparent; font-size: 10px; font-weight: 600;")
        lay.addWidget(self.title_lbl)

        self.value_lbl = QLabel("—")
        vfont = QFont(self.value_lbl.font())
        vfont.setPointSize(max(11, vfont.pointSize() + 2))
        vfont.setBold(True)
        self.value_lbl.setFont(vfont)
        self.value_lbl.setStyleSheet(
            f"background: transparent; color: {'#F3CA63' if gold_accent else '#E7EAF2'};"
        )
        lay.addWidget(self.value_lbl)

        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("MutedLabel")
        self.sub_lbl.setStyleSheet("background: transparent; font-size: 10px;")
        lay.addWidget(self.sub_lbl)


class ExchangeTabWidget(QWidget):
    """Currency conversion route finder, manual Ange flip ROI, and momentum radar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rates: CurrencyRates | None = None
        self._quotes: list[EconomyQuote] = []
        self._routes: list[ConversionRoute] = []
        self._opportunities: list[FlipOpportunity] = []

        self._build_ui()
        self.retranslate_ui()
        self._recalc_routes()
        self._recalc_manual_flip()
        self._refresh_radar_table()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(8)

        # Header card
        hdr_card = QFrame()
        hdr_card.setObjectName("SurfaceCard")
        self._hdr_box = QBoxLayout(QBoxLayout.Direction.LeftToRight, hdr_card)
        self._hdr_box.setContentsMargins(12, 8, 12, 8)
        self._hdr_box.setSpacing(6)

        self.header_lbl = QLabel()
        self.header_lbl.setWordWrap(True)
        self.header_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        hdr_font = QFont(self.header_lbl.font())
        hdr_font.setPointSize(max(10, hdr_font.pointSize() + 1))
        hdr_font.setBold(True)
        self.header_lbl.setFont(hdr_font)
        self.header_lbl.setStyleSheet("background: transparent; color: #F3CA63;")
        self._hdr_box.addWidget(self.header_lbl, 1)

        hdr_badges = QHBoxLayout()
        hdr_badges.setContentsMargins(0, 0, 0, 0)
        hdr_badges.setSpacing(6)

        self.div_rate_pill = QLabel("1 Div = — Ex")
        self.div_rate_pill.setObjectName("GoldPill")
        hdr_badges.addWidget(self.div_rate_pill)

        self.chaos_rate_pill = QLabel("1 C = — Ex")
        self.chaos_rate_pill.setObjectName("BadgePill")
        hdr_badges.addWidget(self.chaos_rate_pill)

        self.hdr_est_badge = QLabel()
        self.hdr_est_badge.setObjectName("BadgePill")
        self.hdr_est_badge.setStyleSheet(
            "background-color: #2A2013; border: 1px solid #916A28; border-radius: 4px;"
            " padding: 3px 8px; color: #F3CA63; font-size: 11px; font-weight: 600;"
        )
        hdr_badges.addWidget(self.hdr_est_badge)
        hdr_badges.addStretch(1)
        self._hdr_box.addLayout(hdr_badges)
        root.addWidget(hdr_card)

        # Top split: Conversion Route Finder | Manual Ange Flip & Gold ROI
        self._top_split_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._top_split_box.setContentsMargins(0, 0, 0, 0)
        self._top_split_box.setSpacing(8)

        # Left: Route Finder
        route_card = QFrame()
        route_card.setObjectName("SurfaceCard")
        route_lay = QVBoxLayout(route_card)
        route_lay.setContentsMargins(12, 10, 12, 10)
        route_lay.setSpacing(8)

        self.route_hdr_lbl = QLabel()
        self.route_hdr_lbl.setStyleSheet(
            "background: transparent; color: #CFD6E6; font-weight: 700; font-size: 12px;"
        )
        route_lay.addWidget(self.route_hdr_lbl)

        form_grid = QGridLayout()
        form_grid.setContentsMargins(0, 0, 0, 0)
        form_grid.setHorizontalSpacing(6)
        form_grid.setVerticalSpacing(4)

        self.amount_lbl = QLabel()
        self.amount_lbl.setObjectName("MutedLabel")
        self.amount_spin = DarkDoubleSpinBox()
        self.amount_spin.setRange(0.01, 1_000_000.0)
        self.amount_spin.setDecimals(2)
        self.amount_spin.setSingleStep(1.0)
        self.amount_spin.setValue(1.0)
        self.amount_spin.valueChanged.connect(self._recalc_routes)

        self.from_lbl = QLabel()
        self.from_lbl.setObjectName("MutedLabel")
        self.from_combo = QComboBox()
        for code, lbl in _CURRENCY_OPTIONS:
            self.from_combo.addItem(lbl, code)
        self.from_combo.setCurrentIndex(1)  # Div
        self.from_combo.currentIndexChanged.connect(self._recalc_routes)

        self.swap_btn = QPushButton("⇄")
        self.swap_btn.setFixedWidth(34)
        self.swap_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.swap_btn.clicked.connect(self._on_swap_currencies)

        self.to_lbl = QLabel()
        self.to_lbl.setObjectName("MutedLabel")
        self.to_combo = QComboBox()
        for code, lbl in _CURRENCY_OPTIONS:
            self.to_combo.addItem(lbl, code)
        self.to_combo.setCurrentIndex(2)  # Chaos
        self.to_combo.currentIndexChanged.connect(self._recalc_routes)

        self.calc_btn = QPushButton()
        self.calc_btn.setObjectName("GoldButton")
        self.calc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calc_btn.clicked.connect(self._recalc_routes)

        form_grid.addWidget(self.amount_lbl, 0, 0)
        form_grid.addWidget(self.from_lbl, 0, 1)
        form_grid.addWidget(self.to_lbl, 0, 3)

        form_grid.addWidget(self.amount_spin, 1, 0)
        form_grid.addWidget(self.from_combo, 1, 1)
        form_grid.addWidget(self.swap_btn, 1, 2)
        form_grid.addWidget(self.to_combo, 1, 3)
        form_grid.addWidget(self.calc_btn, 1, 4)

        form_grid.setColumnStretch(0, 2)
        form_grid.setColumnStretch(1, 1)
        form_grid.setColumnStretch(3, 1)
        route_lay.addLayout(form_grid)

        self._routes_container = QVBoxLayout()
        self._routes_container.setContentsMargins(0, 2, 0, 0)
        self._routes_container.setSpacing(5)
        route_lay.addLayout(self._routes_container)

        self.route_empty_lbl = QLabel("—")
        self.route_empty_lbl.setObjectName("MutedLabel")
        self.route_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.route_empty_lbl.setStyleSheet(
            "background: #11151E; border: 1px dashed #2A3142; border-radius: 6px; padding: 10px; color: #8E97AD;"
        )
        route_lay.addWidget(self.route_empty_lbl)
        route_lay.addStretch(1)

        self._top_split_box.addWidget(route_card, 1)

        # Right: Manual Live Ange Flip & Gold ROI
        manual_card = QFrame()
        manual_card.setObjectName("SurfaceCard")
        manual_lay = QVBoxLayout(manual_card)
        manual_lay.setContentsMargins(12, 10, 12, 10)
        manual_lay.setSpacing(8)

        self.manual_hdr_lbl = QLabel()
        self.manual_hdr_lbl.setStyleSheet(
            "background: transparent; color: #CFD6E6; font-weight: 700; font-size: 12px;"
        )
        manual_lay.addWidget(self.manual_hdr_lbl)

        m_grid = QGridLayout()
        m_grid.setContentsMargins(0, 0, 0, 0)
        m_grid.setHorizontalSpacing(8)
        m_grid.setVerticalSpacing(4)

        self.buy_lbl = QLabel()
        self.buy_lbl.setObjectName("MutedLabel")
        self.buy_spin = DarkDoubleSpinBox()
        self.buy_spin.setRange(0.0, 1_000_000.0)
        self.buy_spin.setDecimals(2)
        self.buy_spin.setSingleStep(1.0)
        self.buy_spin.setValue(10.0)
        self.buy_spin.valueChanged.connect(self._recalc_manual_flip)

        self.sell_lbl = QLabel()
        self.sell_lbl.setObjectName("MutedLabel")
        self.sell_spin = DarkDoubleSpinBox()
        self.sell_spin.setRange(0.0, 1_000_000.0)
        self.sell_spin.setDecimals(2)
        self.sell_spin.setSingleStep(1.0)
        self.sell_spin.setValue(11.5)
        self.sell_spin.valueChanged.connect(self._recalc_manual_flip)

        self.qty_lbl = QLabel()
        self.qty_lbl.setObjectName("MutedLabel")
        self.qty_spin = DarkDoubleSpinBox()
        self.qty_spin.setRange(0.01, 1_000_000.0)
        self.qty_spin.setDecimals(2)
        self.qty_spin.setSingleStep(1.0)
        self.qty_spin.setValue(10.0)
        self.qty_spin.valueChanged.connect(self._recalc_manual_flip)

        self.gold_fee_lbl = QLabel()
        self.gold_fee_lbl.setObjectName("MutedLabel")
        self.gold_fee_spin = DarkSpinBox()
        self.gold_fee_spin.setRange(0, 100_000_000)
        self.gold_fee_spin.setSingleStep(500)
        self.gold_fee_spin.setValue(5000)
        self.gold_fee_spin.valueChanged.connect(self._recalc_manual_flip)

        m_grid.addWidget(self.buy_lbl, 0, 0)
        m_grid.addWidget(self.sell_lbl, 0, 1)
        m_grid.addWidget(self.buy_spin, 1, 0)
        m_grid.addWidget(self.sell_spin, 1, 1)

        m_grid.addWidget(self.qty_lbl, 2, 0)
        m_grid.addWidget(self.gold_fee_lbl, 2, 1)
        m_grid.addWidget(self.qty_spin, 3, 0)
        m_grid.addWidget(self.gold_fee_spin, 3, 1)
        m_grid.setColumnStretch(0, 1)
        m_grid.setColumnStretch(1, 1)
        manual_lay.addLayout(m_grid)

        kpi_row = QHBoxLayout()
        kpi_row.setContentsMargins(0, 2, 0, 0)
        kpi_row.setSpacing(6)

        self.net_tile = _MetricTile(gold_accent=True)
        self.roi_tile = _MetricTile()
        self.gold_roi_tile = _MetricTile()
        kpi_row.addWidget(self.net_tile, 1)
        kpi_row.addWidget(self.roi_tile, 1)
        kpi_row.addWidget(self.gold_roi_tile, 1)
        manual_lay.addLayout(kpi_row)
        manual_lay.addStretch(1)

        self._top_split_box.addWidget(manual_card, 1)
        root.addLayout(self._top_split_box)

        # Bottom: Directional Flip Radar table
        radar_card = QFrame()
        radar_card.setObjectName("SurfaceCard")
        radar_lay = QVBoxLayout(radar_card)
        radar_lay.setContentsMargins(12, 10, 12, 10)
        radar_lay.setSpacing(6)

        radar_hdr_row = QHBoxLayout()
        radar_hdr_row.setContentsMargins(0, 0, 0, 0)
        radar_hdr_row.setSpacing(8)

        self.radar_hdr_lbl = QLabel()
        self.radar_hdr_lbl.setStyleSheet(
            "background: transparent; color: #CFD6E6; font-weight: 700; font-size: 12px;"
        )
        radar_hdr_row.addWidget(self.radar_hdr_lbl)

        self.radar_est_badge = QLabel()
        self.radar_est_badge.setObjectName("GoldPill")
        radar_hdr_row.addWidget(self.radar_est_badge)

        radar_hdr_row.addStretch(1)

        self.radar_count_pill = QLabel("0")
        self.radar_count_pill.setObjectName("BadgePill")
        radar_hdr_row.addWidget(self.radar_count_pill)
        radar_lay.addLayout(radar_hdr_row)

        self.radar_table = QTableWidget(0, len(_COL_HEADER_KEYS))
        self.radar_table.setAlternatingRowColors(True)
        self.radar_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.radar_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.radar_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.radar_table.verticalHeader().setVisible(False)
        self.radar_table.verticalHeader().setDefaultSectionSize(26)
        hdr = self.radar_table.horizontalHeader()
        hdr.setSectionResizeMode(_COL_ITEM, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(_COL_CAT, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_EX, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_CHG, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_VOL, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_SCORE, QHeaderView.ResizeMode.ResizeToContents)
        self.radar_table.cellDoubleClicked.connect(self._on_radar_row_double_clicked)
        radar_lay.addWidget(self.radar_table, 1)

        self.radar_empty_lbl = QLabel("—")
        self.radar_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.radar_empty_lbl.setObjectName("MutedLabel")
        self.radar_empty_lbl.setStyleSheet(
            "background: #11151E; border: 1px dashed #2A3142; border-radius: 6px; padding: 14px; color: #8E97AD;"
        )
        radar_lay.addWidget(self.radar_empty_lbl)

        root.addWidget(radar_card, 1)

    def _clear_routes_ui(self) -> None:
        while self._routes_container.count():
            item = self._routes_container.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _on_swap_currencies(self) -> None:
        src_idx = self.from_combo.currentIndex()
        dst_idx = self.to_combo.currentIndex()
        self.from_combo.blockSignals(True)
        self.to_combo.blockSignals(True)
        self.from_combo.setCurrentIndex(dst_idx)
        self.to_combo.setCurrentIndex(src_idx)
        self.from_combo.blockSignals(False)
        self.to_combo.blockSignals(False)
        self._recalc_routes()

    def _recalc_routes(self) -> None:
        self._clear_routes_ui()
        if self._rates is None:
            self._routes = []
            self.route_empty_lbl.setVisible(True)
            return

        src_key = str(self.from_combo.currentData() or "divine")
        dst_key = str(self.to_combo.currentData() or "chaos")
        amt = float(self.amount_spin.value())

        self._routes = best_conversion_route(amt, src_key, dst_key, self._rates, self._quotes)
        if not self._routes:
            self.route_empty_lbl.setVisible(True)
            return

        self.route_empty_lbl.setVisible(False)
        for idx, route in enumerate(self._routes):
            is_best = idx == 0
            row_frame = QFrame()
            if is_best:
                row_frame.setStyleSheet(
                    "QFrame { background-color: #1F1C14; border: 1px solid #8A6B2A; border-radius: 6px; }"
                )
            else:
                row_frame.setStyleSheet(
                    "QFrame { background-color: #11151E; border: 1px solid #232A3C; border-radius: 6px; }"
                )
            row_lay = QHBoxLayout(row_frame)
            row_lay.setContentsMargins(10, 6, 10, 6)
            row_lay.setSpacing(8)

            rank_lbl = QLabel(f"#{idx + 1}")
            rank_lbl.setObjectName("GoldPill" if is_best else "BadgePill")
            row_lay.addWidget(rank_lbl)

            path_lbl = QLabel(route.path)
            path_lbl.setStyleSheet(
                f"background: transparent; border: none; color: {'#FBE18D' if is_best else '#CFD6E6'};"
                f" font-weight: {'700' if is_best else '500'};"
            )
            row_lay.addWidget(path_lbl, 1)

            hops_lbl = QLabel(f"{route.hops} hop" if route.hops > 0 else "0 hop")
            hops_lbl.setObjectName("BadgePill")
            row_lay.addWidget(hops_lbl)

            rate_lbl = QLabel(f"1:{_fmt_rate(route.effective_rate)}")
            rate_lbl.setStyleSheet(
                "background: transparent; border: none; color: #8E97AD; font-size: 11px;"
            )
            row_lay.addWidget(rate_lbl)

            out_lbl = QLabel(_fmt_amount(route.output_amount, dst_key))
            out_lbl.setStyleSheet(
                f"background: transparent; border: none; color: {'#6EE7A8' if is_best else '#E7EAF2'};"
                " font-weight: 700;"
            )
            row_lay.addWidget(out_lbl)

            if route.note:
                note_lbl = QLabel(route.note)
                note_color = "#6EE7A8" if route.note.startswith("+") else ("#F48B8B" if route.note.startswith("-") else "#9DA7BE")
                note_lbl.setStyleSheet(
                    f"background: transparent; border: none; color: {note_color}; font-size: 10px; font-weight: 600;"
                )
                row_lay.addWidget(note_lbl)

            self._routes_container.addWidget(row_frame)

    def _recalc_manual_flip(self) -> None:
        res = compute_manual_ange_flip(
            buy_price_ex=float(self.buy_spin.value()),
            sell_price_ex=float(self.sell_spin.value()),
            quantity=float(self.qty_spin.value()),
            gold_fee_per_trade=int(self.gold_fee_spin.value()),
        )
        net_color = "#6EE7A8" if res.net_profit_ex > 0 else ("#F48B8B" if res.net_profit_ex < 0 else "#F3CA63")
        self.net_tile.value_lbl.setText(_fmt_ex_signed(res.net_profit_ex))
        self.net_tile.value_lbl.setStyleSheet(f"background: transparent; color: {net_color};")
        total_buy = float(self.buy_spin.value()) * float(self.qty_spin.value())
        self.net_tile.sub_lbl.setText(f"Σ {format_exalted(total_buy)}" if total_buy > 0 else "Σ 0 Ex")

        roi_sign = "+" if res.roi_pct > 0 else ""
        self.roi_tile.value_lbl.setText(f"{roi_sign}{res.roi_pct:.2f}%")
        self.roi_tile.value_lbl.setStyleSheet(f"background: transparent; color: {net_color};")
        self.roi_tile.sub_lbl.setText(f"2 × {int(self.gold_fee_spin.value()):,} G")

        self.gold_roi_tile.value_lbl.setText(f"{res.ex_per_10k_gold:.2f} Ex")
        self.gold_roi_tile.value_lbl.setStyleSheet(f"background: transparent; color: {net_color};")
        self.gold_roi_tile.sub_lbl.setText(f"Σ {res.total_gold:,} G")

    def _refresh_radar_table(self) -> None:
        self._opportunities = compute_flip_radar(self._quotes, self._rates, top_n=15)
        self.radar_count_pill.setText(str(len(self._opportunities)))

        has_rows = bool(self._opportunities)
        self.radar_table.setVisible(has_rows)
        self.radar_empty_lbl.setVisible(not has_rows)

        self.radar_table.setRowCount(len(self._opportunities))
        for row, opp in enumerate(self._opportunities):
            item_cell = QTableWidgetItem(opp.name)
            item_cell.setData(Qt.ItemDataRole.UserRole, opp.exalted_value)
            self.radar_table.setItem(row, _COL_ITEM, item_cell)

            cat_cell = QTableWidgetItem(category_label(opp.category))
            cat_cell.setForeground(QColor("#9DA7BE"))
            self.radar_table.setItem(row, _COL_CAT, cat_cell)

            ex_cell = QTableWidgetItem(format_exalted(opp.exalted_value))
            ex_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            ex_cell.setForeground(QColor("#F3CA63"))
            self.radar_table.setItem(row, _COL_EX, ex_cell)

            chg_sign = "+" if opp.change_7d > 0 else ""
            chg_cell = QTableWidgetItem(f"{chg_sign}{opp.change_7d:.1f}%")
            chg_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            chg_color = "#6EE7A8" if opp.change_7d > 0 else ("#F48B8B" if opp.change_7d < 0 else "#9DA7BE")
            chg_cell.setForeground(QColor(chg_color))
            self.radar_table.setItem(row, _COL_CHG, chg_cell)

            vol_cell = QTableWidgetItem(_fmt_volume(opp.volume_exalted))
            vol_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.radar_table.setItem(row, _COL_VOL, vol_cell)

            score_cell = QTableWidgetItem(f"{opp.score:.1f}")
            score_cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            score_cell.setForeground(QColor("#FBE18D"))
            self.radar_table.setItem(row, _COL_SCORE, score_cell)

    def _on_radar_row_double_clicked(self, row: int, _col: int) -> None:
        item = self.radar_table.item(row, _COL_ITEM)
        if item is None:
            return
        ex_val = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(ex_val, (int, float)) and ex_val > 0:
            self.buy_spin.setValue(float(ex_val))
            self.sell_spin.setValue(round(float(ex_val) * 1.05, 2))

    def _refresh_rate_pills(self) -> None:
        if self._rates is not None and self._rates.exalted_per_divine > 0:
            self.div_rate_pill.setText(f"1 Div = {self._rates.exalted_per_divine:.0f} Ex")
        else:
            self.div_rate_pill.setText("1 Div = — Ex")

        if self._rates is not None and self._rates.exalted_per_chaos > 0:
            self.chaos_rate_pill.setText(f"1 C = {self._rates.exalted_per_chaos:.1f} Ex")
        else:
            self.chaos_rate_pill.setText("1 C = — Ex")

    def update_market_data(self, rates: CurrencyRates | None, quotes: list[EconomyQuote]) -> None:
        """Update conversion routes, rate pills, and momentum radar with live market data."""
        self._rates = rates
        self._quotes = list(quotes or [])
        self._refresh_rate_pills()
        self._recalc_routes()
        self._refresh_radar_table()

    def retranslate_ui(self) -> None:
        """Apply current i18n language to all labels, buttons, and table headers."""
        self.header_lbl.setText(t("dash.exchange.hdr"))
        self.route_hdr_lbl.setText(t("dash.exchange.route_hdr"))
        self.manual_hdr_lbl.setText(t("dash.exchange.manual_hdr"))
        self.radar_hdr_lbl.setText(t("dash.exchange.radar_hdr"))

        est_txt = t("dash.exchange.est_badge")
        self.hdr_est_badge.setText(est_txt)
        self.radar_est_badge.setText(est_txt)

        self.amount_lbl.setText(t("dash.exchange.amount"))
        self.from_lbl.setText(t("dash.exchange.from"))
        self.to_lbl.setText(t("dash.exchange.to"))
        self.calc_btn.setText(t("dash.exchange.calc"))

        self.buy_lbl.setText(t("dash.exchange.buy_ex"))
        self.sell_lbl.setText(t("dash.exchange.sell_ex"))
        self.qty_lbl.setText(t("dash.exchange.qty"))
        self.gold_fee_lbl.setText(t("dash.exchange.gold_fee"))

        self.net_tile.title_lbl.setText(t("dash.exchange.net_ex"))
        self.roi_tile.title_lbl.setText(t("dash.exchange.roi_pct"))
        self.gold_roi_tile.title_lbl.setText(t("dash.exchange.gold_roi"))

        self.radar_table.setHorizontalHeaderLabels([t(k) for k in _COL_HEADER_KEYS])
        self._refresh_radar_table()

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        if hasattr(self, "_hdr_box"):
            h_dir = QBoxLayout.Direction.TopToBottom if width < 760 else QBoxLayout.Direction.LeftToRight
            if self._hdr_box.direction() != h_dir:
                self._hdr_box.setDirection(h_dir)
        if hasattr(self, "_top_split_box"):
            t_dir = QBoxLayout.Direction.TopToBottom if width < 860 else QBoxLayout.Direction.LeftToRight
            if self._top_split_box.direction() != t_dir:
                self._top_split_box.setDirection(t_dir)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.apply_responsive_width(self.width())


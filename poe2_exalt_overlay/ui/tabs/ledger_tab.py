"""PoE 2 Trade Profit Ledger sub-view widget mounted inside Dükkanım."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...i18n import format_duration_short, t
from ...models import SoldShopEvent as _BaseSoldShopEvent
from ...shop_tracker import ProfitLedgerSummary
from ..theme import format_divine, format_exalted

_COL_ITEM = 0
_COL_TAB = 1
_COL_CAT = 2
_COL_PRICE = 3
_COL_CRAFT_COST = 4
_COL_NET = 5
_COL_DUR = 6
_COL_DATE = 7

_COL_HEADER_KEYS = (
    "dash.ledger.col.item",
    "dash.ledger.col.tab",
    "dash.ledger.col.cat",
    "dash.ledger.col.price",
    "dash.ledger.col.craft_cost",
    "dash.ledger.col.net",
    "dash.ledger.col.dur",
    "dash.ledger.col.date",
)


def _fmt_date_short(iso_str: str) -> str:
    txt = (iso_str or "").strip()
    if not txt:
        return "—"
    if "T" in txt:
        date_part, rest = txt.split("T", 1)
        time_part = rest.replace("Z", "")[:5]
        if len(date_part) >= 10:
            return f"{date_part[5:10]} {time_part}"
        return f"{date_part} {time_part}"
    return txt[:16]


def _fmt_ex_signed(val: float) -> str:
    sign = "+" if val > 0 else ("-" if val < 0 else "")
    mag = abs(val)
    if mag >= 1000:
        return f"{sign}{mag:,.0f} Ex"
    if mag >= 10:
        return f"{sign}{mag:.1f} Ex"
    return f"{sign}{mag:.2f} Ex"


def _fmt_ex_zero(val: float) -> str:
    if val <= 0:
        return "0 Ex"
    return format_exalted(val)


def _parse_cost_input(raw: str) -> float | None:
    cleaned = (raw or "").strip().lower()
    for token in ("exalted", "ex", ","):
        if token == ",":
            cleaned = cleaned.replace(",", ".")
        else:
            cleaned = cleaned.replace(token, "")
    cleaned = cleaned.strip()
    if not cleaned:
        return 0.0
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if val < 0:
        return 0.0
    return round(val, 2)


class _KpiCard(QFrame):
    """Compact metric card for the profit ledger KPI strip."""

    def __init__(self, *, gold_accent: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GoldCard" if gold_accent else "SurfaceCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(2)

        self.title_lbl = QLabel()
        self.title_lbl.setObjectName("MutedLabel")
        self.title_lbl.setStyleSheet("background: transparent; font-size: 11px; font-weight: 600;")
        lay.addWidget(self.title_lbl)

        self.value_lbl = QLabel("—")
        val_font = QFont(self.value_lbl.font())
        val_font.setPointSize(max(12, val_font.pointSize() + 3))
        val_font.setBold(True)
        self.value_lbl.setFont(val_font)
        color = "#F3CA63" if gold_accent else "#E7EAF2"
        self.value_lbl.setStyleSheet(f"background: transparent; color: {color};")
        lay.addWidget(self.value_lbl)

        self.sub_lbl = QLabel("")
        self.sub_lbl.setObjectName("MutedLabel")
        self.sub_lbl.setStyleSheet("background: transparent; font-size: 10px;")
        lay.addWidget(self.sub_lbl)


class LedgerTabWidget(QWidget):
    """Trade Profit Ledger sub-view showing revenue KPIs, category breakdown, and editable sold log."""

    craft_cost_changed = Signal(str, float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._events: list[_BaseSoldShopEvent] = []
        self._summary: ProfitLedgerSummary = ProfitLedgerSummary()
        self._populating: bool = False
        self._last_cost_by_row: dict[int, float] = {}

        self._build_ui()
        self.retranslate_ui()
        self._render_empty_or_data()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        root.setSpacing(8)

        # 5 KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setContentsMargins(0, 0, 0, 0)
        kpi_row.setSpacing(8)

        self.kpi_today = _KpiCard()
        self.kpi_week = _KpiCard()
        self.kpi_league = _KpiCard()
        self.kpi_net = _KpiCard(gold_accent=True)
        self.kpi_avg_time = _KpiCard()

        for card in (self.kpi_today, self.kpi_week, self.kpi_league, self.kpi_net, self.kpi_avg_time):
            kpi_row.addWidget(card, 1)
        root.addLayout(kpi_row)

        # Top categories summary strip
        self.cat_card = QFrame()
        self.cat_card.setObjectName("SurfaceCard")
        cat_outer = QHBoxLayout(self.cat_card)
        cat_outer.setContentsMargins(10, 6, 10, 6)
        cat_outer.setSpacing(8)

        self.cat_hdr_lbl = QLabel()
        self.cat_hdr_lbl.setStyleSheet(
            "background: transparent; color: #CFD6E6; font-size: 11px; font-weight: 700;"
        )
        cat_outer.addWidget(self.cat_hdr_lbl)

        self._cat_pills_lay = QHBoxLayout()
        self._cat_pills_lay.setContentsMargins(0, 0, 0, 0)
        self._cat_pills_lay.setSpacing(6)
        cat_outer.addLayout(self._cat_pills_lay)
        cat_outer.addStretch(1)
        root.addWidget(self.cat_card)

        # Sold ledger table
        self.table = QTableWidget(0, len(_COL_HEADER_KEYS))
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(_COL_ITEM, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(_COL_TAB, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_CAT, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_PRICE, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_CRAFT_COST, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_NET, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_DUR, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(_COL_DATE, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemChanged.connect(self._on_table_item_changed)
        root.addWidget(self.table, 1)

        # Empty state label
        self.empty_lbl = QLabel()
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setObjectName("MutedLabel")
        self.empty_lbl.setStyleSheet(
            "background: #121620; border: 1px dashed #2A3142; border-radius: 6px; padding: 18px; color: #8E97AD;"
        )
        root.addWidget(self.empty_lbl)

    def _clear_category_pills(self) -> None:
        while self._cat_pills_lay.count():
            item = self._cat_pills_lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _render_kpis(self, summary: ProfitLedgerSummary) -> None:
        def _div_sub(div_sale: float, div_cur: float, count: int) -> str:
            parts: list[str] = []
            if div_cur > 0:
                d_txt = format_divine(div_cur)
                if div_sale > 0 and abs(div_sale - div_cur) >= 0.05:
                    d_txt = f"{d_txt} ({format_divine(div_sale)})"
                parts.append(d_txt)
            parts.append(f"n={count}")
            return " · ".join(parts)

        self.kpi_today.value_lbl.setText(_fmt_ex_zero(summary.today_exalted))
        self.kpi_today.sub_lbl.setText(
            _div_sub(summary.today_divines_at_sale, summary.today_divines_current, summary.today_count)
        )

        self.kpi_week.value_lbl.setText(_fmt_ex_zero(summary.week_exalted))
        self.kpi_week.sub_lbl.setText(
            _div_sub(summary.week_divines_at_sale, summary.week_divines_current, summary.week_count)
        )

        self.kpi_league.value_lbl.setText(_fmt_ex_zero(summary.league_exalted))
        self.kpi_league.sub_lbl.setText(
            _div_sub(summary.league_divines_at_sale, summary.league_divines_current, summary.sold_count)
        )

        net_val = summary.net_profit_exalted
        self.kpi_net.value_lbl.setText(_fmt_ex_signed(net_val) if summary.sold_count > 0 else "0 Ex")
        net_color = "#6EE7A8" if net_val > 0 else ("#F48B8B" if net_val < 0 else "#F3CA63")
        self.kpi_net.value_lbl.setStyleSheet(f"background: transparent; color: {net_color};")
        craft_txt = f"Cost: {_fmt_ex_zero(summary.total_craft_cost_exalted)}"
        if summary.net_profit_divines_current != 0:
            sign = "+" if summary.net_profit_divines_current > 0 else "-"
            craft_txt = f"{sign}{format_divine(abs(summary.net_profit_divines_current))} · {craft_txt}"
        self.kpi_net.sub_lbl.setText(craft_txt)

        if summary.avg_sell_hours is not None:
            self.kpi_avg_time.value_lbl.setText(format_duration_short(summary.avg_sell_hours))
            self.kpi_avg_time.sub_lbl.setText(f"n={summary.sold_count}")
        else:
            self.kpi_avg_time.value_lbl.setText("—")
            self.kpi_avg_time.sub_lbl.setText("")

    def _render_categories(self, summary: ProfitLedgerSummary) -> None:
        self._clear_category_pills()
        top_cats = list(summary.by_category.items())[:6]
        if not top_cats:
            dash = QLabel("—")
            dash.setObjectName("MutedLabel")
            dash.setStyleSheet("background: transparent;")
            self._cat_pills_lay.addWidget(dash)
            return

        for idx, (cat_name, (cnt, total_ex)) in enumerate(top_cats):
            pill = QLabel(f"{cat_name} ({cnt}) · {_fmt_ex_zero(total_ex)}")
            pill.setObjectName("GoldPill" if idx == 0 else "BadgePill")
            self._cat_pills_lay.addWidget(pill)

    def _populate_table(self, events: list[_BaseSoldShopEvent]) -> None:
        from ..table_perf import batch_table_update

        self._populating = True
        self._last_cost_by_row.clear()
        try:
            with batch_table_update(self.table):
                self.table.setRowCount(len(events))
                self._fill_table_rows(events)
        finally:
            self._populating = False

    def _fill_table_rows(self, events: list[_BaseSoldShopEvent]) -> None:
        if True:
            for row, ev in enumerate(events):
                listed_ex = float(ev.listed_exalted or 0.0)
                raw_cost = getattr(ev, "craft_cost_exalted", None)
                cost_val = max(0.0, float(raw_cost)) if raw_cost is not None else 0.0
                self._last_cost_by_row[row] = cost_val
                item_cls = str(getattr(ev, "item_class", "") or "").strip() or "Other"
                net_val = listed_ex - cost_val

                it_title = QTableWidgetItem(ev.title or "—")
                it_title.setFlags(it_title.flags() & ~Qt.ItemFlag.ItemIsEditable)
                it_title.setData(Qt.ItemDataRole.UserRole, ev.listing_id)
                it_title.setData(Qt.ItemDataRole.UserRole + 1, listed_ex)
                self.table.setItem(row, _COL_ITEM, it_title)

                it_tab = QTableWidgetItem(ev.tab_name or "—")
                it_tab.setFlags(it_tab.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, _COL_TAB, it_tab)

                it_cat = QTableWidgetItem(item_cls)
                it_cat.setFlags(it_cat.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(row, _COL_CAT, it_cat)

                price_txt = f"{_fmt_ex_zero(listed_ex)}"
                if ev.listed_raw and "ex" not in ev.listed_raw.lower():
                    price_txt = f"{ev.listed_raw} ({price_txt})"
                it_price = QTableWidgetItem(price_txt)
                it_price.setFlags(it_price.flags() & ~Qt.ItemFlag.ItemIsEditable)
                it_price.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                it_price.setForeground(QColor("#F3CA63"))
                self.table.setItem(row, _COL_PRICE, it_price)

                cost_txt = f"{cost_val:g}" if raw_cost is not None else ""
                it_cost = QTableWidgetItem(cost_txt)
                it_cost.setFlags(it_cost.flags() | Qt.ItemFlag.ItemIsEditable)
                it_cost.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                it_cost.setForeground(QColor("#DCE4F5"))
                it_cost.setBackground(QColor("#1A2030"))
                it_cost.setToolTip(t("dash.ledger.col.craft_cost"))
                self.table.setItem(row, _COL_CRAFT_COST, it_cost)

                it_net = QTableWidgetItem(_fmt_ex_signed(net_val))
                it_net.setFlags(it_net.flags() & ~Qt.ItemFlag.ItemIsEditable)
                it_net.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                it_net.setForeground(QColor("#6EE7A8" if net_val > 0 else ("#F48B8B" if net_val < 0 else "#CBD5E1")))
                self.table.setItem(row, _COL_NET, it_net)

                dur_txt = ev.duration_text or format_duration_short(ev.duration_hours)
                it_dur = QTableWidgetItem(dur_txt)
                it_dur.setFlags(it_dur.flags() & ~Qt.ItemFlag.ItemIsEditable)
                it_dur.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if ev.speed_hint:
                    it_dur.setToolTip(ev.speed_hint)
                self.table.setItem(row, _COL_DUR, it_dur)

                it_date = QTableWidgetItem(_fmt_date_short(ev.sold_detected_at))
                it_date.setFlags(it_date.flags() & ~Qt.ItemFlag.ItemIsEditable)
                it_date.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                it_date.setForeground(QColor("#9DA7BE"))
                self.table.setItem(row, _COL_DATE, it_date)

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._populating or item.column() != _COL_CRAFT_COST:
            return
        row = item.row()
        title_item = self.table.item(row, _COL_ITEM)
        if title_item is None:
            return
        listing_id = str(title_item.data(Qt.ItemDataRole.UserRole) or "")
        listed_ex = float(title_item.data(Qt.ItemDataRole.UserRole + 1) or 0.0)
        parsed = _parse_cost_input(item.text())

        self._populating = True
        try:
            if parsed is None:
                prev = self._last_cost_by_row.get(row, 0.0)
                item.setText(f"{prev:g}" if prev > 0 else "")
                return
            self._last_cost_by_row[row] = parsed
            item.setText(f"{parsed:g}" if parsed > 0 else "")

            net_val = listed_ex - parsed
            net_item = self.table.item(row, _COL_NET)
            if net_item is not None:
                net_item.setText(_fmt_ex_signed(net_val))
                net_item.setForeground(
                    QColor("#6EE7A8" if net_val > 0 else ("#F48B8B" if net_val < 0 else "#CBD5E1"))
                )
        finally:
            self._populating = False

        if listing_id:
            self.craft_cost_changed.emit(listing_id, parsed)

    def _render_empty_or_data(self) -> None:
        has_rows = bool(self._events)
        self.table.setVisible(has_rows)
        self.empty_lbl.setVisible(not has_rows)
        self._render_kpis(self._summary)
        self._render_categories(self._summary)
        self._populate_table(self._events)

    def set_ledger(self, events: list[_BaseSoldShopEvent], summary: ProfitLedgerSummary) -> None:
        """Populate the profit ledger KPIs, category summary, and editable table."""
        self._events = list(events or [])
        self._summary = summary
        self._render_empty_or_data()

    def retranslate_ui(self) -> None:
        self.kpi_today.title_lbl.setText(t("dash.ledger.kpi.today"))
        self.kpi_week.title_lbl.setText(t("dash.ledger.kpi.week"))
        self.kpi_league.title_lbl.setText(t("dash.ledger.kpi.league"))
        self.kpi_net.title_lbl.setText(t("dash.ledger.kpi.net"))
        self.kpi_avg_time.title_lbl.setText(t("dash.ledger.kpi.avg_time"))
        self.cat_hdr_lbl.setText(t("dash.ledger.cat_hdr"))
        self.empty_lbl.setText(t("dash.ledger.empty"))
        self.table.setHorizontalHeaderLabels([t(k) for k in _COL_HEADER_KEYS])

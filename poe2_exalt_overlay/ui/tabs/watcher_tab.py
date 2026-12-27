"""Passive Trade2 live search watcher tab widget (rate-limit safe, click-only actions)."""

from __future__ import annotations

import uuid

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...i18n import t
from ...live_watcher import (
    MAX_POLL_INTERVAL_S,
    MIN_POLL_INTERVAL_S,
    WatchHit,
    WatchRule,
)
from ...stat_matcher import build_trade_site_url, to_live_trade_url
from ..theme import DarkSpinBox, format_exalted

_RCOL_NAME = 0
_RCOL_MAX_EX = 1
_RCOL_INT = 2
_RCOL_STATUS = 3
_RCOL_HITS = 4
_RCOL_ACT = 5

_HCOL_RULE = 0
_HCOL_ITEM = 1
_HCOL_PRICE = 2
_HCOL_SELLER = 3
_HCOL_ACT = 4


def _status_color(status: str, enabled: bool) -> str:
    low = (status or "").strip().lower()
    if low.startswith("paused_429") or low.startswith("paused_403"):
        return "#F48B8B"
    if low.startswith("error"):
        return "#F59E0B"
    if not enabled or low == "paused":
        return "#8E97AD"
    if low == "ok":
        return "#6EE7A8"
    return "#F3CA63"


def _make_sample_rule(interval_s: int, league: str = "Standard") -> WatchRule:
    return WatchRule(
        rule_id=f"sample-{uuid.uuid4().hex[:8]}",
        name="High-Life Ring (Sample)",
        league=league,
        query_payload={
            "query": {
                "status": {"option": "securable"},
                "filters": {
                    "type_filters": {
                        "filters": {
                            "category": {"option": "accessory.ring"},
                        }
                    }
                },
                "stats": [{"type": "and", "filters": []}],
            },
            "sort": {"price": "asc"},
        },
        max_price_ex=15.0,
        interval_s=max(MIN_POLL_INTERVAL_S, int(interval_s)),
        enabled=True,
        status="idle",
    )


class WatcherTabWidget(QWidget):
    """Mounted inside Dükkanım as the passive Live Search Watcher sub-tab."""

    rules_changed = Signal()
    open_trade_url_requested = Signal(str)
    hideout_requested = Signal(object)
    toggle_running_requested = Signal(bool)
    interval_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._running: bool = False
        self._rules: list[WatchRule] = []
        self._hits: list[WatchHit] = []
        self._league: str = "Standard"

        self._build_ui()
        self.retranslate_ui()
        self._sync_running_ui()
        self._render_rules()
        self._render_hits()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # Header controls card
        hdr_card = QFrame()
        hdr_card.setObjectName("SurfaceCard")
        hdr_lay = QHBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(12, 8, 12, 8)
        hdr_lay.setSpacing(8)

        self.hdr_lbl = QLabel()
        self.hdr_lbl.setStyleSheet(
            "background: transparent; color: #F3CA63; font-size: 12px; font-weight: 700;"
        )
        self.hdr_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.status_pill = QLabel("IDLE")
        self.status_pill.setObjectName("BadgePill")

        hdr_left = QHBoxLayout()
        hdr_left.setContentsMargins(0, 0, 0, 0)
        hdr_left.setSpacing(6)
        hdr_left.addWidget(self.hdr_lbl, 1)
        hdr_left.addWidget(self.status_pill)

        hdr_right = QHBoxLayout()
        hdr_right.setContentsMargins(0, 0, 0, 0)
        hdr_right.setSpacing(6)

        self.interval_lbl = QLabel()
        self.interval_lbl.setStyleSheet("background: transparent; color: #A6B0C6; font-size: 11px;")
        hdr_right.addWidget(self.interval_lbl)

        self.interval_spin = DarkSpinBox()
        self.interval_spin.setRange(MIN_POLL_INTERVAL_S, MAX_POLL_INTERVAL_S)
        self.interval_spin.setSingleStep(5)
        self.interval_spin.setValue(60)
        self.interval_spin.setSuffix("s")
        self.interval_spin.setFixedWidth(92)
        self.interval_spin.valueChanged.connect(self._on_interval_changed)
        hdr_right.addWidget(self.interval_spin)

        self.add_sample_btn = QPushButton()
        self.add_sample_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_sample_btn.clicked.connect(self._on_add_sample)
        hdr_right.addWidget(self.add_sample_btn)

        self.clear_hits_btn = QPushButton()
        self.clear_hits_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_hits_btn.clicked.connect(self._on_clear_hits)
        hdr_right.addWidget(self.clear_hits_btn)

        self.toggle_btn = QPushButton()
        self.toggle_btn.setObjectName("GoldButton")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.setMinimumWidth(84)
        self.toggle_btn.clicked.connect(self._on_toggle_running)
        hdr_right.addWidget(self.toggle_btn)

        self._hdr_box = hdr_lay
        self._hdr_box.addLayout(hdr_left, 1)
        self._hdr_box.addLayout(hdr_right)

        root.addWidget(hdr_card)

        # Rules + Hits vertical splitter
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        # Active rules card
        rules_card = QFrame()
        rules_card.setObjectName("SurfaceCard")
        rules_lay = QVBoxLayout(rules_card)
        rules_lay.setContentsMargins(10, 8, 10, 8)
        rules_lay.setSpacing(6)

        rules_top = QHBoxLayout()
        rules_top.setContentsMargins(0, 0, 0, 0)
        self.rules_hdr_lbl = QLabel()
        self.rules_hdr_lbl.setStyleSheet(
            "background: transparent; color: #E5EAF4; font-size: 11px; font-weight: 700;"
        )
        rules_top.addWidget(self.rules_hdr_lbl)
        rules_top.addStretch(1)
        self.rules_count_pill = QLabel("0")
        self.rules_count_pill.setObjectName("GoldPill")
        rules_top.addWidget(self.rules_count_pill)
        rules_lay.addLayout(rules_top)

        self.rules_table = QTableWidget(0, 6)
        self.rules_table.setAlternatingRowColors(True)
        self.rules_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.rules_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.rules_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.rules_table.setShowGrid(True)
        self.rules_table.verticalHeader().setVisible(False)
        self.rules_table.verticalHeader().setDefaultSectionSize(30)

        rhdr = self.rules_table.horizontalHeader()
        rhdr.setSectionResizeMode(_RCOL_NAME, QHeaderView.ResizeMode.Stretch)
        rhdr.setSectionResizeMode(_RCOL_MAX_EX, QHeaderView.ResizeMode.ResizeToContents)
        rhdr.setSectionResizeMode(_RCOL_INT, QHeaderView.ResizeMode.ResizeToContents)
        rhdr.setSectionResizeMode(_RCOL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
        rhdr.setSectionResizeMode(_RCOL_HITS, QHeaderView.ResizeMode.ResizeToContents)
        rhdr.setSectionResizeMode(_RCOL_ACT, QHeaderView.ResizeMode.Fixed)
        self.rules_table.setColumnWidth(_RCOL_ACT, 118)
        rhdr.setMinimumSectionSize(52)

        rules_lay.addWidget(self.rules_table, 1)
        splitter.addWidget(rules_card)

        # Live hit feed card
        hits_card = QFrame()
        hits_card.setObjectName("SurfaceCard")
        hits_lay = QVBoxLayout(hits_card)
        hits_lay.setContentsMargins(10, 8, 10, 8)
        hits_lay.setSpacing(6)

        hits_top = QHBoxLayout()
        hits_top.setContentsMargins(0, 0, 0, 0)
        self.hits_hdr_lbl = QLabel()
        self.hits_hdr_lbl.setStyleSheet(
            "background: transparent; color: #E5EAF4; font-size: 11px; font-weight: 700;"
        )
        hits_top.addWidget(self.hits_hdr_lbl)
        hits_top.addStretch(1)
        self.hits_count_pill = QLabel("0")
        self.hits_count_pill.setObjectName("BadgePill")
        hits_top.addWidget(self.hits_count_pill)
        hits_lay.addLayout(hits_top)

        self.hits_table = QTableWidget(0, 5)
        self.hits_table.setAlternatingRowColors(True)
        self.hits_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.hits_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.hits_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.hits_table.setShowGrid(True)
        self.hits_table.verticalHeader().setVisible(False)
        self.hits_table.verticalHeader().setDefaultSectionSize(30)

        hhdr = self.hits_table.horizontalHeader()
        hhdr.setSectionResizeMode(_HCOL_RULE, QHeaderView.ResizeMode.ResizeToContents)
        hhdr.setSectionResizeMode(_HCOL_ITEM, QHeaderView.ResizeMode.Stretch)
        hhdr.setSectionResizeMode(_HCOL_PRICE, QHeaderView.ResizeMode.ResizeToContents)
        hhdr.setSectionResizeMode(_HCOL_SELLER, QHeaderView.ResizeMode.ResizeToContents)
        hhdr.setSectionResizeMode(_HCOL_ACT, QHeaderView.ResizeMode.Fixed)
        self.hits_table.setColumnWidth(_HCOL_ACT, 186)
        hhdr.setMinimumSectionSize(56)

        hits_lay.addWidget(self.hits_table, 1)
        splitter.addWidget(hits_card)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        root.addWidget(splitter, 1)

    # --- Event handlers ---

    def _on_toggle_running(self) -> None:
        self._running = not self._running
        self._sync_running_ui()
        self.toggle_running_requested.emit(self._running)

    def _on_interval_changed(self, value: int) -> None:
        clamped = max(MIN_POLL_INTERVAL_S, min(MAX_POLL_INTERVAL_S, int(value)))
        self.interval_changed.emit(clamped)

    def _on_add_sample(self) -> None:
        rule = _make_sample_rule(self.interval_spin.value(), league=self._league)
        self._rules.append(rule)
        self._render_rules()
        self.rules_changed.emit()

    def _on_clear_hits(self) -> None:
        self._hits.clear()
        self._render_hits()
        self.rules_changed.emit()

    def _on_rule_toggle(self, rule_id: str) -> None:
        for rule in self._rules:
            if rule.rule_id == rule_id:
                rule.enabled = not rule.enabled
                if rule.enabled and rule.status.startswith("paused"):
                    rule.status = "idle"
                elif not rule.enabled and not rule.status.startswith("paused_4"):
                    rule.status = "paused"
                break
        self._render_rules()
        self.rules_changed.emit()

    def _on_rule_delete(self, rule_id: str) -> None:
        before = len(self._rules)
        self._rules = [r for r in self._rules if r.rule_id != rule_id]
        if len(self._rules) != before:
            self._render_rules()
            self.rules_changed.emit()

    def _fallback_trade_url_for_hit(self, hit: WatchHit) -> str:
        payload = None
        league = self._league
        for rule in self._rules:
            if rule.rule_id == hit.rule_id:
                payload = rule.query_payload or None
                league = rule.league or self._league
                break
        if not payload:
            payload = {"query": {}, "sort": {"price": "asc"}}
        return build_trade_site_url(league, payload)

    def _on_open_hit_trade(self, hit: WatchHit) -> None:
        url = (hit.listing.seller_url or "").strip()
        if not url:
            url = self._fallback_trade_url_for_hit(hit)
        self.open_trade_url_requested.emit(url)

    def _on_open_hit_live(self, hit: WatchHit) -> None:
        url = (hit.listing.seller_url or "").strip()
        if not url:
            url = self._fallback_trade_url_for_hit(hit)
        self.open_trade_url_requested.emit(to_live_trade_url(url))

    def _on_hideout_hit(self, hit: WatchHit) -> None:
        self.hideout_requested.emit(hit.listing)

    # --- UI rendering ---

    def _sync_running_ui(self) -> None:
        self.toggle_btn.setText(t("dash.watcher.pause" if self._running else "dash.watcher.start"))
        if self._running:
            self.status_pill.setText("● LIVE")
            self.status_pill.setStyleSheet(
                "background-color: #12281D; border: 1px solid #2E8B57;"
                " border-radius: 4px; padding: 2px 9px; color: #6EE7A8; font-size: 10px; font-weight: 700;"
            )
        else:
            self.status_pill.setText("● PAUSED")
            self.status_pill.setStyleSheet(
                "background-color: #1F2430; border: 1px solid #4A556E;"
                " border-radius: 4px; padding: 2px 9px; color: #9DA7BE; font-size: 10px; font-weight: 700;"
            )

    def _render_rules(self) -> None:
        self.rules_table.setRowCount(len(self._rules))
        self.rules_count_pill.setText(str(len(self._rules)))
        for row_idx, rule in enumerate(self._rules):
            name_item = QTableWidgetItem(rule.name)
            name_item.setToolTip(f"{rule.name} ({rule.league})")
            if not rule.enabled:
                name_item.setForeground(QBrush(QColor("#8E97AD")))
            self.rules_table.setItem(row_idx, _RCOL_NAME, name_item)

            max_txt = format_exalted(rule.max_price_ex) if rule.max_price_ex else "—"
            max_item = QTableWidgetItem(max_txt)
            max_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rules_table.setItem(row_idx, _RCOL_MAX_EX, max_item)

            int_item = QTableWidgetItem(f"{max(MIN_POLL_INTERVAL_S, int(rule.interval_s))}s")
            int_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rules_table.setItem(row_idx, _RCOL_INT, int_item)

            status_item = QTableWidgetItem(rule.status)
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            status_item.setForeground(QBrush(QColor(_status_color(rule.status, rule.enabled))))
            self.rules_table.setItem(row_idx, _RCOL_STATUS, status_item)

            hits_item = QTableWidgetItem(str(rule.hit_count))
            hits_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if rule.hit_count > 0:
                hits_item.setForeground(QBrush(QColor("#F3CA63")))
            self.rules_table.setItem(row_idx, _RCOL_HITS, hits_item)

            act_widget = QWidget()
            act_lay = QHBoxLayout(act_widget)
            act_lay.setContentsMargins(4, 2, 4, 2)
            act_lay.setSpacing(4)

            rid = rule.rule_id
            tog_btn = QPushButton("ON" if rule.enabled else "OFF")
            tog_btn.setFixedHeight(22)
            tog_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if rule.enabled:
                tog_btn.setStyleSheet(
                    "QPushButton { background: #12281D; border: 1px solid #2E8B57; border-radius: 4px; "
                    "color: #6EE7A8; font-size: 10px; font-weight: 700; padding: 0 8px; }"
                )
            else:
                tog_btn.setStyleSheet(
                    "QPushButton { background: #1E2433; border: 1px solid #3F4A63; border-radius: 4px; "
                    "color: #8E97AD; font-size: 10px; font-weight: 700; padding: 0 8px; }"
                )
            tog_btn.clicked.connect(lambda _checked=False, _rid=rid: self._on_rule_toggle(_rid))
            act_lay.addWidget(tog_btn)

            del_btn = QPushButton("✕")
            del_btn.setFixedSize(26, 22)
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.setStyleSheet(
                "QPushButton { background: #2A191D; border: 1px solid #6E3440; border-radius: 4px; "
                "color: #F48B8B; font-size: 11px; font-weight: 700; padding: 0px; min-width: 0px; }"
                "QPushButton:hover { border-color: #F46060; color: #FFFFFF; }"
            )
            del_btn.clicked.connect(lambda _checked=False, _rid=rid: self._on_rule_delete(_rid))
            act_lay.addWidget(del_btn)

            self.rules_table.setCellWidget(row_idx, _RCOL_ACT, act_widget)

    def _render_hits(self) -> None:
        self.hits_table.setRowCount(len(self._hits))
        self.hits_count_pill.setText(str(len(self._hits)))
        for row_idx, hit in enumerate(self._hits):
            listing = hit.listing
            rule_item = QTableWidgetItem(hit.rule_name)
            rule_item.setForeground(QBrush(QColor("#A6B0C6")))
            self.hits_table.setItem(row_idx, _HCOL_RULE, rule_item)

            title = listing.item_name or (listing.parsed_item.display_title if listing.parsed_item else "—")
            item_cell = QTableWidgetItem(title)
            item_cell.setForeground(QBrush(QColor("#F3CA63")))
            self.hits_table.setItem(row_idx, _HCOL_ITEM, item_cell)

            price_item = QTableWidgetItem(format_exalted(listing.exalted_value))
            price_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            price_item.setForeground(QBrush(QColor("#6EE7A8")))
            self.hits_table.setItem(row_idx, _HCOL_PRICE, price_item)

            seller_item = QTableWidgetItem(listing.seller or "—")
            seller_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.hits_table.setItem(row_idx, _HCOL_SELLER, seller_item)

            act_widget = QWidget()
            act_lay = QHBoxLayout(act_widget)
            act_lay.setContentsMargins(4, 2, 4, 2)
            act_lay.setSpacing(4)

            trade_btn = QPushButton("Trade ↗")
            trade_btn.setFixedHeight(22)
            trade_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            trade_btn.setStyleSheet(
                "QPushButton { background: #1E2433; border: 1px solid #4A556E; border-radius: 4px; "
                "color: #E5EAF4; font-size: 10px; font-weight: 600; padding: 0 7px; }"
                "QPushButton:hover { border-color: #C8A24A; color: #F3CA63; }"
            )
            trade_btn.clicked.connect(lambda _checked=False, _h=hit: self._on_open_hit_trade(_h))
            act_lay.addWidget(trade_btn)

            live_btn = QPushButton(t("dash.watcher.live_btn"))
            live_btn.setFixedHeight(22)
            live_btn.setFixedWidth(26)
            live_btn.setToolTip(t("dash.watcher.live_tip"))
            live_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            live_btn.setStyleSheet(
                "QPushButton { background: #1B2738; border: 1px solid #3E608E; border-radius: 4px; "
                "color: #7CC0FF; font-size: 10px; font-weight: 700; padding: 0; }"
                "QPushButton:hover { border-color: #7CC0FF; }"
            )
            live_btn.clicked.connect(lambda _checked=False, _h=hit: self._on_open_hit_live(_h))
            act_lay.addWidget(live_btn)

            ho_btn = QPushButton("Hideout")
            ho_btn.setFixedHeight(22)
            ho_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            ho_btn.setStyleSheet(
                "QPushButton { background: #2B2414; border: 1px solid #8A6D2D; border-radius: 4px; "
                "color: #F3CA63; font-size: 10px; font-weight: 600; padding: 0 7px; }"
                "QPushButton:hover { border-color: #F3CA63; }"
            )
            ho_btn.clicked.connect(lambda _checked=False, _h=hit: self._on_hideout_hit(_h))
            act_lay.addWidget(ho_btn)

            self.hits_table.setCellWidget(row_idx, _HCOL_ACT, act_widget)

    # --- Public API ---

    def set_rules(self, rules: list[WatchRule]) -> None:
        self._rules = list(rules or [])
        self._render_rules()

    def get_rules(self) -> list[WatchRule]:
        return list(self._rules)

    def set_hits(self, hits: list[WatchHit]) -> None:
        self._hits = list(hits or [])
        self._render_hits()

    def set_running(self, running: bool) -> None:
        self._running = bool(running)
        self._sync_running_ui()

    def set_interval(self, interval_s: int) -> None:
        clamped = max(MIN_POLL_INTERVAL_S, min(MAX_POLL_INTERVAL_S, int(interval_s)))
        self.interval_spin.blockSignals(True)
        self.interval_spin.setValue(clamped)
        self.interval_spin.blockSignals(False)

    def set_league(self, league: str) -> None:
        self._league = (league or "").strip() or "Standard"

    def retranslate_ui(self) -> None:
        self.hdr_lbl.setText(t("dash.watcher.hdr"))
        self.interval_lbl.setText(t("dash.watcher.interval"))
        self.add_sample_btn.setText(t("dash.watcher.add_sample"))
        self.clear_hits_btn.setText(t("dash.watcher.clear_hits"))
        self.rules_hdr_lbl.setText(t("dash.watcher.rules_hdr"))
        self.hits_hdr_lbl.setText(t("dash.watcher.hits_hdr"))
        self.rules_table.setHorizontalHeaderLabels(
            [
                t("dash.watcher.col.name"),
                t("dash.watcher.col.max_ex"),
                t("dash.watcher.col.int"),
                t("dash.watcher.col.status"),
                t("dash.watcher.col.hits"),
                t("dash.watcher.col.act"),
            ]
        )
        self.hits_table.setHorizontalHeaderLabels(
            [
                t("dash.watcher.hcol.rule"),
                t("dash.watcher.hcol.item"),
                t("dash.watcher.hcol.price"),
                t("dash.watcher.hcol.seller"),
                t("dash.watcher.hcol.act"),
            ]
        )
        self._sync_running_ui()

    def apply_responsive_width(self, width: int) -> None:
        if not hasattr(self, "_hdr_box"):
            return
        want = QBoxLayout.Direction.TopToBottom if width < 820 else QBoxLayout.Direction.LeftToRight
        if self._hdr_box.direction() != want:
            self._hdr_box.setDirection(want)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.apply_responsive_width(self.width())


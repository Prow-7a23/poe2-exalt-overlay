"""Uygulama içi gerçek zamanlı PoE 2 WebSocket Anlık Arama (Live Search) penceresi.

Tamamen pasiftir: otomatik satın alma, fısıltı veya ışınlanma yapmaz.
Yalnızca yeni gelen ilanları listeler ve kullanıcının tek tıkla 'Hideout' veya
'Trade ↗' butonuna basmasına olanak tanır.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from urllib.parse import quote

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QCloseEvent, QColor
from PySide6.QtNetwork import QAbstractSocket, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..i18n import t
from ..models import TradeListing
from .theme import DARK_QSS, format_exalted

_COL_TIME = 0
_COL_ITEM = 1
_COL_PRICE = 2
_COL_SELLER = 3
_COL_ACT = 4
_MAX_FEED_ROWS = 100


def build_live_ws_url(league: str, query_id: str) -> str:
    """PoE 2 1.0 resmi WebSocket Anlık Arama adresini üretir."""
    return f"wss://pathofexile2.com/api/trade/live/poe2/{quote(league.strip(), safe='')}/{quote(query_id.strip(), safe='')}"


class LiveSearchWindow(QDialog):
    """Non-modal, 'Üstte Tut' destekli uygulama içi WebSocket Anlık Arama penceresi."""

    new_ids_received = Signal(str, str, list)  # league, query_id, item_ids
    hideout_requested = Signal(object)  # TradeListing
    open_url_requested = Signal(str)
    open_settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("LiveSearchWindow")
        self.setStyleSheet(DARK_QSS)
        self.setModal(False)
        self.setMinimumSize(680, 380)
        self.resize(840, 480)

        self._league: str = ""
        self._query_id: str = ""
        self._live_url: str = ""
        self._query_payload: dict[str, Any] | None = None
        self._poesessid: str = ""
        self._connected: bool = False
        self._auth_ok: bool = False
        self._listings: list[TradeListing] = []
        self._row_by_id: dict[str, int] = {}
        self._sold_ids: set[str] = set()
        self._sound_enabled: bool = True

        self._ws = QWebSocket(parent=self)
        self._ws.connected.connect(self._on_ws_connected)
        self._ws.disconnected.connect(self._on_ws_disconnected)
        self._ws.textMessageReceived.connect(self._on_ws_message)
        self._ws.errorOccurred.connect(self._on_ws_error)

        self._build_ui()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Header card
        hdr = QFrame()
        hdr.setObjectName("SurfaceCard")
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(12, 8, 12, 8)
        hdr_lay.setSpacing(8)

        self.title_lbl = QLabel()
        self.title_lbl.setStyleSheet("color:#F0CF7F;font-size:13px;font-weight:700;background:transparent;")
        hdr_lay.addWidget(self.title_lbl)

        self.status_pill = QLabel()
        self.status_pill.setObjectName("BadgePill")
        hdr_lay.addWidget(self.status_pill)

        hdr_lay.addStretch(1)

        self.pin_btn = QPushButton()
        self.pin_btn.setCheckable(True)
        self.pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pin_btn.toggled.connect(self._on_pin_toggled)
        hdr_lay.addWidget(self.pin_btn)

        self.sound_btn = QPushButton()
        self.sound_btn.setCheckable(True)
        self.sound_btn.setChecked(True)
        self.sound_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sound_btn.toggled.connect(self._on_sound_toggled)
        hdr_lay.addWidget(self.sound_btn)

        self.clear_btn = QPushButton()
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_feed)
        hdr_lay.addWidget(self.clear_btn)

        self.browser_btn = QPushButton()
        self.browser_btn.setObjectName("GoldOutlineBtn")
        self.browser_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browser_btn.clicked.connect(self._on_open_browser)
        hdr_lay.addWidget(self.browser_btn)

        self.toggle_btn = QPushButton()
        self.toggle_btn.setObjectName("GoldButton")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.clicked.connect(self._on_toggle_clicked)
        hdr_lay.addWidget(self.toggle_btn)

        root.addWidget(hdr)

        # Info / error banner
        self.banner_frame = QFrame()
        self.banner_frame.setObjectName("WarningBanner")
        b_lay = QHBoxLayout(self.banner_frame)
        b_lay.setContentsMargins(10, 6, 10, 6)
        b_lay.setSpacing(8)
        self.banner_lbl = QLabel("")
        self.banner_lbl.setWordWrap(True)
        self.banner_lbl.setStyleSheet("color:#F3CA63;font-size:11px;background:transparent;")
        b_lay.addWidget(self.banner_lbl, 1)

        self.settings_btn = QPushButton()
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self.open_settings_requested.emit)
        self.settings_btn.hide()
        b_lay.addWidget(self.settings_btn)
        self.banner_frame.hide()
        root.addWidget(self.banner_frame)

        # Feed table
        self.feed_table = QTableWidget(0, 5)
        self.feed_table.setAlternatingRowColors(True)
        self.feed_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.feed_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.feed_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.feed_table.setShowGrid(True)
        self.feed_table.verticalHeader().setVisible(False)
        self.feed_table.verticalHeader().setDefaultSectionSize(32)

        hh = self.feed_table.horizontalHeader()
        hh.setMinimumSectionSize(52)
        hh.setSectionResizeMode(_COL_TIME, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(_COL_ITEM, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(_COL_PRICE, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(_COL_SELLER, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(_COL_ACT, QHeaderView.ResizeMode.Fixed)
        self.feed_table.setColumnWidth(_COL_ACT, 152)
        root.addWidget(self.feed_table, 1)

        # Footer feedback bar
        ftr = QHBoxLayout()
        ftr.setSpacing(8)
        self.count_lbl = QLabel()
        self.count_lbl.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
        ftr.addWidget(self.count_lbl)
        ftr.addStretch(1)
        self.action_lbl = QLabel("")
        self.action_lbl.setStyleSheet("color:#CFD6E6;font-size:11px;font-weight:600;background:transparent;")
        ftr.addWidget(self.action_lbl)
        root.addLayout(ftr)

    # --- Public API ---

    @property
    def active_query_id(self) -> str:
        return self._query_id

    @property
    def active_league(self) -> str:
        return self._league

    @property
    def active_query_payload(self) -> dict[str, Any] | None:
        return self._query_payload

    def start_session(
        self,
        league: str,
        query_id: str,
        live_url: str,
        poesessid: str,
        *,
        label: str = "",
        query_payload: dict[str, Any] | None = None,
    ) -> None:
        """Verilen query_id için WebSocket Anlık Arama oturumunu başlatır."""
        self.stop_session()
        self._league = league.strip()
        self._query_id = query_id.strip()
        self._live_url = live_url.strip()
        self._query_payload = query_payload
        self._poesessid = (poesessid or "").strip()
        self._auth_ok = False
        self.clear_feed()
        self.action_lbl.setText("")

        base_title = t("live.title")
        if label:
            self.setWindowTitle(f"{base_title} — {label}")
            self.title_lbl.setText(f"{base_title} · {label}")
        else:
            self.setWindowTitle(f"{base_title} — {self._league}")
            self.title_lbl.setText(base_title)

        if not self._poesessid:
            self._set_status(t("live.status.no_sess"), "#F3CA63")
            self._show_banner(t("live.err.no_sess"), kind="warning", show_settings=True)
            self._sync_toggle_btn()
            return

        if not self._query_id or not self._league:
            self._set_status(t("live.status.stopped"), "#8E97AD")
            self._show_banner(t("live.err.no_query"), kind="warning", show_settings=False)
            self._sync_toggle_btn()
            return

        self._hide_banner()
        self._open_socket()

    def stop_session(self) -> None:
        self._connected = False
        self._auth_ok = False
        try:
            if self._ws.state() != QAbstractSocket.SocketState.UnconnectedState:
                self._ws.close()
        except Exception:
            pass
        self._set_status(t("live.status.stopped"), "#8E97AD")
        self._sync_toggle_btn()

    def add_listings(self, listings: list[TradeListing]) -> None:
        """Arka plandan gelen yeni ilanları tablonun en üstüne ekler."""
        added = 0
        for lst in reversed(listings):
            lid = lst.listing_id
            if lid and lid in self._row_by_id:
                continue
            self._listings.insert(0, lst)
            if len(self._listings) > _MAX_FEED_ROWS:
                self._listings.pop()
            added += 1
        if added > 0:
            self._render_feed()
            if self._sound_enabled:
                try:
                    QApplication.beep()
                except Exception:
                    pass

    def mark_gone(self, gone_ids: list[str]) -> None:
        changed = False
        for gid in gone_ids:
            g = str(gid).strip()
            if g and g not in self._sold_ids:
                self._sold_ids.add(g)
                changed = True
        if changed:
            self._render_feed()

    def clear_feed(self) -> None:
        self._listings.clear()
        self._row_by_id.clear()
        self._sold_ids.clear()
        self._render_feed()

    def show_action_feedback(self, message: str, kind: str = "info") -> None:
        colors = {"success": "#6EE7A8", "warning": "#F3CA63", "error": "#F48B8B"}
        col = colors.get(kind, "#CFD6E6")
        self.action_lbl.setStyleSheet(f"color:{col};font-size:11px;font-weight:600;background:transparent;")
        self.action_lbl.setText(message)

    def show_error_banner(self, message: str, *, show_settings: bool = False) -> None:
        self._show_banner(message, kind="error", show_settings=show_settings)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(t("live.title"))
        self.title_lbl.setText(t("live.title"))
        self.pin_btn.setText(t("live.btn.pin"))
        self.sound_btn.setText(t("live.btn.sound"))
        self.clear_btn.setText(t("live.btn.clear"))
        self.browser_btn.setText(t("live.btn.browser"))
        self.settings_btn.setText(t("live.btn.settings"))
        self.feed_table.setHorizontalHeaderLabels(
            [
                t("live.col.time"),
                t("live.col.item"),
                t("live.col.price"),
                t("live.col.seller"),
                t("live.col.act"),
            ]
        )
        self._sync_toggle_btn()
        self._update_count_lbl()

    # --- Internal WebSocket slots ---

    def _open_socket(self) -> None:
        url = build_live_ws_url(self._league, self._query_id)
        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"Origin", b"https://pathofexile2.com")
        req.setRawHeader(b"User-Agent", f"poe2-exalt-overlay/{__version__}".encode("ascii", "ignore"))
        if self._poesessid:
            req.setRawHeader(b"Cookie", f"POESESSID={self._poesessid}".encode("utf-8", "ignore"))
        self._set_status(t("live.status.connecting"), "#F3CA63")
        self._ws.open(req)
        self._sync_toggle_btn()

    def _on_ws_connected(self) -> None:
        self._connected = True
        self._set_status(t("live.status.live"), "#6EE7A8")
        self._hide_banner()
        self._sync_toggle_btn()

    def _on_ws_disconnected(self) -> None:
        was_live = self._connected
        self._connected = False
        self._auth_ok = False
        if was_live:
            self._set_status(t("live.status.stopped"), "#8E97AD")
        self._sync_toggle_btn()

    def _on_ws_error(self, _err: Any) -> None:
        err_txt = str(self._ws.errorString() or "")
        low = err_txt.lower()
        self._connected = False
        self._auth_ok = False
        if "www-authenticate" in low or "401" in low or "unauthorized" in low:
            self._set_status("HTTP 401", "#F48B8B")
            self._show_banner(t("live.err.http_401"), kind="error", show_settings=True)
        elif "403" in low or "forbidden" in low:
            self._set_status("HTTP 403", "#F48B8B")
            self._show_banner(t("live.err.http_403"), kind="error", show_settings=False)
        else:
            self._set_status(t("live.status.error"), "#F48B8B")
            self._show_banner(t("live.err.generic", err=err_txt or "Connection closed"), kind="error", show_settings=False)
        self._sync_toggle_btn()

    def _on_ws_message(self, raw_msg: str) -> None:
        try:
            data = json.loads(raw_msg)
        except Exception:
            return
        if not isinstance(data, dict):
            return
        if data.get("auth") is True:
            self._auth_ok = True
            self._set_status(t("live.status.live"), "#6EE7A8")
            self._hide_banner()
        new_ids = data.get("new")
        if isinstance(new_ids, list) and new_ids:
            clean = [str(x).strip() for x in new_ids if str(x).strip()][:10]
            if clean:
                self.new_ids_received.emit(self._league, self._query_id, clean)
        gone_ids = data.get("gone")
        if isinstance(gone_ids, list) and gone_ids:
            self.mark_gone([str(x) for x in gone_ids])

    # --- UI helpers ---

    def _render_feed(self) -> None:
        self._row_by_id.clear()
        for r in range(self.feed_table.rowCount()):
            old_w = self.feed_table.cellWidget(r, _COL_ACT)
            if old_w is not None:
                self.feed_table.removeCellWidget(r, _COL_ACT)
                old_w.hide()
                old_w.setParent(None)
                old_w.deleteLater()
        self.feed_table.setRowCount(0)
        self.feed_table.setRowCount(len(self._listings))
        now_fallback = datetime.now().strftime("%H:%M:%S")
        for row_idx, lst in enumerate(self._listings):
            is_sold = bool(lst.listing_id and lst.listing_id in self._sold_ids)
            if lst.listing_id:
                self._row_by_id[lst.listing_id] = row_idx

            ts_txt = lst.age_text or now_fallback
            ts_item = QTableWidgetItem(ts_txt)
            ts_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            ts_item.setForeground(QBrush(QColor("#6E778B" if is_sold else "#A6B0C6")))
            self.feed_table.setItem(row_idx, _COL_TIME, ts_item)

            title = lst.item_name or (lst.parsed_item.display_title if lst.parsed_item else "—")
            if is_sold:
                title = f"[{t('live.sold_tag')}] {title}"
            item_cell = QTableWidgetItem(title)
            item_cell.setForeground(QBrush(QColor("#6E778B" if is_sold else "#F0CF7F")))
            if lst.parsed_item is not None and lst.parsed_item.mods:
                tip_lines = [title]
                if lst.item_level:
                    tip_lines.append(f"iLvl {lst.item_level}")
                if lst.gold_fee is not None:
                    tip_lines.append(f"Fee: {lst.gold_fee} Gold")
                tip_lines.extend(m.clean_text for m in lst.parsed_item.mods[:12] if m.clean_text)
                item_cell.setToolTip("\n".join(tip_lines))
            self.feed_table.setItem(row_idx, _COL_ITEM, item_cell)

            price_txt = f"{lst.original_amount:g} {lst.original_currency}" if lst.original_amount else format_exalted(lst.exalted_value)
            if lst.exalted_value > 0 and lst.original_currency != "exalted":
                price_txt = f"{price_txt} ({format_exalted(lst.exalted_value)})"
            price_item = QTableWidgetItem(price_txt)
            price_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            price_item.setForeground(QBrush(QColor("#6E778B" if is_sold else "#6EE7A8")))
            self.feed_table.setItem(row_idx, _COL_PRICE, price_item)

            seller_item = QTableWidgetItem(lst.seller or "—")
            seller_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            seller_item.setForeground(QBrush(QColor("#6E778B" if is_sold else "#CFD6E6")))
            self.feed_table.setItem(row_idx, _COL_SELLER, seller_item)

            act_w = QWidget(self.feed_table.viewport())
            act_lay = QHBoxLayout(act_w)
            act_lay.setContentsMargins(4, 2, 4, 2)
            act_lay.setSpacing(4)

            ho_btn = QPushButton("Hideout")
            ho_btn.setFixedHeight(22)
            ho_btn.setEnabled(not is_sold)
            ho_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            ho_btn.setStyleSheet(
                "QPushButton { background: #2B2414; border: 1px solid #8A6D2D; border-radius: 4px; "
                "color: #F3CA63; font-size: 10px; font-weight: 700; padding: 0 8px; }"
                "QPushButton:hover { border-color: #F3CA63; }"
                "QPushButton:disabled { color: #5C657A; border-color: #343C4F; }"
            )
            ho_btn.clicked.connect(lambda _c=False, _lst=lst: self.hideout_requested.emit(_lst))
            act_lay.addWidget(ho_btn)

            tr_btn = QPushButton("Trade ↗")
            tr_btn.setFixedHeight(22)
            tr_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tr_btn.setStyleSheet(
                "QPushButton { background: #1E2433; border: 1px solid #4A556E; border-radius: 4px; "
                "color: #E5EAF4; font-size: 10px; font-weight: 600; padding: 0 7px; }"
                "QPushButton:hover { border-color: #C8A24A; color: #F3CA63; }"
            )
            tr_btn.clicked.connect(
                lambda _c=False, _u=(lst.seller_url or self._live_url): self.open_url_requested.emit(_u)
            )
            act_lay.addWidget(tr_btn)

            self.feed_table.setCellWidget(row_idx, _COL_ACT, act_w)
        self._update_count_lbl()

    def _update_count_lbl(self) -> None:
        self.count_lbl.setText(t("live.count", count=len(self._listings)))

    def _set_status(self, text: str, color: str) -> None:
        self.status_pill.setText(text)
        self.status_pill.setStyleSheet(
            f"background:#161B28;border:1px solid {color};border-radius:10px;"
            f"color:{color};font-size:10px;font-weight:700;padding:2px 8px;"
        )

    def _show_banner(self, text: str, *, kind: str = "warning", show_settings: bool = False) -> None:
        is_err = kind == "error"
        self.banner_frame.setObjectName("ErrorBanner" if is_err else "WarningBanner")
        self.banner_lbl.setStyleSheet(
            f"color:{'#F48B8B' if is_err else '#F3CA63'};font-size:11px;background:transparent;"
        )
        self.banner_lbl.setText(text)
        self.settings_btn.setVisible(show_settings)
        self.banner_frame.style().unpolish(self.banner_frame)
        self.banner_frame.style().polish(self.banner_frame)
        self.banner_frame.show()

    def _hide_banner(self) -> None:
        self.banner_frame.hide()

    def _sync_toggle_btn(self) -> None:
        active = self._connected or self._ws.state() == QAbstractSocket.SocketState.ConnectingState
        self.toggle_btn.setText(t("live.btn.stop") if active else t("live.btn.start"))

    def _on_toggle_clicked(self) -> None:
        active = self._connected or self._ws.state() == QAbstractSocket.SocketState.ConnectingState
        if active:
            self.stop_session()
            return
        if not self._poesessid:
            self._set_status(t("live.status.no_sess"), "#F3CA63")
            self._show_banner(t("live.err.no_sess"), kind="warning", show_settings=True)
            return
        if self._query_id and self._league:
            self._hide_banner()
            self._open_socket()

    def _on_pin_toggled(self, checked: bool) -> None:
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        if was_visible:
            self.show()

    def _on_sound_toggled(self, checked: bool) -> None:
        self._sound_enabled = bool(checked)

    def _on_open_browser(self) -> None:
        if self._live_url:
            self.open_url_requested.emit(self._live_url)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.stop_session()
        super().closeEvent(event)

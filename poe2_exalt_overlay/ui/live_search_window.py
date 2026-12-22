"""Uygulama içi gerçek zamanlı PoE 2 WebSocket Anlık Arama (Live Search) ve Filtre Stüdyosu penceresi.

Tamamen pasiftir: otomatik satın alma, fısıltı veya ışınlanma yapmaz.
Yalnızca yeni gelen ilanları filtreleyerek listeler ve kullanıcının tek tıkla
'Hideout' veya 'Trade ↗' butonuna basmasına olanak tanır.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import quote

from PySide6.QtCore import QStringListModel, Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QCloseEvent, QColor
from PySide6.QtNetwork import QAbstractSocket, QNetworkRequest
from PySide6.QtWebSockets import QWebSocket
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..i18n import t
from ..models import CurrencyRates, TradeListing
from ..stat_matcher import CATEGORIES
from .theme import DARK_QSS, format_exalted

_COL_TIME = 0
_COL_ITEM = 1
_COL_PRICE = 2
_COL_SELLER = 3
_COL_ACT = 4
_MAX_FEED_ROWS = 100

_LIVE_CATEGORY_ITEMS: tuple[tuple[str, str], ...] = (
    ("", "ALL"),
    ("All Weapons", "All Weapons"),
    ("Two Hand Swords", "Two Hand Swords"),
    ("One Hand Swords", "One Hand Swords"),
    ("Two Hand Axes", "Two Hand Axes"),
    ("One Hand Axes", "One Hand Axes"),
    ("Two Hand Maces", "Two Hand Maces"),
    ("One Hand Maces", "One Hand Maces"),
    ("Bows", "Bows"),
    ("Crossbows", "Crossbows"),
    ("Quarterstaves", "Quarterstaves"),
    ("Staves", "Staves"),
    ("Wands", "Wands"),
    ("Sceptres", "Sceptres"),
    ("Spears", "Spears"),
    ("Daggers", "Daggers"),
    ("Claws", "Claws"),
    ("Flails", "Flails"),
    ("All Armour", "All Armour"),
    ("Helmets", "Helmets"),
    ("Body Armours", "Body Armours"),
    ("Gloves", "Gloves"),
    ("Boots", "Boots"),
    ("Shields", "Shields"),
    ("Foci", "Foci"),
    ("Quivers", "Quivers"),
    ("Rings", "Rings"),
    ("Amulets", "Amulets"),
    ("Belts", "Belts"),
    ("Jewels", "Jewels"),
    ("Flasks", "Flasks"),
    ("Charms", "Charms"),
    ("Waystones", "Waystones"),
    ("Precursor Tablets", "Precursor Tablets"),
)

_TRADE_CATEGORY_TO_CLASS: dict[str, str] = {
    v: k for k, v in CATEGORIES.items()
}


@dataclass
class LiveStatFilterSpec:
    stat_id: str
    min_val: float | None = None
    max_val: float | None = None
    display: str = ""


@dataclass
class LiveSearchFilterSpec:
    query_text: str = ""
    item_class: str = ""
    rarity: str = "any"
    max_price: float = 0.0
    price_currency: str = "exalted"  # exalted | chaos | divine
    instant_only: bool = False
    hide_above_cap: bool = False
    min_ilvl: int = 0
    max_req_level: int = 0
    min_dps: float = 0.0
    stats: list[LiveStatFilterSpec] = field(default_factory=list)


def build_live_ws_url(league: str, query_id: str) -> str:
    """PoE 2 1.0 resmi WebSocket Anlık Arama adresini üretir."""
    return f"wss://pathofexile2.com/api/trade/live/poe2/{quote(league.strip(), safe='')}/{quote(query_id.strip(), safe='')}"


def _convert_price_to_exalted(amount: float, currency: str, rates: CurrencyRates | None) -> float:
    if amount <= 0:
        return 0.0
    cur = (currency or "exalted").strip().lower()
    if cur in ("exalted", "exalt", "exa"):
        return amount
    if rates is None:
        return amount
    mult = rates.currency_to_exalted.get(cur, 0.0)
    if mult <= 0 and cur in ("divine", "div"):
        mult = rates.exalted_per_divine
    if mult <= 0 and cur == "chaos":
        mult = rates.exalted_per_chaos
    return amount * mult if mult > 0 else amount


def build_live_search_payload(
    spec: LiveSearchFilterSpec,
    matcher: Any | None = None,
) -> dict[str, Any]:
    """Canlı arama filtrelerinden resmi PoE 2 Trade2 JSON sorgusunu üretir."""
    status_opt = "securable" if spec.instant_only else "available"
    q_obj: dict[str, Any] = {
        "status": {"option": status_opt},
        "stats": [{"type": "and", "filters": []}],
    }
    filters: dict[str, Any] = {}
    type_filters: dict[str, Any] = {}
    req_filters: dict[str, Any] = {}
    misc_filters: dict[str, Any] = {}
    equip_filters: dict[str, Any] = {}
    trade_filters: dict[str, Any] = {}

    raw_name = (spec.query_text or "").strip()
    if raw_name:
        if matcher is not None and hasattr(matcher, "build_market_trade_query"):
            base_q = matcher.build_market_trade_query(raw_name, None, instant_only=spec.instant_only)
            inner = base_q.get("query") or {}
            for k in ("name", "type", "term"):
                if inner.get(k):
                    q_obj[k] = inner[k]
            tf_inner = ((inner.get("filters") or {}).get("type_filters") or {}).get("filters") or {}
            if "rarity" in tf_inner:
                type_filters["rarity"] = dict(tf_inner["rarity"])
        else:
            q_obj["term"] = raw_name

    # Kullanıcı açıkça bir kategori seçtiyse uygula
    cls = (spec.item_class or "").strip()
    if cls and cls != "ALL":
        cat_opt = CATEGORIES.get(cls)
        if cat_opt:
            type_filters["category"] = {"option": cat_opt}

    # Nadirlik override'ı (any değilse kullanıcının seçimi geçerli)
    rarity = (spec.rarity or "any").strip().lower()
    if rarity and rarity != "any":
        type_filters["rarity"] = {"option": rarity}

    # Maksimum fiyat filtresi (exalted / chaos / divine)
    if spec.max_price and spec.max_price > 0:
        cur = (spec.price_currency or "exalted").strip().lower()
        if cur not in ("exalted", "chaos", "divine"):
            cur = "exalted"
        trade_filters["price"] = {"max": float(spec.max_price), "option": cur}

    if spec.min_ilvl and spec.min_ilvl > 0:
        misc_filters["ilvl"] = {"min": int(spec.min_ilvl)}
    if spec.max_req_level and spec.max_req_level > 0:
        req_filters["lvl"] = {"max": int(spec.max_req_level)}
    if spec.min_dps and spec.min_dps > 0:
        equip_filters["dps"] = {"min": float(spec.min_dps)}

    if type_filters:
        filters["type_filters"] = {"filters": type_filters}
    if req_filters:
        filters["req_filters"] = {"filters": req_filters}
    if misc_filters:
        filters["misc_filters"] = {"filters": misc_filters}
    if equip_filters:
        filters["equipment_filters"] = {"filters": equip_filters}
    if trade_filters:
        filters["trade_filters"] = {"filters": trade_filters}
    if filters:
        q_obj["filters"] = filters

    stat_filters: list[dict[str, Any]] = []
    for st in spec.stats:
        sid = (st.stat_id or "").strip()
        if not sid:
            continue
        val_obj: dict[str, float] = {}
        if st.min_val is not None:
            val_obj["min"] = float(st.min_val)
        if st.max_val is not None:
            val_obj["max"] = float(st.max_val)
        entry: dict[str, Any] = {"id": sid}
        if val_obj:
            entry["value"] = val_obj
        stat_filters.append(entry)

    q_obj["stats"] = [{"type": "and", "filters": stat_filters}]
    return {"query": q_obj, "sort": {"price": "asc"}}


def _parse_optional_float(text: str) -> float | None:
    s = (text or "").strip().replace(",", ".")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


class _LiveStatFilterRow(QWidget):
    """Tek bir aranabilir TR/EN/ZH stat + Min/Maks aralık satırı."""

    removed = Signal(object)

    def __init__(
        self,
        entries: list[dict[str, Any]],
        *,
        stat_id: str = "",
        min_val: float | None = None,
        max_val: float | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._entries = entries
        self._display_to_sid: dict[str, str] = {}
        self._sid_to_display: dict[str, str] = {}
        self._search_texts: list[str] = []

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 1, 0, 1)
        lay.setSpacing(6)

        self.stat_edit = QLineEdit()
        self.stat_edit.setPlaceholderText(t("live.flt.stat_ph"))
        self.stat_edit.setFixedHeight(25)
        self._completer_model = QStringListModel(self)
        self._completer = QCompleter(self._completer_model, self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._completer.setMaxVisibleItems(12)
        self.stat_edit.setCompleter(self._completer)
        self._completer.activated.connect(self._on_completer_pick)
        self.stat_edit.textEdited.connect(self._update_suggestions)
        lay.addWidget(self.stat_edit, 1)

        self.min_edit = QLineEdit("" if min_val is None else f"{min_val:g}")
        self.min_edit.setPlaceholderText(t("live.flt.min_ph"))
        self.min_edit.setFixedSize(64, 25)
        self.min_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.min_edit)

        self.max_edit = QLineEdit("" if max_val is None else f"{max_val:g}")
        self.max_edit.setPlaceholderText(t("live.flt.max_ph"))
        self.max_edit.setFixedSize(64, 25)
        self.max_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.max_edit)

        self.rm_btn = QPushButton("×")
        self.rm_btn.setFixedSize(28, 26)
        self.rm_btn.setStyleSheet(
            "QPushButton { padding: 0px; font-size: 14px; font-weight: 700; color: #F48B8B; "
            "background: #231920; border: 1px solid #59333A; border-radius: 4px; }"
            "QPushButton:hover { border-color: #F46060; color: #FFD0D0; }"
        )
        self.rm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rm_btn.clicked.connect(lambda: self.removed.emit(self))
        lay.addWidget(self.rm_btn)

        self._selected_sid = ""
        self.set_entries(entries)
        if stat_id:
            self._selected_sid = stat_id
            disp = self._sid_to_display.get(stat_id, stat_id)
            self.stat_edit.setText(disp)

    def set_entries(self, entries: list[dict[str, Any]]) -> None:
        self._entries = entries
        self._display_to_sid.clear()
        self._sid_to_display.clear()
        for e in entries:
            disp = str(e.get("display") or e.get("ref") or "")
            sid = str(e.get("stat_id") or "")
            if disp and sid:
                self._display_to_sid[disp] = sid
                self._sid_to_display.setdefault(sid, disp)
        self._completer_model.setStringList(list(self._display_to_sid.keys())[:120])

    def _update_suggestions(self, typed: str) -> None:
        q = (typed or "").strip().lower()
        if not q:
            self._completer_model.setStringList(list(self._display_to_sid.keys())[:80])
            return
        toks = [tok for tok in q.split() if tok]
        hits: list[str] = []
        for e in self._entries:
            hay = str(e.get("search_text") or e.get("display") or "").lower()
            if all(tok in hay for tok in toks):
                disp = str(e.get("display") or e.get("ref") or "")
                if disp:
                    hits.append(disp)
                if len(hits) >= 40:
                    break
        self._completer_model.setStringList(hits)
        if hits:
            self._completer.complete()

    def _on_completer_pick(self, text: str) -> None:
        self._selected_sid = self._display_to_sid.get(text, "")

    def to_spec(self) -> LiveStatFilterSpec | None:
        txt = self.stat_edit.text().strip()
        sid = self._display_to_sid.get(txt) or self._selected_sid
        if not sid and txt.startswith(("explicit.", "implicit.", "pseudo.", "enchant.", "crafted.", "fractured.", "skill.")):
            sid = txt
        if not sid and txt:
            q = txt.lower()
            for e in self._entries:
                if q in str(e.get("search_text") or "").lower():
                    sid = str(e.get("stat_id") or "")
                    break
        if not sid:
            return None
        return LiveStatFilterSpec(
            stat_id=sid,
            min_val=_parse_optional_float(self.min_edit.text()),
            max_val=_parse_optional_float(self.max_edit.text()),
            display=txt,
        )

    def retranslate(self) -> None:
        self.stat_edit.setPlaceholderText(t("live.flt.stat_ph"))
        self.min_edit.setPlaceholderText(t("live.flt.min_ph"))
        self.max_edit.setPlaceholderText(t("live.flt.max_ph"))


class LiveSearchWindow(QDialog):
    """Non-modal, 'Üstte Tut' ve Filtre Stüdyosu destekli uygulama içi WebSocket Anlık Arama penceresi."""

    new_ids_received = Signal(str, str, list)  # league, query_id, item_ids
    search_requested = Signal(object)  # Trade2 query payload dict
    hideout_requested = Signal(object)  # TradeListing
    open_url_requested = Signal(str)
    open_settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("LiveSearchWindow")
        self.setStyleSheet(DARK_QSS)
        self.setModal(False)
        self.setMinimumSize(760, 460)
        self.resize(920, 580)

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
        self._matcher: Any = None
        self._rates: CurrencyRates | None = None
        self._stat_rows: list[_LiveStatFilterRow] = []
        self._cap_exalted: float = 0.0
        self._hide_above_cap: bool = False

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

        self.filter_toggle_btn = QPushButton()
        self.filter_toggle_btn.setCheckable(True)
        self.filter_toggle_btn.setChecked(True)
        self.filter_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.filter_toggle_btn.toggled.connect(self._on_filter_toggle)
        hdr_lay.addWidget(self.filter_toggle_btn)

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

        # Collapsible Filter Studio card
        self.filter_card = QFrame()
        self.filter_card.setObjectName("SurfaceCard")
        fc_lay = QVBoxLayout(self.filter_card)
        fc_lay.setContentsMargins(10, 8, 10, 8)
        fc_lay.setSpacing(6)

        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.flt_name_edit = QLineEdit()
        self.flt_name_edit.setFixedHeight(26)
        self.flt_name_edit.returnPressed.connect(self._on_apply_filters_clicked)
        row1.addWidget(self.flt_name_edit, 2)

        self.flt_cat_combo = QComboBox()
        self.flt_cat_combo.setFixedHeight(26)
        self.flt_cat_combo.setMinimumWidth(140)
        for cls_key, _label in _LIVE_CATEGORY_ITEMS:
            self.flt_cat_combo.addItem(cls_key or t("live.flt.cat_all"), cls_key)
        self.flt_cat_combo.currentIndexChanged.connect(self._on_filter_class_changed)
        row1.addWidget(self.flt_cat_combo)

        self.flt_rarity_combo = QComboBox()
        self.flt_rarity_combo.setFixedHeight(26)
        for val, key in (
            ("any", "live.flt.rarity_all"),
            ("unique", "live.flt.rarity_unique"),
            ("rare", "live.flt.rarity_rare"),
            ("magic", "live.flt.rarity_magic"),
            ("normal", "live.flt.rarity_normal"),
            ("nonunique", "live.flt.rarity_nonunique"),
        ):
            self.flt_rarity_combo.addItem(t(key), val)
        row1.addWidget(self.flt_rarity_combo)

        self.flt_max_price_lbl = QLabel()
        self.flt_max_price_lbl.setStyleSheet("color:#CFD6E6;font-size:11px;background:transparent;")
        row1.addWidget(self.flt_max_price_lbl)

        self.flt_max_price_spin = QDoubleSpinBox()
        self.flt_max_price_spin.setRange(0.0, 99999.0)
        self.flt_max_price_spin.setDecimals(1)
        self.flt_max_price_spin.setSingleStep(5.0)
        self.flt_max_price_spin.setFixedSize(78, 26)
        row1.addWidget(self.flt_max_price_spin)

        self.flt_currency_combo = QComboBox()
        self.flt_currency_combo.setFixedHeight(26)
        self.flt_currency_combo.addItem("Exalted", "exalted")
        self.flt_currency_combo.addItem("Chaos", "chaos")
        self.flt_currency_combo.addItem("Divine", "divine")
        row1.addWidget(self.flt_currency_combo)
        fc_lay.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.flt_ilvl_lbl = QLabel()
        self.flt_ilvl_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        row2.addWidget(self.flt_ilvl_lbl)
        self.flt_ilvl_spin = QSpinBox()
        self.flt_ilvl_spin.setRange(0, 100)
        self.flt_ilvl_spin.setFixedSize(56, 24)
        row2.addWidget(self.flt_ilvl_spin)

        self.flt_req_lvl_lbl = QLabel()
        self.flt_req_lvl_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        row2.addWidget(self.flt_req_lvl_lbl)
        self.flt_req_lvl_spin = QSpinBox()
        self.flt_req_lvl_spin.setRange(0, 100)
        self.flt_req_lvl_spin.setFixedSize(56, 24)
        row2.addWidget(self.flt_req_lvl_spin)

        self.flt_dps_lbl = QLabel()
        self.flt_dps_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        row2.addWidget(self.flt_dps_lbl)
        self.flt_dps_spin = QDoubleSpinBox()
        self.flt_dps_spin.setRange(0.0, 9999.0)
        self.flt_dps_spin.setDecimals(0)
        self.flt_dps_spin.setFixedSize(64, 24)
        row2.addWidget(self.flt_dps_spin)

        self.flt_instant_chk = QCheckBox()
        row2.addWidget(self.flt_instant_chk)

        self.flt_hide_over_chk = QCheckBox()
        row2.addWidget(self.flt_hide_over_chk)

        row2.addStretch(1)

        self.flt_add_stat_btn = QPushButton()
        self.flt_add_stat_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.flt_add_stat_btn.setFixedHeight(28)
        self.flt_add_stat_btn.setStyleSheet("QPushButton { padding: 0 10px; }")
        self.flt_add_stat_btn.clicked.connect(lambda: self._add_stat_row())
        row2.addWidget(self.flt_add_stat_btn)

        self.flt_clear_btn = QPushButton()
        self.flt_clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.flt_clear_btn.setFixedHeight(28)
        self.flt_clear_btn.setStyleSheet("QPushButton { padding: 0 10px; }")
        self.flt_clear_btn.clicked.connect(self.clear_filters)
        row2.addWidget(self.flt_clear_btn)

        self.flt_apply_btn = QPushButton()
        self.flt_apply_btn.setObjectName("GoldButton")
        self.flt_apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.flt_apply_btn.setFixedHeight(28)
        self.flt_apply_btn.setStyleSheet(
            "QPushButton#GoldButton { padding: 0 14px; font-weight: 700; "
            "background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #D4AF5A, stop:1 #9E7A2C); "
            "color: #14110A; border: 1px solid #F0CF7F; border-radius: 5px; }"
            "QPushButton#GoldButton:hover { border-color: #FFF0B8; }"
        )
        self.flt_apply_btn.clicked.connect(self._on_apply_filters_clicked)
        row2.addWidget(self.flt_apply_btn)
        fc_lay.addLayout(row2)

        self.stat_rows_lay = QVBoxLayout()
        self.stat_rows_lay.setContentsMargins(0, 0, 0, 0)
        self.stat_rows_lay.setSpacing(3)
        fc_lay.addLayout(self.stat_rows_lay)

        root.addWidget(self.filter_card)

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

    def set_catalog_provider(self, matcher: Any) -> None:
        self._matcher = matcher
        entries = self._current_catalog_entries()
        for row in self._stat_rows:
            row.set_entries(entries)

    def set_rates(self, rates: CurrencyRates | None) -> None:
        self._rates = rates
        self._sync_cap_exalted()

    def set_filters_visible(self, visible: bool) -> None:
        self.filter_toggle_btn.setChecked(visible)
        self.filter_card.setVisible(visible)

    def current_filter_spec(self) -> LiveSearchFilterSpec:
        stat_specs = []
        for row in self._stat_rows:
            spec = row.to_spec()
            if spec is not None:
                stat_specs.append(spec)
        return LiveSearchFilterSpec(
            query_text=self.flt_name_edit.text().strip(),
            item_class=str(self.flt_cat_combo.currentData() or ""),
            rarity=str(self.flt_rarity_combo.currentData() or "any"),
            max_price=float(self.flt_max_price_spin.value()),
            price_currency=str(self.flt_currency_combo.currentData() or "exalted"),
            instant_only=self.flt_instant_chk.isChecked(),
            hide_above_cap=self.flt_hide_over_chk.isChecked(),
            min_ilvl=int(self.flt_ilvl_spin.value()),
            max_req_level=int(self.flt_req_lvl_spin.value()),
            min_dps=float(self.flt_dps_spin.value()),
            stats=stat_specs,
        )

    def build_current_payload(self) -> dict[str, Any]:
        return build_live_search_payload(self.current_filter_spec(), self._matcher)

    def clear_filters(self) -> None:
        self.flt_name_edit.clear()
        self.flt_cat_combo.setCurrentIndex(0)
        self.flt_rarity_combo.setCurrentIndex(0)
        self.flt_max_price_spin.setValue(0.0)
        self.flt_currency_combo.setCurrentIndex(0)
        self.flt_ilvl_spin.setValue(0)
        self.flt_req_lvl_spin.setValue(0)
        self.flt_dps_spin.setValue(0.0)
        self.flt_instant_chk.setChecked(False)
        self.flt_hide_over_chk.setChecked(False)
        for row in list(self._stat_rows):
            self._remove_stat_row(row)
        self._cap_exalted = 0.0
        self._hide_above_cap = False

    def prefill_from_payload(self, payload: dict[str, Any] | None, *, label: str = "") -> None:
        """Mevcut Trade2 sorgusunu Filtre Stüdyosu alanlarına yükler."""
        if not isinstance(payload, dict):
            return
        q_obj = payload.get("query") or {}
        if not isinstance(q_obj, dict):
            return
        self.clear_filters()

        name = str(q_obj.get("name") or "").strip()
        q_type = str(q_obj.get("type") or "").strip()
        term = str(q_obj.get("term") or "").strip()
        if name and q_type and q_type.lower() != name.lower():
            self.flt_name_edit.setText(f"{name} {q_type}")
        else:
            self.flt_name_edit.setText(name or q_type or term or label)

        status_opt = str(((q_obj.get("status") or {}).get("option")) or "").lower()
        self.flt_instant_chk.setChecked(status_opt == "securable")

        q_filters = q_obj.get("filters") or {}
        tf = ((q_filters.get("type_filters") or {}).get("filters")) or {}
        if isinstance(tf.get("category"), dict):
            cat_opt = str(tf["category"].get("option") or "")
            cls_name = _TRADE_CATEGORY_TO_CLASS.get(cat_opt, "")
            idx = self.flt_cat_combo.findData(cls_name)
            if idx >= 0:
                self.flt_cat_combo.setCurrentIndex(idx)
        if isinstance(tf.get("rarity"), dict):
            rar = str(tf["rarity"].get("option") or "any").lower()
            idx = self.flt_rarity_combo.findData(rar)
            if idx >= 0:
                self.flt_rarity_combo.setCurrentIndex(idx)

        trf = ((q_filters.get("trade_filters") or {}).get("filters")) or {}
        if isinstance(trf.get("price"), dict):
            p_max = trf["price"].get("max")
            p_opt = str(trf["price"].get("option") or "exalted").lower()
            if p_max is not None:
                try:
                    self.flt_max_price_spin.setValue(float(p_max))
                except (TypeError, ValueError):
                    pass
            idx = self.flt_currency_combo.findData(p_opt)
            if idx >= 0:
                self.flt_currency_combo.setCurrentIndex(idx)

        mf = ((q_filters.get("misc_filters") or {}).get("filters")) or {}
        if isinstance(mf.get("ilvl"), dict) and mf["ilvl"].get("min") is not None:
            try:
                self.flt_ilvl_spin.setValue(int(mf["ilvl"]["min"]))
            except (TypeError, ValueError):
                pass

        rf = ((q_filters.get("req_filters") or {}).get("filters")) or {}
        if isinstance(rf.get("lvl"), dict) and rf["lvl"].get("max") is not None:
            try:
                self.flt_req_lvl_spin.setValue(int(rf["lvl"]["max"]))
            except (TypeError, ValueError):
                pass

        ef = ((q_filters.get("equipment_filters") or {}).get("filters")) or {}
        if isinstance(ef.get("dps"), dict) and ef["dps"].get("min") is not None:
            try:
                self.flt_dps_spin.setValue(float(ef["dps"]["min"]))
            except (TypeError, ValueError):
                pass

        for grp in q_obj.get("stats") or []:
            if not isinstance(grp, dict):
                continue
            for flt in grp.get("filters") or []:
                if not isinstance(flt, dict) or not flt.get("id"):
                    continue
                val = flt.get("value") or {}
                self._add_stat_row(
                    stat_id=str(flt["id"]),
                    min_val=float(val["min"]) if isinstance(val, dict) and val.get("min") is not None else None,
                    max_val=float(val["max"]) if isinstance(val, dict) and val.get("max") is not None else None,
                )
        self._sync_cap_exalted()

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
        self._sync_cap_exalted()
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
        """Arka plandan gelen yeni ilanları filtre/fiyat eşiği kontrolüyle tablonun en üstüne ekler."""
        added = 0
        for lst in reversed(listings):
            lid = lst.listing_id
            if lid and lid in self._row_by_id:
                continue
            if self._hide_above_cap and self._cap_exalted > 0 and lst.exalted_value > self._cap_exalted:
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
        self.filter_toggle_btn.setText(t("live.flt.toggle"))
        self.pin_btn.setText(t("live.btn.pin"))
        self.sound_btn.setText(t("live.btn.sound"))
        self.clear_btn.setText(t("live.btn.clear"))
        self.browser_btn.setText(t("live.btn.browser"))
        self.settings_btn.setText(t("live.btn.settings"))

        self.flt_name_edit.setPlaceholderText(t("live.flt.name_ph"))
        if self.flt_cat_combo.count() > 0:
            self.flt_cat_combo.setItemText(0, t("live.flt.cat_all"))
        rar_keys = [
            "live.flt.rarity_all",
            "live.flt.rarity_unique",
            "live.flt.rarity_rare",
            "live.flt.rarity_magic",
            "live.flt.rarity_normal",
            "live.flt.rarity_nonunique",
        ]
        for idx, rk in enumerate(rar_keys):
            if idx < self.flt_rarity_combo.count():
                self.flt_rarity_combo.setItemText(idx, t(rk))

        self.flt_max_price_lbl.setText(t("live.flt.max_price"))
        self.flt_max_price_spin.setToolTip(t("live.flt.max_price_tip"))
        self.flt_ilvl_lbl.setText(t("live.flt.ilvl_min"))
        self.flt_req_lvl_lbl.setText(t("live.flt.req_lvl_max"))
        self.flt_dps_lbl.setText(t("live.flt.dps_min"))
        self.flt_instant_chk.setText(t("live.flt.instant"))
        self.flt_hide_over_chk.setText(t("live.flt.hide_over"))
        self.flt_hide_over_chk.setToolTip(t("live.flt.hide_over_tip"))
        self.flt_add_stat_btn.setText(t("live.flt.add_stat"))
        self.flt_clear_btn.setText(t("live.flt.clear_flt"))
        self.flt_apply_btn.setText(t("live.flt.apply"))
        for row in self._stat_rows:
            row.retranslate()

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

    # --- Internal Filter Studio helpers ---

    def _current_catalog_entries(self) -> list[dict[str, Any]]:
        if self._matcher is None or not hasattr(self._matcher, "catalog_entries_for_class"):
            return []
        cls = str(self.flt_cat_combo.currentData() or "")
        return self._matcher.catalog_entries_for_class(cls)

    def _on_filter_class_changed(self, _idx: int) -> None:
        entries = self._current_catalog_entries()
        for row in self._stat_rows:
            row.set_entries(entries)

    def _add_stat_row(
        self,
        *,
        stat_id: str = "",
        min_val: float | None = None,
        max_val: float | None = None,
    ) -> _LiveStatFilterRow:
        row = _LiveStatFilterRow(
            self._current_catalog_entries(),
            stat_id=stat_id,
            min_val=min_val,
            max_val=max_val,
            parent=self.filter_card,
        )
        row.removed.connect(self._remove_stat_row)
        self._stat_rows.append(row)
        self.stat_rows_lay.addWidget(row)
        return row

    def _remove_stat_row(self, row: _LiveStatFilterRow) -> None:
        if row in self._stat_rows:
            self._stat_rows.remove(row)
        self.stat_rows_lay.removeWidget(row)
        row.hide()
        row.setParent(None)
        row.deleteLater()

    def _sync_cap_exalted(self) -> None:
        max_p = float(self.flt_max_price_spin.value())
        cur = str(self.flt_currency_combo.currentData() or "exalted")
        self._cap_exalted = _convert_price_to_exalted(max_p, cur, self._rates) if max_p > 0 else 0.0
        self._hide_above_cap = self.flt_hide_over_chk.isChecked()

    def _on_filter_toggle(self, checked: bool) -> None:
        self.filter_card.setVisible(checked)

    def _on_apply_filters_clicked(self) -> None:
        self._sync_cap_exalted()
        payload = self.build_current_payload()
        self._query_payload = payload
        self.search_requested.emit(payload)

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
            is_deal = (
                (not is_sold)
                and self._cap_exalted > 0
                and 0 < lst.exalted_value <= self._cap_exalted
            )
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
            elif is_deal:
                title = f"★ [{t('live.flt.deal_tag')}] {title}"
            item_cell = QTableWidgetItem(title)
            item_cell.setForeground(QBrush(QColor("#6E778B" if is_sold else ("#6EE7A8" if is_deal else "#F0CF7F"))))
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
        else:
            self._on_apply_filters_clicked()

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

"""Path of Exile 2 sol kenar dikey Canlı Arama & 1-Tık Hideout Snipe Mini Çubuğu."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QEnterEvent, QFontMetrics, QGuiApplication, QHideEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..i18n import get_language, t
from ..models import ParsedItem, TradeListing
from .item_preview_popup import ItemPreviewPopup
from .theme import rarity_color

_SLIM_WIDTH_PX = 68
_SLIM_MIN_HEIGHT_PX = 166
_EXPANDED_WIDTH_PX = 214
_EXPANDED_MIN_HEIGHT_PX = 252
_MAX_VISIBLE_WATCHES = 4
_MAX_DROP_CARDS = 3


def _tr(key: str, fallback_tr: str, fallback_en: str = "", **kwargs: object) -> str:
    """Lookup translation `key` via `t()`, falling back cleanly to TR/EN strings."""
    val = t(key, **kwargs)
    if val != key:
        return val
    lang = get_language()
    template = fallback_en if (lang != "tr" and fallback_en) else fallback_tr
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template


def _set_dynamic_prop(widget: QWidget, name: str, value: str) -> None:
    if widget.property(name) != value:
        widget.setProperty(name, value)
        st = widget.style()
        if st is not None:
            st.unpolish(widget)
            st.polish(widget)
        widget.update()


def _format_listing_price(listing: Any) -> str:
    orig_amt = getattr(listing, "original_amount", None)
    orig_cur = str(getattr(listing, "original_currency", "") or "").strip()
    if orig_amt is not None and orig_cur:
        try:
            amt_f = float(orig_amt)
            if amt_f > 0:
                amt_txt = str(int(amt_f)) if amt_f == int(amt_f) else f"{amt_f:g}"
                return f"{amt_txt} {orig_cur}"
        except (TypeError, ValueError):
            pass

    price_text = str(getattr(listing, "price_text", "") or "").strip()
    if price_text:
        return price_text

    ex_val = getattr(listing, "exalted_value", None)
    if ex_val is not None:
        try:
            ex_f = float(ex_val)
            if ex_f > 0:
                amt_txt = str(int(ex_f)) if ex_f == int(ex_f) else f"{ex_f:g}"
                return f"{amt_txt} exalted"
        except (TypeError, ValueError):
            pass

    return "?"


def _extract_parsed_item(listing: Any) -> ParsedItem | None:
    parsed = getattr(listing, "parsed_item", None)
    if isinstance(parsed, ParsedItem):
        return parsed
    alt_item = getattr(listing, "item", None)
    if isinstance(alt_item, ParsedItem):
        return alt_item
    return None


def _extract_item_name_and_rarity(listing: Any) -> tuple[str, str]:
    parsed = _extract_parsed_item(listing)
    rarity = (getattr(parsed, "rarity", "") if parsed is not None else "") or str(
        getattr(listing, "rarity", "") or "Rare"
    )
    raw_name = str(getattr(listing, "item_name", "") or "").strip()
    if not raw_name and parsed is not None:
        raw_name = (parsed.name or parsed.base_type or parsed.display_title or "").strip()
    if not raw_name:
        raw_name = str(getattr(listing, "title", "") or "PoE2 Item").strip()
    return raw_name, rarity


class _VerticalDropCard(QFrame):
    """Tek bir canlı düşen eşya için anlık önizleme ve 1-tık Hideout kartı."""

    hideout_clicked = Signal(object)
    renew_auth_clicked = Signal()
    open_url_clicked = Signal(str)
    dismiss_clicked = Signal(str)
    hover_entered = Signal(object)
    hover_left = Signal(object)

    def __init__(
        self,
        listing: TradeListing,
        *,
        watch_label: str = "",
        watch_id: str = "",
        live_url: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("VerticalDropCard")
        self.setProperty("poe2_no_label_select", True)
        self.setProperty("dropState", "ready")
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.listing: TradeListing = listing
        self.listing_id: str = str(getattr(listing, "listing_id", "") or "")
        self.watch_label: str = (watch_label or "").strip()
        self.watch_id: str = (watch_id or "").strip()
        self.live_url: str = (live_url or "").strip()
        self._action_state: str = "ready"
        self._action_detail: str = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(7, 6, 7, 6)
        lay.setSpacing(4)

        # Üst satır: Nadirlik renkli Eşya Adı + ✕ kapat
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)

        self.item_lbl = QLabel("")
        self.item_lbl.setObjectName("DropItemNameLbl")
        self.item_lbl.setMinimumWidth(0)
        top_row.addWidget(self.item_lbl, 1)

        self.dismiss_btn = QPushButton("✕")
        self.dismiss_btn.setObjectName("DropDismissBtn")
        self.dismiss_btn.setFixedSize(18, 18)
        self.dismiss_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dismiss_btn.clicked.connect(lambda: self.dismiss_clicked.emit(self.listing_id))
        top_row.addWidget(self.dismiss_btn, 0)
        lay.addLayout(top_row)

        # Orta satır: Altın/Zümrüt Fiyat Rozeti + Takip etiketi / @satıcı
        sub_row = QHBoxLayout()
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.setSpacing(5)

        self.price_lbl = QLabel("")
        self.price_lbl.setObjectName("DropPriceBadge")
        sub_row.addWidget(self.price_lbl, 0)

        self.meta_lbl = QLabel("")
        self.meta_lbl.setObjectName("DropMetaLbl")
        self.meta_lbl.setMinimumWidth(0)
        sub_row.addWidget(self.meta_lbl, 1)
        lay.addLayout(sub_row)

        # Alt satır: Tam genişlik ⚡ Hideout + kompakt 🌐 URL butonu
        act_row = QHBoxLayout()
        act_row.setContentsMargins(0, 1, 0, 0)
        act_row.setSpacing(4)

        self.hideout_btn = QPushButton("")
        self.hideout_btn.setObjectName("LiveSnipeHideoutBtn")
        self.hideout_btn.setProperty("actionState", "ready")
        self.hideout_btn.setFixedHeight(28)
        self.hideout_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hideout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hideout_btn.clicked.connect(self._on_primary_action)
        act_row.addWidget(self.hideout_btn, 1)

        self.url_btn = QPushButton("🌐")
        self.url_btn.setObjectName("LiveSnipeUrlBtn")
        self.url_btn.setFixedSize(28, 28)
        self.url_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.url_btn.clicked.connect(self._on_url_clicked)
        act_row.addWidget(self.url_btn, 0)
        lay.addLayout(act_row)

        self.refresh_content()

    def update_payload(
        self,
        listing: TradeListing,
        *,
        watch_label: str = "",
        watch_id: str = "",
        live_url: str = "",
    ) -> None:
        self.listing = listing
        self.listing_id = str(getattr(listing, "listing_id", "") or self.listing_id)
        if watch_label:
            self.watch_label = watch_label.strip()
        if watch_id:
            self.watch_id = watch_id.strip()
        if live_url:
            self.live_url = live_url.strip()
        self.refresh_content()

    def target_url(self) -> str:
        seller_url = str(getattr(self.listing, "seller_url", "") or "").strip()
        return seller_url or self.live_url

    def action_state(self) -> str:
        return self._action_state

    def refresh_content(self) -> None:
        raw_name, rarity = _extract_item_name_and_rarity(self.listing)
        r_hex = rarity_color(rarity)
        dimmed = self._action_state in ("sold", "expired")

        fm_item = QFontMetrics(self.item_lbl.font())
        elided_name = fm_item.elidedText(raw_name, Qt.TextElideMode.ElideRight, 152)
        if len(elided_name) > 24:
            elided_name = raw_name[:22].rstrip() + "…"
        self.item_lbl.setText(elided_name)
        name_color = "#7D8597" if dimmed else r_hex
        self.item_lbl.setStyleSheet(
            f"color: {name_color}; font-size: 11px; font-weight: 700; background: transparent;"
        )

        price_txt = _format_listing_price(self.listing)
        self.price_lbl.setText(price_txt)

        seller = str(getattr(self.listing, "seller", "") or "").strip()
        seller_tag = f"@{seller}" if seller else ""
        meta_raw = self.watch_label or seller_tag or str(getattr(self.listing, "age_text", "") or "")
        fm_meta = QFontMetrics(self.meta_lbl.font())
        self.meta_lbl.setText(fm_meta.elidedText(meta_raw, Qt.TextElideMode.ElideRight, 102))

        tip_lines = [raw_name, f"💰 {price_txt}"]
        if self.watch_label:
            tip_lines.append(f"🔎 {self.watch_label}")
        if seller:
            tip_lines.append(f"👤 @{seller}")
        age_txt = str(getattr(self.listing, "age_text", "") or "").strip()
        if age_txt:
            tip_lines.append(f"⏱ {age_txt}")
        full_tip = "\n".join(tip_lines)
        self.item_lbl.setToolTip(full_tip)
        self.price_lbl.setToolTip(full_tip)
        self.meta_lbl.setToolTip(full_tip)
        self.setToolTip(full_tip)

        self.dismiss_btn.setToolTip(
            _tr("livedock.dismiss_tip", "Bu düşüş kartını kaldır", "Dismiss this drop card")
        )
        url = self.target_url()
        self.url_btn.setEnabled(bool(url))
        self.url_btn.setToolTip(
            _tr(
                "livedock.open_trade_tip",
                "İlanı Trade sitesinde aç",
                "Open listing on Trade site",
            )
        )
        self.set_action_state(self._action_state, self._action_detail)

    def set_action_state(self, state: str, detail: str = "") -> None:
        norm = (state or "ready").strip().lower()
        if norm not in (
            "ready",
            "sending",
            "sent",
            "auto_sent",
            "in_demand",
            "sold",
            "expired",
            "auth_required",
        ):
            norm = "ready"
        self._action_state = norm
        self._action_detail = (detail or "").strip()

        card_prop = "sold" if norm in ("sold", "expired") else norm
        _set_dynamic_prop(self, "dropState", card_prop)
        _set_dynamic_prop(self.hideout_btn, "actionState", card_prop)

        if norm == "sending":
            txt = _tr("livedock.hideout_sending", "⏳ Gidiliyor…", "⏳ Traveling…")
            enabled = False
            base_tip = txt
        elif norm == "sent":
            txt = _tr("livedock.hideout_sent", "✓ Gidildi", "✓ Sent")
            enabled = True
            base_tip = _tr(
                "livedock.hideout_tip",
                "Satıcının sığınağına (Hideout) anında ışınlan",
                "Teleport directly to seller's Hideout",
            )
        elif norm == "auto_sent":
            txt = _tr("livedock.hideout_auto_sent", "⚡ Oto-Gidildi", "⚡ Auto-Sent")
            enabled = True
            base_tip = _tr(
                "livedock.hideout_tip",
                "Satıcının sığınağına (Hideout) anında ışınlan",
                "Teleport directly to seller's Hideout",
            )
        elif norm == "in_demand":
            txt = _tr("livedock.hideout_confirm", "⚡ Onayla!", "⚡ Confirm!")
            enabled = True
            base_tip = txt
        elif norm in ("sold", "expired"):
            txt = _tr("livedock.hideout_sold", "✗ Satıldı", "✗ Sold")
            enabled = False
            base_tip = txt
        elif norm == "auth_required":
            txt = _tr("poesessid.renew_btn", "🔑 POESESSID Yenile", "🔑 Renew POESESSID")
            if len(txt) > 16:
                txt = "🔑 POESESSID"
            enabled = True
            base_tip = _tr(
                "poesessid.expired_status",
                "⚠ POESESSID süresi dolmuş veya geçersiz!",
                "⚠ POESESSID is expired or invalid!",
            )
        else:
            txt = _tr("livedock.hideout_btn", "⚡ Hideout", "⚡ Hideout")
            enabled = True
            base_tip = _tr(
                "livedock.hideout_tip",
                "Satıcının sığınağına (Hideout) anında ışınlan",
                "Teleport directly to seller's Hideout",
            )

        raw_name, rarity = _extract_item_name_and_rarity(self.listing)
        name_color = "#7D8597" if norm in ("sold", "expired") else rarity_color(rarity)
        self.item_lbl.setStyleSheet(
            f"color: {name_color}; font-size: 11px; font-weight: 700; background: transparent;"
        )

        self.hideout_btn.setText(txt)
        self.hideout_btn.setEnabled(enabled)
        tip = f"{base_tip}\n{self._action_detail}" if self._action_detail else base_tip
        self.hideout_btn.setToolTip(tip)

    def _on_primary_action(self) -> None:
        if self._action_state == "auth_required":
            self.renew_auth_clicked.emit()
            return
        if self._action_state in ("sending", "sold", "expired"):
            return
        self.hideout_clicked.emit(self.listing)

    def _on_url_clicked(self) -> None:
        url = self.target_url()
        if url:
            self.open_url_clicked.emit(url)

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802
        self.hover_entered.emit(self)
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self.hover_left.emit(self)
        super().leaveEvent(event)


class LiveVerticalDockWidget(QWidget):
    """Sol kenara dikey yerleşen Canlı Arama kontrol ve 1-tık Hideout Snipe çubuğu."""

    open_live_window_requested = Signal()
    open_watch_requested = Signal(str)
    hideout_requested = Signal(object)
    open_url_requested = Signal(str)
    sound_toggled = Signal(bool)
    auto_hideout_toggled = Signal(bool)
    toggle_all_watches_requested = Signal()
    acknowledge_alerts_requested = Signal()
    renew_poesessid_requested = Signal()
    close_dock_requested = Signal()
    position_changed = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("poe2_no_label_select", True)

        self._collapsed: bool = False
        self._peek_drops: bool = False
        self._dock_opacity: float = 0.94
        self._sound_enabled: bool = True
        self._auto_hideout_enabled: bool = False
        self._auto_hideout_count: int = 0

        self._watches: list[dict[str, Any]] = []
        self._active_watches: int = 0
        self._total_watches: int = 0

        self._poesessid_state: str = "unknown"
        self._poesessid_account: str = ""
        self._poesessid_detail: str = ""

        self._drop_cards: list[_VerticalDropCard] = []
        self._unread_alert: bool = False
        self._alert_pulse_on: bool = False
        self._reduced_motion: bool = False

        self._alert_timer = QTimer(self)
        self._alert_timer.setInterval(420)
        self._alert_timer.timeout.connect(self._on_alert_pulse_tick)

        self._preview_popup: ItemPreviewPopup | None = None
        self._hovered_card: _VerticalDropCard | None = None

        self._drag_offset: QPoint | None = None
        self._moved_during_drag: bool = False

        self.setWindowTitle(
            _tr("livedock.window_title", "PoE2 Canlı Arama Çubuğu", "PoE2 Live Search Bar")
        )
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._build_ui()
        self.retranslate_ui()

    def _build_stylesheet(self) -> str:
        a_top = max(110, min(250, int(round(250 * self._dock_opacity))))
        a_bot = max(115, min(252, int(round(253 * self._dock_opacity))))
        return (
            "QFrame#LiveVerticalDockFrame {"
            "  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            f"    stop:0 rgba(19, 24, 36, {a_top}), stop:1 rgba(13, 16, 24, {a_bot}));"
            "  border: 1px solid #3D3422;"
            "  border-radius: 9px;"
            "  padding: 1px;"
            "}"
            "QFrame#LiveVerticalDockFrame[collapsed=\"true\"] {"
            "  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            f"    stop:0 rgba(22, 27, 42, {a_top}), stop:0.55 rgba(14, 18, 28, {a_bot}), stop:1 rgba(10, 13, 21, {a_bot}));"
            "  border: 1px solid #5B4A28;"
            "  border-radius: 10px;"
            "  padding: 1px;"
            "}"
            "QFrame#LiveSlimTopAccent {"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            "    stop:0 rgba(200, 155, 60, 40), stop:0.5 rgba(243, 202, 99, 235), stop:1 rgba(200, 155, 60, 40));"
            "  border: none;"
            "  border-radius: 1px;"
            "}"
            "QPushButton#LiveSlimExpandBtn {"
            "  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            "    stop:0 #2B2415, stop:1 #1B170E);"
            "  border: 1px solid #7C632E;"
            "  border-radius: 5px;"
            "  color: #F6DC93;"
            "  font-size: 11px;"
            "  font-weight: 800;"
            "  padding: 0px;"
            "}"
            "QPushButton#LiveSlimExpandBtn:hover {"
            "  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            "    stop:0 #3D3118, stop:1 #282010);"
            "  border-color: #F3CA63;"
            "  color: #FFF4C8;"
            "}"
            "QFrame#LiveVerticalDockFrame[alertState=\"unread\"][alertPulse=\"off\"] {"
            "  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            "    stop:0 rgba(34, 23, 11, 248), stop:1 rgba(20, 15, 10, 250));"
            "  border: 2px solid #D97706;"
            "  padding: 0px;"
            "}"
            "QFrame#LiveVerticalDockFrame[alertState=\"unread\"][alertPulse=\"on\"] {"
            "  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            "    stop:0 rgba(48, 32, 13, 252), stop:1 rgba(28, 19, 10, 252));"
            "  border: 2px solid #FFB830;"
            "  padding: 0px;"
            "}"
            "QFrame#LiveVerticalDockFrame QWidget {"
            "  background: transparent;"
            "}"
            "QLabel#LiveSectionHdr {"
            "  color: #9A8A68;"
            "  font-size: 9px;"
            "  font-weight: 800;"
            "  letter-spacing: 0.6px;"
            "}"
            "QFrame#LiveStatusStripBox {"
            "  background-color: #101521;"
            "  border: 1px solid #252E42;"
            "  border-radius: 6px;"
            "}"
            "QLabel#LiveStatusPill {"
            "  background-color: #151B28;"
            "  border: 1px solid #2D364C;"
            "  border-radius: 4px;"
            "  color: #A0ABC2;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 2px 6px;"
            "}"
            "QLabel#LiveStatusPill[liveMode=\"active\"] {"
            "  background-color: #0E271C;"
            "  border: 1px solid #2B7A56;"
            "  color: #3FE39B;"
            "}"
            "QLabel#LiveStatusPill[liveMode=\"paused\"] {"
            "  background-color: #1A2030;"
            "  border: 1px solid #3B4764;"
            "  color: #C7D0E4;"
            "}"
            "QLabel#LiveStatusPill[liveMode=\"unread\"] {"
            "  background-color: #3E250C;"
            "  border: 1px solid #FFB830;"
            "  color: #FFE49E;"
            "}"
            "QLabel#LiveSessionValidDot {"
            "  color: #5CE09B;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 0px 3px;"
            "}"
            "QPushButton#LiveHdrIconBtn, QPushButton#LiveSlimToolBtn {"
            "  background-color: #181E2D;"
            "  border: 1px solid #2E3850;"
            "  border-radius: 5px;"
            "  color: #DCE3F2;"
            "  font-size: 12px;"
            "  font-weight: 700;"
            "  padding: 0px;"
            "}"
            "QPushButton#LiveHdrIconBtn:hover, QPushButton#LiveSlimToolBtn:hover {"
            "  background-color: #262E44;"
            "  border-color: #C89B3C;"
            "  color: #FFE59E;"
            "}"
            "QPushButton#LiveHdrBtn, QPushButton#LiveSlimBtn {"
            "  background-color: #181E2D;"
            "  border: 1px solid #2E3850;"
            "  border-radius: 5px;"
            "  color: #B8C2D8;"
            "  font-size: 11px;"
            "  font-weight: 700;"
            "  padding: 0px;"
            "}"
            "QPushButton#LiveHdrBtn:hover, QPushButton#LiveSlimBtn:hover {"
            "  background-color: #2B1920;"
            "  border-color: #F87171;"
            "  color: #F87171;"
            "}"
            "QPushButton#LiveQuickBtn {"
            "  background-color: #171D2B;"
            "  border: 1px solid #2D374F;"
            "  border-radius: 5px;"
            "  color: #CFD7E8;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 2px 5px;"
            "}"
            "QPushButton#LiveQuickBtn:hover {"
            "  background-color: #242C40;"
            "  border-color: #C89B3C;"
            "  color: #FFF0C4;"
            "}"
            "QPushButton#LiveSoundBtn, QPushButton#LiveSlimSoundBtn {"
            "  background-color: #181D2A;"
            "  border: 1px solid #303950;"
            "  border-radius: 5px;"
            "  color: #8E97AD;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 2px 5px;"
            "}"
            "QPushButton#LiveSlimSoundBtn {"
            "  font-size: 12px;"
            "  padding: 0px;"
            "}"
            "QPushButton#LiveSoundBtn:checked, QPushButton#LiveSlimSoundBtn:checked {"
            "  background-color: #10291E;"
            "  border: 1px solid #2F8A5B;"
            "  color: #5CE8A6;"
            "}"
            "QPushButton#LiveSoundBtn:hover, QPushButton#LiveSlimSoundBtn:hover {"
            "  border-color: #E6B84C;"
            "}"
            "QPushButton#LiveAutoHoBtn, QPushButton#LiveSlimAutoHoBtn {"
            "  background-color: #181D2A;"
            "  border: 1px solid #303950;"
            "  border-radius: 5px;"
            "  color: #8E97AD;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 2px 4px;"
            "}"
            "QPushButton#LiveSlimAutoHoBtn {"
            "  font-size: 11px;"
            "  padding: 0px;"
            "}"
            "QPushButton#LiveAutoHoBtn:checked, QPushButton#LiveSlimAutoHoBtn:checked {"
            "  border: 1.5px solid #FFB830;"
            "  background: #3B280C;"
            "  background-color: #3B280C;"
            "  color: #FFE58F;"
            "  font-weight: 800;"
            "}"
            "QPushButton#LiveAutoHoBtn:hover, QPushButton#LiveSlimAutoHoBtn:hover {"
            "  border-color: #E6B84C;"
            "  color: #FFE59E;"
            "}"
            "QPushButton#LiveAutoHoBtn:checked:hover, QPushButton#LiveSlimAutoHoBtn:checked:hover {"
            "  background: #4E3510;"
            "  background-color: #4E3510;"
            "  border: 1.5px solid #FFD466;"
            "  color: #FFF4C2;"
            "}"
            "QPushButton#LiveQuickBtn[watchActive=\"true\"],"
            "QPushButton#LiveSlimToolBtn[watchActive=\"true\"] {"
            "  background-color: #252014;"
            "  border-color: #8D6E2E;"
            "  color: #F5D27A;"
            "}"
            "QPushButton#LiveAckBtn {"
            "  background-color: #151A26;"
            "  border: 1px solid #283146;"
            "  border-radius: 5px;"
            "  color: #6E7891;"
            "  font-size: 11px;"
            "  font-weight: 800;"
            "  padding: 0px 5px;"
            "}"
            "QPushButton#LiveAckBtn[alertState=\"unread\"] {"
            "  background-color: #4A2B0D;"
            "  border: 1px solid #FFB830;"
            "  color: #FFE7A8;"
            "}"
            "QPushButton#LiveAckBtn[alertState=\"unread\"]:hover {"
            "  background-color: #6B3D12;"
            "  border-color: #FFF2BE;"
            "  color: #FFFFFF;"
            "}"
            "QPushButton#LiveSlimBadgeBtn {"
            "  background-color: #151B28;"
            "  border: 1px solid #2D364C;"
            "  border-radius: 5px;"
            "  color: #9BA6BC;"
            "  font-size: 10px;"
            "  font-weight: 800;"
            "  padding: 2px 4px;"
            "}"
            "QPushButton#LiveSlimBadgeBtn[badgeMode=\"active\"] {"
            "  background-color: #0E271C;"
            "  border: 1px solid #2B7A56;"
            "  color: #3FE39B;"
            "}"
            "QPushButton#LiveSlimBadgeBtn[badgeMode=\"auth\"] {"
            "  background-color: #3D1A16;"
            "  border: 1px solid #F59E0B;"
            "  color: #FFE08A;"
            "}"
            "QPushButton#LiveSlimBadgeBtn[badgeMode=\"unread\"] {"
            "  background-color: #4A2A0C;"
            "  border: 1px solid #FFB830;"
            "  color: #FFE8A3;"
            "}"
            "QPushButton#LivePoesessidAlertBtn {"
            "  background-color: #3B181B;"
            "  border: 1px solid #E25563;"
            "  border-radius: 5px;"
            "  color: #FFD7DB;"
            "  font-size: 10px;"
            "  font-weight: 800;"
            "  padding: 4px 6px;"
            "  text-align: center;"
            "}"
            "QPushButton#LivePoesessidAlertBtn[authMode=\"missing\"] {"
            "  background-color: #38240E;"
            "  border: 1px solid #F59E0B;"
            "  color: #FFE39E;"
            "}"
            "QPushButton#LivePoesessidAlertBtn:hover {"
            "  background-color: #522126;"
            "  border-color: #FFB830;"
            "  color: #FFFFFF;"
            "}"
            "QFrame#LiveWatchesBox, QFrame#LiveDropsBox {"
            "  background-color: #0F131D;"
            "  border: 1px solid #222A3D;"
            "  border-radius: 6px;"
            "}"
            "QPushButton#LiveWatchRowBtn {"
            "  background-color: #151B28;"
            "  border: 1px solid #263047;"
            "  border-radius: 4px;"
            "  color: #DCE3F2;"
            "  font-size: 10px;"
            "  font-weight: 600;"
            "  padding: 2px 6px;"
            "  text-align: left;"
            "}"
            "QPushButton#LiveWatchRowBtn[watchActive=\"true\"] {"
            "  background-color: #12211D;"
            "  border-color: #265743;"
            "  color: #E6F7EE;"
            "}"
            "QPushButton#LiveWatchRowBtn[autoHideout=\"true\"] {"
            "  background-color: #1E1A12;"
            "  border-color: #9A7426;"
            "  color: #FFF0C4;"
            "}"
            "QPushButton#LiveWatchRowBtn[watchActive=\"true\"][autoHideout=\"true\"] {"
            "  background-color: #16241B;"
            "  border-color: #C89B3C;"
            "  color: #FFF5D4;"
            "}"
            "QPushButton#LiveWatchRowBtn:hover {"
            "  background-color: #232A3E;"
            "  border-color: #C89B3C;"
            "  color: #FFF0C4;"
            "}"
            "QPushButton#LiveAddWatchBtn {"
            "  background-color: #231D12;"
            "  border: 1px solid #8C6D2D;"
            "  border-radius: 5px;"
            "  color: #F3CA63;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 3px 8px;"
            "}"
            "QPushButton#LiveAddWatchBtn:hover {"
            "  background-color: #332917;"
            "  border-color: #E6B84C;"
            "  color: #FFE9A8;"
            "}"
            "QLabel#LiveEmptyDropsLbl {"
            "  background-color: #121723;"
            "  border: 1px dashed #263048;"
            "  border-radius: 5px;"
            "  color: #6E7891;"
            "  font-size: 10px;"
            "  padding: 7px 6px;"
            "}"
            "QFrame#VerticalDropCard {"
            "  background-color: #161C2A;"
            "  border: 1px solid #3A4562;"
            "  border-radius: 6px;"
            "}"
            "QFrame#VerticalDropCard:hover {"
            "  border-color: #C89B3C;"
            "  background-color: #1B2233;"
            "}"
            "QFrame#VerticalDropCard[dropState=\"in_demand\"] {"
            "  background-color: #291D0F;"
            "  border: 1px solid #FFB830;"
            "}"
            "QFrame#VerticalDropCard[dropState=\"sent\"] {"
            "  background-color: #11241C;"
            "  border: 1px solid #2F8A5B;"
            "}"
            "QFrame#VerticalDropCard[dropState=\"auto_sent\"] {"
            "  background-color: #13281E;"
            "  border: 1.5px solid #E5B842;"
            "}"
            "QFrame#VerticalDropCard[dropState=\"sold\"] {"
            "  background-color: #12151E;"
            "  border: 1px solid #23293A;"
            "}"
            "QLabel#DropPriceBadge {"
            "  background-color: #261F10;"
            "  border: 1px solid #755B24;"
            "  border-radius: 3px;"
            "  color: #F3CA63;"
            "  font-size: 10px;"
            "  font-weight: 800;"
            "  padding: 1px 5px;"
            "}"
            "QLabel#DropMetaLbl {"
            "  color: #96A1B8;"
            "  font-size: 10px;"
            "}"
            "QPushButton#DropDismissBtn {"
            "  background-color: transparent;"
            "  border: none;"
            "  border-radius: 3px;"
            "  color: #7D879E;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 0px;"
            "}"
            "QPushButton#DropDismissBtn:hover {"
            "  background-color: #2B1A20;"
            "  color: #F87171;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn {"
            "  background-color: #123524;"
            "  border: 1px solid #38B87C;"
            "  border-radius: 5px;"
            "  color: #98F8C8;"
            "  font-size: 11px;"
            "  font-weight: 800;"
            "  padding: 2px 6px;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn:hover {"
            "  background-color: #194A32;"
            "  border-color: #F3CA63;"
            "  color: #FFF6D6;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn[actionState=\"in_demand\"] {"
            "  background-color: #5C340B;"
            "  border: 1px solid #FFB830;"
            "  color: #FFEAA6;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn[actionState=\"in_demand\"]:hover {"
            "  background-color: #784510;"
            "  border-color: #FFF3C4;"
            "  color: #FFFFFF;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn[actionState=\"sent\"] {"
            "  background-color: #143D2A;"
            "  border: 1px solid #4ADE80;"
            "  color: #BBF7D0;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn[actionState=\"auto_sent\"] {"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            "    stop:0 #16462E, stop:1 #3B290E);"
            "  background-color: #1A442C;"
            "  border: 1.5px solid #FFB830;"
            "  color: #FFE89E;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn[actionState=\"auto_sent\"]:hover {"
            "  background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            "    stop:0 #1F5E3E, stop:1 #4F3813);"
            "  background-color: #22583A;"
            "  border-color: #FFF0B8;"
            "  color: #FFFFFF;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn[actionState=\"auth_required\"] {"
            "  background-color: #42191D;"
            "  border: 1px solid #F59E0B;"
            "  color: #FFE29E;"
            "}"
            "QPushButton#LiveSnipeHideoutBtn:disabled {"
            "  background-color: #171B24;"
            "  border-color: #283042;"
            "  color: #636D82;"
            "}"
            "QPushButton#LiveSnipeUrlBtn {"
            "  background-color: #1A2132;"
            "  border: 1px solid #323E5A;"
            "  border-radius: 5px;"
            "  color: #CFD8EC;"
            "  font-size: 12px;"
            "  padding: 0px;"
            "}"
            "QPushButton#LiveSnipeUrlBtn:hover {"
            "  background-color: #273049;"
            "  border-color: #C89B3C;"
            "  color: #FFE59E;"
            "}"
            "QPushButton#LiveSnipeUrlBtn:disabled {"
            "  background-color: #141822;"
            "  border-color: #22293A;"
            "  color: #4E5668;"
            "}"
        )

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(2, 2, 2, 2)
        outer.setSpacing(0)

        self.frame = QFrame()
        self.frame.setObjectName("LiveVerticalDockFrame")
        self.frame.setProperty("alertState", "none")
        self.frame.setProperty("alertPulse", "off")
        self.frame.setStyleSheet(self._build_stylesheet())
        self.setWindowOpacity(self._dock_opacity)
        outer.addWidget(self.frame)

        frame_lay = QVBoxLayout(self.frame)
        frame_lay.setContentsMargins(0, 0, 0, 0)
        frame_lay.setSpacing(0)

        # =====================================================================
        # 1) DARALTILMIŞ (SLIM VERTICAL HUD STRIP: 68px x ~168px, height > width)
        # =====================================================================
        self.slim_wrap = QWidget()
        self.slim_wrap.setObjectName("LiveSlimWrap")
        slim_lay = QVBoxLayout(self.slim_wrap)
        slim_lay.setContentsMargins(5, 5, 5, 6)
        slim_lay.setSpacing(5)

        self.slim_top_accent = QFrame()
        self.slim_top_accent.setObjectName("LiveSlimTopAccent")
        self.slim_top_accent.setFixedHeight(2)
        slim_lay.addWidget(self.slim_top_accent)

        self.slim_grip = QWidget()
        self.slim_grip.setObjectName("LiveSlimDragGrip")
        self.slim_grip.setCursor(Qt.CursorShape.SizeAllCursor)
        self.slim_grip.setFixedHeight(18)
        sg_lay = QHBoxLayout(self.slim_grip)
        sg_lay.setContentsMargins(0, 0, 0, 0)
        sg_lay.setSpacing(2)
        sg_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.slim_grip_lbl = QLabel("⋮⋮ ⚡")
        self.slim_grip_lbl.setObjectName("LiveSlimGripLabel")
        self.slim_grip_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.slim_grip_lbl.setStyleSheet(
            "color: #F3CA63; font-size: 10px; font-weight: 800; background: transparent;"
        )
        sg_lay.addWidget(self.slim_grip_lbl)
        slim_lay.addWidget(self.slim_grip)

        self.slim_expand_btn = QPushButton("▸")
        self.slim_expand_btn.setObjectName("LiveSlimExpandBtn")
        self.slim_expand_btn.setFixedHeight(20)
        self.slim_expand_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slim_expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slim_expand_btn.clicked.connect(lambda: self.set_collapsed(False))
        slim_lay.addWidget(self.slim_expand_btn)

        self.slim_badge_btn = QPushButton("⏸ 0")
        self.slim_badge_btn.setObjectName("LiveSlimBadgeBtn")
        self.slim_badge_btn.setProperty("badgeMode", "idle")
        self.slim_badge_btn.setFixedHeight(24)
        self.slim_badge_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slim_badge_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slim_badge_btn.clicked.connect(self._on_slim_badge_clicked)
        slim_lay.addWidget(self.slim_badge_btn)

        slim_div = QFrame()
        slim_div.setFrameShape(QFrame.Shape.HLine)
        slim_div.setFixedHeight(1)
        slim_div.setStyleSheet("background-color: #2B3348;")
        slim_lay.addWidget(slim_div)

        def _make_slim_btn(text: str, obj_name: str = "LiveSlimToolBtn") -> QPushButton:
            b = QPushButton(text)
            b.setObjectName(obj_name)
            b.setFixedSize(25, 25)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            return b

        slim_grid = QGridLayout()
        slim_grid.setContentsMargins(0, 0, 0, 0)
        slim_grid.setHorizontalSpacing(4)
        slim_grid.setVerticalSpacing(4)

        self.slim_auto_ho_btn = _make_slim_btn("⚡", "LiveSlimAutoHoBtn")
        self.slim_auto_ho_btn.setCheckable(True)
        self.slim_auto_ho_btn.setChecked(self._auto_hideout_enabled)
        self.slim_auto_ho_btn.clicked.connect(self._on_auto_ho_btn_clicked)
        slim_grid.addWidget(self.slim_auto_ho_btn, 0, 0, Qt.AlignmentFlag.AlignCenter)

        self.slim_sound_btn = _make_slim_btn("🔔", "LiveSlimSoundBtn")
        self.slim_sound_btn.setCheckable(True)
        self.slim_sound_btn.setChecked(self._sound_enabled)
        self.slim_sound_btn.clicked.connect(self._on_sound_btn_clicked)
        slim_grid.addWidget(self.slim_sound_btn, 0, 1, Qt.AlignmentFlag.AlignCenter)

        self.slim_pause_btn = _make_slim_btn("▶")
        self.slim_pause_btn.clicked.connect(self.toggle_all_watches_requested.emit)
        slim_grid.addWidget(self.slim_pause_btn, 1, 0, Qt.AlignmentFlag.AlignCenter)

        self.slim_open_btn = _make_slim_btn("↗")
        self.slim_open_btn.clicked.connect(self.open_live_window_requested.emit)
        slim_grid.addWidget(self.slim_open_btn, 1, 1, Qt.AlignmentFlag.AlignCenter)

        slim_lay.addLayout(slim_grid)

        slim_div_bot = QFrame()
        slim_div_bot.setFrameShape(QFrame.Shape.HLine)
        slim_div_bot.setFixedHeight(1)
        slim_div_bot.setStyleSheet("background-color: #232A3C;")
        slim_lay.addWidget(slim_div_bot)

        self.slim_close_btn = QPushButton("✕")
        self.slim_close_btn.setObjectName("LiveSlimBtn")
        self.slim_close_btn.setFixedHeight(19)
        self.slim_close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slim_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slim_close_btn.clicked.connect(self.close_dock_requested.emit)
        slim_lay.addWidget(self.slim_close_btn)

        slim_lay.addStretch(1)
        frame_lay.addWidget(self.slim_wrap)

        # =====================================================================
        # 2) GENİŞLETİLMİŞ DİKEY SÜTUN (~214px x 256..480px, height > width)
        # =====================================================================
        self.expanded_wrap = QWidget()
        self.expanded_wrap.setObjectName("LiveExpandedWrap")
        exp_lay = QVBoxLayout(self.expanded_wrap)
        exp_lay.setContentsMargins(6, 7, 6, 8)
        exp_lay.setSpacing(6)

        # 2.1 Top Drag & Brand Header
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(2)

        self.drag_grip = QWidget()
        self.drag_grip.setObjectName("LiveHeaderDragGrip")
        self.drag_grip.setCursor(Qt.CursorShape.SizeAllCursor)
        dg_lay = QHBoxLayout(self.drag_grip)
        dg_lay.setContentsMargins(0, 0, 1, 0)
        dg_lay.setSpacing(2)

        self.grip_dots_lbl = QLabel("⋮⋮")
        self.grip_dots_lbl.setObjectName("LiveDragDots")
        self.grip_dots_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.grip_dots_lbl.setStyleSheet("color: #9A8555; font-size: 11px; font-weight: 800;")
        dg_lay.addWidget(self.grip_dots_lbl)

        self.brand_title_lbl = QLabel("⚡ CANLI ARAMA")
        self.brand_title_lbl.setObjectName("LiveDragTitle")
        self.brand_title_lbl.setMinimumWidth(0)
        self.brand_title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.brand_title_lbl.setStyleSheet(
            "color: #F3CA63; font-size: 10px; font-weight: 800;"
        )
        dg_lay.addWidget(self.brand_title_lbl, 1)
        hdr_row.addWidget(self.drag_grip, 1)

        self.btn_collapse = QPushButton("◂")
        self.btn_collapse.setObjectName("LiveHdrIconBtn")
        self.btn_collapse.setFixedSize(21, 21)
        self.btn_collapse.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.setStyleSheet("color: #F3CA63;")
        self.btn_collapse.clicked.connect(self._on_collapse_btn_clicked)
        self.collapse_btn = self.btn_collapse
        hdr_row.addWidget(self.btn_collapse)

        self.btn_open_live = QPushButton("↗")
        self.btn_open_live.setObjectName("LiveHdrIconBtn")
        self.btn_open_live.setFixedSize(21, 21)
        self.btn_open_live.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_open_live.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_live.clicked.connect(self.open_live_window_requested.emit)
        self.open_btn = self.btn_open_live
        hdr_row.addWidget(self.btn_open_live)

        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("LiveHdrBtn")
        self.close_btn.setFixedSize(21, 21)
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close_dock_requested.emit)
        self.btn_close = self.close_btn
        hdr_row.addWidget(self.close_btn)
        exp_lay.addLayout(hdr_row)

        # 2.2 Live Status + Quick Action Strip
        self.status_box = QFrame()
        self.status_box.setObjectName("LiveStatusStripBox")
        sb_lay = QVBoxLayout(self.status_box)
        sb_lay.setContentsMargins(6, 5, 6, 5)
        sb_lay.setSpacing(4)

        pill_row = QHBoxLayout()
        pill_row.setContentsMargins(0, 0, 0, 0)
        pill_row.setSpacing(4)

        self.status_pill_lbl = QLabel("○ HAZIR")
        self.status_pill_lbl.setObjectName("LiveStatusPill")
        self.status_pill_lbl.setProperty("liveMode", "idle")
        pill_row.addWidget(self.status_pill_lbl, 1)

        self.session_valid_lbl = QLabel("✓ Oturum")
        self.session_valid_lbl.setObjectName("LiveSessionValidDot")
        self.session_valid_lbl.setVisible(False)
        pill_row.addWidget(self.session_valid_lbl, 0)
        sb_lay.addLayout(pill_row)

        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(0, 0, 0, 0)
        ctrl_row.setSpacing(4)

        self.auto_ho_btn = QPushButton("⚡")
        self.auto_ho_btn.setObjectName("LiveAutoHoBtn")
        self.auto_ho_btn.setCheckable(True)
        self.auto_ho_btn.setChecked(self._auto_hideout_enabled)
        self.auto_ho_btn.setFixedHeight(24)
        self.auto_ho_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.auto_ho_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_ho_btn.clicked.connect(self._on_auto_ho_btn_clicked)
        ctrl_row.addWidget(self.auto_ho_btn, 1)

        self.btn_sound = QPushButton("🔔")
        self.btn_sound.setObjectName("LiveSoundBtn")
        self.btn_sound.setCheckable(True)
        self.btn_sound.setChecked(self._sound_enabled)
        self.btn_sound.setFixedHeight(24)
        self.btn_sound.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_sound.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sound.clicked.connect(self._on_sound_btn_clicked)
        ctrl_row.addWidget(self.btn_sound, 1)

        self.btn_toggle_watches = QPushButton("▶")
        self.btn_toggle_watches.setObjectName("LiveQuickBtn")
        self.btn_toggle_watches.setProperty("watchActive", "false")
        self.btn_toggle_watches.setFixedHeight(24)
        self.btn_toggle_watches.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_toggle_watches.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_watches.clicked.connect(self.toggle_all_watches_requested.emit)
        ctrl_row.addWidget(self.btn_toggle_watches, 1)

        self.btn_ack = QPushButton("✓")
        self.btn_ack.setObjectName("LiveAckBtn")
        self.btn_ack.setProperty("alertState", "none")
        self.btn_ack.setFixedSize(28, 24)
        self.btn_ack.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_ack.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ack.clicked.connect(self._user_acknowledge_alerts)
        ctrl_row.addWidget(self.btn_ack, 0)
        sb_lay.addLayout(ctrl_row)
        exp_lay.addWidget(self.status_box)

        # 2.3 POESESSID Session Health / Alert Action Button
        self.poesessid_alert_btn = QPushButton("⚠ POESESSID Yenile")
        self.poesessid_alert_btn.setObjectName("LivePoesessidAlertBtn")
        self.poesessid_alert_btn.setProperty("authMode", "expired")
        self.poesessid_alert_btn.setFixedHeight(26)
        self.poesessid_alert_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.poesessid_alert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.poesessid_alert_btn.setVisible(False)
        self.poesessid_alert_btn.clicked.connect(self.renew_poesessid_requested.emit)
        exp_lay.addWidget(self.poesessid_alert_btn)

        # 2.4 Active Watches Compact Vertical List (self.watches_box)
        self.watches_box = QFrame()
        self.watches_box.setObjectName("LiveWatchesBox")
        wb_lay = QVBoxLayout(self.watches_box)
        wb_lay.setContentsMargins(6, 5, 6, 6)
        wb_lay.setSpacing(4)

        self.watches_hdr_lbl = QLabel("AKTİF TAKİPLER")
        self.watches_hdr_lbl.setObjectName("LiveSectionHdr")
        wb_lay.addWidget(self.watches_hdr_lbl)

        self.watches_list_wrap = QWidget()
        self.watches_list_lay = QVBoxLayout(self.watches_list_wrap)
        self.watches_list_lay.setContentsMargins(0, 0, 0, 0)
        self.watches_list_lay.setSpacing(3)
        wb_lay.addWidget(self.watches_list_wrap)

        self.empty_watches_wrap = QWidget()
        ew_lay = QVBoxLayout(self.empty_watches_wrap)
        ew_lay.setContentsMargins(0, 1, 0, 0)
        ew_lay.setSpacing(4)

        self.empty_watches_lbl = QLabel("")
        self.empty_watches_lbl.setWordWrap(True)
        self.empty_watches_lbl.setStyleSheet("color: #7D879E; font-size: 10px;")
        ew_lay.addWidget(self.empty_watches_lbl)

        self.btn_add_watch = QPushButton("+ Arama Aç")
        self.btn_add_watch.setObjectName("LiveAddWatchBtn")
        self.btn_add_watch.setFixedHeight(24)
        self.btn_add_watch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_add_watch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_watch.clicked.connect(self.open_live_window_requested.emit)
        ew_lay.addWidget(self.btn_add_watch)
        wb_lay.addWidget(self.empty_watches_wrap)
        exp_lay.addWidget(self.watches_box)

        # 2.5 Instant Drop Alert & 1-Click ⚡ Hideout Snipe Stack (self.drops_box)
        self.drops_box = QFrame()
        self.drops_box.setObjectName("LiveDropsBox")
        db_lay = QVBoxLayout(self.drops_box)
        db_lay.setContentsMargins(6, 5, 6, 6)
        db_lay.setSpacing(4)

        drops_hdr_row = QHBoxLayout()
        drops_hdr_row.setContentsMargins(0, 0, 0, 0)
        drops_hdr_row.setSpacing(4)

        self.drops_hdr_lbl = QLabel("ANLIK DÜŞENLER")
        self.drops_hdr_lbl.setObjectName("LiveSectionHdr")
        drops_hdr_row.addWidget(self.drops_hdr_lbl, 1)

        self.btn_clear_drops = QPushButton("✕")
        self.btn_clear_drops.setObjectName("DropDismissBtn")
        self.btn_clear_drops.setFixedSize(16, 16)
        self.btn_clear_drops.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_clear_drops.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_drops.setVisible(False)
        self.btn_clear_drops.clicked.connect(self._on_clear_drops_clicked)
        drops_hdr_row.addWidget(self.btn_clear_drops, 0)
        db_lay.addLayout(drops_hdr_row)

        self.empty_drops_lbl = QLabel("")
        self.empty_drops_lbl.setObjectName("LiveEmptyDropsLbl")
        self.empty_drops_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_drops_lbl.setWordWrap(True)
        db_lay.addWidget(self.empty_drops_lbl)

        self.drops_stack_wrap = QWidget()
        self.drops_stack_lay = QVBoxLayout(self.drops_stack_wrap)
        self.drops_stack_lay.setContentsMargins(0, 0, 0, 0)
        self.drops_stack_lay.setSpacing(5)
        self.drops_stack_wrap.setVisible(False)
        db_lay.addWidget(self.drops_stack_wrap)

        exp_lay.addWidget(self.drops_box)
        exp_lay.addStretch(1)
        frame_lay.addWidget(self.expanded_wrap)

    # ------------------------------------------------------------------
    # Görünüm Modu, Boyut Disiplini ve Uyarı (420ms Pulse) Yönetimi
    # ------------------------------------------------------------------
    def _is_showing_expanded(self) -> bool:
        has_unread_drop = self._unread_alert and len(self._drop_cards) > 0
        has_peek_drop = self._peek_drops and len(self._drop_cards) > 0
        return (not self._collapsed) or has_unread_drop or has_peek_drop

    def _fit_size(self) -> None:
        show_exp = self._is_showing_expanded()
        self.slim_wrap.setVisible(not show_exp)
        self.expanded_wrap.setVisible(show_exp)
        self.watches_box.setVisible(show_exp and not self._collapsed)
        _set_dynamic_prop(self.frame, "collapsed", "false" if show_exp else "true")

        target_w = _EXPANDED_WIDTH_PX if show_exp else _SLIM_WIDTH_PX
        min_h = _EXPANDED_MIN_HEIGHT_PX if show_exp else _SLIM_MIN_HEIGHT_PX

        self.frame.setFixedWidth(max(40, target_w - 4))
        self.frame.setMinimumHeight(max(120, min_h - 4))

        for w in (
            self.watches_list_wrap,
            self.empty_watches_wrap,
            self.watches_box,
            self.drops_stack_wrap,
            self.drops_box,
            self.status_box,
            self.expanded_wrap,
            self.slim_wrap,
            self.frame,
        ):
            lay = w.layout()
            if lay is not None:
                lay.invalidate()
                lay.activate()
        if self.layout() is not None:
            self.layout().invalidate()
            self.layout().activate()

        self.frame.adjustSize()
        active_wrap = self.expanded_wrap if show_exp else self.slim_wrap
        wrap_h = active_wrap.sizeHint().height() + 8
        hint_h = max(min_h, wrap_h, self.frame.sizeHint().height() + 4)
        # Ensure strict vertical orientation (height > width) in every state
        if hint_h <= target_w:
            hint_h = target_w + 24
        self.resize(target_w, hint_h)

    def _apply_alert_visuals(self) -> None:
        state = "unread" if self._unread_alert else "none"
        pulse = "on" if (self._unread_alert and self._alert_pulse_on) else "off"
        _set_dynamic_prop(self.frame, "alertState", state)
        _set_dynamic_prop(self.frame, "alertPulse", pulse)
        _set_dynamic_prop(self.btn_ack, "alertState", state)

    def set_reduced_motion(self, enabled: bool) -> None:
        self._reduced_motion = bool(enabled)
        if self._reduced_motion:
            if self._alert_timer.isActive():
                self._alert_timer.stop()
            self._alert_pulse_on = self._unread_alert
            self._apply_alert_visuals()
        elif self._unread_alert and self.isVisible() and not self._alert_timer.isActive():
            self._alert_timer.start()

    def _on_alert_pulse_tick(self) -> None:
        if not self._unread_alert or self._reduced_motion:
            if not self._unread_alert:
                if self._alert_timer.isActive():
                    self._alert_timer.stop()
                self._alert_pulse_on = False
                self._apply_alert_visuals()
            elif self._alert_timer.isActive():
                self._alert_timer.stop()
            return
        self._alert_pulse_on = not self._alert_pulse_on
        self._apply_alert_visuals()

    def _set_unread_state(self, unread: bool) -> None:
        self._unread_alert = bool(unread)
        if self._unread_alert:
            if self._collapsed and self._drop_cards:
                self._peek_drops = True
            self._alert_pulse_on = True
            if not self._reduced_motion and not self._alert_timer.isActive():
                self._alert_timer.start()
            elif self._reduced_motion and self._alert_timer.isActive():
                self._alert_timer.stop()
        else:
            if self._alert_timer.isActive():
                self._alert_timer.stop()
            self._alert_pulse_on = False
        self._apply_alert_visuals()
        self._refresh_poesessid_controls()
        self._refresh_status_controls()

    def _user_acknowledge_alerts(self) -> None:
        was_unread = self._unread_alert
        self.acknowledge_unread()
        if was_unread:
            self.acknowledge_alerts_requested.emit()
        else:
            # Allow silencing external sound loop even if visual state was already cleared
            self.acknowledge_alerts_requested.emit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_dock_opacity(self, opacity: float) -> None:
        """Adjust vertical dock window & backdrop opacity (0.45 .. 1.0)."""
        try:
            clamped = max(0.45, min(1.0, round(float(opacity), 2)))
        except (TypeError, ValueError):
            clamped = 0.94
        self._dock_opacity = clamped
        self.setWindowOpacity(clamped)
        self.frame.setStyleSheet(self._build_stylesheet())
        self.frame.update()

    def dock_opacity(self) -> float:
        return self._dock_opacity

    def position_default(self) -> None:
        self._fit_size()
        screen = QGuiApplication.primaryScreen()
        if not screen:
            self.move(12, 148)
            return
        avail = screen.availableGeometry()
        x = avail.left() + 12
        y = avail.top() + 148
        x, y = self._clamp_to_screen(x, y)
        self.move(x, y)

    def _clamp_to_screen(self, x: int, y: int) -> tuple[int, int]:
        pt = QPoint(x, y)
        screen = QGuiApplication.screenAt(pt) or QGuiApplication.primaryScreen()
        if not screen:
            return x, y
        avail = screen.availableGeometry()
        clamped_x = max(avail.left(), min(x, avail.right() - max(48, self.width())))
        clamped_y = max(avail.top(), min(y, avail.bottom() - max(64, self.height())))
        return clamped_x, clamped_y

    def restore_position(self, pos: list[int] | tuple[int, int] | None) -> None:
        self._fit_size()
        if not isinstance(pos, (list, tuple)) or len(pos) != 2:
            self.position_default()
            return
        try:
            x = int(pos[0])
            y = int(pos[1])
        except (TypeError, ValueError):
            self.position_default()
            return
        x, y = self._clamp_to_screen(x, y)
        self.move(x, y)

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        if not self._collapsed:
            self._peek_drops = False
        self._hide_item_preview()
        self._refresh_status_controls()
        self._fit_size()

    def is_collapsed(self) -> bool:
        return self._collapsed

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_sound_enabled(self, enabled: bool) -> None:
        self._sound_enabled = bool(enabled)
        for btn in (self.btn_sound, self.slim_sound_btn):
            btn.blockSignals(True)
            btn.setChecked(self._sound_enabled)
            btn.blockSignals(False)
        self._refresh_sound_buttons()

    def is_sound_enabled(self) -> bool:
        return self._sound_enabled

    def set_auto_hideout_state(self, enabled: bool, armed_count: int = 0) -> None:
        try:
            cnt = max(0, int(armed_count or 0))
        except (TypeError, ValueError):
            cnt = 0
        self._auto_hideout_enabled = bool(enabled)
        self._auto_hideout_count = cnt if self._auto_hideout_enabled else 0
        for btn in (self.auto_ho_btn, self.slim_auto_ho_btn):
            btn.blockSignals(True)
            btn.setChecked(self._auto_hideout_enabled)
            btn.blockSignals(False)
        self._refresh_auto_hideout_buttons()

    def is_auto_hideout_enabled(self) -> bool:
        return self._auto_hideout_enabled

    def set_watches_summary(
        self,
        watches: list[dict[str, Any]],
        *,
        active_count: int | None = None,
        total_count: int | None = None,
    ) -> None:
        cleaned: list[dict[str, Any]] = []
        for raw in (watches or []):
            if isinstance(raw, dict):
                cleaned.append(dict(raw))
        self._watches = cleaned
        if active_count is None:
            self._active_watches = sum(1 for w in cleaned if bool(w.get("active")))
        else:
            self._active_watches = max(0, int(active_count or 0))
        if total_count is None:
            self._total_watches = len(cleaned)
        else:
            self._total_watches = max(len(cleaned), int(total_count or 0))

        if cleaned and any("auto_hideout" in w for w in cleaned):
            armed_cnt = sum(1 for w in cleaned if bool(w.get("auto_hideout")))
            self.set_auto_hideout_state(armed_cnt > 0, armed_cnt)

        self._rebuild_watches_list()
        self._refresh_poesessid_controls()
        self._refresh_status_controls()
        self._fit_size()

    def set_poesessid_state(
        self,
        state: str,
        account_name: str = "",
        detail: str = "",
    ) -> None:
        norm = (state or "unknown").strip().lower()
        if norm not in ("valid", "expired", "missing", "checking", "unknown"):
            norm = "unknown"
        self._poesessid_state = norm
        self._poesessid_account = (account_name or "").strip()
        self._poesessid_detail = (detail or "").strip()
        self._refresh_poesessid_controls()
        self._refresh_status_controls()
        self._fit_size()

    def push_drop(
        self,
        listing: TradeListing,
        *,
        watch_label: str = "",
        watch_id: str = "",
        live_url: str = "",
        mark_unread: bool = True,
    ) -> None:
        if listing is None:
            return
        lid = str(getattr(listing, "listing_id", "") or "").strip()

        existing_card: _VerticalDropCard | None = None
        if lid:
            for card in self._drop_cards:
                if card.listing_id == lid:
                    existing_card = card
                    break

        if existing_card is not None:
            existing_card.update_payload(
                listing,
                watch_label=watch_label,
                watch_id=watch_id,
                live_url=live_url,
            )
            if self._drop_cards[0] is not existing_card:
                self._drop_cards.remove(existing_card)
                self.drops_stack_lay.removeWidget(existing_card)
                self._drop_cards.insert(0, existing_card)
                self.drops_stack_lay.insertWidget(0, existing_card)
            existing_card.show()
        else:
            card = _VerticalDropCard(
                listing,
                watch_label=watch_label,
                watch_id=watch_id,
                live_url=live_url,
                parent=self.drops_stack_wrap,
            )
            card.hideout_clicked.connect(self._on_card_hideout_clicked)
            card.renew_auth_clicked.connect(self.renew_poesessid_requested.emit)
            card.open_url_clicked.connect(self._on_card_open_url_clicked)
            card.dismiss_clicked.connect(self.remove_drop)
            card.hover_entered.connect(self._on_card_hover_entered)
            card.hover_left.connect(self._on_card_hover_left)

            self._drop_cards.insert(0, card)
            self.drops_stack_lay.insertWidget(0, card)
            card.show()

            while len(self._drop_cards) > _MAX_DROP_CARDS:
                old = self._drop_cards.pop()
                if self._hovered_card is old:
                    self._hide_item_preview()
                self.drops_stack_lay.removeWidget(old)
                old.setParent(None)
                old.deleteLater()

        self._refresh_drops_box_visibility()
        if mark_unread:
            self._set_unread_state(True)
        else:
            self._refresh_status_controls()
        self._fit_size()

    def update_drop_state(self, listing_id: str, state: str, detail: str = "") -> None:
        lid = (listing_id or "").strip()
        if not lid:
            return
        for card in self._drop_cards:
            if card.listing_id == lid:
                card.set_action_state(state, detail)
                break

    def remove_drop(self, listing_id: str) -> None:
        lid = (listing_id or "").strip()
        if not lid:
            return
        removed = False
        for card in list(self._drop_cards):
            if card.listing_id == lid:
                if self._hovered_card is card:
                    self._hide_item_preview()
                self._drop_cards.remove(card)
                self.drops_stack_lay.removeWidget(card)
                card.setParent(None)
                card.deleteLater()
                removed = True
                break
        if removed:
            if not self._drop_cards:
                self._peek_drops = False
                if self._unread_alert:
                    self.acknowledge_unread()
            self._refresh_drops_box_visibility()
            self._refresh_status_controls()
            self._fit_size()

    def clear_drops(self) -> None:
        self._hide_item_preview()
        while self._drop_cards:
            card = self._drop_cards.pop()
            self.drops_stack_lay.removeWidget(card)
            card.setParent(None)
            card.deleteLater()
        self._peek_drops = False
        if self._unread_alert:
            self.acknowledge_unread()
        self._refresh_drops_box_visibility()
        self._refresh_status_controls()
        self._fit_size()

    def acknowledge_unread(self) -> None:
        self._set_unread_state(False)
        if self._collapsed and not any(
            c.action_state() in ("sending", "in_demand") for c in self._drop_cards
        ):
            # Keep auto-peek open only if user is actively confirming an in-demand hideout
            pass
        self._fit_size()

    def has_unread_alert(self) -> bool:
        return self._unread_alert

    def drop_count(self) -> int:
        return len(self._drop_cards)

    def latest_drop_listing(self) -> TradeListing | None:
        return self._drop_cards[0].listing if self._drop_cards else None

    # ------------------------------------------------------------------
    # İç UI Yenileme Yardımcıları
    # ------------------------------------------------------------------
    def _is_auth_warning_visible(self) -> bool:
        if self._poesessid_state == "expired":
            return True
        if self._poesessid_state == "missing" and (
            self._total_watches > 0 or self._active_watches > 0
        ):
            return True
        return False

    def _refresh_sound_buttons(self) -> None:
        if self._sound_enabled:
            self.btn_sound.setText("🔔")
            self.slim_sound_btn.setText("🔔")
            tip = _tr(
                "livedock.sound_on_tip",
                "Sesli düşüş uyarısı açık (kapatmak için tıkla)",
                "Drop audio alert ON (click to mute)",
            )
        else:
            self.btn_sound.setText("🔕")
            self.slim_sound_btn.setText("🔕")
            tip = _tr(
                "livedock.sound_off_tip",
                "Sesli düşüş uyarısı kapalı (açmak için tıkla)",
                "Drop audio alert OFF (click to unmute)",
            )
        self.btn_sound.setToolTip(tip)
        self.slim_sound_btn.setToolTip(tip)

    def _refresh_auto_hideout_buttons(self) -> None:
        if self._auto_hideout_enabled:
            if self._auto_hideout_count > 0:
                exp_txt = (
                    f"⚡{self._auto_hideout_count}"
                    if self._auto_hideout_count <= 99
                    else "⚡99+"
                )
                slim_txt = (
                    f"⚡{self._auto_hideout_count}"
                    if self._auto_hideout_count <= 9
                    else "⚡9+"
                )
            else:
                exp_txt = "⚡"
                slim_txt = "⚡"
            tip = _tr(
                "livedock.auto_ho_on_tip",
                "Otomatik Hideout AÇIK ({count} takip) — kapatmak için tıkla",
                "Auto-Hideout ON ({count} watch(es)) — click to disable",
                count=max(1, self._auto_hideout_count),
            )
        else:
            exp_txt = "⚡"
            slim_txt = "⚡"
            tip = _tr(
                "livedock.auto_ho_off_tip",
                "Otomatik Hideout KAPALI — eşya düşünce anında ışınlanmak için aç",
                "Auto-Hideout OFF — enable to teleport immediately on drop",
            )
        self.auto_ho_btn.setText(exp_txt)
        self.slim_auto_ho_btn.setText(slim_txt)
        self.auto_ho_btn.setToolTip(tip)
        self.slim_auto_ho_btn.setToolTip(tip)

    def _refresh_poesessid_controls(self) -> None:
        show_warn = self._is_auth_warning_visible()
        if show_warn:
            self.session_valid_lbl.setVisible(False)
            if self._poesessid_state == "expired":
                _set_dynamic_prop(self.poesessid_alert_btn, "authMode", "expired")
                self.poesessid_alert_btn.setText(
                    _tr("livedock.poesessid_expired_btn", "⚠ POESESSID Yenile", "⚠ Renew POESESSID")
                )
                base_tip = _tr(
                    "poesessid.expired_status",
                    "⚠ POESESSID süresi dolmuş veya geçersiz!",
                    "⚠ POESESSID is expired or invalid!",
                )
            else:
                _set_dynamic_prop(self.poesessid_alert_btn, "authMode", "missing")
                self.poesessid_alert_btn.setText(
                    _tr("livedock.poesessid_missing_btn", "🔑 POESESSID Gir", "🔑 Set POESESSID")
                )
                base_tip = _tr(
                    "poesessid.missing_status",
                    "ℹ Henüz POESESSID girilmedi.",
                    "ℹ No POESESSID configured yet.",
                )
            if self._poesessid_detail:
                base_tip = f"{base_tip}\n{self._poesessid_detail}"
            self.poesessid_alert_btn.setToolTip(base_tip)
            self.poesessid_alert_btn.setVisible(True)
            return

        self.poesessid_alert_btn.setVisible(False)
        if self._unread_alert:
            self.session_valid_lbl.setVisible(False)
            return
        if self._poesessid_state == "valid":
            short_ok = "✓ Oturum" if get_language() == "tr" else "✓ ID"
            self.session_valid_lbl.setText(short_ok)
            if self._poesessid_account:
                tip = _tr(
                    "poesessid.valid_account",
                    "✓ POESESSID geçerli — Hesap: {account}",
                    "✓ POESESSID is valid — Account: {account}",
                    account=self._poesessid_account,
                )
            else:
                tip = _tr(
                    "poesessid.valid",
                    "✓ POESESSID geçerli ve aktif.",
                    "✓ POESESSID is valid and active.",
                )
            if self._poesessid_detail:
                tip = f"{tip}\n{self._poesessid_detail}"
            self.session_valid_lbl.setToolTip(tip)
            self.session_valid_lbl.setVisible(True)
        elif self._poesessid_state == "checking":
            self.session_valid_lbl.setText("⏳")
            self.session_valid_lbl.setToolTip(
                _tr(
                    "poesessid.checking",
                    "⏳ POESESSID geçerliliği kontrol ediliyor…",
                    "⏳ Verifying POESESSID session…",
                )
            )
            self.session_valid_lbl.setVisible(True)
        else:
            self.session_valid_lbl.setVisible(False)

    def _refresh_status_controls(self) -> None:
        active = self._active_watches
        total = self._total_watches
        auth_warn = self._is_auth_warning_visible()

        # Expanded status pill
        if self._unread_alert:
            raw_unread = _tr(
                "livedock.drops_hdr",
                "SON DÜŞENLER ({count})",
                "LATEST DROPS ({count})",
                count=max(1, len(self._drop_cards)),
            )
            pill_txt = f"⚡ {raw_unread}"
            _set_dynamic_prop(self.status_pill_lbl, "liveMode", "unread")
        elif active > 0:
            raw_act = _tr(
                "livedock.status_active",
                "CANLI ({count})",
                "LIVE ({count})",
                count=active,
            )
            pill_txt = raw_act if raw_act.startswith("●") else f"● {raw_act}"
            _set_dynamic_prop(self.status_pill_lbl, "liveMode", "active")
        elif total > 0:
            raw_paused = _tr(
                "livedock.status_paused",
                "DURAKLATILDI ({count})",
                "PAUSED ({count})",
                count=total,
            )
            pill_txt = raw_paused if raw_paused.startswith("⏸") else f"⏸ {raw_paused}"
            _set_dynamic_prop(self.status_pill_lbl, "liveMode", "paused")
        else:
            raw_idle = _tr("livedock.status_idle", "BEKLEMEDE", "IDLE")
            pill_txt = raw_idle if raw_idle.startswith(("○", "●")) else f"○ {raw_idle}"
            _set_dynamic_prop(self.status_pill_lbl, "liveMode", "idle")

        max_pill_px = 132 if self.session_valid_lbl.isVisible() else 180
        fm_pill = QFontMetrics(self.status_pill_lbl.font())
        self.status_pill_lbl.setText(
            fm_pill.elidedText(pill_txt, Qt.TextElideMode.ElideRight, max_pill_px)
        )
        self.status_pill_lbl.setToolTip(pill_txt)

        # Pause / Start button (crisp icon with localized tooltip)
        if active > 0:
            self.btn_toggle_watches.setText("⏸")
            toggle_tip = _tr(
                "livedock.pause_all_tip",
                "Aktif canlı takipleri duraklat",
                "Pause active live watches",
            )
            self.slim_pause_btn.setText("⏸")
            _set_dynamic_prop(self.btn_toggle_watches, "watchActive", "true")
            _set_dynamic_prop(self.slim_pause_btn, "watchActive", "true")
        else:
            self.btn_toggle_watches.setText("▶")
            toggle_tip = _tr(
                "livedock.resume_all_tip",
                "Kayıtlı canlı takipleri başlat",
                "Start saved live watches",
            )
            self.slim_pause_btn.setText("▶")
            _set_dynamic_prop(self.btn_toggle_watches, "watchActive", "false")
            _set_dynamic_prop(self.slim_pause_btn, "watchActive", "false")
        self.btn_toggle_watches.setToolTip(toggle_tip)
        self.slim_pause_btn.setToolTip(toggle_tip)

        collapse_tip = _tr(
            "livedock.collapse_tip",
            "Dikey çubuğu daralt / genişlet",
            "Collapse / expand vertical bar",
        )
        self.btn_collapse.setText("◂")
        self.btn_collapse.setToolTip(collapse_tip)
        self.slim_expand_btn.setToolTip(collapse_tip)

        # Slim vertical badge
        if auth_warn:
            self.slim_badge_btn.setText("!")
            _set_dynamic_prop(self.slim_badge_btn, "badgeMode", "auth")
            self.slim_badge_btn.setToolTip(self.poesessid_alert_btn.toolTip())
        elif self._unread_alert:
            self.slim_badge_btn.setText(f"⚡ {max(1, len(self._drop_cards))}")
            _set_dynamic_prop(self.slim_badge_btn, "badgeMode", "unread")
            self.slim_badge_btn.setToolTip(pill_txt)
        elif active > 0:
            self.slim_badge_btn.setText(f"● {active}")
            _set_dynamic_prop(self.slim_badge_btn, "badgeMode", "active")
            self.slim_badge_btn.setToolTip(pill_txt)
        else:
            self.slim_badge_btn.setText(f"⏸ {total}")
            _set_dynamic_prop(self.slim_badge_btn, "badgeMode", "idle")
            self.slim_badge_btn.setToolTip(pill_txt)

    def _rebuild_watches_list(self) -> None:
        while self.watches_list_lay.count():
            item = self.watches_list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        raw_title = _tr("livedock.title", "CANLI ARAMA", "LIVE SEARCH")
        if self._total_watches > 0:
            self.watches_hdr_lbl.setText(f"{raw_title} ({self._active_watches}/{self._total_watches})")
        else:
            self.watches_hdr_lbl.setText(raw_title)

        if not self._watches:
            self.watches_list_wrap.setVisible(False)
            self.empty_watches_wrap.setVisible(True)
            return

        self.empty_watches_wrap.setVisible(False)
        self.watches_list_wrap.setVisible(True)

        visible_slice = self._watches[:_MAX_VISIBLE_WATCHES]
        for w_info in visible_slice:
            wid = str(w_info.get("watch_id") or "").strip()
            label = str(w_info.get("label") or "?").strip()
            active = bool(w_info.get("active"))
            connected = bool(w_info.get("connected", active))
            auto_ho = bool(w_info.get("auto_hideout"))
            price_hint = str(w_info.get("price_hint") or "").strip()
            unread = max(0, int(w_info.get("unread") or 0))

            if active and connected:
                dot = "🟢"
            elif active:
                dot = "🟡"
            else:
                dot = "⏸"

            display_label = (label if label.startswith("⚡") else f"⚡ {label}") if auto_ho else label

            btn = QPushButton()
            btn.setObjectName("LiveWatchRowBtn")
            btn.setProperty("watchActive", "true" if active else "false")
            btn.setProperty("autoHideout", "true" if auto_ho else "false")
            btn.setFixedHeight(23)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

            suffix_parts: list[str] = []
            if price_hint:
                suffix_parts.append(price_hint)
            if unread > 0:
                suffix_parts.append(f"+{unread}")
            suffix = f"  {' · '.join(suffix_parts)}" if suffix_parts else ""

            fm = QFontMetrics(btn.font())
            full_row = f"{dot} {display_label}{suffix}"
            btn.setText(fm.elidedText(full_row, Qt.TextElideMode.ElideRight, 174))

            status_word = (
                _tr("livedock.status_active", "CANLI ({count})", "LIVE ({count})", count=1)
                if active
                else _tr("livedock.status_paused", "DURAKLATILDI ({count})", "PAUSED ({count})", count=1)
            )
            tip_lines = [display_label, status_word]
            if auto_ho:
                tip_lines.append(
                    _tr(
                        "live.auto_ho.watch_tip_on",
                        "Bu takipte Otomatik Hideout AÇIK: yeni eşya düştüğü anda otomatik Hideout'a gidilir",
                        "Auto-Hideout ON for this watch: teleports to Hideout automatically the instant a new item drops",
                    )
                )
            if price_hint:
                tip_lines.append(price_hint)
            if unread > 0:
                tip_lines.append(f"+{unread}")
            btn.setToolTip("\n".join(tip_lines))
            btn.clicked.connect(lambda _c=False, target_id=wid: self._on_watch_row_clicked(target_id))
            self.watches_list_lay.addWidget(btn)
            btn.show()

        extra = max(0, len(self._watches) - len(visible_slice))
        if extra > 0:
            more_btn = QPushButton(f"+{extra} …")
            more_btn.setObjectName("LiveWatchRowBtn")
            more_btn.setFixedHeight(20)
            more_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            more_btn.clicked.connect(self.open_live_window_requested.emit)
            self.watches_list_lay.addWidget(more_btn)
            more_btn.show()

    def _refresh_drops_box_visibility(self) -> None:
        count = len(self._drop_cards)
        self.drops_hdr_lbl.setText(
            _tr(
                "livedock.drops_hdr",
                "SON DÜŞENLER ({count})",
                "LATEST DROPS ({count})",
                count=count,
            )
        )
        self.empty_drops_lbl.setVisible(count == 0)
        self.drops_stack_wrap.setVisible(count > 0)
        self.btn_clear_drops.setVisible(count > 0)
        for card in self._drop_cards:
            card.refresh_content()

    def retranslate_ui(self) -> None:
        raw_title = _tr("livedock.title", "CANLI ARAMA", "LIVE SEARCH")
        self.setWindowTitle(f"PoE2 — {raw_title}")
        hdr_title = raw_title if raw_title.startswith("⚡") else f"⚡ {raw_title}"
        self.brand_title_lbl.ensurePolished()
        fm_hdr = QFontMetrics(self.brand_title_lbl.font())
        self.brand_title_lbl.setText(
            fm_hdr.elidedText(hdr_title, Qt.TextElideMode.ElideRight, 114)
        )

        drag_tip = _tr("dock.drag_tip", "Sürükleyerek taşıyın", "Drag to move")
        self.drag_grip.setToolTip(drag_tip)
        self.slim_grip.setToolTip(drag_tip)

        open_tip = _tr(
            "livedock.open_win_tip",
            "Tam Canlı Arama penceresini aç",
            "Open full Live Search window",
        )
        self.btn_open_live.setToolTip(open_tip)
        self.slim_open_btn.setToolTip(open_tip)

        close_tip = _tr(
            "livedock.close_tip",
            "Sol dikey minibarı gizle",
            "Hide left vertical mini-bar",
        )
        self.close_btn.setToolTip(close_tip)
        self.slim_close_btn.setToolTip(close_tip)

        self.btn_ack.setToolTip(
            _tr(
                "livedock.ack_tip",
                "Uyarı ışığını ve sesi sustur",
                "Dismiss alert glow and sound",
            )
        )
        self.empty_watches_lbl.setText(
            _tr("livedock.no_watches", "Aktif takip yok", "No active watches")
        )
        self.btn_add_watch.setText(
            _tr("livedock.add_watch_btn", "+ Takip Aç", "+ Open Watch")
        )
        self.btn_add_watch.setToolTip(open_tip)
        self.empty_drops_lbl.setText(
            _tr(
                "livedock.hideout_tip",
                "Satıcının sığınağına (Hideout) anında ışınlan",
                "Teleport directly to seller's Hideout",
            )
        )
        self.btn_clear_drops.setToolTip(
            _tr(
                "livedock.clear_drops_tip",
                "Düşen eşya kartlarını temizle",
                "Clear dropped item cards",
            )
        )

        self._refresh_sound_buttons()
        self._refresh_auto_hideout_buttons()
        self._rebuild_watches_list()
        self._refresh_poesessid_controls()
        self._refresh_drops_box_visibility()
        self._refresh_status_controls()
        self._fit_size()

    # ------------------------------------------------------------------
    # Etkileşim & ItemPreviewPopup Hover Yönetimi
    # ------------------------------------------------------------------
    def _on_sound_btn_clicked(self, checked: bool) -> None:
        self.set_sound_enabled(bool(checked))
        self.sound_toggled.emit(self._sound_enabled)

    def _on_auto_ho_btn_clicked(self, checked: bool) -> None:
        new_enabled = bool(checked)
        new_count = self._auto_hideout_count if new_enabled else 0
        self.set_auto_hideout_state(new_enabled, new_count)
        self.auto_hideout_toggled.emit(self._auto_hideout_enabled)

    def _on_collapse_btn_clicked(self) -> None:
        if self._collapsed and self._is_showing_expanded():
            # Currently auto-peeking while logically collapsed: acknowledge & return to slim strip
            self._peek_drops = False
            if self._unread_alert:
                self._user_acknowledge_alerts()
            else:
                self._fit_size()
            return
        self._peek_drops = False
        self.set_collapsed(True)

    def _on_slim_badge_clicked(self) -> None:
        if self._is_auth_warning_visible():
            self.renew_poesessid_requested.emit()
            return
        if self._drop_cards:
            self.set_collapsed(False)
            return
        self.open_live_window_requested.emit()

    def _on_watch_row_clicked(self, watch_id: str) -> None:
        if self._unread_alert:
            self._user_acknowledge_alerts()
        if watch_id:
            self.open_watch_requested.emit(watch_id)
        else:
            self.open_live_window_requested.emit()

    def _on_card_hideout_clicked(self, listing: object) -> None:
        was_unread = self._unread_alert
        self._set_unread_state(False)
        if was_unread:
            self.acknowledge_alerts_requested.emit()
        self.hideout_requested.emit(listing)

    def _on_card_open_url_clicked(self, url: str) -> None:
        if self._unread_alert:
            self._user_acknowledge_alerts()
        if url:
            self.open_url_requested.emit(url)

    def _on_clear_drops_clicked(self) -> None:
        was_unread = self._unread_alert
        self.clear_drops()
        if was_unread:
            self.acknowledge_alerts_requested.emit()

    def _ensure_preview_popup(self) -> ItemPreviewPopup:
        if self._preview_popup is None:
            self._preview_popup = ItemPreviewPopup()
        return self._preview_popup

    def _on_card_hover_entered(self, card_obj: object) -> None:
        if not isinstance(card_obj, _VerticalDropCard):
            return
        listing = card_obj.listing
        parsed = _extract_parsed_item(listing)
        if parsed is None:
            return
        self._hovered_card = card_obj
        popup = self._ensure_preview_popup()

        dock_tl = self.mapToGlobal(QPoint(0, 0))
        card_tl = card_obj.mapToGlobal(QPoint(0, 0))
        anchor_rect = QRect(dock_tl.x(), card_tl.y(), self.width(), card_obj.height())

        if isinstance(listing, TradeListing):
            target_listing = (
                listing if listing.parsed_item is not None else replace(listing, parsed_item=parsed)
            )
            popup.show_for_listing(target_listing, anchor_rect, prefer_left=False)
        else:
            slot_title = card_obj.watch_label or str(getattr(listing, "item_name", "") or "Live")
            popup.show_for_item(parsed, slot_title, anchor_rect, prefer_left=False)

    def _on_card_hover_left(self, card_obj: object) -> None:
        if self._hovered_card is None or self._hovered_card is card_obj:
            self._hide_item_preview()

    def _hide_item_preview(self) -> None:
        self._hovered_card = None
        if self._preview_popup is not None:
            self._preview_popup.hide_preview()

    # ------------------------------------------------------------------
    # Çerçevesiz Sürükleme & Pencere Yaşam Döngüsü
    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._hide_item_preview()
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._moved_during_drag = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_offset
            self.move(target)
            self._moved_during_drag = True
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        was_moved = self._moved_during_drag
        self._drag_offset = None
        self._moved_during_drag = False
        if was_moved:
            cx, cy = self._clamp_to_screen(int(self.x()), int(self.y()))
            if (cx, cy) != (int(self.x()), int(self.y())):
                self.move(cx, cy)
            self.position_changed.emit(int(self.x()), int(self.y()))
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        self._hide_item_preview()
        if self._alert_timer.isActive():
            self._alert_timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._alert_timer.isActive():
            self._alert_timer.stop()
        self._hide_item_preview()
        if self._preview_popup is not None:
            self._preview_popup.close()
            self._preview_popup = None
        super().closeEvent(event)

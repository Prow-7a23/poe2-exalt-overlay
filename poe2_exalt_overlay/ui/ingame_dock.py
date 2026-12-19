"""Path of Exile 2 oyun içi sürüklenebilir hızlı erişim çubuğu (Floating Mini Bar)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..i18n import t
from .theme import create_exalt_icon


class IngameDockWidget(QWidget):
    """Oyun üzerinde sabit duran, tek tıkla sekmeleri açan ve daraltılabilen mini çubuk."""

    tab_requested = Signal(int)  # 0=Piyasa, 1=Dükkanım, 2=Yükseltme Bul, 3=Craft Önerisi, 4=RegEx
    toggle_dashboard_requested = Signal()
    quick_reply_requested = Signal(str)
    position_changed = Signal(int, int)

    def __init__(self, hotkey_label: str = "F9", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hotkey_label = hotkey_label or "F9"
        self._collapsed = False
        self._replies_enabled = False
        self._replies_open = False
        self._reply_presets: list[str] = []
        self._hud_enabled = True
        self._hud_div_rate: float = 0.0
        self._hud_map_timer: str = ""
        self._hud_maps_hr: float | None = None
        self._hud_last_sale: str = ""
        self._drag_offset: QPoint | None = None
        self._moved_during_drag = False

        self.setWindowTitle(t("dock.title"))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._build_ui()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(2, 2, 2, 2)
        outer.setSpacing(0)

        self.root = QFrame()
        self.root.setObjectName("DockRoot")
        self.root.setStyleSheet(
            "QFrame#DockRoot {"
            "  background-color: rgba(14, 17, 25, 234);"
            "  border: 1px solid #9D7A2F;"
            "  border-radius: 9px;"
            "}"
            "QWidget#DockDragHandle, QWidget#DockButtonsWrap, QWidget#DockRepliesWrap, QWidget#DockHudWrap {"
            "  background: transparent;"
            "}"
            "QLabel#DockHudChip {"
            "  background-color: #121723;"
            "  border: 1px solid #2B344B;"
            "  border-radius: 4px;"
            "  color: #D5DCEB;"
            "  font-size: 10px;"
            "  font-weight: 600;"
            "  padding: 1px 6px;"
            "}"
            "QLabel#DockHudChipDiv {"
            "  background-color: #201A0F;"
            "  border: 1px solid #6E5623;"
            "  border-radius: 4px;"
            "  color: #F3CA63;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 1px 6px;"
            "}"
            "QLabel#DockHudChipSale {"
            "  background-color: #10241A;"
            "  border: 1px solid #256447;"
            "  border-radius: 4px;"
            "  color: #5CE09B;"
            "  font-size: 10px;"
            "  font-weight: 700;"
            "  padding: 1px 6px;"
            "}"
            "QFrame#DockRoot QPushButton {"
            "  background-color: #1A2030;"
            "  border: 1px solid #2D364D;"
            "  border-radius: 5px;"
            "  color: #D9DFEE;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 2px 9px;"
            "}"
            "QFrame#DockRoot QPushButton:hover {"
            "  background-color: #252E44;"
            "  border-color: #C89B3C;"
            "  color: #F5E8C4;"
            "}"
            "QFrame#DockRoot QPushButton:checked {"
            "  background-color: #2E2514;"
            "  border-color: #C89B3C;"
            "  color: #F5CF76;"
            "}"
            "QFrame#DockRoot QPushButton#DockCollapseBtn {"
            "  background-color: #151926;"
            "  border: 1px solid #353F5A;"
            "  color: #F3CA63;"
            "  font-weight: 700;"
            "  padding: 2px 6px;"
            "}"
            "QFrame#DockRoot QPushButton#QuickReplyChip {"
            "  background-color: #182030;"
            "  border: 1px solid #35425E;"
            "  border-radius: 4px;"
            "  color: #DCE5F5;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 2px 7px;"
            "}"
            "QFrame#DockRoot QPushButton#QuickReplyChip:hover {"
            "  background-color: #282315;"
            "  border-color: #E6B84C;"
            "  color: #FBE18D;"
            "}"
        )
        outer.addWidget(self.root)

        root_v = QVBoxLayout(self.root)
        root_v.setContentsMargins(8, 4, 8, 4)
        root_v.setSpacing(4)

        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)

        # Sürükleme tutamacı (ikon + başlık)
        self.drag_handle = QWidget()
        self.drag_handle.setObjectName("DockDragHandle")
        self.drag_handle.setCursor(Qt.CursorShape.SizeAllCursor)
        dh_lay = QHBoxLayout(self.drag_handle)
        dh_lay.setContentsMargins(0, 0, 2, 0)
        dh_lay.setSpacing(5)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(create_exalt_icon(18).pixmap(18, 18))
        self.icon_lbl.setStyleSheet("background:transparent;")
        dh_lay.addWidget(self.icon_lbl)

        self.brand_lbl = QLabel("PoE2")
        self.brand_lbl.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
        dh_lay.addWidget(self.brand_lbl)
        lay.addWidget(self.drag_handle)

        # Daraltılabilir buton konteyneri
        self.buttons_wrap = QWidget()
        self.buttons_wrap.setObjectName("DockButtonsWrap")
        btn_lay = QHBoxLayout(self.buttons_wrap)
        btn_lay.setContentsMargins(0, 0, 0, 0)
        btn_lay.setSpacing(4)

        self.btn_market = QPushButton(t("dock.btn.market"))
        self.btn_market.setFixedHeight(24)
        self.btn_market.clicked.connect(lambda: self.tab_requested.emit(0))
        btn_lay.addWidget(self.btn_market)

        self.btn_shop = QPushButton(t("dock.btn.shop"))
        self.btn_shop.setFixedHeight(24)
        self.btn_shop.clicked.connect(lambda: self.tab_requested.emit(1))
        btn_lay.addWidget(self.btn_shop)

        self.btn_upgrade = QPushButton(t("dock.btn.upgrade"))
        self.btn_upgrade.setFixedHeight(24)
        self.btn_upgrade.clicked.connect(lambda: self.tab_requested.emit(2))
        btn_lay.addWidget(self.btn_upgrade)

        self.btn_craft = QPushButton(t("dock.btn.craft"))
        self.btn_craft.setFixedHeight(24)
        self.btn_craft.clicked.connect(lambda: self.tab_requested.emit(3))
        btn_lay.addWidget(self.btn_craft)

        self.btn_regex = QPushButton(t("dock.btn.regex"))
        self.btn_regex.setFixedHeight(24)
        self.btn_regex.clicked.connect(lambda: self.tab_requested.emit(4))
        btn_lay.addWidget(self.btn_regex)

        self.btn_replies = QPushButton(t("dock.btn.replies"))
        self.btn_replies.setFixedHeight(24)
        self.btn_replies.setCheckable(True)
        self.btn_replies.toggled.connect(self._on_replies_toggled)
        self.btn_replies.setVisible(False)
        btn_lay.addWidget(self.btn_replies)

        self.btn_toggle_panel = QPushButton(self._hotkey_label)
        self.btn_toggle_panel.setObjectName("DockToggleBtn")
        self.btn_toggle_panel.setFixedHeight(24)
        self.btn_toggle_panel.setStyleSheet(
            "QPushButton {"
            "  background-color: #B98B2E;"
            "  border: 1px solid #E6B84C;"
            "  border-radius: 5px;"
            "  color: #0C0E14;"
            "  font-size: 11px;"
            "  font-weight: 700;"
            "  padding: 2px 9px;"
            "}"
            "QPushButton:hover {"
            "  background-color: #D4A43C;"
            "  border-color: #FFE082;"
            "}"
        )
        self.btn_toggle_panel.clicked.connect(self.toggle_dashboard_requested.emit)
        btn_lay.addWidget(self.btn_toggle_panel)

        lay.addWidget(self.buttons_wrap)

        self.btn_collapse = QPushButton("«")
        self.btn_collapse.setObjectName("DockCollapseBtn")
        self.btn_collapse.setFixedHeight(24)
        self.btn_collapse.setFixedWidth(26)
        self.btn_collapse.clicked.connect(self.toggle_collapsed)
        lay.addWidget(self.btn_collapse)
        root_v.addLayout(lay)

        # Faz 2: Opsiyonel Kompakt Oturum Mini-HUD Çipleri
        self.hud_wrap = QWidget()
        self.hud_wrap.setObjectName("DockHudWrap")
        hud_lay = QHBoxLayout(self.hud_wrap)
        hud_lay.setContentsMargins(0, 1, 0, 0)
        hud_lay.setSpacing(4)

        self.hud_div_lbl = QLabel("")
        self.hud_div_lbl.setObjectName("DockHudChipDiv")
        self.hud_div_lbl.setFixedHeight(19)
        self.hud_div_lbl.setVisible(False)
        hud_lay.addWidget(self.hud_div_lbl)

        self.hud_map_lbl = QLabel("")
        self.hud_map_lbl.setObjectName("DockHudChip")
        self.hud_map_lbl.setFixedHeight(19)
        self.hud_map_lbl.setVisible(False)
        hud_lay.addWidget(self.hud_map_lbl)

        self.hud_rate_lbl = QLabel("")
        self.hud_rate_lbl.setObjectName("DockHudChip")
        self.hud_rate_lbl.setFixedHeight(19)
        self.hud_rate_lbl.setVisible(False)
        hud_lay.addWidget(self.hud_rate_lbl)

        self.hud_sale_lbl = QLabel("")
        self.hud_sale_lbl.setObjectName("DockHudChipSale")
        self.hud_sale_lbl.setFixedHeight(19)
        self.hud_sale_lbl.setVisible(False)
        hud_lay.addWidget(self.hud_sale_lbl)
        hud_lay.addStretch(1)
        self.hud_wrap.setVisible(False)
        root_v.addWidget(self.hud_wrap)

        # ToS onaylı (varsayılan kapalı) Hızlı Sohbet Yanıt şeridi
        self.replies_wrap = QWidget()
        self.replies_wrap.setObjectName("DockRepliesWrap")
        self.replies_lay = QHBoxLayout(self.replies_wrap)
        self.replies_lay.setContentsMargins(0, 2, 0, 0)
        self.replies_lay.setSpacing(4)
        self.replies_wrap.setVisible(False)
        root_v.addWidget(self.replies_wrap)

    def _fit_size(self) -> None:
        for wrap in (self.hud_wrap, self.replies_wrap, self.buttons_wrap, self.root):
            if wrap.layout() is not None:
                wrap.layout().invalidate()
                wrap.layout().activate()
        if self.layout() is not None:
            self.layout().invalidate()
            self.layout().activate()
        self.root.adjustSize()
        self.adjustSize()
        hint = self.sizeHint()
        if hint.isValid():
            self.resize(hint)

    def _refresh_hud_visibility(self) -> None:
        any_chip = False
        if self._hud_div_rate > 0:
            self.hud_div_lbl.setText(f"1 Div = {self._hud_div_rate:.0f} Ex")
            self.hud_div_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_div_lbl.setVisible(False)

        if self._hud_map_timer:
            self.hud_map_lbl.setText(t("dock.hud.map", time=self._hud_map_timer))
            self.hud_map_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_map_lbl.setVisible(False)

        if self._hud_maps_hr is not None and self._hud_maps_hr > 0:
            self.hud_rate_lbl.setText(t("dock.hud.maps_hr", val=f"{self._hud_maps_hr:.1f}"))
            self.hud_rate_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_rate_lbl.setVisible(False)

        if self._hud_last_sale:
            self.hud_sale_lbl.setText(t("dock.hud.sale", val=self._hud_last_sale))
            self.hud_sale_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_sale_lbl.setVisible(False)

        self.hud_wrap.setVisible(self._hud_enabled and not self._collapsed and any_chip)

    def set_hud_enabled(self, enabled: bool) -> None:
        self._hud_enabled = bool(enabled)
        self._refresh_hud_visibility()
        self._fit_size()

    def update_hud_telemetry(
        self,
        div_rate: float = 0.0,
        map_timer_text: str = "",
        maps_per_hr: float | None = None,
        last_sale_text: str = "",
    ) -> None:
        self._hud_div_rate = max(0.0, float(div_rate or 0.0))
        self._hud_map_timer = (map_timer_text or "").strip()
        self._hud_maps_hr = float(maps_per_hr) if maps_per_hr is not None else None
        self._hud_last_sale = (last_sale_text or "").strip()
        self._refresh_hud_visibility()
        self._fit_size()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(t("dock.title"))
        self.drag_handle.setToolTip(t("dock.drag_tip"))
        self.btn_market.setText(t("dock.btn.market"))
        self.btn_market.setToolTip(t("dock.tip.market"))
        self.btn_shop.setText(t("dock.btn.shop"))
        self.btn_shop.setToolTip(t("dock.tip.shop"))
        self.btn_upgrade.setText(t("dock.btn.upgrade"))
        self.btn_upgrade.setToolTip(t("dock.tip.upgrade"))
        self.btn_craft.setText(t("dock.btn.craft"))
        self.btn_craft.setToolTip(t("dock.tip.craft"))
        self.btn_regex.setText(t("dock.btn.regex"))
        self.btn_regex.setToolTip(t("dock.tip.regex"))
        self.btn_replies.setText(t("dock.btn.replies"))
        self.btn_replies.setToolTip(
            t("dock.tip.replies") if self._replies_enabled else t("dock.replies_off")
        )
        self.btn_collapse.setToolTip(t("dock.tip.collapse"))
        self.set_hotkey_label(self._hotkey_label)
        self._refresh_hud_visibility()
        self._fit_size()

    def _on_replies_toggled(self, checked: bool) -> None:
        self._replies_open = bool(checked) and self._replies_enabled
        self.replies_wrap.setVisible(self._replies_open and not self._collapsed and bool(self._reply_presets))
        self._fit_size()

    def set_quick_replies(self, enabled: bool, presets: list[str] | None = None) -> None:
        self._replies_enabled = bool(enabled)
        cleaned: list[str] = []
        for raw in (presets or []):
            s = str(raw).replace("\r", " ").replace("\n", " ").strip()
            if s:
                cleaned.append(s[:250])
        self._reply_presets = cleaned[:10]

        while self.replies_lay.count():
            item = self.replies_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for text in self._reply_presets:
            chip = QPushButton(text)
            chip.setObjectName("QuickReplyChip")
            chip.setFixedHeight(22)
            chip.setToolTip(text)
            chip.clicked.connect(lambda _chk=False, msg=text: self._emit_quick_reply(msg))
            self.replies_lay.addWidget(chip)
        self.replies_lay.addStretch(1)

        show_btn = self._replies_enabled and bool(self._reply_presets)
        self.btn_replies.setVisible(show_btn)
        if not show_btn:
            self.btn_replies.blockSignals(True)
            self.btn_replies.setChecked(False)
            self.btn_replies.blockSignals(False)
            self._replies_open = False
        self.btn_replies.setToolTip(
            t("dock.tip.replies") if self._replies_enabled else t("dock.replies_off")
        )
        self.replies_wrap.setVisible(self._replies_enabled and self._replies_open and not self._collapsed and bool(self._reply_presets))
        self._fit_size()

    def _emit_quick_reply(self, text: str) -> None:
        if self._replies_enabled and text.strip():
            self.quick_reply_requested.emit(text)

    def set_hotkey_label(self, hotkey: str) -> None:
        cleaned = (hotkey or "F9").strip() or "F9"
        self._hotkey_label = cleaned
        self.btn_toggle_panel.setText(cleaned)
        self.btn_toggle_panel.setToolTip(t("dock.tip.toggle_panel", hotkey=cleaned))

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self.buttons_wrap.setVisible(not self._collapsed)
        self._refresh_hud_visibility()
        self.replies_wrap.setVisible(
            not self._collapsed and self._replies_enabled and self._replies_open and bool(self._reply_presets)
        )
        self.btn_collapse.setText("»" if self._collapsed else "«")
        self._fit_size()

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def position_default(self) -> None:
        screen = QGuiApplication.primaryScreen()
        self.layout().activate()
        self.adjustSize()
        if not screen:
            self.move(320, 8)
            return
        avail = screen.availableGeometry()
        x = avail.left() + max(8, (avail.width() - self.width()) // 2)
        y = avail.top() + 8
        self.move(x, y)

    def restore_position(self, pos: list[int] | tuple[int, int] | None) -> None:
        self.layout().activate()
        self.adjustSize()
        if not isinstance(pos, (list, tuple)) or len(pos) != 2:
            self.position_default()
            return
        try:
            x = int(pos[0])
            y = int(pos[1])
        except (TypeError, ValueError):
            self.position_default()
            return
        pt = QPoint(x, y)
        screen = QGuiApplication.screenAt(pt) or QGuiApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            x = max(avail.left(), min(x, avail.right() - max(40, self.width())))
            y = max(avail.top(), min(y, avail.bottom() - max(30, self.height())))
        self.move(x, y)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._moved_during_drag = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_offset
            self.move(target)
            self._moved_during_drag = True
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        was_moved = self._moved_during_drag
        self._drag_offset = None
        self._moved_during_drag = False
        if was_moved:
            self.position_changed.emit(int(self.x()), int(self.y()))
            event.accept()
            return
        super().mouseReleaseEvent(event)

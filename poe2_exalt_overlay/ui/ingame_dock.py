"""Path of Exile 2 oyun içi sürüklenebilir hızlı erişim çubuğu (Floating Mini Bar)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QGuiApplication,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..config import DEFAULT_DOCK_VISIBLE_TABS, DOCK_TAB_KEYS
from ..config import get_display_currency
from ..i18n import t
from .theme import create_exalt_icon


def _create_left_sidebar_dock_icon(checked: bool, size: int = 14) -> QIcon:
    """Draw a crisp 14x14 (1x + 2x HiDPI) left vertical sidebar dock icon without font dependencies."""
    frame_color = QColor("#c8a86b") if checked else QColor("#8a8694")
    strip_color = QColor("#2ecc71") if checked else QColor("#6c6878")
    bg_color = QColor("#0B1119") if checked else QColor("#0E131D")

    icon = QIcon()
    for dpr in (1.0, 2.0):
        px = max(12, int(round(size * dpr)))
        pm = QPixmap(px, px)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        s = float(size)
        outer_rect = QRectF(1.0, 1.75, s - 2.0, s - 3.5)
        radius = 2.0

        outer_path = QPainterPath()
        outer_path.addRoundedRect(outer_rect, radius, radius)

        # Right viewport dark backdrop
        painter.fillPath(outer_path, bg_color)

        # Left filled vertical sidebar strip clipped cleanly to rounded outer corners
        strip_w = round((s - 2.0) * 0.37, 2)  # ~4.45px inside 12px frame
        painter.save()
        painter.setClipPath(outer_path)
        painter.fillRect(QRectF(outer_rect.left(), outer_rect.top(), strip_w, outer_rect.height()), strip_color)
        if checked:
            # Subtle warm gold top header pip on the active left vertical dock strip
            painter.fillRect(
                QRectF(outer_rect.left(), outer_rect.top(), strip_w, 2.1),
                QColor("#f5b041"),
            )
        painter.restore()

        # Vertical sidebar divider + rounded outer frame
        div_x = outer_rect.left() + strip_w
        div_pen = QPen(frame_color, 1.05)
        painter.setPen(div_pen)
        painter.drawLine(
            QPointF(div_x, outer_rect.top() + 0.4),
            QPointF(div_x, outer_rect.bottom() - 0.4),
        )

        frame_pen = QPen(frame_color, 1.25)
        painter.setPen(frame_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(outer_rect, radius, radius)
        painter.end()

        icon.addPixmap(pm)
    return icon


class IngameDockWidget(QWidget):
    """Oyun üzerinde sabit duran, tek tıkla sekmeleri açan ve daraltılabilen mini çubuk."""

    # 0=Piyasa, 1=Dükkanım, 2=Yükseltme Bul, 3=Craft, 4=RegEx, 5=Oturum, 6=Build, 7=Oyun Sonu, 8=Ascendancy
    tab_requested = Signal(int)
    watcher_requested = Signal()
    live_search_clicked = Signal()
    live_quick_hideout_requested = Signal(object)
    toggle_live_vertical_dock_requested = Signal()
    maintenance_clicked = Signal()
    cheatsheet_requested = Signal()
    toggle_dashboard_requested = Signal()
    quick_reply_requested = Signal(str)
    position_changed = Signal(int, int)

    def __init__(self, hotkey_label: str = "F9", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hotkey_label = hotkey_label or "F9"
        self._collapsed = False
        self._dock_opacity: float = 0.93
        self._visible_tab_keys: set[str] = set(DEFAULT_DOCK_VISIBLE_TABS)
        self._tab_buttons: dict[str, QPushButton] = {}
        self._replies_enabled = False
        self._replies_open = False
        self._reply_presets: list[str] = []
        self._hud_enabled = True
        self._show_char = True
        self._show_chaos = True
        self._show_zone = True
        self._show_deaths = True
        self._show_build = True
        self._char_name: str = ""
        self._char_level: int = 0
        self._char_class: str = ""
        self._hud_div_rate: float = 0.0
        self._hud_chaos_rate: float = 0.0
        self._hud_map_timer: str = ""
        self._hud_zone_state: str = ""
        self._hud_maps_hr: float | None = None
        self._hud_hideout_pct: float | None = None
        self._hud_deaths: int | None = None
        self._hud_div_hr: float | None = None
        self._hud_last_sale: str = ""
        self._hud_build_ok: bool | None = None
        self._hud_watcher_hits: int = 0
        self._live_active_count: int = 0
        self._live_unread_count: int = 0
        self._live_latest_listing: object | None = None
        self._live_vdock_enabled: bool = True
        self._live_alert_pulse_on: bool = False
        self._reduced_motion: bool = False
        self._live_alert_timer = QTimer(self)
        self._live_alert_timer.setInterval(420)
        self._live_alert_timer.timeout.connect(self._on_live_alert_pulse_tick)
        self._maintenance_active: bool = False
        self._maintenance_summary: str = ""
        self._maintenance_minutes: int | None = None
        self._maintenance_url: str = ""
        self._drag_offset: QPoint | None = None
        self._moved_during_drag = False

        self.setWindowTitle(t("dock.title"))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._build_ui()
        self.retranslate_ui()

    def _make_hud_chip(self, object_name: str, on_click) -> QPushButton:
        btn = QPushButton("")
        btn.setObjectName(object_name)
        btn.setFixedHeight(20)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setVisible(False)
        btn.clicked.connect(on_click)
        return btn

    def _build_root_stylesheet(self) -> str:
        bg_alpha = max(95, min(248, int(round(252 * self._dock_opacity))))
        return (
            "QFrame#DockRoot {"
            f"  background-color: rgba(14, 17, 25, {bg_alpha});"
            "  border: 1px solid #9D7A2F;"
            "  border-radius: 8px;"
            "}"
            "QWidget#DockDragHandle, QWidget#DockButtonsWrap, QWidget#DockCollapsedLiveWrap, QWidget#DockRepliesWrap, QWidget#DockHudWrap {"
            "  background: transparent;"
            "}"
            "QFrame#DockRoot QPushButton {"
            "  background-color: #1A2030;"
            "  border: 1px solid #2D364D;"
            "  border-radius: 5px;"
            "  color: #D9DFEE;"
            "  font-size: 11px;"
            "  font-weight: 600;"
            "  padding: 1px 7px;"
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
            "  padding: 1px 5px;"
            "}"
            "QFrame#DockRoot QPushButton#DockCheatBtn {"
            "  background-color: #151A28;"
            "  border: 1px solid #3B4662;"
            "  color: #D6B463;"
            "  font-size: 11px;"
            "  font-weight: 700;"
            "  padding: 0px;"
            "}"
            "QFrame#DockRoot QPushButton#DockCheatBtn:hover {"
            "  background-color: #2A2315;"
            "  border-color: #E6B84C;"
            "  color: #FFE082;"
            "}"
            "QFrame#DockRoot[alertState=\"unread\"] {"
            "  background-color: rgba(38, 18, 9, 244);"
            "  border: 1px solid #FF8C1A;"
            "}"
            "QFrame#DockRoot[alertState=\"unread\"][alertPulse=\"on\"] {"
            "  background-color: rgba(68, 28, 10, 248);"
            "  border: 1px solid #FFE066;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChip,"
            "QFrame#DockRoot QPushButton#DockHudChipMuted,"
            "QFrame#DockRoot QPushButton#DockHudChipChar,"
            "QFrame#DockRoot QPushButton#DockHudChipDiv,"
            "QFrame#DockRoot QPushButton#DockHudChipChaos,"
            "QFrame#DockRoot QPushButton#DockHudChipSale,"
            "QFrame#DockRoot QPushButton#DockHudChipOk,"
            "QFrame#DockRoot QPushButton#DockHudChipAlert,"
            "QFrame#DockRoot QPushButton#DockHudChipWatcher,"
            "QFrame#DockRoot QPushButton#DockMaintPill,"
            "QFrame#DockRoot QPushButton#DockLivePillIdle,"
            "QFrame#DockRoot QPushButton#DockLivePillActive,"
            "QFrame#DockRoot QPushButton#DockLivePillUnread,"
            "QFrame#DockRoot QPushButton#DockLiveQuickHoBtn {"
            "  border-radius: 4px;"
            "  font-size: 10px;"
            "  padding: 0px 6px;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChipChar {"
            "  background-color: #192416;"
            "  border: 1px solid #5E8E3E;"
            "  color: #CCF7A0;"
            "  font-weight: 700;"
            "}"
            "QFrame#DockRoot QPushButton#DockMaintPill {"
            "  background-color: #3A1217;"
            "  border: 1px solid #D94654;"
            "  color: #FFD5D9;"
            "  font-weight: 700;"
            "}"
            "QFrame#DockRoot QPushButton#DockMaintPill:hover {"
            "  background-color: #541B22;"
            "  border-color: #FF9DA5;"
            "  color: #FFFFFF;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChip {"
            "  background-color: #141A28;"
            "  border: 1px solid #2E3852;"
            "  color: #D7DFEF;"
            "  font-weight: 600;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChipMuted {"
            "  background-color: #121622;"
            "  border: 1px solid #252E44;"
            "  color: #93A0BA;"
            "  font-weight: 600;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChipDiv {"
            "  background-color: #241C0E;"
            "  border: 1px solid #8D6C27;"
            "  color: #F6D06B;"
            "  font-weight: 700;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChipChaos {"
            "  background-color: #1E1A11;"
            "  border: 1px solid #5F4C24;"
            "  color: #DFC078;"
            "  font-weight: 600;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChipSale,"
            "QFrame#DockRoot QPushButton#DockHudChipOk {"
            "  background-color: #0F241A;"
            "  border: 1px solid #266A4B;"
            "  color: #5CE09B;"
            "  font-weight: 700;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChipAlert {"
            "  background-color: #2C1518;"
            "  border: 1px solid #913842;"
            "  color: #FF808B;"
            "  font-weight: 700;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChipWatcher {"
            "  background-color: #11232C;"
            "  border: 1px solid #2E7E96;"
            "  color: #6CE5FF;"
            "  font-weight: 700;"
            "}"
            "QFrame#DockRoot QPushButton#DockLivePillIdle {"
            "  background-color: #141925;"
            "  border: 1px solid #3A4256;"
            "  color: #9DA7BE;"
            "  font-weight: 600;"
            "}"
            "QFrame#DockRoot QPushButton#DockLivePillActive {"
            "  background-color: #10241B;"
            "  border: 1px solid #2D6E52;"
            "  color: #6EE7A8;"
            "  font-weight: 600;"
            "}"
            "QFrame#DockRoot QPushButton#DockLivePillUnread {"
            "  background-color: #7A2E0E;"
            "  border: 1px solid #FF9F1C;"
            "  color: #FFE9A8;"
            "  font-weight: 700;"
            "}"
            "QFrame#DockRoot QPushButton#DockLivePillUnread[alertPulse=\"on\"] {"
            "  background-color: #FF8C1A;"
            "  border: 1px solid #FFF5C0;"
            "  color: #140A02;"
            "  font-weight: 800;"
            "}"
            "QFrame#DockRoot QPushButton#DockLiveQuickHoBtn {"
            "  background-color: #2B2414;"
            "  border: 1px solid #F3CA63;"
            "  color: #F3CA63;"
            "  font-weight: 700;"
            "  padding: 0px 7px;"
            "}"
            "QFrame#DockRoot QPushButton#DockLiveQuickHoBtn[alertPulse=\"on\"] {"
            "  background-color: #F3CA63;"
            "  border: 1px solid #FFF7CC;"
            "  color: #140B02;"
            "}"
            "QFrame#DockRoot QPushButton#DockHudChip:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipMuted:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipChar:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipDiv:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipChaos:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipSale:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipOk:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipAlert:hover,"
            "QFrame#DockRoot QPushButton#DockHudChipWatcher:hover,"
            "QFrame#DockRoot QPushButton#DockLivePillIdle:hover,"
            "QFrame#DockRoot QPushButton#DockLivePillActive:hover {"
            "  border-color: #E6B84C;"
            "  color: #FFF2C9;"
            "}"
            "QFrame#DockRoot QPushButton#DockLivePillUnread:hover {"
            "  background-color: #B84714;"
            "  border-color: #FFF0A6;"
            "  color: #FFFFFF;"
            "}"
            "QFrame#DockRoot QPushButton#DockLiveQuickHoBtn:hover {"
            "  background-color: #3D321A;"
            "  border-color: #FFE082;"
            "  color: #FFF2C9;"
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

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(2, 2, 2, 2)
        outer.setSpacing(0)

        self.root = QFrame()
        self.root.setObjectName("DockRoot")
        self.root.setStyleSheet(self._build_root_stylesheet())
        self.setWindowOpacity(self._dock_opacity)
        outer.addWidget(self.root)

        root_v = QVBoxLayout(self.root)
        root_v.setContentsMargins(7, 3, 7, 4)
        root_v.setSpacing(3)

        lay = QHBoxLayout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self._top_row_lay = lay

        # Sürükleme tutamacı (ikon + başlık)
        self.drag_handle = QWidget()
        self.drag_handle.setObjectName("DockDragHandle")
        self.drag_handle.setCursor(Qt.CursorShape.SizeAllCursor)
        dh_lay = QHBoxLayout(self.drag_handle)
        dh_lay.setContentsMargins(0, 0, 2, 0)
        dh_lay.setSpacing(4)

        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(create_exalt_icon(17).pixmap(17, 17))
        self.icon_lbl.setStyleSheet("background:transparent;")
        dh_lay.addWidget(self.icon_lbl)

        self.brand_lbl = QLabel("PoE2")
        self.brand_lbl.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
        dh_lay.addWidget(self.brand_lbl)
        dh_lay.addStretch(1)
        lay.addWidget(self.drag_handle, 1)

        # Daraltılabilir buton konteyneri (kullanıcı hangi sekmelerin görüneceğini seçebilir)
        self.buttons_wrap = QWidget()
        self.buttons_wrap.setObjectName("DockButtonsWrap")
        btn_lay = QHBoxLayout(self.buttons_wrap)
        btn_lay.setContentsMargins(0, 0, 0, 0)
        btn_lay.setSpacing(3)

        def _make_tab_btn(key: str, code: int) -> QPushButton:
            b = QPushButton()
            b.setFixedHeight(22)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, target=code: self.tab_requested.emit(target))
            btn_lay.addWidget(b)
            self._tab_buttons[key] = b
            return b

        self.btn_market = _make_tab_btn("market", 0)
        self.btn_shop = _make_tab_btn("shop", 1)
        self.btn_upgrade = _make_tab_btn("upgrade", 2)
        self.btn_build = _make_tab_btn("build", 6)
        self.btn_craft = _make_tab_btn("craft", 3)
        self.btn_endgame = _make_tab_btn("endgame", 7)
        self.btn_ascendancy = _make_tab_btn("ascendancy", 8)
        self.btn_regex = _make_tab_btn("regex", 4)
        self.btn_session = _make_tab_btn("session", 5)
        self._apply_tab_button_visibility()

        self.btn_replies = QPushButton(t("dock.btn.replies"))
        self.btn_replies.setFixedHeight(22)
        self.btn_replies.setCheckable(True)
        self.btn_replies.toggled.connect(self._on_replies_toggled)
        self.btn_replies.setVisible(False)
        btn_lay.addWidget(self.btn_replies)

        self.btn_cheat = QPushButton(t("dock.btn.cheat"))
        self.btn_cheat.setObjectName("DockCheatBtn")
        self.btn_cheat.setFixedSize(22, 22)
        self.btn_cheat.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_cheat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cheat.clicked.connect(self.cheatsheet_requested.emit)
        btn_lay.addWidget(self.btn_cheat)

        self.btn_toggle_panel = QPushButton(self._hotkey_label)
        self.btn_toggle_panel.setObjectName("DockToggleBtn")
        self.btn_toggle_panel.setFixedHeight(22)
        self.btn_toggle_panel.setStyleSheet(
            "QPushButton {"
            "  background-color: #B98B2E;"
            "  border: 1px solid #E6B84C;"
            "  border-radius: 5px;"
            "  color: #0C0E14;"
            "  font-size: 11px;"
            "  font-weight: 700;"
            "  padding: 1px 8px;"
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
        self.btn_collapse.setFixedHeight(22)
        self.btn_collapse.setFixedWidth(24)
        self.btn_collapse.clicked.connect(self.toggle_collapsed)
        lay.addWidget(self.btn_collapse)
        root_v.addLayout(lay)

        # Daraltılmış mini mod ([PoE2 »]) altında her zaman erişilebilir kompakt Canlı + Hideout şeridi
        self.collapsed_live_wrap = QWidget()
        self.collapsed_live_wrap.setObjectName("DockCollapsedLiveWrap")
        cl_lay = QHBoxLayout(self.collapsed_live_wrap)
        cl_lay.setContentsMargins(0, 1, 0, 0)
        cl_lay.setSpacing(4)
        self._collapsed_live_lay = cl_lay

        self.collapsed_maint_btn = self._make_hud_chip("DockMaintPill", self.maintenance_clicked.emit)
        cl_lay.addWidget(self.collapsed_maint_btn)

        self.collapsed_live_btn = self._make_hud_chip("DockLivePillIdle", self.live_search_clicked.emit)
        cl_lay.addWidget(self.collapsed_live_btn)

        self.collapsed_ho_btn = self._make_hud_chip(
            "DockLiveQuickHoBtn", self._emit_live_quick_hideout
        )
        cl_lay.addWidget(self.collapsed_ho_btn)
        cl_lay.addStretch(1)
        self.collapsed_live_wrap.setVisible(False)
        root_v.addWidget(self.collapsed_live_wrap)

        # Zengin, tıklanabilir Mini-HUD Telemetri Satırı (Kar. Adı (lvl) | 1 Div = ... | ...)
        self.hud_wrap = QWidget()
        self.hud_wrap.setObjectName("DockHudWrap")
        hud_lay = QHBoxLayout(self.hud_wrap)
        hud_lay.setContentsMargins(0, 1, 0, 0)
        hud_lay.setSpacing(4)
        self._hud_lay = hud_lay

        self.hud_maint_btn = self._make_hud_chip("DockMaintPill", self.maintenance_clicked.emit)
        hud_lay.addWidget(self.hud_maint_btn)

        self.hud_char_lbl = self._make_hud_chip("DockHudChipChar", lambda: self.tab_requested.emit(2))
        hud_lay.addWidget(self.hud_char_lbl)

        self.hud_div_lbl = self._make_hud_chip("DockHudChipDiv", lambda: self.tab_requested.emit(0))
        hud_lay.addWidget(self.hud_div_lbl)

        self.hud_chaos_lbl = self._make_hud_chip("DockHudChipChaos", lambda: self.tab_requested.emit(0))
        hud_lay.addWidget(self.hud_chaos_lbl)

        self.hud_map_lbl = self._make_hud_chip("DockHudChip", lambda: self.tab_requested.emit(5))
        hud_lay.addWidget(self.hud_map_lbl)

        self.hud_rate_lbl = self._make_hud_chip("DockHudChip", lambda: self.tab_requested.emit(5))
        hud_lay.addWidget(self.hud_rate_lbl)

        self.hud_ho_lbl = self._make_hud_chip("DockHudChipMuted", lambda: self.tab_requested.emit(5))
        hud_lay.addWidget(self.hud_ho_lbl)

        self.hud_deaths_lbl = self._make_hud_chip("DockHudChipMuted", lambda: self.tab_requested.emit(5))
        hud_lay.addWidget(self.hud_deaths_lbl)

        self.hud_sale_lbl = self._make_hud_chip("DockHudChipSale", lambda: self.tab_requested.emit(1))
        hud_lay.addWidget(self.hud_sale_lbl)

        self.hud_divhr_lbl = self._make_hud_chip("DockHudChipSale", lambda: self.tab_requested.emit(1))
        hud_lay.addWidget(self.hud_divhr_lbl)

        self.hud_build_lbl = self._make_hud_chip("DockHudChipOk", lambda: self.tab_requested.emit(6))
        hud_lay.addWidget(self.hud_build_lbl)

        self.live_pill_btn = self._make_hud_chip("DockLivePillIdle", self.live_search_clicked.emit)
        self.live_btn = self.live_pill_btn
        hud_lay.addWidget(self.live_pill_btn)

        self.live_quick_ho_btn = self._make_hud_chip(
            "DockLiveQuickHoBtn", self._emit_live_quick_hideout
        )
        hud_lay.addWidget(self.live_quick_ho_btn)

        self._vdock_icon_checked = _create_left_sidebar_dock_icon(True, 14)
        self._vdock_icon_unchecked = _create_left_sidebar_dock_icon(False, 14)

        self.live_vdock_toggle_btn = QPushButton("")
        self.live_vdock_toggle_btn.setObjectName("DockLiveVdockToggleBtn")
        self.live_vdock_toggle_btn.setCheckable(True)
        self.live_vdock_toggle_btn.setChecked(self._live_vdock_enabled)
        self.live_vdock_toggle_btn.setIconSize(QSize(14, 14))
        self.live_vdock_toggle_btn.setFixedSize(25, 20)
        self.live_vdock_toggle_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.live_vdock_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.live_vdock_toggle_btn.toggled.connect(self._on_live_vdock_btn_toggled)
        self.live_vdock_toggle_btn.clicked.connect(self._on_live_vdock_toggle_clicked)
        self._refresh_live_vdock_toggle_btn()
        hud_lay.addWidget(self.live_vdock_toggle_btn)

        self.hud_watcher_lbl = self._make_hud_chip("DockHudChipWatcher", self.watcher_requested.emit)
        hud_lay.addWidget(self.hud_watcher_lbl)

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
        for wrap in (self.collapsed_live_wrap, self.hud_wrap, self.replies_wrap, self.buttons_wrap, self.root):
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

    @staticmethod
    def _set_chip_variant(btn: QPushButton, object_name: str) -> None:
        if btn.objectName() != object_name:
            btn.setObjectName(object_name)
            st = btn.style()
            if st is not None:
                st.unpolish(btn)
                st.polish(btn)

    def _refresh_hud_visibility(self) -> None:
        any_chip = False

        # 0. Acil Sunucu Bakımı / Yeniden Başlatma Rozeti (yalnızca aktifken görünür)
        self._refresh_maint_controls()
        if self._maintenance_active:
            any_chip = True

        # 0b. Oynanan Karakter Adı (lvl) Rozeti — 1 Div = ... kurunun hemen solunda
        if self._hud_enabled and self._show_char and self._char_name:
            lvl_part = f" ({self._char_level})" if self._char_level > 0 else ""
            self.hud_char_lbl.setText(f"{self._char_name}{lvl_part}")
            cls_part = f" · {self._char_class}" if self._char_class else ""
            tip_txt = self._tr_fallback(
                "dock.hud.char_tip",
                "{name}{cls} (Lv {level}) — Karakter & Yükseltme sekmesini aç",
                name=self._char_name,
                cls=cls_part,
                level=max(1, self._char_level),
            )
            self.hud_char_lbl.setToolTip(tip_txt)
            self.hud_char_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_char_lbl.setVisible(False)

        # 1. Divine kuru (click → Piyasa)
        if self._hud_enabled and self._hud_div_rate > 0:
            if get_display_currency() == "chaos" and self._hud_chaos_rate > 0:
                div_c = self._hud_div_rate / self._hud_chaos_rate
                self.hud_div_lbl.setText(f"1 Div = {div_c:.1f} C")
            else:
                self.hud_div_lbl.setText(f"1 Div = {self._hud_div_rate:.0f} Ex")
            self.hud_div_lbl.setToolTip(t("dock.tip.market"))
            self.hud_div_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_div_lbl.setVisible(False)

        # 2. Chaos kuru (click → Piyasa)
        if self._hud_enabled and self._show_chaos and self._hud_chaos_rate > 0:
            c_txt = f"{self._hud_chaos_rate:.0f}" if self._hud_chaos_rate >= 10 else f"{self._hud_chaos_rate:.1f}"
            self.hud_chaos_lbl.setText(t("dock.hud.chaos", val=c_txt))
            self.hud_chaos_lbl.setToolTip(t("dock.tip.market"))
            self.hud_chaos_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_chaos_lbl.setVisible(False)

        # 3. Bölge / Harita sayacı (click → Oturum)
        zone_txt = ""
        if self._hud_enabled and self._show_zone:
            if self._hud_map_timer:
                zone_txt = t("dock.hud.map", time=self._hud_map_timer)
            elif self._hud_zone_state == "hideout":
                zone_txt = t("dock.hud.zone_hideout")
            elif self._hud_zone_state == "town":
                zone_txt = t("dock.hud.zone_town")
            elif self._hud_zone_state == "idle":
                zone_txt = t("dock.hud.zone_idle")
            elif self._hud_div_rate > 0:
                zone_txt = t("dock.hud.zone_idle")
        if zone_txt:
            self.hud_map_lbl.setText(zone_txt)
            self.hud_map_lbl.setToolTip(t("dash.tab.session"))
            self.hud_map_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_map_lbl.setVisible(False)

        # 4. Harita/sa & Hideout % (click → Oturum)
        if self._hud_enabled and self._show_zone and self._hud_maps_hr is not None and self._hud_maps_hr > 0:
            self.hud_rate_lbl.setText(t("dock.hud.maps_hr", val=f"{self._hud_maps_hr:.1f}"))
            self.hud_rate_lbl.setToolTip(t("dash.session.kpi.maps_hr"))
            self.hud_rate_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_rate_lbl.setVisible(False)

        if self._hud_enabled and self._show_zone and self._hud_hideout_pct is not None and self._hud_hideout_pct >= 0:
            ho_int = int(round(min(100.0, self._hud_hideout_pct)))
            self.hud_ho_lbl.setText(t("dock.hud.hideout_pct", val=ho_int))
            self.hud_ho_lbl.setToolTip(t("dash.session.kpi.hideout"))
            self.hud_ho_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_ho_lbl.setVisible(False)

        # 5. Ölümler (click → Oturum)
        if self._hud_enabled and self._show_deaths and self._hud_deaths is not None and self._hud_deaths >= 0:
            self.hud_deaths_lbl.setText(t("dock.hud.deaths", val=self._hud_deaths))
            self._set_chip_variant(
                self.hud_deaths_lbl,
                "DockHudChipAlert" if self._hud_deaths > 0 else "DockHudChipMuted",
            )
            self.hud_deaths_lbl.setToolTip(t("dash.session.kpi.deaths"))
            self.hud_deaths_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_deaths_lbl.setVisible(False)

        # 6. Son Satış / Div/sa (click → Dükkanım)
        has_sale = self._hud_enabled and bool(self._hud_last_sale)
        has_div_hr = self._hud_enabled and self._hud_div_hr is not None and self._hud_div_hr > 0
        if has_sale:
            self.hud_sale_lbl.setText(t("dock.hud.sale", val=self._hud_last_sale))
            self.hud_sale_lbl.setToolTip(t("dock.tip.shop"))
            self.hud_sale_lbl.setVisible(True)
            any_chip = True
            if has_div_hr:
                self.hud_divhr_lbl.setText(t("dock.hud.div_hr", val=f"{self._hud_div_hr:.1f}"))
                self.hud_divhr_lbl.setToolTip(t("dash.session.kpi.div_hr"))
                self.hud_divhr_lbl.setVisible(True)
            else:
                self.hud_divhr_lbl.setVisible(False)
        elif has_div_hr:
            self.hud_sale_lbl.setText(t("dock.hud.div_hr", val=f"{self._hud_div_hr:.1f}"))
            self.hud_sale_lbl.setToolTip(t("dash.session.kpi.div_hr"))
            self.hud_sale_lbl.setVisible(True)
            self.hud_divhr_lbl.setVisible(False)
            any_chip = True
        else:
            self.hud_sale_lbl.setVisible(False)
            self.hud_divhr_lbl.setVisible(False)

        # 7. Build Cap Durumu (click → Build)
        if self._hud_enabled and self._show_build and self._hud_build_ok is not None:
            self.hud_build_lbl.setText(
                t("dock.hud.build_ok") if self._hud_build_ok else t("dock.hud.build_break")
            )
            self._set_chip_variant(
                self.hud_build_lbl,
                "DockHudChipOk" if self._hud_build_ok else "DockHudChipAlert",
            )
            self.hud_build_lbl.setToolTip(
                t("dash.build.status_ok") if self._hud_build_ok else t("dash.build.status_break")
            )
            self.hud_build_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_build_lbl.setVisible(False)

        # 8. Canlı Piyasa Takibi Pill + 1-tık Hızlı Hideout (click → Live Search / Hideout)
        self._refresh_live_controls()
        if self._hud_enabled:
            any_chip = True

        # 9. Watcher Bildirim Rozeti (click → Watcher)
        if self._hud_enabled and self._hud_watcher_hits > 0:
            self.hud_watcher_lbl.setText(t("dock.hud.watcher_hits", val=self._hud_watcher_hits))
            self.hud_watcher_lbl.setToolTip(t("dash.shop.sub.watcher"))
            self.hud_watcher_lbl.setVisible(True)
            any_chip = True
        else:
            self.hud_watcher_lbl.setVisible(False)

        self.hud_wrap.setVisible((self._hud_enabled or self._maintenance_active) and not self._collapsed and any_chip)
        self.collapsed_live_wrap.setVisible(self._collapsed)
        self._sync_live_vdock_toggle_placement()

    def _apply_tab_button_visibility(self) -> None:
        for key, btn in self._tab_buttons.items():
            btn.setVisible(key in self._visible_tab_keys)

    def set_visible_tabs(self, tab_keys: list[str] | tuple[str, ...]) -> None:
        """Show only user-selected shortcut buttons on the Mini Bar."""
        cleaned = {str(k).strip() for k in (tab_keys or ()) if str(k).strip() in DOCK_TAB_KEYS}
        self._visible_tab_keys = cleaned
        self._apply_tab_button_visibility()
        self._fit_size()

    def visible_tabs(self) -> list[str]:
        return [k for k in DOCK_TAB_KEYS if k in self._visible_tab_keys]

    def set_dock_opacity(self, opacity: float) -> None:
        """Adjust Mini Bar window & backdrop opacity (0.45 .. 1.0)."""
        try:
            clamped = max(0.45, min(1.0, round(float(opacity), 2)))
        except (TypeError, ValueError):
            clamped = 0.93
        self._dock_opacity = clamped
        self.setWindowOpacity(clamped)
        self.root.setStyleSheet(self._build_root_stylesheet())
        self.root.update()

    def dock_opacity(self) -> float:
        return self._dock_opacity

    def set_character_badge(
        self,
        name: str,
        level: int = 1,
        char_class: str = "",
        *,
        show: bool | None = None,
    ) -> None:
        """Display `CharName (lvl)` badge to the left of the Divine exchange rate chip."""
        self._char_name = (name or "").strip()
        self._char_level = max(0, int(level or 0)) if self._char_name else 0
        self._char_class = (char_class or "").strip() if self._char_name else ""
        if show is not None:
            self._show_char = bool(show)
        self._refresh_hud_visibility()
        self._fit_size()

    def _refresh_maint_controls(self) -> None:
        if not self._maintenance_active:
            self.hud_maint_btn.setVisible(False)
            self.collapsed_maint_btn.setVisible(False)
            return
        if self._maintenance_minutes is not None:
            full_txt = t("dock.maint.countdown", mins=self._maintenance_minutes)
            col_txt = f"⚠ {self._maintenance_minutes}m"
        else:
            full_txt = t("dock.maint.active")
            col_txt = "⚠"
        tip = t("dock.maint.tip")
        if self._maintenance_summary:
            tip = f"{self._maintenance_summary}\n{tip}"
        self.hud_maint_btn.setText(full_txt)
        self.hud_maint_btn.setToolTip(tip)
        self.hud_maint_btn.setVisible(True)
        self.collapsed_maint_btn.setText(col_txt)
        self.collapsed_maint_btn.setToolTip(tip)
        self.collapsed_maint_btn.setVisible(True)

    @staticmethod
    def _tr_fallback(key: str, fallback: str, **kwargs: object) -> str:
        val = t(key, **kwargs)
        if val == key:
            try:
                return fallback.format(**kwargs) if kwargs else fallback
            except Exception:
                return fallback
        return val

    @classmethod
    def _format_live_listing_summary(cls, listing: object | None) -> str:
        if listing is None:
            return ""
        item_name = str(getattr(listing, "item_name", "") or "").strip()
        if not item_name:
            parsed = getattr(listing, "parsed_item", None)
            item_name = str(
                getattr(parsed, "name", "") or getattr(parsed, "base_type", "") or ""
            ).strip()
        if not item_name:
            item_name = str(getattr(listing, "title", "") or "").strip()
        if not item_name:
            item_name = "?"

        orig_amt = getattr(listing, "original_amount", None)
        orig_cur = str(getattr(listing, "original_currency", "") or "").strip()
        ex_val = getattr(listing, "exalted_value", None)
        if orig_amt is not None and orig_cur:
            price_txt = f"{float(orig_amt):g} {orig_cur}"
        elif ex_val is not None:
            price_txt = f"{float(ex_val):g} exalted"
        else:
            price_txt = "?"

        seller = str(getattr(listing, "seller", "") or "").strip() or "?"
        return cls._tr_fallback(
            "dock.live.tip_latest_detail",
            "Son: {item} · {price} · {seller}",
            item=item_name,
            price=price_txt,
            seller=seller,
        )

    def _emit_live_quick_hideout(self) -> None:
        if self._live_latest_listing is not None:
            self.live_quick_hideout_requested.emit(self._live_latest_listing)

    @staticmethod
    def _set_widget_alert_props(widget: QWidget, state: str, pulse: str) -> None:
        changed = False
        if widget.property("alertState") != state:
            widget.setProperty("alertState", state)
            changed = True
        if widget.property("alertPulse") != pulse:
            widget.setProperty("alertPulse", pulse)
            changed = True
        if changed:
            st = widget.style()
            if st is not None:
                st.unpolish(widget)
                st.polish(widget)
            widget.update()

    def _apply_live_alert_visuals(self) -> None:
        has_unread = self._live_unread_count > 0
        state = "unread" if has_unread else "none"
        pulse = "on" if (has_unread and self._live_alert_pulse_on) else "off"
        self._set_widget_alert_props(self.root, state, pulse)
        self._set_widget_alert_props(self.live_pill_btn, state, pulse)
        self._set_widget_alert_props(self.collapsed_live_btn, state, pulse)
        self._set_widget_alert_props(self.live_quick_ho_btn, state, pulse)
        self._set_widget_alert_props(self.collapsed_ho_btn, state, pulse)

    def set_reduced_motion(self, enabled: bool) -> None:
        self._reduced_motion = bool(enabled)
        if self._reduced_motion:
            if self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
            self._live_alert_pulse_on = self._live_unread_count > 0
            self._apply_live_alert_visuals()
        elif self._live_unread_count > 0 and self.isVisible() and not self._live_alert_timer.isActive():
            self._live_alert_timer.start()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        if self._live_alert_timer.isActive():
            self._live_alert_timer.stop()
        super().hideEvent(event)

    def _on_live_alert_pulse_tick(self) -> None:
        if self._live_unread_count <= 0 or self._reduced_motion:
            if self._live_unread_count <= 0:
                self.stop_live_alert_flash()
            elif self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
            return
        self._live_alert_pulse_on = not self._live_alert_pulse_on
        self._apply_live_alert_visuals()

    def stop_live_alert_flash(self) -> None:
        if self._live_alert_timer.isActive():
            self._live_alert_timer.stop()
        self._live_alert_pulse_on = False
        self._apply_live_alert_visuals()

    def is_live_alert_flashing(self) -> bool:
        return self._live_alert_timer.isActive()

    def _refresh_live_controls(self) -> None:
        active = self._live_active_count
        unread = self._live_unread_count
        latest = self._live_latest_listing
        detail = self._format_live_listing_summary(latest) if (unread > 0 and latest is not None) else ""

        if unread > 0:
            self.live_pill_btn.setText(
                self._tr_fallback("dock.live.unread", "⚡ {count} Yeni!", count=unread)
            )
            self._set_chip_variant(self.live_pill_btn, "DockLivePillUnread")
            tip = self._tr_fallback(
                "dock.live.tip_unread",
                "{count} yeni canlı eşya bulundu! Açmak için tıkla.",
                count=unread,
            )
            if detail:
                tip = f"{tip}\n{detail}"
            self.live_pill_btn.setToolTip(tip)

            self.collapsed_live_btn.setText(f"⚡ {unread}!")
            self._set_chip_variant(self.collapsed_live_btn, "DockLivePillUnread")
            self.collapsed_live_btn.setToolTip(tip)

            self._live_alert_pulse_on = True
            if not self._reduced_motion and not self._live_alert_timer.isActive():
                self._live_alert_timer.start()
            elif self._reduced_motion and self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
        elif active > 0:
            self.live_pill_btn.setText(
                self._tr_fallback("dock.live.active", "⚡ {count} Canlı", count=active)
            )
            self._set_chip_variant(self.live_pill_btn, "DockLivePillActive")
            tip = self._tr_fallback(
                "dock.live.tip_active",
                "{count} canlı piyasa takibi aktif — yönetmek için tıkla",
                count=active,
            )
            self.live_pill_btn.setToolTip(tip)

            self.collapsed_live_btn.setText(f"⚡ {active}")
            self._set_chip_variant(self.collapsed_live_btn, "DockLivePillActive")
            self.collapsed_live_btn.setToolTip(tip)

            if self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
            self._live_alert_pulse_on = False
        else:
            self.live_pill_btn.setText(self._tr_fallback("dock.live.idle", "⚡ Canlı"))
            self._set_chip_variant(self.live_pill_btn, "DockLivePillIdle")
            tip = self._tr_fallback(
                "dock.live.tip_idle",
                "Canlı Piyasa Takibini aç (şu an aktif takip yok)",
            )
            self.live_pill_btn.setToolTip(tip)

            self.collapsed_live_btn.setText("⚡")
            self._set_chip_variant(self.collapsed_live_btn, "DockLivePillIdle")
            self.collapsed_live_btn.setToolTip(tip)

            if self._live_alert_timer.isActive():
                self._live_alert_timer.stop()
            self._live_alert_pulse_on = False

        show_live_pill = self._hud_enabled
        self.live_pill_btn.setVisible(show_live_pill)
        self.collapsed_live_btn.setVisible(True)

        show_ho = latest is not None and unread > 0
        ho_txt = self._tr_fallback("dock.live.quick_hideout", "Hideout")
        ho_tip = self._tr_fallback(
            "dock.live.tip_quick_hideout",
            "En son bulunan eşyanın satıcısına tek tıkla Hideout'a ışınlan",
        )
        if detail:
            ho_tip = f"{ho_tip}\n{detail}"
        self.live_quick_ho_btn.setText(ho_txt)
        self.live_quick_ho_btn.setToolTip(ho_tip)
        self.live_quick_ho_btn.setVisible(show_ho and self._hud_enabled)

        self.collapsed_ho_btn.setText(ho_txt)
        self.collapsed_ho_btn.setToolTip(ho_tip)
        self.collapsed_ho_btn.setVisible(show_ho)
        self._apply_live_alert_visuals()

    def _on_live_vdock_btn_toggled(self, checked: bool) -> None:
        self._live_vdock_enabled = bool(checked)
        self._refresh_live_vdock_toggle_btn()

    def _on_live_vdock_toggle_clicked(self, checked: bool) -> None:
        self._live_vdock_enabled = bool(checked)
        self._refresh_live_vdock_toggle_btn()
        self.toggle_live_vertical_dock_requested.emit()

    def _refresh_live_vdock_toggle_btn(self) -> None:
        self.live_vdock_toggle_btn.setText("")
        self.live_vdock_toggle_btn.setIcon(
            self._vdock_icon_checked if self._live_vdock_enabled else self._vdock_icon_unchecked
        )
        self.live_vdock_toggle_btn.setIconSize(QSize(14, 14))
        if self._live_vdock_enabled:
            self.live_vdock_toggle_btn.setStyleSheet(
                "QPushButton {"
                "  border: 1px solid #3A7D5C;"
                "  background-color: #11261D;"
                "  color: #7CE8B2;"
                "  border-radius: 4px;"
                "  font-size: 11px;"
                "  font-weight: 700;"
                "  padding: 0px;"
                "}"
                "QPushButton:hover {"
                "  border-color: #E6B84C;"
                "  background-color: #173326;"
                "  color: #FFE8A3;"
                "}"
            )
        else:
            self.live_vdock_toggle_btn.setStyleSheet(
                "QPushButton {"
                "  border: 1px solid #343C50;"
                "  background-color: #131824;"
                "  color: #7E88A0;"
                "  border-radius: 4px;"
                "  font-size: 11px;"
                "  font-weight: 600;"
                "  padding: 0px;"
                "}"
                "QPushButton:hover {"
                "  border-color: #C89B3C;"
                "  background-color: #1D2436;"
                "  color: #F5E8C4;"
                "}"
            )
        self.live_vdock_toggle_btn.setToolTip(
            self._tr_fallback(
                "dock.live_vdock_toggle_tip",
                "Sol kenar Dikey Canlı Arama Minibarını göster / gizle",
            )
        )

    def _sync_live_vdock_toggle_placement(self) -> None:
        if self._collapsed:
            target_parent = self.collapsed_live_wrap
            target_lay = self._collapsed_live_lay
        elif self._hud_enabled:
            target_parent = self.hud_wrap
            target_lay = self._hud_lay
        else:
            target_parent = self.root
            target_lay = self._top_row_lay

        if self.live_vdock_toggle_btn.parentWidget() is not target_parent:
            for candidate_lay in (self._hud_lay, self._collapsed_live_lay, self._top_row_lay):
                if candidate_lay.indexOf(self.live_vdock_toggle_btn) >= 0:
                    candidate_lay.removeWidget(self.live_vdock_toggle_btn)
            if target_lay is self._collapsed_live_lay:
                anchor_idx = target_lay.indexOf(self.collapsed_ho_btn)
                insert_idx = anchor_idx + 1 if anchor_idx >= 0 else max(0, target_lay.count() - 1)
            elif target_lay is self._hud_lay:
                anchor_idx = target_lay.indexOf(self.live_quick_ho_btn)
                insert_idx = anchor_idx + 1 if anchor_idx >= 0 else max(0, target_lay.count() - 1)
            else:
                anchor_idx = target_lay.indexOf(self.btn_collapse)
                insert_idx = anchor_idx if anchor_idx >= 0 else target_lay.count()
            target_lay.insertWidget(insert_idx, self.live_vdock_toggle_btn)
        self.live_vdock_toggle_btn.setVisible(True)

    def set_live_vertical_dock_enabled(self, enabled: bool) -> None:
        self._live_vdock_enabled = bool(enabled)
        self.live_vdock_toggle_btn.blockSignals(True)
        self.live_vdock_toggle_btn.setChecked(self._live_vdock_enabled)
        self.live_vdock_toggle_btn.blockSignals(False)
        self._refresh_live_vdock_toggle_btn()

    def is_live_vertical_dock_enabled(self) -> bool:
        return self._live_vdock_enabled

    def set_live_status(
        self,
        active_count: int,
        unread_count: int,
        latest_listing: object | None = None,
    ) -> None:
        self._live_active_count = max(0, int(active_count or 0))
        self._live_unread_count = max(0, int(unread_count or 0))
        self._live_latest_listing = latest_listing
        self._refresh_hud_visibility()
        self._fit_size()

    def set_maintenance_notice(
        self,
        active: bool,
        summary: str = "",
        *,
        minutes: int | None = None,
        url: str = "",
    ) -> None:
        self._maintenance_active = bool(active)
        self._maintenance_summary = (summary or "").strip()
        self._maintenance_minutes = int(minutes) if minutes is not None else None
        self._maintenance_url = (url or "").strip()
        self._refresh_hud_visibility()
        self._fit_size()

    def set_hud_enabled(self, enabled: bool) -> None:
        self._hud_enabled = bool(enabled)
        self._refresh_hud_visibility()
        self._fit_size()

    def set_hud_chip_options(
        self,
        *,
        show_char: bool | None = None,
        show_chaos: bool | None = None,
        show_zone: bool | None = None,
        show_deaths: bool | None = None,
        show_build: bool | None = None,
    ) -> None:
        if show_char is not None:
            self._show_char = bool(show_char)
        if show_chaos is not None:
            self._show_chaos = bool(show_chaos)
        if show_zone is not None:
            self._show_zone = bool(show_zone)
        if show_deaths is not None:
            self._show_deaths = bool(show_deaths)
        if show_build is not None:
            self._show_build = bool(show_build)
        self._refresh_hud_visibility()
        self._fit_size()

    def update_hud_telemetry(
        self,
        div_rate: float = 0.0,
        map_timer_text: str = "",
        maps_per_hr: float | None = None,
        last_sale_text: str = "",
        *,
        chaos_rate: float = 0.0,
        zone_state: str = "",
        hideout_pct: float | None = None,
        deaths: int | None = None,
        div_per_hr: float | None = None,
        build_ok: bool | None = None,
        watcher_hits: int = 0,
    ) -> None:
        self._hud_div_rate = max(0.0, float(div_rate or 0.0))
        self._hud_chaos_rate = max(0.0, float(chaos_rate or 0.0))
        self._hud_map_timer = (map_timer_text or "").strip()
        self._hud_zone_state = (zone_state or "").strip().lower()
        self._hud_maps_hr = float(maps_per_hr) if maps_per_hr is not None else None
        self._hud_hideout_pct = float(hideout_pct) if hideout_pct is not None else None
        self._hud_deaths = int(deaths) if deaths is not None else None
        self._hud_div_hr = float(div_per_hr) if div_per_hr is not None else None
        self._hud_last_sale = (last_sale_text or "").strip()
        self._hud_build_ok = bool(build_ok) if build_ok is not None else None
        self._hud_watcher_hits = max(0, int(watcher_hits or 0))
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
        self.btn_build.setText(self._tr_fallback("dock.btn.build", "Build"))
        self.btn_build.setToolTip(self._tr_fallback("dock.tip.build", "Build ve Pasif Ağacı"))
        self.btn_craft.setText(t("dock.btn.craft"))
        self.btn_craft.setToolTip(t("dock.tip.craft"))
        self.btn_endgame.setText(self._tr_fallback("dock.btn.endgame", "Oyun Sonu"))
        self.btn_endgame.setToolTip(self._tr_fallback("dock.tip.endgame", "Oyun Sonu Atlas Rehberi"))
        self.btn_ascendancy.setText(self._tr_fallback("dock.btn.ascendancy", "Ascend"))
        self.btn_ascendancy.setToolTip(self._tr_fallback("dock.tip.ascendancy", "Ascendancy Barya & Ultimatum"))
        self.btn_regex.setText(t("dock.btn.regex"))
        self.btn_regex.setToolTip(t("dock.tip.regex"))
        self.btn_session.setText(self._tr_fallback("dock.btn.session", "Oturum"))
        self.btn_session.setToolTip(self._tr_fallback("dock.tip.session", "Oturum Telemetrisi"))
        self.btn_replies.setText(t("dock.btn.replies"))
        self.btn_replies.setToolTip(
            t("dock.tip.replies") if self._replies_enabled else t("dock.replies_off")
        )
        self.btn_cheat.setText(t("dock.btn.cheat"))
        self.btn_cheat.setToolTip(t("dock.tip.cheat"))
        self.btn_collapse.setToolTip(t("dock.tip.collapse"))
        self.set_hotkey_label(self._hotkey_label)
        self._refresh_live_vdock_toggle_btn()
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

    def closeEvent(self, event: QCloseEvent) -> None:
        self.stop_live_alert_flash()
        super().closeEvent(event)


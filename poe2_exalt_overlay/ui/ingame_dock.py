"""Path of Exile 2 oyun içi sürüklenebilir hızlı erişim çubuğu (Floating Mini Bar)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from ..i18n import t
from .theme import create_exalt_icon


class IngameDockWidget(QWidget):
    """Oyun üzerinde sabit duran, tek tıkla sekmeleri açan ve daraltılabilen mini çubuk."""

    tab_requested = Signal(int)  # 0=Piyasa, 1=Dükkanım, 2=Yükseltme Bul, 3=Craft Önerisi
    toggle_dashboard_requested = Signal()
    position_changed = Signal(int, int)

    def __init__(self, hotkey_label: str = "F9", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hotkey_label = hotkey_label or "F9"
        self._collapsed = False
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
        outer = QHBoxLayout(self)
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
            "QWidget#DockDragHandle, QWidget#DockButtonsWrap {"
            "  background: transparent;"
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
            "QFrame#DockRoot QPushButton#DockCollapseBtn {"
            "  background-color: #151926;"
            "  border: 1px solid #353F5A;"
            "  color: #F3CA63;"
            "  font-weight: 700;"
            "  padding: 2px 6px;"
            "}"
        )
        outer.addWidget(self.root)

        lay = QHBoxLayout(self.root)
        lay.setContentsMargins(8, 4, 8, 4)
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

    def _fit_size(self) -> None:
        if self.buttons_wrap.layout() is not None:
            self.buttons_wrap.layout().invalidate()
            self.buttons_wrap.layout().activate()
        if self.root.layout() is not None:
            self.root.layout().invalidate()
            self.root.layout().activate()
        if self.layout() is not None:
            self.layout().invalidate()
            self.layout().activate()
        self.root.adjustSize()
        self.adjustSize()
        hint = self.sizeHint()
        if hint.isValid():
            self.resize(hint)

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
        self.btn_collapse.setToolTip(t("dock.tip.collapse"))
        self.set_hotkey_label(self._hotkey_label)
        self._fit_size()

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

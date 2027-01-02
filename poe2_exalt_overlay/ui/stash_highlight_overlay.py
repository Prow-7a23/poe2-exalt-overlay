"""Oyun içi Merchant / Stash sekmesinde seçili eşyayı click-through çerçeveyle vurgulayan overlay."""

from __future__ import annotations

import math
import sys

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeyEvent,
    QPainter,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from poe2_exalt_overlay.i18n import t
from poe2_exalt_overlay.models import ShopItemAudit

_PAD_SIDE = 18
_PAD_TOP = 36
_PAD_BOTTOM = 32
_MIN_GRID_SIZE = 180
_EDGE_MARGIN = 10

_EDGE_NONE = 0
_EDGE_LEFT = 1
_EDGE_RIGHT = 2
_EDGE_TOP = 4
_EDGE_BOTTOM = 8


def default_stash_grid_rect(screen_geom: QRect | None = None) -> QRect:
    """PoE 2 Merchant / Stash sol panel ızgarası için ekran yüksekliğine oranlı varsayılan konum."""
    if screen_geom is None:
        scr = QGuiApplication.primaryScreen()
        screen_geom = scr.availableGeometry() if scr else QRect(0, 0, 1920, 1080)
    h = max(480, screen_geom.height())
    side = max(_MIN_GRID_SIZE, int(round(h * 0.60)))
    side = min(side, max(_MIN_GRID_SIZE, screen_geom.width() - 32), max(_MIN_GRID_SIZE, screen_geom.height() - 48))
    x = screen_geom.left() + max(8, int(round(h * 0.015)))
    y = screen_geom.top() + max(40, int(round(h * 0.145)))
    return clamp_stash_rect(QRect(x, y, side, side), screen_geom)


def clamp_stash_rect(rect: QRect, avail: QRect | None = None) -> QRect:
    """Monitör değişimlerinde kalibrasyon karesini görünür ekran sınırları içinde tutar."""
    target = QRect(rect)
    if target.width() < _MIN_GRID_SIZE:
        target.setWidth(_MIN_GRID_SIZE)
    if target.height() < _MIN_GRID_SIZE:
        target.setHeight(_MIN_GRID_SIZE)
    if avail is None:
        scr = QGuiApplication.screenAt(target.center()) or QGuiApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else None
    if avail is None:
        return target
    if target.width() > avail.width():
        target.setWidth(max(_MIN_GRID_SIZE, avail.width() - 16))
    if target.height() > avail.height():
        target.setHeight(max(_MIN_GRID_SIZE, avail.height() - 16))
    x = max(avail.left(), min(target.x(), avail.right() - target.width() + 1))
    y = max(avail.top(), min(target.y(), avail.bottom() - target.height() + 1))
    return QRect(x, y, target.width(), target.height())


def _apply_win32_click_through(widget: QWidget, click_through: bool) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_NOACTIVATE = 0x08000000

        hwnd = int(widget.winId())
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if click_through:
            new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        else:
            new_style = (style & ~(WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)) | WS_EX_LAYERED
        if new_style != style:
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    except Exception:
        pass


def _format_age_micro(age_hours: float | None) -> str:
    if age_hours is None:
        return "48h"
    if age_hours >= 72.0:
        return f"{int(age_hours // 24.0)}d"
    if age_hours >= 48.0:
        return f"{int(round(age_hours))}h"
    return ""


def heatmap_cell_style(audit: ShopItemAudit) -> tuple[QColor, QColor, str]:
    """Isı haritası hücresi için (fill_color, border_color, micro_badge) döndürür."""
    verdict = audit.verdict
    is_stale_48 = bool(audit.stale) or (audit.age_hours is not None and audit.age_hours >= 48.0)
    if verdict in ("very_low", "low"):
        # Düşük fiyatlı — fiyatı artır! Kırmızı (#F46060)
        return QColor(244, 96, 96, 78), QColor(244, 96, 96, 225), "↑"
    if verdict in ("high", "very_high", "stale") or is_stale_48:
        # Pahalı veya 48sa+ eski — Mor (#C084FC)
        badge = _format_age_micro(audit.age_hours) if is_stale_48 else "↓"
        return QColor(192, 132, 252, 68), QColor(192, 132, 252, 220), badge
    if verdict == "fair":
        # Uygun piyasa fiyatı — Yeşil (#3DDC84)
        return QColor(61, 220, 132, 64), QColor(61, 220, 132, 215), "✓"
    # Beklemede / eşleşmemiş — sade arduvaz (#64748B)
    return QColor(100, 116, 139, 30), QColor(100, 116, 139, 130), ""


def triage_cell_style(tier: str) -> tuple[QColor, QColor, str]:
    """Quad Dump-Tab triage hücresi için (fill_color, border_color, micro_badge) döndürür."""
    norm = (tier or "").strip().lower()
    if norm == "gold":
        # Fiyat kontrolü / sakla — Parlak Altın (#F3CA63)
        return QColor(243, 202, 99, 88), QColor(243, 202, 99, 240), "★"
    if norm == "blue":
        # Hızlı satış — Mavi (#60A5FA)
        return QColor(96, 165, 250, 72), QColor(96, 165, 250, 225), "●"
    # Vendor / disenchant — Sönük Arduvaz (#475569)
    return QColor(71, 85, 105, 58), QColor(71, 85, 105, 165), "·"


class StashHighlightOverlay(QWidget):
    """Dükkanım listesinden seçilen eşyayı oyun içi Merchant / Stash sekmesinde vurgular."""

    calibration_saved = Signal(list, int)  # ([x, y, w, h], grid_size)
    calibration_cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)

        self._grid_size: int = 12
        self._saved_grid_size: int = 12
        self._grid_rect: QRect = default_stash_grid_rect()
        self._saved_rect: QRect = QRect(self._grid_rect)
        self._audit: ShopItemAudit | None = None
        self._calibrating: bool = False
        self._allowed: bool = False
        self._enabled: bool = True
        self._heatmap_enabled: bool = False
        self._triage_enabled: bool = False
        self._triage_map: dict[str, str] = {}
        self._tab_audits: list[ShopItemAudit] = []
        self._active_tab_name: str = ""

        self._drag_offset: QPoint | None = None
        self._resize_edges: int = _EDGE_NONE
        self._resize_start_global: QPoint = QPoint()
        self._resize_start_geom: QRect = QRect()

        self._pulse_phase: float = 0.0
        self._reduced_motion: bool = False
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(65)
        self._pulse_timer.timeout.connect(self._tick_pulse)

        self._build_cal_controls()
        self._apply_window_flags(calibrating=False)
        self._sync_cal_bar_visibility()

    def set_reduced_motion(self, enabled: bool) -> None:
        self._reduced_motion = bool(enabled)
        if self._reduced_motion:
            self._pulse_phase = 0.0
            self._pulse_timer.stop()
        else:
            self._refresh_visibility()
        self.update()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        self._pulse_timer.stop()
        super().hideEvent(event)

    def _build_cal_controls(self) -> None:
        self._cal_card = QFrame(self)
        self._cal_card.setObjectName("StashCalCard")
        self._cal_card.setStyleSheet(
            "QFrame#StashCalCard { background: rgba(14, 17, 25, 232); border: 1px solid #C8A24A; border-radius: 8px; }"
            "QLabel { color: #F2E6C8; background: transparent; border: none; }"
            "QPushButton { background: #1E2433; border: 1px solid #39445E; border-radius: 5px; "
            "color: #E5EAF4; padding: 4px 10px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { border-color: #C8A24A; color: #FFFFFF; }"
            "QPushButton:checked { background: #4A3B18; border-color: #F3CA63; color: #FBE4A0; }"
            "QPushButton#CalSaveBtn { background: #C89B3C; border-color: #F3CA63; color: #12151E; font-weight: 700; }"
            "QPushButton#CalSaveBtn:hover { background: #DFB252; }"
        )
        lay = QVBoxLayout(self._cal_card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        self._cal_title_lbl = QLabel(t("dash.shop.hl.cal_title"))
        self._cal_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cal_title_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #F3CA63; background: transparent;")
        lay.addWidget(self._cal_title_lbl)

        self._cal_hint_lbl = QLabel(t("dash.shop.hl.cal_hint"))
        self._cal_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cal_hint_lbl.setWordWrap(True)
        self._cal_hint_lbl.setStyleSheet("font-size: 10px; color: #CFD6E6; background: transparent;")
        lay.addWidget(self._cal_hint_lbl)

        grid_row = QHBoxLayout()
        grid_row.setSpacing(6)
        grid_row.addStretch(1)
        self._grid_12_btn = QPushButton("12×12")
        self._grid_12_btn.setCheckable(True)
        self._grid_12_btn.setChecked(True)
        self._grid_12_btn.clicked.connect(lambda: self._set_cal_grid_size(12))
        grid_row.addWidget(self._grid_12_btn)

        self._grid_24_btn = QPushButton("24×24")
        self._grid_24_btn.setCheckable(True)
        self._grid_24_btn.clicked.connect(lambda: self._set_cal_grid_size(24))
        grid_row.addWidget(self._grid_24_btn)
        grid_row.addStretch(1)
        lay.addLayout(grid_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self._cal_reset_btn = QPushButton(t("dash.shop.hl.cal_reset"))
        self._cal_reset_btn.clicked.connect(self._reset_cal_rect)
        btn_row.addWidget(self._cal_reset_btn)

        self._cal_cancel_btn = QPushButton(t("dash.shop.hl.cal_cancel"))
        self._cal_cancel_btn.clicked.connect(self.cancel_calibration)
        btn_row.addWidget(self._cal_cancel_btn)

        self._cal_save_btn = QPushButton(t("dash.shop.hl.cal_save"))
        self._cal_save_btn.setObjectName("CalSaveBtn")
        self._cal_save_btn.clicked.connect(self._save_calibration)
        btn_row.addWidget(self._cal_save_btn)
        lay.addLayout(btn_row)

    def _apply_window_flags(self, calibrating: bool) -> None:
        was_visible = self.isVisible()
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        if not calibrating:
            flags |= (
                Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, not calibrating)
        _apply_win32_click_through(self, click_through=not calibrating)
        if was_visible:
            self.show()

    def _sync_cal_bar_visibility(self) -> None:
        self._cal_card.setVisible(self._calibrating)
        if self._calibrating:
            self._position_cal_card()

    def _position_cal_card(self) -> None:
        card_w = min(max(240, self._cal_card.sizeHint().width()), max(200, self.width() - 24))
        card_h = min(self._cal_card.sizeHint().height(), max(110, self.height() - 24))
        self._cal_card.setGeometry(
            (self.width() - card_w) // 2,
            (self.height() - card_h) // 2,
            card_w,
            card_h,
        )

    def retranslate_ui(self) -> None:
        self._cal_title_lbl.setText(t("dash.shop.hl.cal_title"))
        self._cal_hint_lbl.setText(t("dash.shop.hl.cal_hint"))
        self._cal_reset_btn.setText(t("dash.shop.hl.cal_reset"))
        self._cal_cancel_btn.setText(t("dash.shop.hl.cal_cancel"))
        self._cal_save_btn.setText(t("dash.shop.hl.cal_save"))
        if self._calibrating:
            self._position_cal_card()
        self.update()

    # --- Yapılandırma ve Durum API ---

    def set_grid_config(self, rect: list[int] | QRect | None, grid_size: int = 12) -> None:
        self._grid_size = 24 if int(grid_size or 12) >= 24 else 12
        self._saved_grid_size = self._grid_size
        self._grid_12_btn.setChecked(self._grid_size == 12)
        self._grid_24_btn.setChecked(self._grid_size == 24)
        if isinstance(rect, QRect):
            self._grid_rect = clamp_stash_rect(rect)
        elif isinstance(rect, (list, tuple)) and len(rect) == 4:
            self._grid_rect = clamp_stash_rect(QRect(int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])))
        else:
            self._grid_rect = default_stash_grid_rect()
        self._saved_rect = QRect(self._grid_rect)
        self._apply_current_geometry()
        self.update()

    @property
    def is_calibrating(self) -> bool:
        return self._calibrating

    @property
    def grid_rect(self) -> QRect:
        return QRect(self._grid_rect)

    @property
    def grid_size(self) -> int:
        return self._grid_size

    @property
    def heatmap_enabled(self) -> bool:
        return self._heatmap_enabled

    @property
    def triage_enabled(self) -> bool:
        return self._triage_enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._refresh_visibility()

    def set_heatmap_enabled(self, enabled: bool) -> None:
        self._heatmap_enabled = bool(enabled)
        self._refresh_visibility()
        self.update()

    def set_triage_enabled(self, enabled: bool) -> None:
        self._triage_enabled = bool(enabled)
        self._refresh_visibility()
        self.update()

    def set_triage_map(self, triage_by_id: dict[str, str]) -> None:
        self._triage_map = {str(k): str(v).strip().lower() for k, v in (triage_by_id or {}).items() if k}
        self._refresh_visibility()
        self.update()

    def set_tab_audits(self, audits: list[ShopItemAudit]) -> None:
        self._tab_audits = list(audits or [])
        self._refresh_visibility()
        self.update()

    def set_active_tab_name(self, tab_name: str) -> None:
        self._active_tab_name = (tab_name or "").strip()
        self._refresh_visibility()
        self.update()

    def set_context_allowed(self, allowed: bool) -> None:
        self._allowed = bool(allowed)
        if not allowed and self._calibrating:
            self.cancel_calibration()
            return
        self._refresh_visibility()

    def set_target_audit(self, audit: ShopItemAudit | None) -> None:
        self._audit = audit
        self._refresh_visibility()
        self.update()

    @staticmethod
    def _has_valid_coords(audit: ShopItemAudit | None) -> bool:
        return (
            audit is not None
            and audit.stash_x is not None
            and audit.stash_y is not None
            and audit.stash_x >= 0
            and audit.stash_y >= 0
        )

    def has_valid_target(self) -> bool:
        return self._has_valid_coords(self._audit)

    def resolved_active_tab_name(self) -> str:
        """Aktif ısı haritası sekmesini çözer (ALL/boş -> seçili eşya sekmesi -> ilk geçerli sekme)."""
        if self._active_tab_name and self._active_tab_name.upper() != "ALL":
            return self._active_tab_name
        if self._audit is not None and self._audit.tab_name:
            return self._audit.tab_name
        for audit in self._tab_audits:
            if self._has_valid_coords(audit) and audit.tab_name:
                return audit.tab_name
        return ""

    def active_tab_audits(self) -> list[ShopItemAudit]:
        """Aktif sekmedeki geçerli koordinatlı ilanları döndürür."""
        if not self._tab_audits:
            return []
        tab = self.resolved_active_tab_name()
        if not tab:
            return []
        return [a for a in self._tab_audits if self._has_valid_coords(a) and a.tab_name == tab]

    def effective_grid_size(self) -> int:
        if self._calibrating:
            return self._grid_size
        g = self._grid_size
        if self._audit is not None and self._has_valid_coords(self._audit):
            gx = self._audit.stash_x if self._audit.stash_x is not None else 0
            gy = self._audit.stash_y if self._audit.stash_y is not None else 0
            gw = max(1, int(getattr(self._audit.item, "grid_w", 1) or 1))
            gh = max(1, int(getattr(self._audit.item, "grid_h", 1) or 1))
            if gx + gw > g or gy + gh > g:
                return 24
        if self._heatmap_enabled or self._triage_enabled:
            for audit in self.active_tab_audits():
                gx = audit.stash_x if audit.stash_x is not None else 0
                gy = audit.stash_y if audit.stash_y is not None else 0
                gw = max(1, int(getattr(audit.item, "grid_w", 1) or 1))
                gh = max(1, int(getattr(audit.item, "grid_h", 1) or 1))
                if gx + gw > g or gy + gh > g:
                    return 24
        return g

    def _cell_rect_for_audit(self, audit: ShopItemAudit | None, g: int, *, local: bool = True) -> QRectF | None:
        if not self._has_valid_coords(audit) or audit is None:
            return None
        assert audit.stash_x is not None and audit.stash_y is not None
        item_x = int(audit.stash_x)
        item_y = int(audit.stash_y)
        item_w = max(1, min(4, int(getattr(audit.item, "grid_w", 1) or 1)))
        item_h = max(1, min(4, int(getattr(audit.item, "grid_h", 1) or 1)))
        if item_x >= g or item_y >= g:
            return None
        cw = self._grid_rect.width() / float(g)
        ch = self._grid_rect.height() / float(g)
        origin_x = float(_PAD_SIDE) if (local and not self._calibrating) else float(self._grid_rect.left())
        origin_y = float(_PAD_TOP) if (local and not self._calibrating) else float(self._grid_rect.top())
        return QRectF(
            origin_x + item_x * cw,
            origin_y + item_y * ch,
            min(item_w, g - item_x) * cw,
            min(item_h, g - item_y) * ch,
        )

    def compute_item_cell_rect(self, *, local: bool = True) -> QRectF | None:
        """Seçili eşyanın ızgara üzerindeki piksel dikdörtgenini hesaplar."""
        return self._cell_rect_for_audit(self._audit, self.effective_grid_size(), local=local)

    def _apply_current_geometry(self) -> None:
        if self._calibrating:
            self.setGeometry(self._grid_rect)
            self._position_cal_card()
        else:
            padded = self._grid_rect.adjusted(-_PAD_SIDE, -_PAD_TOP, _PAD_SIDE, _PAD_BOTTOM)
            self.setGeometry(padded)

    def _refresh_visibility(self) -> None:
        if self._calibrating:
            self._apply_current_geometry()
            self.show()
            self.raise_()
            self._pulse_timer.stop()
            return
        has_single = self._enabled and self._allowed and self.has_valid_target()
        has_heatmap = self._heatmap_enabled and self._allowed and bool(self.active_tab_audits())
        has_triage = self._triage_enabled and self._allowed and bool(self.active_tab_audits())
        should_show = has_single or has_heatmap or has_triage
        if should_show:
            self._apply_current_geometry()
            self.show()
            self.raise_()
            _apply_win32_click_through(self, click_through=True)
            if has_single and not self._reduced_motion:
                if not self._pulse_timer.isActive():
                    self._pulse_timer.start()
            else:
                self._pulse_timer.stop()
        else:
            self._pulse_timer.stop()
            self.hide()

    # --- Kalibrasyon Modu ---

    def start_calibration(self) -> None:
        if self._calibrating:
            self.raise_()
            self.activateWindow()
            return
        self._saved_rect = QRect(self._grid_rect)
        self._saved_grid_size = self._grid_size
        self._grid_12_btn.setChecked(self._grid_size == 12)
        self._grid_24_btn.setChecked(self._grid_size == 24)
        self._calibrating = True
        self._pulse_timer.stop()
        self._apply_window_flags(calibrating=True)
        self._sync_cal_bar_visibility()
        self._apply_current_geometry()
        self.show()
        self.raise_()
        self.activateWindow()
        self.update()

    def _set_cal_grid_size(self, size: int) -> None:
        self._grid_size = 24 if size >= 24 else 12
        self._grid_12_btn.setChecked(self._grid_size == 12)
        self._grid_24_btn.setChecked(self._grid_size == 24)
        self.update()

    def _reset_cal_rect(self) -> None:
        scr = QGuiApplication.screenAt(self._grid_rect.center()) or QGuiApplication.primaryScreen()
        self._grid_rect = default_stash_grid_rect(scr.availableGeometry() if scr else None)
        self._apply_current_geometry()
        self.update()

    def _save_calibration(self) -> None:
        if not self._calibrating:
            return
        self._grid_rect = clamp_stash_rect(QRect(self.geometry()))
        self._saved_rect = QRect(self._grid_rect)
        self._saved_grid_size = self._grid_size
        self._calibrating = False
        self._drag_offset = None
        self._resize_edges = _EDGE_NONE
        self._apply_window_flags(calibrating=False)
        self._sync_cal_bar_visibility()
        self.unsetCursor()
        self._refresh_visibility()
        self.calibration_saved.emit(
            [self._grid_rect.x(), self._grid_rect.y(), self._grid_rect.width(), self._grid_rect.height()],
            self._grid_size,
        )

    def cancel_calibration(self) -> None:
        if not self._calibrating:
            return
        self._grid_rect = QRect(self._saved_rect)
        self._grid_size = self._saved_grid_size
        self._calibrating = False
        self._drag_offset = None
        self._resize_edges = _EDGE_NONE
        self._apply_window_flags(calibrating=False)
        self._sync_cal_bar_visibility()
        self.unsetCursor()
        self._refresh_visibility()
        self.calibration_cancelled.emit()

    # --- Animasyon ---

    def _tick_pulse(self) -> None:
        self._pulse_phase = (self._pulse_phase + 0.22) % 6.2831853
        if self.isVisible() and not self._calibrating:
            self.update()

    # --- Boyama ---

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._calibrating:
            self._paint_calibration(painter)
        else:
            has_single = self._enabled and self.has_valid_target()
            show_grid = self._triage_enabled or self._heatmap_enabled
            tab_audits = self.active_tab_audits() if show_grid else []
            if has_single or tab_audits:
                self._paint_corner_brackets(painter)
            if tab_audits:
                if self._triage_enabled:
                    self._paint_triage(painter, tab_audits)
                else:
                    self._paint_heatmap(painter, tab_audits)
            if has_single:
                self._paint_highlight(painter)
        painter.end()

    def _paint_corner_brackets(self, painter: QPainter) -> None:
        gx = float(_PAD_SIDE)
        gy = float(_PAD_TOP)
        gw = float(self._grid_rect.width())
        gh = float(self._grid_rect.height())
        corner_len = 16.0
        bracket_pen = QPen(QColor(243, 202, 99, 95), 1.5)
        painter.setPen(bracket_pen)
        for bx, by, dx, dy in (
            (gx, gy, 1, 1),
            (gx + gw, gy, -1, 1),
            (gx, gy + gh, 1, -1),
            (gx + gw, gy + gh, -1, -1),
        ):
            painter.drawLine(int(bx), int(by), int(bx + dx * corner_len), int(by))
            painter.drawLine(int(bx), int(by), int(bx), int(by + dy * corner_len))

    def _paint_heatmap(self, painter: QPainter, audits: list[ShopItemAudit]) -> None:
        g = self.effective_grid_size()
        gx = float(_PAD_SIDE)
        gy = float(_PAD_TOP)
        gw = float(self._grid_rect.width())
        gh = float(self._grid_rect.height())

        # Çok hafif ızgara sınır çizgisi
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(148, 163, 184, 48), 1.0))
        painter.drawRect(QRectF(gx, gy, gw, gh))

        selected_id = self._audit.listing_id if (self._enabled and self._audit is not None) else ""
        n_low = 0
        n_fair = 0
        n_high_stale = 0

        badge_font = QFont(self.font())
        badge_font.setPointSize(7)
        badge_font.setBold(True)
        badge_fm = QFontMetrics(badge_font)

        for audit in audits:
            cell = self._cell_rect_for_audit(audit, g, local=True)
            if cell is None:
                continue
            fill_col, border_col, micro = heatmap_cell_style(audit)
            is_pending = audit.verdict == "pending" and not (
                bool(audit.stale) or (audit.age_hours is not None and audit.age_hours >= 48.0)
            )
            if audit.verdict in ("very_low", "low"):
                n_low += 1
            elif audit.verdict in ("high", "very_high", "stale") or (
                bool(audit.stale) or (audit.age_hours is not None and audit.age_hours >= 48.0)
            ):
                n_high_stale += 1
            elif audit.verdict == "fair":
                n_fair += 1

            # Mikro köşe rozeti (hücre >= 24px olduğunda okunabilir kalır)
            is_selected = bool(
                self._enabled
                and self._audit is not None
                and ((selected_id and audit.listing_id == selected_id) or audit is self._audit)
            )
            inner = cell.adjusted(1.5, 1.5, -1.5, -1.5)
            border_width = 1.0 if is_pending else 1.8
            painter.setBrush(fill_col)
            painter.setPen(Qt.PenStyle.NoPen if is_selected else QPen(border_col, border_width))
            painter.drawRoundedRect(inner, 2.5, 2.5)

            if micro and not is_selected and min(cell.width(), cell.height()) >= 24.0:
                painter.setFont(badge_font)
                tw = badge_fm.horizontalAdvance(micro)
                th = badge_fm.height()
                bw = min(inner.width() - 2.0, tw + 6.0)
                bh = min(inner.height() - 2.0, th + 2.0)
                if bw >= 10.0 and bh >= 10.0:
                    br = QRectF(inner.right() - bw - 1.5, inner.top() + 1.5, bw, bh)
                    painter.setBrush(QColor(15, 18, 27, 212))
                    painter.setPen(QPen(border_col, 0.8))
                    painter.drawRoundedRect(br, 3.0, 3.0)
                    painter.setPen(border_col.lighter(128))
                    painter.drawText(br, Qt.AlignmentFlag.AlignCenter, micro)

        # Alt boşlukta kompakt sekme özeti / renk göstergesi
        tab_name = self.resolved_active_tab_name()
        parts: list[str] = [f"[{tab_name}]"] if tab_name else []
        if g == 24:
            parts.append("24×24")
        if n_low:
            parts.append(f"↑{n_low}")
        if n_fair:
            parts.append(f"✓{n_fair}")
        if n_high_stale:
            parts.append(f"↓{n_high_stale}")
        if parts:
            summary_text = " · ".join(parts)
            leg_font = QFont(self.font())
            leg_font.setPointSize(8)
            leg_font.setBold(True)
            painter.setFont(leg_font)
            fm = QFontMetrics(leg_font)
            lw = fm.horizontalAdvance(summary_text) + 14.0
            lh = min(float(_PAD_BOTTOM - 8), float(fm.height() + 5))
            lx = gx + (gw - lw) / 2.0
            lx = max(4.0, min(lx, float(self.width()) - lw - 4.0))
            ly = gy + gh + 5.0
            leg_rect = QRectF(lx, ly, lw, lh)
            painter.setBrush(QColor(15, 18, 27, 222))
            painter.setPen(QPen(QColor(148, 163, 184, 150), 1.0))
            painter.drawRoundedRect(leg_rect, 5.0, 5.0)
            painter.setPen(QColor(226, 232, 240))
            painter.drawText(leg_rect, Qt.AlignmentFlag.AlignCenter, summary_text)

    def _paint_triage(self, painter: QPainter, audits: list[ShopItemAudit]) -> None:
        g = self.effective_grid_size()
        gx = float(_PAD_SIDE)
        gy = float(_PAD_TOP)
        gw = float(self._grid_rect.width())
        gh = float(self._grid_rect.height())

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(148, 163, 184, 52), 1.0))
        painter.drawRect(QRectF(gx, gy, gw, gh))

        selected_id = self._audit.listing_id if (self._enabled and self._audit is not None) else ""
        n_gold = 0
        n_blue = 0
        n_dim = 0

        badge_font = QFont(self.font())
        badge_font.setPointSize(7)
        badge_font.setBold(True)
        badge_fm = QFontMetrics(badge_font)

        for audit in audits:
            cell = self._cell_rect_for_audit(audit, g, local=True)
            if cell is None:
                continue
            tier = self._triage_map.get(audit.listing_id, "dim")
            fill_col, border_col, micro = triage_cell_style(tier)
            if tier == "gold":
                n_gold += 1
            elif tier == "blue":
                n_blue += 1
            else:
                n_dim += 1

            is_selected = bool(
                self._enabled
                and self._audit is not None
                and ((selected_id and audit.listing_id == selected_id) or audit is self._audit)
            )
            inner = cell.adjusted(1.5, 1.5, -1.5, -1.5)
            border_width = 2.0 if tier == "gold" else (1.6 if tier == "blue" else 1.0)
            painter.setBrush(fill_col)
            painter.setPen(Qt.PenStyle.NoPen if is_selected else QPen(border_col, border_width))
            painter.drawRoundedRect(inner, 2.5, 2.5)

            if micro and not is_selected and min(cell.width(), cell.height()) >= 18.0:
                if tier == "dim" and min(cell.width(), cell.height()) < 24.0:
                    continue
                painter.setFont(badge_font)
                tw = badge_fm.horizontalAdvance(micro)
                th = badge_fm.height()
                bw = min(inner.width() - 2.0, tw + 5.0)
                bh = min(inner.height() - 2.0, th + 1.0)
                if bw >= 9.0 and bh >= 9.0:
                    br = QRectF(inner.right() - bw - 1.0, inner.top() + 1.0, bw, bh)
                    painter.setBrush(QColor(15, 18, 27, 210))
                    painter.setPen(QPen(border_col, 0.8))
                    painter.drawRoundedRect(br, 3.0, 3.0)
                    painter.setPen(border_col.lighter(128))
                    painter.drawText(br, Qt.AlignmentFlag.AlignCenter, micro)

        # Alt boşlukta sade triage renk göstergesi
        tab_name = self.resolved_active_tab_name()
        legend_parts: list[str] = []
        if tab_name:
            legend_parts.append(f"[{tab_name}]")
        legend_parts.append(f"★ Gold ({n_gold})" if n_gold else "★ Gold")
        legend_parts.append(f"● Blue ({n_blue})" if n_blue else "● Blue")
        legend_parts.append(f"· Dim ({n_dim})" if n_dim else "· Dim")
        legend_text = " · ".join(legend_parts)

        leg_font = QFont(self.font())
        leg_font.setPointSize(8)
        leg_font.setBold(True)
        painter.setFont(leg_font)
        fm = QFontMetrics(leg_font)
        lw = fm.horizontalAdvance(legend_text) + 14.0
        if lw > float(self.width()) - 8.0:
            legend_text = "★ Gold · ● Blue · · Dim"
            lw = fm.horizontalAdvance(legend_text) + 14.0
        lh = min(float(_PAD_BOTTOM - 8), float(fm.height() + 5))
        lx = gx + (gw - lw) / 2.0
        lx = max(4.0, min(lx, float(self.width()) - lw - 4.0))
        ly = gy + gh + 5.0
        leg_rect = QRectF(lx, ly, lw, lh)
        painter.setBrush(QColor(15, 18, 27, 226))
        painter.setPen(QPen(QColor(243, 202, 99, 140), 1.0))
        painter.drawRoundedRect(leg_rect, 5.0, 5.0)
        painter.setPen(QColor(226, 232, 240))
        painter.drawText(leg_rect, Qt.AlignmentFlag.AlignCenter, legend_text)

    def _paint_calibration(self, painter: QPainter) -> None:
        w = self.width()
        h = self.height()
        painter.fillRect(QRectF(0, 0, w, h), QColor(20, 16, 8, 92))

        g = self._grid_size
        cw = w / float(g)
        ch = h / float(g)
        grid_pen = QPen(QColor(243, 202, 99, 105 if g == 12 else 72), 1.0)
        painter.setPen(grid_pen)
        for i in range(1, g):
            px = i * cw
            py = i * ch
            painter.drawLine(int(round(px)), 0, int(round(px)), h)
            painter.drawLine(0, int(round(py)), w, int(round(py)))

        outer_pen = QPen(QColor(243, 202, 99, 235), 2.5)
        painter.setPen(outer_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(1.25, 1.25, w - 2.5, h - 2.5))

        # Köşe tutamaçları
        painter.setBrush(QColor(243, 202, 99, 240))
        painter.setPen(Qt.PenStyle.NoPen)
        sz = 10
        for cx, cy in ((0, 0), (w - sz, 0), (0, h - sz), (w - sz, h - sz)):
            painter.drawRect(cx, cy, sz, sz)

    def _paint_highlight(self, painter: QPainter) -> None:
        cell = self.compute_item_cell_rect(local=True)
        if cell is None or self._audit is None:
            return

        pulse = 0.5 + 0.5 * math.sin(self._pulse_phase)
        gx = float(_PAD_SIDE)
        gy = float(_PAD_TOP)

        # Hafif eksen kılavuz çizgileri
        guide_pen = QPen(QColor(243, 202, 99, 55), 1.0, Qt.PenStyle.DashLine)
        painter.setPen(guide_pen)
        cx = cell.center().x()
        cy = cell.center().y()
        painter.drawLine(int(cx), int(gy), int(cx), int(cell.top()))
        painter.drawLine(int(gx), int(cy), int(cell.left()), int(cy))

        # Dış parlama katmanı
        glow_alpha = int(70 + pulse * 85)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for spread, alpha_scale, width in ((6.0, 0.35, 3.0), (3.0, 0.65, 2.5)):
            glow_pen = QPen(QColor(243, 202, 99, int(glow_alpha * alpha_scale)), width)
            painter.setPen(glow_pen)
            painter.drawRoundedRect(cell.adjusted(-spread, -spread, spread, spread), 5.0, 5.0)

        # Yarı saydam iç dolgu + parlak altın çerçeve
        fill_alpha = int(34 + pulse * 28)
        painter.setBrush(QColor(243, 202, 99, fill_alpha))
        painter.setPen(QPen(QColor(255, 224, 118, 245), 2.5))
        painter.drawRoundedRect(cell, 3.0, 3.0)

        # Parlak köşe vurguları
        c_pen = QPen(QColor(255, 244, 196, 255), 3.0)
        painter.setPen(c_pen)
        cl = max(6.0, min(14.0, min(cell.width(), cell.height()) * 0.32))
        for bx, by, dx, dy in (
            (cell.left(), cell.top(), 1, 1),
            (cell.right(), cell.top(), -1, 1),
            (cell.left(), cell.bottom(), 1, -1),
            (cell.right(), cell.bottom(), -1, -1),
        ):
            painter.drawLine(int(bx), int(by), int(bx + dx * cl), int(by))
            painter.drawLine(int(bx), int(by), int(bx), int(by + dy * cl))

        # Rozet etiketi ([sekme] Eşya Adı · x,y)
        sx = (self._audit.stash_x or 0) + 1
        sy = (self._audit.stash_y or 0) + 1
        title = self._audit.item.name or self._audit.item.base_type or self._audit.item.display_title
        if len(title) > 26:
            title = title[:25] + "…"
        badge_text = t("dash.shop.hl.cell_badge", tab=self._audit.tab_name, title=title, x=sx, y=sy)
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        tw = fm.horizontalAdvance(badge_text)
        th = fm.height()
        bw = tw + 16
        bh = th + 8
        bx = cell.center().x() - bw / 2.0
        bx = max(4.0, min(bx, float(self.width()) - bw - 4.0))
        if cell.top() - bh - 8.0 >= 2.0:
            by = cell.top() - bh - 8.0
        else:
            by = min(float(self.height()) - bh - 2.0, cell.bottom() + 8.0)
        badge_rect = QRectF(bx, by, bw, bh)
        painter.setBrush(QColor(15, 18, 27, 232))
        painter.setPen(QPen(QColor(243, 202, 99, 225), 1.4))
        painter.drawRoundedRect(badge_rect, 6.0, 6.0)
        painter.setPen(QColor(251, 228, 160))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

    # --- Kalibrasyon Etkileşimleri ---

    def _hit_test_edges(self, pos: QPoint) -> int:
        edges = _EDGE_NONE
        if pos.x() <= _EDGE_MARGIN:
            edges |= _EDGE_LEFT
        elif pos.x() >= self.width() - _EDGE_MARGIN:
            edges |= _EDGE_RIGHT
        if pos.y() <= _EDGE_MARGIN:
            edges |= _EDGE_TOP
        elif pos.y() >= self.height() - _EDGE_MARGIN:
            edges |= _EDGE_BOTTOM
        return edges

    def _update_cal_cursor(self, edges: int) -> None:
        if (edges & _EDGE_LEFT and edges & _EDGE_TOP) or (edges & _EDGE_RIGHT and edges & _EDGE_BOTTOM):
            self.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
        elif (edges & _EDGE_RIGHT and edges & _EDGE_TOP) or (edges & _EDGE_LEFT and edges & _EDGE_BOTTOM):
            self.setCursor(QCursor(Qt.CursorShape.SizeBDiagCursor))
        elif edges & (_EDGE_LEFT | _EDGE_RIGHT):
            self.setCursor(QCursor(Qt.CursorShape.SizeHorCursor))
        elif edges & (_EDGE_TOP | _EDGE_BOTTOM):
            self.setCursor(QCursor(Qt.CursorShape.SizeVerCursor))
        else:
            self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._calibrating:
            self._position_cal_card()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._calibrating and event.key() == Qt.Key.Key_Escape:
            event.accept()
            self.cancel_calibration()
            return
        if self._calibrating and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            self._save_calibration()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if not self._calibrating or event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position().toPoint()
        edges = self._hit_test_edges(pos)
        if edges != _EDGE_NONE:
            self._resize_edges = edges
            self._resize_start_global = event.globalPosition().toPoint()
            self._resize_start_geom = QRect(self.geometry())
            event.accept()
            return
        self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._calibrating:
            super().mouseMoveEvent(event)
            return
        if self._resize_edges != _EDGE_NONE and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._resize_start_global
            g = QRect(self._resize_start_geom)
            if self._resize_edges & _EDGE_LEFT:
                new_left = min(g.right() - _MIN_GRID_SIZE + 1, g.left() + delta.x())
                g.setLeft(new_left)
            if self._resize_edges & _EDGE_RIGHT:
                g.setWidth(max(_MIN_GRID_SIZE, self._resize_start_geom.width() + delta.x()))
            if self._resize_edges & _EDGE_TOP:
                new_top = min(g.bottom() - _MIN_GRID_SIZE + 1, g.top() + delta.y())
                g.setTop(new_top)
            if self._resize_edges & _EDGE_BOTTOM:
                g.setHeight(max(_MIN_GRID_SIZE, self._resize_start_geom.height() + delta.y()))
            self._grid_rect = g
            self.setGeometry(g)
            self.update()
            event.accept()
            return
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._grid_rect = QRect(self.geometry())
            event.accept()
            return
        self._update_cal_cursor(self._hit_test_edges(event.position().toPoint()))

    def mouseReleaseEvent(self, event) -> None:
        if self._calibrating:
            self._drag_offset = None
            self._resize_edges = _EDGE_NONE
            self._grid_rect = QRect(self.geometry())
            event.accept()
            return
        super().mouseReleaseEvent(event)

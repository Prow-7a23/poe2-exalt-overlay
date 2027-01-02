"""Smooth-scrolling PoE 2 News Marquee Ticker & Urgent Maintenance Alert Banner."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QFont,
    QFontMetrics,
    QHideEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPen,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..i18n import t
from ..news_client import NewsFeedSnapshot, NewsItem, ServerNotice

_CATEGORY_STYLE: dict[str, tuple[str, str, str]] = {
    # category: (bg_hex, border_hex, text_hex)
    "maintenance": ("#4A171D", "#D94654", "#FFD5D9"),
    "hotfix": ("#3D2A0D", "#D99A2B", "#FFE09E"),
    "patch": ("#162A3E", "#4D88C4", "#C2E0FF"),
    "announcement": ("#2C2512", "#B58D35", "#F7DC8C"),
    "dev_post": ("#1D2233", "#4F5D7D", "#CBD6EE"),
}


@dataclass
class _TickerSegment:
    item: NewsItem
    x: float
    width: float
    badge_text: str
    badge_width: float
    title_text: str
    title_width: float


class _MarqueeViewport(QWidget):
    """QPainter-powered smooth horizontal marquee with hover-pause and clickable headlines."""

    item_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(22)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

        self._items: list[NewsItem] = []
        self._placeholder_text: str = ""
        self._segments: list[_TickerSegment] = []
        self._total_track_width: float = 0.0
        self._scroll_x: float = 0.0
        self._hovered_idx: int = -1
        self._paused: bool = False
        self._reduced_motion: bool = False
        self._bg_color = QColor("#131722")
        self._sep_gap = 24.0
        self._badge_pad_x = 6.0
        self._badge_to_title = 6.0
        self._speed_px_per_tick = 1.4  # ~42 px/s at 33 ms (~30 FPS)

        self._title_font = QFont()
        self._title_font.setPixelSize(11)
        self._title_font.setWeight(QFont.Weight.DemiBold)

        self._badge_font = QFont()
        self._badge_font.setPixelSize(9)
        self._badge_font.setWeight(QFont.Weight.Bold)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_tick)

    def set_reduced_motion(self, enabled: bool) -> None:
        self._reduced_motion = bool(enabled)
        if self._reduced_motion:
            self._scroll_x = 0.0
        self._sync_timer()
        self.update()

    def set_items(self, items: list[NewsItem]) -> None:
        self._items = list(items)
        self._hovered_idx = -1
        self._scroll_x = 0.0
        self._rebuild_layout()
        self._sync_timer()
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder_text = text or ""
        if not self._items:
            self.update()

    def retranslate(self) -> None:
        self._rebuild_layout()
        self._sync_timer()
        self.update()

    def stop(self) -> None:
        if self._timer.isActive():
            self._timer.stop()

    def _category_label(self, category: str) -> str:
        return t(f"news.cat.{category}") if category in _CATEGORY_STYLE else t("news.cat.announcement")

    def _rebuild_layout(self) -> None:
        self._segments.clear()
        if not self._items:
            self._total_track_width = 0.0
            return

        fm_title = QFontMetrics(self._title_font)
        fm_badge = QFontMetrics(self._badge_font)
        cur_x = 4.0
        for item in self._items:
            b_txt = self._category_label(item.category)
            b_w = float(fm_badge.horizontalAdvance(b_txt)) + self._badge_pad_x * 2.0
            t_w = float(fm_title.horizontalAdvance(item.title))
            seg_w = b_w + self._badge_to_title + t_w
            self._segments.append(
                _TickerSegment(
                    item=item,
                    x=cur_x,
                    width=seg_w,
                    badge_text=b_txt,
                    badge_width=b_w,
                    title_text=item.title,
                    title_width=t_w,
                )
            )
            cur_x += seg_w + self._sep_gap
        self._total_track_width = cur_x

    def _should_scroll(self) -> bool:
        if self._reduced_motion:
            return False
        win = self.window()
        if win is not None and (not win.isVisible() or win.isMinimized()):
            return False
        return (
            self.isVisible()
            and bool(self._segments)
            and self._total_track_width > max(1, self.width())
        )

    def _sync_timer(self) -> None:
        if self._should_scroll() and not self._paused:
            if not self._timer.isActive():
                self._timer.start()
        elif self._timer.isActive():
            self._timer.stop()

    def _on_tick(self) -> None:
        if not self._should_scroll() or self._paused:
            self._sync_timer()
            return
        self._scroll_x += self._speed_px_per_tick
        if self._total_track_width > 0 and self._scroll_x >= self._total_track_width:
            self._scroll_x -= self._total_track_width
        self.update()

    def _hit_test(self, px: float) -> int:
        if not self._segments:
            return -1
        scroll = self._should_scroll()
        track_w = self._total_track_width
        copies = (0.0, track_w) if scroll else (0.0,)
        for offset in copies:
            for idx, seg in enumerate(self._segments):
                sx = seg.x - (self._scroll_x if scroll else 0.0) + offset
                if sx <= px <= sx + seg.width:
                    return idx
        return -1

    def _format_tooltip(self, item: NewsItem) -> str:
        lines: list[str] = [item.title]
        meta_parts: list[str] = []
        src_map = {
            "steam": "Steam Official",
            "ggg_tracker": "GGG Tracker",
            "poe2db": "PoE2DB",
        }
        meta_parts.append(src_map.get(item.source, item.source))
        if item.published_at > 0:
            try:
                meta_parts.append(datetime.fromtimestamp(item.published_at).strftime("%Y-%m-%d %H:%M"))
            except Exception:
                pass
        if meta_parts:
            lines.append(" · ".join(meta_parts))
        if item.summary:
            lines.append("")
            lines.append(item.summary)
        lines.append("")
        lines.append(t("news.click_tip"))
        return "\n".join(lines)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event: QHideEvent) -> None:
        self.stop()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.stop()
        super().closeEvent(event)

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._sync_timer()

    def enterEvent(self, event) -> None:  # type: ignore[override]
        self._paused = True
        self._sync_timer()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._paused = False
        self._hovered_idx = -1
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._sync_timer()
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx = self._hit_test(event.position().x())
        if idx != self._hovered_idx:
            self._hovered_idx = idx
            if 0 <= idx < len(self._segments):
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                self.setToolTip(self._format_tooltip(self._segments[idx].item))
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
                self.setToolTip("")
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._hit_test(event.position().x())
            if 0 <= idx < len(self._segments):
                url = self._segments[idx].item.url
                if url.startswith(("http://", "https://")):
                    self.item_clicked.emit(url)
                    return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width()
        h = self.height()

        if not self._segments:
            p.setFont(self._title_font)
            p.setPen(QColor("#7E89A3"))
            p.drawText(QRectF(4, 0, max(10, w - 8), h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._placeholder_text)
            p.end()
            return

        scroll = self._should_scroll()
        track_w = self._total_track_width
        copies = (0.0, track_w) if scroll else (0.0,)
        fm_title = QFontMetrics(self._title_font)
        sep_pen = QPen(QColor("#49556F"))

        for offset in copies:
            for idx, seg in enumerate(self._segments):
                sx = seg.x - (self._scroll_x if scroll else 0.0) + offset
                if sx + seg.width + self._sep_gap < 0 or sx > w:
                    continue

                bg_hex, bd_hex, fg_hex = _CATEGORY_STYLE.get(
                    seg.item.category, _CATEGORY_STYLE["announcement"]
                )
                pill_rect = QRectF(sx, 3.0, seg.badge_width, h - 6.0)
                p.setBrush(QColor(bg_hex))
                p.setPen(QPen(QColor(bd_hex), 1.0))
                p.drawRoundedRect(pill_rect, 3.5, 3.5)

                p.setFont(self._badge_font)
                p.setPen(QColor(fg_hex))
                p.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, seg.badge_text)

                title_x = sx + seg.badge_width + self._badge_to_title
                is_hovered = idx == self._hovered_idx
                f = QFont(self._title_font)
                f.setUnderline(is_hovered)
                p.setFont(f)
                if is_hovered:
                    p.setPen(QColor("#FFF3C4"))
                elif seg.item.is_urgent:
                    p.setPen(QColor("#FF9DA5"))
                elif seg.item.category == "hotfix":
                    p.setPen(QColor("#FFE09E"))
                else:
                    p.setPen(QColor("#D7DFEF"))

                title_rect = QRectF(title_x, 0.0, seg.title_width + 2.0, h)
                p.drawText(title_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, seg.title_text)

                # Separator diamond between headlines
                sep_cx = sx + seg.width + self._sep_gap * 0.5
                p.setPen(sep_pen)
                p.setFont(self._badge_font)
                p.drawText(
                    QRectF(sep_cx - 6.0, 0.0, 12.0, h),
                    Qt.AlignmentFlag.AlignCenter,
                    "◆",
                )

        # Edge fade gradients to blend cleanly into ticker frame
        if w > 36:
            bg_opaque = QColor(self._bg_color)
            bg_trans = QColor(self._bg_color)
            bg_trans.setAlpha(0)
            left_grad = QLinearGradient(0, 0, 14, 0)
            left_grad.setColorAt(0.0, bg_opaque)
            left_grad.setColorAt(1.0, bg_trans)
            p.fillRect(QRectF(0, 0, 14, h), left_grad)

            right_grad = QLinearGradient(w - 14, 0, w, 0)
            right_grad.setColorAt(0.0, bg_trans)
            right_grad.setColorAt(1.0, bg_opaque)
            p.fillRect(QRectF(w - 14, 0, 14, h), right_grad)

        p.end()


class MaintenanceAlertBanner(QFrame):
    """Urgent PoE 2 server restart / maintenance banner modeled after GGG's in-site notice."""

    details_clicked = Signal(str)
    dismissed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MaintenanceBannerUrgent")
        self.setFixedHeight(28)
        self._notice: ServerNotice | None = None
        self._dismissed_ids: set[str] = set()
        self._alerts_enabled = True

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 2, 8, 2)
        lay.setSpacing(8)

        self.badge_lbl = QLabel()
        self.badge_lbl.setStyleSheet("color:#FF8B94;font-size:10px;font-weight:800;background:transparent;")
        lay.addWidget(self.badge_lbl)

        self.msg_lbl = QLabel("")
        self.msg_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.msg_lbl.setStyleSheet("color:#FFE8EA;font-size:11px;font-weight:600;background:transparent;")
        lay.addWidget(self.msg_lbl, 1)

        self.details_btn = QPushButton()
        self.details_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_btn.setFixedHeight(20)
        self.details_btn.setStyleSheet(
            "QPushButton { background: rgba(255,90,103,0.18); border: 1px solid #E05260; "
            "border-radius: 4px; color: #FFE3E6; font-size: 10px; font-weight: 700; padding: 0 7px; }"
            "QPushButton:hover { background: rgba(255,90,103,0.34); border-color: #FFADB4; }"
        )
        self.details_btn.clicked.connect(self._on_details)
        self.details_btn.hide()
        lay.addWidget(self.details_btn)

        self.dismiss_btn = QPushButton("×")
        self.dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dismiss_btn.setFixedSize(20, 20)
        self.dismiss_btn.setStyleSheet(
            "QPushButton { background: transparent; border: 1px solid rgba(255,155,165,0.35); "
            "border-radius: 4px; color: #FFC7CC; font-size: 12px; font-weight: 700; padding: 0; }"
            "QPushButton:hover { background: rgba(255,90,103,0.30); border-color: #FF9BA5; color: #FFFFFF; }"
        )
        self.dismiss_btn.clicked.connect(self._on_dismiss)
        lay.addWidget(self.dismiss_btn)

        self._apply_severity_style("urgent")
        self.retranslate_ui()
        self.hide()

    def _apply_severity_style(self, severity: str) -> None:
        if severity == "warning":
            self.setObjectName("MaintenanceBannerWarning")
            self.setStyleSheet(
                "QFrame#MaintenanceBannerWarning {"
                "  background-color: #2C2111;"
                "  border: 1px solid #B38328;"
                "  border-left: 3px solid #F3CA63;"
                "  border-radius: 5px;"
                "}"
            )
            self.badge_lbl.setStyleSheet("color:#F3CA63;font-size:10px;font-weight:800;background:transparent;")
            self.msg_lbl.setStyleSheet("color:#FFF0C2;font-size:11px;font-weight:600;background:transparent;")
        else:
            self.setObjectName("MaintenanceBannerUrgent")
            self.setStyleSheet(
                "QFrame#MaintenanceBannerUrgent {"
                "  background-color: #2D1115;"
                "  border: 1px solid #C83E4D;"
                "  border-left: 3px solid #FF5A67;"
                "  border-radius: 5px;"
                "}"
            )
            self.badge_lbl.setStyleSheet("color:#FF8B94;font-size:10px;font-weight:800;background:transparent;")
            self.msg_lbl.setStyleSheet("color:#FFE8EA;font-size:11px;font-weight:600;background:transparent;")

    def _render(self) -> None:
        notice = self._notice
        if (
            not self._alerts_enabled
            or notice is None
            or (notice.id and notice.id in self._dismissed_ids)
        ):
            self.hide()
            return
        msg = notice.message.strip() or (
            t("news.maint.api_503") if notice.source == "api_503" else ""
        )
        if not msg:
            self.hide()
            return
        self._apply_severity_style(notice.severity)
        self.msg_lbl.setText(msg)
        self.msg_lbl.setToolTip(msg)
        self.details_btn.setVisible(bool(notice.url))
        self.show()

    def set_alerts_enabled(self, enabled: bool) -> None:
        self._alerts_enabled = bool(enabled)
        self._render()

    def set_notice(self, notice: ServerNotice | None) -> None:
        self._notice = notice
        self._render()

    def reset_dismissed(self) -> None:
        self._dismissed_ids.clear()
        self._render()

    def retranslate_ui(self) -> None:
        self.badge_lbl.setText(t("news.maint.badge"))
        self.details_btn.setText(t("news.maint.details"))
        self.dismiss_btn.setToolTip(t("news.maint.dismiss_tip"))
        self._render()

    def _on_details(self) -> None:
        if self._notice is not None and self._notice.url:
            self.details_clicked.emit(self._notice.url)

    def _on_dismiss(self) -> None:
        nid = self._notice.id if self._notice is not None else ""
        if nid:
            self._dismissed_ids.add(nid)
        self.hide()
        if nid:
            self.dismissed.emit(nid)


class NewsTickerBar(QWidget):
    """Composite top-bar widget holding the MaintenanceAlertBanner + scrolling News Marquee."""

    open_url_requested = Signal(str)
    refresh_requested = Signal()
    notice_dismissed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ticker_enabled = True
        self._alerts_enabled = True
        self._has_loaded_once = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        self.maintenance_banner = MaintenanceAlertBanner(self)
        self.maintenance_banner.details_clicked.connect(self.open_url_requested.emit)
        self.maintenance_banner.dismissed.connect(self._on_banner_dismissed)
        lay.addWidget(self.maintenance_banner)

        self.ticker_frame = QFrame(self)
        self.ticker_frame.setObjectName("NewsTickerFrame")
        self.ticker_frame.setFixedHeight(24)
        self.ticker_frame.setStyleSheet(
            "QFrame#NewsTickerFrame {"
            "  background-color: #131722;"
            "  border: 1px solid #353E52;"
            "  border-radius: 6px;"
            "}"
        )
        t_lay = QHBoxLayout(self.ticker_frame)
        t_lay.setContentsMargins(6, 1, 5, 1)
        t_lay.setSpacing(6)

        self.badge_lbl = QLabel()
        self.badge_lbl.setStyleSheet(
            "background-color: #2A2212; border: 1px solid #9D7A2F; border-radius: 4px; "
            "color: #F3CA63; font-size: 9px; font-weight: 800; padding: 1px 6px;"
        )
        t_lay.addWidget(self.badge_lbl)

        self.marquee = _MarqueeViewport(self.ticker_frame)
        self.marquee.item_clicked.connect(self.open_url_requested.emit)
        t_lay.addWidget(self.marquee, 1)

        self.refresh_btn = QPushButton("↻")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.setFixedSize(20, 18)
        self.refresh_btn.setStyleSheet(
            "QPushButton { background: #1A2130; border: 1px solid #344059; border-radius: 4px; "
            "color: #9EB2D4; font-size: 11px; font-weight: 700; padding: 0; }"
            "QPushButton:hover { border-color: #F3CA63; color: #F3CA63; background: #262317; }"
        )
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        t_lay.addWidget(self.refresh_btn)

        lay.addWidget(self.ticker_frame)

        self.retranslate_ui()
        self._sync_outer_visibility()

    def _on_banner_dismissed(self, notice_id: str) -> None:
        self._sync_outer_visibility()
        self.notice_dismissed.emit(notice_id)

    def _sync_outer_visibility(self) -> None:
        self.ticker_frame.setVisible(self._ticker_enabled)
        show_any = self._ticker_enabled or not self.maintenance_banner.isHidden()
        self.setVisible(show_any)
        if not self._ticker_enabled:
            self.marquee.stop()

    def set_ticker_enabled(self, enabled: bool) -> None:
        self._ticker_enabled = bool(enabled)
        self._sync_outer_visibility()

    def set_alerts_enabled(self, enabled: bool) -> None:
        self._alerts_enabled = bool(enabled)
        self.maintenance_banner.set_alerts_enabled(self._alerts_enabled)
        self._sync_outer_visibility()

    def set_news_snapshot(self, snapshot: NewsFeedSnapshot | None) -> None:
        self._has_loaded_once = True
        if snapshot is None or not snapshot.items:
            self.marquee.set_placeholder(t("news.empty"))
            self.marquee.set_items([])
        else:
            self.marquee.set_items(snapshot.items)
        self._sync_outer_visibility()

    def set_server_notice(self, notice: ServerNotice | None) -> None:
        self.maintenance_banner.set_notice(notice)
        self._sync_outer_visibility()

    def set_reduced_motion(self, enabled: bool) -> None:
        self.marquee.set_reduced_motion(enabled)

    def retranslate_ui(self) -> None:
        self.badge_lbl.setText(t("news.badge"))
        self.refresh_btn.setToolTip(t("news.refresh_tip"))
        self.refresh_btn.setAccessibleName(t("news.refresh_tip"))
        self.marquee.set_placeholder(t("news.empty") if self._has_loaded_once else t("news.loading"))
        self.marquee.retranslate()
        self.maintenance_banner.retranslate_ui()
        self._sync_outer_visibility()

    def stop(self) -> None:
        self.marquee.stop()

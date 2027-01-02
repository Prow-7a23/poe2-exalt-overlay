"""PoE 2 Craft & Soket Simülatörü için etkileşimli eşya + soket önizleme kartı ve soketlenebilir ikon yardımcıları."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QToolTip, QWidget

from ..icon_resolver import get_icon_resolver
from ..models import ParsedItem
from .item_preview_popup import _get_icon_fetcher
from .theme import rarity_color

_FAM_PALETTE: dict[str, tuple[str, str, str]] = {
    # family: (bg_fill, border, glyph_accent)
    "Rune": ("#132238", "#5FA4FF", "#BCE0FF"),
    "SoulCore": ("#2C220F", "#E6B84C", "#FFF0B8"),
    "Idol": ("#112A20", "#45D48E", "#B6FCE0"),
    "AbyssalEye": ("#261533", "#C778F0", "#F0CEFF"),
}

_FALLBACK_PIX_CACHE: dict[tuple[str, int], QPixmap] = {}


def make_socketable_fallback_pixmap(family: str, size: int = 24) -> QPixmap:
    """Gerçek oyun içi PNG indirilirken/yokken kullanılacak keskin PoE 2 aile simgesi."""
    key = (family or "Rune", int(size))
    cached = _FALLBACK_PIX_CACHE.get(key)
    if cached is not None:
        return cached

    bg_hex, brd_hex, fg_hex = _FAM_PALETTE.get(family, _FAM_PALETTE["Rune"])
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    cx = size * 0.5
    cy = size * 0.5
    r = size * 0.42

    grad = QRadialGradient(cx, cy - r * 0.2, r * 1.15)
    grad.setColorAt(0.0, QColor(brd_hex).darker(140))
    grad.setColorAt(1.0, QColor(bg_hex))
    p.setBrush(QBrush(grad))
    p.setPen(QPen(QColor(brd_hex), max(1.1, size * 0.06)))

    if family == "Rune":
        # Carved runestone hexagon
        poly = QPolygonF([
            QPointF(cx, cy - r),
            QPointF(cx + r * 0.78, cy - r * 0.48),
            QPointF(cx + r * 0.78, cy + r * 0.48),
            QPointF(cx, cy + r),
            QPointF(cx - r * 0.78, cy + r * 0.48),
            QPointF(cx - r * 0.78, cy - r * 0.48),
        ])
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(fg_hex), max(1.3, size * 0.075), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, cy - r * 0.48), QPointF(cx, cy + r * 0.48))
        p.drawLine(QPointF(cx - r * 0.32, cy - r * 0.16), QPointF(cx, cy - r * 0.42))
        p.drawLine(QPointF(cx + r * 0.32, cy + r * 0.16), QPointF(cx, cy + r * 0.42))
    elif family == "SoulCore":
        # Glowing circular soul core orb
        p.drawEllipse(QPointF(cx, cy), r * 0.92, r * 0.92)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(fg_hex))
        p.drawEllipse(QPointF(cx, cy), r * 0.36, r * 0.36)
    elif family == "Idol":
        # Ornate emerald diamond idol
        poly = QPolygonF([
            QPointF(cx, cy - r),
            QPointF(cx + r * 0.76, cy),
            QPointF(cx, cy + r),
            QPointF(cx - r * 0.76, cy),
        ])
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(fg_hex), max(1.1, size * 0.06)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), r * 0.28, r * 0.28)
    else:
        # Abyssal Eye almond shape with violet iris
        path = QPainterPath()
        path.moveTo(cx - r * 0.95, cy)
        path.quadTo(cx, cy - r * 0.85, cx + r * 0.95, cy)
        path.quadTo(cx, cy + r * 0.85, cx - r * 0.95, cy)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(fg_hex))
        p.drawEllipse(QPointF(cx, cy), r * 0.32, r * 0.32)

    p.end()
    _FALLBACK_PIX_CACHE[key] = pm
    return pm


def make_socketable_fallback_icon(family: str, size: int = 24) -> QIcon:
    return QIcon(make_socketable_fallback_pixmap(family, size=size))


def resolve_socketable_icon_url(opt: Any) -> str:
    """SocketableOption için en iyi oyun içi CDN ikon URL'sini döndürür."""
    if opt is None:
        return ""
    direct = str(getattr(opt, "icon_url", "") or "").strip()
    if direct.startswith(("http://", "https://")):
        return direct
    item_obj = getattr(opt, "item", None)
    name = str(getattr(item_obj, "name", "") or "").strip()
    if not name:
        return ""
    try:
        resolver = get_icon_resolver()
        probe = ParsedItem(name=name, base_type=name, item_class="Socketable", rarity="Currency")
        url = resolver.resolve(probe, allow_class_fallback=False)
        if url and url.startswith(("http://", "https://")):
            return url
    except Exception:
        pass
    return ""


class CraftItemVisualCard(QFrame):
    """Craft Önerisi sol panelinde eşya görselini ve üzerinde etkileşimli soket yuvalarını çizer."""

    slot_clicked = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CraftItemVisualCard")
        self.setFixedSize(108, 148)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)

        self._item: ParsedItem | None = None
        self._item_icon_url: str = ""
        self._item_pixmap: QPixmap | None = None

        self._total_sockets: int = 0
        self._active_slot: int = 0
        self._slot_choices: dict[int, Any] = {}
        self._slot_urls: dict[int, str] = {}
        self._slot_pixmaps: dict[int, QPixmap] = {}
        self._slot_rects: list[QRectF] = []
        self._hovered_slot: int = -1

        self._fetcher = _get_icon_fetcher()
        self._fetcher.icon_ready.connect(self._on_icon_ready)

    def set_item(self, item: ParsedItem | None, total_sockets: int = 0) -> None:
        self._item = item
        self._total_sockets = max(0, min(6, int(total_sockets or 0)))
        self._item_pixmap = None
        self._item_icon_url = ""
        if item is not None:
            url = (item.icon_url or "").strip()
            if not url:
                try:
                    url = get_icon_resolver().resolve(item, allow_class_fallback=True)
                except Exception:
                    url = ""
            self._item_icon_url = url
            if url:
                cached = self._fetcher.get_cached(url)
                if cached:
                    pm = QPixmap()
                    if pm.loadFromData(cached):
                        self._item_pixmap = pm
                else:
                    self._fetcher.fetch_async(url)
        self._recompute_slot_rects()
        self.update()

    def set_sockets_state(
        self,
        total_sockets: int,
        active_slot: int,
        slot_choices: dict[int, Any] | None = None,
    ) -> None:
        self._total_sockets = max(0, min(6, int(total_sockets or 0)))
        self._active_slot = max(0, int(active_slot or 0))
        self._slot_choices = dict(slot_choices or {})
        self._slot_urls.clear()
        self._slot_pixmaps.clear()

        for idx in range(self._total_sockets):
            opt = self._slot_choices.get(idx)
            if opt is None:
                continue
            url = resolve_socketable_icon_url(opt)
            if not url:
                continue
            self._slot_urls[idx] = url
            cached = self._fetcher.get_cached(url)
            if cached:
                pm = QPixmap()
                if pm.loadFromData(cached):
                    self._slot_pixmaps[idx] = pm
            else:
                self._fetcher.fetch_async(url)

        self._recompute_slot_rects()
        self.update()

    def _on_icon_ready(self, url: str, data: bytes) -> None:
        if not url or not data:
            return
        updated = False
        if url == self._item_icon_url:
            pm = QPixmap()
            if pm.loadFromData(data):
                self._item_pixmap = pm
                updated = True
        for idx, s_url in list(self._slot_urls.items()):
            if s_url == url:
                pm = QPixmap()
                if pm.loadFromData(data):
                    self._slot_pixmaps[idx] = pm
                    updated = True
        if updated:
            self.update()

    def _recompute_slot_rects(self) -> None:
        self._slot_rects.clear()
        n = self._total_sockets
        if n <= 0:
            return
        w = float(self.width())
        h = float(self.height())
        cx = w * 0.5
        cy = h * 0.52
        d = 28.0 if n <= 3 else 25.0
        r = d * 0.5
        gap = 7.0

        centers: list[tuple[float, float]] = []
        if n == 1:
            centers = [(cx, cy)]
        elif n == 2:
            step = (d + gap) * 0.5
            centers = [(cx, cy - step), (cx, cy + step)]
        elif n == 3:
            step = d + gap
            centers = [(cx, cy - step), (cx, cy), (cx, cy + step)]
        else:
            # 4..6 sockets -> clean 2-column grid over item center
            dx = (d + gap) * 0.5
            rows = (n + 1) // 2
            total_h = rows * d + (rows - 1) * gap
            start_y = cy - total_h * 0.5 + r
            for i in range(n):
                row_i = i // 2
                col_i = i % 2
                px = cx - dx if col_i == 0 else cx + dx
                py = start_y + row_i * (d + gap)
                centers.append((px, py))

        for px, py in centers:
            self._slot_rects.append(QRectF(px - r, py - r, d, d))

    def _hit_slot(self, pos: QPointF) -> int:
        for idx, rect in enumerate(self._slot_rects):
            if rect.adjusted(-3, -3, 3, 3).contains(pos):
                return idx
        return -1

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx = self._hit_slot(event.position())
        if idx != self._hovered_slot:
            self._hovered_slot = idx
            self.setCursor(
                Qt.CursorShape.PointingHandCursor if idx >= 0 else Qt.CursorShape.ArrowCursor
            )
            self.update()
        if idx >= 0:
            opt = self._slot_choices.get(idx)
            if opt is not None:
                mods = " · ".join(opt.effect.mods[:2])
                tip = f"#{idx + 1}: {opt.item.name}\n{mods}" if mods else f"#{idx + 1}: {opt.item.name}"
            else:
                tip = f"Soket #{idx + 1} (Boş — seçmek için tıkla)"
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if self._hovered_slot != -1:
            self._hovered_slot = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._hit_slot(event.position())
            if idx >= 0:
                self._active_slot = idx
                self.update()
                self.slot_clicked.emit(idx)
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())
        outer = QRectF(1.0, 1.0, w - 2.0, h - 2.0)

        rarity = (self._item.rarity if self._item else "Normal") or "Normal"
        r_col = QColor(rarity_color(rarity))

        # 1) Dark inventory slot backdrop + rarity ambient radial glow
        bg_path = QPainterPath()
        bg_path.addRoundedRect(outer, 7.0, 7.0)
        p.save()
        p.setClipPath(bg_path)

        p.fillRect(outer, QColor("#0C1018"))
        glow = QRadialGradient(w * 0.5, h * 0.48, max(w, h) * 0.65)
        c_center = QColor(r_col)
        c_center.setAlpha(46 if self._item is not None else 22)
        c_edge = QColor(r_col)
        c_edge.setAlpha(0)
        glow.setColorAt(0.0, c_center)
        glow.setColorAt(1.0, c_edge)
        p.fillRect(outer, glow)

        # Subtle PoE 2 inventory cell grid lines
        grid_pen = QPen(QColor(255, 255, 255, 11), 1.0)
        p.setPen(grid_pen)
        step = 26.0
        gx = step
        while gx < w:
            p.drawLine(QPointF(gx, 0.0), QPointF(gx, h))
            gx += step
        gy = step
        while gy < h:
            p.drawLine(QPointF(0.0, gy), QPointF(w, gy))
            gy += step

        # 2) Item art (or subtle fallback crest if no icon loaded yet)
        art_box = outer.adjusted(8.0, 10.0, -8.0, -10.0)
        if self._item_pixmap is not None and not self._item_pixmap.isNull():
            scaled = self._item_pixmap.scaled(
                int(art_box.width()),
                int(art_box.height()),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            dx = art_box.left() + (art_box.width() - scaled.width()) * 0.5
            dy = art_box.top() + (art_box.height() - scaled.height()) * 0.5
            p.drawPixmap(int(dx), int(dy), scaled)
        else:
            # Clean PoE 2 weapon/armour silhouette crest
            p.setPen(QPen(QColor(r_col.red(), r_col.green(), r_col.blue(), 110), 1.5))
            p.setBrush(QColor(r_col.red(), r_col.green(), r_col.blue(), 24))
            crest = QPolygonF([
                QPointF(w * 0.5, art_box.top() + 6),
                QPointF(w * 0.66, art_box.top() + 26),
                QPointF(w * 0.56, art_box.bottom() - 22),
                QPointF(w * 0.5, art_box.bottom() - 6),
                QPointF(w * 0.44, art_box.bottom() - 22),
                QPointF(w * 0.34, art_box.top() + 26),
            ])
            p.drawPolygon(crest)

        # 3) Socket connector lines (subtle metallic bridge between sockets)
        if len(self._slot_rects) >= 2:
            p.setPen(QPen(QColor(215, 178, 86, 120), 2.0))
            for i in range(len(self._slot_rects) - 1):
                p.drawLine(self._slot_rects[i].center(), self._slot_rects[i + 1].center())

        # 4) Interactive socket rings + equipped Rune/Idol/SoulCore/AbyssEye icon
        badge_font = QFont("Segoe UI", 7, QFont.Weight.Bold)
        for idx, rect in enumerate(self._slot_rects):
            opt = self._slot_choices.get(idx)
            is_active = idx == self._active_slot
            is_hover = idx == self._hovered_slot

            # Active outer aura
            if is_active:
                aura = QRadialGradient(rect.center(), rect.width() * 0.85)
                aura.setColorAt(0.0, QColor(255, 224, 110, 130))
                aura.setColorAt(1.0, QColor(255, 200, 60, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(aura)
                p.drawEllipse(rect.adjusted(-7, -7, 7, 7))

            # Socket well fill
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 13, 21, 228))
            p.drawEllipse(rect)

            # Equipped socketable icon clipped cleanly inside the socket circle
            if opt is not None:
                pm = self._slot_pixmaps.get(idx)
                if pm is None or pm.isNull():
                    pm = make_socketable_fallback_pixmap(opt.item.family, size=24)
                inner = rect.adjusted(2.5, 2.5, -2.5, -2.5)
                clip = QPainterPath()
                clip.addEllipse(inner)
                p.save()
                p.setClipPath(clip)
                sc = pm.scaled(
                    int(inner.width()),
                    int(inner.height()),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                ix = inner.left() + (inner.width() - sc.width()) * 0.5
                iy = inner.top() + (inner.height() - sc.height()) * 0.5
                p.drawPixmap(int(ix), int(iy), sc)
                p.restore()
            else:
                # Subtle inner recess ring for empty socket
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(120, 134, 165, 95), 1.0, Qt.PenStyle.DashLine))
                p.drawEllipse(rect.adjusted(4.5, 4.5, -4.5, -4.5))

            # Metallic socket frame ring
            if is_active:
                ring_col = QColor("#FFE27A")
                ring_w = 2.2
            elif is_hover:
                ring_col = QColor("#F3CA63")
                ring_w = 1.8
            elif opt is not None:
                ring_col = QColor(_FAM_PALETTE.get(opt.item.family, _FAM_PALETTE["Rune"])[1])
                ring_w = 1.6
            else:
                ring_col = QColor("#6E5B32")
                ring_w = 1.4
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(ring_col, ring_w))
            p.drawEllipse(rect)

            # Tiny slot index pill (#1, #2...)
            p.setFont(badge_font)
            pill_r = QRectF(rect.right() - 10.0, rect.bottom() - 9.5, 12.0, 10.5)
            p.setPen(QPen(QColor("#F3CA63" if is_active else "#3A445C"), 0.8))
            p.setBrush(QColor("#2B210E" if is_active else "#121723"))
            p.drawRoundedRect(pill_r, 3.0, 3.0)
            p.setPen(QColor("#FFF2B8" if is_active else "#A8B4CC"))
            p.drawText(pill_r, Qt.AlignmentFlag.AlignCenter, str(idx + 1))

        p.restore()

        # Outer rarity-tinted border
        brd_col = QColor(r_col)
        brd_col.setAlpha(185 if self._item is not None else 90)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(brd_col, 1.3))
        p.drawRoundedRect(outer, 7.0, 7.0)
        p.end()

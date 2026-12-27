"""Conquerors of Wraeclast 100 kaleli canlı fraksiyon savaşı harita tuvali."""

from __future__ import annotations

import math
from typing import Iterable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from ..conquerors_client import FACTION_COLORS, CastleRecord, ConquerorsSnapshot


class CastleWarMapCanvas(QWidget):
    """GGG resmi Conquerors of Wraeclast 100-kale API verisini (block_x, block_y) üzerinde çizer."""

    castle_selected = Signal(int)  # castle.index

    MIN_ZOOM = 6.0
    MAX_ZOOM = 55.0

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._snapshot: ConquerorsSnapshot | None = None
        self._matched_indices: set[int] = set()
        self._filter_active = False
        self._selected_index: int | None = None
        self._hovered_index: int | None = None
        self._empty_text = "No castle snapshot loaded"

        self._cam_x = 0.0
        self._cam_y = 10.0
        self._zoom = 13.0
        self._panning = False
        self._did_drag = False
        self._press_pos = QPointF()
        self._last_pos = QPointF()
        self._fitted_once = False

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.setMinimumSize(380, 290)
        self.setStyleSheet("background-color: #090C13;")

    def set_empty_text(self, text: str) -> None:
        self._empty_text = text
        self.update()

    def set_snapshot(self, snapshot: ConquerorsSnapshot | None, *, fit: bool = True) -> None:
        self._snapshot = snapshot
        if snapshot is not None and not self._filter_active:
            self._matched_indices = {c.index for c in snapshot.castles}
        if fit and snapshot is not None and snapshot.castles:
            self.fit_all()
        else:
            self.update()

    def set_filter_matches(self, indices: Iterable[int], *, filter_active: bool) -> None:
        self._matched_indices = set(indices)
        self._filter_active = bool(filter_active)
        self.update()

    def select_castle(self, index: int | None, *, focus: bool = False) -> None:
        self._selected_index = index
        if focus and index is not None and self._snapshot is not None:
            by_idx = self._snapshot.by_index()
            c = by_idx.get(index)
            if c is not None:
                self._cam_x = float(c.block_x)
                self._cam_y = float(c.block_y)
                self._zoom = max(self._zoom, 22.0)
        self.update()

    def fit_all(self) -> None:
        if self._snapshot is None or not self._snapshot.castles:
            self._cam_x = 0.0
            self._cam_y = 10.0
            self._zoom = 13.0
            self.update()
            return
        xs = [c.block_x for c in self._snapshot.castles]
        ys = [c.block_y for c in self._snapshot.castles]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        span_x = max(10.0, float(max_x - min_x) + 6.0)
        span_y = max(10.0, float(max_y - min_y) + 6.0)
        w = max(220.0, float(self.width()))
        h = max(200.0, float(self.height()))
        self._cam_x = (min_x + max_x) / 2.0
        self._cam_y = (min_y + max_y) / 2.0
        self._zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, min(w / span_x, h / span_y)))
        self._fitted_once = True
        self.update()

    def _to_screen(self, bx: float, by: float) -> QPointF:
        # Oyun koordinatında Y kuzey/yukarı yönlü çizilsin (invert Y)
        sx = (bx - self._cam_x) * self._zoom + self.width() / 2.0
        sy = -(by - self._cam_y) * self._zoom + self.height() / 2.0
        return QPointF(sx, sy)

    def _to_world(self, sx: float, sy: float) -> tuple[float, float]:
        bx = (sx - self.width() / 2.0) / self._zoom + self._cam_x
        by = -(sy - self.height() / 2.0) / self._zoom + self._cam_y
        return bx, by

    def _hit_test(self, sx: float, sy: float) -> CastleRecord | None:
        if self._snapshot is None:
            return None
        best: CastleRecord | None = None
        best_d = 18.0
        for c in self._snapshot.castles:
            pt = self._to_screen(float(c.block_x), float(c.block_y))
            d = math.hypot(pt.x() - sx, pt.y() - sy)
            if d < best_d:
                best_d = d
                best = c
        return best

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._fitted_once and self._snapshot is not None and self._snapshot.castles:
            self.fit_all()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta == 0:
            return
        pos = event.position()
        wx0, wy0 = self._to_world(pos.x(), pos.y())
        factor = 1.18 if delta > 0 else (1.0 / 1.18)
        nz = max(self.MIN_ZOOM, min(self.MAX_ZOOM, self._zoom * factor))
        if abs(nz - self._zoom) > 1e-6:
            self._zoom = nz
            wx1, wy1 = self._to_world(pos.x(), pos.y())
            self._cam_x += wx0 - wx1
            self._cam_y += wy0 - wy1
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._panning = True
            self._did_drag = False
            self._press_pos = event.position()
            self._last_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if self._panning:
            dx = pos.x() - self._last_pos.x()
            dy = pos.y() - self._last_pos.y()
            if (pos - self._press_pos).manhattanLength() > 4:
                self._did_drag = True
            self._cam_x -= dx / self._zoom
            self._cam_y += dy / self._zoom
            self._last_pos = pos
            self.update()
            return
        hit = self._hit_test(pos.x(), pos.y())
        new_h = hit.index if hit is not None else None
        if new_h != self._hovered_index:
            self._hovered_index = new_h
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._panning:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if not self._did_drag:
                hit = self._hit_test(event.position().x(), event.position().y())
                if hit is not None:
                    self._selected_index = hit.index
                    self.castle_selected.emit(hit.index)
                    self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#0A0E16"))

        # Hafif taktik ızgara çizgileri
        grid_pen = QPen(QColor(35, 45, 68, 90), 1.0)
        painter.setPen(grid_pen)
        step = max(2, int(round(40.0 / max(self._zoom, 1.0))))
        if self._snapshot is not None and self._snapshot.castles:
            for gx in range(-24, 25, max(4, step * 2)):
                p_top = self._to_screen(float(gx), 24.0)
                p_bot = self._to_screen(float(gx), -2.0)
                painter.drawLine(p_top, p_bot)
            for gy in range(0, 25, max(4, step * 2)):
                p_l = self._to_screen(-24.0, float(gy))
                p_r = self._to_screen(24.0, float(gy))
                painter.drawLine(p_l, p_r)

        if self._snapshot is None or not self._snapshot.castles:
            painter.setPen(QColor("#9DA7BE"))
            font = QFont(self.font())
            font.setPointSize(11)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._empty_text)
            return

        by_idx = self._snapshot.by_index()
        seen_edges: set[tuple[int, int]] = set()

        # 1. Komşuluk / cephe hatları
        for c in self._snapshot.castles:
            p1 = self._to_screen(float(c.block_x), float(c.block_y))
            for adj_i in c.adjacent_indices:
                other = by_idx.get(adj_i)
                if other is None:
                    continue
                ek = (c.index, adj_i) if c.index < adj_i else (adj_i, c.index)
                if ek in seen_edges:
                    continue
                seen_edges.add(ek)
                p2 = self._to_screen(float(other.block_x), float(other.block_y))
                if c.faction != other.faction:
                    pen = QPen(QColor(255, 130, 90, 145), 1.6, Qt.PenStyle.DashLine)
                else:
                    fc = QColor(FACTION_COLORS.get(c.faction, "#7D88A1"))
                    fc.setAlpha(68)
                    pen = QPen(fc, 1.1)
                painter.setPen(pen)
                painter.drawLine(p1, p2)

        # 2. Kale işaretçileri
        for c in self._snapshot.castles:
            pt = self._to_screen(float(c.block_x), float(c.block_y))
            is_match = (not self._filter_active) or (c.index in self._matched_indices)
            is_sel = c.index == self._selected_index
            is_hov = c.index == self._hovered_index
            base_hex = FACTION_COLORS.get(c.faction, "#9DA7BE")
            base_col = QColor(base_hex)
            if not is_match:
                base_col.setAlpha(45)

            cmd_boost = min(5.5, math.sqrt(max(0, c.commanders)) * 0.22)
            r = 5.5 + cmd_boost

            # Canlı bayrak haleleri
            if c.under_attack and is_match:
                glow = QRadialGradient(pt, r * 2.7)
                glow.setColorAt(0.0, QColor(255, 78, 60, 210))
                glow.setColorAt(1.0, QColor(255, 78, 60, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(pt, r * 2.7, r * 2.7)
            elif c.blood_moon and is_match:
                glow = QRadialGradient(pt, r * 2.7)
                glow.setColorAt(0.0, QColor(218, 72, 168, 210))
                glow.setColorAt(1.0, QColor(218, 72, 168, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(pt, r * 2.7, r * 2.7)

            if c.destroyed:
                # Yıkık kale: koyu çatlak eşkenar dörtgen
                d = QPainterPath()
                d.moveTo(pt.x(), pt.y() - r)
                d.lineTo(pt.x() + r, pt.y())
                d.lineTo(pt.x(), pt.y() + r)
                d.lineTo(pt.x() - r, pt.y())
                d.closeSubpath()
                painter.setPen(QPen(QColor("#8E4242" if is_match else "#423131"), 1.5))
                painter.setBrush(QColor("#1A1416" if is_match else "#110E10"))
                painter.drawPath(d)
            else:
                # Altıgen kale burcu
                hex_p = QPainterPath()
                for i in range(6):
                    a = math.radians(i * 60.0 - 90.0)
                    px = pt.x() + r * math.cos(a)
                    py = pt.y() + r * math.sin(a)
                    hex_p.moveTo(px, py) if i == 0 else hex_p.lineTo(px, py)
                hex_p.closeSubpath()
                border = QColor("#FFFFFF") if is_sel else (QColor("#FFE69C") if is_hov else base_col.lighter(135))
                if not is_match and not is_sel:
                    border.setAlpha(55)
                fill = QColor(base_col)
                fill.setAlpha(int((145 + 100 * c.relative_strength) if is_match else 36))
                painter.setPen(QPen(border, 2.2 if is_sel else (1.7 if is_hov else 1.2)))
                painter.setBrush(fill)
                painter.drawPath(hex_p)

            # Seçili halka
            if is_sel or is_hov:
                painter.setPen(QPen(QColor("#FFFFFF" if is_sel else "#FFE29A"), 1.8))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(pt, r + 4.5, r + 4.5)

            # Özel bayrak simgesi
            if is_match and (c.under_attack or c.blood_moon or c.destroyed):
                sym = "⚔" if c.under_attack else ("☾" if c.blood_moon else "×")
                sf = QFont(self.font())
                sf.setPointSize(9)
                sf.setBold(True)
                painter.setFont(sf)
                painter.setPen(QColor("#FFE0D8" if c.under_attack else ("#FFD1F4" if c.blood_moon else "#D48888")))
                painter.drawText(
                    QRectF(pt.x() - 10, pt.y() - r - 15, 20, 14),
                    Qt.AlignmentFlag.AlignCenter,
                    sym,
                )

        # Hover tooltip
        if self._hovered_index is not None and self._hovered_index in by_idx:
            self._paint_tooltip(painter, by_idx[self._hovered_index])

    def _paint_tooltip(self, painter: QPainter, c: CastleRecord) -> None:
        pt = self._to_screen(float(c.block_x), float(c.block_y))
        fac_hex = FACTION_COLORS.get(c.faction, "#CBD5E8")
        flags_txt = []
        if c.under_attack:
            flags_txt.append("⚔ Under Attack")
        if c.blood_moon:
            flags_txt.append("☾ Blood Moon")
        if c.destroyed:
            flags_txt.append("Destroyed")
        line1 = f"#{c.index} · {c.faction}" + (f" · {' / '.join(flags_txt)}" if flags_txt else "")
        line2 = f"Owner: {c.account or '—'}  ·  ({c.block_x}, {c.block_y})"
        line3 = f"Commanders: {c.commanders}  ·  Strength: {int(round(c.relative_strength * 100))}%"

        tfont = QFont(self.font())
        tfont.setPointSize(9)
        tfont.setBold(True)
        bfont = QFont(self.font())
        bfont.setPointSize(8)
        fmt = QFontMetrics(tfont)
        fmb = QFontMetrics(bfont)
        w = max(fmt.horizontalAdvance(line1), fmb.horizontalAdvance(line2), fmb.horizontalAdvance(line3)) + 20.0
        h = 56.0
        bx = pt.x() + 14.0
        by = pt.y() - h / 2.0
        if bx + w > self.width() - 6.0:
            bx = pt.x() - w - 14.0
        bx = max(6.0, min(self.width() - w - 6.0, bx))
        by = max(6.0, min(self.height() - h - 6.0, by))
        rect = QRectF(bx, by, w, h)
        painter.setPen(QPen(QColor(fac_hex), 1.3))
        painter.setBrush(QColor(13, 17, 26, 240))
        painter.drawRoundedRect(rect, 5.0, 5.0)

        painter.setFont(tfont)
        painter.setPen(QColor(fac_hex))
        painter.drawText(QRectF(bx + 9, by + 5, w - 18, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line1)
        painter.setFont(bfont)
        painter.setPen(QColor("#DCE4F4"))
        painter.drawText(QRectF(bx + 9, by + 22, w - 18, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line2)
        painter.drawText(QRectF(bx + 9, by + 37, w - 18, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line3)

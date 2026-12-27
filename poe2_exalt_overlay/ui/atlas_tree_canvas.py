"""PoE 2 1.0 7 Atlas Ağacı etkileşimli görsel tuvali ve oyun içi sembol çizicileri."""

from __future__ import annotations

import math
from typing import Iterable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from ..atlas_tree_map import (
    ATLAS_TREE_ORDER,
    AtlasGraphNode,
    AtlasTreeGraph,
    AtlasTreeMap,
    find_nearest_atlas_node,
)

# 7 resmi PoE 2 Atlas ağacı oyun içi sembol renkleri (disk bg, rim, symbol fg)
_EMBLEM_PALETTE: dict[str, tuple[str, str, str]] = {
    "core": ("#2B261B", "#E8C56B", "#F6E2A8"),
    "breach": ("#3A1D3D", "#C867B8", "#FFD1C8"),
    "delirium": ("#173047", "#67B6D9", "#D6F4FF"),
    "expedition": ("#252147", "#8B7BE0", "#E6E4FF"),
    "ritual": ("#421B22", "#CF5B5B", "#F7EAE6"),
    "abyss": ("#1C2B1A", "#77C96B", "#E2F7AA"),
    "temple": ("#1B2E2C", "#D4B364", "#FFE9A3"),
}


def draw_atlas_tree_emblem(
    painter: QPainter,
    rect: QRectF,
    tree_id: str,
    *,
    active: bool = False,
) -> None:
    """PoE 2 sol kenar çubuğundaki 7 resmi Atlas etkinliği sembolünü vektörel çizer."""
    tid = (tree_id or "core").strip().lower()
    bg_hex, rim_hex, fg_hex = _EMBLEM_PALETTE.get(tid, _EMBLEM_PALETTE["core"])
    cx = rect.center().x()
    cy = rect.center().y()
    rad = min(rect.width(), rect.height()) * 0.46
    if rad <= 1.0:
        return

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Dış koyu bronz / aktif altın çerçeve
    if active:
        glow = QRadialGradient(QPointF(cx, cy), rad * 1.15)
        gc = QColor(rim_hex)
        gc.setAlpha(135)
        glow.setColorAt(0.0, gc)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), rad * 1.15, rad * 1.15)

    painter.setPen(QPen(QColor("#8C6937" if not active else "#FFE49C"), max(1.2, rad * 0.14)))
    painter.setBrush(QColor("#1A130D"))
    painter.drawEllipse(QPointF(cx, cy), rad, rad)

    inner_r = rad * 0.80
    bg_grad = QRadialGradient(QPointF(cx, cy), inner_r)
    c_center = QColor(bg_hex).lighter(145)
    c_edge = QColor(bg_hex).darker(120)
    bg_grad.setColorAt(0.0, c_center)
    bg_grad.setColorAt(1.0, c_edge)
    painter.setPen(QPen(QColor(rim_hex), max(1.0, rad * 0.08)))
    painter.setBrush(bg_grad)
    painter.drawEllipse(QPointF(cx, cy), inner_r, inner_r)

    fg = QColor(fg_hex)
    pen_w = max(1.0, rad * 0.085)

    if tid == "core":
        # Altın kemer + 5 küçük yörünge halkası + merkez güneş küresi
        arc_r = inner_r * 0.62
        painter.setPen(QPen(fg, pen_w * 0.9))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(
            QRectF(cx - arc_r, cy - arc_r * 0.72, arc_r * 2.0, arc_r * 1.65),
            10 * 16,
            160 * 16,
        )
        for deg in (160, 130, 90, 50, 20):
            a = math.radians(deg)
            px = cx + arc_r * math.cos(a)
            py = cy + arc_r * 0.05 - arc_r * 0.62 * math.sin(a)
            painter.setBrush(QColor(bg_hex))
            painter.drawEllipse(QPointF(px, py), rad * 0.10, rad * 0.10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawEllipse(QPointF(cx, cy + rad * 0.12), rad * 0.21, rad * 0.21)

    elif tid == "breach":
        # Açık pembe/şeftali Breach eli + avuç içinde 4 köşeli yıldız
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        palm_r = inner_r * 0.40
        painter.drawRoundedRect(
            QRectF(cx - palm_r * 0.95, cy - palm_r * 0.25, palm_r * 1.9, palm_r * 1.55),
            rad * 0.16,
            rad * 0.16,
        )
        fingers = [
            (-0.46, 0.05, 0.16, 0.42, -32.0),
            (-0.22, -0.44, 0.15, 0.56, -8.0),
            (0.0, -0.52, 0.16, 0.62, 0.0),
            (0.22, -0.42, 0.15, 0.54, 8.0),
            (0.42, -0.20, 0.14, 0.42, 20.0),
        ]
        for ox, oy, fw, fh, rot in fingers:
            painter.save()
            painter.translate(cx + ox * inner_r, cy + oy * inner_r)
            painter.rotate(rot)
            painter.drawRoundedRect(
                QRectF(-fw * inner_r * 0.5, -fh * inner_r * 0.5, fw * inner_r, fh * inner_r),
                fw * inner_r * 0.45,
                fw * inner_r * 0.45,
            )
            painter.restore()
        # Avuç içi 4 köşeli koyu yıldız
        star = QPainterPath()
        sr_out = rad * 0.22
        sr_in = rad * 0.065
        scy = cy + rad * 0.16
        for i in range(8):
            a = math.radians(i * 45.0 - 90.0)
            rr = sr_out if i % 2 == 0 else sr_in
            pt = QPointF(cx + rr * math.cos(a), scy + rr * math.sin(a))
            if i == 0:
                star.moveTo(pt)
            else:
                star.lineTo(pt)
        star.closeSubpath()
        painter.setBrush(QColor(bg_hex))
        painter.drawPath(star)

    elif tid == "delirium":
        # 4 kollu camgöbeği dönen girdap (swirl)
        painter.setPen(QPen(fg, pen_w * 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for k in range(4):
            base_a = math.radians(k * 90.0)
            arm = QPainterPath()
            p0 = QPointF(cx + math.cos(base_a) * rad * 0.10, cy + math.sin(base_a) * rad * 0.10)
            c1 = QPointF(cx + math.cos(base_a + 0.55) * rad * 0.38, cy + math.sin(base_a + 0.55) * rad * 0.38)
            c2 = QPointF(cx + math.cos(base_a + 1.15) * rad * 0.62, cy + math.sin(base_a + 1.15) * rad * 0.62)
            p1 = QPointF(cx + math.cos(base_a + 1.65) * rad * 0.50, cy + math.sin(base_a + 1.65) * rad * 0.50)
            arm.moveTo(p0)
            arm.cubicTo(c1, c2, p1)
            painter.drawPath(arm)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fg)
            painter.drawEllipse(p1, rad * 0.08, rad * 0.08)
            painter.setPen(QPen(fg, pen_w * 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(bg_hex))
        painter.drawEllipse(QPointF(cx, cy), rad * 0.14, rad * 0.14)

    elif tid == "expedition":
        # Kalguur boynuzlu/kanatlı gümüş-mor arma
        painter.setPen(QPen(fg, pen_w * 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for sign in (-1.0, 1.0):
            horn = QPainterPath()
            horn.moveTo(cx + sign * rad * 0.12, cy + rad * 0.38)
            horn.cubicTo(
                cx + sign * rad * 0.55,
                cy + rad * 0.25,
                cx + sign * rad * 0.64,
                cy - rad * 0.25,
                cx + sign * rad * 0.32,
                cy - rad * 0.44,
            )
            painter.drawPath(horn)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        base = QPainterPath()
        base.moveTo(cx, cy + rad * 0.06)
        base.lineTo(cx + rad * 0.26, cy + rad * 0.38)
        base.lineTo(cx, cy + rad * 0.50)
        base.lineTo(cx - rad * 0.26, cy + rad * 0.38)
        base.closeSubpath()
        painter.drawPath(base)

    elif tid == "ritual":
        # Kemik beyazı boynuzlu boğa kafatası
        painter.setPen(QPen(fg, pen_w * 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for sign in (-1.0, 1.0):
            h = QPainterPath()
            h.moveTo(cx + sign * rad * 0.16, cy - rad * 0.08)
            h.cubicTo(
                cx + sign * rad * 0.54,
                cy - rad * 0.14,
                cx + sign * rad * 0.58,
                cy - rad * 0.46,
                cx + sign * rad * 0.30,
                cy - rad * 0.52,
            )
            painter.drawPath(h)
        skull = QPainterPath()
        skull.moveTo(cx, cy - rad * 0.14)
        skull.lineTo(cx + rad * 0.26, cy - rad * 0.02)
        skull.lineTo(cx + rad * 0.18, cy + rad * 0.34)
        skull.lineTo(cx, cy + rad * 0.48)
        skull.lineTo(cx - rad * 0.18, cy + rad * 0.34)
        skull.lineTo(cx - rad * 0.26, cy - rad * 0.02)
        skull.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawPath(skull)
        painter.setBrush(QColor(bg_hex))
        painter.drawEllipse(QPointF(cx - rad * 0.09, cy + rad * 0.12), rad * 0.055, rad * 0.075)
        painter.drawEllipse(QPointF(cx + rad * 0.09, cy + rad * 0.12), rad * 0.055, rad * 0.075)

    elif tid == "abyss":
        # Yeşil sekizgen rün halkası + dış devre noktaları
        oct_r = inner_r * 0.62
        oct_path = QPainterPath()
        for i in range(8):
            a = math.radians(i * 45.0 + 22.5)
            pt = QPointF(cx + oct_r * math.cos(a), cy + oct_r * math.sin(a))
            if i == 0:
                oct_path.moveTo(pt)
            else:
                oct_path.lineTo(pt)
        oct_path.closeSubpath()
        painter.setPen(QPen(fg, pen_w * 0.95))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(oct_path)
        for i in range(8):
            a = math.radians(i * 45.0)
            p1 = QPointF(cx + inner_r * 0.62 * math.cos(a), cy + inner_r * 0.62 * math.sin(a))
            p2 = QPointF(cx + inner_r * 0.82 * math.cos(a), cy + inner_r * 0.82 * math.sin(a))
            painter.drawLine(p1, p2)
        painter.setPen(QPen(fg, pen_w * 1.15))
        painter.drawEllipse(QPointF(cx, cy), inner_r * 0.34, inner_r * 0.34)

    elif tid == "temple":
        # Çift altın Vaal üçgeni + ortada göz küresi
        tri_r = inner_r * 0.68
        for scale in (1.0, 0.72):
            tr = tri_r * scale
            p = QPainterPath()
            p.moveTo(cx, cy - tr * 0.90)
            p.lineTo(cx + tr * 0.88, cy + tr * 0.62)
            p.lineTo(cx - tr * 0.88, cy + tr * 0.62)
            p.closeSubpath()
            painter.setPen(QPen(fg, pen_w * (1.05 if scale == 1.0 else 0.75)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(p)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fg)
        painter.drawEllipse(QPointF(cx, cy + rad * 0.08), rad * 0.16, rad * 0.16)
        painter.setPen(QPen(QColor(bg_hex), max(1.0, rad * 0.05)))
        painter.drawLine(
            QPointF(cx, cy - rad * 0.07),
            QPointF(cx, cy + rad * 0.23),
        )

    painter.restore()


def make_atlas_tree_icon(tree_id: str, size: int = 28, *, active: bool = False) -> QIcon:
    px = max(16, int(size))
    dpr = 2
    pm = QPixmap(px * dpr, px * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_atlas_tree_emblem(p, QRectF(1.0, 1.0, px * dpr - 2.0, px * dpr - 2.0), tree_id, active=active)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


class AtlasTreeCanvas(QWidget):
    """PoE 2 1.0 7 Atlas Ağacı için QPainterPath önbellekli etkileşimli çizim tuvali."""

    node_selected = Signal(str, int)  # (tree_id, node_id)
    tree_clicked_in_overview = Signal(str)  # (tree_id)

    MIN_ZOOM = 0.03
    MAX_ZOOM = 1.10

    def __init__(self, tree_map: AtlasTreeMap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._map = tree_map
        self._current_tree_id = "core" if "core" in tree_map.trees else next(iter(tree_map.trees), "core")
        self._overview_mode = False
        self._recommended_ids: dict[str, set[int]] = {}
        self._search_matched_ids: dict[str, set[int]] = {}
        self._allocated_ids: dict[str, set[int]] = {}
        self._allocated_edge_paths: dict[str, QPainterPath] = {}
        self._active_choices: dict[tuple[str, int], int] = {}
        self._node_tiers: dict[tuple[str, int], str] = {}
        self._selected: tuple[str, int] | None = None
        self._hovered: tuple[str, int] | None = None

        self._cam_x = 0.0
        self._cam_y = 0.0
        self._zoom = 0.14
        self._panning = False
        self._did_drag = False
        self._press_pos = QPointF()
        self._last_pos = QPointF()
        self._fitted_once = False

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.setMinimumSize(420, 300)
        self.setStyleSheet("background-color: #090C13;")

        # Her ağaç için statik kenar katmanlarını önceden derle
        self._edge_paths: dict[str, QPainterPath] = {}
        for tid, graph in self._map.trees.items():
            self._edge_paths[tid] = self._build_tree_edge_path(graph)

    def _append_edge_segment(self, path: QPainterPath, graph: AtlasTreeGraph, edge) -> None:
        radii = self._map.orbit_radii
        nodes = graph.nodes
        n1 = nodes.get(edge.src_id)
        n2 = nodes.get(edge.dst_id)
        if n1 is None or n2 is None:
            return
        x1, y1 = float(n1.x), float(n1.y)
        x2, y2 = float(n2.x), float(n2.y)
        c_orb = edge.orbit
        abs_orb = abs(c_orb)
        if c_orb != 0 and 0 < abs_orb < len(radii) and radii[abs_orb] > 0:
            r = float(radii[abs_orb])
            dx = x2 - x1
            dy = y2 - y1
            dist = math.hypot(dx, dy)
            if 1e-3 < dist < 2.0 * r - 1e-3:
                perp = math.sqrt(max(0.0, r * r - (dist * dist) / 4.0))
                if c_orb < 0:
                    perp = -perp
                cx = x1 + dx / 2.0 + perp * (dy / dist)
                cy = y1 + dy / 2.0 - perp * (dx / dist)
                a1 = math.degrees(math.atan2(-(y1 - cy), x1 - cx))
                a2 = math.degrees(math.atan2(-(y2 - cy), x2 - cx))
                span = (a2 - a1) % 360.0
                if span > 180.0:
                    span -= 360.0
                path.moveTo(x1, y1)
                path.arcTo(QRectF(cx - r, cy - r, 2.0 * r, 2.0 * r), a1, span)
                return
        path.moveTo(x1, y1)
        path.lineTo(x2, y2)

    def _build_tree_edge_path(self, graph: AtlasTreeGraph, subset: set[int] | None = None) -> QPainterPath:
        path = QPainterPath()
        for edge in graph.edges:
            if subset is not None and (edge.src_id not in subset or edge.dst_id not in subset):
                continue
            self._append_edge_segment(path, graph, edge)
        return path

    # --- Public API ---

    @property
    def overview_mode(self) -> bool:
        return self._overview_mode

    @property
    def current_tree_id(self) -> str:
        return self._current_tree_id

    @property
    def selected_node(self) -> tuple[str, int] | None:
        return self._selected

    def allocated_ids(self, tree_id: str) -> frozenset[int]:
        return frozenset(self._allocated_ids.get(tree_id, ()))

    def active_choice(self, tree_id: str, node_id: int) -> int:
        return int(self._active_choices.get((tree_id, node_id), 0))

    def set_tree_map(self, tree_map: AtlasTreeMap) -> None:
        """Sıcak veri (hot-data) yenilendiğinde tuval haritasını ve önbellekli kenar yollarını tazeler."""
        self._map = tree_map
        if self._current_tree_id not in tree_map.trees and tree_map.trees:
            self._current_tree_id = "core" if "core" in tree_map.trees else next(iter(tree_map.trees))
        if self._selected is not None:
            s_tid, s_nid = self._selected
            s_graph = tree_map.trees.get(s_tid)
            if s_graph is None or s_nid not in s_graph.nodes:
                self._selected = None
        self._hovered = None
        self._edge_paths = {
            tid: self._build_tree_edge_path(graph)
            for tid, graph in tree_map.trees.items()
        }
        new_alloc_paths: dict[str, QPainterPath] = {}
        for tid, raw_alloc in list(self._allocated_ids.items()):
            graph = tree_map.trees.get(tid)
            if graph is None:
                continue
            valid_alloc = {nid for nid in raw_alloc if nid in graph.nodes}
            self._allocated_ids[tid] = valid_alloc
            new_alloc_paths[tid] = (
                self._build_tree_edge_path(graph, subset=valid_alloc) if valid_alloc else QPainterPath()
            )
        self._allocated_edge_paths = new_alloc_paths
        self.update()

    def set_tree(self, tree_id: str, *, fit: bool = True) -> None:
        if tree_id in self._map.trees:
            changed = tree_id != self._current_tree_id
            self._current_tree_id = tree_id
            if changed and self._selected and self._selected[0] != tree_id:
                self._selected = None
            if fit and not self._overview_mode:
                self.fit_current()
            else:
                self.update()

    def set_overview_mode(self, enabled: bool) -> None:
        flag = bool(enabled)
        if flag != self._overview_mode:
            self._overview_mode = flag
            self.fit_current()
        else:
            self.update()

    def set_recommended_ids(self, tree_id: str, node_ids: Iterable[int]) -> None:
        self._recommended_ids[tree_id] = set(node_ids)
        self.update()

    def set_search_matched_ids(self, tree_id: str, node_ids: Iterable[int]) -> None:
        self._search_matched_ids[tree_id] = set(node_ids)
        self.update()

    def set_allocated_path(
        self,
        tree_id: str,
        node_ids: Iterable[int],
        selected_choices: dict[int, int] | None = None,
    ) -> None:
        graph = self._map.trees.get(tree_id)
        if graph is None:
            return
        alloc = {int(nid) for nid in node_ids if int(nid) in graph.nodes}
        self._allocated_ids[tree_id] = alloc
        self._allocated_edge_paths[tree_id] = (
            self._build_tree_edge_path(graph, subset=alloc) if alloc else QPainterPath()
        )
        if selected_choices:
            for nid, opt_idx in selected_choices.items():
                self._active_choices[(tree_id, int(nid))] = int(opt_idx)
        self.update()

    def set_active_choices(self, tree_id: str, choices: dict[int, int]) -> None:
        for nid, opt_idx in choices.items():
            self._active_choices[(tree_id, int(nid))] = int(opt_idx)
        self.update()

    def set_node_tiers(self, tree_id: str, tiers: dict[int, str]) -> None:
        for nid, tier in tiers.items():
            self._node_tiers[(tree_id, int(nid))] = str(tier)
        self.update()

    def select_node(self, tree_id: str, node_id: int) -> None:
        graph = self._map.trees.get(tree_id)
        if graph is None or node_id not in graph.nodes:
            return
        self._selected = (tree_id, node_id)
        self.update()

    def focus_node(self, tree_id: str, node_id: int) -> None:
        graph = self._map.trees.get(tree_id)
        if graph is None:
            return
        nd = graph.nodes.get(node_id)
        if nd is None:
            return
        self._overview_mode = False
        self._current_tree_id = tree_id
        self._selected = (tree_id, node_id)
        self._cam_x = float(nd.x)
        self._cam_y = float(nd.y)
        self._zoom = max(self._zoom, 0.24 if tree_id == "core" else 0.30)
        self.update()

    def zoom_by(self, factor: float) -> None:
        new_zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, self._zoom * factor))
        if abs(new_zoom - self._zoom) > 1e-6:
            self._zoom = new_zoom
            self.update()

    def fit_current(self) -> None:
        if self._overview_mode:
            min_x, min_y, max_x, max_y = self._map.overview_bounds
        else:
            graph = self._map.trees.get(self._current_tree_id)
            if graph is None:
                return
            min_x, min_y, max_x, max_y = graph.bounds
        span_x = max(600.0, float(max_x - min_x)) * 1.18
        span_y = max(600.0, float(max_y - min_y)) * 1.24
        w = max(240.0, float(self.width()))
        h = max(200.0, float(self.height()))
        self._cam_x = (min_x + max_x) / 2.0
        self._cam_y = (min_y + max_y) / 2.0 - span_y * 0.03
        self._zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, min(w / span_x, h / span_y)))
        self._fitted_once = True
        self.update()

    # --- Coordinate Helpers ---

    def _overview_slot_rects(self) -> dict[str, QRectF]:
        """Tümü (7 Ağaç) görünümünde üstte Core, altta 6 lig ağacı için çakışmasız yuvalar."""
        w = max(420.0, float(self.width()))
        h = max(300.0, float(self.height()))
        pad = 10.0
        gap = 8.0
        top_h = (h - pad * 2.0 - gap) * 0.50
        bot_h = (h - pad * 2.0 - gap) - top_h
        slots: dict[str, QRectF] = {}
        if "core" in self._map.trees:
            slots["core"] = QRectF(pad, pad, w - pad * 2.0, top_h)
        league_ids = [tid for tid in ATLAS_TREE_ORDER if tid != "core" and tid in self._map.trees]
        if league_ids:
            n = len(league_ids)
            slot_w = (w - pad * 2.0 - gap * (n - 1)) / float(n)
            y0 = pad + top_h + gap
            for i, tid in enumerate(league_ids):
                slots[tid] = QRectF(pad + i * (slot_w + gap), y0, slot_w, bot_h)
        return slots

    def _overview_slot_transform(self, rect: QRectF, graph: AtlasTreeGraph) -> tuple[float, float, float]:
        min_x, min_y, max_x, max_y = graph.bounds
        label_reserve = 30.0
        inner_pad = 10.0
        aw = max(40.0, rect.width() - inner_pad * 2.0)
        ah = max(40.0, rect.height() - inner_pad * 2.0 - label_reserve)
        span_x = max(500.0, float(max_x - min_x)) * 1.12
        span_y = max(500.0, float(max_y - min_y)) * 1.14
        scale = min(aw / span_x, ah / span_y)
        cx_w = (min_x + max_x) / 2.0
        cy_w = (min_y + max_y) / 2.0
        cx_s = rect.center().x()
        cy_s = rect.top() + inner_pad + ah * 0.5
        return cx_s, cy_s, scale if scale > 0 else 0.01

    def _slot_world_to_screen(self, rect: QRectF, graph: AtlasTreeGraph, wx: float, wy: float) -> QPointF:
        min_x, min_y, max_x, max_y = graph.bounds
        cx_w = (min_x + max_x) / 2.0
        cy_w = (min_y + max_y) / 2.0
        cx_s, cy_s, scale = self._overview_slot_transform(rect, graph)
        return QPointF((wx - cx_w) * scale + cx_s, (wy - cy_w) * scale + cy_s)

    def _screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        wx = (sx - self.width() / 2.0) / self._zoom + self._cam_x
        wy = (sy - self.height() / 2.0) / self._zoom + self._cam_y
        return wx, wy

    def _world_to_screen(self, wx: float, wy: float) -> QPointF:
        sx = (wx - self._cam_x) * self._zoom + self.width() / 2.0
        sy = (wy - self._cam_y) * self._zoom + self.height() / 2.0
        return QPointF(sx, sy)

    def _visible_trees(self) -> list[AtlasTreeGraph]:
        if self._overview_mode:
            return [self._map.trees[tid] for tid in ATLAS_TREE_ORDER if tid in self._map.trees]
        g = self._map.trees.get(self._current_tree_id)
        return [g] if g is not None else []

    def _hit_test(self, sx: float, sy: float) -> tuple[str, AtlasGraphNode] | None:
        if self._overview_mode:
            slots = self._overview_slot_rects()
            for tid, rect in slots.items():
                if not rect.contains(QPointF(sx, sy)):
                    continue
                graph = self._map.trees.get(tid)
                if graph is None:
                    continue
                min_x, min_y, max_x, max_y = graph.bounds
                cx_w, cy_w = (min_x + max_x) / 2.0, (min_y + max_y) / 2.0
                cx_s, cy_s, scale = self._overview_slot_transform(rect, graph)
                wx = (sx - cx_s) / scale + cx_w
                wy = (sy - cy_s) / scale + cy_w
                nd = find_nearest_atlas_node(graph, wx, wy, max_dist=max(60.0, 14.0 / max(scale, 0.01)))
                if nd is not None:
                    return (tid, nd)
            return None
        wx, wy = self._screen_to_world(sx, sy)
        max_dist = max(45.0, 18.0 / max(self._zoom, 0.01))
        best_pair: tuple[str, AtlasGraphNode] | None = None
        best_d = max_dist
        for graph in self._visible_trees():
            nd = find_nearest_atlas_node(graph, wx, wy, max_dist=best_d)
            if nd is not None:
                d = math.hypot(nd.x - wx, nd.y - wy)
                if d < best_d:
                    best_d = d
                    best_pair = (graph.tree_id, nd)
        return best_pair

    # --- Events ---

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._fitted_once:
            self.fit_current()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._fitted_once:
            self.fit_current()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if self._overview_mode:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        pos = event.position()
        wx_before, wy_before = self._screen_to_world(pos.x(), pos.y())
        factor = 1.18 if delta > 0 else (1.0 / 1.18)
        new_zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, self._zoom * factor))
        if abs(new_zoom - self._zoom) > 1e-6:
            self._zoom = new_zoom
            wx_after, wy_after = self._screen_to_world(pos.x(), pos.y())
            self._cam_x += wx_before - wx_after
            self._cam_y += wy_before - wy_after
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._panning = True
            self._did_drag = False
            self._press_pos = event.position()
            self._last_pos = event.position()
            if not self._overview_mode:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if self._panning and not self._overview_mode:
            dx = pos.x() - self._last_pos.x()
            dy = pos.y() - self._last_pos.y()
            if (pos - self._press_pos).manhattanLength() > 4:
                self._did_drag = True
            self._cam_x -= dx / self._zoom
            self._cam_y -= dy / self._zoom
            self._last_pos = pos
            self.update()
            return

        if self._overview_mode:
            slots = self._overview_slot_rects()
            in_slot = any(r.contains(pos) for r in slots.values())
            self.setCursor(Qt.CursorShape.PointingHandCursor if in_slot else Qt.CursorShape.ArrowCursor)
            super().mouseMoveEvent(event)
            return

        hit = self._hit_test(pos.x(), pos.y())
        new_hov = (hit[0], hit[1].node_id) if hit is not None else None
        if new_hov != self._hovered:
            self._hovered = new_hov
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._panning:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if not self._did_drag:
                pos = event.position()
                if self._overview_mode:
                    slots = self._overview_slot_rects()
                    for tid, rect in slots.items():
                        if rect.contains(pos):
                            self._current_tree_id = tid
                            self.tree_clicked_in_overview.emit(tid)
                            self.update()
                            break
                else:
                    hit = self._hit_test(pos.x(), pos.y())
                    if hit is not None:
                        tid, nd = hit
                        self._selected = (tid, nd.node_id)
                        self.node_selected.emit(tid, nd.node_id)
                        self.update()
        super().mouseReleaseEvent(event)

    # --- Paint ---

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Koyu PoE 2 Atlas arka planı + hafif radyal vignette
        painter.fillRect(self.rect(), QColor("#090C13"))
        bg_grad = QRadialGradient(
            QPointF(self.width() * 0.5, self.height() * 0.5),
            max(self.width(), self.height()) * 0.72,
        )
        bg_grad.setColorAt(0.0, QColor(24, 30, 46, 150))
        bg_grad.setColorAt(1.0, QColor(7, 9, 14, 240))
        painter.fillRect(self.rect(), bg_grad)

        visible = self._visible_trees()
        if not visible:
            painter.setPen(QColor("#8B95AC"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Atlas tree data unavailable")
            return

        if self._overview_mode:
            self._paint_overview_grid(painter)
            return

        # Dünya koordinatlarına geç (Tek Ağaç)
        painter.save()
        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.scale(self._zoom, self._zoom)
        painter.translate(-self._cam_x, -self._cam_y)

        for graph in visible:
            self._paint_tree_world(painter, graph, zoom_hint=self._zoom)

        painter.restore()

        for graph in visible:
            start_nd = graph.nodes.get(graph.start_id)
            if start_nd is not None:
                self._paint_start_badge(painter, graph, start_nd)

        if self._hovered is not None:
            h_tid, h_nid = self._hovered
            h_graph = self._map.trees.get(h_tid)
            h_nd = h_graph.nodes.get(h_nid) if h_graph else None
            if h_graph is not None and h_nd is not None:
                self._paint_hover_tooltip(painter, h_graph, h_nd)

    def _paint_overview_grid(self, painter: QPainter) -> None:
        slots = self._overview_slot_rects()
        for tid in ATLAS_TREE_ORDER:
            rect = slots.get(tid)
            graph = self._map.trees.get(tid)
            if rect is None or graph is None:
                continue
            is_active = tid == self._current_tree_id
            accent = QColor(graph.accent)
            border_col = QColor(accent)
            border_col.setAlpha(210 if is_active else 95)
            bg_col = QColor("#121723" if is_active else "#0C1018")
            painter.setPen(QPen(border_col, 1.6 if is_active else 1.0))
            painter.setBrush(bg_col)
            painter.drawRoundedRect(rect, 7.0, 7.0)

            min_x, min_y, max_x, max_y = graph.bounds
            cx_w, cy_w = (min_x + max_x) / 2.0, (min_y + max_y) / 2.0
            cx_s, cy_s, scale = self._overview_slot_transform(rect, graph)

            painter.save()
            painter.setClipRect(rect.adjusted(2.0, 2.0, -2.0, -2.0))
            painter.translate(cx_s, cy_s)
            painter.scale(scale, scale)
            painter.translate(-cx_w, -cy_w)
            self._paint_tree_world(painter, graph, zoom_hint=scale)
            painter.restore()

            # Yuva alt çubuğunda resmi vektör sembol + çakışmasız başlangıç etiketi
            label = graph.start_label or tid.title()
            if tid != "core" and rect.width() < 155.0:
                label = label.replace("Atlas ", "").replace(" Start", "")
            emblem_sz = 20.0 if tid != "core" else 24.0
            font = QFont(self.font())
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            fm = QFontMetrics(font)
            max_txt_w = max(28, int(rect.width() - emblem_sz - 20.0))
            elided = fm.elidedText(label, Qt.TextElideMode.ElideRight, max_txt_w)
            tw = fm.horizontalAdvance(elided)
            total_w = emblem_sz + 6.0 + tw
            row_y = rect.bottom() - emblem_sz - 5.0
            start_x = rect.center().x() - total_w / 2.0
            draw_atlas_tree_emblem(
                painter,
                QRectF(start_x, row_y, emblem_sz, emblem_sz),
                tid,
                active=is_active,
            )
            painter.setPen(QColor("#FFF2CE" if is_active else "#DCE4F5"))
            painter.drawText(
                QRectF(start_x + emblem_sz + 6.0, row_y, tw + 4.0, emblem_sz),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided,
            )

    def _paint_tree_world(self, painter: QPainter, graph: AtlasTreeGraph, *, zoom_hint: float = 0.1) -> None:
        tid = graph.tree_id
        accent = QColor(graph.accent)
        rec_set = self._recommended_ids.get(tid, set())
        search_set = self._search_matched_ids.get(tid, set())
        alloc_set = self._allocated_ids.get(tid, set())
        has_preset = bool(alloc_set)

        line_w = max(10.0, 1.35 / max(zoom_hint, 0.015))

        # 1. Taban kenar çizgileri (preset aktifse hafif kısılır)
        edge_path = self._edge_paths.get(tid)
        if edge_path is not None:
            edge_col = QColor(accent)
            if has_preset:
                edge_col.setAlpha(68 if not self._overview_mode else 58)
            else:
                edge_col.setAlpha(135 if not self._overview_mode or tid == self._current_tree_id else 115)
            painter.setPen(QPen(edge_col, line_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(edge_path)

        # 2. Aktif Meta Preset parlayan altın bağlantı kenarları
        if has_preset:
            alloc_path = self._allocated_edge_paths.get(tid)
            if alloc_path is not None and not alloc_path.isEmpty():
                painter.setPen(
                    QPen(
                        QColor(255, 198, 66, 92),
                        line_w * 2.55,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(alloc_path)

                painter.setPen(
                    QPen(
                        QColor("#FFE07D"),
                        line_w * 1.38,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawPath(alloc_path)

        # 3. Düğümler
        for nd in graph.nodes.values():
            fx, fy = float(nd.x), float(nd.y)
            is_sel = self._selected == (tid, nd.node_id)
            is_hov = self._hovered == (tid, nd.node_id)
            is_alloc = nd.node_id in alloc_set
            is_rec = nd.node_id in rec_set
            is_srch = nd.node_id in search_set
            tier = self._node_tiers.get((tid, nd.node_id), "")
            is_trap = tier == "Trap"

            if nd.kind == "start":
                r = 66.0 if not self._overview_mode else 74.0
                glow = QRadialGradient(QPointF(fx, fy), r * 2.1)
                gc = QColor("#FFD966" if has_preset else accent)
                gc.setAlpha(175 if has_preset else 160)
                glow.setColorAt(0.0, gc)
                glow.setColorAt(1.0, QColor(0, 0, 0, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(fx, fy), r * 2.1, r * 2.1)
                painter.setPen(QPen(QColor("#FFF3C4"), max(8.0, r * 0.16)))
                painter.setBrush(QColor("#141925"))
                painter.drawEllipse(QPointF(fx, fy), r, r)
                continue

            if nd.kind == "keystone":
                r = 68.0 if nd.is_choice else 64.0
                if is_alloc:
                    halo = QRadialGradient(QPointF(fx, fy), r * 1.95)
                    halo.setColorAt(0.0, QColor(255, 214, 92, 130))
                    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo)
                    painter.drawEllipse(QPointF(fx, fy), r * 1.95, r * 1.95)

                poly = QPainterPath()
                for i in range(8):
                    a = math.radians(22.5 + i * 45.0)
                    pt = QPointF(fx + r * math.cos(a), fy + r * math.sin(a))
                    poly.moveTo(pt) if i == 0 else poly.lineTo(pt)
                poly.closeSubpath()

                if is_alloc:
                    rim_col = QColor("#FFE48F")
                    rim_w = 15.0
                    fill_col = QColor("#3A2B12") if not is_sel else QColor("#543E18")
                elif is_trap:
                    rim_col = QColor("#F06A5C")
                    rim_w = 11.0
                    fill_col = QColor("#2B1718")
                elif is_rec and not has_preset:
                    rim_col = QColor("#FFD966")
                    rim_w = 14.0
                    fill_col = QColor("#2A2016") if not is_sel else accent.darker(160)
                else:
                    rim_col = accent.darker(115) if has_preset else accent.lighter(125)
                    rim_w = 8.0 if has_preset else 9.5
                    fill_col = QColor("#181C26") if has_preset and not is_sel else (
                        QColor("#2A2016") if not is_sel else accent.darker(160)
                    )

                painter.setPen(QPen(rim_col, rim_w))
                painter.setBrush(fill_col)
                painter.drawPath(poly)

                # Çoktan Seçmeli (Choice) Keystone özel oyun içi halka + aktif 1/2/3 mührü
                if nd.is_choice:
                    ring_col = QColor("#FFE699" if (is_alloc or is_sel or not has_preset) else accent)
                    ring_col.setAlpha(220 if (is_alloc or is_sel or not has_preset) else 130)
                    dash_pen = QPen(ring_col, 6.0, Qt.PenStyle.DashLine)
                    painter.setPen(dash_pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(fx, fy), r + 17.0, r + 17.0)

                    # 4 ana yönde Choice soket elmas işaretçileri
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(ring_col)
                    for deg in (0.0, 90.0, 180.0, 270.0):
                        ar = math.radians(deg)
                        px = fx + (r + 17.0) * math.cos(ar)
                        py = fy + (r + 17.0) * math.sin(ar)
                        painter.drawEllipse(QPointF(px, py), 6.5, 6.5)

                    # İç madalyon yuvası + aktif seçenek numarası (1 / 2 / 3)
                    soc_r = r * 0.56
                    soc_grad = QRadialGradient(QPointF(fx, fy), soc_r)
                    soc_c = QColor(accent if not is_alloc else "#E5B84B")
                    soc_grad.setColorAt(0.0, soc_c.darker(135))
                    soc_grad.setColorAt(1.0, QColor("#10151F"))
                    painter.setPen(QPen(ring_col, 4.5))
                    painter.setBrush(soc_grad)
                    painter.drawEllipse(QPointF(fx, fy), soc_r, soc_r)

                    if not self._overview_mode and r * zoom_hint >= 7.5:
                        opt_num = self._active_choices.get((tid, nd.node_id), 1)
                        num_font = QFont(self.font())
                        num_font.setPixelSize(int(round(r * 0.72)))
                        num_font.setBold(True)
                        painter.setFont(num_font)
                        painter.setPen(QColor("#FFF8DC" if (is_alloc or not has_preset) else "#D7E0F2"))
                        painter.drawText(
                            QRectF(fx - soc_r, fy - soc_r, soc_r * 2.0, soc_r * 2.0),
                            Qt.AlignmentFlag.AlignCenter,
                            str(opt_num),
                        )

            elif nd.kind == "notable":
                r = 44.0
                if is_alloc:
                    halo = QRadialGradient(QPointF(fx, fy), r * 1.8)
                    halo.setColorAt(0.0, QColor(255, 210, 88, 110))
                    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo)
                    painter.drawEllipse(QPointF(fx, fy), r * 1.8, r * 1.8)
                    painter.setPen(QPen(QColor("#FFE082"), 12.0))
                    painter.setBrush(QColor("#332713") if not is_sel else QColor("#4C3919"))
                elif is_trap:
                    painter.setPen(QPen(QColor("#F06A5C"), 9.0, Qt.PenStyle.DashLine))
                    painter.setBrush(QColor("#291618") if not is_sel else QColor("#3D1E22"))
                elif is_rec and not has_preset:
                    painter.setPen(QPen(QColor("#FFD966"), 10.5))
                    painter.setBrush(QColor("#1B2130") if not is_sel else accent.darker(150))
                else:
                    rim = accent.darker(120) if has_preset else accent.lighter(120)
                    painter.setPen(QPen(rim, 6.0 if has_preset else 7.5))
                    painter.setBrush(QColor("#161B26") if has_preset and not is_sel else (
                        QColor("#1B2130") if not is_sel else accent.darker(150)
                    ))
                painter.drawEllipse(QPointF(fx, fy), r, r)
            else:
                r = 27.0 if is_alloc else 24.0
                if is_alloc:
                    painter.setPen(QPen(QColor("#FFD86B"), 7.5))
                    painter.setBrush(QColor("#2E2412"))
                else:
                    painter.setPen(QPen(accent.darker(135 if has_preset else 115), 4.5 if has_preset else 5.0))
                    painter.setBrush(QColor("#121620" if has_preset else "#141822"))
                painter.drawEllipse(QPointF(fx, fy), r, r)

            # Build DNA / önerilen altın halo (Serbest görünümde)
            if is_rec and not has_preset and not self._overview_mode:
                painter.setPen(QPen(QColor(255, 217, 102, 175), 7.5))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(fx, fy), r + 24.0, r + 24.0)

            # Arama eşleşmesi camgöbeği halka
            if is_srch:
                painter.setPen(QPen(QColor("#6CE5FF"), 12.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(fx, fy), r + 28.0, r + 28.0)

            # Seçili / hover beyaz halka
            if is_sel or is_hov:
                ring_off = 34.0 if nd.is_choice else 30.0
                painter.setPen(QPen(QColor("#FFFFFF" if is_sel else "#FFE29A"), 12.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(fx, fy), r + ring_off, r + ring_off)

    def _paint_start_badge(self, painter: QPainter, graph: AtlasTreeGraph, start_nd: AtlasGraphNode) -> None:
        sp = self._world_to_screen(float(start_nd.x), float(start_nd.y))
        is_active = (not self._overview_mode) or (graph.tree_id == self._current_tree_id)
        emblem_sz = 32.0 if not self._overview_mode else 24.0
        draw_atlas_tree_emblem(
            painter,
            QRectF(sp.x() - emblem_sz / 2.0, sp.y() - emblem_sz / 2.0, emblem_sz, emblem_sz),
            graph.tree_id,
            active=is_active,
        )
        # Resmi başlangıç etiketi (örn. "Atlas Ritual Start")
        label = graph.start_label or graph.tree_id.title()
        font = QFont(self.font())
        font.setPointSize(9 if not self._overview_mode else 8)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        tw = fm.horizontalAdvance(label)
        th = fm.height()
        pw = tw + 14
        ph = th + 6
        px = max(4.0, min(self.width() - pw - 4.0, sp.x() - pw / 2.0))
        py = sp.y() + emblem_sz / 2.0 + 4.0
        if py + ph > self.height() - 4.0:
            py = sp.y() - emblem_sz / 2.0 - ph - 4.0
        pill_rect = QRectF(px, py, pw, ph)
        painter.setPen(QPen(QColor(graph.accent), 1.3 if is_active else 0.9))
        painter.setBrush(QColor(15, 19, 29, 232))
        painter.drawRoundedRect(pill_rect, 5.0, 5.0)
        painter.setPen(QColor("#FFF2CE" if is_active else "#CBD5E8"))
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, label)

    def _paint_hover_tooltip(self, painter: QPainter, graph: AtlasTreeGraph, nd: AtlasGraphNode) -> None:
        sp = self._world_to_screen(float(nd.x), float(nd.y))
        title_font = QFont(self.font())
        title_font.setPointSize(10)
        title_font.setBold(True)
        body_font = QFont(self.font())
        body_font.setPointSize(9)

        tid = graph.tree_id
        tier = self._node_tiers.get((tid, nd.node_id), "")
        kind_tag = "CHOICE" if nd.is_choice else nd.kind.upper()
        if tier:
            tier_tag = "⚠ TRAP" if tier == "Trap" else f"TIER {tier}"
            header_tag = f"[{kind_tag} · {tier_tag}]"
        else:
            header_tag = f"[{kind_tag}]"

        title = nd.name or graph.start_label
        styled_lines: list[tuple[str, str]] = []
        for st in nd.stats[:3]:
            for sub in st.splitlines()[:2]:
                styled_lines.append((sub, "#DCE4F4"))

        if nd.is_choice:
            active_opt = self._active_choices.get((tid, nd.node_id), 1)
            for opt in nd.choices[:5]:
                is_act = opt.index == active_opt
                prefix = f"[{opt.index}] ★ " if is_act else f"[{opt.index}] "
                col = "#FFD966" if is_act else "#A9B8D4"
                styled_lines.append((f"{prefix}{opt.label}", col))
            if len(nd.choices) > 5:
                styled_lines.append((f"… +{len(nd.choices) - 5} more options", "#8E9BB5"))

        fm_t = QFontMetrics(title_font)
        fm_b = QFontMetrics(body_font)

        header_text = f"{header_tag} {title}"
        max_w = max(200, fm_t.horizontalAdvance(header_text) + 24)
        for ln, _c in styled_lines:
            max_w = max(max_w, min(400, fm_b.horizontalAdvance(ln) + 24))
        box_w = min(415.0, float(max_w))
        line_h = fm_b.height() + 2
        box_h = 26.0 + len(styled_lines) * line_h + (8.0 if styled_lines else 4.0)

        bx = sp.x() + 18.0
        by = sp.y() - box_h * 0.5
        if bx + box_w > self.width() - 6.0:
            bx = sp.x() - box_w - 18.0
        bx = max(6.0, min(self.width() - box_w - 6.0, bx))
        by = max(6.0, min(self.height() - box_h - 6.0, by))

        border_hex = "#F06A5C" if tier == "Trap" else ("#FFD966" if nd.is_choice else graph.accent)
        box = QRectF(bx, by, box_w, box_h)
        painter.setPen(QPen(QColor(border_hex), 1.5))
        painter.setBrush(QColor(12, 16, 25, 246))
        painter.drawRoundedRect(box, 6.0, 6.0)

        painter.setFont(title_font)
        painter.setPen(QColor(border_hex))
        elided_hdr = fm_t.elidedText(header_text, Qt.TextElideMode.ElideRight, int(box_w - 20.0))
        painter.drawText(
            QRectF(bx + 10.0, by + 5.0, box_w - 20.0, 20.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_hdr,
        )

        painter.setFont(body_font)
        cur_y = by + 26.0
        for ln, col_hex in styled_lines:
            painter.setPen(QColor(col_hex))
            elided = fm_b.elidedText(ln, Qt.TextElideMode.ElideRight, int(box_w - 20.0))
            painter.drawText(
                QRectF(bx + 10.0, cur_y, box_w - 20.0, line_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided,
            )
            cur_y += line_h


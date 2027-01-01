"""PoE 2 oyun içi envanter paperdoll tasarımından esinlenen ekipman seçim widget'ı.

Koyu obsidiyen, dövülmüş antik pirinç/altın çerçeveler, çok katmanlı malzeme
gölgelendirmeli PoE 2 sınıf silüetleri ve isteğe bağlı önbellekli PoECDN ikon
desteği sunar. Yalnızca PySide6 QPainter kullanır (sıfır ek bağımlılık).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QMenu, QSizePolicy, QWidget

from ..i18n import slot_label, t
from ..icon_resolver import get_icon_resolver
from ..models import ModOrigin, ParsedItem
from ..upgrade_finder import extract_item_metrics
from .item_preview_popup import _get_icon_fetcher

# (border_hex, aura_hex, badge_text_hex, interior_tint_hex, rim_glint_hex)
RARITY_STYLES: dict[str, tuple[str, str, str, str, str]] = {
    "Unique": ("#B56224", "#D06C22", "#E89346", "#2B1609", "#F5B873"),
    "Rare": ("#C8A458", "#BFA043", "#F3D785", "#241D0C", "#FBE9AE"),
    "Magic": ("#5B7BE0", "#4A69D6", "#9AB2FF", "#101830", "#C5D4FF"),
    "Normal": ("#857D70", "#766E62", "#D5CCC0", "#191612", "#E8E0D4"),
}

# Geriye dönük uyumluluk için 3'lü renk sözlüğü (border, aura, text)
RARITY_COLORS: dict[str, tuple[str, str, str]] = {
    k: (v[0], v[1], v[2]) for k, v in RARITY_STYLES.items()
}

# Warm forged-obsidian & hammered-brass material ramps: (highlight, mid, shadow, contour)
_MAT_RAMPS: dict[str, tuple[str, str, str, str]] = {
    "steel": ("#D4D8DC", "#848A92", "#3A3E45", "#141312"),
    "bronze": ("#E3BE75", "#9B7637", "#483316", "#1A1208"),
    "gold": ("#F5DA8D", "#C89D46", "#5E4315", "#211606"),
    "leather": ("#8F6242", "#5A3A24", "#2B1B11", "#140D08"),
    "wood": ("#926C48", "#5E4128", "#2E1E12", "#140D07"),
    "cloth": ("#7A6860", "#4E413B", "#261E1B", "#120E0D"),
    "obsidian": ("#3B3530", "#221E1A", "#12100E", "#080706"),
    "stone": ("#403A33", "#2A2520", "#181512", "#0D0B09"),
    "stone_hover": ("#595045", "#3C352D", "#221E19", "#120F0C"),
    "arcane": ("#8CE4FF", "#3A94D6", "#183B66", "#0B1D33"),
    "crimson": ("#E85A5A", "#A8242C", "#4A0D12", "#1E0507"),
}

_SET_TAB_KEYS = {
    1: ("Silah (Ana El)", "İkinci El"),
    2: ("Silah II (Ana El)", "İkinci El II"),
    3: ("Silah III (Ana El)", "İkinci El III"),
}
_SET_TAB_LABELS = {1: "I", 2: "II", 3: "III"}
_MAINHAND_SLOTS = frozenset(pair[0] for pair in _SET_TAB_KEYS.values())
_OFFHAND_SLOTS = frozenset(pair[1] for pair in _SET_TAB_KEYS.values())
_ALL_WEAPON_SLOTS = _MAINHAND_SLOTS | _OFFHAND_SLOTS


@dataclass(frozen=True)
class SlotSpec:
    """Normalleştirilmiş paperdoll grid koordinatlarında tek bir ekipman yuvası."""

    kind: str  # canonical key veya "mainhand" / "offhand"
    silhouette: str
    gx: float
    gy: float
    gw: float
    gh: float


PAPERDOLL_SLOTS: tuple[SlotSpec, ...] = (
    SlotSpec("mainhand", "sword_2h", 0.15, 0.54, 2.15, 4.32),
    SlotSpec("Kask", "helmet", 3.85, 0.14, 2.10, 2.10),
    SlotSpec("Zırh", "body", 3.75, 2.46, 2.30, 3.35),
    SlotSpec("Yüzük 3", "ring", 2.45, 2.10, 1.05, 1.12),
    SlotSpec("Kolye", "amulet", 6.30, 2.10, 1.05, 1.12),
    SlotSpec("offhand", "shield_kite", 7.50, 0.54, 2.15, 4.32),
    SlotSpec("Yüzük 1", "ring", 2.45, 3.55, 1.05, 1.12),
    SlotSpec("Yüzük 2", "ring", 6.30, 3.55, 1.05, 1.12),
    SlotSpec("Eldiven", "gloves", 1.65, 5.18, 1.85, 1.96),
    SlotSpec("Kemer", "belt", 3.75, 6.14, 2.30, 1.04),
    SlotSpec("Çizme", "boots", 6.30, 5.18, 1.85, 1.96),
    SlotSpec("Can Şişesi", "life_flask", 1.88, 7.52, 1.38, 2.86),
    SlotSpec("Tılsım 1", "charm", 3.46, 7.66, 0.88, 1.22),
    SlotSpec("Tılsım 2", "charm", 4.46, 7.66, 0.88, 1.22),
    SlotSpec("Tılsım 3", "charm", 5.46, 7.66, 0.88, 1.22),
    SlotSpec("Tılsım 4", "charm", 3.46, 9.02, 0.88, 1.22),
    SlotSpec("Tılsım 5", "charm", 4.46, 9.02, 0.88, 1.22),
    SlotSpec("Tılsım 6", "charm", 5.46, 9.02, 0.88, 1.22),
    SlotSpec("Mana Şişesi", "mana_flask", 6.54, 7.52, 1.38, 2.86),
)


def _blend_color(c1: QColor, c2: QColor, t_val: float) -> QColor:
    tt = max(0.0, min(1.0, t_val))
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * tt),
        int(c1.green() + (c2.green() - c1.green()) * tt),
        int(c1.blue() + (c2.blue() - c1.blue()) * tt),
        int(c1.alpha() + (c2.alpha() - c1.alpha()) * tt),
    )


def _ramp_colors(
    material: str,
    equipped: bool,
    is_hovered: bool,
    rarity_glint: QColor | None = None,
    rarity_tint: QColor | None = None,
) -> tuple[QColor, QColor, QColor, QColor]:
    if not equipped:
        hi, mid, lo, ct = _MAT_RAMPS["stone_hover" if is_hovered else "stone"]
        return QColor(hi), QColor(mid), QColor(lo), QColor(ct)

    hi_h, mid_h, lo_h, ct_h = _MAT_RAMPS.get(material, _MAT_RAMPS["steel"])
    hi, mid, lo, ct = QColor(hi_h), QColor(mid_h), QColor(lo_h), QColor(ct_h)
    if rarity_glint is not None:
        hi = _blend_color(hi, rarity_glint, 0.24 if material != "steel" else 0.16)
    if rarity_tint is not None:
        lo = _blend_color(lo, rarity_tint, 0.26)
    return hi, mid, lo, ct


def _paint_material_shape(
    painter: QPainter,
    path: QPainterPath,
    material: str,
    *,
    equipped: bool,
    is_hovered: bool = False,
    rarity_glint: QColor | None = None,
    rarity_tint: QColor | None = None,
    pen_width: float = 1.0,
    draw_shadow: bool = True,
    draw_bevel: bool = True,
    angle_vertical: bool = False,
    alpha: int = 255,
) -> None:
    """4-pass painterly PoE 2 material fill: drop shadow -> gradient -> bevel -> contour."""
    br = path.boundingRect()
    if br.width() <= 0.1 or br.height() <= 0.1:
        return

    hi, mid, lo, ct = _ramp_colors(material, equipped, is_hovered, rarity_glint, rarity_tint)
    if alpha < 255:
        for col in (hi, mid, lo, ct):
            col.setAlpha(alpha)

    # Pass 1: Grounded contact drop shadow
    if draw_shadow:
        painter.save()
        painter.translate(1.2, 1.8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 115 if equipped else 60))
        painter.drawPath(path)
        painter.restore()

    # Pass 2: Directional material gradient
    if angle_vertical:
        grad = QLinearGradient(br.topLeft(), br.bottomLeft())
    else:
        grad = QLinearGradient(br.topLeft(), br.bottomRight())
    grad.setColorAt(0.0, hi)
    grad.setColorAt(0.46, mid)
    grad.setColorAt(1.0, lo)
    painter.setBrush(grad)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPath(path)

    # Pass 3: Clipped top-left specular bevel + subtle warm rim
    if draw_bevel and equipped:
        painter.save()
        painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
        spec_col = _blend_color(hi, QColor("#FFF4D6"), 0.45)
        spec_col.setAlpha(min(92, int(alpha * 0.36)))
        spec_pen = QPen(spec_col, max(0.8, pen_width * 1.15))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(spec_pen)
        painter.translate(0.75, 0.75)
        painter.drawPath(path)
        painter.restore()

    # Pass 4: Crisp dark forged contour
    if pen_width > 0:
        if equipped and rarity_glint is not None:
            contour = _blend_color(ct, rarity_glint, 0.14)
        else:
            contour = ct
        if alpha < 255:
            contour.setAlpha(alpha)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(contour, pen_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)


def _draw_rivet(painter: QPainter, x: float, y: float, r: float, equipped: bool) -> None:
    """Tiny domed brass/iron rivet."""
    painter.setPen(QPen(QColor(12, 9, 6, 180), 0.6))
    painter.setBrush(QColor("#D8B872" if equipped else "#474038"))
    painter.drawEllipse(QPointF(x, y), r, r)
    if equipped and r >= 1.1:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 245, 210, 190))
        painter.drawEllipse(QPointF(x - r * 0.3, y - r * 0.3), r * 0.36, r * 0.36)


def _draw_gem(
    painter: QPainter,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    color_hex: str,
    *,
    diamond: bool = True,
    equipped: bool = True,
) -> None:
    """Faceted gemstone with dark bezel and specular glint."""
    base = QColor(color_hex) if equipped else QColor("#3A3530")
    hi = _blend_color(base, QColor("#FFFFFF"), 0.55 if equipped else 0.15)
    lo = _blend_color(base, QColor("#0B0807"), 0.52)

    if diamond:
        poly = QPolygonF(
            [
                QPointF(cx, cy - ry),
                QPointF(cx + rx, cy),
                QPointF(cx, cy + ry),
                QPointF(cx - rx, cy),
            ]
        )
        path = QPainterPath()
        path.addPolygon(poly)
        path.closeSubpath()
    else:
        path = QPainterPath()
        path.addEllipse(QPointF(cx, cy), rx, ry)

    grad = QRadialGradient(QPointF(cx - rx * 0.25, cy - ry * 0.28), max(rx, ry) * 1.45)
    grad.setColorAt(0.0, hi)
    grad.setColorAt(0.45, base)
    grad.setColorAt(1.0, lo)
    painter.setBrush(grad)
    painter.setPen(QPen(QColor("#1A130B"), 0.75))
    painter.drawPath(path)

    if equipped:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 250, 240, 200))
        painter.drawEllipse(QPointF(cx - rx * 0.26, cy - ry * 0.28), max(0.8, rx * 0.28), max(0.8, ry * 0.24))


def _poly_path(pts: list[tuple[float, float]]) -> QPainterPath:
    path = QPainterPath()
    if not pts:
        return path
    path.moveTo(pts[0][0], pts[0][1])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    path.closeSubpath()
    return path


def _rot_pt(cx: float, cy: float, lx: float, ly: float, rad: float) -> QPointF:
    ca = math.cos(rad)
    sa = math.sin(rad)
    return QPointF(cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)


def _rot_poly_path(cx: float, cy: float, pts: list[tuple[float, float]], rad: float) -> QPainterPath:
    path = QPainterPath()
    if not pts:
        return path
    p0 = _rot_pt(cx, cy, pts[0][0], pts[0][1], rad)
    path.moveTo(p0)
    for lx, ly in pts[1:]:
        path.lineTo(_rot_pt(cx, cy, lx, ly, rad))
    path.closeSubpath()
    return path


def _chamfer_rect_path(rect: QRectF, c: float) -> QPainterPath:
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
    ch = max(0.0, min(c, rect.width() * 0.25, rect.height() * 0.25))
    return _poly_path(
        [
            (x0 + ch, y0),
            (x1 - ch, y0),
            (x1, y0 + ch),
            (x1, y1 - ch),
            (x1 - ch, y1),
            (x0 + ch, y1),
            (x0, y1 - ch),
            (x0, y0 + ch),
        ]
    )


def _tab_chamfer_path(rect: QRectF, c: float = 3.0) -> QPainterPath:
    """Top-chamfered brass tab that docks flush onto a weapon slot top edge."""
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
    ch = max(1.0, min(c, rect.width() * 0.22, rect.height() * 0.35))
    return _poly_path([(x0 + ch, y0), (x1 - ch, y0), (x1, y0 + ch), (x1, y1), (x0, y1), (x0, y0 + ch)])


def _item_effective_rarity_accent(item: ParsedItem | None) -> str:
    if item is None:
        return "#6B6254"
    r = item.rarity or "Normal"
    if r == "Unique":
        return "#E87A35"
    if r == "Rare":
        return "#E8BE54"
    if r == "Magic":
        return "#6E92FF"
    return "#A8A095"


def _charm_index_from_key(slot_key: str) -> int:
    for ch in ("6", "5", "4", "3", "2", "1"):
        if ch in slot_key:
            return ((int(ch) - 1) % 3) + 1
    return 1


class EquipmentPaperdollWidget(QWidget):
    """Path of Exile 2 karakter envanteri paperdoll görselleştirmesi."""

    GRID_W = 9.8
    GRID_H = 10.9

    slot_selected = Signal(str)
    weapon_set_changed = Signal(int)
    slot_hover_entered = Signal(str, object)  # slot_key, global QRect
    slot_hover_left = Signal()
    slot_paste_requested = Signal(str)
    slot_remove_requested = Signal(str)
    slot_custom_search_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("EquipmentPaperdoll")
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumSize(236, 228)

        self._items: dict[str, ParsedItem] = {}
        self._resolved_icons: dict[str, str] = {}
        self._selected_slot: str = "Silah (Ana El)"
        self._hovered_slot: str | None = None
        self._hovered_set_tab: tuple[str, int] | None = None
        self._weapon_set: int = 1  # 1, 2, or 3

        self._icon_fetcher = _get_icon_fetcher()
        self._icon_fetcher.icon_ready.connect(self._on_icon_ready)

        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(130)
        self._hover_timer.timeout.connect(self._emit_hover_preview)
        self._pending_hover_slot: str | None = None

    def sizeHint(self) -> QSize:
        return QSize(320, 340)

    def minimumSizeHint(self) -> QSize:
        return QSize(236, 228)

    def weapon_set(self) -> int:
        return self._weapon_set

    def set_weapon_set(self, set_num: int) -> None:
        target = set_num if set_num in _SET_TAB_KEYS else 1
        if target == self._weapon_set:
            return
        self._weapon_set = target
        if self._selected_slot in _MAINHAND_SLOTS:
            self._selected_slot = _SET_TAB_KEYS[target][0]
        elif self._selected_slot in _OFFHAND_SLOTS:
            self._selected_slot = _SET_TAB_KEYS[target][1]
        self.weapon_set_changed.emit(target)
        self.update()

    def selected_slot(self) -> str:
        return self._selected_slot

    def set_selected_slot(self, slot_key: str) -> None:
        for set_num, pair in _SET_TAB_KEYS.items():
            if slot_key in pair:
                self._weapon_set = set_num
                break
        self._selected_slot = slot_key
        self.update()

    def set_equipped_items(self, items: dict[str, ParsedItem]) -> None:
        self._items = dict(items)
        self._resolved_icons.clear()
        resolver = get_icon_resolver()
        for slot_key, item in self._items.items():
            url = item.icon_url or resolver.resolve(item, allow_class_fallback=True)
            if url:
                self._resolved_icons[slot_key] = url
                self._icon_fetcher.fetch_async(url)
            for s_url in item.socket_icons:
                if s_url:
                    self._icon_fetcher.fetch_async(s_url)
        self.update()

    def retranslate(self) -> None:
        self.update()

    def _resolve_slot_key(self, spec: SlotSpec) -> str:
        pair = _SET_TAB_KEYS.get(self._weapon_set, _SET_TAB_KEYS[1])
        if spec.kind == "mainhand":
            return pair[0]
        if spec.kind == "offhand":
            return pair[1]
        return spec.kind

    def _grid_box(self) -> QRectF:
        pad = 6.0
        avail_w = max(80.0, self.width() - pad * 2)
        avail_h = max(80.0, self.height() - pad * 2)
        scale = min(avail_w / self.GRID_W, avail_h / self.GRID_H)
        gw = self.GRID_W * scale
        gh = self.GRID_H * scale
        ox = (self.width() - gw) / 2.0
        oy = (self.height() - gh) / 2.0
        return QRectF(ox, oy, gw, gh)

    def _slot_rect_f(self, spec: SlotSpec, grid_box: QRectF | None = None) -> QRectF:
        box = grid_box or self._grid_box()
        unit_x = box.width() / self.GRID_W
        unit_y = box.height() / self.GRID_H
        return QRectF(
            box.x() + spec.gx * unit_x,
            box.y() + spec.gy * unit_y,
            spec.gw * unit_x,
            spec.gh * unit_y,
        )

    def _weapon_tab_rects(self, grid_box: QRectF | None = None) -> list[tuple[str, int, QRectF]]:
        box = grid_box or self._grid_box()
        unit_x = box.width() / self.GRID_W
        unit_y = box.height() / self.GRID_H
        tab_h = max(14.0, 0.38 * unit_y)
        slot_top = box.y() + 0.54 * unit_y
        tab_y = slot_top - tab_h + 1.0  # Flush dock onto weapon slot top frame
        rects: list[tuple[str, int, QRectF]] = []
        set_nums = (1, 2, 3)
        gap = 1.5
        for side, gx in (("left", 0.15), ("right", 7.50)):
            total_w = 2.15 * unit_x
            single_w = (total_w - gap * (len(set_nums) - 1)) / len(set_nums)
            sx = box.x() + gx * unit_x
            for idx, set_num in enumerate(set_nums):
                rects.append((side, set_num, QRectF(sx + idx * (single_w + gap), tab_y, single_w, tab_h)))
        return rects

    def slot_rect(self, slot_key: str) -> QRect:
        box = self._grid_box()
        for spec in PAPERDOLL_SLOTS:
            if self._resolve_slot_key(spec) == slot_key:
                return self._slot_rect_f(spec, box).toRect()
        return QRect()

    def slot_global_rect(self, slot_key: str) -> QRect:
        r = self.slot_rect(slot_key)
        if not r.isValid():
            return QRect()
        top_left = self.mapToGlobal(r.topLeft())
        return QRect(top_left, r.size())

    def slot_at_point(self, pos: QPoint) -> str | None:
        pt = QPointF(pos)
        box = self._grid_box()
        for spec in PAPERDOLL_SLOTS:
            if self._slot_rect_f(spec, box).contains(pt):
                return self._resolve_slot_key(spec)
        return None

    def _tab_at_point(self, pos: QPoint) -> tuple[str, int] | None:
        pt = QPointF(pos)
        box = self._grid_box()
        for side, set_num, rect in self._weapon_tab_rects(box):
            if rect.contains(pt):
                return (side, set_num)
        return None

    def _on_icon_ready(self, _url: str, _raw: bytes) -> None:
        self.update()

    def _emit_hover_preview(self) -> None:
        if not self._pending_hover_slot:
            return
        slot_key = self._pending_hover_slot
        if slot_key in self._items and self.underMouse():
            grect = self.slot_global_rect(slot_key)
            if grect.isValid():
                self.slot_hover_entered.emit(slot_key, grect)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered_slot = None
        self._hovered_set_tab = None
        self._pending_hover_slot = None
        self._hover_timer.stop()
        self.slot_hover_left.emit()
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        tab = self._tab_at_point(pos)
        hit_slot = None if tab else self.slot_at_point(pos)

        changed = tab != self._hovered_set_tab or hit_slot != self._hovered_slot
        self._hovered_set_tab = tab
        self._hovered_slot = hit_slot

        if tab or hit_slot:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

        if hit_slot and hit_slot in self._items:
            if self._pending_hover_slot != hit_slot:
                self._pending_hover_slot = hit_slot
                self._hover_timer.start()
        else:
            if self._pending_hover_slot is not None:
                self._pending_hover_slot = None
                self._hover_timer.stop()
                self.slot_hover_left.emit()

        if changed:
            if hit_slot:
                item = self._items.get(hit_slot)
                tip = (
                    f"{slot_label(hit_slot)} — {item.display_title}"
                    if item
                    else t("doll.empty_slot_tip", slot=slot_label(hit_slot))
                )
                self.setToolTip(tip)
            elif tab:
                self.setToolTip(t("doll.weapon_set_tip", num=tab[1]))
            else:
                self.setToolTip("")
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton:
            tab = self._tab_at_point(pos)
            if tab is not None:
                self.set_weapon_set(tab[1])
                if self._selected_slot in _ALL_WEAPON_SLOTS:
                    self.slot_selected.emit(self._selected_slot)
                return
            slot_key = self.slot_at_point(pos)
            if slot_key:
                self._selected_slot = slot_key
                self.slot_selected.emit(slot_key)
                self.update()
                return
        elif event.button() == Qt.MouseButton.RightButton:
            slot_key = self.slot_at_point(pos)
            if slot_key:
                self._selected_slot = slot_key
                self.slot_selected.emit(slot_key)
                self.update()
                self._show_slot_context_menu(slot_key, event.globalPosition().toPoint())
                return
        super().mousePressEvent(event)

    def _show_slot_context_menu(self, slot_key: str, global_pos: QPoint) -> None:
        menu = QMenu(self)
        act_paste = menu.addAction(t("doll.ctx.paste", slot=slot_label(slot_key)))
        act_custom = menu.addAction(t("doll.ctx.custom_search", slot=slot_label(slot_key)))
        act_remove = None
        if slot_key in self._items:
            menu.addSeparator()
            act_remove = menu.addAction(t("doll.ctx.remove"))
        chosen = menu.exec(global_pos)
        if chosen == act_paste:
            self.slot_paste_requested.emit(slot_key)
        elif chosen == act_custom:
            self.slot_custom_search_requested.emit(slot_key)
        elif act_remove is not None and chosen == act_remove:
            self.slot_remove_requested.emit(slot_key)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

            box = self._grid_box()
            self._paint_backdrop(painter, box)

            # Silah Seti I / II / III sekmeleri (yuva üst kenarına kenetli pirinç kulakçıklar)
            for side, set_num, rect in self._weapon_tab_rects(box):
                is_active = self._weapon_set == set_num
                is_hover = self._hovered_set_tab == (side, set_num)
                slot_keys = _SET_TAB_KEYS[set_num]
                side_slot = slot_keys[0] if side == "left" else slot_keys[1]
                has_inactive_item = (not is_active) and (side_slot in self._items)
                self._paint_weapon_set_tab(painter, rect, set_num, is_active, is_hover, has_inactive_item)

            # Ekipman yuvaları
            mh_key = _SET_TAB_KEYS.get(self._weapon_set, _SET_TAB_KEYS[1])[0]
            mh_item = self._items.get(mh_key)
            mh_is_2h = self._is_two_handed_weapon(mh_item)

            for spec in PAPERDOLL_SLOTS:
                slot_key = self._resolve_slot_key(spec)
                rect = self._slot_rect_f(spec, box)
                item = self._items.get(slot_key)
                is_selected = slot_key == self._selected_slot
                is_hovered = slot_key == self._hovered_slot
                ghost_item = mh_item if (spec.kind == "offhand" and item is None and mh_is_2h) else None
                ghost_slot_key = mh_key if ghost_item is not None else ""
                self._paint_slot(
                    painter,
                    spec,
                    slot_key,
                    rect,
                    item,
                    is_selected,
                    is_hovered,
                    ghost_item=ghost_item,
                    ghost_slot_key=ghost_slot_key,
                )
        finally:
            painter.end()

    @staticmethod
    def _is_two_handed_weapon(item: ParsedItem | None) -> bool:
        """Return True if ``item`` is a PoE 2 two-handed weapon (projects ghost into empty offhand)."""
        if item is None:
            return False
        cls = (item.item_class or "").strip()
        if cls in {
            "Two Hand Swords",
            "Two Hand Axes",
            "Two Hand Maces",
            "Bows",
            "Crossbows",
            "Quarterstaves",
            "Staves",
            "Talismans",
        }:
            return True
        cls_low = cls.lower()
        base_low = (item.base_type or "").lower()
        if any(k in cls_low for k in ("one hand", "shield", "buckler", "quiver", "focus", "foci", "spear", "dagger", "claw", "wand", "sceptre")):
            return False
        if "two hand" in cls_low or "warstaff" in cls_low:
            return True
        return any(k in base_low for k in ("greatsword", "longsword", "greataxe", "maul", "quarterstaff", "crossbow"))

    def _paint_backdrop(self, painter: QPainter, box: QRectF) -> None:
        outer = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        # Warm forged-obsidian sanctuary spotlight
        bg = QRadialGradient(
            QPointF(box.center().x(), box.y() + box.height() * 0.36),
            max(box.width(), box.height()) * 0.80,
        )
        bg.setColorAt(0.0, QColor("#181410"))
        bg.setColorAt(0.55, QColor("#0E0C0A"))
        bg.setColorAt(1.0, QColor("#070605"))
        painter.setBrush(bg)
        painter.setPen(QPen(QColor("#3A2E1E"), 1.0))
        painter.drawRoundedRect(outer, 6, 6)

        # Inner antique bronze hairline border + 4 corner diamond studs
        inner_frame = outer.adjusted(3.5, 3.5, -3.5, -3.5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(140, 111, 54, 72), 0.9))
        painter.drawRoundedRect(inner_frame, 4, 4)

        for cx, cy in (
            (inner_frame.left() + 4, inner_frame.top() + 4),
            (inner_frame.right() - 4, inner_frame.top() + 4),
            (inner_frame.left() + 4, inner_frame.bottom() - 4),
            (inner_frame.right() - 4, inner_frame.bottom() - 4),
        ):
            stud = QPolygonF([QPointF(cx, cy - 2.6), QPointF(cx + 2.6, cy), QPointF(cx, cy + 2.6), QPointF(cx - 2.6, cy)])
            painter.setBrush(QColor(200, 164, 88, 125))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(stud)

        # Subtle Gothic pointed sanctuary arch behind helmet/chest
        cx = box.center().x()
        arch_l = cx - box.width() * 0.29
        arch_r = cx + box.width() * 0.29
        arch_base = box.y() + box.height() * 0.62
        arch_spring = box.y() + box.height() * 0.28
        arch_apex = box.y() + box.height() * 0.015
        arch = QPainterPath()
        arch.moveTo(arch_l, arch_base)
        arch.lineTo(arch_l, arch_spring)
        arch.quadTo(arch_l + box.width() * 0.02, arch_apex + box.height() * 0.06, cx, arch_apex)
        arch.quadTo(arch_r - box.width() * 0.02, arch_apex + box.height() * 0.06, arch_r, arch_spring)
        arch.lineTo(arch_r, arch_base)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(200, 164, 88, 34), 1.0))
        painter.drawPath(arch)

        # Faint 8-point Atlas compass ring behind torso
        comp_cy = box.y() + box.height() * 0.37
        comp_r = box.width() * 0.27
        painter.setPen(QPen(QColor(180, 148, 80, 22), 0.9))
        painter.drawEllipse(QPointF(cx, comp_cy), comp_r, comp_r)
        painter.drawEllipse(QPointF(cx, comp_cy), comp_r * 0.80, comp_r * 0.80)
        for i in range(8):
            ang = i * math.pi / 4.0
            r_in = comp_r * 0.72
            r_out = comp_r * (1.06 if i % 2 == 0 else 0.94)
            painter.drawLine(
                QPointF(cx + math.cos(ang) * r_in, comp_cy + math.sin(ang) * r_in),
                QPointF(cx + math.cos(ang) * r_out, comp_cy + math.sin(ang) * r_out),
            )

        # Ornamental bronze divider rail above Flasks & Charms (y = 7.26)
        unit_y = box.height() / self.GRID_H
        div_y = box.y() + 7.26 * unit_y
        div_l = box.x() + box.width() * 0.12
        div_r = box.right() - box.width() * 0.12
        div_grad = QLinearGradient(div_l, div_y, div_r, div_y)
        div_grad.setColorAt(0.0, QColor(140, 111, 54, 0))
        div_grad.setColorAt(0.25, QColor(140, 111, 54, 96))
        div_grad.setColorAt(0.50, QColor(200, 164, 88, 130))
        div_grad.setColorAt(0.75, QColor(140, 111, 54, 96))
        div_grad.setColorAt(1.0, QColor(140, 111, 54, 0))
        painter.setPen(QPen(div_grad, 1.0))
        painter.drawLine(QPointF(div_l, div_y), QPointF(div_r, div_y))
        dm = QPolygonF([QPointF(cx, div_y - 3.2), QPointF(cx + 4.2, div_y), QPointF(cx, div_y + 3.2), QPointF(cx - 4.2, div_y)])
        painter.setBrush(QColor("#241C12"))
        painter.setPen(QPen(QColor("#C8A458"), 0.9))
        painter.drawPolygon(dm)

        # Pedestal rule at bottom (y = 10.52)
        ped_y = box.y() + 10.52 * unit_y
        ped_grad = QLinearGradient(box.x() + box.width() * 0.10, ped_y, box.right() - box.width() * 0.10, ped_y)
        ped_grad.setColorAt(0.0, QColor(140, 111, 54, 0))
        ped_grad.setColorAt(0.5, QColor(186, 148, 76, 85))
        ped_grad.setColorAt(1.0, QColor(140, 111, 54, 0))
        painter.setPen(QPen(ped_grad, 1.0))
        painter.drawLine(QPointF(box.x() + box.width() * 0.10, ped_y), QPointF(box.right() - box.width() * 0.10, ped_y))

    def _paint_weapon_set_tab(
        self,
        painter: QPainter,
        rect: QRectF,
        set_num: int,
        is_active: bool,
        is_hovered: bool,
        has_inactive_item: bool,
    ) -> None:
        tab_path = _tab_chamfer_path(rect, 3.0)
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        if is_active:
            grad.setColorAt(0.0, QColor("#3D2E16"))
            grad.setColorAt(1.0, QColor("#1D160B"))
            border = QColor("#D7B263")
            fg = QColor("#F8E6B5")
        elif is_hovered:
            grad.setColorAt(0.0, QColor("#29231B"))
            grad.setColorAt(1.0, QColor("#15120E"))
            border = QColor("#9C804A")
            fg = QColor("#DDD1BA")
        else:
            grad.setColorAt(0.0, QColor("#171410"))
            grad.setColorAt(1.0, QColor("#0E0C0A"))
            border = QColor("#3A3125")
            fg = QColor("#8A7E6B")

        painter.setBrush(grad)
        painter.setPen(QPen(border, 1.05 if is_active else 0.9))
        painter.drawPath(tab_path)

        if is_active:
            painter.setPen(QPen(QColor("#F7DF99"), 1.0))
            painter.drawLine(QPointF(rect.left() + 3, rect.top() + 1.2), QPointF(rect.right() - 3, rect.top() + 1.2))

        font = painter.font()
        base_px = max(8, min(11, int(rect.height() * 0.62)))
        if rect.width() < 22:
            base_px = max(7, base_px - (1 if set_num == 3 else 0))
        elif set_num == 3 and rect.width() < 24:
            base_px = max(8, base_px - 1)
        font.setPixelSize(base_px)
        font.setBold(is_active)
        painter.setFont(font)
        painter.setPen(fg)
        text_rect = rect.adjusted(0.0, 0.0, -2.0, 0.0) if (has_inactive_item and rect.width() < 24) else rect
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, _SET_TAB_LABELS.get(set_num, str(set_num)))

        # Tiny gold pip showing the inactive weapon swap set holds an item
        if has_inactive_item:
            pip_r = 1.3 if rect.width() < 22 else 1.8
            px = rect.right() - (pip_r + 1.3)
            py = rect.top() + (pip_r + 1.3)
            painter.setBrush(QColor("#E8B954"))
            painter.setPen(QPen(QColor("#1A1206"), 0.6))
            painter.drawEllipse(QPointF(px, py), pip_r, pip_r)

    def _paint_slot(
        self,
        painter: QPainter,
        spec: SlotSpec,
        slot_key: str,
        rect: QRectF,
        item: ParsedItem | None,
        is_selected: bool,
        is_hovered: bool,
        *,
        ghost_item: ParsedItem | None = None,
        ghost_slot_key: str = "",
    ) -> None:
        rarity = (item.rarity if item else "Normal") or "Normal"
        b_hex, a_hex, text_hex, tint_hex, glint_hex = RARITY_STYLES.get(rarity, RARITY_STYLES["Normal"])

        # Layer 1: Deep obsidian cavity (equipped) or recessed chiseled stone well (empty, no DotLine)
        if item is not None:
            cavity = QLinearGradient(rect.topLeft(), rect.bottomRight())
            cavity.setColorAt(0.0, _blend_color(QColor("#15110D"), QColor(tint_hex), 0.55))
            cavity.setColorAt(0.55, QColor("#0E0B09"))
            cavity.setColorAt(1.0, QColor("#080706"))
            painter.setBrush(cavity)
            border_color = QColor("#F3CE6B") if is_selected else QColor(b_hex)
            border_w = 1.65 if is_selected else (1.35 if is_hovered else 1.15)
            painter.setPen(QPen(border_color, border_w))
            painter.drawRoundedRect(rect, 3.5, 3.5)
        else:
            recess = QLinearGradient(rect.topLeft(), rect.bottomRight())
            recess.setColorAt(0.0, QColor("#0C0A08"))
            recess.setColorAt(0.5, QColor("#120F0C"))
            recess.setColorAt(1.0, QColor("#181410"))
            painter.setBrush(recess)
            border_color = QColor("#F2C963") if is_selected else (QColor("#8C6F36") if is_hovered else QColor("#2F2820"))
            border_w = 1.55 if is_selected else (1.1 if is_hovered else 0.95)
            painter.setPen(QPen(border_color, border_w))
            painter.drawRoundedRect(rect, 3.5, 3.5)

            # Inner chiseled stone bevel (top-left shadow, bottom-right faint highlight)
            ir = rect.adjusted(2.2, 2.2, -2.2, -2.2)
            painter.setPen(QPen(QColor(0, 0, 0, 140), 0.9))
            painter.drawLine(ir.topLeft(), ir.topRight())
            painter.drawLine(ir.topLeft(), ir.bottomLeft())
            painter.setPen(QPen(QColor(150, 128, 92, 34 if not is_hovered else 66), 0.8))
            painter.drawLine(ir.bottomLeft(), ir.bottomRight())
            painter.drawLine(ir.topRight(), ir.bottomRight())

        # Layer 2: Rarity radial aura + subtle top-left diagonal light sweep
        if item is not None:
            aura_c = QColor(a_hex)
            aura_c.setAlpha(86 if (is_hovered or is_selected) else 52)
            aura = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.58)
            aura.setColorAt(0.0, aura_c)
            aura.setColorAt(0.65, QColor(aura_c.red(), aura_c.green(), aura_c.blue(), aura_c.alpha() // 3))
            aura.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(aura)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 2.5, 2.5)

            # Top-left metallic diagonal sheen
            sweep = QLinearGradient(rect.topLeft(), rect.center())
            sweep.setColorAt(0.0, QColor(255, 236, 190, 22))
            sweep.setColorAt(0.55, QColor(255, 236, 190, 5))
            sweep.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(sweep)
            painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 2.5, 2.5)

            # Subtle inner bronze frame line
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(glint_hex) if is_selected else QColor(b_hex), 0.55))
            inner_col = QColor(glint_hex)
            inner_col.setAlpha(68 if is_selected else 42)
            painter.setPen(QPen(inner_col, 0.7))
            painter.drawRoundedRect(rect.adjusted(2.2, 2.2, -2.2, -2.2), 2.0, 2.0)

        # Layer 3: Item art (cached PoECDN PNG or 4-pass painterly PoE 2 silhouette)
        has_metric = bool(item is not None and rect.height() >= 38 and self._short_metric_text(slot_key, item))
        pill_h = min(15.0, max(12.0, rect.height() * 0.25)) if has_metric else 0.0
        has_sockets = bool(item is not None and item.rune_sockets > 0)
        socket_reserve = (max(10.0, min(14.5, rect.width() * 0.19)) + 3.0) if (has_sockets and rect.height() >= 48) else 0.0

        bottom_pad = 3.0 + (pill_h + 1.0 if has_metric else 0.0) + socket_reserve
        art_rect = rect.adjusted(4.0, 4.0, -4.0, -bottom_pad)
        if art_rect.height() < 12.0:
            art_rect = rect.adjusted(3.0, 3.0, -3.0, -3.0)

        drew_pixmap = False
        resolved_url = self._resolved_icons.get(slot_key, "") if item is not None else ""
        if not resolved_url and item is not None:
            resolved_url = item.icon_url
        if item is not None and resolved_url:
            raw = self._icon_fetcher.get_cached(resolved_url)
            if raw:
                pm = QPixmap()
                if pm.loadFromData(raw) and not pm.isNull():
                    scaled = pm.scaled(
                        art_rect.size().toSize(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    dx = art_rect.center().x() - scaled.width() / 2.0
                    dy = art_rect.center().y() - scaled.height() / 2.0
                    # Grounded drop-shadow oval beneath real PoECDN / poe2db sprite
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(0, 0, 0, 108))
                    painter.drawEllipse(
                        QPointF(art_rect.center().x(), dy + scaled.height() * 0.90),
                        scaled.width() * 0.34,
                        max(2.5, scaled.height() * 0.08),
                    )
                    painter.drawPixmap(QPointF(dx, dy), scaled)
                    drew_pixmap = True

        if not drew_pixmap:
            if item is None and ghost_item is not None:
                # PoE 2-style semi-transparent ghost copy of the 2H weapon in the empty offhand slot
                painter.save()
                painter.setOpacity(0.32 if not is_hovered else 0.42)
                ghost_url = self._resolved_icons.get(ghost_slot_key, "") or ghost_item.icon_url
                drew_ghost_pm = False
                if ghost_url:
                    g_raw = self._icon_fetcher.get_cached(ghost_url)
                    if g_raw:
                        g_pm = QPixmap()
                        if g_pm.loadFromData(g_raw) and not g_pm.isNull():
                            g_scaled = g_pm.scaled(
                                art_rect.size().toSize(),
                                Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation,
                            )
                            gdx = art_rect.center().x() - g_scaled.width() / 2.0
                            gdy = art_rect.center().y() - g_scaled.height() / 2.0
                            painter.drawPixmap(QPointF(gdx, gdy), g_scaled)
                            drew_ghost_pm = True
                if not drew_ghost_pm:
                    mh_spec = SlotSpec("mainhand", "sword_2h", 0, 0, 1, 1)
                    g_kind = self._effective_silhouette(mh_spec, ghost_item)
                    self._paint_silhouette(painter, art_rect, g_kind, ghost_slot_key or "Silah (Ana El)", ghost_item, False)
                painter.restore()
            else:
                sil_kind = self._effective_silhouette(spec, item)
                self._paint_silhouette(painter, art_rect, sil_kind, slot_key, item, is_hovered)

        # Layer 4: Carved stone/bronze rune sockets cleanly ABOVE metric pill (never on sword crossguard)
        if has_sockets and item is not None:
            self._paint_rune_sockets(painter, rect, item, pill_h)

        # Layer 5: Top-right status micro-badges & top-left quality tick
        if item is not None:
            bx = rect.right() - 7.0
            by = rect.top() + 7.0
            if item.corrupted:
                _draw_gem(painter, bx, by, 3.6, 4.1, "#E03A3E", diamond=True, equipped=True)
                bx -= 8.5
            if item.mirrored:
                _draw_gem(painter, bx, by, 3.3, 3.8, "#6AD7F5", diamond=True, equipped=True)
                bx -= 8.5
            if item.sanctified:
                self._draw_star(painter, bx, by, 3.8, QColor("#FFF4C9"))
            if item.quality > 0 and rect.width() >= 48:
                q_x = rect.left() + 6.0
                q_y = rect.top() + 6.0
                painter.setBrush(QColor("#C8A458"))
                painter.setPen(QPen(QColor("#1B1409"), 0.7))
                painter.drawEllipse(QPointF(q_x, q_y), 2.1, 2.1)

        # Layer 6: Centered obsidian metric plaque (with downward black shadow) or hover '+' medallion
        if item is not None:
            if has_metric:
                badge_txt = self._short_metric_text(slot_key, item)
                scrim = QRectF(rect.left() + 2.0, rect.bottom() - pill_h - 1.5, rect.width() - 4.0, pill_h)
                scrim_grad = QLinearGradient(scrim.topLeft(), scrim.bottomLeft())
                scrim_grad.setColorAt(0.0, QColor(14, 11, 8, 224))
                scrim_grad.setColorAt(1.0, QColor(7, 6, 5, 240))
                painter.setBrush(scrim_grad)
                painter.setPen(QPen(QColor(b_hex).darker(145), 0.7))
                painter.drawRoundedRect(scrim, 2.2, 2.2)

                font = painter.font()
                base_px = max(8, min(11, int(pill_h * 0.72)))
                if scrim.width() < 34:
                    base_px = min(base_px, 9)
                font.setPixelSize(base_px)
                font.setBold(True)
                painter.setFont(font)
                avail_w = max(10, int(scrim.width() - 2))
                display_txt = badge_txt
                if painter.fontMetrics().horizontalAdvance(display_txt) > avail_w and display_txt.startswith("Lv"):
                    display_txt = display_txt[2:]
                if painter.fontMetrics().horizontalAdvance(display_txt) > avail_w and base_px > 8:
                    font.setPixelSize(8)
                    painter.setFont(font)
                elided = painter.fontMetrics().elidedText(display_txt, Qt.TextElideMode.ElideRight, avail_w)
                painter.setPen(QColor(0, 0, 0, 215))
                painter.drawText(scrim.adjusted(0.0, 1.0, 0.0, 1.0), Qt.AlignmentFlag.AlignCenter, elided)
                painter.setPen(QColor(text_hex))
                painter.drawText(scrim, Qt.AlignmentFlag.AlignCenter, elided)
        elif is_hovered:
            mc = rect.center()
            rad = min(11.0, min(rect.width(), rect.height()) * 0.28)
            painter.setBrush(QColor(22, 18, 13, 215))
            painter.setPen(QPen(QColor("#C8A458"), 1.0))
            painter.drawEllipse(mc, rad, rad)
            painter.setPen(QPen(QColor("#F3D785"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p_len = rad * 0.48
            painter.drawLine(QPointF(mc.x() - p_len, mc.y()), QPointF(mc.x() + p_len, mc.y()))
            painter.drawLine(QPointF(mc.x(), mc.y() - p_len), QPointF(mc.x(), mc.y() + p_len))

        # Layer 7: Corner brass ticks & double-pass gold selection halo
        if is_selected:
            outer_glow = QPen(QColor(242, 201, 99, 72), 4.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(outer_glow)
            painter.drawRoundedRect(rect.adjusted(-1.0, -1.0, 1.0, 1.0), 4.5, 4.5)

            inner_glow = QPen(QColor(255, 224, 132, 145), 1.6)
            painter.setPen(inner_glow)
            painter.drawRoundedRect(rect.adjusted(-0.2, -0.2, 0.2, 0.2), 3.8, 3.8)

            self._draw_corner_brackets(painter, rect, QColor("#FCE39A"), 6.0, 1.6)
        elif item is not None:
            tick_col = QColor(glint_hex)
            tick_col.setAlpha(155 if is_hovered else 92)
            self._draw_corner_brackets(painter, rect, tick_col, 4.0, 1.0)

    def _draw_corner_brackets(
        self,
        painter: QPainter,
        rect: QRectF,
        color: QColor,
        length: float,
        width: float,
    ) -> None:
        painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        l, t_y, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
        ln = min(length, rect.width() * 0.25, rect.height() * 0.25)
        painter.drawLine(QPointF(l, t_y), QPointF(l + ln, t_y))
        painter.drawLine(QPointF(l, t_y), QPointF(l, t_y + ln))
        painter.drawLine(QPointF(r - ln, t_y), QPointF(r, t_y))
        painter.drawLine(QPointF(r, t_y), QPointF(r, t_y + ln))
        painter.drawLine(QPointF(l, b), QPointF(l + ln, b))
        painter.drawLine(QPointF(l, b - ln), QPointF(l, b))
        painter.drawLine(QPointF(r - ln, b), QPointF(r, b))
        painter.drawLine(QPointF(r, b - ln), QPointF(r, b))

    def _draw_star(self, painter: QPainter, cx: float, cy: float, r: float, color: QColor) -> None:
        pts: list[QPointF] = []
        for i in range(8):
            ang = i * math.pi / 4.0 - math.pi / 2.0
            rad = r if i % 2 == 0 else r * 0.36
            pts.append(QPointF(cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
        painter.setBrush(color)
        painter.setPen(QPen(QColor("#3E2D0F"), 0.7))
        painter.drawPolygon(QPolygonF(pts))

    def _effective_silhouette(self, spec: SlotSpec, item: ParsedItem | None) -> str:
        if item is None:
            return spec.silhouette

        cls_low = (item.item_class or "").lower()
        base_low = (item.base_type or "").lower()
        blob = f"{cls_low} {base_low}"

        if spec.kind in ("mainhand", "offhand"):
            # Offhand-exclusive items
            if "quiver" in blob or "okluk" in blob:
                return "quiver"
            if "focus" in blob or "foci" in blob or "odak" in blob:
                return "focus"
            if "tower shield" in blob or "kule kalkan" in blob:
                return "shield_tower"
            if "buckler" in blob or "küçük kalkan" in blob:
                return "shield_buckler"
            if any(k in blob for k in ("shield", "targe", "crest", "kalkan")):
                return "shield_kite"

            # Ranged & caster weapons
            if "crossbow" in blob or "arbalet" in blob:
                return "crossbow"
            if "bow" in blob or " yay" in f" {blob}":
                return "bow"
            if "quarterstaff" in blob or "warstaff" in blob or "staff" in blob or "staves" in blob or "asa" in blob:
                return "staff"
            if "wand" in blob or "değnek" in blob:
                return "wand"
            if "sceptre" in blob or "scepter" in blob:
                return "sceptre"
            if "talisman" in blob or "tılsım" in blob:
                return "talisman"
            if "trap" in blob or "tuzak" in blob:
                return "trap"

            # Melee weapons
            if "spear" in blob or "mızrak" in blob:
                return "spear"
            if "flail" in blob or "gürz zincir" in blob:
                return "flail"
            if "claw" in blob or "pençe" in blob:
                return "claw"
            if "dagger" in blob or "hançer" in blob:
                return "dagger"
            if "two hand axe" in blob or "greataxe" in blob:
                return "axe_2h"
            if "axe" in blob or "balta" in blob:
                return "axe_1h" if "one hand" in cls_low else ("axe_2h" if "two" in cls_low else "axe_1h")
            if "two hand mace" in blob or "maul" in blob or "greatmace" in blob or "great hammer" in blob:
                return "mace_2h"
            if "mace" in blob or "hammer" in blob or "topuz" in blob or "çekiç" in blob:
                return "mace_1h" if "one hand" in cls_low else ("mace_2h" if "two" in cls_low else "mace_1h")
            if "two hand sword" in blob or "greatsword" in blob or "claymore" in blob:
                return "sword_2h"
            if "sword" in blob or "blade" in blob or "rapier" in blob or "kılıç" in blob:
                return "sword_1h" if ("one hand" in cls_low or spec.kind == "offhand") else "sword_2h"
            return "sword_2h" if spec.kind == "mainhand" else "shield_kite"

        if spec.kind == "Kask":
            if any(k in blob for k in ("circlet", "crown", "tiara", "coronet", "taç")):
                return "helmet_circlet"
            if any(k in blob for k in ("hood", "cowl", "cap", "tricorn", "mask", "başlık")):
                return "helmet_hood"
            return "helmet"

        if spec.kind == "Zırh":
            if any(k in blob for k in ("robe", "vestment", "raiment", "garb", "regalia", "mantle", "tunic", "cübbe")):
                return "body_robe"
            return "body"

        return spec.silhouette

    def _paint_rune_sockets(
        self,
        painter: QPainter,
        rect: QRectF,
        item: ParsedItem,
        pill_h: float,
    ) -> None:
        count = min(3, max(0, item.rune_sockets))
        if count <= 0:
            return

        filled_runes = len(item.socket_icons) or sum(1 for m in item.mods if m.origin == ModOrigin.RUNE)
        r = max(4.2, min(6.6, rect.width() * 0.095))
        spacing = r * 2.55
        total_w = (count - 1) * spacing
        cx_start = rect.center().x() - total_w / 2.0
        # Anchored cleanly in the reserved band right above the metric pill
        cy = rect.bottom() - pill_h - r - 4.2 if pill_h > 0 else rect.bottom() - r - 5.5

        for idx in range(count):
            sx = cx_start + idx * spacing
            is_filled = idx < filled_runes

            # Octagonal carved bronze socket housing
            pts: list[tuple[float, float]] = []
            for k in range(8):
                ang = k * math.pi / 4.0 + math.pi / 8.0
                hr = r * 1.18
                pts.append((sx + math.cos(ang) * hr, cy + math.sin(ang) * hr))
            housing = _poly_path(pts)
            painter.setBrush(QColor("#1A1510"))
            painter.setPen(QPen(QColor("#9C7B3C" if is_filled else "#50463A"), 1.0))
            painter.drawPath(housing)

            # Recessed dark stone well
            painter.setBrush(QColor("#090807"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(sx, cy), r * 0.86, r * 0.86)

            if is_filled:
                drew_rune_pm = False
                if idx < len(item.socket_icons) and item.socket_icons[idx]:
                    raw = self._icon_fetcher.get_cached(item.socket_icons[idx])
                    if raw:
                        pm = QPixmap()
                        if pm.loadFromData(raw) and not pm.isNull():
                            painter.save()
                            clip = QPainterPath()
                            clip.addEllipse(QPointF(sx, cy), r * 0.88, r * 0.88)
                            painter.setClipPath(clip)
                            sz = int(max(6, r * 1.85))
                            scaled = pm.scaled(sz, sz, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                            painter.drawPixmap(QPointF(sx - scaled.width() / 2.0, cy - scaled.height() / 2.0), scaled)
                            painter.restore()
                            drew_rune_pm = True

                if not drew_rune_pm:
                    # Subtle arcane cyan/amber rune stone glow (never oversized)
                    is_soul = any(
                        "soul core" in (m.clean_text or m.raw_text).lower()
                        for m in item.mods
                        if m.origin == ModOrigin.RUNE
                    )
                    g_hi = QColor(255, 212, 128, 125) if is_soul else QColor(120, 224, 255, 115)
                    glow = QRadialGradient(QPointF(sx, cy), r * 1.55)
                    glow.setColorAt(0.0, g_hi)
                    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
                    painter.setBrush(glow)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawEllipse(QPointF(sx, cy), r * 1.55, r * 1.55)

                    stone_col = "#E8A63C" if is_soul else "#5CC6F2"
                    _draw_gem(painter, sx, cy, r * 0.62, r * 0.72, stone_col, diamond=True, equipped=True)
                    # Engraved rune vertical bar
                    painter.setPen(QPen(QColor(255, 252, 240, 200), 0.7))
                    painter.drawLine(QPointF(sx, cy - r * 0.34), QPointF(sx, cy + r * 0.34))

    def _paint_silhouette(
        self,
        painter: QPainter,
        rect: QRectF,
        kind: str,
        slot_key: str,
        item: ParsedItem | None,
        is_hovered: bool,
    ) -> None:
        equipped = item is not None
        rarity = (item.rarity if item else "Normal") or "Normal"
        _, _, _, tint_hex, glint_hex = RARITY_STYLES.get(rarity, RARITY_STYLES["Normal"])
        r_glint = QColor(glint_hex) if equipped else None
        r_tint = QColor(tint_hex) if equipped else None
        accent_hex = _item_effective_rarity_accent(item)

        cx = rect.center().x()
        cy = rect.center().y()
        w = rect.width()
        h = rect.height()
        s = min(w, h)
        pw = 1.05 if equipped else 0.85

        kw = {
            "equipped": equipped,
            "is_hovered": is_hovered,
            "rarity_glint": r_glint,
            "rarity_tint": r_tint,
            "pen_width": pw,
        }

        if kind in ("sword_2h", "sword_1h"):
            self._draw_sword(painter, cx, cy, w, h, two_hand=(kind == "sword_2h"), accent_hex=accent_hex, **kw)
        elif kind in ("axe_2h", "axe_1h"):
            self._draw_axe(painter, cx, cy, w, h, two_hand=(kind == "axe_2h"), **kw)
        elif kind in ("mace_2h", "mace_1h"):
            self._draw_mace(painter, cx, cy, w, h, two_hand=(kind == "mace_2h"), **kw)
        elif kind == "dagger":
            self._draw_dagger(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "claw":
            self._draw_claw(painter, cx, cy, w, h, **kw)
        elif kind == "spear":
            self._draw_spear(painter, cx, cy, w, h, **kw)
        elif kind == "flail":
            self._draw_flail(painter, cx, cy, w, h, **kw)
        elif kind == "bow":
            self._draw_bow(painter, cx, cy, w, h, **kw)
        elif kind == "crossbow":
            self._draw_crossbow(painter, cx, cy, w, h, **kw)
        elif kind == "staff":
            self._draw_staff(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "wand":
            self._draw_wand(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "sceptre":
            self._draw_sceptre(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "talisman":
            self._draw_talisman(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "trap":
            self._draw_trap(painter, cx, cy, w, h, **kw)
        elif kind in ("shield_kite", "shield_tower", "shield_buckler"):
            self._draw_shield(painter, cx, cy, w, h, style=kind, accent_hex=accent_hex, **kw)
        elif kind == "quiver":
            self._draw_quiver(painter, cx, cy, w, h, **kw)
        elif kind == "focus":
            self._draw_focus(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "helmet":
            self._draw_greathelm(painter, cx, cy, s, **kw)
        elif kind == "helmet_circlet":
            self._draw_circlet(painter, cx, cy, s, accent_hex=accent_hex, **kw)
        elif kind == "helmet_hood":
            self._draw_hood(painter, cx, cy, s, **kw)
        elif kind == "body":
            self._draw_cuirass(painter, cx, cy, w, h, **kw)
        elif kind == "body_robe":
            self._draw_robe(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "gloves":
            self._draw_gauntlets(painter, cx, cy, w, h, **kw)
        elif kind == "boots":
            self._draw_greaves(painter, cx, cy, w, h, **kw)
        elif kind == "belt":
            self._draw_belt(painter, cx, cy, w, h, accent_hex=accent_hex, **kw)
        elif kind == "amulet":
            self._draw_amulet(painter, cx, cy, s, accent_hex=accent_hex, **kw)
        elif kind == "ring":
            self._draw_ring(painter, cx, cy, s, accent_hex=accent_hex, **kw)
        elif kind == "charm":
            self._draw_charm(painter, cx, cy, s, variant=_charm_index_from_key(slot_key), accent_hex=accent_hex, **kw)
        elif kind in ("life_flask", "mana_flask"):
            self._draw_flask(painter, cx, cy, w, h, is_life=(kind == "life_flask"), equipped=equipped, is_hovered=is_hovered)

    # ── Weapon renderers ──────────────────────────────────────────────

    def _draw_sword(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        w: float,
        h: float,
        *,
        two_hand: bool,
        accent_hex: str,
        **kw,
    ) -> None:
        rad = math.radians(22.0)
        sc = min(h * 0.92, w * 2.1)
        bw = sc * (0.072 if two_hand else 0.062)
        blen = sc * (0.60 if two_hand else 0.50)
        glen = sc * (0.28 if two_hand else 0.22)
        guard_w = sc * (0.20 if two_hand else 0.16)

        # Blade (tapered diamond tip)
        blade = _rot_poly_path(
            cx,
            cy,
            [
                (0.0, -blen * 0.88),
                (bw, -blen * 0.62),
                (bw * 1.15, sc * 0.12),
                (-bw * 1.15, sc * 0.12),
                (-bw, -blen * 0.62),
            ],
            rad,
        )
        _paint_material_shape(painter, blade, "steel", **kw)

        # Fuller (dark recessed central groove)
        if kw["equipped"]:
            painter.setPen(QPen(QColor(24, 24, 28, 175), max(0.8, bw * 0.48)))
            painter.drawLine(_rot_pt(cx, cy, 0.0, -blen * 0.58, rad), _rot_pt(cx, cy, 0.0, sc * 0.08, rad))
            # Sharp bright right edge glint
            painter.setPen(QPen(QColor(255, 248, 224, 155), 0.75))
            painter.drawLine(_rot_pt(cx, cy, bw * 0.78, -blen * 0.58, rad), _rot_pt(cx, cy, bw * 0.92, sc * 0.09, rad))

        # Flared leather-wrapped grip
        grip = _rot_poly_path(
            cx,
            cy,
            [
                (-bw * 0.46, sc * 0.14),
                (bw * 0.46, sc * 0.14),
                (bw * 0.40, sc * 0.14 + glen),
                (-bw * 0.40, sc * 0.14 + glen),
            ],
            rad,
        )
        _paint_material_shape(painter, grip, "leather", draw_shadow=False, **kw)
        if kw["equipped"]:
            painter.setPen(QPen(QColor(20, 13, 8, 170), 0.8))
            for i in range(1, 4):
                yy = sc * 0.14 + glen * (i / 4.0)
                painter.drawLine(_rot_pt(cx, cy, -bw * 0.44, yy, rad), _rot_pt(cx, cy, bw * 0.44, yy, rad))

        # Flared hammered-brass crossguard
        guard = _rot_poly_path(
            cx,
            cy,
            [
                (-guard_w, sc * 0.09),
                (-guard_w * 0.55, sc * 0.12),
                (guard_w * 0.55, sc * 0.12),
                (guard_w, sc * 0.09),
                (guard_w * 0.88, sc * 0.16),
                (0.0, sc * 0.20),
                (-guard_w * 0.88, sc * 0.16),
            ],
            rad,
        )
        _paint_material_shape(painter, guard, "bronze", **kw)

        # Faceted pommel gem
        pm_pt = _rot_pt(cx, cy, 0.0, sc * 0.16 + glen, rad)
        pommel = QPainterPath()
        pommel.addEllipse(pm_pt, bw * 0.92, bw * 0.92)
        _paint_material_shape(painter, pommel, "gold", draw_shadow=False, **kw)
        _draw_gem(painter, pm_pt.x(), pm_pt.y(), bw * 0.45, bw * 0.45, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_axe(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, two_hand: bool, **kw) -> None:
        rad = math.radians(18.0)
        sc = min(h * 0.92, w * 2.1)
        shaft = _rot_poly_path(cx, cy, [(-sc * 0.032, -sc * 0.42), (sc * 0.032, -sc * 0.42), (sc * 0.028, sc * 0.45), (-sc * 0.028, sc * 0.45)], rad)
        _paint_material_shape(painter, shaft, "wood", **kw)
        if two_hand:
            # Double crescent greataxe head
            for side in (-1.0, 1.0):
                head = QPainterPath()
                head.moveTo(_rot_pt(cx, cy, side * sc * 0.03, -sc * 0.26, rad))
                head.quadTo(_rot_pt(cx, cy, side * sc * 0.22, -sc * 0.36, rad), _rot_pt(cx, cy, side * sc * 0.26, -sc * 0.42, rad))
                head.quadTo(_rot_pt(cx, cy, side * sc * 0.31, -sc * 0.22, rad), _rot_pt(cx, cy, side * sc * 0.22, -sc * 0.04, rad))
                head.quadTo(_rot_pt(cx, cy, side * sc * 0.14, -sc * 0.14, rad), _rot_pt(cx, cy, side * sc * 0.03, -sc * 0.14, rad))
                head.closeSubpath()
                _paint_material_shape(painter, head, "steel", **kw)
        else:
            head = QPainterPath()
            head.moveTo(_rot_pt(cx, cy, sc * 0.02, -sc * 0.30, rad))
            head.quadTo(_rot_pt(cx, cy, sc * 0.24, -sc * 0.40, rad), _rot_pt(cx, cy, sc * 0.29, -sc * 0.20, rad))
            head.quadTo(_rot_pt(cx, cy, sc * 0.22, -sc * 0.04, rad), _rot_pt(cx, cy, sc * 0.02, -sc * 0.14, rad))
            head.closeSubpath()
            _paint_material_shape(painter, head, "steel", **kw)
        collar = _rot_poly_path(cx, cy, [(-sc * 0.06, -sc * 0.30), (sc * 0.06, -sc * 0.30), (sc * 0.06, -sc * 0.12), (-sc * 0.06, -sc * 0.12)], rad)
        _paint_material_shape(painter, collar, "bronze", **kw)
        spike = _rot_poly_path(cx, cy, [(0.0, -sc * 0.50), (sc * 0.045, -sc * 0.32), (-sc * 0.045, -sc * 0.32)], rad)
        _paint_material_shape(painter, spike, "steel", draw_shadow=False, **kw)

    def _draw_mace(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, two_hand: bool, **kw) -> None:
        rad = math.radians(18.0)
        sc = min(h * 0.90, w * 2.0)
        shaft = _rot_poly_path(cx, cy, [(-sc * 0.032, -sc * 0.26), (sc * 0.032, -sc * 0.26), (sc * 0.028, sc * 0.44), (-sc * 0.028, sc * 0.44)], rad)
        _paint_material_shape(painter, shaft, "wood", **kw)
        if two_hand:
            # Heavy flanged maul head
            head = _rot_poly_path(
                cx,
                cy,
                [(-sc * 0.22, -sc * 0.38), (sc * 0.22, -sc * 0.38), (sc * 0.24, -sc * 0.20), (-sc * 0.24, -sc * 0.20)],
                rad,
            )
            _paint_material_shape(painter, head, "steel", **kw)
            band = _rot_poly_path(
                cx,
                cy,
                [(-sc * 0.07, -sc * 0.40), (sc * 0.07, -sc * 0.40), (sc * 0.07, -sc * 0.18), (-sc * 0.07, -sc * 0.18)],
                rad,
            )
            _paint_material_shape(painter, band, "bronze", draw_shadow=False, **kw)
        else:
            # Spiked morningstar/flanged mace head
            pts: list[tuple[float, float]] = []
            for i in range(12):
                ang = i * math.pi / 6.0
                rr = sc * (0.19 if i % 2 == 0 else 0.11)
                pts.append((math.cos(ang) * rr, -sc * 0.26 + math.sin(ang) * rr))
            _paint_material_shape(painter, _rot_poly_path(cx, cy, pts, rad), "steel", **kw)
            core = QPainterPath()
            core.addEllipse(_rot_pt(cx, cy, 0.0, -sc * 0.26, rad), sc * 0.075, sc * 0.075)
            _paint_material_shape(painter, core, "bronze", draw_shadow=False, **kw)

    def _draw_dagger(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        rad = math.radians(26.0)
        sc = min(h * 0.80, w * 1.9)
        blade = _rot_poly_path(cx, cy, [(0.0, -sc * 0.36), (sc * 0.075, -sc * 0.06), (sc * 0.05, sc * 0.10), (-sc * 0.05, sc * 0.10), (-sc * 0.075, -sc * 0.06)], rad)
        _paint_material_shape(painter, blade, "steel", **kw)
        guard = _rot_poly_path(cx, cy, [(-sc * 0.15, sc * 0.08), (sc * 0.15, sc * 0.08), (sc * 0.12, sc * 0.14), (-sc * 0.12, sc * 0.14)], rad)
        _paint_material_shape(painter, guard, "bronze", **kw)
        grip = _rot_poly_path(cx, cy, [(-sc * 0.032, sc * 0.14), (sc * 0.032, sc * 0.14), (sc * 0.028, sc * 0.34), (-sc * 0.028, sc * 0.34)], rad)
        _paint_material_shape(painter, grip, "leather", draw_shadow=False, **kw)
        pm = _rot_pt(cx, cy, 0.0, sc * 0.36, rad)
        _draw_gem(painter, pm.x(), pm.y(), sc * 0.04, sc * 0.04, accent_hex, equipped=kw["equipped"])

    def _draw_claw(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        sc = min(h * 0.78, w * 1.7)
        # Fist guard
        gaunt = QPainterPath()
        gaunt.addRoundedRect(QRectF(cx - sc * 0.18, cy + sc * 0.04, sc * 0.36, sc * 0.22), 3, 3)
        _paint_material_shape(painter, gaunt, "bronze", **kw)
        # Three curved blades
        for idx, ox in enumerate((-sc * 0.13, 0.0, sc * 0.13)):
            top_y = cy - sc * (0.30 if idx == 1 else 0.24)
            blade = QPainterPath()
            blade.moveTo(cx + ox - sc * 0.035, cy + sc * 0.06)
            blade.quadTo(cx + ox - sc * 0.05, cy - sc * 0.12, cx + ox + sc * 0.04, top_y)
            blade.quadTo(cx + ox + sc * 0.04, cy - sc * 0.08, cx + ox + sc * 0.035, cy + sc * 0.06)
            blade.closeSubpath()
            _paint_material_shape(painter, blade, "steel", **kw)

    def _draw_spear(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        rad = math.radians(22.0)
        sc = min(h * 0.96, w * 2.3)
        shaft = _rot_poly_path(cx, cy, [(-sc * 0.022, -sc * 0.22), (sc * 0.022, -sc * 0.22), (sc * 0.022, sc * 0.48), (-sc * 0.022, sc * 0.48)], rad)
        _paint_material_shape(painter, shaft, "wood", **kw)
        head = _rot_poly_path(cx, cy, [(0.0, -sc * 0.50), (sc * 0.075, -sc * 0.26), (0.0, -sc * 0.18), (-sc * 0.075, -sc * 0.26)], rad)
        _paint_material_shape(painter, head, "steel", **kw)
        collar = _rot_poly_path(cx, cy, [(-sc * 0.045, -sc * 0.23), (sc * 0.045, -sc * 0.23), (sc * 0.038, -sc * 0.16), (-sc * 0.038, -sc * 0.16)], rad)
        _paint_material_shape(painter, collar, "bronze", draw_shadow=False, **kw)

    def _draw_flail(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        sc = min(h * 0.90, w * 1.9)
        handle = _poly_path([(cx - sc * 0.18, cy + sc * 0.40), (cx - sc * 0.04, cy - sc * 0.08), (cx + sc * 0.02, cy - sc * 0.06), (cx - sc * 0.12, cy + sc * 0.42)])
        _paint_material_shape(painter, handle, "wood", **kw)
        # Interlocking brass/steel chain links curving to spiked ball
        link_col = QColor("#B4ADA4" if kw["equipped"] else "#4B443B")
        painter.setPen(QPen(link_col, 1.35))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for lx, ly, rx, ry in (
            (cx + sc * 0.01, cy - sc * 0.14, sc * 0.028, sc * 0.042),
            (cx + sc * 0.06, cy - sc * 0.22, sc * 0.040, sc * 0.026),
            (cx + sc * 0.13, cy - sc * 0.24, sc * 0.040, sc * 0.026),
            (cx + sc * 0.17, cy - sc * 0.19, sc * 0.028, sc * 0.040),
        ):
            painter.drawEllipse(QPointF(lx, ly), rx, ry)
        pts: list[tuple[float, float]] = []
        bx, by = cx + sc * 0.18, cy - sc * 0.10
        for i in range(12):
            ang = i * math.pi / 6.0
            rr = sc * (0.14 if i % 2 == 0 else 0.085)
            pts.append((bx + math.cos(ang) * rr, by + math.sin(ang) * rr))
        _paint_material_shape(painter, _poly_path(pts), "steel", **kw)

    def _draw_bow(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        bh = min(h * 0.92, w * 2.2)
        bw = min(w * 0.72, bh * 0.56)
        # Bowstring
        painter.setPen(QPen(QColor("#DFD5C0" if kw["equipped"] else "#4D463D"), 1.0))
        painter.drawLine(QPointF(cx - bw * 0.24, cy - bh * 0.44), QPointF(cx - bw * 0.24, cy + bh * 0.44))
        # Recurve limb
        limb = QPainterPath()
        limb.moveTo(cx - bw * 0.24, cy - bh * 0.44)
        limb.cubicTo(cx + bw * 0.48, cy - bh * 0.34, cx + bw * 0.48, cy - bh * 0.08, cx + bw * 0.26, cy)
        limb.cubicTo(cx + bw * 0.48, cy + bh * 0.08, cx + bw * 0.48, cy + bh * 0.34, cx - bw * 0.24, cy + bh * 0.44)
        limb.cubicTo(cx + bw * 0.30, cy + bh * 0.30, cx + bw * 0.30, cy + bh * 0.08, cx + bw * 0.12, cy)
        limb.cubicTo(cx + bw * 0.30, cy - bh * 0.08, cx + bw * 0.30, cy - bh * 0.30, cx - bw * 0.24, cy - bh * 0.44)
        limb.closeSubpath()
        _paint_material_shape(painter, limb, "wood", **kw)
        # Brass riser grip
        riser = QPainterPath()
        riser.addRoundedRect(QRectF(cx + bw * 0.12, cy - bh * 0.09, bw * 0.16, bh * 0.18), 2, 2)
        _paint_material_shape(painter, riser, "bronze", draw_shadow=False, **kw)

    def _draw_crossbow(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        sc = min(w * 0.90, h * 0.72)
        # Curved steel prod arms
        prod = QPainterPath()
        prod.moveTo(cx - sc * 0.44, cy - sc * 0.08)
        prod.quadTo(cx, cy - sc * 0.36, cx + sc * 0.44, cy - sc * 0.08)
        prod.lineTo(cx + sc * 0.40, cy - sc * 0.01)
        prod.quadTo(cx, cy - sc * 0.24, cx - sc * 0.40, cy - sc * 0.01)
        prod.closeSubpath()
        _paint_material_shape(painter, prod, "steel", **kw)
        # String
        painter.setPen(QPen(QColor("#DFD5C0" if kw["equipped"] else "#4D463D"), 0.9))
        painter.drawLine(QPointF(cx - sc * 0.42, cy - sc * 0.05), QPointF(cx, cy + sc * 0.16))
        painter.drawLine(QPointF(cx + sc * 0.42, cy - sc * 0.05), QPointF(cx, cy + sc * 0.16))
        # Wood stock
        stock = _poly_path([(cx - sc * 0.06, cy - sc * 0.38), (cx + sc * 0.06, cy - sc * 0.38), (cx + sc * 0.08, cy + sc * 0.46), (cx - sc * 0.08, cy + sc * 0.46)])
        _paint_material_shape(painter, stock, "wood", **kw)
        bolt_head = _poly_path([(cx, cy - sc * 0.48), (cx + sc * 0.06, cy - sc * 0.32), (cx - sc * 0.06, cy - sc * 0.32)])
        _paint_material_shape(painter, bolt_head, "bronze", draw_shadow=False, **kw)

    def _draw_staff(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        rad = math.radians(16.0)
        sc = min(h * 0.95, w * 2.2)
        shaft = _rot_poly_path(cx, cy, [(-sc * 0.025, -sc * 0.34), (sc * 0.025, -sc * 0.34), (sc * 0.022, sc * 0.48), (-sc * 0.022, sc * 0.48)], rad)
        _paint_material_shape(painter, shaft, "wood", **kw)
        # Twin bronze crescent horns framing arcane orb
        for side in (-1.0, 1.0):
            horn = QPainterPath()
            horn.moveTo(_rot_pt(cx, cy, side * sc * 0.02, -sc * 0.22, rad))
            horn.quadTo(_rot_pt(cx, cy, side * sc * 0.18, -sc * 0.30, rad), _rot_pt(cx, cy, side * sc * 0.11, -sc * 0.46, rad))
            horn.quadTo(_rot_pt(cx, cy, side * sc * 0.10, -sc * 0.32, rad), _rot_pt(cx, cy, side * sc * 0.015, -sc * 0.28, rad))
            horn.closeSubpath()
            _paint_material_shape(painter, horn, "bronze", **kw)
        collar = _rot_poly_path(cx, cy, [(-sc * 0.055, -sc * 0.24), (sc * 0.055, -sc * 0.24), (sc * 0.045, -sc * 0.18), (-sc * 0.045, -sc * 0.18)], rad)
        _paint_material_shape(painter, collar, "gold", draw_shadow=False, **{**kw, "pen_width": 0.7})
        orb = _rot_pt(cx, cy, 0.0, -sc * 0.36, rad)
        _draw_gem(painter, orb.x(), orb.y(), sc * 0.072, sc * 0.088, accent_hex, diamond=False, equipped=kw["equipped"])

    def _draw_wand(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        rad = math.radians(24.0)
        sc = min(h * 0.80, w * 1.9)
        shaft = _rot_poly_path(cx, cy, [(-sc * 0.018, -sc * 0.32), (sc * 0.018, -sc * 0.32), (sc * 0.030, sc * 0.36), (-sc * 0.030, sc * 0.36)], rad)
        _paint_material_shape(painter, shaft, "wood", **kw)
        tip = _rot_pt(cx, cy, 0.0, -sc * 0.36, rad)
        _draw_gem(painter, tip.x(), tip.y(), sc * 0.07, sc * 0.09, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_sceptre(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        rad = math.radians(20.0)
        sc = min(h * 0.86, w * 2.0)
        shaft = _rot_poly_path(cx, cy, [(-sc * 0.026, -sc * 0.16), (sc * 0.026, -sc * 0.16), (sc * 0.026, sc * 0.42), (-sc * 0.026, sc * 0.42)], rad)
        _paint_material_shape(painter, shaft, "bronze", **kw)
        crown = _rot_poly_path(cx, cy, [(-sc * 0.13, -sc * 0.16), (-sc * 0.15, -sc * 0.34), (0.0, -sc * 0.44), (sc * 0.15, -sc * 0.34), (sc * 0.13, -sc * 0.16)], rad)
        _paint_material_shape(painter, crown, "gold", **kw)
        gem_pt = _rot_pt(cx, cy, 0.0, -sc * 0.29, rad)
        _draw_gem(painter, gem_pt.x(), gem_pt.y(), sc * 0.068, sc * 0.082, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_talisman(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        sc = min(w * 0.84, h * 0.72)
        ring = QPainterPath()
        ring.addEllipse(QPointF(cx, cy), sc * 0.34, sc * 0.38)
        _paint_material_shape(painter, ring, "bronze", **kw)
        _draw_gem(painter, cx, cy, sc * 0.16, sc * 0.20, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_trap(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        sc = min(w * 0.84, h * 0.68)
        # Mechanical serrated jaws/prongs
        pts: list[tuple[float, float]] = []
        for i in range(12):
            ang = i * math.pi / 6.0
            rx = sc * (0.44 if i % 2 == 0 else 0.28)
            ry = sc * (0.31 if i % 2 == 0 else 0.19)
            pts.append((cx + math.cos(ang) * rx, cy + sc * 0.04 + math.sin(ang) * ry))
        _paint_material_shape(painter, _poly_path(pts), "steel", **kw)
        ring = QPainterPath()
        ring.addEllipse(QPointF(cx, cy + sc * 0.04), sc * 0.24, sc * 0.16)
        _paint_material_shape(painter, ring, "obsidian", draw_shadow=False, **{**kw, "pen_width": 0.75})
        core = QPainterPath()
        core.addEllipse(QPointF(cx, cy + sc * 0.03), sc * 0.12, sc * 0.08)
        _paint_material_shape(painter, core, "bronze", draw_shadow=False, **{**kw, "pen_width": 0.7})

    # ── Offhand renderers ─────────────────────────────────────────────

    def _draw_shield(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, style: str, accent_hex: str, **kw) -> None:
        sw = min(w * 0.86, h * 0.56)
        sh = min(h * 0.84, sw * 1.48)
        if style == "shield_tower":
            path = QPainterPath()
            path.moveTo(cx - sw * 0.44, cy - sh * 0.46)
            path.quadTo(cx, cy - sh * 0.52, cx + sw * 0.44, cy - sh * 0.46)
            path.lineTo(cx + sw * 0.40, cy + sh * 0.38)
            path.quadTo(cx, cy + sh * 0.52, cx - sw * 0.40, cy + sh * 0.38)
            path.closeSubpath()
        elif style == "shield_buckler":
            rr = min(sw, sh) * 0.44
            path = QPainterPath()
            path.addEllipse(QPointF(cx, cy), rr, rr)
        else:
            # PoE 2 Kite shield
            path = QPainterPath()
            path.moveTo(cx, cy - sh * 0.46)
            path.quadTo(cx + sw * 0.26, cy - sh * 0.42, cx + sw * 0.46, cy - sh * 0.28)
            path.quadTo(cx + sw * 0.44, cy + sh * 0.20, cx, cy + sh * 0.48)
            path.quadTo(cx - sw * 0.44, cy + sh * 0.20, cx - sw * 0.46, cy - sh * 0.28)
            path.quadTo(cx - sw * 0.26, cy - sh * 0.42, cx, cy - sh * 0.46)
            path.closeSubpath()

        _paint_material_shape(painter, path, "bronze" if kw["equipped"] else "stone", **kw)

        # Recessed inner steel field
        painter.save()
        inner_scale = 0.82
        inner_m = QPainterPath(path)
        t_x = cx - cx * inner_scale
        t_y = cy - cy * inner_scale
        painter.translate(t_x, t_y)
        painter.scale(inner_scale, inner_scale)
        _paint_material_shape(painter, inner_m, "steel", draw_shadow=False, **{**kw, "pen_width": 0.7})
        painter.restore()

        # Raised central boss & cross ridge
        if kw["equipped"]:
            painter.setPen(QPen(QColor("#C8A458"), 1.1))
            painter.drawLine(QPointF(cx, cy - sh * 0.34), QPointF(cx, cy + sh * 0.34))
            painter.drawLine(QPointF(cx - sw * 0.28, cy - sh * 0.08), QPointF(cx + sw * 0.28, cy - sh * 0.08))
            _draw_gem(painter, cx, cy - sh * 0.08, sw * 0.11, sw * 0.11, accent_hex, diamond=False, equipped=True)

    def _draw_quiver(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        sc = min(w * 0.90, h * 0.82)
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(12.0)
        # Arrow shafts & feathered fletchings
        if kw["equipped"]:
            for ox in (-sc * 0.14, 0.0, sc * 0.13):
                painter.setPen(QPen(QColor("#C8A26A"), 1.2))
                painter.drawLine(QPointF(ox * 0.8, -sc * 0.20), QPointF(ox * 1.05, -sc * 0.46))
                fletch = _poly_path([(ox * 1.05, -sc * 0.46), (ox * 1.05 - sc * 0.055, -sc * 0.36), (ox * 1.05 + sc * 0.055, -sc * 0.36)])
                painter.setBrush(QColor("#E0D2B8"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPath(fletch)
        body = _poly_path([(-sc * 0.22, -sc * 0.22), (sc * 0.22, -sc * 0.22), (sc * 0.14, sc * 0.42), (-sc * 0.14, sc * 0.42)])
        _paint_material_shape(painter, body, "leather", **kw)
        rim = _poly_path([(-sc * 0.25, -sc * 0.25), (sc * 0.25, -sc * 0.25), (sc * 0.23, -sc * 0.16), (-sc * 0.23, -sc * 0.16)])
        _paint_material_shape(painter, rim, "bronze", draw_shadow=False, **{**kw, "pen_width": 0.75})
        band = _poly_path([(-sc * 0.18, sc * 0.16), (sc * 0.18, sc * 0.16), (sc * 0.16, sc * 0.23), (-sc * 0.16, sc * 0.23)])
        _paint_material_shape(painter, band, "bronze", draw_shadow=False, **{**kw, "pen_width": 0.7})
        painter.restore()

    def _draw_focus(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        sc = min(w * 0.86, h * 0.72)
        cradle = _poly_path([(cx, cy - sc * 0.42), (cx + sc * 0.30, cy), (cx, cy + sc * 0.42), (cx - sc * 0.30, cy)])
        _paint_material_shape(painter, cradle, "bronze", **kw)
        _draw_gem(painter, cx, cy, sc * 0.18, sc * 0.26, accent_hex, diamond=True, equipped=kw["equipped"])

    # ── Armour renderers ──────────────────────────────────────────────

    def _draw_greathelm(self, painter: QPainter, cx: float, cy: float, s: float, **kw) -> None:
        # Domed PoE 2 Sentinel Greathelm with crest comb, T-visor, breather holes & gorget
        dome = QPainterPath()
        dome.moveTo(cx, cy - s * 0.42)
        dome.quadTo(cx + s * 0.36, cy - s * 0.36, cx + s * 0.34, cy + s * 0.08)
        dome.lineTo(cx + s * 0.26, cy + s * 0.34)
        dome.lineTo(cx + s * 0.12, cy + s * 0.42)
        dome.lineTo(cx - s * 0.12, cy + s * 0.42)
        dome.lineTo(cx - s * 0.26, cy + s * 0.34)
        dome.lineTo(cx - s * 0.34, cy + s * 0.08)
        dome.quadTo(cx - s * 0.36, cy - s * 0.36, cx, cy - s * 0.42)
        dome.closeSubpath()
        _paint_material_shape(painter, dome, "steel", **kw)

        # Central vertical crest comb
        comb = _poly_path([(cx - s * 0.04, cy - s * 0.46), (cx + s * 0.04, cy - s * 0.46), (cx + s * 0.055, cy - s * 0.04), (cx - s * 0.055, cy - s * 0.04)])
        _paint_material_shape(painter, comb, "bronze", draw_shadow=False, **kw)

        # Brow band + T-visor recess
        brow = _poly_path([(cx - s * 0.33, cy - s * 0.07), (cx + s * 0.33, cy - s * 0.07), (cx + s * 0.31, cy + s * 0.01), (cx - s * 0.31, cy + s * 0.01)])
        _paint_material_shape(painter, brow, "bronze", draw_shadow=False, **{**kw, "pen_width": 0.7})

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0A0806"))
        painter.drawRoundedRect(QRectF(cx - s * 0.22, cy - s * 0.01, s * 0.44, s * 0.065), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(cx - s * 0.032, cy + s * 0.01, s * 0.064, s * 0.26), 1.0, 1.0)

        # Cheek breather perforations
        for side in (-1.0, 1.0):
            for ry in (0.14, 0.23):
                for rx in (0.11, 0.19):
                    painter.drawEllipse(QPointF(cx + side * s * rx, cy + s * ry), max(1.0, s * 0.02), max(1.0, s * 0.02))

        _draw_rivet(painter, cx - s * 0.26, cy - s * 0.03, max(1.0, s * 0.022), kw["equipped"])
        _draw_rivet(painter, cx + s * 0.26, cy - s * 0.03, max(1.0, s * 0.022), kw["equipped"])

    def _draw_circlet(self, painter: QPainter, cx: float, cy: float, s: float, *, accent_hex: str, **kw) -> None:
        band = QPainterPath()
        band.moveTo(cx - s * 0.36, cy + s * 0.10)
        band.quadTo(cx, cy - s * 0.34, cx + s * 0.36, cy + s * 0.10)
        band.lineTo(cx + s * 0.28, cy + s * 0.22)
        band.quadTo(cx, cy - s * 0.12, cx - s * 0.28, cy + s * 0.22)
        band.closeSubpath()
        _paint_material_shape(painter, band, "gold", **kw)
        _draw_gem(painter, cx, cy - s * 0.10, s * 0.075, s * 0.11, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_hood(self, painter: QPainter, cx: float, cy: float, s: float, **kw) -> None:
        hood = QPainterPath()
        hood.moveTo(cx, cy - s * 0.45)
        hood.quadTo(cx + s * 0.34, cy - s * 0.28, cx + s * 0.36, cy + s * 0.18)
        hood.lineTo(cx + s * 0.44, cy + s * 0.38)
        hood.quadTo(cx, cy + s * 0.28, cx - s * 0.44, cy + s * 0.38)
        hood.lineTo(cx - s * 0.36, cy + s * 0.18)
        hood.quadTo(cx - s * 0.34, cy - s * 0.28, cx, cy - s * 0.45)
        hood.closeSubpath()
        _paint_material_shape(painter, hood, "cloth", **kw)
        face = QPainterPath()
        face.moveTo(cx, cy - s * 0.24)
        face.quadTo(cx + s * 0.22, cy - s * 0.06, cx + s * 0.16, cy + s * 0.24)
        face.quadTo(cx, cy + s * 0.18, cx - s * 0.16, cy + s * 0.24)
        face.quadTo(cx - s * 0.22, cy - s * 0.06, cx, cy - s * 0.24)
        face.closeSubpath()
        painter.setBrush(QColor("#090807"))
        painter.setPen(QPen(QColor("#8C6F36" if kw["equipped"] else "#2E2520"), 0.9))
        painter.drawPath(face)

    def _draw_cuirass(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        sw = min(w * 0.90, h * 0.78)
        sh = min(h * 0.92, sw * 1.48)

        # Lower waist tassets / faulds
        tassets = _poly_path(
            [
                (cx - sw * 0.31, cy + sh * 0.16),
                (cx + sw * 0.31, cy + sh * 0.16),
                (cx + sw * 0.37, cy + sh * 0.46),
                (cx + sw * 0.08, cy + sh * 0.42),
                (cx, cy + sh * 0.48),
                (cx - sw * 0.08, cy + sh * 0.42),
                (cx - sw * 0.37, cy + sh * 0.46),
            ]
        )
        _paint_material_shape(painter, tassets, "leather" if kw["equipped"] else "stone", **kw)

        # Main sculpted breastplate
        plate = QPainterPath()
        plate.moveTo(cx - sw * 0.22, cy - sh * 0.44)
        plate.lineTo(cx, cy - sh * 0.33)
        plate.lineTo(cx + sw * 0.22, cy - sh * 0.44)
        plate.lineTo(cx + sw * 0.36, cy - sh * 0.24)
        plate.lineTo(cx + sw * 0.28, cy + sh * 0.18)
        plate.lineTo(cx, cy + sh * 0.26)
        plate.lineTo(cx - sw * 0.28, cy + sh * 0.18)
        plate.lineTo(cx - sw * 0.36, cy - sh * 0.24)
        plate.closeSubpath()
        _paint_material_shape(painter, plate, "steel", **kw)

        # Layered pauldrons (shoulders)
        for side in (-1.0, 1.0):
            pauldron = QPainterPath()
            pauldron.moveTo(cx + side * sw * 0.20, cy - sh * 0.44)
            pauldron.quadTo(cx + side * sw * 0.48, cy - sh * 0.36, cx + side * sw * 0.48, cy - sh * 0.10)
            pauldron.lineTo(cx + side * sw * 0.30, cy - sh * 0.08)
            pauldron.quadTo(cx + side * sw * 0.28, cy - sh * 0.28, cx + side * sw * 0.20, cy - sh * 0.44)
            pauldron.closeSubpath()
            _paint_material_shape(painter, pauldron, "bronze" if kw["equipped"] else "stone", **kw)
            _draw_rivet(painter, cx + side * sw * 0.38, cy - sh * 0.20, max(1.0, sw * 0.025), kw["equipped"])

        # Center brass keel ridge & waist belt band
        if kw["equipped"]:
            painter.setPen(QPen(QColor("#C8A458"), 1.15))
            painter.drawLine(QPointF(cx, cy - sh * 0.31), QPointF(cx, cy + sh * 0.22))
        belt = _poly_path([(cx - sw * 0.30, cy + sh * 0.11), (cx + sw * 0.30, cy + sh * 0.11), (cx + sw * 0.31, cy + sh * 0.19), (cx - sw * 0.31, cy + sh * 0.19)])
        _paint_material_shape(painter, belt, "bronze", draw_shadow=False, **{**kw, "pen_width": 0.75})
        _draw_rivet(painter, cx, cy + sh * 0.15, max(1.1, sw * 0.03), kw["equipped"])

    def _draw_robe(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        sw = min(w * 0.90, h * 0.78)
        sh = min(h * 0.92, sw * 1.48)
        robe = QPainterPath()
        robe.moveTo(cx - sw * 0.20, cy - sh * 0.44)
        robe.lineTo(cx, cy - sh * 0.34)
        robe.lineTo(cx + sw * 0.20, cy - sh * 0.44)
        robe.lineTo(cx + sw * 0.42, cy - sh * 0.20)
        robe.lineTo(cx + sw * 0.32, cy - sh * 0.02)
        robe.lineTo(cx + sw * 0.40, cy + sh * 0.46)
        robe.lineTo(cx - sw * 0.40, cy + sh * 0.46)
        robe.lineTo(cx - sw * 0.32, cy - sh * 0.02)
        robe.lineTo(cx - sw * 0.42, cy - sh * 0.20)
        robe.closeSubpath()
        _paint_material_shape(painter, robe, "cloth", **kw)
        stole = _poly_path([(cx - sw * 0.08, cy - sh * 0.34), (cx + sw * 0.08, cy - sh * 0.34), (cx + sw * 0.06, cy + sh * 0.45), (cx - sw * 0.06, cy + sh * 0.45)])
        _paint_material_shape(painter, stole, "bronze", draw_shadow=False, **{**kw, "pen_width": 0.7})
        _draw_gem(painter, cx, cy - sh * 0.14, sw * 0.07, sw * 0.09, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_gauntlets(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        s = min(w, h)
        for side in (-1.0, 1.0):
            gx = cx + side * s * 0.25
            # Flared wrist cuff
            cuff = _poly_path(
                [
                    (gx - s * 0.16, cy - s * 0.34),
                    (gx + s * 0.16, cy - s * 0.34),
                    (gx + s * 0.12, cy - s * 0.04),
                    (gx - s * 0.12, cy - s * 0.04),
                ]
            )
            _paint_material_shape(painter, cuff, "bronze" if kw["equipped"] else "stone", **kw)
            # Palm plate + articulated fingers
            palm = _poly_path(
                [
                    (gx - s * 0.13, cy - s * 0.05),
                    (gx + s * 0.13, cy - s * 0.05),
                    (gx + s * 0.15, cy + s * 0.22),
                    (gx - s * 0.15, cy + s * 0.22),
                ]
            )
            _paint_material_shape(painter, palm, "steel", **kw)
            for fidx in range(4):
                fx = gx - s * 0.12 + fidx * s * 0.072
                finger = QPainterPath()
                finger.addRoundedRect(QRectF(fx, cy + s * 0.18, s * 0.058, s * (0.20 if fidx in (1, 2) else 0.16)), 1.5, 1.5)
                _paint_material_shape(painter, finger, "steel", draw_shadow=False, **{**kw, "pen_width": 0.75})
            # Angled thumb
            thumb = _poly_path(
                [
                    (gx - side * s * 0.12, cy + s * 0.02),
                    (gx - side * s * 0.21, cy + s * 0.12),
                    (gx - side * s * 0.17, cy + s * 0.20),
                    (gx - side * s * 0.10, cy + s * 0.12),
                ]
            )
            _paint_material_shape(painter, thumb, "steel", draw_shadow=False, **{**kw, "pen_width": 0.75})
            _draw_rivet(painter, gx, cy - s * 0.18, max(0.9, s * 0.025), kw["equipped"])

    def _draw_greaves(self, painter: QPainter, cx: float, cy: float, w: float, h: float, **kw) -> None:
        s = min(w, h)
        for side in (-1.0, 1.0):
            bx = cx + side * s * 0.20
            # Mirror every X offset by `side` so left and right sabatons point cleanly outward
            boot = QPainterPath()
            boot.moveTo(bx - side * s * 0.12, cy - s * 0.34)
            boot.lineTo(bx + side * s * 0.12, cy - s * 0.34)
            boot.lineTo(bx + side * s * 0.10, cy + s * 0.13)
            boot.quadTo(bx + side * s * 0.27, cy + s * 0.23, bx + side * s * 0.25, cy + s * 0.37)
            boot.lineTo(bx - side * s * 0.12, cy + s * 0.37)
            boot.lineTo(bx - side * s * 0.12, cy + s * 0.13)
            boot.closeSubpath()
            _paint_material_shape(painter, boot, "steel", **kw)
            # Knee poleyn cuff
            poleyn = QPainterPath()
            poleyn.addRoundedRect(QRectF(bx - s * 0.14, cy - s * 0.40, s * 0.28, s * 0.12), 2.5, 2.5)
            _paint_material_shape(painter, poleyn, "bronze" if kw["equipped"] else "stone", draw_shadow=False, **{**kw, "pen_width": 0.8})
            # Ankle buckle ridge & grounded sole rim
            if kw["equipped"]:
                painter.setPen(QPen(QColor("#C8A458"), 0.9))
                painter.drawLine(QPointF(bx - side * s * 0.11, cy + s * 0.13), QPointF(bx + side * s * 0.10, cy + s * 0.13))
            painter.setPen(QPen(QColor("#1A130C"), 1.6))
            painter.drawLine(QPointF(bx - side * s * 0.12, cy + s * 0.38), QPointF(bx + side * s * 0.25, cy + s * 0.38))

    def _draw_belt(self, painter: QPainter, cx: float, cy: float, w: float, h: float, *, accent_hex: str, **kw) -> None:
        bw = w * 0.92
        bh = min(h * 0.62, 22.0)
        strap = QPainterPath()
        strap.moveTo(cx - bw * 0.48, cy - bh * 0.40)
        strap.quadTo(cx, cy - bh * 0.22, cx + bw * 0.48, cy - bh * 0.40)
        strap.lineTo(cx + bw * 0.48, cy + bh * 0.32)
        strap.quadTo(cx, cy + bh * 0.50, cx - bw * 0.48, cy + bh * 0.32)
        strap.closeSubpath()
        _paint_material_shape(painter, strap, "leather", **kw)
        if kw["equipped"]:
            painter.setPen(QPen(QColor(212, 178, 112, 95), 0.7, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx - bw * 0.44, cy - bh * 0.18), QPointF(cx - bw * 0.18, cy - bh * 0.08))
            painter.drawLine(QPointF(cx + bw * 0.18, cy - bh * 0.08), QPointF(cx + bw * 0.44, cy - bh * 0.18))
            _draw_rivet(painter, cx - bw * 0.36, cy, 1.3, True)
            _draw_rivet(painter, cx + bw * 0.36, cy, 1.3, True)
        # Sculpted brass buckle
        bk = QRectF(cx - bh * 0.64, cy - bh * 0.58, bh * 1.28, bh * 1.18)
        _paint_material_shape(painter, _chamfer_rect_path(bk, 3.0), "gold", **kw)
        _draw_gem(painter, cx, cy, bh * 0.30, bh * 0.34, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_amulet(self, painter: QPainter, cx: float, cy: float, s: float, *, accent_hex: str, **kw) -> None:
        # Continuous V-draped brass chain connecting cleanly to bail ring
        chain_col = QColor("#C8A458" if kw["equipped"] else "#4B4339")
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(chain_col, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        chain = QPainterPath()
        chain.moveTo(cx - s * 0.27, cy - s * 0.38)
        chain.quadTo(cx - s * 0.24, cy - s * 0.08, cx, cy - s * 0.16)
        chain.moveTo(cx + s * 0.27, cy - s * 0.38)
        chain.quadTo(cx + s * 0.24, cy - s * 0.08, cx, cy - s * 0.16)
        painter.drawPath(chain)
        # Small top link loop
        painter.drawEllipse(QPointF(cx, cy - s * 0.19), s * 0.06, s * 0.06)
        # Teardrop gold bezel + faceted gem
        bail = QPainterPath()
        bail.addEllipse(QPointF(cx, cy + s * 0.11), s * 0.23, s * 0.28)
        _paint_material_shape(painter, bail, "gold", **kw)
        _draw_gem(painter, cx, cy + s * 0.12, s * 0.13, s * 0.18, accent_hex, diamond=True, equipped=kw["equipped"])

    def _draw_ring(self, painter: QPainter, cx: float, cy: float, s: float, *, accent_hex: str, **kw) -> None:
        rr = s * 0.33
        outer = QPainterPath()
        outer.addEllipse(QPointF(cx, cy + s * 0.06), rr, rr * 0.92)
        hole = QPainterPath()
        hole.addEllipse(QPointF(cx, cy + s * 0.06), rr * 0.56, rr * 0.50)
        band = outer.subtracted(hole)
        _paint_material_shape(painter, band, "gold", **kw)
        # Top bezel setting + gem + 4-pt glint
        _draw_gem(painter, cx, cy - rr * 0.72, rr * 0.34, rr * 0.32, accent_hex, diamond=True, equipped=kw["equipped"])
        if kw["equipped"]:
            self._draw_star(painter, cx - rr * 0.28, cy - rr * 0.92, rr * 0.24, QColor("#FFF6D8"))

    def _draw_charm(self, painter: QPainter, cx: float, cy: float, s: float, *, variant: int, accent_hex: str, **kw) -> None:
        r = min(s * 0.36, 16.0)
        # Suspension ring
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#C8A458" if kw["equipped"] else "#4B4339"), 1.2))
        painter.drawEllipse(QPointF(cx, cy - r * 1.18), r * 0.30, r * 0.30)

        # Hexagonal bronze medallion
        pts: list[tuple[float, float]] = []
        for k in range(6):
            ang = k * math.pi / 3.0 - math.pi / 2.0
            pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r * 1.12))
        _paint_material_shape(painter, _poly_path(pts), "bronze", **kw)

        # Inner engraved rune glyph (varied by charm slot 1/2/3)
        g_col = QColor(accent_hex) if kw["equipped"] else QColor("#3A332B")
        painter.setPen(QPen(g_col, 1.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if variant == 1:
            painter.drawLine(QPointF(cx, cy - r * 0.56), QPointF(cx, cy + r * 0.56))
            painter.drawLine(QPointF(cx - r * 0.38, cy), QPointF(cx + r * 0.38, cy))
        elif variant == 2:
            tri = QPolygonF([QPointF(cx, cy - r * 0.52), QPointF(cx + r * 0.44, cy + r * 0.38), QPointF(cx - r * 0.44, cy + r * 0.38)])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(tri)
        else:
            painter.drawEllipse(QPointF(cx, cy), r * 0.36, r * 0.36)
            painter.drawLine(QPointF(cx, cy - r * 0.58), QPointF(cx, cy + r * 0.58))

    def _draw_flask(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        w: float,
        h: float,
        *,
        is_life: bool,
        equipped: bool,
        is_hovered: bool,
    ) -> None:
        fw = min(w * 0.80, h * 0.50)
        fh = min(h * 0.90, fw * 2.25)

        # Cork stopper
        cork = QPainterPath()
        cork.addRoundedRect(QRectF(cx - fw * 0.16, cy - fh * 0.48, fw * 0.32, fh * 0.10), 1.5, 1.5)
        _paint_material_shape(painter, cork, "wood", equipped=equipped, is_hovered=is_hovered, draw_shadow=False, pen_width=0.7)

        # Contoured glass body
        glass = QPainterPath()
        glass.moveTo(cx - fw * 0.17, cy - fh * 0.38)
        glass.lineTo(cx + fw * 0.17, cy - fh * 0.38)
        glass.lineTo(cx + fw * 0.17, cy - fh * 0.22)
        glass.cubicTo(cx + fw * 0.46, cy - fh * 0.16, cx + fw * 0.46, cy + fh * 0.16, cx + fw * 0.40, cy + fh * 0.42)
        glass.quadTo(cx, cy + fh * 0.49, cx - fw * 0.40, cy + fh * 0.42)
        glass.cubicTo(cx - fw * 0.46, cy + fh * 0.16, cx - fw * 0.46, cy - fh * 0.16, cx - fw * 0.17, cy - fh * 0.22)
        glass.closeSubpath()

        # Glass shell shadow + dark translucent interior
        painter.save()
        painter.translate(1.2, 1.8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 110))
        painter.drawPath(glass)
        painter.restore()

        shell_grad = QLinearGradient(cx - fw * 0.4, cy, cx + fw * 0.4, cy)
        shell_grad.setColorAt(0.0, QColor(42, 40, 38, 130))
        shell_grad.setColorAt(0.5, QColor(18, 16, 15, 160))
        shell_grad.setColorAt(1.0, QColor(36, 34, 32, 130))
        painter.setBrush(shell_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(glass)

        # Clipped multi-stop glowing potion liquid + meniscus + bubbles
        painter.save()
        painter.setClipPath(glass, Qt.ClipOperation.IntersectClip)
        fill_frac = 0.72 if equipped else 0.38
        top_liq_y = (cy + fh * 0.46) - fh * 0.68 * fill_frac
        liq_grad = QLinearGradient(cx, top_liq_y, cx, cy + fh * 0.48)
        if is_life:
            a_top = 225 if equipped else 85
            a_bot = 240 if equipped else 95
            liq_grad.setColorAt(0.0, QColor(245, 86, 86, a_top))
            liq_grad.setColorAt(0.42, QColor(182, 24, 34, a_bot))
            liq_grad.setColorAt(1.0, QColor(88, 10, 16, a_bot))
            meniscus_col = QColor(255, 152, 146, 200 if equipped else 80)
        else:
            a_top = 225 if equipped else 85
            a_bot = 240 if equipped else 95
            liq_grad.setColorAt(0.0, QColor(98, 178, 255, a_top))
            liq_grad.setColorAt(0.42, QColor(28, 96, 212, a_bot))
            liq_grad.setColorAt(1.0, QColor(14, 36, 102, a_bot))
            meniscus_col = QColor(178, 224, 255, 200 if equipped else 80)

        painter.setBrush(liq_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(cx - fw * 0.5, top_liq_y, fw, fh * 0.65))
        painter.setBrush(meniscus_col)
        painter.drawEllipse(QPointF(cx, top_liq_y), fw * 0.42, max(2.2, fh * 0.032))

        if equipped:
            painter.setBrush(QColor(255, 255, 255, 120))
            painter.drawEllipse(QPointF(cx - fw * 0.14, top_liq_y + fh * 0.14), 1.7, 1.7)
            painter.drawEllipse(QPointF(cx + fw * 0.16, top_liq_y + fh * 0.28), 1.2, 1.2)
            painter.drawEllipse(QPointF(cx - fw * 0.04, top_liq_y + fh * 0.36), 1.0, 1.0)
        painter.restore()

        # Vertical glass specular highlight ribbon
        spec = QPainterPath()
        spec.moveTo(cx - fw * 0.26, cy - fh * 0.12)
        spec.quadTo(cx - fw * 0.30, cy + fh * 0.12, cx - fw * 0.24, cy + fh * 0.34)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 250, 240, 130 if equipped else 55), max(1.1, fw * 0.06), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(spec)

        # Crisp brass-rimmed glass contour & neck collar
        contour_col = QColor("#D6BC8C" if equipped else ("#766855" if is_hovered else "#4D443A"))
        painter.setPen(QPen(contour_col, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(glass)

        collar = QPainterPath()
        collar.addRoundedRect(QRectF(cx - fw * 0.21, cy - fh * 0.31, fw * 0.42, fh * 0.065), 1.5, 1.5)
        _paint_material_shape(painter, collar, "bronze", equipped=equipped, is_hovered=is_hovered, draw_shadow=False, pen_width=0.7)

    def _short_metric_text(self, _slot_key: str, item: ParsedItem) -> str:
        m = extract_item_metrics(item)
        if m["dps"] > 0:
            return f"{int(round(m['dps']))} DPS"
        if m["total_def"] > 0:
            return f"{int(round(m['total_def']))} Def"
        if m["life"] > 0:
            return f"+{int(round(m['life']))}"
        if item.item_level and item.item_level > 0:
            return f"Lv{item.item_level}"
        return item.rarity

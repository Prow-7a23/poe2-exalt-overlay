"""PoE 2 oyun içi envanter paperdoll tasarımından esinlenen ekipman seçim widget'ı."""

from __future__ import annotations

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
from ..models import ModOrigin, ParsedItem
from ..upgrade_finder import extract_item_metrics
from .item_preview_popup import _get_icon_fetcher

RARITY_COLORS: dict[str, tuple[str, str, str]] = {
    # (border_hex, aura_hex, text_hex)
    "Unique": ("#AF6025", "#C46B24", "#D8843B"),
    "Rare": ("#D4B254", "#C99F3B", "#F3D37A"),
    "Magic": ("#5B76E3", "#4F6BD9", "#8FA8FF"),
    "Normal": ("#8E96A4", "#7C8492", "#C8CFD9"),
}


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
    SlotSpec("mainhand", "sword", 0.15, 0.56, 2.15, 4.30),
    SlotSpec("Kask", "helmet", 3.85, 0.14, 2.10, 2.10),
    SlotSpec("Zırh", "body", 3.75, 2.46, 2.30, 3.35),
    SlotSpec("Kolye", "amulet", 6.30, 2.10, 1.05, 1.12),
    SlotSpec("offhand", "shield", 7.50, 0.56, 2.15, 4.30),
    SlotSpec("Yüzük 1", "ring", 2.45, 3.55, 1.05, 1.12),
    SlotSpec("Yüzük 2", "ring", 6.30, 3.55, 1.05, 1.12),
    SlotSpec("Eldiven", "gloves", 1.65, 5.15, 1.85, 1.92),
    SlotSpec("Kemer", "belt", 3.75, 6.08, 2.30, 1.00),
    SlotSpec("Çizme", "boots", 6.30, 5.15, 1.85, 1.92),
    SlotSpec("Can Şişesi", "life_flask", 1.95, 7.50, 1.32, 2.85),
    SlotSpec("Tılsım 1", "charm", 3.50, 8.15, 0.86, 1.55),
    SlotSpec("Tılsım 2", "charm", 4.47, 8.15, 0.86, 1.55),
    SlotSpec("Tılsım 3", "charm", 5.44, 8.15, 0.86, 1.55),
    SlotSpec("Mana Şişesi", "mana_flask", 6.53, 7.50, 1.32, 2.85),
)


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
        self._selected_slot: str = "Silah (Ana El)"
        self._hovered_slot: str | None = None
        self._hovered_set_tab: tuple[str, int] | None = None
        self._weapon_set: int = 1  # 1 or 2

        self._icon_fetcher = _get_icon_fetcher()
        self._icon_fetcher.icon_ready.connect(self._on_icon_ready)

        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(130)
        self._hover_timer.timeout.connect(self._emit_hover_preview)
        self._pending_hover_slot: str | None = None

    def sizeHint(self) -> QSize:
        return QSize(296, 286)

    def minimumSizeHint(self) -> QSize:
        return QSize(236, 228)

    def weapon_set(self) -> int:
        return self._weapon_set

    def set_weapon_set(self, set_num: int) -> None:
        target = 2 if set_num == 2 else 1
        if target == self._weapon_set:
            return
        self._weapon_set = target
        if self._selected_slot in ("Silah (Ana El)", "Silah II (Ana El)"):
            self._selected_slot = "Silah (Ana El)" if target == 1 else "Silah II (Ana El)"
        elif self._selected_slot in ("İkinci El", "İkinci El II"):
            self._selected_slot = "İkinci El" if target == 1 else "İkinci El II"
        self.weapon_set_changed.emit(target)
        self.update()

    def selected_slot(self) -> str:
        return self._selected_slot

    def set_selected_slot(self, slot_key: str) -> None:
        if slot_key in ("Silah II (Ana El)", "İkinci El II"):
            self._weapon_set = 2
        elif slot_key in ("Silah (Ana El)", "İkinci El"):
            self._weapon_set = 1
        self._selected_slot = slot_key
        self.update()

    def set_equipped_items(self, items: dict[str, ParsedItem]) -> None:
        self._items = dict(items)
        for item in self._items.values():
            if item.icon_url:
                self._icon_fetcher.fetch_async(item.icon_url)
        self.update()

    def retranslate(self) -> None:
        self.update()

    def _resolve_slot_key(self, spec: SlotSpec) -> str:
        if spec.kind == "mainhand":
            return "Silah (Ana El)" if self._weapon_set == 1 else "Silah II (Ana El)"
        if spec.kind == "offhand":
            return "İkinci El" if self._weapon_set == 1 else "İkinci El II"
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
        tab_y = box.y() + 0.08 * unit_y
        rects: list[tuple[str, int, QRectF]] = []
        # Sol silah (Mainhand) ve sağ silah (Offhand) üzerindeki I / II sekmeleri
        for side, gx in (("left", 0.15), ("right", 7.50)):
            total_w = 2.15 * unit_x
            single_w = (total_w - 4.0) / 2.0
            sx = box.x() + gx * unit_x
            rects.append((side, 1, QRectF(sx, tab_y, single_w, tab_h)))
            rects.append((side, 2, QRectF(sx + single_w + 4.0, tab_y, single_w, tab_h)))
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
                if self._selected_slot in ("Silah (Ana El)", "Silah II (Ana El)", "İkinci El", "İkinci El II"):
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

            # Silah Seti I / II sekmeleri
            for side, set_num, rect in self._weapon_tab_rects(box):
                is_active = self._weapon_set == set_num
                is_hover = self._hovered_set_tab == (side, set_num)
                self._paint_weapon_set_tab(painter, rect, set_num, is_active, is_hover)

            # Ekipman yuvaları
            for spec in PAPERDOLL_SLOTS:
                slot_key = self._resolve_slot_key(spec)
                rect = self._slot_rect_f(spec, box)
                item = self._items.get(slot_key)
                is_selected = slot_key == self._selected_slot
                is_hovered = slot_key == self._hovered_slot
                self._paint_slot(painter, spec, slot_key, rect, item, is_selected, is_hovered)
        finally:
            painter.end()

    def _paint_backdrop(self, painter: QPainter, box: QRectF) -> None:
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = QRadialGradient(box.center(), max(box.width(), box.height()) * 0.72)
        bg.setColorAt(0.0, QColor("#121723"))
        bg.setColorAt(0.65, QColor("#0B0E15"))
        bg.setColorAt(1.0, QColor("#07090E"))
        painter.setBrush(bg)
        painter.setPen(QPen(QColor("#202738"), 1))
        painter.drawRoundedRect(outer, 6, 6)

        # İnce Gotik kaide kemeri + üst altın çift şerit süslemesi
        painter.setPen(QPen(QColor(215, 190, 122, 46), 1.0))
        painter.drawLine(QPointF(outer.left() + 18, outer.top() + 4), QPointF(outer.right() - 18, outer.top() + 4))
        painter.setPen(QPen(QColor(215, 190, 122, 22), 1.0))
        painter.drawLine(QPointF(outer.left() + 28, outer.top() + 7), QPointF(outer.right() - 28, outer.top() + 7))

        arch_pen = QPen(QColor(186, 152, 84, 26), 1.0)
        painter.setPen(arch_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cx = box.center().x()
        arch_r = QRectF(cx - box.width() * 0.34, box.y() + box.height() * 0.04, box.width() * 0.68, box.height() * 0.66)
        painter.drawArc(arch_r, 0 * 16, 180 * 16)

        # Kaide alt çizgisi
        base_y = box.y() + box.height() * 0.96
        painter.setPen(QPen(QColor(168, 138, 76, 38), 1.0))
        painter.drawLine(QPointF(box.x() + box.width() * 0.14, base_y), QPointF(box.right() - box.width() * 0.14, base_y))

    def _paint_weapon_set_tab(
        self,
        painter: QPainter,
        rect: QRectF,
        set_num: int,
        is_active: bool,
        is_hovered: bool,
    ) -> None:
        if is_active:
            bg = QColor("#2D2312")
            border = QColor("#D7BE7A")
            fg = QColor("#F5E4B2")
        elif is_hovered:
            bg = QColor("#1A2130")
            border = QColor("#677796")
            fg = QColor("#CBD4E6")
        else:
            bg = QColor("#10141F")
            border = QColor("#283144")
            fg = QColor("#7E879A")

        painter.setBrush(bg)
        painter.setPen(QPen(border, 1.0))
        painter.drawRoundedRect(rect, 3, 3)

        font = painter.font()
        font.setPointSize(max(7, min(9, int(rect.height() * 0.56))))
        font.setBold(is_active)
        painter.setFont(font)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "I" if set_num == 1 else "II")

    def _paint_slot(
        self,
        painter: QPainter,
        spec: SlotSpec,
        slot_key: str,
        rect: QRectF,
        item: ParsedItem | None,
        is_selected: bool,
        is_hovered: bool,
    ) -> None:
        rarity = (item.rarity if item else "Normal") or "Normal"
        b_hex, a_hex, _ = RARITY_COLORS.get(rarity, RARITY_COLORS["Normal"])

        # Katman 1: Çukur zemin
        cavity = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if item is not None:
            cavity.setColorAt(0.0, QColor("#101521"))
            cavity.setColorAt(1.0, QColor("#090C12"))
        else:
            cavity.setColorAt(0.0, QColor("#090C13"))
            cavity.setColorAt(1.0, QColor("#06080D"))

        painter.setBrush(cavity)
        if is_selected:
            border_color = QColor("#F2C963")
            border_w = 1.8
        elif item is not None:
            border_color = QColor(b_hex)
            border_w = 1.3 if is_hovered else 1.05
        elif is_hovered:
            border_color = QColor("#67779B")
            border_w = 1.1
        else:
            border_color = QColor("#242C3D")
            border_w = 1.0

        painter.setPen(QPen(border_color, border_w))
        painter.drawRoundedRect(rect, 4, 4)

        # Katman 2: Nadirlik radyal aurası (giyili eşyada veya üzerine gelince)
        if item is not None:
            aura_c = QColor(a_hex)
            aura_c.setAlpha(72 if is_hovered or is_selected else 44)
            aura = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.56)
            aura.setColorAt(0.0, aura_c)
            aura.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(aura)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect.adjusted(1.5, 1.5, -1.5, -1.5), 3, 3)
        else:
            # Boş slot iç kesikli çizgi
            inner_pen = QPen(QColor("#1E2535"), 0.9, Qt.PenStyle.DotLine)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(inner_pen)
            painter.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 2, 2)

        # Katman 3: Sanat görseli (PoECDN ikonu veya özel PoE2 vektör silüeti)
        art_rect = rect.adjusted(4, 4, -4, -14 if (item and rect.height() >= 42) else -4)
        drew_pixmap = False
        if item is not None and item.icon_url:
            raw = self._icon_fetcher.get_cached(item.icon_url)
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
                    painter.drawPixmap(QPointF(dx, dy), scaled)
                    drew_pixmap = True

        if not drew_pixmap:
            sil_kind = self._effective_silhouette(spec, item)
            self._paint_silhouette(painter, art_rect, sil_kind, item, is_hovered)

        # Katman 4: Parlayan Rün Soketleri
        if item is not None and item.rune_sockets > 0:
            self._paint_rune_sockets(painter, rect, item)

        # Corrupted elmas rozeti
        if item is not None and item.corrupted:
            c_pts = QPolygonF(
                [
                    QPointF(rect.right() - 7, rect.top() + 3),
                    QPointF(rect.right() - 4, rect.top() + 6),
                    QPointF(rect.right() - 7, rect.top() + 9),
                    QPointF(rect.right() - 10, rect.top() + 6),
                ]
            )
            painter.setBrush(QColor("#D94444"))
            painter.setPen(QPen(QColor("#400D0D"), 0.8))
            painter.drawPolygon(c_pts)

        # Katman 5: Alt metrik şeridi (giyili eşya) veya ince hover '+' (boş yuva)
        if item is not None:
            badge_txt = self._short_metric_text(slot_key, item)
            if badge_txt and rect.height() >= 38:
                scrim_h = min(14.0, rect.height() * 0.28)
                scrim = QRectF(rect.left() + 1.5, rect.bottom() - scrim_h - 1.0, rect.width() - 3.0, scrim_h)
                painter.setBrush(QColor(7, 9, 14, 212))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawRoundedRect(scrim, 2.5, 2.5)
                font = painter.font()
                font.setPointSize(max(6, min(8, int(scrim_h * 0.58))))
                font.setBold(True)
                painter.setFont(font)
                painter.setPen(QColor(RARITY_COLORS.get(rarity, RARITY_COLORS["Normal"])[2]))
                elided = painter.fontMetrics().elidedText(badge_txt, Qt.TextElideMode.ElideRight, int(scrim.width() - 4))
                painter.drawText(scrim, Qt.AlignmentFlag.AlignCenter, elided)
        elif is_hovered:
            font = painter.font()
            font.setPointSize(11)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#A8B4CC"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "+")

        # Katman 6: Seçili yuva köşe süsleri ve dış altın hale
        if is_selected:
            glow_pen = QPen(QColor(242, 201, 99, 95), 3.2)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(glow_pen)
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 5, 5)
            tick = QPen(QColor("#F7DC88"), 1.6)
            painter.setPen(tick)
            tlen = 5.0
            l, t_y, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
            painter.drawLine(QPointF(l, t_y), QPointF(l + tlen, t_y))
            painter.drawLine(QPointF(l, t_y), QPointF(l, t_y + tlen))
            painter.drawLine(QPointF(r - tlen, b), QPointF(r, b))
            painter.drawLine(QPointF(r, b - tlen), QPointF(r, b))

    def _effective_silhouette(self, spec: SlotSpec, item: ParsedItem | None) -> str:
        if item is not None and spec.kind == "offhand":
            cls_low = item.item_class.lower()
            if "quiver" in cls_low:
                return "quiver"
            if "focus" in cls_low or "foci" in cls_low:
                return "focus"
            if any(w in cls_low for w in ("sword", "axe", "mace", "dagger", "claw", "wand", "sceptre")):
                return "sword"
        return spec.silhouette

    def _paint_rune_sockets(self, painter: QPainter, rect: QRectF, item: ParsedItem) -> None:
        count = min(3, max(0, item.rune_sockets))
        if count <= 0:
            return
        filled_runes = len(item.socket_icons) or sum(1 for m in item.mods if m.origin == ModOrigin.RUNE)
        radius = max(3.6, min(5.8, rect.width() * 0.085))
        spacing = radius * 2.8
        total_w = (count - 1) * spacing
        cx_start = rect.center().x() - total_w / 2.0
        cy = rect.center().y() + rect.height() * 0.14 if rect.height() > 55 else rect.center().y()
        for idx in range(count):
            sx = cx_start + idx * spacing
            is_filled = idx < filled_runes
            if is_filled:
                glow = QRadialGradient(QPointF(sx, cy), radius * 1.9)
                glow.setColorAt(0.0, QColor(125, 224, 255, 210))
                glow.setColorAt(0.55, QColor(58, 152, 232, 110))
                glow.setColorAt(1.0, QColor(0, 0, 0, 0))
                painter.setBrush(glow)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(sx, cy), radius * 1.9, radius * 1.9)

                painter.setBrush(QColor("#8AE2FF"))
                painter.setPen(QPen(QColor("#3D6E96"), 1.0))
                painter.drawEllipse(QPointF(sx, cy), radius, radius)
                painter.setBrush(QColor("#ECFBFF"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(sx, cy), radius * 0.45, radius * 0.45)
            else:
                painter.setBrush(QColor("#111622"))
                painter.setPen(QPen(QColor("#525E76"), 1.1))
                painter.drawEllipse(QPointF(sx, cy), radius, radius)

    def _paint_silhouette(
        self,
        painter: QPainter,
        rect: QRectF,
        kind: str,
        item: ParsedItem | None,
        is_hovered: bool,
    ) -> None:
        if item is not None:
            rarity = item.rarity or "Normal"
            _, _, fg_hex = RARITY_COLORS.get(rarity, RARITY_COLORS["Normal"])
            stroke = QColor(fg_hex)
            fill = QColor(fg_hex)
            fill.setAlpha(46)
            if kind == "life_flask":
                stroke = QColor("#E2545B")
                fill = QColor(186, 38, 46, 130)
            elif kind == "mana_flask":
                stroke = QColor("#4C96F0")
                fill = QColor(36, 98, 198, 130)
        else:
            stroke = QColor("#53607B" if is_hovered else "#333D52")
            fill = QColor(42, 50, 68, 70 if is_hovered else 42)
            if kind == "life_flask":
                fill = QColor(90, 26, 30, 50)
            elif kind == "mana_flask":
                fill = QColor(24, 52, 98, 50)

        painter.setPen(QPen(stroke, 1.15))
        painter.setBrush(fill)

        cx = rect.center().x()
        cy = rect.center().y()
        w = min(rect.width() * 0.78, rect.height() * 0.86)
        h = min(rect.height() * 0.84, rect.width() * 1.45 if kind in ("sword", "life_flask", "mana_flask") else rect.height() * 0.84)

        if kind == "sword":
            # Çapraz çift elli kılıç silüeti
            path = QPainterPath()
            p1 = QPointF(cx + w * 0.24, cy - h * 0.44)
            p2 = QPointF(cx + w * 0.30, cy - h * 0.34)
            p3 = QPointF(cx - w * 0.06, cy + h * 0.14)
            p4 = QPointF(cx - w * 0.14, cy + h * 0.08)
            path.moveTo(p1)
            path.lineTo(p2)
            path.lineTo(p3)
            path.lineTo(p4)
            path.closeSubpath()
            painter.drawPath(path)
            # Kabza ve siperlik
            painter.drawLine(QPointF(cx - w * 0.26, cy + h * 0.04), QPointF(cx + w * 0.04, cy + h * 0.24))
            painter.drawLine(QPointF(cx - w * 0.12, cy + h * 0.14), QPointF(cx - w * 0.28, cy + h * 0.38))
            painter.drawEllipse(QPointF(cx - w * 0.30, cy + h * 0.41), 2.5, 2.5)
        elif kind == "shield":
            path = QPainterPath()
            path.moveTo(cx, cy - h * 0.40)
            path.lineTo(cx + w * 0.40, cy - h * 0.24)
            path.quadTo(cx + w * 0.38, cy + h * 0.18, cx, cy + h * 0.42)
            path.quadTo(cx - w * 0.38, cy + h * 0.18, cx - w * 0.40, cy - h * 0.24)
            path.closeSubpath()
            painter.drawPath(path)
            painter.drawLine(QPointF(cx, cy - h * 0.32), QPointF(cx, cy + h * 0.32))
        elif kind == "quiver":
            poly = QPolygonF(
                [
                    QPointF(cx - w * 0.06, cy - h * 0.36),
                    QPointF(cx + w * 0.28, cy - h * 0.28),
                    QPointF(cx + w * 0.12, cy + h * 0.38),
                    QPointF(cx - w * 0.18, cy + h * 0.32),
                ]
            )
            painter.drawPolygon(poly)
        elif kind == "focus":
            poly = QPolygonF(
                [
                    QPointF(cx, cy - h * 0.38),
                    QPointF(cx + w * 0.30, cy),
                    QPointF(cx, cy + h * 0.38),
                    QPointF(cx - w * 0.30, cy),
                ]
            )
            painter.drawPolygon(poly)
        elif kind == "helmet":
            path = QPainterPath()
            path.moveTo(cx, cy - h * 0.42)
            path.quadTo(cx + w * 0.40, cy - h * 0.36, cx + w * 0.38, cy + h * 0.12)
            path.lineTo(cx + w * 0.22, cy + h * 0.40)
            path.lineTo(cx - w * 0.22, cy + h * 0.40)
            path.lineTo(cx - w * 0.38, cy + h * 0.12)
            path.quadTo(cx - w * 0.40, cy - h * 0.36, cx, cy - h * 0.42)
            painter.drawPath(path)
            painter.drawLine(QPointF(cx - w * 0.22, cy - h * 0.04), QPointF(cx + w * 0.22, cy - h * 0.04))
        elif kind == "body":
            path = QPainterPath()
            path.moveTo(cx - w * 0.18, cy - h * 0.42)
            path.lineTo(cx - w * 0.44, cy - h * 0.26)
            path.lineTo(cx - w * 0.30, cy - h * 0.04)
            path.lineTo(cx - w * 0.28, cy + h * 0.40)
            path.lineTo(cx + w * 0.28, cy + h * 0.40)
            path.lineTo(cx + w * 0.30, cy - h * 0.04)
            path.lineTo(cx + w * 0.44, cy - h * 0.26)
            path.lineTo(cx + w * 0.18, cy - h * 0.42)
            path.lineTo(cx, cy - h * 0.32)
            path.closeSubpath()
            painter.drawPath(path)
        elif kind == "amulet":
            r = min(w, h) * 0.30
            painter.drawEllipse(QPointF(cx, cy + h * 0.10), r, r * 1.15)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(QRectF(cx - r * 1.2, cy - h * 0.42, r * 2.4, h * 0.55), 0 * 16, 180 * 16)
        elif kind == "ring":
            r = min(w, h) * 0.34
            painter.drawEllipse(QPointF(cx, cy + 1.0), r, r)
            painter.setBrush(QColor("#090C13"))
            painter.drawEllipse(QPointF(cx, cy + 1.0), r * 0.55, r * 0.55)
            painter.setBrush(stroke)
            painter.drawEllipse(QPointF(cx, cy - r * 0.82), r * 0.24, r * 0.24)
        elif kind == "gloves":
            for side in (-1.0, 1.0):
                rx = cx + side * w * 0.19
                painter.drawRoundedRect(QRectF(rx - w * 0.15, cy - h * 0.28, w * 0.28, h * 0.58), 3, 3)
        elif kind == "belt":
            painter.drawRoundedRect(QRectF(cx - w * 0.48, cy - h * 0.26, w * 0.96, h * 0.52), 3, 3)
            painter.drawRoundedRect(QRectF(cx - w * 0.14, cy - h * 0.34, w * 0.28, h * 0.68), 2, 2)
        elif kind == "boots":
            for side in (-1.0, 1.0):
                rx = cx + side * w * 0.18
                path = QPainterPath()
                path.moveTo(rx - w * 0.12, cy - h * 0.34)
                path.lineTo(rx + w * 0.10, cy - h * 0.34)
                path.lineTo(rx + w * 0.10, cy + h * 0.14)
                path.lineTo(rx + side * w * 0.22, cy + h * 0.34)
                path.lineTo(rx - w * 0.12, cy + h * 0.34)
                path.closeSubpath()
                painter.drawPath(path)
        elif kind in ("life_flask", "mana_flask"):
            # Şişe boynu, gövde ve içinde kızıl / safir iksir seviyesi
            neck = QRectF(cx - w * 0.16, cy - h * 0.42, w * 0.32, h * 0.16)
            body = QRectF(cx - w * 0.34, cy - h * 0.24, w * 0.68, h * 0.66)
            painter.drawRoundedRect(neck, 2, 2)
            painter.drawRoundedRect(body, 5, 5)
            liq_h = body.height() * (0.64 if item is not None else 0.36)
            liq_rect = QRectF(body.left() + 2.5, body.bottom() - liq_h - 1.5, body.width() - 5.0, liq_h)
            if kind == "life_flask":
                liq_col = QColor(206, 44, 52, 168 if item is not None else 62)
            else:
                liq_col = QColor(42, 114, 218, 168 if item is not None else 62)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(liq_col)
            painter.drawRoundedRect(liq_rect, 3, 3)
        elif kind == "charm":
            r = min(w, h) * 0.34
            painter.drawEllipse(QPointF(cx, cy), r, r)
            painter.drawEllipse(QPointF(cx, cy - r * 1.15), r * 0.35, r * 0.35)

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

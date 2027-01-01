"""PoE 2 1.0 7 Atlas Ağacı Mobalytics / oyun içi 1:1 taş kabartma tuvali ve sanat önbelleği."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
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
    AtlasGraphEdge,
    AtlasGraphNode,
    AtlasTreeGraph,
    AtlasTreeMap,
    shortest_atlas_path_to_node,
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

# Resmi GGG AtlasPassiveSkillSubTrees.csv alt ağaç taş kabartma merkez Y ofsetleri (start düğümüne göre)
_SUBTREE_BG_Y_OFFSETS: dict[str, float] = {
    "breach": -710.0,
    "expedition": 0.0,
    "delirium": -730.0,
    "ritual": -750.0,
    "abyss": -650.0,
    "temple": -650.0,
}

_CORE_BG_CENTER: tuple[float, float] = (2.15, -2825.5)
_CORE_BG_WORLD_SIZE: float = 5989.5  # 3799 * 1.5766 (PoE 2 1.0 PrecursorTheme/AtlasMainTreeBG2 exact 8-socket fit)
_SUBTREE_BG_WORLD_SIZE: float = 2695.5  # 599 * 4.5

_NODE_KIND_DRAW_ORDER: dict[str, int] = {
    "small": 0,
    "notable": 1,
    "keystone": 2,
    "choice": 2,
    "start": 3,
}

# --- Resmi Sanat Önbelleği (QPixmap) ---
_BG_PIXMAP_CACHE: dict[str, QPixmap] = {}
_FRAME_PIXMAP_CACHE: dict[tuple[str, str], QPixmap] = {}
_START_PIXMAP_CACHE: dict[str, QPixmap] = {}
_BTN_PIXMAP_CACHE: dict[str, QPixmap] = {}
_EMBLEM_DISC_CACHE: dict[str, QPixmap] = {}
_EMBLEM_ICON_CACHE: dict[tuple[str, int, bool], QIcon] = {}

_SKILL_SHEET_LOADED: bool = False
_SKILL_SHEET_PIXMAP: QPixmap | None = None
_SKILL_SHEET_RECTS: dict[str, tuple[int, int, int, int]] = {}
_CIRCLE_MASK_CACHE: dict[int, QPixmap] = {}
_CIRCULAR_ICON_CACHE: dict[str, tuple[QPixmap, QPixmap]] = {}


def _atlas_assets_dir() -> Path | None:
    """PyInstaller ``sys._MEIPASS`` ve kaynak ağacı için ``assets/atlas_trees`` dizinini çözer."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "poe2_exalt_overlay" / "assets" / "atlas_trees"
        if candidate.is_dir():
            return candidate
    bundled = Path(__file__).resolve().parent.parent / "assets" / "atlas_trees"
    return bundled if bundled.is_dir() else None


def clear_atlas_art_cache() -> None:
    """Tüm önbellekli Atlas taş arka planı, düğüm çerçevesi, başlangıç, buton ve ikon QPixmap'lerini temizler."""
    global _SKILL_SHEET_LOADED, _SKILL_SHEET_PIXMAP
    _BG_PIXMAP_CACHE.clear()
    _FRAME_PIXMAP_CACHE.clear()
    _START_PIXMAP_CACHE.clear()
    _BTN_PIXMAP_CACHE.clear()
    _EMBLEM_DISC_CACHE.clear()
    _EMBLEM_ICON_CACHE.clear()
    _CIRCLE_MASK_CACHE.clear()
    _CIRCULAR_ICON_CACHE.clear()
    _SKILL_SHEET_RECTS.clear()
    _SKILL_SHEET_PIXMAP = None
    _SKILL_SHEET_LOADED = False


def _load_asset_pixmap(filename: str) -> QPixmap:
    assets_dir = _atlas_assets_dir()
    if assets_dir is None:
        return QPixmap()
    path = assets_dir / filename
    if not path.is_file():
        return QPixmap()
    return QPixmap(str(path))


def get_atlas_bg_pixmap(tree_id: str) -> QPixmap:
    tid = (tree_id or "core").strip().lower()
    cached = _BG_PIXMAP_CACHE.get(tid)
    if cached is not None:
        return cached
    pm = _load_asset_pixmap(f"bg_{tid}.png")
    _BG_PIXMAP_CACHE[tid] = pm
    return pm


def get_atlas_frame_pixmap(kind: str, state: str) -> QPixmap:
    k = (kind or "small").strip().lower()
    s = (state or "normal").strip().lower()
    key = (k, s)
    cached = _FRAME_PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached
    pm = _load_asset_pixmap(f"frame_{k}_{s}.png")
    _FRAME_PIXMAP_CACHE[key] = pm
    return pm


def get_atlas_start_pixmap(tree_id: str) -> QPixmap:
    tid = (tree_id or "core").strip().lower()
    cached = _START_PIXMAP_CACHE.get(tid)
    if cached is not None:
        return cached
    pm = _load_asset_pixmap(f"start_{tid}.png")
    _START_PIXMAP_CACHE[tid] = pm
    return pm


def get_atlas_btn_pixmap(tree_id: str) -> QPixmap:
    tid = (tree_id or "core").strip().lower()
    cached = _BTN_PIXMAP_CACHE.get(tid)
    if cached is not None:
        return cached
    pm = _load_asset_pixmap(f"btn_{tid}.png")
    _BTN_PIXMAP_CACHE[tid] = pm
    return pm


def _get_circle_mask(size: int) -> QPixmap:
    cached = _CIRCLE_MASK_CACHE.get(size)
    if cached is not None:
        return cached
    mask = QPixmap(size, size)
    mask.fill(Qt.GlobalColor.transparent)
    p = QPainter(mask)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(Qt.GlobalColor.white)
    p.drawEllipse(QRectF(0.35, 0.35, float(size) - 0.7, float(size) - 0.7))
    p.end()
    _CIRCLE_MASK_CACHE[size] = mask
    return mask


def _ensure_skill_sheet_loaded() -> None:
    global _SKILL_SHEET_LOADED, _SKILL_SHEET_PIXMAP
    if _SKILL_SHEET_LOADED:
        return
    _SKILL_SHEET_LOADED = True
    assets_dir = _atlas_assets_dir()
    if assets_dir is None:
        return
    sheet_path = assets_dir / "atlas_skills_sheet.png"
    meta_path = assets_dir / "atlas_skills_sheet.json"
    if not sheet_path.is_file() or not meta_path.is_file():
        return
    try:
        doc = json.loads(meta_path.read_text(encoding="utf-8"))
        raw_icons = doc.get("icons") if isinstance(doc, dict) else None
        if not isinstance(raw_icons, dict):
            return
        pm = QPixmap(str(sheet_path))
        if pm.isNull():
            return
        _SKILL_SHEET_PIXMAP = pm
        for icon_key, box in raw_icons.items():
            if isinstance(box, dict):
                try:
                    x = int(box["x"])
                    y = int(box["y"])
                    w = int(box["w"])
                    h = int(box["h"])
                except (KeyError, TypeError, ValueError):
                    continue
                if w > 0 and h > 0:
                    _SKILL_SHEET_RECTS[str(icon_key)] = (x, y, w, h)
    except (OSError, PermissionError, json.JSONDecodeError, ValueError):
        _SKILL_SHEET_PIXMAP = None
        _SKILL_SHEET_RECTS.clear()


def get_atlas_skill_icon_pair(icon_key: str) -> tuple[QPixmap, QPixmap]:
    """``76x76`` önceden daireye kırpılmış ``(active_pixmap, dimmed_pixmap)`` çiftini döndürür."""
    key = (icon_key or "").strip()
    if not key:
        return (QPixmap(), QPixmap())
    cached = _CIRCULAR_ICON_CACHE.get(key)
    if cached is not None:
        return cached

    _ensure_skill_sheet_loaded()
    if _SKILL_SHEET_PIXMAP is None or _SKILL_SHEET_PIXMAP.isNull():
        return (QPixmap(), QPixmap())
    rect_info = _SKILL_SHEET_RECTS.get(key)
    if rect_info is None:
        return (QPixmap(), QPixmap())

    x, y, w, h = rect_info
    target_sz = 76
    mask = _get_circle_mask(target_sz)

    active_pm = QPixmap(target_sz, target_sz)
    active_pm.fill(Qt.GlobalColor.transparent)
    pa = QPainter(active_pm)
    pa.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pa.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    pa.setPen(Qt.PenStyle.NoPen)
    pa.setBrush(QColor("#0B0907"))
    pa.drawEllipse(QRectF(0.5, 0.5, float(target_sz) - 1.0, float(target_sz) - 1.0))
    pa.drawPixmap(QRect(0, 0, target_sz, target_sz), _SKILL_SHEET_PIXMAP, QRect(x, y, w, h))
    pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    pa.drawPixmap(0, 0, mask)
    pa.end()

    dimmed_pm = active_pm.copy()
    pd = QPainter(dimmed_pm)
    pd.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pd.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    pd.fillRect(0, 0, target_sz, target_sz, QColor(11, 9, 8, 86))
    pd.end()

    pair = (active_pm, dimmed_pm)
    _CIRCULAR_ICON_CACHE[key] = pair
    return pair


def _get_emblem_disc_pixmap(tree_id: str) -> QPixmap:
    """Sol kenar çubuğu / sekme arması için resmi ``btn_{tid}.png`` veya ``start_core.png`` merkez diskini hazırlar."""
    tid = (tree_id or "core").strip().lower()
    cached = _EMBLEM_DISC_CACHE.get(tid)
    if cached is not None:
        return cached

    disc_sz = 64
    src_pm = QPixmap()
    src_rect = QRect()
    if tid == "core":
        core_start = get_atlas_start_pixmap("core")
        if not core_start.isNull() and core_start.width() >= 100 and core_start.height() >= 100:
            src_pm = core_start
            # start_core.png (120x121) içindeki altın 8 köşeli usturlap yıldızı + kozmos diski
            src_rect = QRect(21, 22, 78, 78)
    else:
        btn_pm = get_atlas_btn_pixmap(tid)
        if not btn_pm.isNull() and btn_pm.width() >= 64 and btn_pm.height() >= 64:
            src_pm = btn_pm
            # btn_*.png (79x79) içindeki (12,12)..(67,67) madalyon diski
            src_rect = QRect(12, 12, 56, 56)

    if src_pm.isNull():
        _EMBLEM_DISC_CACHE[tid] = QPixmap()
        return QPixmap()

    out = QPixmap(disc_sz, disc_sz)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.drawPixmap(QRect(0, 0, disc_sz, disc_sz), src_pm, src_rect)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.drawPixmap(0, 0, _get_circle_mask(disc_sz))
    p.end()
    _EMBLEM_DISC_CACHE[tid] = out
    return out


def draw_atlas_tree_emblem(
    painter: QPainter,
    rect: QRectF,
    tree_id: str,
    *,
    active: bool = False,
) -> None:
    """PoE 2 sol kenar çubuğundaki 7 resmi Atlas etkinliği sembolünü bronz/altın çerçeveyle çizer."""
    tid = (tree_id or "core").strip().lower()
    bg_hex, rim_hex, fg_hex = _EMBLEM_PALETTE.get(tid, _EMBLEM_PALETTE["core"])
    cx = rect.center().x()
    cy = rect.center().y()
    rad = min(rect.width(), rect.height()) * 0.46
    if rad <= 1.0:
        return

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # Dış koyu bronz / aktif altın çerçeve
    if active:
        glow = QRadialGradient(QPointF(cx, cy), rad * 1.16)
        gc = QColor(rim_hex)
        gc.setAlpha(140)
        glow.setColorAt(0.0, gc)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), rad * 1.16, rad * 1.16)

    painter.setPen(QPen(QColor("#8C6937" if not active else "#FFE49C"), max(1.2, rad * 0.14)))
    painter.setBrush(QColor("#16110B"))
    painter.drawEllipse(QPointF(cx, cy), rad, rad)

    inner_r = rad * 0.82
    bg_grad = QRadialGradient(QPointF(cx, cy), inner_r)
    c_center = QColor(bg_hex).lighter(145)
    c_edge = QColor(bg_hex).darker(120)
    bg_grad.setColorAt(0.0, c_center)
    bg_grad.setColorAt(1.0, c_edge)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(bg_grad)
    painter.drawEllipse(QPointF(cx, cy), inner_r, inner_r)

    disc_pm = _get_emblem_disc_pixmap(tid)
    if not disc_pm.isNull():
        dest = QRectF(cx - inner_r, cy - inner_r, inner_r * 2.0, inner_r * 2.0)
        painter.drawPixmap(dest, disc_pm, QRectF(0.0, 0.0, float(disc_pm.width()), float(disc_pm.height())))
        if not active:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(10, 8, 7, 36))
            painter.drawEllipse(QPointF(cx, cy), inner_r, inner_r)
        rim_col = QColor("#F3CA63" if active else rim_hex)
        if not active:
            rim_col.setAlpha(185)
        painter.setPen(QPen(rim_col, max(0.95, rad * 0.08)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), inner_r, inner_r)
        painter.restore()
        return

    # Yedek: resmi PNG yoksa saf vektörel PoE 2 sembol çizimi
    painter.setPen(QPen(QColor(rim_hex), max(1.0, rad * 0.08)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(cx, cy), inner_r, inner_r)

    fg = QColor(fg_hex)
    pen_w = max(1.0, rad * 0.085)

    if tid == "core":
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
        painter.setPen(
            QPen(fg, pen_w * 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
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
    tid = (tree_id or "core").strip().lower()
    px = max(16, int(size))
    cache_key = (tid, px, bool(active))
    cached = _EMBLEM_ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached
    dpr = 2
    pm = QPixmap(px * dpr, px * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_atlas_tree_emblem(p, QRectF(1.0, 1.0, px * dpr - 2.0, px * dpr - 2.0), tid, active=active)
    p.end()
    pm.setDevicePixelRatio(dpr)
    icon = QIcon(pm)
    _EMBLEM_ICON_CACHE[cache_key] = icon
    return icon


class AtlasTreeCanvas(QWidget):
    """PoE 2 1.0 7 Atlas Ağacı için Mobalytics / oyun içi 1:1 taş kabartma ve BFS planlayıcı tuvali."""

    node_selected = Signal(str, int)  # (tree_id, node_id)
    node_toggle_requested = Signal(str, int)  # (tree_id, node_id) — Sağ tık / Sol çift tık
    tree_clicked_in_overview = Signal(str)  # (tree_id)

    MIN_ZOOM = 0.016
    MAX_ZOOM = 1.45

    def __init__(self, tree_map: AtlasTreeMap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._map = tree_map
        self._current_tree_id = "core" if "core" in tree_map.trees else next(iter(tree_map.trees), "core")
        self._overview_mode = False
        self._recommended_ids: dict[str, set[int]] = {}
        self._search_matched_ids: dict[str, set[int]] = {}
        self._allocated_ids: dict[str, set[int]] = {}
        self._allocated_edge_paths: dict[str, QPainterPath] = {}
        self._can_alloc_ids: dict[str, set[int]] = {}
        self._alloc_revision: dict[str, int] = {}
        self._active_choices: dict[tuple[str, int], int] = {}
        self._node_tiers: dict[tuple[str, int], str] = {}
        self._selected: tuple[str, int] | None = None
        self._hovered: tuple[str, int] | None = None

        self._hover_preview_cache: dict[
            tuple[str, int, int, int],
            tuple[tuple[int, ...], QPainterPath],
        ] = {}

        self._cam_x = 0.0
        self._cam_y = 0.0
        self._zoom = 0.14
        self._panning = False
        self._did_drag = False
        self._ignore_next_left_release = False
        self._press_pos = QPointF()
        self._last_pos = QPointF()
        self._fitted_once = False
        self._user_adjusted_view = False

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.setMinimumSize(200, 220)
        self.setStyleSheet("background-color: #050507;")

        self._edge_paths: dict[str, QPainterPath] = {}
        self._edge_lookup: dict[str, dict[tuple[int, int], AtlasGraphEdge]] = {}
        self._adjacency: dict[str, dict[int, set[int]]] = {}
        self._ordered_nodes: dict[str, tuple[AtlasGraphNode, ...]] = {}
        self._rebuild_static_tree_caches()

    def _rebuild_static_tree_caches(self) -> None:
        self._edge_paths.clear()
        self._edge_lookup.clear()
        self._adjacency.clear()
        self._ordered_nodes.clear()
        self._hover_preview_cache.clear()
        for tid, graph in self._map.trees.items():
            self._edge_paths[tid] = self._build_tree_edge_path(graph)
            elook: dict[tuple[int, int], AtlasGraphEdge] = {}
            adj: dict[int, set[int]] = {nid: set() for nid in graph.nodes}
            for edge in graph.edges:
                if edge.src_id in adj and edge.dst_id in adj and edge.src_id != edge.dst_id:
                    adj[edge.src_id].add(edge.dst_id)
                    adj[edge.dst_id].add(edge.src_id)
                    elook[(edge.src_id, edge.dst_id)] = edge
                    elook[(edge.dst_id, edge.src_id)] = edge
            self._edge_lookup[tid] = elook
            self._adjacency[tid] = adj
            self._ordered_nodes[tid] = tuple(
                sorted(
                    graph.nodes.values(),
                    key=lambda nd: (_NODE_KIND_DRAW_ORDER.get(nd.kind, 0), nd.node_id),
                )
            )
            self._can_alloc_ids[tid] = self._compute_can_alloc_set(graph, self._allocated_ids.get(tid, set()))

    def _compute_can_alloc_set(self, graph: AtlasTreeGraph, alloc_set: set[int]) -> set[int]:
        sources = (alloc_set | {graph.start_id}) & set(graph.nodes)
        adj = self._adjacency.get(graph.tree_id, {})
        can_set: set[int] = set()
        for src in sources:
            for nbr in adj.get(src, ()):
                if nbr not in sources:
                    can_set.add(nbr)
        return can_set

    def _append_edge_segment(self, path: QPainterPath, graph: AtlasTreeGraph, edge: AtlasGraphEdge) -> None:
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

    def _get_hover_preview(
        self,
        graph: AtlasTreeGraph,
        alloc_set: set[int],
        target_id: int,
    ) -> tuple[tuple[int, ...], QPainterPath]:
        tid = graph.tree_id
        cache_key = (tid, int(target_id), len(alloc_set), self._alloc_revision.get(tid, 0))
        cached = self._hover_preview_cache.get(cache_key)
        if cached is not None:
            return cached

        bfs_nodes = shortest_atlas_path_to_node(graph, alloc_set, target_id)
        preview_path = QPainterPath()
        if bfs_nodes:
            sources = (alloc_set | {graph.start_id}) & set(graph.nodes)
            elook = self._edge_lookup.get(tid, {})
            adj = self._adjacency.get(tid, {})
            first_nid = bfs_nodes[0]
            anchor = next((nbr for nbr in sorted(adj.get(first_nid, ())) if nbr in sources), None)
            if anchor is not None:
                e0 = elook.get((anchor, first_nid))
                if e0 is not None:
                    self._append_edge_segment(preview_path, graph, e0)
            for a, b in zip(bfs_nodes, bfs_nodes[1:]):
                ek = elook.get((a, b))
                if ek is not None:
                    self._append_edge_segment(preview_path, graph, ek)

        if len(self._hover_preview_cache) > 256:
            self._hover_preview_cache.clear()
        res = (bfs_nodes, preview_path)
        self._hover_preview_cache[cache_key] = res
        return res

    # --- Backdrop & Geometry Helpers ---

    @staticmethod
    def _tree_backdrop_center_and_size(graph: AtlasTreeGraph) -> tuple[float, float, float]:
        if graph.tree_id == "core":
            return (_CORE_BG_CENTER[0], _CORE_BG_CENTER[1], _CORE_BG_WORLD_SIZE)
        start_nd = graph.nodes.get(graph.start_id)
        if start_nd is not None:
            sx, sy = float(start_nd.x), float(start_nd.y)
        else:
            sx = (graph.bounds[0] + graph.bounds[2]) * 0.5
            sy = float(graph.bounds[3])
        dy = _SUBTREE_BG_Y_OFFSETS.get(graph.tree_id, -650.0)
        return (sx, sy + dy, _SUBTREE_BG_WORLD_SIZE)

    @classmethod
    def _tree_backdrop_world_rect(cls, graph: AtlasTreeGraph) -> QRectF:
        cx, cy, sz = cls._tree_backdrop_center_and_size(graph)
        half = sz * 0.5
        return QRectF(cx - half, cy - half, sz, sz)

    @staticmethod
    def _node_frame_radius(nd: AtlasGraphNode) -> float:
        if nd.kind in ("keystone", "choice"):
            return 112.0
        if nd.kind == "notable":
            return 78.0
        if nd.kind == "start":
            return 76.0
        return 53.0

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
        self._rebuild_static_tree_caches()
        new_alloc_paths: dict[str, QPainterPath] = {}
        for tid, raw_alloc in list(self._allocated_ids.items()):
            graph = tree_map.trees.get(tid)
            if graph is None:
                continue
            valid_alloc = {nid for nid in raw_alloc if nid in graph.nodes}
            self._allocated_ids[tid] = valid_alloc
            self._can_alloc_ids[tid] = self._compute_can_alloc_set(graph, valid_alloc)
            self._alloc_revision[tid] = self._alloc_revision.get(tid, 0) + 1
            path_subset = (valid_alloc | {graph.start_id}) if valid_alloc else set()
            new_alloc_paths[tid] = (
                self._build_tree_edge_path(graph, subset=path_subset) if valid_alloc else QPainterPath()
            )
        self._allocated_edge_paths = new_alloc_paths
        self.update()

    def set_tree(self, tree_id: str, *, fit: bool = True) -> None:
        if tree_id in self._map.trees:
            changed = tree_id != self._current_tree_id
            self._current_tree_id = tree_id
            if changed and self._selected and self._selected[0] != tree_id:
                self._selected = None
            if changed or fit:
                self._user_adjusted_view = False
            if fit and not self._overview_mode:
                self.fit_current()
            else:
                self.update()

    def set_overview_mode(self, enabled: bool) -> None:
        flag = bool(enabled)
        if flag != self._overview_mode:
            self._overview_mode = flag
            self._hovered = None
            self._user_adjusted_view = False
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
        if alloc - {graph.start_id}:
            alloc.add(graph.start_id)
        else:
            alloc.clear()
        self._allocated_ids[tree_id] = alloc
        self._can_alloc_ids[tree_id] = self._compute_can_alloc_set(graph, alloc)
        self._alloc_revision[tree_id] = self._alloc_revision.get(tree_id, 0) + 1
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
        self._user_adjusted_view = True
        self.update()

    def zoom_by(self, factor: float) -> None:
        new_zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, self._zoom * factor))
        if abs(new_zoom - self._zoom) > 1e-6:
            self._zoom = new_zoom
            self._user_adjusted_view = True
            self.update()

    def fit_current(self) -> None:
        w = float(self.width()) if self.width() > 40 else 360.0
        h = float(self.height()) if self.height() > 40 else 300.0
        if self._overview_mode:
            ov_x0, ov_y0, ov_x1, ov_y1 = self._map.overview_bounds
            min_x = float(ov_x0) - 240.0
            min_y = float(ov_y0) - 260.0
            max_x = float(ov_x1) + 240.0
            max_y = float(ov_y1) + 360.0
            for g in self._visible_trees():
                bcx, bcy, bsz = self._tree_backdrop_center_and_size(g)
                fx, fy = (0.25, 0.48) if g.tree_id == "core" else (0.39, 0.39)
                min_x = min(min_x, bcx - bsz * fx)
                min_y = min(min_y, bcy - bsz * fy)
                max_x = max(max_x, bcx + bsz * fx)
                max_y = max(max_y, bcy + bsz * fy)
            span_x = max(1200.0, (max_x - min_x) * 1.03)
            span_y = max(1200.0, (max_y - min_y) * 1.03)
            self._cam_x = (min_x + max_x) * 0.5
            self._cam_y = (min_y + max_y) * 0.5
        else:
            graph = self._map.trees.get(self._current_tree_id)
            if graph is None:
                return
            gx0, gy0, gx1, gy1 = graph.bounds
            bcx, bcy, bsz = self._tree_backdrop_center_and_size(graph)
            fx, fy = (0.25, 0.48) if graph.tree_id == "core" else (0.39, 0.39)
            ux0 = min(float(gx0) - 145.0, bcx - bsz * fx)
            uy0 = min(float(gy0) - 165.0, bcy - bsz * fy)
            ux1 = max(float(gx1) + 145.0, bcx + bsz * fx)
            uy1 = max(float(gy1) + 185.0, bcy + bsz * fy)
            node_span_x = max(600.0, float(gx1 - gx0)) * 1.24
            node_span_y = max(600.0, float(gy1 - gy0)) * 1.12
            span_x = max(node_span_x, (ux1 - ux0) * 1.04)
            span_y = max(node_span_y, (uy1 - uy0) * 1.04)
            self._cam_x = (ux0 + ux1) * 0.5
            self._cam_y = (uy0 + uy1) * 0.5
        self._zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, min(w / span_x, h / span_y)))
        self._fitted_once = True
        self._user_adjusted_view = False
        self.update()

    # --- Coordinate & Hit-Test Helpers ---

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
        wx, wy = self._screen_to_world(sx, sy)
        min_screen_r = 18.0 / max(self._zoom, 0.015)
        best_pair: tuple[str, AtlasGraphNode] | None = None
        best_d = float("inf")
        for graph in self._visible_trees():
            for nd in graph.nodes.values():
                hit_r = max(self._node_frame_radius(nd) * 1.12, min_screen_r)
                d = math.hypot(float(nd.x) - wx, float(nd.y) - wy)
                if d <= hit_r and d < best_d:
                    best_d = d
                    best_pair = (graph.tree_id, nd)
        return best_pair

    def _hit_test_overview_tree_region(self, sx: float, sy: float) -> str | None:
        """Tümü (7 Ağaç) takımyıldızı görünümünde taş madalyon veya başlangıç rozeti alanı isabet testi."""
        wx, wy = self._screen_to_world(sx, sy)
        # Önce 6 lig taş madalyonunu kontrol et
        best_tid: str | None = None
        best_norm = float("inf")
        for tid in ATLAS_TREE_ORDER:
            if tid == "core" or tid not in self._map.trees:
                continue
            g = self._map.trees[tid]
            bcx, bcy, bsz = self._tree_backdrop_center_and_size(g)
            rad = bsz * 0.44
            d = math.hypot(wx - bcx, wy - bcy)
            if d <= rad and (d / rad) < best_norm:
                best_norm = d / rad
                best_tid = tid
        if best_tid is not None:
            return best_tid

        core_g = self._map.trees.get("core")
        if core_g is not None:
            bcx, bcy, bsz = self._tree_backdrop_center_and_size(core_g)
            if abs(wx - bcx) <= bsz * 0.29 and abs(wy - bcy) <= bsz * 0.49:
                return "core"
        return None

    # --- Events ---

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._fitted_once or (
            not self._user_adjusted_view and self.width() > 40 and self.height() > 40
        ):
            self.fit_current()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._fitted_once or (
            not self._user_adjusted_view and self.width() > 40 and self.height() > 40
        ):
            self.fit_current()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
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
            self._user_adjusted_view = True
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._panning = True
            self._did_drag = False
            self._ignore_next_left_release = False
            self._press_pos = event.position()
            self._last_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif event.button() == Qt.MouseButton.RightButton:
            pos = event.position()
            hit = self._hit_test(pos.x(), pos.y())
            if hit is not None:
                tid, nd = hit
                if self._overview_mode and tid != self._current_tree_id:
                    self._current_tree_id = tid
                    self._selected = (tid, nd.node_id)
                    self.tree_clicked_in_overview.emit(tid)
                else:
                    self._selected = (tid, nd.node_id)
                self.node_selected.emit(tid, nd.node_id)
                if nd.kind != "start":
                    self.node_toggle_requested.emit(tid, nd.node_id)
                self.update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._panning = False
            self._did_drag = False
            self._ignore_next_left_release = True
            self.setCursor(Qt.CursorShape.ArrowCursor)
            pos = event.position()
            hit = self._hit_test(pos.x(), pos.y())
            if hit is not None:
                tid, nd = hit
                if self._overview_mode and tid != self._current_tree_id:
                    self._current_tree_id = tid
                    self._selected = (tid, nd.node_id)
                    self.tree_clicked_in_overview.emit(tid)
                else:
                    self._selected = (tid, nd.node_id)
                self.node_selected.emit(tid, nd.node_id)
                if nd.kind != "start":
                    self.node_toggle_requested.emit(tid, nd.node_id)
                self.update()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if self._panning:
            dx = pos.x() - self._last_pos.x()
            dy = pos.y() - self._last_pos.y()
            if (pos - self._press_pos).manhattanLength() > 4:
                self._did_drag = True
                self._user_adjusted_view = True
            self._cam_x -= dx / self._zoom
            self._cam_y -= dy / self._zoom
            self._last_pos = pos
            self.update()
            return

        hit = self._hit_test(pos.x(), pos.y())
        new_hov = (hit[0], hit[1].node_id) if hit is not None else None
        if new_hov != self._hovered:
            self._hovered = new_hov
            self.update()
        if hit is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._overview_mode and self._hit_test_overview_tree_region(pos.x(), pos.y()) is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if self._ignore_next_left_release:
                self._ignore_next_left_release = False
                self._panning = False
                super().mouseReleaseEvent(event)
                return
            if self._panning:
                self._panning = False
                self.setCursor(Qt.CursorShape.ArrowCursor)
                if not self._did_drag:
                    pos = event.position()
                    hit = self._hit_test(pos.x(), pos.y())
                    if self._overview_mode:
                        if hit is not None:
                            tid, nd = hit
                            self._current_tree_id = tid
                            self._selected = (tid, nd.node_id)
                            self.tree_clicked_in_overview.emit(tid)
                            self.node_selected.emit(tid, nd.node_id)
                            self.update()
                        else:
                            region_tid = self._hit_test_overview_tree_region(pos.x(), pos.y())
                            if region_tid is not None:
                                self._current_tree_id = region_tid
                                self.tree_clicked_in_overview.emit(region_tid)
                                self.update()
                    elif hit is not None:
                        tid, nd = hit
                        self._selected = (tid, nd.node_id)
                        self.node_selected.emit(tid, nd.node_id)
                        self.update()
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hovered is not None:
            self._hovered = None
            self.update()
        super().leaveEvent(event)

    # --- Paint ---

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Derin PoE 2 / Mobalytics obsidiyen taş boşluğu (#050507 -> #030305, sıfır mavi yıkama!)
        painter.fillRect(self.rect(), QColor("#050507"))
        bg_grad = QRadialGradient(
            QPointF(self.width() * 0.5, self.height() * 0.5),
            max(self.width(), self.height()) * 0.72,
        )
        bg_grad.setColorAt(0.0, QColor(18, 17, 16, 75))
        bg_grad.setColorAt(1.0, QColor("#030305"))
        painter.fillRect(self.rect(), bg_grad)

        visible = self._visible_trees()
        if not visible:
            painter.setPen(QColor("#8E887B"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Atlas tree data unavailable")
            return

        # Dünya koordinatlarına geç (Tek Ağaç veya Birleşik 7-Ağaç Takımyıldızı)
        painter.save()
        painter.translate(self.width() / 2.0, self.height() / 2.0)
        painter.scale(self._zoom, self._zoom)
        painter.translate(-self._cam_x, -self._cam_y)

        if len(visible) > 1:
            for graph in visible:
                self._paint_tree_backdrop(painter, graph)
            for graph in visible:
                self._paint_tree_world(painter, graph, zoom_hint=self._zoom, draw_backdrop=False)
        else:
            self._paint_tree_world(painter, visible[0], zoom_hint=self._zoom, draw_backdrop=True)

        painter.restore()

        # Başlangıç etiketi hapları (yakınlaşınca otomatik çekilir, taş kabartmayı kapatmaz)
        show_pills = (self._overview_mode and self._zoom < 0.14) or (
            not self._overview_mode and self._zoom < 0.28
        )
        if show_pills:
            for graph in visible:
                start_nd = graph.nodes.get(graph.start_id)
                if start_nd is not None:
                    self._paint_start_pill(painter, graph, start_nd)

        if self._hovered is not None:
            h_tid, h_nid = self._hovered
            h_graph = self._map.trees.get(h_tid)
            h_nd = h_graph.nodes.get(h_nid) if h_graph else None
            if h_graph is not None and h_nd is not None:
                self._paint_hover_tooltip(painter, h_graph, h_nd)

    def _paint_tree_backdrop(self, painter: QPainter, graph: AtlasTreeGraph) -> None:
        bg_pm = get_atlas_bg_pixmap(graph.tree_id)
        if not bg_pm.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            bg_rect = self._tree_backdrop_world_rect(graph)
            painter.drawPixmap(
                bg_rect,
                bg_pm,
                QRectF(0.0, 0.0, float(bg_pm.width()), float(bg_pm.height())),
            )

    def _paint_tree_world(
        self,
        painter: QPainter,
        graph: AtlasTreeGraph,
        *,
        zoom_hint: float = 0.1,
        draw_backdrop: bool = True,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if draw_backdrop:
            self._paint_tree_backdrop(painter, graph)

        tid = graph.tree_id
        accent = QColor(graph.accent)
        rec_set = self._recommended_ids.get(tid, set())
        search_set = self._search_matched_ids.get(tid, set())
        alloc_set = self._allocated_ids.get(tid, set())
        can_alloc_set = self._can_alloc_ids.get(tid)
        if can_alloc_set is None:
            can_alloc_set = self._compute_can_alloc_set(graph, alloc_set)
            self._can_alloc_ids[tid] = can_alloc_set
        has_preset = bool(alloc_set)

        line_w = max(10.5, min(32.0, 1.32 / max(zoom_hint, 0.015)))

        # 1. Tahsissiz antik pirinç / taş bağlantı rayları (düğümlerden ÖNCE çizilir)
        edge_path = self._edge_paths.get(tid)
        if edge_path is not None and not edge_path.isEmpty():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(
                    QColor(7, 6, 5, 215),
                    line_w * 1.55,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.drawPath(edge_path)

            rail_col = QColor("#6B624B" if has_preset else "#807559")
            if self._overview_mode and tid != self._current_tree_id:
                rail_col.setAlpha(210)
            painter.setPen(
                QPen(
                    rail_col,
                    line_w,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.drawPath(edge_path)

        # 2. Tahsisli (Allocated) şampanya-altın parlayan bağlantı rayları
        if has_preset:
            alloc_path = self._allocated_edge_paths.get(tid)
            if alloc_path is not None and not alloc_path.isEmpty():
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(
                    QPen(
                        QColor(245, 184, 62, 108),
                        line_w * 2.35,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawPath(alloc_path)

                painter.setPen(
                    QPen(
                        QColor(30, 20, 8, 220),
                        line_w * 1.55,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawPath(alloc_path)

                painter.setPen(
                    QPen(
                        QColor("#F7DF94"),
                        line_w * 1.24,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawPath(alloc_path)

        # 3. Tek ağaç modunda tahsissiz düğüm üzerine gelindiğinde BFS en kısa yol önizlemesi
        hover_preview_nodes: set[int] = set()
        if (
            not self._overview_mode
            and self._hovered is not None
            and self._hovered[0] == tid
            and self._hovered[1] not in alloc_set
            and self._hovered[1] != graph.start_id
        ):
            p_nodes, p_path = self._get_hover_preview(graph, alloc_set, self._hovered[1])
            if p_nodes and not p_path.isEmpty():
                hover_preview_nodes = set(p_nodes)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(
                    QPen(
                        QColor(255, 214, 108, 130),
                        line_w * 1.16,
                        Qt.PenStyle.DashLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.drawPath(p_path)

        # 4. Düğümler (önceden daireye kırpılmış 76x76 ikonlar + resmi Precursor taş/altın çerçeveler)
        ordered_nodes = self._ordered_nodes.get(tid) or tuple(graph.nodes.values())
        for nd in ordered_nodes:
            fx, fy = float(nd.x), float(nd.y)
            is_sel = self._selected == (tid, nd.node_id)
            is_hov = self._hovered == (tid, nd.node_id)
            is_alloc = nd.node_id in alloc_set
            is_can = (not is_alloc) and (nd.node_id in can_alloc_set)
            is_rec = nd.node_id in rec_set
            is_srch = nd.node_id in search_set
            tier = self._node_tiers.get((tid, nd.node_id), "")
            is_trap = tier == "Trap"

            if nd.kind == "start":
                glow = QRadialGradient(QPointF(fx, fy), 128.0)
                glow.setColorAt(0.0, QColor(255, 174, 54, 185 if has_preset else 155))
                glow.setColorAt(0.55, QColor(218, 110, 24, 78))
                glow.setColorAt(1.0, QColor(0, 0, 0, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(fx, fy), 128.0, 128.0)

                start_pm = get_atlas_start_pixmap(tid)
                start_rect = QRectF(fx - 76.0, fy - 76.0, 152.0, 152.0)
                if not start_pm.isNull():
                    painter.drawPixmap(
                        start_rect,
                        start_pm,
                        QRectF(0.0, 0.0, float(start_pm.width()), float(start_pm.height())),
                    )
                else:
                    draw_atlas_tree_emblem(painter, start_rect, tid, active=True)

                if is_sel or is_hov:
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(QColor("#FFFDF5" if is_sel else "#FFE59E"), 7.5))
                    painter.drawEllipse(QPointF(fx, fy), 90.0, 90.0)
                continue

            frame_state = "active" if is_alloc else ("can" if is_can else "normal")
            act_ic, dim_ic = get_atlas_skill_icon_pair(nd.icon)
            ic_pm = act_ic if is_alloc else dim_ic

            if nd.kind in ("keystone", "choice"):
                icon_r = 73.0
                frame_rx, frame_ry = 111.0, 113.0
                base_r = 112.0
                if is_alloc:
                    halo = QRadialGradient(QPointF(fx, fy), 166.0)
                    halo.setColorAt(0.0, QColor(255, 208, 84, 132))
                    halo.setColorAt(0.6, QColor(225, 144, 34, 42))
                    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo)
                    painter.drawEllipse(QPointF(fx, fy), 166.0, 166.0)

                icon_rect = QRectF(fx - icon_r, fy - icon_r, icon_r * 2.0, icon_r * 2.0)
                if not ic_pm.isNull():
                    painter.drawPixmap(
                        icon_rect,
                        ic_pm,
                        QRectF(0.0, 0.0, float(ic_pm.width()), float(ic_pm.height())),
                    )
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor("#2E2312" if is_alloc else "#14110E"))
                    painter.drawEllipse(QPointF(fx, fy), icon_r, icon_r)

                frame_pm = get_atlas_frame_pixmap("keystone", frame_state)
                frame_rect = QRectF(fx - frame_rx, fy - frame_ry, frame_rx * 2.0, frame_ry * 2.0)
                if not frame_pm.isNull():
                    painter.drawPixmap(
                        frame_rect,
                        frame_pm,
                        QRectF(0.0, 0.0, float(frame_pm.width()), float(frame_pm.height())),
                    )
                else:
                    rim_c = QColor("#FFE48F" if is_alloc else ("#A88F5E" if is_can else "#5D5445"))
                    painter.setPen(QPen(rim_c, 14.0))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(fx, fy), 94.0, 94.0)

                # Çoktan Seçmeli (Choice) Keystone: merkez ikon açık kalır; 4 ana yön çentiği + sağ-alt [1]..[6] soket madalyonu
                if nd.is_choice:
                    tick_col = QColor("#F3CA63" if (is_alloc or is_sel) else "#B99952")
                    if not (is_alloc or is_sel):
                        tick_col.setAlpha(185)
                    painter.setPen(QPen(QColor("#140F08"), 2.5))
                    painter.setBrush(tick_col)
                    for deg in (0.0, 90.0, 180.0, 270.0):
                        ar = math.radians(deg)
                        tx = fx + 114.0 * math.cos(ar)
                        ty = fy + 114.0 * math.sin(ar)
                        painter.drawEllipse(QPointF(tx, ty), 7.0, 7.0)

                    soc_x = fx + 68.0
                    soc_y = fy + 68.0
                    soc_r = 30.0
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(0, 0, 0, 175))
                    painter.drawEllipse(QPointF(soc_x + 2.5, soc_y + 3.5), soc_r + 2.5, soc_r + 2.5)

                    soc_rim = QColor("#F3CA63" if (is_alloc or is_sel or not has_preset) else "#B9964B")
                    painter.setPen(QPen(soc_rim, 4.5))
                    painter.setBrush(QColor("#161109"))
                    painter.drawEllipse(QPointF(soc_x, soc_y), soc_r, soc_r)

                    if soc_r * zoom_hint >= 3.6:
                        opt_num = self._active_choices.get((tid, nd.node_id), 1)
                        num_font = QFont(self.font())
                        num_font.setPixelSize(33)
                        num_font.setBold(True)
                        painter.setFont(num_font)
                        painter.setPen(QColor("#FFF5D6"))
                        painter.drawText(
                            QRectF(soc_x - soc_r, soc_y - soc_r, soc_r * 2.0, soc_r * 2.0),
                            Qt.AlignmentFlag.AlignCenter,
                            str(opt_num),
                        )

            elif nd.kind == "notable":
                icon_r = 50.5
                frame_r = 78.0
                base_r = 78.0
                if is_alloc:
                    halo = QRadialGradient(QPointF(fx, fy), 116.0)
                    halo.setColorAt(0.0, QColor(255, 206, 86, 112))
                    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo)
                    painter.drawEllipse(QPointF(fx, fy), 116.0, 116.0)

                icon_rect = QRectF(fx - icon_r, fy - icon_r, icon_r * 2.0, icon_r * 2.0)
                if not ic_pm.isNull():
                    painter.drawPixmap(
                        icon_rect,
                        ic_pm,
                        QRectF(0.0, 0.0, float(ic_pm.width()), float(ic_pm.height())),
                    )
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor("#2D2212" if is_alloc else "#14110E"))
                    painter.drawEllipse(QPointF(fx, fy), icon_r, icon_r)

                frame_pm = get_atlas_frame_pixmap("notable", frame_state)
                frame_rect = QRectF(fx - frame_r, fy - frame_r, frame_r * 2.0, frame_r * 2.0)
                if not frame_pm.isNull():
                    painter.drawPixmap(
                        frame_rect,
                        frame_pm,
                        QRectF(0.0, 0.0, float(frame_pm.width()), float(frame_pm.height())),
                    )
                else:
                    rim_c = QColor("#FFE082" if is_alloc else ("#A58B5B" if is_can else "#5D5445"))
                    painter.setPen(QPen(rim_c, 10.5))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(fx, fy), 64.0, 64.0)

            else:
                icon_r = 35.0
                frame_r = 53.0
                base_r = 53.0
                if is_alloc:
                    halo = QRadialGradient(QPointF(fx, fy), 76.0)
                    halo.setColorAt(0.0, QColor(255, 204, 82, 85))
                    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo)
                    painter.drawEllipse(QPointF(fx, fy), 76.0, 76.0)

                icon_rect = QRectF(fx - icon_r, fy - icon_r, icon_r * 2.0, icon_r * 2.0)
                if not ic_pm.isNull():
                    painter.drawPixmap(
                        icon_rect,
                        ic_pm,
                        QRectF(0.0, 0.0, float(ic_pm.width()), float(ic_pm.height())),
                    )
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor("#2A2010" if is_alloc else "#13100D"))
                    painter.drawEllipse(QPointF(fx, fy), icon_r, icon_r)

                frame_pm = get_atlas_frame_pixmap("small", frame_state)
                frame_rect = QRectF(fx - frame_r, fy - frame_r, frame_r * 2.0, frame_r * 2.0)
                if not frame_pm.isNull():
                    painter.drawPixmap(
                        frame_rect,
                        frame_pm,
                        QRectF(0.0, 0.0, float(frame_pm.width()), float(frame_pm.height())),
                    )
                else:
                    rim_c = QColor("#FFD86B" if is_alloc else ("#9E8455" if is_can else "#564E40"))
                    painter.setPen(QPen(rim_c, 7.5))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(fx, fy), 44.0, 44.0)

            # Tuzak (Trap) kırmızı kesikli uyarı halkası
            if is_trap:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#F06A5C"), 7.0, Qt.PenStyle.DashLine))
                painter.drawEllipse(QPointF(fx, fy), base_r + 10.0, base_r + 10.0)

            # Serbest görünümde önerilen (Recommended) zarif altın halka
            if is_rec and not has_preset and not self._overview_mode:
                rec_c = QColor(accent if accent.isValid() else "#F3CA63")
                rec_c.setAlpha(155)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(243, 202, 99, 165), 6.0))
                painter.drawEllipse(QPointF(fx, fy), base_r + 9.0, base_r + 9.0)

            # Arama eşleşmesi zümrüt/camgöbeği çift vurgu halkası
            if is_srch:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(92, 224, 154, 130), 15.0))
                painter.drawEllipse(QPointF(fx, fy), base_r + 16.0, base_r + 16.0)
                painter.setPen(QPen(QColor("#6CE5FF"), 7.5))
                painter.drawEllipse(QPointF(fx, fy), base_r + 13.0, base_r + 13.0)

            # BFS en kısa yol hover önizleme halkası
            if nd.node_id in hover_preview_nodes and not is_hov:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(255, 214, 108, 135), 5.5))
                painter.drawEllipse(QPointF(fx, fy), base_r + 7.0, base_r + 7.0)

            # Seçili / hover keskin beyaz-altın dış halka (frame_r + 14.0)
            if is_sel or is_hov:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(255, 226, 154, 92), 15.0))
                painter.drawEllipse(QPointF(fx, fy), base_r + 14.0, base_r + 14.0)
                painter.setPen(QPen(QColor("#FFFDF5" if is_sel else "#FFE59E"), 7.5))
                painter.drawEllipse(QPointF(fx, fy), base_r + 14.0, base_r + 14.0)

    def _paint_start_pill(self, painter: QPainter, graph: AtlasTreeGraph, start_nd: AtlasGraphNode) -> None:
        tid = graph.tree_id
        anchor_wy = (
            max(float(start_nd.y), float(graph.bounds[3]))
            if self._overview_mode
            else float(start_nd.y)
        )
        sp = self._world_to_screen(float(start_nd.x), anchor_wy)
        is_active = (not self._overview_mode) or (tid == self._current_tree_id)
        compact_ov = self._overview_mode and self._zoom < 0.045
        label = graph.start_label or tid.title()
        if compact_ov:
            label = (
                "Core"
                if tid == "core"
                else label.replace("Atlas ", "").replace("Vaal ", "").replace(" Start", "")
            )

        font = QFont(self.font())
        font.setPointSize(7 if compact_ov else (8 if self._overview_mode else 9))
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        tw = fm.horizontalAdvance(label)
        th = fm.height()

        icon_sz = 0.0 if (not self._overview_mode or compact_ov) else 16.0
        pad_x = 5.0 if compact_ov else (8.0 if self._overview_mode else 10.0)
        pw = tw + pad_x * 2.0 + (icon_sz + 5.0 if icon_sz > 0 else 0.0)
        ph = max(th + (3.0 if compact_ov else 5.0), icon_sz + 4.0)

        medallion_screen_r = max(4.0 if compact_ov else 11.0, 76.0 * self._zoom)
        px = max(4.0, min(float(self.width()) - pw - 4.0, sp.x() - pw * 0.5))
        py = sp.y() + medallion_screen_r + (2.0 if compact_ov else 5.0)
        if py + ph > float(self.height()) - 4.0:
            py = max(4.0, sp.y() - medallion_screen_r - ph - 5.0)
        py = max(4.0, min(float(self.height()) - ph - 4.0, py))

        pill_rect = QRectF(px, py, pw, ph)
        border_col = QColor("#F3CA63" if is_active else "#78694C")
        bg_col = QColor(24, 19, 11, 238) if is_active else QColor(11, 10, 11, 226)
        painter.setPen(QPen(border_col, 1.5 if is_active else 1.0))
        painter.setBrush(bg_col)
        painter.drawRoundedRect(pill_rect, 5.0, 5.0)

        text_left = px + pad_x
        if icon_sz > 0:
            em_rect = QRectF(px + 6.0, py + (ph - icon_sz) * 0.5, icon_sz, icon_sz)
            draw_atlas_tree_emblem(painter, em_rect, tid, active=is_active)
            text_left = em_rect.right() + 5.0

        painter.setPen(QColor("#FFF3CE" if is_active else "#DFD7C6"))
        painter.drawText(
            QRectF(text_left, py, pw - (text_left - px) - pad_x + 2.0, ph),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            if icon_sz > 0
            else Qt.AlignmentFlag.AlignCenter,
            label,
        )

    def _paint_hover_tooltip(self, painter: QPainter, graph: AtlasTreeGraph, nd: AtlasGraphNode) -> None:
        sp = self._world_to_screen(float(nd.x), float(nd.y))
        tag_font = QFont(self.font())
        tag_font.setPointSize(8)
        tag_font.setBold(True)
        title_font = QFont(self.font())
        title_font.setPointSize(10)
        title_font.setBold(True)
        body_font = QFont(self.font())
        body_font.setPointSize(9)

        tid = graph.tree_id
        alloc_set = self._allocated_ids.get(tid, set())
        is_alloc = nd.node_id in alloc_set
        tier = self._node_tiers.get((tid, nd.node_id), "")
        kind_tag = "CHOICE KEYSTONE" if nd.is_choice else nd.kind.upper()
        if tier:
            tier_tag = "⚠ TRAP" if tier == "Trap" else f"TIER {tier}"
            header_tag = f"[{kind_tag} · {tier_tag}]"
        else:
            header_tag = f"[{kind_tag}]"

        if nd.kind != "start" and not is_alloc:
            bfs_nodes, _ = self._get_hover_preview(graph, alloc_set, nd.node_id)
            if bfs_nodes:
                header_tag = f"{header_tag} (+{len(bfs_nodes)} P)"

        title = nd.name or graph.start_label
        styled_lines: list[tuple[str, str]] = []
        for st in nd.stats[:4]:
            for sub in st.splitlines()[:2]:
                if sub.strip():
                    styled_lines.append((sub.strip(), "#E4DEC9"))

        if nd.is_choice:
            active_opt = self._active_choices.get((tid, nd.node_id), 1)
            for opt in nd.choices[:5]:
                is_act = opt.index == active_opt
                prefix = f"[{opt.index}] ★ " if is_act else f"[{opt.index}] "
                col = "#F7DF94" if is_act else "#B3AA96"
                styled_lines.append((f"{prefix}{opt.label}", col))
            if len(nd.choices) > 5:
                styled_lines.append((f"… +{len(nd.choices) - 5} more options", "#8E8778"))

        fm_tag = QFontMetrics(tag_font)
        fm_t = QFontMetrics(title_font)
        fm_b = QFontMetrics(body_font)

        icon_box = 32.0
        hdr_text_w = max(fm_tag.horizontalAdvance(header_tag), fm_t.horizontalAdvance(title))
        max_w = max(220.0, icon_box + 10.0 + hdr_text_w + 24.0)
        for ln, _c in styled_lines:
            max_w = max(max_w, min(425.0, float(fm_b.horizontalAdvance(ln) + 24)))
        box_w = min(430.0, float(max_w))
        line_h = fm_b.height() + 2
        hdr_h = 42.0
        box_h = hdr_h + (len(styled_lines) * line_h + 10.0 if styled_lines else 6.0)

        node_scr_r = max(14.0, self._node_frame_radius(nd) * self._zoom)
        bx = sp.x() + node_scr_r + 12.0
        by = sp.y() - box_h * 0.5
        if bx + box_w > self.width() - 6.0:
            bx = sp.x() - box_w - node_scr_r - 12.0
        bx = max(6.0, min(self.width() - box_w - 6.0, bx))
        by = max(6.0, min(self.height() - box_h - 6.0, by))

        border_hex = (
            "#F06A5C"
            if tier == "Trap"
            else ("#F3CA63" if (nd.is_choice or nd.kind in ("keystone", "choice") or is_alloc) else graph.accent)
        )
        box = QRectF(bx, by, box_w, box_h)
        painter.setPen(QPen(QColor(border_hex), 1.5))
        painter.setBrush(QColor(11, 10, 12, 248))
        painter.drawRoundedRect(box, 6.0, 6.0)

        # Sol üst 32x32 dairesel yetenek ikonu (veya başlangıç arması)
        ic_rect = QRectF(bx + 9.0, by + 6.0, icon_box, icon_box)
        if nd.kind == "start":
            draw_atlas_tree_emblem(painter, ic_rect, tid, active=True)
        else:
            act_ic, _ = get_atlas_skill_icon_pair(nd.icon)
            if not act_ic.isNull():
                painter.drawPixmap(
                    ic_rect,
                    act_ic,
                    QRectF(0.0, 0.0, float(act_ic.width()), float(act_ic.height())),
                )
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#221B11"))
                painter.drawEllipse(ic_rect)
            painter.setPen(QPen(QColor(border_hex), 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(ic_rect)

        tx_left = bx + 9.0 + icon_box + 9.0
        avail_hdr_w = max(40, int(box_w - (tx_left - bx) - 10.0))

        painter.setFont(tag_font)
        painter.setPen(QColor("#F06A5C" if tier == "Trap" else "#D6B265"))
        painter.drawText(
            QRectF(tx_left, by + 5.0, float(avail_hdr_w), 15.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            fm_tag.elidedText(header_tag, Qt.TextElideMode.ElideRight, avail_hdr_w),
        )

        painter.setFont(title_font)
        painter.setPen(QColor("#FFF3D6"))
        painter.drawText(
            QRectF(tx_left, by + 20.0, float(avail_hdr_w), 19.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            fm_t.elidedText(title, Qt.TextElideMode.ElideRight, avail_hdr_w),
        )

        if styled_lines:
            painter.setPen(QPen(QColor("#2E271C"), 1.0))
            painter.drawLine(QPointF(bx + 9.0, by + hdr_h), QPointF(bx + box_w - 9.0, by + hdr_h))

            painter.setFont(body_font)
            cur_y = by + hdr_h + 4.0
            for ln, col_hex in styled_lines:
                painter.setPen(QColor(col_hex))
                elided = fm_b.elidedText(ln, Qt.TextElideMode.ElideRight, int(box_w - 20.0))
                painter.drawText(
                    QRectF(bx + 10.0, cur_y, box_w - 20.0, line_h),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    elided,
                )
                cur_y += line_h


__all__ = [
    "AtlasTreeCanvas",
    "clear_atlas_art_cache",
    "draw_atlas_tree_emblem",
    "get_atlas_bg_pixmap",
    "get_atlas_btn_pixmap",
    "get_atlas_frame_pixmap",
    "get_atlas_skill_icon_pair",
    "get_atlas_start_pixmap",
    "make_atlas_tree_icon",
]

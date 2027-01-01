"""Path of Exile 2 Atlas Masters — Authentic Carved Dark-Stone & Antique-Bronze Tablet UI.

Implements the interactive 4x3 Master Skills Carved Stone Tablet (`Doryani's Science`,
`Hilda's Hunting`, `Jado's Spycraft`) with:
- Zero-loop C++ `QImage` 3-polarity luminance LUT + 2-scale bilinear bloom rune shaders
- Ornate antique-bronze pediment arch with `(i)` rules medallion, `Points: X (4)` ribbon, and Reset chip
- Left vertical Master portrait alcove (`156px`, auto-compacting to a `44px` top strip `< 720px`)
- Weathered basalt/limestone 4x3 carved stone slab with chiseled tier seams and `I..IV` numerals
- Right-edge mortised vertical Master crest tabs with `1..4` allocated point badges and `★` star
- Live carved-stone Detail Inspector drawer and 1-click `_MasterLoadoutCard` widgets
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import html
from pathlib import Path
import re
import sys
from typing import Any
import unicodedata

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..endgame_guide import AtlasMasterGuide, MasterGlyph, MasterLoadout, loc_text
from ..i18n import get_language, t

MAX_MASTER_POINTS: int = 4
_MASTER_ORDER: tuple[str, ...] = ("doryani", "hilda", "jado")
_ROMAN_TIERS: tuple[str, ...] = ("I", "II", "III", "IV")


@dataclass(frozen=True)
class MasterVisualTheme:
    """Empirical PoE 2 in-game material & emissive rune palette per Atlas Master."""

    master_id: str
    polarity: str  # "relief_glow" | "incised_rune_glow" | "lantern_void_glow"
    glow_core: str
    glow_mid: str
    glow_bloom: str
    lit_rim: str
    portrait_rim: str
    slab_tint: str
    badge_bg: str
    badge_border: str


MASTER_VISUAL_THEMES: dict[str, MasterVisualTheme] = {
    "doryani": MasterVisualTheme(
        master_id="doryani",
        polarity="relief_glow",
        glow_core="#FF3B28",
        glow_mid="#E51218",
        glow_bloom="#8F0B10",
        lit_rim="#B8A382",
        portrait_rim="#C91B1B",
        slab_tint="#2A1214",
        badge_bg="#2B1113",
        badge_border="#E53935",
    ),
    "hilda": MasterVisualTheme(
        master_id="hilda",
        polarity="incised_rune_glow",
        glow_core="#E6FAFF",
        glow_mid="#2CE2FF",
        glow_bloom="#1A75E8",
        lit_rim="#C8D9EC",
        portrait_rim="#22B8F0",
        slab_tint="#1D3F6E",
        badge_bg="#10283B",
        badge_border="#2CE2FF",
    ),
    "jado": MasterVisualTheme(
        master_id="jado",
        polarity="lantern_void_glow",
        glow_core="#FFF36B",
        glow_mid="#FFA826",
        glow_bloom="#D95B08",
        lit_rim="#E5C170",
        portrait_rim="#E09B2D",
        slab_tint="#2B2010",
        badge_bg="#2B200F",
        badge_border="#FFA826",
    ),
}


def _get_master_theme(master_id: str) -> MasterVisualTheme:
    return MASTER_VISUAL_THEMES.get(str(master_id or "").strip().lower(), MASTER_VISUAL_THEMES["doryani"])


def _tr(key: str, default_en: str, default_tr: str = "", **kwargs: Any) -> str:
    """Translates `key` via `i18n.t`, with resilient fallback if locale keys are still mid-flight."""
    res = t(key, **kwargs)
    if res != key:
        return res
    lang = str(get_language() or "tr").strip().lower()
    tmpl = (default_tr or default_en) if lang.startswith("tr") else default_en
    if kwargs:
        try:
            return tmpl.format(**kwargs)
        except Exception:
            return tmpl
    return tmpl


def _slugify_glyph(text: str) -> str:
    raw = unicodedata.normalize("NFKD", str(text or ""))
    ascii_only = "".join(ch for ch in raw if not unicodedata.combining(ch))
    # Remove parenthetical version annotations like "(1.0)" before slugifying
    ascii_only = re.sub(r"\([^)]*\)", " ", ascii_only)
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", ascii_only).strip("_").lower()
    return slug


def glyph_display_name(glyph: MasterGlyph) -> str:
    """Returns localized glyph name when optional `glyph.name_i18n` exists, else `glyph.name`."""
    i18n_val = getattr(glyph, "name_i18n", None)
    if isinstance(i18n_val, dict) and i18n_val:
        resolved = loc_text(i18n_val)
        if resolved.strip():
            return resolved.strip()
    return str(getattr(glyph, "name", "") or "").strip()


def resolve_loadout_glyph_ids(master: AtlasMasterGuide, loadout: MasterLoadout) -> tuple[str, ...]:
    """Resolves up to 4 canonical `glyph.id` tokens from `loadout.glyph_ids` or legacy `loadout.glyphs`."""
    by_id: dict[str, str] = {}
    by_name: dict[str, str] = {}
    by_slug: dict[str, str] = {}
    by_stem: dict[str, str] = {}

    for g in master.glyphs:
        by_id[g.id] = g.id
        by_id[g.id.strip().lower()] = g.id
        gname_low = g.name.strip().lower()
        if gname_low:
            by_name[gname_low] = g.id
        gslug = _slugify_glyph(g.name)
        if gslug:
            by_slug[gslug] = g.id
            by_stem[gslug.rstrip("s")] = g.id
        id_slug = _slugify_glyph(g.id)
        if id_slug:
            by_slug.setdefault(id_slug, g.id)
            by_stem.setdefault(id_slug.rstrip("s"), g.id)
        name_i18n = getattr(g, "name_i18n", None)
        if isinstance(name_i18n, dict):
            for loc_val in name_i18n.values():
                if isinstance(loc_val, str) and loc_val.strip():
                    by_name.setdefault(loc_val.strip().lower(), g.id)
                    lslug = _slugify_glyph(loc_val)
                    if lslug:
                        by_slug.setdefault(lslug, g.id)

    def _match_token(tok: Any) -> str | None:
        key = str(tok or "").strip()
        if not key:
            return None
        low = key.lower()
        slug = _slugify_glyph(key)
        stem = slug.rstrip("s")
        gid = (
            by_id.get(key)
            or by_id.get(low)
            or by_name.get(low)
            or (by_slug.get(slug) if slug else None)
            or (by_stem.get(stem) if stem else None)
        )
        if gid:
            return gid
        if slug:
            for g in master.glyphs:
                g_id_slug = _slugify_glyph(g.id)
                if slug in g_id_slug or (g_id_slug and g_id_slug in slug):
                    return g.id
        return None

    resolved: list[str] = []
    explicit_ids = getattr(loadout, "glyph_ids", None)
    token_groups: list[Sequence[Any]] = []
    if explicit_ids:
        token_groups.append(explicit_ids)
    legacy_glyphs = getattr(loadout, "glyphs", None)
    if legacy_glyphs:
        token_groups.append(legacy_glyphs)

    for group in token_groups:
        for tok in group:
            gid = _match_token(tok)
            if gid and gid not in resolved:
                resolved.append(gid)
            if len(resolved) >= MAX_MASTER_POINTS:
                return tuple(resolved)
        if resolved:
            break
    return tuple(resolved)


# ---------------------------------------------------------------------------
# Asset Resolution & Zero-Loop C++ QImage 3-Polarity Rune Glow Pipeline
# ---------------------------------------------------------------------------

_MASTER_LUTS: dict[str, tuple[list[int], list[int], list[int] | None]] | None = None
_GLYPH_PIXMAP_CACHE: dict[tuple[str, str], tuple[QPixmap, QPixmap]] = {}
_PORTRAIT_PIXMAP_CACHE: dict[str, QPixmap] = {}
_CREST_PIXMAP_CACHE: dict[str, QPixmap] = {}
_CREST_TINT_CACHE: dict[tuple[str, bool], QPixmap] = {}
_SLAB_TEXTURE_CACHE: dict[tuple[int, int], QPixmap] = {}
_NOISE_TILE_IMAGE: QImage | None = None


def clear_glyph_pixmap_cache() -> None:
    """Clears all cached glyph, portrait, crest, and stone-slab `QPixmap` buffers."""
    _GLYPH_PIXMAP_CACHE.clear()
    _PORTRAIT_PIXMAP_CACHE.clear()
    _CREST_PIXMAP_CACHE.clear()
    _CREST_TINT_CACHE.clear()
    _SLAB_TEXTURE_CACHE.clear()


def _resolve_master_asset_path(*rel_parts: str) -> Path | None:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "poe2_exalt_overlay" / "assets" / "masters" / Path(*rel_parts))
        candidates.append(Path(meipass) / "assets" / "masters" / Path(*rel_parts))
    pkg_root = Path(__file__).resolve().parent.parent  # poe2_exalt_overlay/
    candidates.append(pkg_root / "assets" / "masters" / Path(*rel_parts))
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _resolve_glyph_asset_path(glyph_id: str, glyph_name: str = "") -> Path | None:
    slugs: list[str] = []
    for raw in (glyph_id, _slugify_glyph(glyph_id), _slugify_glyph(glyph_name)):
        s = str(raw or "").strip().lower()
        if s and s not in slugs:
            slugs.append(s)
            if s.endswith("s") and s[:-1] not in slugs:
                slugs.append(s[:-1])
            elif f"{s}s" not in slugs:
                slugs.append(f"{s}s")
    for slug in slugs:
        found = _resolve_master_asset_path("glyphs", f"{slug}.png")
        if found is not None:
            return found
    return None


def _build_master_luts() -> dict[str, tuple[list[int], list[int], list[int] | None]]:
    """Precomputes 256-entry QRgb color tables once (< 0.1 ms, zero external dependencies)."""
    dor_core: list[int] = []
    dor_bloom: list[int] = []
    hil_core: list[int] = []
    hil_bloom: list[int] = []
    hil_stone: list[int] = []
    jad_core: list[int] = []
    jad_bloom: list[int] = []

    for y in range(256):
        # 1. Doryani (relief_glow): raised bright Vaal stone relief (Y > 54) -> blood crimson
        td = max(0.0, min(1.0, (y - 54.0) / 88.0)) ** 1.15
        dor_core.append(
            QColor(
                int(215 + 40 * td),
                int(14 + 48 * (td**2.2)),
                int(16 + 28 * (td**2.2)),
                int(min(255.0, td * 255.0 * 1.15)),
            ).rgba()
        )
        dor_bloom.append(QColor(235, 16, 18, int(min(255.0, td * 230.0))).rgba())

        # 2. Hilda (incised_rune_glow): carved dark rune grooves (Y < 78) -> electric cyan-blue
        th = max(0.0, min(1.0, (78.0 - y) / 48.0)) ** 1.10
        hil_core.append(
            QColor(
                int(55 + 190 * (th**1.6)),
                int(205 + 50 * th),
                255,
                int(min(255.0, th * 255.0 * 1.22)),
            ).rgba()
        )
        hil_bloom.append(QColor(36, 175, 255, int(min(255.0, th * 240.0))).rgba())
        hil_stone.append(
            QColor(
                int(min(255.0, y * 0.48 + 14.0)),
                int(min(255.0, y * 0.56 + 32.0)),
                int(min(255.0, y * 0.74 + 62.0)),
                255,
            ).rgba()
        )

        # 3. Jado (lantern_void_glow): dark recessed voids behind brass lattice (Y < 58) -> molten amber
        tj = max(0.0, min(1.0, (58.0 - y) / 42.0)) ** 1.05
        jad_core.append(
            QColor(
                255,
                int(152 + 98 * (tj**1.3)),
                int(22 + 95 * (tj**2.0)),
                int(min(255.0, tj * 255.0 * 1.25)),
            ).rgba()
        )
        jad_bloom.append(QColor(255, 140, 18, int(min(255.0, tj * 235.0))).rgba())

    return {
        "doryani": (dor_core, dor_bloom, None),
        "hilda": (hil_core, hil_bloom, hil_stone),
        "jado": (jad_core, jad_bloom, None),
    }


def _get_master_luts() -> dict[str, tuple[list[int], list[int], list[int] | None]]:
    global _MASTER_LUTS
    if _MASTER_LUTS is None:
        _MASTER_LUTS = _build_master_luts()
    return _MASTER_LUTS


def _make_octagon_polygon(w: float, h: float, inset_ratio: float, cut_ratio: float) -> QPolygonF:
    ins_x = w * inset_ratio
    ins_y = h * inset_ratio
    cut_x = w * cut_ratio
    cut_y = h * cut_ratio
    return QPolygonF(
        [
            QPointF(ins_x + cut_x, ins_y),
            QPointF(w - ins_x - cut_x, ins_y),
            QPointF(w - ins_x, ins_y + cut_y),
            QPointF(w - ins_x, h - ins_y - cut_y),
            QPointF(w - ins_x - cut_x, h - ins_y),
            QPointF(ins_x + cut_x, h - ins_y),
            QPointF(ins_x, h - ins_y - cut_y),
            QPointF(ins_x, ins_y + cut_y),
        ]
    )


def _build_feathered_window_mask(
    w: int,
    h: int,
    master_id: str,
    *,
    custom_inset: float | None = None,
) -> QImage:
    mask = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    mask.fill(Qt.GlobalColor.transparent)
    p = QPainter(mask)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 255))

    mid = str(master_id or "doryani").strip().lower()
    if mid == "jado" and custom_inset is None:
        p.drawPolygon(_make_octagon_polygon(float(w), float(h), 0.135, 0.12))
    else:
        if custom_inset is not None:
            inset_ratio = custom_inset
        elif mid == "hilda":
            inset_ratio = 0.155
        else:
            inset_ratio = 0.12
        ins_x = w * inset_ratio
        ins_y = h * inset_ratio
        rad = max(3.0, w * 0.038)
        p.drawRoundedRect(QRectF(ins_x, ins_y, w - 2.0 * ins_x, h - 2.0 * ins_y), rad, rad)
    p.end()

    down_w = max(8, w // 3)
    down_h = max(8, h // 3)
    feathered = mask.scaled(
        down_w,
        down_h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).scaled(
        w,
        h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    return feathered


def _apply_mask_in_place(layer: QImage, mask: QImage) -> None:
    p = QPainter(layer)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.drawImage(0, 0, mask)
    p.end()


def _lut_map_grayscale(gray: QImage, lut: list[int]) -> QImage:
    """Applies a 256-entry QRgb table to `gray` in C++ while keeping `gray` alive in local scope."""
    w = gray.width()
    h = gray.height()
    indexed = QImage(gray.constBits(), w, h, gray.bytesPerLine(), QImage.Format.Format_Indexed8)
    indexed.setColorTable(lut)
    # Convert immediately while `gray` owns the backing scanline buffer in this stack frame!
    owned = indexed.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    return owned


def _make_fallback_glyph_image(master_id: str, glyph_id: str) -> QImage:
    """Procedural carved-stone/brass tile matching each Master's luminance polarity if PNG is absent."""
    size = 124
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    seed = sum((idx + 1) * ord(ch) for idx, ch in enumerate(glyph_id or "rune"))
    mid = str(master_id or "doryani").strip().lower()

    if mid == "jado":
        # Octagonal antique-brass frame + raised filigree over dark cutout void (Y < 58)
        outer_oct = _make_octagon_polygon(float(size), float(size), 0.04, 0.13)
        inner_oct = _make_octagon_polygon(float(size), float(size), 0.14, 0.12)
        p.setPen(QPen(QColor(82, 66, 38), 2.0))
        p.setBrush(QColor(156, 128, 78))
        p.drawPolygon(outer_oct)
        p.setPen(QPen(QColor(196, 166, 106), 1.5))
        p.setBrush(QColor(18, 15, 12))
        p.drawPolygon(inner_oct)

        # Raised brass lattice ribs crossing the dark lantern void
        p.setPen(QPen(QColor(178, 148, 92), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        cx, cy = size * 0.5, size * 0.5
        p.drawEllipse(QPointF(cx, cy), 19.0, 24.0)
        angle_off = (seed % 5) * 0.35
        p.drawLine(QPointF(34, 38 + (seed % 9)), QPointF(90, 86 - (seed % 9)))
        p.drawLine(QPointF(90, 38 + (seed % 7)), QPointF(34, 86 - (seed % 7)))
        p.drawLine(QPointF(cx, 24 + angle_off), QPointF(cx, 100 - angle_off))
    elif mid == "hilda":
        # Segmented tan/slate stone block + incised dark rune grooves (Y < 78)
        p.setPen(QPen(QColor(46, 42, 36), 2.0))
        p.setBrush(QColor(112, 103, 90))
        p.drawRoundedRect(QRectF(5, 5, size - 10, size - 10), 5.0, 5.0)
        p.setPen(QPen(QColor(40, 36, 31), 2.2))
        p.setBrush(QColor(126, 117, 103))
        p.drawRoundedRect(QRectF(16, 16, size - 32, size - 32), 3.0, 3.0)

        # Dark carved Ezomyte hunting grooves
        p.setPen(QPen(QColor(22, 20, 18), 5.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = size * 0.5, size * 0.5
        r1 = 16.0 + (seed % 7)
        p.drawArc(QRectF(cx - 24, cy - 24, 48, 48), (seed % 6) * 280, 4100)
        p.drawEllipse(QPointF(cx, cy), r1 * 0.45, r1 * 0.45)
        p.drawLine(QPointF(cx - 18, cy + 16), QPointF(cx + 18, cy - 18))
    else:
        # Doryani: dark obsidian beveled block (Y < 54) + raised light Vaal stone relief (Y > 54)
        p.setPen(QPen(QColor(52, 49, 45), 2.0))
        p.setBrush(QColor(27, 26, 25))
        p.drawRoundedRect(QRectF(5, 5, size - 10, size - 10), 5.0, 5.0)
        p.setPen(QPen(QColor(16, 15, 14), 2.0))
        p.setBrush(QColor(22, 21, 20))
        p.drawRoundedRect(QRectF(14, 14, size - 28, size - 28), 4.0, 4.0)

        # Raised light-grey Vaal glyph relief
        p.setPen(QPen(QColor(164, 158, 146), 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(31, 33, 62, 54), 12.0, 12.0)
        p.drawLine(QPointF(34, 24), QPointF(90, 24))
        if seed % 2 == 0:
            p.drawLine(QPointF(44, 48), QPointF(80, 74))
            p.drawLine(QPointF(80, 48), QPointF(44, 74))
        else:
            p.drawEllipse(QPointF(62, 60), 12.0, 12.0)

    p.end()
    return img


def _render_glyph_pair(src: QImage, master_id: str) -> tuple[QPixmap, QPixmap]:
    """Renders `(unallocated_pixmap, allocated_glowing_pixmap)` via zero-loop C++ QImage LUT + bloom."""
    mid = str(master_id or "doryani").strip().lower()
    if mid not in MASTER_VISUAL_THEMES:
        mid = "doryani"
    theme = MASTER_VISUAL_THEMES[mid]
    core_lut, bloom_lut, stone_lut = _get_master_luts()[mid]

    base = src.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    w, h = base.width(), base.height()

    # 1. Unallocated weathered stone/brass state
    unalloc = base.copy()
    pu = QPainter(unalloc)
    pu.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    if mid == "hilda":
        # Settle bright tan stone into moody dark Ezomyte slate matching image_3.png
        pu.fillRect(0, 0, w, h, QColor(12, 13, 16, 68))
    elif mid == "jado":
        pu.fillRect(0, 0, w, h, QColor(12, 11, 10, 46))
    else:
        pu.fillRect(0, 0, w, h, QColor(10, 11, 14, 42))
    pu.end()

    # 2. Prepare opaque luminance input so transparent outer corners never false-trigger dark LUTs
    luma_backing = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    luma_backing.fill(QColor(0, 0, 0, 255) if mid == "doryani" else QColor(255, 255, 255, 255))
    pb = QPainter(luma_backing)
    pb.drawImage(0, 0, base)
    pb.end()
    gray = luma_backing.convertToFormat(QImage.Format.Format_Grayscale8)

    # 3. Build LUT layers in C++ (keeping `gray` alive throughout!)
    core_layer = _lut_map_grayscale(gray, core_lut)
    bloom_layer = _lut_map_grayscale(gray, bloom_lut)
    inner_mask = _build_feathered_window_mask(w, h, mid)
    _apply_mask_in_place(core_layer, inner_mask)
    _apply_mask_in_place(bloom_layer, inner_mask)

    # 4. Base stone preparation for the allocated tile
    alloc = base.copy()
    pa = QPainter(alloc)
    pa.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pa.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    if mid == "hilda" and stone_lut is not None:
        # Frosted moonlit silver rim wash on outer segmented border + cool sapphire-slate inner face
        pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        pa.fillRect(0, 0, w, h, QColor(175, 212, 255, 54))
        stone_face = _lut_map_grayscale(gray, stone_lut)
        stone_mask = _build_feathered_window_mask(w, h, mid, custom_inset=0.135)
        _apply_mask_in_place(stone_face, stone_mask)
        pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        pa.drawImage(0, 0, stone_face)
    elif mid == "doryani":
        # Deepen volcanic obsidian stone slightly for dramatic HDR crimson contrast
        pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        pa.fillRect(0, 0, w, h, QColor(10, 8, 8, 84))
    else:
        # Deepen recessed shadow behind Jado's warm backlit brass filigree
        pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        pa.fillRect(0, 0, w, h, QColor(12, 9, 6, 62))

    # 5. Two-scale C++ SIMD bilinear additive bloom + hot emissive core
    bloom_wide = bloom_layer.scaled(
        max(6, w // 6),
        max(6, h // 6),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).scaled(
        w,
        h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    bloom_mid = bloom_layer.scaled(
        max(10, w // 3),
        max(10, h // 3),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).scaled(
        w,
        h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )

    pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    pa.drawImage(0, 0, bloom_wide)
    pa.drawImage(0, 0, bloom_mid)

    pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    pa.drawImage(0, 0, core_layer)

    # 6. Illuminated outer chiseled rim catch-light matching image_2.png & image_3.png
    rim_col = QColor(theme.lit_rim)
    rim_col.setAlpha(138 if mid == "hilda" else 112)
    pa.setPen(QPen(rim_col, max(1.4, w * 0.016)))
    pa.setBrush(Qt.BrushStyle.NoBrush)
    if mid == "jado":
        pa.drawPolygon(_make_octagon_polygon(float(w), float(h), 0.055, 0.125))
    else:
        ins = w * 0.055
        pa.drawRoundedRect(QRectF(ins, ins, w - 2.0 * ins, h - 2.0 * ins), 4.0, 4.0)

    # 7. Strictly clip back to the chiseled stone silhouette alpha of `base`
    pa.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    pa.drawImage(0, 0, base)
    pa.end()

    # Ensure `gray` survived past every `constBits()` conversion
    _ = gray.width()
    return QPixmap.fromImage(unalloc), QPixmap.fromImage(alloc)


def get_glyph_state_pixmaps(
    master_id: str,
    glyph_id: str,
    glyph_name: str = "",
) -> tuple[QPixmap, QPixmap]:
    """Returns cached `(unallocated_pixmap, allocated_glowing_pixmap)` for `(master_id, glyph_id)`."""
    mid = str(master_id or "doryani").strip().lower()
    gid = str(glyph_id or "").strip()
    cache_key = (mid, gid)
    cached = _GLYPH_PIXMAP_CACHE.get(cache_key)
    if cached is not None and not cached[0].isNull() and not cached[1].isNull():
        return cached

    src_img: QImage | None = None
    asset_path = _resolve_glyph_asset_path(gid, glyph_name)
    if asset_path is not None:
        loaded = QImage(str(asset_path))
        if not loaded.isNull():
            src_img = loaded
    if src_img is None:
        src_img = _make_fallback_glyph_image(mid, gid)

    pair = _render_glyph_pair(src_img, mid)
    _GLYPH_PIXMAP_CACHE[cache_key] = pair
    return pair


def _make_fallback_portrait_pixmap(master_id: str) -> QPixmap:
    w, h = 220, 500
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    theme = _get_master_theme(master_id)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 0, 0, h)
    grad.setColorAt(0.0, QColor("#121113"))
    grad.setColorAt(0.45, QColor(theme.slab_tint))
    grad.setColorAt(1.0, QColor("#09090B"))
    p.fillRect(0, 0, w, h, grad)

    glow = QRadialGradient(QPointF(w * 0.5, h * 0.34), w * 0.62)
    c_mid = QColor(theme.portrait_rim)
    c_mid.setAlpha(95)
    glow.setColorAt(0.0, c_mid)
    glow.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(0, 0, w, h, glow)

    # Stylized gothic archway & Master silhouette
    p.setPen(QPen(QColor("#5C4E35"), 2.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(14, 18, w - 28, h - 36), 70.0, 70.0)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(14, 14, 16, 220))
    p.drawEllipse(QPointF(w * 0.5, h * 0.27), 28.0, 34.0)
    cloak = QPainterPath()
    cloak.moveTo(w * 0.24, h * 0.94)
    cloak.quadTo(w * 0.30, h * 0.36, w * 0.50, h * 0.34)
    cloak.quadTo(w * 0.70, h * 0.36, w * 0.76, h * 0.94)
    cloak.closeSubpath()
    p.drawPath(cloak)
    p.end()
    return QPixmap.fromImage(img)


def get_master_portrait_pixmap(master_id: str) -> QPixmap:
    """Returns cached full-body portrait `QPixmap` for `master_id` (`doryani`, `hilda`, `jado`)."""
    mid = str(master_id or "doryani").strip().lower()
    cached = _PORTRAIT_PIXMAP_CACHE.get(mid)
    if cached is not None and not cached.isNull():
        return cached

    path = _resolve_master_asset_path(f"portrait_{mid}.png")
    if path is not None:
        pm = QPixmap(str(path))
        if not pm.isNull():
            _PORTRAIT_PIXMAP_CACHE[mid] = pm
            return pm

    pm = _make_fallback_portrait_pixmap(mid)
    _PORTRAIT_PIXMAP_CACHE[mid] = pm
    return pm


def _make_fallback_crest_pixmap(master_id: str) -> QPixmap:
    size = 128
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 18, 0, size - 18)
    grad.setColorAt(0.0, QColor("#FFF0B8"))
    grad.setColorAt(0.55, QColor("#D9B25F"))
    grad.setColorAt(1.0, QColor("#8F6D2E"))

    p.setPen(QPen(QColor("#2A1F0D"), 3.2))
    p.setBrush(QBrush(grad))
    mid = str(master_id or "doryani").strip().lower()
    cx, cy = size * 0.5, size * 0.5
    path = QPainterPath()
    if mid == "jado":
        # Horned Djinn crest
        path.moveTo(cx, cy - 22)
        path.cubicTo(cx + 16, cy - 48, cx + 38, cy - 36, cx + 24, cy - 4)
        path.lineTo(cx + 18, cy + 34)
        path.lineTo(cx, cy + 44)
        path.lineTo(cx - 18, cy + 34)
        path.lineTo(cx - 24, cy - 4)
        path.cubicTo(cx - 38, cy - 36, cx - 16, cy - 48, cx, cy - 22)
    elif mid == "hilda":
        # Coiled Ezomyte fangs crest
        path.addEllipse(QPointF(cx, cy - 6), 28.0, 22.0)
        path.moveTo(cx - 22, cy + 12)
        path.lineTo(cx - 12, cy + 38)
        path.lineTo(cx - 2, cy + 16)
        path.moveTo(cx + 22, cy + 12)
        path.lineTo(cx + 12, cy + 38)
        path.lineTo(cx + 2, cy + 16)
    else:
        # Winged Vaal mask crest
        path.addRoundedRect(QRectF(cx - 20, cy - 24, 40, 44), 10.0, 10.0)
        path.addRoundedRect(QRectF(cx - 44, cy - 10, 22, 16), 5.0, 5.0)
        path.addRoundedRect(QRectF(cx + 22, cy - 10, 22, 16), 5.0, 5.0)
    p.drawPath(path)
    p.end()
    return QPixmap.fromImage(img)


def get_master_crest_pixmap(master_id: str) -> QPixmap:
    """Returns cached metallic crest emblem `QPixmap` for `master_id` (`doryani`, `hilda`, `jado`)."""
    mid = str(master_id or "doryani").strip().lower()
    cached = _CREST_PIXMAP_CACHE.get(mid)
    if cached is not None and not cached.isNull():
        return cached

    path = _resolve_master_asset_path(f"crest_{mid}.png")
    if path is not None:
        pm = QPixmap(str(path))
        if not pm.isNull():
            _CREST_PIXMAP_CACHE[mid] = pm
            return pm

    pm = _make_fallback_crest_pixmap(mid)
    _CREST_PIXMAP_CACHE[mid] = pm
    return pm


def _get_styled_crest_pixmap(master_id: str, *, active: bool) -> QPixmap:
    """Returns warm gleaming champagne-gold crest when active, or cool stone-pewter crest when inactive."""
    mid = str(master_id or "doryani").strip().lower()
    key = (mid, active)
    cached = _CREST_TINT_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached

    base_pm = get_master_crest_pixmap(mid)
    src = base_pm.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    w, h = src.width(), src.height()

    if active:
        out = src.copy()
        p = QPainter(out)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        p.fillRect(0, 0, w, h, QColor(255, 228, 152, 34))
        p.end()
    else:
        # Desaturate to cool weathered pewter-silver matching inactive tabs 2 & 3 in image_2.png
        gray = src.convertToFormat(QImage.Format.Format_Grayscale8)
        out = gray.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(out)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        p.fillRect(0, 0, w, h, QColor(214, 206, 190, 65))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, src)
        p.end()

    pm = QPixmap.fromImage(out)
    _CREST_TINT_CACHE[key] = pm
    return pm


def _get_noise_tile_image() -> QImage:
    """Builds a tiny deterministic 48x48 stone-grain QImage once (< 0.15 ms) for organic slab mottling."""
    global _NOISE_TILE_IMAGE
    if _NOISE_TILE_IMAGE is not None:
        return _NOISE_TILE_IMAGE
    side = 48
    buf = bytes(
        (
            108
            + ((((x * 73856093) ^ (y * 19349663) ^ ((x + y) * 83492791)) >> 11) & 0x3F)
            - 32
        )
        for y in range(side)
        for x in range(side)
    )
    raw = QImage(buf, side, side, side, QImage.Format.Format_Grayscale8)
    _NOISE_TILE_IMAGE = raw.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    return _NOISE_TILE_IMAGE


def _get_weathered_slab_pixmap(w: int, h: int) -> QPixmap:
    """Returns a cached weathered basalt/limestone background slab QPixmap for `(w, h)`."""
    w = max(16, w)
    h = max(16, h)
    # Quantize cache dimensions slightly to avoid churning during interactive window drag
    qw = ((w + 7) // 8) * 8
    qh = ((h + 7) // 8) * 8
    cached = _SLAB_TEXTURE_CACHE.get((qw, qh))
    if cached is not None and not cached.isNull():
        return cached

    img = QImage(qw, qh, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # Radial weathered stone base (#2C2A26 center -> #171614 outer shadow vignette)
    rad = QRadialGradient(QPointF(qw * 0.48, qh * 0.46), max(qw, qh) * 0.72)
    rad.setColorAt(0.0, QColor("#2D2B27"))
    rad.setColorAt(0.62, QColor("#23211E"))
    rad.setColorAt(1.0, QColor("#151413"))
    p.fillRect(0, 0, qw, qh, rad)

    # Multi-scale smooth basalt mottling from the cached 48x48 stone grain buffer
    noise = _get_noise_tile_image()
    coarse = noise.scaled(
        qw,
        qh,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    p.setOpacity(0.11)
    p.drawImage(0, 0, coarse)

    fine = noise.scaled(
        max(24, qw // 2),
        max(24, qh // 2),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    p.setOpacity(0.06)
    p.drawTiledPixmap(0, 0, qw, qh, QPixmap.fromImage(fine))
    p.setOpacity(1.0)
    p.end()

    if len(_SLAB_TEXTURE_CACHE) > 24:
        _SLAB_TEXTURE_CACHE.clear()
    pm = QPixmap.fromImage(img)
    _SLAB_TEXTURE_CACHE[(qw, qh)] = pm
    return pm


# ---------------------------------------------------------------------------
# Zero-Overflow Layout Primitives (Immune to 1.75x Windows Font Inflation)
# ---------------------------------------------------------------------------


class _WrapLabel(QLabel):
    """Word-wrapping QLabel that preserves `heightForWidth` while contributing `0px` to `minWidth`."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setMinimumWidth(0)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def heightForWidth(self, width: int) -> int:
        h = super().heightForWidth(width)
        return (h + 3) if h > 0 else h

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(0, max(0, sh.height()))

    def sizeHint(self) -> QSize:
        sh = super().sizeHint()
        return QSize(min(sh.width(), 200), sh.height() + 3)


class _ShrinkSafePushButton(QPushButton):
    """QPushButton that renders at full natural `sizeHint()` width when room permits, never inflating minWidth."""

    def __init__(self, text: str = "", *, min_hint_cap: int = 44, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._min_hint_cap = min_hint_cap
        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(min(self._min_hint_cap, sh.width()), sh.height())


class _ElideLabel(QWidget):
    """Single-line paint widget that contributes `0px` to `minWidth` and elides cleanly with `…`."""

    def __init__(
        self,
        *,
        color: str = "#EDE3CC",
        pixel_size: int = 11,
        bold: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._prefix_star: str = ""
        self._text: str = ""
        self._color = QColor(color)
        self._pixel_size = pixel_size
        self._bold = bold
        self.setMinimumWidth(0)
        self.setFixedHeight(pixel_size + 6)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def set_content(self, text: str, *, prefix_star: str = "") -> None:
        self._text = str(text or "").strip()
        self._prefix_star = str(prefix_star or "").strip()
        full = f"{self._prefix_star} · {self._text}" if (self._prefix_star and self._text) else (self._prefix_star or self._text)
        self.setToolTip(full)
        self.update()

    def text(self) -> str:
        if self._prefix_star and self._text:
            return f"{self._prefix_star} · {self._text}"
        return self._prefix_star or self._text

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        font = p.font()
        font.setPixelSize(self._pixel_size)
        font.setBold(self._bold)
        p.setFont(font)
        fm = p.fontMetrics()

        avail = max(10, self.width() - 2)
        x = 0
        cy_rect = QRect(0, 0, self.width(), self.height())

        if self._prefix_star:
            star_str = f"{self._prefix_star} · " if self._text else self._prefix_star
            star_w = fm.horizontalAdvance(star_str)
            if star_w < avail - 24:
                p.setPen(QColor("#FFD86B"))
                p.drawText(QRect(0, 0, star_w, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, star_str)
                x += star_w
                avail -= star_w
            else:
                elided_all = fm.elidedText(f"{star_str}{self._text}", Qt.TextElideMode.ElideRight, avail)
                p.setPen(QColor("#FFD86B"))
                p.drawText(cy_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_all)
                p.end()
                return

        if self._text and avail > 4:
            elided = fm.elidedText(self._text, Qt.TextElideMode.ElideRight, avail)
            p.setPen(self._color)
            p.drawText(QRect(x, 0, avail, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        p.end()


class _PedimentTitleLabel(QWidget):
    """Centered PoE 2 engraved header title that drops parenthetical subtitle when narrow & never clips."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_title: str = ""
        self._short_title: str = ""
        self._is_recommended: bool = False
        self.setMinimumWidth(0)
        self.setFixedHeight(21)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def set_title(self, raw_title: str, *, is_recommended: bool) -> None:
        clean = str(raw_title or "").strip()
        self._full_title = clean.upper()
        if "(" in clean:
            base = clean.split("(", 1)[0].strip()
            self._short_title = (base or clean).upper()
        else:
            self._short_title = self._full_title
        self._is_recommended = bool(is_recommended)
        self.setToolTip(clean)
        self.update()

    def text(self) -> str:
        prefix = "★ " if self._is_recommended else ""
        return f"{prefix}{self._full_title}"

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        font = p.font()
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.ExtraBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.9)
        p.setFont(font)
        fm = p.fontMetrics()

        full_avail = max(16, self.width() - 32)
        avail = max(16, self.width() - 6)
        star_str = "★ " if self._is_recommended else ""
        star_w = fm.horizontalAdvance(star_str) if star_str else 0

        candidate = self._full_title
        if star_w + fm.horizontalAdvance(candidate) > full_avail and self._short_title:
            candidate = self._short_title
        if star_w + fm.horizontalAdvance(candidate) > avail:
            candidate = fm.elidedText(candidate, Qt.TextElideMode.ElideRight, max(12, avail - star_w))

        txt_w = fm.horizontalAdvance(candidate)
        total_w = star_w + txt_w
        start_x = max(2, (self.width() - total_w) // 2)
        h = self.height()

        if star_str:
            s_rect = QRect(start_x, 0, star_w + 2, h)
            p.setPen(QColor("#080706"))
            p.drawText(s_rect.translated(1, 1), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, star_str)
            p.setPen(QColor("#FFD86B"))
            p.drawText(s_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, star_str)

        t_rect = QRect(start_x + star_w, 0, txt_w + 4, h)
        p.setPen(QColor("#080706"))
        p.drawText(t_rect.translated(1, 1), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, candidate)
        p.setPen(QColor("#EAE0C8"))
        p.drawText(t_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, candidate)
        p.end()


# ---------------------------------------------------------------------------
# Custom PoE 2 Carved-Stone & Antique-Bronze Subcomponents
# ---------------------------------------------------------------------------


class _MasterRulesInfoButton(QPushButton):
    """Top-left `26x26` circular antique-bronze `(i)` rules medallion matching `image_2.png`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none; padding: 0px;")
        self.refresh_tooltip()

    def sizeHint(self) -> QSize:
        return QSize(26, 26)

    def minimumSizeHint(self) -> QSize:
        return QSize(26, 26)

    def refresh_tooltip(self) -> None:
        title = html.escape(
            _tr(
                "dash.endgame.masters.banner_title",
                "Atlas Masters — Key 1.0 Rules",
                "Atlas Ustaları — Kritik 1.0 Kuralları",
            )
        )
        body = html.escape(
            _tr(
                "dash.endgame.masters.banner_body",
                "ONLY 1 Master is active at a time (Doryani, Hilda, or Jado). Switching Masters & glyphs is FREE anytime before opening a map. You can mix any 4 glyphs across unlocked rows!",
                "Aynı anda YALNIZCA 1 Usta aktiftir (Doryani, Hilda veya Jado). Harita açmadan önce Usta ve glif değişimi ÜCRETSİZDİR. Açtığın satırlardan istediğin herhangi 4 glifi karıştırabilirsin!",
            )
        )
        self.setToolTip(
            f"<div style='min-width:250px;'>"
            f"<b style='color:#F3CA63;'>{title}</b><br/>"
            f"<span style='color:#E4EAF5;'>{body}</span>"
            f"</div>"
        )

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        hovered = self.underMouse()
        pressed = self.isDown()

        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        # Outer dark recess ring
        p.setPen(QPen(QColor("#090807"), 1.5))
        grad = QRadialGradient(rect.center() - QPointF(2.0, 3.0), rect.width() * 0.65)
        if pressed:
            grad.setColorAt(0.0, QColor("#221C13"))
            grad.setColorAt(1.0, QColor("#12100C"))
        elif hovered:
            grad.setColorAt(0.0, QColor("#3A3020"))
            grad.setColorAt(1.0, QColor("#1B1710"))
        else:
            grad.setColorAt(0.0, QColor("#2B2418"))
            grad.setColorAt(1.0, QColor("#15120E"))
        p.setBrush(grad)
        p.drawEllipse(rect)

        # Double antique-bronze chiseled bezel
        rim_outer = QColor("#F3CA63") if hovered else QColor("#A58855")
        p.setPen(QPen(rim_outer, 1.35))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect.adjusted(0.8, 0.8, -0.8, -0.8))

        p.setPen(QPen(QColor(255, 236, 185, 70 if hovered else 42), 1.0))
        p.drawArc(rect.adjusted(2.2, 2.2, -2.2, -2.2), 35 * 16, 120 * 16)

        # Engraved serif "i"
        font = QFont("Georgia", 11)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#080706"))
        p.drawText(rect.translated(0.6, 0.8), Qt.AlignmentFlag.AlignCenter, "i")
        p.setPen(QColor("#FFF4D4") if hovered else QColor("#E7DAC0"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "i")
        p.end()


class _GlyphTileButton(QPushButton):
    """Square carved-stone glyph socket (`72x72` desktop / `64x64` compact) with left + right click."""

    right_clicked = Signal(str)

    def __init__(
        self,
        master_id: str,
        glyph: MasterGlyph,
        *,
        compact: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.master_id: str = str(master_id or "doryani").strip().lower()
        self.glyph: MasterGlyph = glyph
        self.glyph_id: str = glyph.id
        self.is_allocated: bool = False
        self.is_selected: bool = False
        self.is_recommended: bool = bool(glyph.recommended)
        self.is_search_match: bool = False
        self.dimmed_by_search: bool = False
        self._allocated_total: int = 0
        self._compact: bool = compact
        self._right_pressed: bool = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none; padding: 0px;")
        self._apply_fixed_tile_size()
        self.refresh_tooltip()

    def _apply_fixed_tile_size(self) -> None:
        side = 64 if self._compact else 72
        self.setFixedSize(side, side)

    def sizeHint(self) -> QSize:
        side = 64 if self._compact else 72
        return QSize(side, side)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set_compact_mode(self, compact: bool) -> None:
        if self._compact != bool(compact):
            self._compact = bool(compact)
            self._apply_fixed_tile_size()
            self.update()

    def set_tile_state(
        self,
        *,
        master_id: str,
        glyph: MasterGlyph,
        allocated: bool,
        selected: bool,
        allocated_total: int,
        search_match: bool = False,
        dimmed_by_search: bool = False,
    ) -> None:
        self.master_id = str(master_id or "doryani").strip().lower()
        self.glyph = glyph
        self.glyph_id = glyph.id
        self.is_recommended = bool(glyph.recommended)
        self.is_allocated = bool(allocated)
        self.is_selected = bool(selected)
        self._allocated_total = int(allocated_total)
        self.is_search_match = bool(search_match)
        self.dimmed_by_search = bool(dimmed_by_search)
        self.refresh_tooltip()
        self.update()

    def refresh_tooltip(self) -> None:
        theme = _get_master_theme(self.master_id)
        disp_name = html.escape(glyph_display_name(self.glyph))
        raw_en_name = html.escape(self.glyph.name)
        title_str = f"T{self.glyph.row} · {disp_name}"
        if disp_name.lower() != raw_en_name.lower() and raw_en_name:
            title_str += f" <span style='color:#9AA3B5;font-weight:400;'>({raw_en_name})</span>"

        badges: list[str] = []
        if self.is_recommended:
            rec_lbl = html.escape(_tr("dash.endgame.recommended_badge", "★ RECOMMENDED", "★ ÖNERİLEN"))
            badges.append(
                f"<span style='color:#FFD86B;font-weight:700;'>[{rec_lbl}]</span>"
            )
        if self.is_allocated:
            act_lbl = html.escape(
                _tr(
                    "dash.endgame.masters.allocated_fmt",
                    "{used}/4 Active",
                    "{used}/4 Aktif",
                    used=self._allocated_total,
                )
            )
            badges.append(
                f"<span style='color:{theme.glow_core};font-weight:700;'>[✓ {act_lbl}]</span>"
            )
        badge_html = (" " + " ".join(badges)) if badges else ""

        eff_html = html.escape(loc_text(self.glyph.effect))
        tip_clean = loc_text(self.glyph.tip).lstrip("★☆• ").strip()
        tip_html = (
            f"<br/><span style='color:#F8D476;'>★ {html.escape(tip_clean)}</span>"
            if tip_clean
            else ""
        )
        hint_html = html.escape(
            _tr(
                "dash.endgame.masters.tip_click_hint",
                "Left-click: Toggle point & inspect · Right-click: Remove point",
                "Sol tık: Puan ver/kaldır ve incele · Sağ tık: Puanı kaldır",
            )
        )
        self.setToolTip(
            f"<div style='min-width:245px;'>"
            f"<b style='color:#F3CA63;'>{title_str}</b>{badge_html}<br/>"
            f"<span style='color:#E6ECF8;'>{eff_html}</span>"
            f"{tip_html}<br/>"
            f"<i style='color:#9DA7BE;font-size:10px;'>{hint_html}</i>"
            f"</div>"
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._right_pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            was_pressed = self._right_pressed
            self._right_pressed = False
            event.accept()
            if was_pressed and self.rect().contains(event.position().toPoint()):
                self.right_clicked.emit(self.glyph_id)
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())
        hovered = self.underMouse()
        theme = _get_master_theme(self.master_id)

        # 1. Ambient radial rune spill cast onto surrounding stone socket when allocated
        if self.is_allocated:
            spill = QRadialGradient(QPointF(w * 0.5, h * 0.5), w * 0.56)
            c_glow = QColor(theme.glow_mid)
            c_glow.setAlpha(122 if hovered else 92)
            c_edge = QColor(theme.glow_bloom)
            c_edge.setAlpha(0)
            spill.setColorAt(0.0, c_glow)
            spill.setColorAt(0.68, QColor(c_glow.red(), c_glow.green(), c_glow.blue(), 46))
            spill.setColorAt(1.0, c_edge)
            p.fillRect(QRectF(0.0, 0.0, w, h), spill)

        # 2. Recessed obsidian stone socket well (2px sunken trench + bottom-right limestone catch-light)
        socket_rect = QRectF(2.0, 2.0, w - 4.0, h - 4.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(8, 8, 9, 232))
        p.drawRoundedRect(socket_rect, 4.0, 4.0)

        p.setPen(QPen(QColor(4, 4, 5, 230), 1.2))
        p.drawLine(QPointF(3.0, 2.5), QPointF(w - 3.0, 2.5))
        p.drawLine(QPointF(2.5, 3.0), QPointF(2.5, h - 3.0))

        catch_col = QColor(theme.glow_mid) if self.is_allocated else QColor("#433F38")
        if self.is_allocated:
            catch_col.setAlpha(120)
        p.setPen(QPen(catch_col, 1.0))
        p.drawLine(QPointF(3.5, h - 2.2), QPointF(w - 2.2, h - 2.2))
        p.drawLine(QPointF(w - 2.2, 3.5), QPointF(w - 2.2, h - 2.2))

        # 3. Glyph stone/brass icon pixmap (unallocated vs glowing allocated)
        unalloc_pm, alloc_pm = get_glyph_state_pixmaps(self.master_id, self.glyph_id, self.glyph.name)
        pm = alloc_pm if self.is_allocated else unalloc_pm
        icon_rect = QRectF(3.0, 3.0, w - 6.0, h - 6.0)
        if self.dimmed_by_search:
            p.setOpacity(0.45)
        p.drawPixmap(icon_rect.toRect(), pm)
        p.setOpacity(1.0)

        # 4. Hover warm bronze illumination
        if hovered:
            p.setPen(QPen(QColor("#A88D5B"), 1.15))
            p.setBrush(QColor(255, 240, 210, 22))
            p.drawRoundedRect(socket_rect.adjusted(0.5, 0.5, -0.5, -0.5), 4.0, 4.0)

        # 5. Search-match emerald highlight ring
        if self.is_search_match:
            p.setPen(QPen(QColor("#5CE09A"), 1.7))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(1.2, 1.2, w - 2.4, h - 2.4), 4.5, 4.5)

        # 6. Inspected / Selected champagne-gold ring + 4 L-shaped corner brackets
        if self.is_selected:
            ring_col = QColor(theme.glow_core) if self.is_allocated else QColor("#F3CA63")
            ring_col.setAlpha(225)
            sel_rect = QRectF(1.2, 1.2, w - 2.4, h - 2.4)
            p.setPen(QPen(ring_col, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(sel_rect, 4.0, 4.0)

            brk_pen = QPen(QColor("#FFF3D1"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap)
            p.setPen(brk_pen)
            arm = 6.5
            x0, y0, x1, y1 = 1.2, 1.2, w - 1.2, h - 1.2
            # Top-left
            p.drawLine(QPointF(x0, y0 + arm), QPointF(x0, y0))
            p.drawLine(QPointF(x0, y0), QPointF(x0 + arm, y0))
            # Top-right
            p.drawLine(QPointF(x1 - arm, y0), QPointF(x1, y0))
            p.drawLine(QPointF(x1, y0), QPointF(x1, y0 + arm))
            # Bottom-left
            p.drawLine(QPointF(x0, y1 - arm), QPointF(x0, y1))
            p.drawLine(QPointF(x0, y1), QPointF(x0 + arm, y1))
            # Bottom-right
            p.drawLine(QPointF(x1 - arm, y1), QPointF(x1, y1))
            p.drawLine(QPointF(x1, y1 - arm), QPointF(x1, y1))

        # 7. Top-right `★` recommended corner badge (high-contrast obsidian & antique gold)
        if self.is_recommended:
            b_side = 14.0 if self._compact else 15.0
            b_rect = QRectF(w - b_side - 2.5, 2.5, b_side, b_side)
            p.setPen(QPen(QColor("#C89B3C"), 1.1))
            p.setBrush(QColor(20, 16, 10, 232))
            p.drawRoundedRect(b_rect, 3.5, 3.5)

            s_font = p.font()
            s_font.setPixelSize(10 if self._compact else 11)
            s_font.setBold(True)
            p.setFont(s_font)
            p.setPen(QColor("#FFD86B"))
            p.drawText(b_rect.adjusted(0.0, -0.5, 0.0, 0.0), Qt.AlignmentFlag.AlignCenter, "★")

        p.end()


class _MasterCrestTabButton(QPushButton):
    """Right-edge mortised vertical Master crest tab (`52x56` desktop / `46x50` compact)."""

    def __init__(self, master_id: str, *, compact: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.master_id: str = str(master_id or "doryani").strip().lower()
        self.is_active_master: bool = False
        self.allocated_count: int = 0
        self.is_recommended: bool = False
        self._master_name: str = self.master_id.capitalize()
        self._priority_badge: str = ""
        self._role_text: str = ""
        self._rec_reason: str = ""
        self._compact: bool = compact

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none; padding: 0px;")
        self._apply_fixed_tab_size()
        self.refresh_tooltip()

    def _apply_fixed_tab_size(self) -> None:
        if self._compact:
            self.setFixedSize(46, 50)
        else:
            self.setFixedSize(52, 56)

    def sizeHint(self) -> QSize:
        return QSize(46, 50) if self._compact else QSize(52, 56)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set_compact_mode(self, compact: bool) -> None:
        if self._compact != bool(compact):
            self._compact = bool(compact)
            self._apply_fixed_tab_size()
            self.update()

    def set_tab_state(
        self,
        *,
        active: bool,
        allocated_count: int,
        recommended: bool,
        master_name: str = "",
        priority_badge: str = "",
        role_text: str = "",
        rec_reason: str = "",
    ) -> None:
        self.is_active_master = bool(active)
        self.allocated_count = max(0, min(MAX_MASTER_POINTS, int(allocated_count)))
        self.is_recommended = bool(recommended)
        if master_name:
            self._master_name = master_name
        if priority_badge:
            self._priority_badge = priority_badge
        if role_text:
            self._role_text = role_text
        self._rec_reason = rec_reason
        self.refresh_tooltip()
        self.update()

    def refresh_tooltip(self) -> None:
        theme = _get_master_theme(self.master_id)
        name_html = html.escape(self._master_name)
        alloc_html = html.escape(
            _tr(
                "dash.endgame.masters.allocated_fmt",
                "{used}/4 Active",
                "{used}/4 Aktif",
                used=self.allocated_count,
            )
        )
        lines = [
            f"<b style='color:#F3CA63;font-size:12px;'>{name_html}</b> "
            f"<span style='color:{theme.glow_core};font-weight:700;'>({alloc_html})</span>"
        ]
        if self._priority_badge:
            lines.append(f"<span style='color:#D9C9A3;font-weight:600;'>{html.escape(self._priority_badge)}</span>")
        if self.is_recommended:
            rec_badge = html.escape(
                _tr(
                    "dash.endgame.masters.rec_master_badge",
                    "★ RECOMMENDED MASTER",
                    "★ ÖNERİLEN USTA",
                )
            )
            reason = f" — {html.escape(self._rec_reason)}" if self._rec_reason.strip() else ""
            lines.append(f"<span style='color:#FFD86B;font-weight:700;'>{rec_badge}</span><span style='color:#F5E6BE;'>{reason}</span>")
        if self._role_text:
            lines.append(f"<span style='color:#DCE4F2;'>{html.escape(self._role_text)}</span>")
        self.setToolTip("<div style='min-width:235px;'>" + "<br/>".join(lines) + "</div>")

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())
        hovered = self.underMouse()
        theme = _get_master_theme(self.master_id)

        if self.is_active_master:
            # Protrudes full width, left border open & seamlessly merged into _StoneTabletBodyFrame!
            tab_rect = QRectF(0.0, 1.0, w - 1.5, h - 2.0)
            path = QPainterPath()
            r = 4.5
            path.moveTo(0.0, tab_rect.top())
            path.lineTo(tab_rect.right() - r, tab_rect.top())
            path.quadTo(tab_rect.right(), tab_rect.top(), tab_rect.right(), tab_rect.top() + r)
            path.lineTo(tab_rect.right(), tab_rect.bottom() - r)
            path.quadTo(tab_rect.right(), tab_rect.bottom(), tab_rect.right() - r, tab_rect.bottom())
            path.lineTo(0.0, tab_rect.bottom())
            path.closeSubpath()

            bg_grad = QLinearGradient(0.0, tab_rect.top(), w, tab_rect.bottom())
            bg_grad.setColorAt(0.0, QColor("#25231F"))
            bg_grad.setColorAt(0.55, QColor("#2B261E"))
            bg_grad.setColorAt(1.0, QColor("#1D1A15"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg_grad)
            p.drawPath(path)

            # Subtle master-colored + warm gold radial glow behind active crest
            crest_glow = QRadialGradient(QPointF(w * 0.48, h * 0.5), w * 0.48)
            cg = QColor(theme.portrait_rim)
            cg.setAlpha(68)
            crest_glow.setColorAt(0.0, QColor(243, 202, 99, 70))
            crest_glow.setColorAt(0.55, cg)
            crest_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(crest_glow)
            p.drawPath(path)

            # Open-left illuminated golden-bronze border (top, right, bottom only)
            border_path = QPainterPath()
            border_path.moveTo(0.0, tab_rect.top())
            border_path.lineTo(tab_rect.right() - r, tab_rect.top())
            border_path.quadTo(tab_rect.right(), tab_rect.top(), tab_rect.right(), tab_rect.top() + r)
            border_path.lineTo(tab_rect.right(), tab_rect.bottom() - r)
            border_path.quadTo(tab_rect.right(), tab_rect.bottom(), tab_rect.right() - r, tab_rect.bottom())
            border_path.lineTo(0.0, tab_rect.bottom())

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#D6B164"), 1.8))
            p.drawPath(border_path)

            # Inner subtle antique bevel
            p.setPen(QPen(QColor(255, 238, 190, 62), 1.0))
            p.drawLine(QPointF(1.0, tab_rect.top() + 2.0), QPointF(tab_rect.right() - 4.0, tab_rect.top() + 2.0))

            crest_side = 34 if self._compact else 38
            crest_cx = w * 0.48
        else:
            # Recessed 4px narrower on the right, dark stone fill mortised behind tablet edge
            tab_rect = QRectF(0.0, 2.0, w - 5.0, h - 4.0)
            path = QPainterPath()
            r = 4.0
            path.moveTo(0.0, tab_rect.top())
            path.lineTo(tab_rect.right() - r, tab_rect.top())
            path.quadTo(tab_rect.right(), tab_rect.top(), tab_rect.right(), tab_rect.top() + r)
            path.lineTo(tab_rect.right(), tab_rect.bottom() - r)
            path.quadTo(tab_rect.right(), tab_rect.bottom(), tab_rect.right() - r, tab_rect.bottom())
            path.lineTo(0.0, tab_rect.bottom())
            path.closeSubpath()

            bg_grad = QLinearGradient(0.0, 0.0, tab_rect.right(), 0.0)
            bg_grad.setColorAt(0.0, QColor("#0D0D0C"))
            bg_grad.setColorAt(0.18, QColor("#211E1A") if hovered else QColor("#181715"))
            bg_grad.setColorAt(1.0, QColor("#1B1915") if hovered else QColor("#141312"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg_grad)
            p.drawPath(path)

            border_col = QColor("#8D764E") if hovered else QColor("#4C463B")
            p.setPen(QPen(border_col, 1.3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

            crest_side = 29 if self._compact else 33
            crest_cx = tab_rect.width() * 0.48

        # Crest metallic emblem
        crest_pm = _get_styled_crest_pixmap(self.master_id, active=self.is_active_master or hovered)
        crest_rect = QRectF(
            crest_cx - crest_side * 0.5,
            (h - crest_side) * 0.5,
            float(crest_side),
            float(crest_side),
        )
        if not self.is_active_master and not hovered:
            p.setOpacity(0.84)
        p.drawPixmap(crest_rect.toRect(), crest_pm)
        p.setOpacity(1.0)

        right_edge = tab_rect.right()

        # Top-right allocated point count badge ("1..4") directly matching image_2.png!
        if self.allocated_count > 0:
            badge_w = 13.0 if self._compact else 14.0
            badge_h = 13.0 if self._compact else 14.0
            b_rect = QRectF(right_edge - badge_w - 2.5, tab_rect.top() + 2.5, badge_w, badge_h)
            p.setPen(QPen(QColor("#5C503C"), 0.9))
            p.setBrush(QColor(10, 10, 12, 218))
            p.drawRoundedRect(b_rect, 3.0, 3.0)

            c_font = p.font()
            c_font.setPixelSize(10)
            c_font.setBold(True)
            p.setFont(c_font)
            p.setPen(QColor("#050506"))
            p.drawText(b_rect.translated(0.6, 0.6), Qt.AlignmentFlag.AlignCenter, str(self.allocated_count))
            p.setPen(QColor("#FFF8E7"))
            p.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, str(self.allocated_count))

        # Recommended Master gold `★` indicator (bottom-right so it never collides with top-right 1..4)
        if self.is_recommended:
            s_side = 12.5 if self._compact else 13.5
            s_rect = QRectF(right_edge - s_side - 2.5, tab_rect.bottom() - s_side - 2.2, s_side, s_side)
            p.setPen(QPen(QColor("#B58932"), 0.9))
            p.setBrush(QColor(18, 14, 8, 222))
            p.drawRoundedRect(s_rect, 3.0, 3.0)

            st_font = p.font()
            st_font.setPixelSize(9 if self._compact else 10)
            st_font.setBold(True)
            p.setFont(st_font)
            p.setPen(QColor("#FFD86B"))
            p.drawText(s_rect.adjusted(0.0, -0.5, 0.0, 0.0), Qt.AlignmentFlag.AlignCenter, "★")

        p.end()


class _MiniGlyphSocketCluster(QWidget):
    """Compact horizontal strip of `16x16` glowing Master glyph thumbnails inside `_MasterLoadoutCard`."""

    def __init__(
        self,
        master_id: str,
        glyphs: Sequence[MasterGlyph],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._master_id = str(master_id or "doryani").strip().lower()
        self._glyphs = list(glyphs[:MAX_MASTER_POINTS])
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        count = max(1, len(self._glyphs))
        width = count * 18 + max(0, count - 1) * 3
        self.setFixedSize(width, 18)

    def set_glyphs(self, master_id: str, glyphs: Sequence[MasterGlyph]) -> None:
        self._master_id = str(master_id or "doryani").strip().lower()
        self._glyphs = list(glyphs[:MAX_MASTER_POINTS])
        count = max(1, len(self._glyphs))
        self.setFixedSize(count * 18 + max(0, count - 1) * 3, 18)
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        if not self._glyphs:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        theme = _get_master_theme(self._master_id)
        rim = QColor(theme.glow_mid)
        rim.setAlpha(170)

        x = 0.0
        for g in self._glyphs:
            box = QRectF(x, 0.0, 18.0, 18.0)
            p.setPen(QPen(rim, 1.0))
            p.setBrush(QColor("#0D0D0F"))
            p.drawRoundedRect(box, 2.5, 2.5)
            _unalloc, alloc_pm = get_glyph_state_pixmaps(self._master_id, g.id, g.name)
            p.drawPixmap(QRect(int(x) + 1, 1, 16, 16), alloc_pm)
            x += 21.0
        p.end()


class _MasterLoadoutCard(QPushButton):
    """1-click clickable Recommended 4-Glyph Loadout card with mini `16x16` icons & zero width inflation."""

    loadout_selected = Signal(tuple)

    def __init__(
        self,
        master: AtlasMasterGuide,
        loadout: MasterLoadout,
        allocated_ids: Iterable[str] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.master: AtlasMasterGuide = master
        self.loadout: MasterLoadout = loadout
        self.glyph_ids: tuple[str, ...] = resolve_loadout_glyph_ids(master, loadout)
        self.is_active_loadout: bool = False
        self._allocated_set: set[str] = set(allocated_ids)

        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none; padding: 0px; text-align: left;")
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(9, 7, 9, 7)
        lay.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self._title_lbl = _WrapLabel()
        self._title_lbl.setTextFormat(Qt.TextFormat.RichText)
        self._title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        top_row.addWidget(self._title_lbl, 1)

        self._status_pill = QLabel()
        self._status_pill.setMinimumWidth(0)
        self._status_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._status_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        top_row.addWidget(self._status_pill, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top_row)

        chain_row = QHBoxLayout()
        chain_row.setContentsMargins(0, 0, 0, 0)
        chain_row.setSpacing(7)

        glyph_by_id = {g.id: g for g in master.glyphs}
        resolved_glyphs = [glyph_by_id[gid] for gid in self.glyph_ids if gid in glyph_by_id]
        self._mini_cluster = _MiniGlyphSocketCluster(master.id, resolved_glyphs)
        chain_row.addWidget(self._mini_cluster, 0, Qt.AlignmentFlag.AlignVCenter)

        self._chain_lbl = _WrapLabel()
        self._chain_lbl.setTextFormat(Qt.TextFormat.RichText)
        self._chain_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        chain_row.addWidget(self._chain_lbl, 1)
        lay.addLayout(chain_row)

        self.clicked.connect(self._emit_loadout_selected)
        self._sync_card_content()

    def _emit_loadout_selected(self) -> None:
        self.loadout_selected.emit(self.glyph_ids)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        lay = self.layout()
        if lay is not None and lay.hasHeightForWidth():
            return max(48, lay.totalHeightForWidth(max(120, width)))
        return super().heightForWidth(width)

    def minimumSizeHint(self) -> QSize:
        lay = self.layout()
        min_h = lay.totalMinimumSize().height() if lay is not None else 50
        return QSize(0, max(48, min_h))

    def sizeHint(self) -> QSize:
        lay = self.layout()
        sh_h = lay.totalSizeHint().height() if lay is not None else 56
        return QSize(220, max(52, sh_h))

    def set_allocated_ids(self, allocated_ids: Iterable[str]) -> None:
        self._allocated_set = {str(x) for x in allocated_ids if str(x)}
        self._sync_card_content()

    def retranslate_ui(self) -> None:
        self._sync_card_content()

    def _sync_card_content(self) -> None:
        theme = _get_master_theme(self.master.id)
        target_set = set(self.glyph_ids)
        self.is_active_loadout = bool(target_set) and (target_set == self._allocated_set)

        title_txt = html.escape(loc_text(self.loadout.title))
        title_fg = "#E9FFF2" if self.is_active_loadout else "#F3EAD6"
        self._title_lbl.setText(f"<span style='color:#F3CA63;'>⚡</span> <b>{title_txt}</b>")
        self._title_lbl.setStyleSheet(
            f"color:{title_fg}; font-size:11px; background:transparent; border:none;"
        )

        if self.is_active_loadout:
            pill_txt = _tr("dash.endgame.masters.loadout_active", "✓ Active Loadout", "✓ Aktif Dizilim")
            self._status_pill.setText(pill_txt)
            self._status_pill.setStyleSheet(
                "color:#6FF0AE; background:#132E22; border:1px solid #48C786;"
                " border-radius:4px; padding:1px 6px; font-size:10px; font-weight:700;"
            )
        else:
            apply_txt = _tr("dash.endgame.masters.loadout_apply", "Load to Tablet", "Tahtaya Yükle")
            pts_suffix = f" ({len(self.glyph_ids)}P)" if self.glyph_ids else ""
            self._status_pill.setText(f"{apply_txt}{pts_suffix}")
            self._status_pill.setStyleSheet(
                "color:#F8D476; background:#241E13; border:1px solid #A88234;"
                " border-radius:4px; padding:1px 6px; font-size:10px; font-weight:700;"
            )

        glyph_by_id = {g.id: g for g in self.master.glyphs}
        parts: list[str] = []
        tooltip_rows: list[str] = []
        for gid in self.glyph_ids:
            g = glyph_by_id.get(gid)
            if g is not None:
                gname = html.escape(glyph_display_name(g))
                parts.append(
                    f"<span style='color:{theme.glow_core};font-weight:700;'>T{g.row}</span> "
                    f"<span style='color:#DFD5C0;'>{gname}</span>"
                )
                tooltip_rows.append(
                    f"• <b style='color:{theme.glow_core};'>T{g.row} {gname}:</b> "
                    f"<span style='color:#DCE4F2;'>{html.escape(loc_text(g.effect))}</span>"
                )
        if not parts:
            for raw_tok in getattr(self.loadout, "glyphs", ()):
                parts.append(f"<span style='color:#DFD5C0;'>{html.escape(str(raw_tok))}</span>")

        sep = " <span style='color:#7C705B;font-weight:700;'>+</span> "
        self._chain_lbl.setText(sep.join(parts))
        self._chain_lbl.setStyleSheet("font-size:10px; background:transparent; border:none;")

        if tooltip_rows:
            summary_raw = loc_text(getattr(self.loadout, "summary", None) or "").strip()
            summary_html = (
                f"<span style='color:#C6D3EB;'>{html.escape(summary_raw)}</span><br/>"
                if summary_raw
                else ""
            )
            self.setToolTip(
                f"<div style='min-width:255px;'>"
                f"<b style='color:#F3CA63;'>⚡ {title_txt}</b><br/>"
                f"{summary_html}"
                + "<br/>".join(tooltip_rows)
                + "</div>"
            )
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        hovered = self.underMouse()
        pressed = self.isDown()
        theme = _get_master_theme(self.master.id)

        rect = QRectF(0.8, 0.8, self.width() - 1.6, self.height() - 1.6)
        grad = QLinearGradient(0.0, 0.0, 0.0, rect.height())
        if self.is_active_loadout:
            grad.setColorAt(0.0, QColor("#1A3327") if hovered else QColor("#152920"))
            grad.setColorAt(1.0, QColor("#102018"))
            border_col = QColor("#66E6A3") if hovered else QColor("#45B87D")
            accent_bar = QColor("#5CE09A")
        else:
            if pressed:
                grad.setColorAt(0.0, QColor("#181511"))
                grad.setColorAt(1.0, QColor("#12100D"))
            elif hovered:
                grad.setColorAt(0.0, QColor("#28231B"))
                grad.setColorAt(1.0, QColor("#1B1813"))
            else:
                grad.setColorAt(0.0, QColor("#1E1B16"))
                grad.setColorAt(1.0, QColor("#151310"))
            border_col = QColor("#D4AF63") if hovered else QColor("#6E5A36")
            accent_bar = QColor(theme.glow_mid)

        p.setPen(QPen(border_col, 1.25))
        p.setBrush(grad)
        p.drawRoundedRect(rect, 6.0, 6.0)

        # Left 3px chiseled Master/emerald accent spine
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent_bar)
        p.drawRoundedRect(QRectF(1.5, 4.0, 2.6, max(6.0, self.height() - 8.0)), 1.3, 1.3)
        p.end()


# ---------------------------------------------------------------------------
# Internal Stone Tablet Sections (Pediment Arch, Portrait Alcove, 4x3 Slab, Inspector)
# ---------------------------------------------------------------------------


class _HeaderPedimentArch(QWidget):
    """Ornate PoE 2 dark-iron & antique-bronze pediment arch (`52px` tall) with Acanthus flourishes."""

    def __init__(
        self,
        rules_btn: _MasterRulesInfoButton,
        reset_btn: QPushButton,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedHeight(52)
        self.setMinimumWidth(0)
        self._master_id: str = "doryani"
        self._flash_phase: int = 0

        root = QHBoxLayout(self)
        root.setContentsMargins(9, 4, 9, 5)
        root.setSpacing(6)

        root.addWidget(rules_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        center_col = QVBoxLayout()
        center_col.setContentsMargins(0, 0, 0, 0)
        center_col.setSpacing(1)

        self.title_lbl = _PedimentTitleLabel()
        center_col.addWidget(self.title_lbl)

        self.points_lbl = QLabel()
        self.points_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.points_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.points_lbl.setMinimumWidth(0)
        self.points_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.points_lbl.setFixedHeight(19)
        self.points_lbl.setStyleSheet("font-size:11px; background:transparent; border:none;")
        center_col.addWidget(self.points_lbl)

        root.addLayout(center_col, 1)
        root.addWidget(reset_btn, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_flash_phase(self, phase: int) -> None:
        self._flash_phase = phase
        self.update()

    def update_header(
        self,
        *,
        master_id: str,
        master_title: str,
        is_recommended: bool,
        allocated_count: int,
    ) -> None:
        self._master_id = master_id
        theme = _get_master_theme(master_id)
        self.title_lbl.set_title(master_title, is_recommended=is_recommended)

        used = max(0, min(MAX_MASTER_POINTS, int(allocated_count)))
        rem = MAX_MASTER_POINTS - used
        raw_pts = _tr(
            "dash.endgame.masters.points_fmt",
            "Points: {rem} (4)",
            "Points: {rem} (4)",
            rem=rem,
        )
        raw_alloc = _tr(
            "dash.endgame.masters.allocated_fmt",
            "{used}/4 Active",
            "{used}/4 Aktif",
            used=used,
        )

        if ":" in raw_pts:
            lbl_part, val_part = raw_pts.split(":", 1)
            val_esc = html.escape(val_part.strip())
            # Emphasize remaining number vs `(4)` cap matching image_2.png
            val_styled = re.sub(
                r"\((\d+)\)",
                r"<span style='color:#857C6D;'>(\1)</span>",
                f"<b style='color:#F7F1E3;'>{val_esc}</b>",
            )
            pts_html = f"<span style='color:#BFB49E;'>{html.escape(lbl_part)}:</span> {val_styled}"
        else:
            pts_html = f"<b style='color:#F7F1E3;'>{html.escape(raw_pts)}</b>"

        alloc_col = "#FF8B7B" if (self._flash_phase % 2 == 1) else theme.glow_core
        self.points_lbl.setText(
            f"{pts_html} <span style='color:#6E6658;'>·</span> "
            f"<span style='color:{alloc_col};font-weight:700;'>{html.escape(raw_alloc)}</span>"
        )
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)

        # Pediment arch dark iron & bronze gradient
        grad = QLinearGradient(0.0, 0.0, 0.0, h)
        grad.setColorAt(0.0, QColor("#25211B"))
        grad.setColorAt(0.54, QColor("#191714"))
        grad.setColorAt(1.0, QColor("#12110F"))
        p.setPen(QPen(QColor("#856E46"), 1.35))
        p.setBrush(grad)
        p.drawRoundedRect(rect, 5.0, 5.0)

        # Top center antique-gold pediment highlight bar (middle 62%)
        cx = w * 0.5
        span = w * 0.31
        hi_grad = QLinearGradient(cx - span, 0.0, cx + span, 0.0)
        hi_grad.setColorAt(0.0, QColor(169, 140, 90, 0))
        hi_grad.setColorAt(0.5, QColor(225, 190, 120, 195))
        hi_grad.setColorAt(1.0, QColor(169, 140, 90, 0))
        p.setPen(QPen(QBrush(hi_grad), 1.6))
        p.drawLine(QPointF(cx - span, 2.0), QPointF(cx + span, 2.0))

        # Recessed lower bronze ribbon behind `Points: 0 (4)` (y = 28..47)
        rib_w = min(w - 84.0, max(120.0, w * 0.64))
        rib_rect = QRectF(cx - rib_w * 0.5, 27.5, rib_w, 19.5)
        flashing = (self._flash_phase % 2) == 1
        if flashing:
            p.setPen(QPen(QColor("#FF6B4A"), 1.35))
            p.setBrush(QColor(88, 20, 22, 225))
        else:
            p.setPen(QPen(QColor("#4C4232"), 1.0))
            p.setBrush(QColor(11, 10, 9, 205))
        p.drawRoundedRect(rib_rect, 4.0, 4.0)

        # Symmetrical Acanthus scrollwork flourishes flanking the lower Points ribbon
        if w >= 290.0:
            scroll_pen = QPen(QColor(178, 146, 92, 130), 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(scroll_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for sign in (-1.0, 1.0):
                ax = cx + sign * (rib_w * 0.5 + 7.0)
                ay = 36.5
                fl = QPainterPath()
                fl.moveTo(ax - sign * 5.0, ay + 6.5)
                fl.cubicTo(ax + sign * 7.0, ay + 7.0, ax + sign * 11.0, ay - 6.0, ax + sign * 2.5, ay - 7.5)
                fl.cubicTo(ax - sign * 2.5, ay - 8.0, ax - sign * 3.0, ay - 2.0, ax + sign * 1.5, ay - 2.0)
                p.drawPath(fl)

        p.end()


class _MasterPortraitAlcove(QWidget):
    """Left `156px` recessed obsidian Master portrait alcove matching `image_2.png` & `image_3.png`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._master_id: str = "doryani"
        self.setFixedWidth(156)
        self.setMinimumHeight(310)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def set_master_id(self, master_id: str, tooltip_text: str = "") -> None:
        self._master_id = str(master_id or "doryani").strip().lower()
        if tooltip_text:
            self.setToolTip(tooltip_text)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(156, 336)

    def minimumSizeHint(self) -> QSize:
        return QSize(156, 310)

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())
        theme = _get_master_theme(self._master_id)

        # Deep sunken obsidian molding
        outer = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        p.setPen(QPen(QColor("#060607"), 1.6))
        p.setBrush(QColor("#0B0B0D"))
        p.drawRoundedRect(outer, 3.5, 3.5)

        inner = outer.adjusted(3.0, 3.0, -3.0, -3.0)
        clip = QPainterPath()
        clip.addRoundedRect(inner, 2.5, 2.5)
        p.save()
        p.setClipPath(clip)

        # Aspect-fill ("cover") smooth scaling biased toward top-center (y_offset = 10%) so head/headdress never crops
        pm = get_master_portrait_pixmap(self._master_id)
        if not pm.isNull():
            iw = max(1, int(round(inner.width())))
            ih = max(1, int(round(inner.height())))
            scaled = pm.scaled(
                iw,
                ih,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = max(0, (scaled.width() - iw) // 2)
            sy = max(0, int((scaled.height() - ih) * 0.10))
            p.drawPixmap(inner.toRect(), scaled, QRect(sx, sy, iw, ih))

        # Atmospheric top & bottom dark stone vignette
        vig = QLinearGradient(0.0, inner.top(), 0.0, inner.bottom())
        vig.setColorAt(0.0, QColor(7, 7, 9, 130))
        vig.setColorAt(0.16, QColor(7, 7, 9, 0))
        vig.setColorAt(0.74, QColor(7, 7, 9, 0))
        vig.setColorAt(1.0, QColor(7, 7, 9, 215))
        p.fillRect(inner, vig)

        # Directional master-colored inner edge wash
        rim_c = QColor(theme.portrait_rim)
        side_wash = QLinearGradient(inner.left(), 0.0, inner.right(), 0.0)
        side_wash.setColorAt(0.0, QColor(rim_c.red(), rim_c.green(), rim_c.blue(), 46))
        side_wash.setColorAt(0.22, QColor(0, 0, 0, 0))
        side_wash.setColorAt(0.78, QColor(0, 0, 0, 0))
        side_wash.setColorAt(1.0, QColor(rim_c.red(), rim_c.green(), rim_c.blue(), 38))
        p.fillRect(inner, side_wash)
        p.restore()

        # Chiseled stone lip + inner master-colored ambient rim glow
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#484238"), 1.1))
        p.drawRoundedRect(outer.adjusted(1.3, 1.3, -1.3, -1.3), 3.0, 3.0)

        rim_pen_c = QColor(theme.portrait_rim)
        rim_pen_c.setAlpha(115)
        p.setPen(QPen(rim_pen_c, 1.0))
        p.drawRoundedRect(inner, 2.5, 2.5)
        p.end()


class _CompactPortraitAvatar(QWidget):
    """`34x34` head-and-shoulders crop of `portrait_{master_id}.png` for `< 720px` compact mode."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._master_id: str = "doryani"
        self.setFixedSize(34, 34)

    def set_master_id(self, master_id: str) -> None:
        self._master_id = str(master_id or "doryani").strip().lower()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        theme = _get_master_theme(self._master_id)
        box = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        clip = QPainterPath()
        clip.addRoundedRect(box, 4.5, 4.5)
        p.save()
        p.setClipPath(clip)

        pm = get_master_portrait_pixmap(self._master_id)
        if not pm.isNull():
            pw, ph = pm.width(), pm.height()
            crop_side = min(pw, ph)
            crop_y = min(max(0, ph - crop_side), int(ph * 0.04))
            crop_x = max(0, (pw - crop_side) // 2)
            head_crop = pm.copy(QRect(crop_x, crop_y, crop_side, crop_side)).scaled(
                32,
                32,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap(box.toRect(), head_crop)
        p.restore()

        rim = QColor(theme.portrait_rim)
        rim.setAlpha(185)
        p.setPen(QPen(rim, 1.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box, 4.5, 4.5)
        p.end()


class _CompactPortraitStrip(QFrame):
    """`44px`-tall horizontal portrait strip shown only when `compact_portrait_mode` is True (`< 720px`)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(44)
        self.setMinimumWidth(0)
        self._master_id: str = "doryani"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(7, 4, 7, 4)
        lay.setSpacing(8)

        self.avatar = _CompactPortraitAvatar()
        lay.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignVCenter)

        txt_col = QVBoxLayout()
        txt_col.setContentsMargins(0, 0, 0, 0)
        txt_col.setSpacing(1)

        self.role_lbl = _ElideLabel(color="#E7DCC3", pixel_size=11, bold=True)
        txt_col.addWidget(self.role_lbl)

        self.sub_lbl = _ElideLabel(color="#BFB5A0", pixel_size=10, bold=False)
        txt_col.addWidget(self.sub_lbl)

        lay.addLayout(txt_col, 1)

    def update_strip(
        self,
        *,
        master_id: str,
        priority_badge: str,
        role_text: str,
        is_recommended: bool,
    ) -> None:
        self._master_id = master_id
        self.avatar.set_master_id(master_id)
        rec_prefix = ""
        if is_recommended:
            rec_prefix = _tr(
                "dash.endgame.masters.rec_master_badge",
                "★ RECOMMENDED MASTER",
                "★ ÖNERİLEN USTA",
            )
        self.role_lbl.set_content(priority_badge, prefix_star=rec_prefix)
        self.sub_lbl.set_content(role_text)
        self.setToolTip(f"{priority_badge}\n{role_text}".strip())
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme = _get_master_theme(self._master_id)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        grad = QLinearGradient(0.0, 0.0, self.width(), 0.0)
        c_tint = QColor(theme.slab_tint)
        c_tint.setAlpha(185)
        grad.setColorAt(0.0, c_tint)
        grad.setColorAt(0.65, QColor("#181614"))
        grad.setColorAt(1.0, QColor("#141311"))
        p.setPen(QPen(QColor("#4D4538"), 1.0))
        p.setBrush(grad)
        p.drawRoundedRect(rect, 4.0, 4.0)
        p.end()


class _CarvedGlyphSlabWidget(QWidget):
    """Weathered basalt/limestone 4x3 carved stone slab with chiseled mortar seams & `I..IV` tier labels."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._master_id: str = "doryani"
        self._compact: bool = False
        self._active_rows: set[int] = set()
        self._row_tiles: dict[int, list[_GlyphTileButton]] = {}

        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(22, 8, 8, 8)
        outer.setSpacing(0)
        self._outer_lay = outer

        outer.addStretch(1)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        outer.addLayout(self.grid)
        outer.addStretch(1)

    def set_compact_mode(self, compact: bool) -> None:
        self._compact = bool(compact)
        if self._compact:
            self._outer_lay.setContentsMargins(20, 6, 6, 6)
            self.grid.setHorizontalSpacing(8)
            self.grid.setVerticalSpacing(8)
        else:
            self._outer_lay.setContentsMargins(22, 8, 8, 8)
            self.grid.setHorizontalSpacing(10)
            self.grid.setVerticalSpacing(10)
        self.updateGeometry()
        self.update()

    def set_slab_visual_state(
        self,
        *,
        master_id: str,
        active_rows: set[int],
        row_tiles: dict[int, list[_GlyphTileButton]],
    ) -> None:
        self._master_id = str(master_id or "doryani").strip().lower()
        self._active_rows = set(active_rows)
        self._row_tiles = row_tiles
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = self.width()
        h = self.height()
        theme = _get_master_theme(self._master_id)

        # 1. Procedural cached weathered basalt/limestone slab background
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 4.0, 4.0)
        p.save()
        p.setClipPath(clip)
        slab_pm = _get_weathered_slab_pixmap(w, h)
        p.drawPixmap(0, 0, w, h, slab_pm)

        # Compute vertical centers of each of the 4 rows directly from actual live tile geometry
        row_centers: list[float] = []
        row_bottoms: list[float] = []
        row_tops: list[float] = []
        for r_idx in range(1, 5):
            tiles = self._row_tiles.get(r_idx) or []
            if tiles:
                g0 = tiles[0].geometry()
                row_tops.append(float(g0.top()))
                row_bottoms.append(float(g0.bottom()))
                row_centers.append(float(g0.center().y()))
            else:
                step = h / 4.0
                cy = (r_idx - 0.5) * step
                row_tops.append(cy - 30.0)
                row_bottoms.append(cy + 30.0)
                row_centers.append(cy)

        # 2. Horizontal chiseled stone mortar seams between Row 1-2, Row 2-3, Row 3-4
        for idx in range(3):
            seam_y = round((row_bottoms[idx] + row_tops[idx + 1]) * 0.5)
            p.setPen(QPen(QColor(10, 10, 9, 222), 1.0))
            p.drawLine(QPointF(4.0, seam_y - 1.0), QPointF(w - 4.0, seam_y - 1.0))
            p.setPen(QPen(QColor(20, 19, 18, 185), 1.0))
            p.drawLine(QPointF(4.0, float(seam_y)), QPointF(w - 4.0, float(seam_y)))
            p.setPen(QPen(QColor(78, 73, 64, 138), 1.0))
            p.drawLine(QPointF(4.0, seam_y + 1.0), QPointF(w - 4.0, seam_y + 1.0))

        # 3. Etched stone Roman numerals (`I`, `II`, `III`, `IV`) in left 20px gutter
        num_font = QFont("Georgia", 9 if self._compact else 10)
        num_font.setBold(True)
        p.setFont(num_font)
        gutter_w = 20.0 if self._compact else 22.0
        for idx, numeral in enumerate(_ROMAN_TIERS):
            row_num = idx + 1
            cy = row_centers[idx]
            num_rect = QRectF(2.0, cy - 11.0, gutter_w - 2.0, 22.0)
            p.setPen(QColor(8, 8, 8, 210))
            p.drawText(num_rect.translated(0.7, 0.8), Qt.AlignmentFlag.AlignCenter, numeral)
            if row_num in self._active_rows:
                p.setPen(QColor(theme.glow_core))
            else:
                p.setPen(QColor("#6B6457"))
            p.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, numeral)

        p.restore()

        # Sunken stone slab border
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#09090A"), 1.3))
        p.drawRoundedRect(rect, 4.0, 4.0)
        p.setPen(QPen(QColor("#484237"), 1.0))
        p.drawRoundedRect(rect.adjusted(1.1, 1.1, -1.1, -1.1), 3.5, 3.5)
        p.end()


class _DetailInspectorFrame(QFrame):
    """Live carved-stone Detail Inspector drawer integrated at the bottom of `MasterStoneTabletWidget`."""

    def __init__(self, toggle_btn: QPushButton, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._master_id: str = "doryani"
        self._compact: bool = False
        self.setMinimumWidth(0)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 7, 9, 8)
        root.setSpacing(4)

        self._hdr_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._hdr_box.setContentsMargins(0, 0, 0, 0)
        self._hdr_box.setSpacing(6)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)

        self.title_lbl = _WrapLabel()
        self.title_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.title_lbl.setStyleSheet("color:#FFF0D6; font-size:12px; font-weight:700; background:transparent;")
        title_row.addWidget(self.title_lbl, 1)

        self.rec_pill = QLabel()
        self.rec_pill.setMinimumWidth(0)
        self.rec_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.rec_pill.setStyleSheet(
            "color:#FFD86B; background:#241D11; border:1px solid #B58932;"
            " border-radius:4px; padding:1px 6px; font-size:10px; font-weight:700;"
        )
        title_row.addWidget(self.rec_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self._hdr_box.addLayout(title_row, 1)
        self._hdr_box.addWidget(toggle_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(self._hdr_box)

        self.effect_lbl = _WrapLabel()
        self.effect_lbl.setStyleSheet("color:#E6ECF8; font-size:11px; background:transparent;")
        root.addWidget(self.effect_lbl)

        self.tip_lbl = _WrapLabel()
        self.tip_lbl.setStyleSheet("color:#F8D476; font-size:10px; font-weight:600; background:transparent;")
        root.addWidget(self.tip_lbl)

    def set_compact_mode(self, compact: bool) -> None:
        if self._compact != bool(compact):
            self._compact = bool(compact)
            self._hdr_box.setDirection(
                QBoxLayout.Direction.TopToBottom if self._compact else QBoxLayout.Direction.LeftToRight
            )
            self.updateGeometry()

    def set_master_id(self, master_id: str) -> None:
        self._master_id = str(master_id or "doryani").strip().lower()
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme = _get_master_theme(self._master_id)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)

        p.setPen(QPen(QColor("#4A4338"), 1.0))
        p.setBrush(QColor("#151414"))
        p.drawRoundedRect(rect, 5.0, 5.0)

        # Left 3px glowing Master accent bar
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.glow_mid))
        p.drawRoundedRect(QRectF(1.2, 3.5, 3.0, max(6.0, self.height() - 7.0)), 1.5, 1.5)
        p.end()


class _StoneTabletBodyFrame(QFrame):
    """Outer carved stone & antique-bronze body frame that mortises seamlessly into the active crest tab."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._active_tab_span: tuple[int, int] | None = None
        self.setMinimumWidth(0)

    def set_active_tab_span(self, span: tuple[int, int] | None) -> None:
        self._active_tab_span = span
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        rect = QRectF(0.8, 0.8, w - 1.6, h - 1.6)

        bg = QLinearGradient(0.0, 0.0, 0.0, h)
        bg.setColorAt(0.0, QColor("#1D1B18"))
        bg.setColorAt(0.5, QColor("#181715"))
        bg.setColorAt(1.0, QColor("#121110"))
        p.setPen(QPen(QColor("#786340"), 1.6))
        p.setBrush(bg)
        p.drawRoundedRect(rect, 6.0, 6.0)

        # Inner dark chiseled shadow groove
        p.setPen(QPen(QColor("#3A3327"), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(2.0, 2.0, -2.0, -2.0), 4.5, 4.5)

        # Seamless mortise bridge into the active right-edge Master crest tab!
        if self._active_tab_span is not None:
            y0, y1 = self._active_tab_span
            if y1 > y0 + 6:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#25231F"))
                p.drawRect(QRectF(w - 3.5, float(y0 + 2), 3.5, float(y1 - y0 - 4)))
                p.setPen(QPen(QColor("#D6B164"), 1.5))
                p.drawPoint(QPointF(w - 1.0, float(y0 + 1)))
                p.drawPoint(QPointF(w - 1.0, float(y1 - 1)))

        p.end()


# ---------------------------------------------------------------------------
# Public Top-Level Carved Stone Tablet Widget
# ---------------------------------------------------------------------------


class MasterStoneTabletWidget(QFrame):
    """Complete interactive Path of Exile 2 Master Skills Carved Stone Tablet."""

    master_selected = Signal(str)
    glyph_clicked = Signal(str)
    glyph_right_clicked = Signal(str)
    inspector_toggle_clicked = Signal(str)
    reset_points_requested = Signal()
    rules_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(0)
        self.setStyleSheet("MasterStoneTabletWidget { background: transparent; border: none; }")
        sp = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

        self._compact_portrait_mode: bool = False
        self._masters_by_id: dict[str, AtlasMasterGuide] = {}
        self._active_master: AtlasMasterGuide | None = None
        self._active_master_id: str = "doryani"
        self._selected_glyph_id: str = ""
        self._allocated_ids: list[str] = []
        self._all_allocations: dict[str, list[str]] = {m: [] for m in _MASTER_ORDER}
        self._recommended_master: str = ""
        self._master_reason: str = ""
        self._search_query: str = ""

        self.crest_buttons: dict[str, _MasterCrestTabButton] = {}
        self.glyph_buttons: dict[str, _GlyphTileButton] = {}

        # Root horizontal layout: [Stone Tablet Body Frame | Right-Edge Mortised Crest Column]
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._body_frame = _StoneTabletBodyFrame(self)
        body_lay = QVBoxLayout(self._body_frame)
        body_lay.setContentsMargins(8, 7, 8, 8)
        body_lay.setSpacing(6)
        self._body_lay = body_lay

        # 1. Ornate Pediment Arch (`rules_btn` + Title/Points + `reset_btn`)
        self.rules_btn = _MasterRulesInfoButton(self._body_frame)
        self.rules_btn.clicked.connect(self.rules_clicked.emit)

        self.reset_btn = _ShrinkSafePushButton(min_hint_cap=42, parent=self._body_frame)
        self.reset_btn.setFixedHeight(23)
        self._apply_reset_btn_style()
        self.reset_btn.clicked.connect(self.reset_points_requested.emit)

        self._header_arch = _HeaderPedimentArch(self.rules_btn, self.reset_btn, self._body_frame)
        body_lay.addWidget(self._header_arch)

        # 2. Compact 44px horizontal portrait strip (hidden at >= 720px, shown at < 720px)
        self._compact_strip = _CompactPortraitStrip(self._body_frame)
        self._compact_strip.setVisible(False)
        body_lay.addWidget(self._compact_strip)

        # 3. Center Row: [156px Vertical Portrait Alcove | 4x3 Carved Weathered Stone Slab]
        mid_row = QHBoxLayout()
        mid_row.setContentsMargins(1, 0, 1, 0)
        mid_row.setSpacing(8)
        self._mid_row = mid_row

        self._portrait_alcove = _MasterPortraitAlcove(self._body_frame)
        mid_row.addWidget(self._portrait_alcove, 0)

        self._glyph_slab = _CarvedGlyphSlabWidget(self._body_frame)
        mid_row.addWidget(self._glyph_slab, 1)
        body_lay.addLayout(mid_row)

        # 4. Bottom Live Carved-Stone Detail Inspector Bar
        self.inspector_toggle_btn = _ShrinkSafePushButton(min_hint_cap=54, parent=self._body_frame)
        self.inspector_toggle_btn.setFixedHeight(22)
        self.inspector_toggle_btn.clicked.connect(self._on_inspector_toggle)

        self._inspector = _DetailInspectorFrame(self.inspector_toggle_btn, self._body_frame)
        body_lay.addWidget(self._inspector)

        root.addWidget(self._body_frame, 1)

        # 5. Right-Edge Mortised Vertical Master Crest Tabs ("doryani", "hilda", "jado")
        self._crest_col_wrap = QWidget(self)
        self._crest_col_wrap.setStyleSheet("background: transparent; border: none;")
        self._crest_col_wrap.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        crest_lay = QVBoxLayout(self._crest_col_wrap)
        crest_lay.setContentsMargins(0, 62, 0, 0)
        crest_lay.setSpacing(4)
        self._crest_lay = crest_lay

        for mid in _MASTER_ORDER:
            cbtn = _MasterCrestTabButton(mid, compact=False, parent=self._crest_col_wrap)
            cbtn.clicked.connect(lambda _c=False, m_id=mid: self.master_selected.emit(m_id))
            crest_lay.addWidget(cbtn, 0, Qt.AlignmentFlag.AlignLeft)
            self.crest_buttons[mid] = cbtn
        crest_lay.addStretch(1)

        root.addWidget(self._crest_col_wrap, 0)

        # 450 ms Points Cap Warning Pulse Timer (parented to self for clean teardown)
        self._cap_flash_timer = QTimer(self)
        self._cap_flash_timer.setInterval(110)
        self._cap_flash_steps_remaining: int = 0
        self._cap_flash_timer.timeout.connect(self._tick_points_cap_flash)

        self._sync_reset_button_label()

    @property
    def master_btns(self) -> dict[str, _MasterCrestTabButton]:
        return self.crest_buttons

    @property
    def active_master_id(self) -> str:
        return self._active_master_id

    @property
    def selected_glyph_id(self) -> str:
        return self._selected_glyph_id

    @property
    def allocated_ids(self) -> tuple[str, ...]:
        return tuple(self._allocated_ids)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        lay = self.layout()
        if lay is not None and lay.hasHeightForWidth():
            return lay.totalHeightForWidth(max(290, width))
        return super().heightForWidth(width)

    def _apply_reset_btn_style(self) -> None:
        self.reset_btn.setStyleSheet(
            "QPushButton {"
            " background:#262016; border:1px solid #967A47; border-radius:4px;"
            " color:#EFE1C0; font-size:10px; font-weight:700; padding:0px 8px;"
            "}"
            "QPushButton:hover { background:#342B1D; border-color:#D8B366; color:#FFF5DC; }"
            "QPushButton:pressed { background:#1B1710; }"
            "QPushButton:disabled {"
            " background:#161513; border:1px solid #3D382F; color:#666055;"
            "}"
        )

    def _sync_reset_button_label(self) -> None:
        lbl = _tr("dash.endgame.masters.reset_pts", "Reset", "Sıfırla")
        self.reset_btn.setText(lbl)
        self.reset_btn.setToolTip(lbl)

    def is_compact_portrait_mode(self) -> bool:
        return self._compact_portrait_mode

    def set_compact_portrait_mode(self, compact: bool) -> None:
        target = bool(compact)
        if self._compact_portrait_mode == target:
            return
        self._compact_portrait_mode = target

        self._portrait_alcove.setVisible(not target)
        self._compact_strip.setVisible(target)

        if target:
            self._body_lay.setContentsMargins(6, 5, 6, 6)
            self._body_lay.setSpacing(5)
            self._mid_row.setSpacing(0)
            self._crest_lay.setContentsMargins(0, 102, 0, 0)
        else:
            self._body_lay.setContentsMargins(8, 7, 8, 8)
            self._body_lay.setSpacing(6)
            self._mid_row.setSpacing(8)
            self._crest_lay.setContentsMargins(0, 62, 0, 0)

        self._glyph_slab.set_compact_mode(target)
        self._inspector.set_compact_mode(target)
        for gbtn in self.glyph_buttons.values():
            gbtn.set_compact_mode(target)
        for cbtn in self.crest_buttons.values():
            cbtn.set_compact_mode(target)

        self._glyph_slab.grid.invalidate()
        if self._glyph_slab.layout() is not None:
            self._glyph_slab.layout().invalidate()
        self._glyph_slab.updateGeometry()
        if self._inspector.layout() is not None:
            self._inspector.layout().invalidate()
        self._inspector.updateGeometry()
        self._mid_row.invalidate()
        self._body_lay.invalidate()
        self._body_frame.updateGeometry()
        self._crest_lay.invalidate()
        self._crest_col_wrap.updateGeometry()
        if self.layout() is not None:
            self.layout().invalidate()
        self.updateGeometry()
        self._sync_mortise_bridge()
        self.update()

    def set_masters_catalog(
        self,
        masters: Sequence[AtlasMasterGuide],
        recommended_master: str = "",
        master_reason: str = "",
    ) -> None:
        """Registers the 3 Atlas Masters catalog & recommended Master metadata for crest tabs."""
        for m in masters:
            self._masters_by_id[m.id] = m
            if m.id not in self.crest_buttons:
                cbtn = _MasterCrestTabButton(m.id, compact=self._compact_portrait_mode, parent=self._crest_col_wrap)
                cbtn.clicked.connect(lambda _c=False, m_id=m.id: self.master_selected.emit(m_id))
                insert_idx = max(0, self._crest_lay.count() - 1)
                self._crest_lay.insertWidget(insert_idx, cbtn, 0, Qt.AlignmentFlag.AlignLeft)
                self.crest_buttons[m.id] = cbtn

        self._recommended_master = str(recommended_master or "").strip().lower()
        self._master_reason = str(master_reason or "").strip()
        self._refresh_crest_tabs()
        if self._active_master is not None:
            self._refresh_header_and_portraits()

    def set_master_state(
        self,
        master: AtlasMasterGuide,
        allocated_ids: Iterable[str],
        all_allocations: Mapping[str, Sequence[str]],
        selected_glyph_id: str = "",
        *,
        recommended_master: str = "",
        search_query: str = "",
    ) -> None:
        """Populates or updates the stone tablet for `master`, reusing existing tile buttons when possible."""
        self._active_master = master
        self._active_master_id = master.id
        self._masters_by_id[master.id] = master
        if recommended_master:
            self._recommended_master = str(recommended_master).strip().lower()
        self._search_query = str(search_query or "").strip()

        valid_ids = {g.id for g in master.glyphs}
        dedup_alloc: list[str] = []
        for raw_gid in allocated_ids:
            gid = str(raw_gid or "").strip()
            if gid in valid_ids and gid not in dedup_alloc:
                dedup_alloc.append(gid)
            if len(dedup_alloc) >= MAX_MASTER_POINTS:
                break
        self._allocated_ids = dedup_alloc

        self._all_allocations = {
            str(k): list(v)[:MAX_MASTER_POINTS] for k, v in all_allocations.items()
        }
        self._all_allocations[master.id] = list(self._allocated_ids)

        if selected_glyph_id and selected_glyph_id in valid_ids:
            self._selected_glyph_id = selected_glyph_id
        elif self._selected_glyph_id in valid_ids:
            pass
        elif self._allocated_ids:
            self._selected_glyph_id = self._allocated_ids[0]
        elif master.glyphs:
            self._selected_glyph_id = master.glyphs[0].id
        else:
            self._selected_glyph_id = ""

        # Reuse 12 `_GlyphTileButton` instances if the active Master's 12 glyph IDs match!
        incoming_ids = [g.id for g in master.glyphs]
        current_ids = list(self.glyph_buttons.keys())
        if incoming_ids != current_ids:
            self._rebuild_glyph_grid(master)

        self.rules_btn.refresh_tooltip()
        self._sync_reset_button_label()
        self._refresh_all_visuals()

    def _rebuild_glyph_grid(self, master: AtlasMasterGuide) -> None:
        while self._glyph_slab.grid.count():
            item = self._glyph_slab.grid.takeAt(0)
            if item is not None:
                w = item.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
        self.glyph_buttons.clear()

        for g in master.glyphs:
            tile = _GlyphTileButton(
                master.id,
                g,
                compact=self._compact_portrait_mode,
                parent=self._glyph_slab,
            )
            tile.clicked.connect(lambda _c=False, gid=g.id: self.glyph_clicked.emit(gid))
            tile.right_clicked.connect(self.glyph_right_clicked.emit)
            row_idx = max(0, int(g.row) - 1)
            col_idx = max(0, int(g.col) - 1)
            self._glyph_slab.grid.addWidget(tile, row_idx, col_idx)
            self.glyph_buttons[g.id] = tile

    def update_allocation_visuals(
        self,
        allocated_ids: Iterable[str],
        all_allocations: Mapping[str, Sequence[str]],
        selected_glyph_id: str = "",
    ) -> None:
        """Fast in-place state refresh without destroying or recreating `glyph_buttons`."""
        master = self._active_master
        if master is None:
            return
        valid_ids = {g.id for g in master.glyphs}
        dedup_alloc: list[str] = []
        for raw_gid in allocated_ids:
            gid = str(raw_gid or "").strip()
            if gid in valid_ids and gid not in dedup_alloc:
                dedup_alloc.append(gid)
            if len(dedup_alloc) >= MAX_MASTER_POINTS:
                break
        self._allocated_ids = dedup_alloc

        self._all_allocations = {
            str(k): list(v)[:MAX_MASTER_POINTS] for k, v in all_allocations.items()
        }
        self._all_allocations[master.id] = list(self._allocated_ids)

        if selected_glyph_id and selected_glyph_id in valid_ids:
            self._selected_glyph_id = selected_glyph_id
        elif self._selected_glyph_id not in valid_ids and master.glyphs:
            self._selected_glyph_id = master.glyphs[0].id

        self._refresh_all_visuals()

    def flash_points_cap_warning(self) -> None:
        """Triggers a 450 ms crimson/amber pulse on the `Points: 0 (4)` ribbon when 4/4 cap is full."""
        self._cap_flash_steps_remaining = 4
        self._header_arch.set_flash_phase(1)
        if self._active_master is not None:
            self._refresh_header_and_portraits()
        self._cap_flash_timer.start()

    def _tick_points_cap_flash(self) -> None:
        self._cap_flash_steps_remaining -= 1
        if self._cap_flash_steps_remaining <= 0:
            self._cap_flash_timer.stop()
            self._header_arch.set_flash_phase(0)
        else:
            self._header_arch.set_flash_phase(self._cap_flash_steps_remaining % 2)
        if self._active_master is not None:
            self._refresh_header_and_portraits()

    def retranslate_ui(self) -> None:
        self.rules_btn.refresh_tooltip()
        self._sync_reset_button_label()
        if self._active_master is not None:
            self._refresh_all_visuals()

    def _on_inspector_toggle(self) -> None:
        if not self._selected_glyph_id:
            return
        if (
            self._selected_glyph_id not in self._allocated_ids
            and len(self._allocated_ids) >= MAX_MASTER_POINTS
        ):
            self.flash_points_cap_warning()
        self.inspector_toggle_clicked.emit(self._selected_glyph_id)

    def _glyph_matches_search(self, glyph: MasterGlyph) -> bool:
        q = self._search_query.lower()
        if not q:
            return False
        haystack = " ".join(
            (
                glyph.id,
                glyph.name,
                glyph_display_name(glyph),
                loc_text(glyph.effect),
                loc_text(glyph.tip),
                f"t{glyph.row}",
            )
        ).lower()
        return q in haystack

    def _refresh_all_visuals(self) -> None:
        master = self._active_master
        if master is None:
            return

        alloc_set = set(self._allocated_ids)
        alloc_total = len(self._allocated_ids)
        self.reset_btn.setEnabled(alloc_total > 0)

        self._refresh_header_and_portraits()
        self._refresh_crest_tabs()

        has_query = bool(self._search_query)
        matched_ids = {g.id for g in master.glyphs if self._glyph_matches_search(g)} if has_query else set()

        active_rows: set[int] = set()
        row_tiles: dict[int, list[_GlyphTileButton]] = {1: [], 2: [], 3: [], 4: []}

        for g in master.glyphs:
            if g.id in alloc_set:
                active_rows.add(int(g.row))
            btn = self.glyph_buttons.get(g.id)
            if btn is not None:
                row_tiles.setdefault(int(g.row), []).append(btn)
                is_match = has_query and (g.id in matched_ids)
                dimmed = has_query and bool(matched_ids) and (g.id not in matched_ids)
                btn.set_tile_state(
                    master_id=master.id,
                    glyph=g,
                    allocated=(g.id in alloc_set),
                    selected=(g.id == self._selected_glyph_id),
                    allocated_total=alloc_total,
                    search_match=is_match,
                    dimmed_by_search=dimmed,
                )

        self._glyph_slab.set_slab_visual_state(
            master_id=master.id,
            active_rows=active_rows,
            row_tiles=row_tiles,
        )
        self._refresh_inspector(master, alloc_set, alloc_total)
        self._sync_mortise_bridge()

    def _refresh_header_and_portraits(self) -> None:
        master = self._active_master
        if master is None:
            return
        m_name = loc_text(master.name) or master.id.capitalize()
        prio = loc_text(master.priority_badge)
        role = loc_text(master.role)
        is_rec = bool(self._recommended_master) and (master.id == self._recommended_master)

        self._header_arch.update_header(
            master_id=master.id,
            master_title=m_name,
            is_recommended=is_rec,
            allocated_count=len(self._allocated_ids),
        )
        self._portrait_alcove.set_master_id(master.id, tooltip_text=f"{m_name}\n{prio}\n{role}".strip())
        self._compact_strip.update_strip(
            master_id=master.id,
            priority_badge=prio or m_name,
            role_text=role,
            is_recommended=is_rec,
        )

    def _refresh_crest_tabs(self) -> None:
        for mid, cbtn in self.crest_buttons.items():
            m_obj = self._masters_by_id.get(mid)
            cnt = len(self._all_allocations.get(mid, ()))
            is_rec = bool(self._recommended_master) and (mid == self._recommended_master)
            cbtn.set_tab_state(
                active=(mid == self._active_master_id),
                allocated_count=cnt,
                recommended=is_rec,
                master_name=loc_text(m_obj.name) if m_obj is not None else mid.capitalize(),
                priority_badge=loc_text(m_obj.priority_badge) if m_obj is not None else "",
                role_text=loc_text(m_obj.role) if m_obj is not None else "",
                rec_reason=self._master_reason if is_rec else "",
            )

    def _refresh_inspector(
        self,
        master: AtlasMasterGuide,
        alloc_set: set[str],
        alloc_total: int,
    ) -> None:
        self._inspector.set_master_id(master.id)
        if not master.glyphs:
            return
        cur = next(
            (g for g in master.glyphs if g.id == self._selected_glyph_id),
            master.glyphs[0],
        )
        theme = _get_master_theme(master.id)
        disp_name = html.escape(glyph_display_name(cur))
        raw_en = html.escape(cur.name)
        name_html = f"T{cur.row} · {disp_name}"
        if disp_name.lower() != raw_en.lower() and raw_en:
            name_html += f" <span style='color:#9EA6B8;font-weight:500;font-size:11px;'>({raw_en})</span>"
        self._inspector.title_lbl.setText(name_html)

        if cur.recommended:
            self._inspector.rec_pill.setText(
                _tr("dash.endgame.recommended_badge", "★ RECOMMENDED", "★ ÖNERİLEN")
            )
            self._inspector.rec_pill.setVisible(True)
        else:
            self._inspector.rec_pill.setVisible(False)

        self._inspector.effect_lbl.setText(loc_text(cur.effect))
        tip_txt = loc_text(cur.tip).lstrip("★☆• ").strip()
        if tip_txt:
            self._inspector.tip_lbl.setText(f"★ {tip_txt}")
            self._inspector.tip_lbl.setVisible(True)
        else:
            self._inspector.tip_lbl.setVisible(False)

        if cur.id in alloc_set:
            btn_txt = _tr(
                "dash.endgame.masters.btn_deallocate",
                "✓ Active Glyph (Remove)",
                "✓ Aktif Glif (Kaldır)",
            )
            self.inspector_toggle_btn.setText(btn_txt)
            self.inspector_toggle_btn.setToolTip(btn_txt)
            self.inspector_toggle_btn.setStyleSheet(
                f"QPushButton {{"
                f" background:{theme.badge_bg}; border:1px solid {theme.badge_border};"
                f" border-radius:4px; color:#FFF7E8; font-size:10px; font-weight:700; padding:0px 8px;"
                f"}}"
                f"QPushButton:hover {{ border-color:{theme.glow_core}; }}"
            )
        elif alloc_total < MAX_MASTER_POINTS:
            btn_txt = _tr(
                "dash.endgame.masters.btn_allocate",
                "+ Allocate ({used}/4)",
                "+ Aktifleştir ({used}/4)",
                used=alloc_total,
            )
            self.inspector_toggle_btn.setText(btn_txt)
            self.inspector_toggle_btn.setToolTip(btn_txt)
            self.inspector_toggle_btn.setStyleSheet(
                "QPushButton {"
                " background:#261F13; border:1px solid #C89B3C; border-radius:4px;"
                " color:#FFE39E; font-size:10px; font-weight:700; padding:0px 8px;"
                "}"
                "QPushButton:hover { background:#332919; border-color:#F3CA63; color:#FFF3CE; }"
            )
        else:
            btn_txt = _tr(
                "dash.endgame.masters.btn_cap_full",
                "4/4 Full — Remove 1 First",
                "4/4 Dolu — Önce 1 Glif Kaldır",
            )
            self.inspector_toggle_btn.setText(btn_txt)
            self.inspector_toggle_btn.setToolTip(btn_txt)
            self.inspector_toggle_btn.setStyleSheet(
                "QPushButton {"
                " background:#261914; border:1px solid #9A5B3C; border-radius:4px;"
                " color:#E6B89C; font-size:10px; font-weight:600; padding:0px 8px;"
                "}"
                "QPushButton:hover { background:#332019; border-color:#C9764E; }"
            )

        if self._inspector.layout() is not None:
            self._inspector.layout().invalidate()
        self._inspector.updateGeometry()
        self._body_lay.invalidate()
        self._body_frame.updateGeometry()
        self.updateGeometry()

    def _sync_mortise_bridge(self) -> None:
        active_btn = self.crest_buttons.get(self._active_master_id)
        if active_btn is None or not active_btn.isVisible() or not self.isAncestorOf(active_btn):
            self._body_frame.set_active_tab_span(None)
            return
        top_y = active_btn.mapTo(self, QPoint(0, 0)).y() - self._body_frame.geometry().top()
        self._body_frame.set_active_tab_span((top_y, top_y + active_btn.height()))

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._sync_mortise_bridge()


__all__ = [
    "MASTER_VISUAL_THEMES",
    "MAX_MASTER_POINTS",
    "MasterStoneTabletWidget",
    "MasterVisualTheme",
    "_GlyphTileButton",
    "_MasterCrestTabButton",
    "_MasterLoadoutCard",
    "_MasterRulesInfoButton",
    "clear_glyph_pixmap_cache",
    "get_glyph_state_pixmaps",
    "get_master_crest_pixmap",
    "get_master_portrait_pixmap",
    "glyph_display_name",
    "resolve_loadout_glyph_ids",
]

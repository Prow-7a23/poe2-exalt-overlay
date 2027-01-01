"""PoE 2 1.0 Oyun Sonu (Endgame) Görsel Hikaye, İnteraktif Atlas Erişim Haritası, Boss Vitrini ve Usta Dosyası Bileşenleri.

Modüler, HiDPI güvenli, duyarlı (responsive) ve çok dilli (`retranslate_ui()`) koyu ARPG Qt bileşenleri:
- `ActivityLoreHeroCard`: Etkinlik hikayesi, atmosferik alıntı ve Boss Rehberi CTA butonu.
- `MechanicDeepDiveSection`: Mekaniklerin nasıl çalıştığını anlatan duyarlı 2/1 sütunlu kart ızgarası.
- `InteractiveAtlasAccessWidget`: `QPainter` tabanlı etkileşimli PoE 2 Atlas harita yolu + adım inceleyici.
- `BossBattleShowcaseWidget`: 16:9 boss görseli, savunma/arena dosyası, tehlike etiketli yetenekler ve özel düşenler.
- `MasterDossierVisualPanel`: Atlas Ustaları için hikaye kartı, interaktif konum haritası ve 2x2 oyuncu fayda ızgarası.
"""

from __future__ import annotations

from collections.abc import Sequence
import html
import math
from pathlib import Path
import sys
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal, QUrl
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..endgame_pedia import (
    PediaAtlasAccessNode,
    PediaBossAbility,
    PediaBossDrop,
    PediaBossEntry,
    PediaMasterBenefit,
    PediaMasterEncounter,
    PediaMechanicDeepDive,
    PediaMechanicEntry,
    loc_text,
    resolve_atlas_map_image_path,
    resolve_boss_image_path,
)
from ..i18n import t

# ---------------------------------------------------------------------------
# Pixmap Caches & Asset Loaders (Lossless PNGs + Procedural ARPG Fallbacks)
# ---------------------------------------------------------------------------

_VISUAL_ITEM_PIXMAP_CACHE: dict[tuple[str, int], QPixmap] = {}
_VISUAL_BOSS_PIXMAP_CACHE: dict[str, QPixmap] = {}


def clear_visual_widget_pixmap_caches() -> None:
    """Önbelleğe alınmış eşya ve boss görsel `QPixmap` tamponlarını temizler (hot-reload için)."""
    _VISUAL_ITEM_PIXMAP_CACHE.clear()
    _VISUAL_BOSS_PIXMAP_CACHE.clear()


def _safe_color(hex_str: str, fallback: str = "#F3CA63") -> QColor:
    c = QColor(str(hex_str or "").strip())
    if c.isValid():
        return c
    return QColor(fallback)


def _with_alpha(color: QColor, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


def _resolve_item_icon_path(icon_id: str) -> Path | None:
    slug = str(icon_id or "").strip()
    if not slug or "/" in slug or "\\" in slug or ".." in slug:
        return None
    if slug.endswith(".png"):
        slug = slug[:-4]
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "poe2_exalt_overlay" / "assets" / "endgame_items" / f"{slug}.png")
        candidates.append(Path(meipass) / "assets" / "endgame_items" / f"{slug}.png")
    pkg_root = Path(__file__).resolve().parent.parent  # poe2_exalt_overlay/
    candidates.append(pkg_root / "assets" / "endgame_items" / f"{slug}.png")
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _make_fallback_gem_pixmap(seed_key: str, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(seed_key or "poe2"))
    palettes = ("#D8A848", "#5EC4E8", "#AF6025", "#5CE09A", "#B56BFF")
    rim_hex = palettes[seed % len(palettes)]
    c = size * 0.5
    r = size * 0.36
    grad = QLinearGradient(c - r, c - r, c + r, c + r)
    grad.setColorAt(0.0, QColor(rim_hex).lighter(135))
    grad.setColorAt(0.6, QColor(rim_hex))
    grad.setColorAt(1.0, QColor("#181C28"))
    p.setPen(QPen(QColor("#FFF1C8"), max(1.1, size * 0.03)))
    p.setBrush(grad)
    poly = QPolygonF(
        [
            QPointF(c, c - r),
            QPointF(c + r * 0.86, c),
            QPointF(c, c + r),
            QPointF(c - r * 0.86, c),
        ]
    )
    p.drawPolygon(poly)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0B0F19"))
    p.drawEllipse(QPointF(c, c), r * 0.24, r * 0.24)
    p.end()
    return pm


def load_visual_item_pixmap(icon_id: str, size: int = 44, *, allow_fallback: bool = True) -> QPixmap:
    """`assets/endgame_items/<icon_id>.png` dosyasını ortalanmış `size x size` `QPixmap` olarak döndürür."""
    slug = str(icon_id or "").strip()
    target = max(16, int(size))
    cache_key = (slug, target)
    cached = _VISUAL_ITEM_PIXMAP_CACHE.get(cache_key)
    if cached is not None and not cached.isNull():
        return cached

    path = _resolve_item_icon_path(slug)
    if path is not None:
        raw = QPixmap(str(path))
        if not raw.isNull():
            scaled = raw.scaled(
                target,
                target,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            canvas = QPixmap(target, target)
            canvas.fill(Qt.GlobalColor.transparent)
            p = QPainter(canvas)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawPixmap((target - scaled.width()) // 2, (target - scaled.height()) // 2, scaled)
            p.end()
            _VISUAL_ITEM_PIXMAP_CACHE[cache_key] = canvas
            return canvas

    if not allow_fallback:
        return QPixmap()
    fb = _make_fallback_gem_pixmap(slug, target)
    _VISUAL_ITEM_PIXMAP_CACHE[cache_key] = fb
    return fb


def load_boss_artwork_pixmap(image_id: str) -> QPixmap:
    """`assets/endgame_bosses/<image_id>.png` boss görselini önbellekli `QPixmap` olarak döndürür."""
    slug = str(image_id or "").strip()
    if not slug:
        return QPixmap()
    cached = _VISUAL_BOSS_PIXMAP_CACHE.get(slug)
    if cached is not None:
        return cached
    path = resolve_boss_image_path(slug)
    if path is not None:
        pm = QPixmap(str(path))
        if not pm.isNull():
            _VISUAL_BOSS_PIXMAP_CACHE[slug] = pm
            return pm
    return QPixmap()


# ---------------------------------------------------------------------------
# Shrink-Safe Responsive Primitives (Zero Horizontal Overflow on 680px..1920px)
# ---------------------------------------------------------------------------


def _clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        w = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        else:
            sub = item.layout()
            if sub is not None:
                _clear_layout(sub)


def _pill_qss(border_hex: str, text_hex: str, bg_hex: str = "#161B28") -> str:
    return (
        f"background:{bg_hex};color:{text_hex};border:1px solid {border_hex};"
        "border-radius:4px;padding:2px 7px;font-size:10px;font-weight:700;"
    )


class _WrapLabel(QLabel):
    """heightForWidth destekli ve 0px minWidth katkılı sarılabilir (word-wrap) etiket."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setMinimumWidth(0)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(0, max(0, sh.height()))

    def sizeHint(self) -> QSize:
        sh = super().sizeHint()
        return QSize(min(sh.width(), 240), sh.height())


class _PillBadge(QLabel):
    """Dar pencere genişliklerinde yatay taşma yapmayan koyu-ARPG rozet etiketi."""

    def __init__(self, text: str = "", qss: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setMinimumWidth(0)
        sp = QSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        if qss:
            self.setStyleSheet(qss)

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(0, max(18, sh.height()))

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        nat_w = fm.horizontalAdvance(self.text()) + 20
        sh = super().sizeHint()
        return QSize(min(260, max(nat_w, sh.width())), max(20, sh.height()))


class _ShrinkButton(QPushButton):
    """Uzun yerelleştirmelerde (DE/FR/ES/TR) minWidth şişirmeyen duyarlı buton."""

    def __init__(self, text: str = "", *, min_hint_cap: int = 34, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._min_hint_cap = min_hint_cap
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(min(self._min_hint_cap, sh.width()), sh.height())


def _make_socket_box(
    icon_id: str,
    *,
    box_size: int = 52,
    icon_size: int = 44,
    border_hex: str = "#D8A848",
    bg_hex: str = "#0B0F19",
    custom_pixmap: QPixmap | None = None,
) -> QFrame:
    sock = QFrame()
    sock.setObjectName("EndgameVisualSocket")
    sock.setFixedSize(box_size, box_size)
    sock.setStyleSheet(
        f"QFrame#EndgameVisualSocket {{"
        f" background-color:{bg_hex};"
        f" border:1.5px solid {border_hex};"
        f" border-radius:6px;"
        f"}}"
    )
    lay = QVBoxLayout(sock)
    lay.setContentsMargins(2, 2, 2, 2)
    lay.setSpacing(0)
    lbl = QLabel()
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setStyleSheet("background:transparent;border:none;")
    if custom_pixmap is not None and not custom_pixmap.isNull():
        pm = custom_pixmap.scaled(
            icon_size,
            icon_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    else:
        pm = load_visual_item_pixmap(icon_id, icon_size)
    lbl.setPixmap(pm)
    lay.addWidget(lbl, 1, Qt.AlignmentFlag.AlignCenter)
    return sock


# ---------------------------------------------------------------------------
# 1A. ActivityLoreHeroCard
# ---------------------------------------------------------------------------


class ActivityLoreHeroCard(QFrame):
    """Etkinlik rehberinin en üstünde hikaye (lore), alıntı ve Boss Rehberi CTA kartı."""

    jump_to_bosses = Signal()

    def __init__(
        self,
        entry: PediaMechanicEntry,
        *,
        accent: str = "#F3CA63",
        show_boss_cta: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ActivityLoreHeroCard")
        self.setMinimumWidth(0)
        self._entry: PediaMechanicEntry = entry
        self._accent: str = accent or "#F3CA63"
        self._show_boss_cta: bool = bool(show_boss_cta)
        self._last_width: int = 960

        self._build_ui()
        self._apply_theme()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 11)
        root.setSpacing(12)

        self._icon_host = QVBoxLayout()
        self._icon_host.setContentsMargins(0, 0, 0, 0)
        self._icon_host.setSpacing(0)
        self._icon_sock: QFrame | None = None
        root.addLayout(self._icon_host, 0)

        body_col = QVBoxLayout()
        body_col.setContentsMargins(0, 0, 0, 0)
        body_col.setSpacing(6)

        self._top_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._top_box.setContentsMargins(0, 0, 0, 0)
        self._top_box.setSpacing(8)

        title_stack = QVBoxLayout()
        title_stack.setContentsMargins(0, 0, 0, 0)
        title_stack.setSpacing(3)

        self.badge_pill = _PillBadge()
        self.badge_pill.setObjectName("LoreHeroBadge")
        title_stack.addWidget(self.badge_pill, 0, Qt.AlignmentFlag.AlignLeft)

        self.heading_lbl = _WrapLabel()
        self.heading_lbl.setObjectName("LoreHeroHeading")
        title_stack.addWidget(self.heading_lbl)
        self._top_box.addLayout(title_stack, 1)

        self.boss_cta_btn = _ShrinkButton(min_hint_cap=44)
        self.boss_cta_btn.setObjectName("LoreJumpBossBtn")
        self.boss_cta_btn.setFixedHeight(28)
        self.boss_cta_btn.clicked.connect(self.jump_to_bosses.emit)
        self._top_box.addWidget(self.boss_cta_btn, 0, Qt.AlignmentFlag.AlignTop)

        body_col.addLayout(self._top_box)

        self.quote_frame = QFrame()
        self.quote_frame.setObjectName("LoreQuoteFrame")
        self.quote_frame.setMinimumWidth(0)
        qf_lay = QVBoxLayout(self.quote_frame)
        qf_lay.setContentsMargins(10, 6, 10, 6)
        qf_lay.setSpacing(0)
        self.quote_lbl = _WrapLabel()
        self.quote_lbl.setObjectName("LoreQuoteLabel")
        self.quote_lbl.setStyleSheet(
            "color:#F7DF9C;font-size:11px;font-style:italic;font-weight:600;background:transparent;"
        )
        qf_lay.addWidget(self.quote_lbl)
        body_col.addWidget(self.quote_frame)

        self.story_lbl = _WrapLabel()
        self.story_lbl.setObjectName("LoreStoryLabel")
        self.story_lbl.setStyleSheet(
            "color:#DCE5F5;font-size:11px;background:transparent;"
        )
        body_col.addWidget(self.story_lbl)

        root.addLayout(body_col, 1)

    def _apply_theme(self) -> None:
        acc = self._accent
        self.setStyleSheet(
            f"QFrame#ActivityLoreHeroCard {{"
            f" background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            f" stop:0 #141927, stop:0.65 #101420, stop:1 #16141C);"
            f" border:1px solid #2F3A54;"
            f" border-left:4px solid {acc};"
            f" border-radius:8px;"
            f"}}"
        )
        self.badge_pill.setStyleSheet(_pill_qss(acc, "#FFF3CE", "#241D11"))
        self.heading_lbl.setStyleSheet(
            f"color:{acc};font-size:14px;font-weight:800;background:transparent;"
        )
        self.quote_frame.setStyleSheet(
            f"QFrame#LoreQuoteFrame {{"
            f" background:#171B27;"
            f" border:1px solid #293247;"
            f" border-left:3px solid {acc};"
            f" border-radius:5px;"
            f"}}"
        )
        self.boss_cta_btn.setStyleSheet(
            f"QPushButton#LoreJumpBossBtn {{"
            f" background:#281F0F; color:#FFE8A3; border:1.5px solid {acc};"
            f" border-radius:5px; padding:3px 11px; font-size:11px; font-weight:800;"
            f"}}"
            f"QPushButton#LoreJumpBossBtn:hover {{"
            f" background:#382B14; color:#FFF8E0; border-color:#FFE28A;"
            f"}}"
        )

        _clear_layout(self._icon_host)
        icon_id = getattr(self._entry, "banner_icon_id", "") or "waystone_t15"
        self._icon_sock = _make_socket_box(
            icon_id,
            box_size=60,
            icon_size=50,
            border_hex=acc,
            bg_hex="#0B0F19",
        )
        self._icon_host.addWidget(self._icon_sock, 0, Qt.AlignmentFlag.AlignTop)
        self._icon_host.addStretch(1)

    def set_entry(
        self,
        entry: PediaMechanicEntry,
        *,
        accent: str = "#F3CA63",
        show_boss_cta: bool = True,
    ) -> None:
        self._entry = entry
        self._accent = accent or "#F3CA63"
        self._show_boss_cta = bool(show_boss_cta)
        self._apply_theme()
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.badge_pill.setText(t("endgame.lore.badge"))
        self.heading_lbl.setText(t("endgame.lore.what_is_title"))
        cta_txt = t("endgame.access.jump_bosses").replace("&", "&&")
        self.boss_cta_btn.setText(f"⚔ {cta_txt}")
        has_bosses = bool(getattr(self._entry, "bosses", ()))
        self.boss_cta_btn.setVisible(self._show_boss_cta and has_bosses)

        q_txt = loc_text(getattr(self._entry, "lore_quote", {})).strip()
        if q_txt:
            self.quote_lbl.setText(f"“{q_txt}”")
            self.quote_frame.show()
        else:
            self.quote_frame.hide()

        s_txt = loc_text(getattr(self._entry, "lore_story", {})).strip()
        self.story_lbl.setText(s_txt)
        self.story_lbl.setVisible(bool(s_txt))

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        self._last_width = int(width)
        target_dir = (
            QBoxLayout.Direction.LeftToRight
            if width >= 680
            else QBoxLayout.Direction.TopToBottom
        )
        if self._top_box.direction() != target_dir:
            self._top_box.setDirection(target_dir)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.width() > 0:
            self.apply_responsive_width(self.width())


# ---------------------------------------------------------------------------
# 1B. MechanicDeepDiveSection
# ---------------------------------------------------------------------------

_DEEP_DIVE_TAG_PALETTE: tuple[tuple[str, str, str], ...] = (
    # (border/accent, fg, bg)
    ("#F3CA63", "#FFF2C2", "#28200F"),
    ("#5EC4E8", "#CCF2FF", "#102333"),
    ("#5CE09A", "#CCFFE3", "#10261B"),
    ("#C084FC", "#EFE0FF", "#211332"),
)


class MechanicDeepDiveSection(QFrame):
    """Mekaniğin oyun içinde gerçekte nasıl işlediğini anlatan duyarlı 2/1 sütunlu kart bölümü."""

    def __init__(
        self,
        items: Sequence[PediaMechanicDeepDive],
        *,
        accent: str = "#F3CA63",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MechanicDeepDiveSection")
        self.setMinimumWidth(0)
        self._items: list[PediaMechanicDeepDive] = list(items)
        self._accent: str = accent or "#F3CA63"
        self._cols: int = 2
        self._cards: list[tuple[QFrame, _PillBadge, _WrapLabel, _WrapLabel, PediaMechanicDeepDive]] = []

        self.setStyleSheet(
            "QFrame#MechanicDeepDiveSection { background:transparent; border:none; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 2)
        root.setSpacing(6)

        self.title_lbl = _WrapLabel()
        self.title_lbl.setObjectName("DeepDiveSectionTitle")
        root.addWidget(self.title_lbl)

        self._grid_wrap = QWidget()
        self._grid_wrap.setMinimumWidth(0)
        self._grid = QGridLayout(self._grid_wrap)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(8)
        root.addWidget(self._grid_wrap)

        self._rebuild_cards()
        self.retranslate_ui()

    def _rebuild_cards(self) -> None:
        self._cards.clear()
        _clear_layout(self._grid)

        for idx, item in enumerate(self._items):
            bd_hex, fg_hex, bg_hex = _DEEP_DIVE_TAG_PALETTE[idx % len(_DEEP_DIVE_TAG_PALETTE)]
            card = QFrame()
            card.setObjectName("MechanicDeepDiveCard")
            card.setMinimumWidth(0)
            card.setStyleSheet(
                f"QFrame#MechanicDeepDiveCard {{"
                f" background:#121723; border:1px solid #2A344B;"
                f" border-top:2.5px solid {bd_hex}; border-radius:7px;"
                f"}}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(11, 9, 11, 10)
            cl.setSpacing(5)

            top_row = QHBoxLayout()
            top_row.setContentsMargins(0, 0, 0, 0)
            top_row.setSpacing(6)

            tag_pill = _PillBadge("", _pill_qss(bd_hex, fg_hex, bg_hex))
            top_row.addWidget(tag_pill, 0, Qt.AlignmentFlag.AlignTop)

            title_lbl = _WrapLabel()
            title_lbl.setStyleSheet("color:#F3F7FF;font-size:12px;font-weight:800;background:transparent;")
            top_row.addWidget(title_lbl, 1)
            cl.addLayout(top_row)

            body_lbl = _WrapLabel()
            body_lbl.setStyleSheet("color:#CBD5E8;font-size:11px;background:transparent;")
            cl.addWidget(body_lbl)
            cl.addStretch(1)

            self._cards.append((card, tag_pill, title_lbl, body_lbl, item))

        self._reflow_grid(self._cols, force=True)

    def _reflow_grid(self, cols: int, *, force: bool = False) -> None:
        cols = 2 if cols >= 2 else 1
        if not force and cols == self._cols:
            return
        self._cols = cols
        while self._grid.count():
            self._grid.takeAt(0)
        self._grid.setColumnStretch(0, 0)
        self._grid.setColumnStretch(1, 0)

        total = len(self._cards)
        for idx, (card, *_rest) in enumerate(self._cards):
            if cols == 2 and total % 2 == 1 and idx == total - 1:
                self._grid.addWidget(card, idx // 2, 0, 1, 2)
            else:
                self._grid.addWidget(card, idx // cols, idx % cols)
        for c in range(cols):
            self._grid.setColumnStretch(c, 1)
        self._grid.invalidate()
        self._grid_wrap.updateGeometry()

    def set_items(self, items: Sequence[PediaMechanicDeepDive], *, accent: str = "#F3CA63") -> None:
        self._items = list(items)
        self._accent = accent or "#F3CA63"
        self._rebuild_cards()
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.title_lbl.setText(f"◈ {t('endgame.mechanics.deep_title')}")
        self.title_lbl.setStyleSheet(
            f"color:{self._accent};font-size:12px;font-weight:800;padding-left:2px;background:transparent;"
        )
        for _card, tag_pill, title_lbl, body_lbl, item in self._cards:
            tag_txt = loc_text(item.tag).strip()
            tag_pill.setText(tag_txt)
            tag_pill.setVisible(bool(tag_txt))
            title_lbl.setText(loc_text(item.title))
            body_lbl.setText(loc_text(item.body))

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        self._reflow_grid(2 if width >= 760 else 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.width() > 0:
            self.apply_responsive_width(self.width())


# ---------------------------------------------------------------------------
# 2. InteractiveAtlasAccessWidget + _AtlasAccessMapCanvas
# ---------------------------------------------------------------------------

# Deterministic faint background Atlas minor nodes (normalized x, y in 0..1)
_BG_ATLAS_NODES: tuple[tuple[float, float, float], ...] = (
    (0.06, 0.22, 2.2), (0.11, 0.68, 2.5), (0.16, 0.16, 2.0), (0.21, 0.80, 2.4),
    (0.27, 0.28, 2.2), (0.33, 0.72, 2.8), (0.39, 0.18, 2.1), (0.45, 0.82, 2.3),
    (0.51, 0.24, 2.5), (0.57, 0.74, 2.2), (0.63, 0.16, 2.6), (0.69, 0.80, 2.1),
    (0.75, 0.27, 2.4), (0.81, 0.70, 2.5), (0.88, 0.20, 2.3), (0.93, 0.76, 2.2),
    (0.09, 0.44, 1.8), (0.30, 0.48, 2.0), (0.48, 0.52, 2.2), (0.68, 0.46, 2.0),
    (0.91, 0.48, 1.9),
)
_BG_ATLAS_EDGES: tuple[tuple[int, int], ...] = (
    (0, 2), (2, 4), (4, 6), (6, 8), (8, 10), (10, 12), (12, 14),
    (1, 3), (3, 5), (5, 7), (7, 9), (9, 11), (11, 13), (13, 15),
    (0, 16), (16, 1), (4, 17), (17, 5), (8, 18), (18, 9), (12, 19), (19, 13), (14, 20), (20, 15),
)


class _AtlasAccessMapCanvas(QWidget):
    """`QPainter` tabanlı etkileşimli PoE 2 Atlas harita rotası tuvali (HiDPI güvenli)."""

    step_selected = Signal(int)

    def __init__(
        self,
        nodes: Sequence[PediaAtlasAccessNode],
        *,
        accent: str = "#F3CA63",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("AtlasAccessMapCanvas")
        self.setMinimumWidth(0)
        self.setMinimumHeight(182)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

        self._nodes: list[PediaAtlasAccessNode] = list(nodes)
        self._accent: str = accent or "#F3CA63"
        self._selected_idx: int = 0
        self._hovered_idx: int = -1

    def set_nodes(self, nodes: Sequence[PediaAtlasAccessNode], *, accent: str = "#F3CA63") -> None:
        self._nodes = list(nodes)
        self._accent = accent or "#F3CA63"
        if not self._nodes:
            self._selected_idx = 0
        else:
            self._selected_idx = max(0, min(self._selected_idx, len(self._nodes) - 1))
        self._hovered_idx = -1
        self.update()

    def set_selected_index(self, index: int) -> None:
        if not self._nodes:
            return
        clamped = max(0, min(int(index), len(self._nodes) - 1))
        if clamped != self._selected_idx:
            self._selected_idx = clamped
            self.update()

    def _waypoint_geometry(self) -> tuple[list[QPointF], float]:
        w = max(220.0, float(self.width()))
        h = max(175.0, float(self.height()))
        n = len(self._nodes)
        if n == 0:
            return [], 20.0

        radius = 23.0 if w >= 540.0 else 19.0
        pad_x = max(radius + 26.0, min(92.0, w * 0.115))
        if pad_x * 2.0 >= w - 40.0:
            pad_x = max(radius + 14.0, w * 0.12)
        span_x = max(1.0, w - 2.0 * pad_x)

        y_base = h * 0.42
        y_amp = min(13.0, max(5.0, h * 0.065))
        if n == 1:
            return [QPointF(w * 0.5, y_base)], radius

        # Gentle organic Wraeclast trail wave across the Atlas
        patterns = {
            2: (0.65, -0.65),
            3: (0.85, -0.90, 0.35),
            4: (0.85, -0.95, 0.60, -0.75),
        }
        pat = patterns.get(n)
        pts: list[QPointF] = []
        for i in range(n):
            frac = i / float(n - 1)
            x = pad_x + frac * span_x
            if pat is not None:
                dy = pat[i] * y_amp
            else:
                dy = math.sin(frac * math.pi * 2.0 + 0.5) * y_amp
            pts.append(QPointF(x, y_base + dy))
        return pts, radius

    def _hit_test(self, pos: QPointF) -> int:
        pts, radius = self._waypoint_geometry()
        if not pts:
            return -1
        n = len(pts)
        col_half = max(36.0, (float(self.width()) / max(1, n)) * 0.45)
        for i, c in enumerate(pts):
            dx = pos.x() - c.x()
            dy = pos.y() - c.y()
            if (dx * dx + dy * dy) <= (radius + 13.0) ** 2:
                return i
            # Also allow clicking directly on the node's label block below
            if abs(dx) <= col_half and (c.y() <= pos.y() <= float(self.height()) - 6.0):
                return i
        return -1

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        hit = self._hit_test(event.position())
        if hit != self._hovered_idx:
            self._hovered_idx = hit
            self.setCursor(
                Qt.CursorShape.PointingHandCursor if hit >= 0 else Qt.CursorShape.ArrowCursor
            )
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hovered_idx != -1:
            self._hovered_idx = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(event.position())
            if hit >= 0:
                self._selected_idx = hit
                self.update()
                self.step_selected.emit(hit)
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        w = float(self.width())
        h = float(self.height())
        if w <= 4 or h <= 4:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        outer_rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        clip_path = QPainterPath()
        clip_path.addRoundedRect(outer_rect, 8.0, 8.0)
        p.setClipPath(clip_path)

        # 1. Deep Wraeclast void-parchment gradient + radial vignette
        bg_grad = QLinearGradient(0.0, 0.0, w, h)
        bg_grad.setColorAt(0.0, QColor("#0B0E15"))
        bg_grad.setColorAt(0.5, QColor("#111622"))
        bg_grad.setColorAt(1.0, QColor("#0C101A"))
        p.fillRect(outer_rect, bg_grad)

        acc_col = _safe_color(self._accent, "#F3CA63")
        rad_bg = QRadialGradient(w * 0.5, h * 0.42, max(w, h) * 0.62)
        rad_bg.setColorAt(0.0, _with_alpha(acc_col, 24))
        rad_bg.setColorAt(0.55, QColor(18, 25, 42, 20))
        rad_bg.setColorAt(1.0, QColor(4, 6, 11, 155))
        p.fillRect(outer_rect, rad_bg)

        # 2. Cartographic Atlas topography arcs & faint constellation web
        p.setBrush(Qt.BrushStyle.NoBrush)
        for mult, alpha in ((0.28, 22), (0.48, 16), (0.72, 12)):
            p.setPen(QPen(QColor(216, 178, 96, alpha), 1.0, Qt.PenStyle.DashLine))
            rx = w * mult
            ry = h * (mult * 1.15)
            p.drawEllipse(QPointF(w * 0.5, h * 0.46), rx, ry)

        # Faint constellation lines & dim minor Atlas nodes
        p.setPen(QPen(QColor(92, 112, 154, 42), 0.9))
        for a_i, b_i in _BG_ATLAS_EDGES:
            ax, ay, _ = _BG_ATLAS_NODES[a_i]
            bx, by, _ = _BG_ATLAS_NODES[b_i]
            p.drawLine(QPointF(ax * w, ay * h), QPointF(bx * w, by * h))

        p.setPen(Qt.PenStyle.NoPen)
        for nx, ny, nr in _BG_ATLAS_NODES:
            p.setBrush(QColor(135, 156, 198, 52))
            p.drawEllipse(QPointF(nx * w, ny * h), nr, nr)

        pts, radius = self._waypoint_geometry()
        n = len(self._nodes)

        # 3. Subtle biome aura clouds behind each waypoint
        for i, node in enumerate(self._nodes):
            c = pts[i]
            nc = _safe_color(node.color, self._accent)
            aura_r = radius * (2.5 if i == self._selected_idx else 1.85)
            aura = QRadialGradient(c, aura_r)
            aura.setColorAt(0.0, _with_alpha(nc, 66 if i == self._selected_idx else 34))
            aura.setColorAt(1.0, _with_alpha(nc, 0))
            p.setBrush(aura)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(c, aura_r, aura_r)

        # 4. Glowing golden/accent ley-lines with directional arrowheads
        for i in range(max(0, n - 1)):
            p0 = pts[i]
            p1 = pts[i + 1]
            mid_x = (p0.x() + p1.x()) * 0.5
            curve_lift = -14.0 if (i % 2 == 0) else 14.0
            ctrl = QPointF(mid_x, (p0.y() + p1.y()) * 0.5 + curve_lift)

            path = QPainterPath(p0)
            path.quadTo(ctrl, p1)

            is_active_seg = i < self._selected_idx
            seg_col = QColor("#F3CA63") if is_active_seg else _safe_color(self._accent, "#C89B3C")

            # Outer soft glow
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(
                QPen(
                    _with_alpha(seg_col, 72 if is_active_seg else 40),
                    5.5 if is_active_seg else 4.0,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            p.drawPath(path)

            # Core ley-line
            p.setPen(
                QPen(
                    _with_alpha(seg_col, 235 if is_active_seg else 155),
                    2.2 if is_active_seg else 1.7,
                    Qt.PenStyle.SolidLine if is_active_seg else Qt.PenStyle.DashLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            p.drawPath(path)

            # Directional arrowhead at t = 0.55 along quadratic Bézier
            t_mid = 0.55
            inv = 1.0 - t_mid
            ax = inv * inv * p0.x() + 2.0 * inv * t_mid * ctrl.x() + t_mid * t_mid * p1.x()
            ay = inv * inv * p0.y() + 2.0 * inv * t_mid * ctrl.y() + t_mid * t_mid * p1.y()
            tx = 2.0 * inv * (ctrl.x() - p0.x()) + 2.0 * t_mid * (p1.x() - ctrl.x())
            ty = 2.0 * inv * (ctrl.y() - p0.y()) + 2.0 * t_mid * (p1.y() - ctrl.y())
            ang = math.atan2(ty, tx)
            arrow_len = 7.5
            tip = QPointF(ax + math.cos(ang) * 3.0, ay + math.sin(ang) * 3.0)
            left_pt = QPointF(
                tip.x() - arrow_len * math.cos(ang - 0.52),
                tip.y() - arrow_len * math.sin(ang - 0.52),
            )
            right_pt = QPointF(
                tip.x() - arrow_len * math.cos(ang + 0.52),
                tip.y() - arrow_len * math.sin(ang + 0.52),
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_with_alpha(QColor("#FFE596") if is_active_seg else seg_col, 230))
            p.drawPolygon(QPolygonF([tip, left_pt, right_pt]))

        # 5. Waypoint Medallions + Icons + Step Badges + Non-Clipped Labels
        col_w = max(70.0, (w - 18.0) / max(1, n) - 6.0)
        compact = w < 540.0

        for i, node in enumerate(self._nodes):
            c = pts[i]
            nc = _safe_color(node.color, self._accent)
            is_sel = i == self._selected_idx
            is_hov = i == self._hovered_idx

            # Outer selection / hover halo rings
            if is_sel:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(255, 226, 138, 125), 5.0))
                p.drawEllipse(c, radius + 4.5, radius + 4.5)
                p.setPen(QPen(QColor("#FFE89E"), 2.0))
                p.drawEllipse(c, radius + 3.0, radius + 3.0)
            elif is_hov:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_with_alpha(nc, 175), 2.2))
                p.drawEllipse(c, radius + 3.5, radius + 3.5)

            # Dark obsidian circular medallion
            med_grad = QRadialGradient(c.x() - radius * 0.28, c.y() - radius * 0.28, radius * 1.4)
            med_grad.setColorAt(0.0, QColor("#21293C") if is_sel else QColor("#181E2D"))
            med_grad.setColorAt(1.0, QColor("#0B0E16"))
            p.setBrush(med_grad)
            p.setPen(QPen(QColor("#F3CA63") if is_sel else nc, 2.3 if is_sel else 1.8))
            p.drawEllipse(c, radius, radius)

            # Real item icon inside medallion (or fallback map_symbol)
            icon_px = int(round(radius * 1.38))
            pm = load_visual_item_pixmap(node.icon_id, icon_px, allow_fallback=False)
            if not pm.isNull():
                p.save()
                ic_clip = QPainterPath()
                ic_clip.addEllipse(c, radius - 3.0, radius - 3.0)
                p.setClipPath(ic_clip, Qt.ClipOperation.IntersectClip)
                p.drawPixmap(
                    int(round(c.x() - pm.width() * 0.5)),
                    int(round(c.y() - pm.height() * 0.5)),
                    pm,
                )
                p.restore()
            else:
                sym = (node.map_symbol or str(node.step)).strip()
                sym_font = QFont(self.font())
                sym_font.setPixelSize(int(round(radius * 0.85)))
                sym_font.setBold(True)
                p.setFont(sym_font)
                p.setPen(QColor("#FFF3CE"))
                p.drawText(
                    QRectF(c.x() - radius, c.y() - radius, radius * 2.0, radius * 2.0),
                    Qt.AlignmentFlag.AlignCenter,
                    sym,
                )

            # Numbered step badge (top-right corner of medallion)
            badge_r = 9.0
            bx = c.x() + radius * 0.72
            by = c.y() - radius * 0.72
            p.setBrush(QColor("#F3CA63") if is_sel else QColor("#151C2B"))
            p.setPen(QPen(QColor("#FFF6D1") if is_sel else nc, 1.4))
            p.drawEllipse(QPointF(bx, by), badge_r, badge_r)

            bf = QFont(self.font())
            bf.setPixelSize(10)
            bf.setBold(True)
            p.setFont(bf)
            p.setPen(QColor("#0B0E15") if is_sel else QColor("#EEF3FF"))
            p.drawText(
                QRectF(bx - badge_r, by - badge_r, badge_r * 2.0, badge_r * 2.0),
                Qt.AlignmentFlag.AlignCenter,
                str(node.step),
            )

            # Centered label + sublabel below (clamped inside canvas so never clipped)
            lbl_x = max(6.0, min(w - col_w - 6.0, c.x() - col_w * 0.5))
            lbl_y = c.y() + radius + 7.0
            avail_h = max(24.0, h - lbl_y - 5.0)

            lbl_font = QFont(self.font())
            lbl_font.setPixelSize(10 if compact else 11)
            lbl_font.setBold(True)
            p.setFont(lbl_font)
            fm_lbl = QFontMetrics(lbl_font)

            lbl_text = loc_text(node.label).strip()
            sub_text = loc_text(node.sublabel).strip()

            p.setPen(QColor("#FFF3CE") if is_sel else QColor("#E4ECFC"))
            if compact or not sub_text:
                lbl_rect = QRectF(lbl_x, lbl_y, col_w, avail_h)
                p.drawText(
                    lbl_rect,
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                    lbl_text,
                )
            else:
                elided_lbl = fm_lbl.elidedText(lbl_text, Qt.TextElideMode.ElideRight, int(col_w))
                line_h = float(fm_lbl.height())
                p.drawText(
                    QRectF(lbl_x, lbl_y, col_w, line_h + 2.0),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    elided_lbl,
                )
                sub_font = QFont(self.font())
                sub_font.setPixelSize(10)
                sub_font.setBold(False)
                p.setFont(sub_font)
                fm_sub = QFontMetrics(sub_font)
                elided_sub = fm_sub.elidedText(sub_text, Qt.TextElideMode.ElideRight, int(col_w))
                p.setPen(QColor("#D9B86A") if is_sel else QColor("#94A2BE"))
                p.drawText(
                    QRectF(lbl_x, lbl_y + line_h + 1.0, col_w, max(14.0, avail_h - line_h - 1.0)),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    elided_sub,
                )

        # 6. Outer antique gold/slate frame border
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#2F3B57"), 1.2))
        p.drawRoundedRect(outer_rect, 8.0, 8.0)

        p.end()


class _AtlasMapZoomDialog(QDialog):
    """In-game Atlas Haritası tam ekran önizleme ve yakınlaştırma dialogu."""

    def __init__(self, image_path: Path, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(780, 520)
        self.setStyleSheet("QDialog { background:#0A0E17; color:#F3F7FF; border:1px solid #2B364F; }")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("color:#F3CA63; font-size:13px; font-weight:800;")
        lay.addWidget(title_lbl)

        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_lbl.setStyleSheet("background:#05070B; border:1px solid #1F293D; border-radius:6px;")
        pm = QPixmap(str(image_path))
        if not pm.isNull():
            img_lbl.setPixmap(pm.scaled(740, 430, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        lay.addWidget(img_lbl, 1)

        close_btn = _ShrinkButton(min_hint_cap=50)
        close_btn.setText("Kapat / Close")
        close_btn.setFixedHeight(30)
        close_btn.clicked.connect(self.accept)
        close_btn.setStyleSheet(
            "QPushButton { background:#1E293B; color:#F8FAFC; border:1.5px solid #475569;"
            " border-radius:6px; padding:4px 16px; font-weight:700; }"
            "QPushButton:hover { background:#334155; border-color:#64748B; }"
        )
        lay.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignCenter)


class InteractiveAtlasAccessWidget(QFrame):
    """Etkileşimli Atlas Haritası erişim yolu (`_AtlasAccessMapCanvas` + adım butonları + detay inceleyici)."""

    step_selected = Signal(int)

    def __init__(
        self,
        nodes: Sequence[PediaAtlasAccessNode],
        *,
        title_key: str = "endgame.access.title",
        subtitle_key: str = "endgame.access.subtitle",
        accent: str = "#F3CA63",
        atlas_map_image_id: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("InteractiveAtlasAccessWidget")
        self.setMinimumWidth(0)

        self._nodes: list[PediaAtlasAccessNode] = list(nodes)
        self._title_key: str = title_key
        self._subtitle_key: str = subtitle_key
        self._accent: str = accent or "#F3CA63"
        self._atlas_map_image_id: str = str(atlas_map_image_id or "").strip()
        self._selected_idx: int = 0
        self._step_cols: int = 0
        self._step_btns: list[QPushButton] = []
        self._step_btn_group = QButtonGroup(self)
        self._step_btn_group.setExclusive(True)
        self._step_btn_group.idClicked.connect(self.select_step)

        self._build_ui()
        self._apply_outer_theme()
        self._rebuild_step_buttons()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 11)
        root.setSpacing(8)

        top_hdr = QHBoxLayout()
        top_hdr.setContentsMargins(0, 0, 0, 0)
        top_hdr.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        self.title_lbl = _WrapLabel()
        self.title_lbl.setObjectName("AtlasAccessTitle")
        title_col.addWidget(self.title_lbl)
        self.subtitle_lbl = _WrapLabel()
        self.subtitle_lbl.setObjectName("AtlasAccessSubtitle")
        self.subtitle_lbl.setStyleSheet("color:#9DA9C2;font-size:10px;background:transparent;")
        title_col.addWidget(self.subtitle_lbl)
        top_hdr.addLayout(title_col, 1)

        self.map_preview_btn = _ShrinkButton(min_hint_cap=44)
        self.map_preview_btn.setObjectName("AtlasMapPreviewBtn")
        self.map_preview_btn.setFixedHeight(26)
        self.map_preview_btn.clicked.connect(self._open_map_preview_dialog)
        self.map_preview_btn.setStyleSheet(
            "QPushButton#AtlasMapPreviewBtn {"
            " background:#162036; color:#D9E6FF; border:1.5px solid #3B82F6;"
            " border-radius:5px; padding:2px 9px; font-size:10px; font-weight:700;"
            "}"
            "QPushButton#AtlasMapPreviewBtn:hover {"
            " background:#213052; color:#FFFFFF; border-color:#60A5FA;"
            "}"
        )
        top_hdr.addWidget(self.map_preview_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top_hdr)

        # Custom QPainter PoE 2 Atlas Map Canvas
        self.map_canvas = _AtlasAccessMapCanvas(self._nodes, accent=self._accent)
        self.map_canvas.step_selected.connect(self.select_step)
        root.addWidget(self.map_canvas)

        # Inline clickable In-Game PoE 2 Atlas Map Preview (click to zoom)
        self.map_preview_card = QFrame()
        self.map_preview_card.setObjectName("AtlasInGameMapCard")
        self.map_preview_card.setMinimumWidth(0)
        self.map_preview_card.setStyleSheet(
            "QFrame#AtlasInGameMapCard {"
            " background:#0A0F1A; border:1px solid #263554; border-radius:7px;"
            "}"
        )
        mp_lay = QHBoxLayout(self.map_preview_card)
        mp_lay.setContentsMargins(8, 6, 8, 6)
        mp_lay.setSpacing(10)

        self.map_preview_thumb = QPushButton()
        self.map_preview_thumb.setObjectName("AtlasInGameMapThumb")
        self.map_preview_thumb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.map_preview_thumb.setFixedSize(160, 90)
        self.map_preview_thumb.setIconSize(QSize(156, 86))
        self.map_preview_thumb.setStyleSheet(
            "QPushButton#AtlasInGameMapThumb {"
            " background:#05070C; border:1.5px solid #3B82F6; border-radius:5px; padding:1px;"
            "}"
            "QPushButton#AtlasInGameMapThumb:hover {"
            " border-color:#93C5FD; background:#0F172A;"
            "}"
        )
        self.map_preview_thumb.clicked.connect(self._open_map_preview_dialog)
        mp_lay.addWidget(self.map_preview_thumb, 0, Qt.AlignmentFlag.AlignVCenter)

        self.map_preview_caption = _WrapLabel()
        self.map_preview_caption.setObjectName("AtlasInGameMapCaption")
        self.map_preview_caption.setStyleSheet(
            "color:#C8D8F2;font-size:11px;font-weight:700;background:transparent;"
        )
        mp_lay.addWidget(self.map_preview_caption, 1, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(self.map_preview_card)

        # Compact clickable step selector buttons (1, 2, 3, 4)
        self._step_bar_wrap = QWidget()
        self._step_bar_wrap.setMinimumWidth(0)
        self._step_grid = QGridLayout(self._step_bar_wrap)
        self._step_grid.setContentsMargins(0, 0, 0, 0)
        self._step_grid.setSpacing(5)
        root.addWidget(self._step_bar_wrap)

        # Selected Step Detail Inspector Card
        self.detail_card = QFrame()
        self.detail_card.setObjectName("AtlasAccessDetailCard")
        self.detail_card.setMinimumWidth(0)
        dl = QVBoxLayout(self.detail_card)
        dl.setContentsMargins(11, 9, 11, 10)
        dl.setSpacing(7)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(9)

        self._det_icon_host = QVBoxLayout()
        self._det_icon_host.setContentsMargins(0, 0, 0, 0)
        hdr.addLayout(self._det_icon_host, 0)

        hdr_text_col = QVBoxLayout()
        hdr_text_col.setContentsMargins(0, 0, 0, 0)
        hdr_text_col.setSpacing(3)

        title_line = QHBoxLayout()
        title_line.setContentsMargins(0, 0, 0, 0)
        title_line.setSpacing(6)
        self.det_step_pill = _PillBadge()
        title_line.addWidget(self.det_step_pill, 0, Qt.AlignmentFlag.AlignTop)
        self.det_title_lbl = _WrapLabel()
        self.det_title_lbl.setStyleSheet("color:#FFF3CE;font-size:13px;font-weight:800;background:transparent;")
        title_line.addWidget(self.det_title_lbl, 1)
        hdr_text_col.addLayout(title_line)

        self.det_sub_lbl = _WrapLabel()
        self.det_sub_lbl.setStyleSheet("color:#A9B6D1;font-size:10px;font-weight:600;background:transparent;")
        hdr_text_col.addWidget(self.det_sub_lbl)
        hdr.addLayout(hdr_text_col, 1)
        dl.addLayout(hdr)

        # Two side-by-side detail boxes: Clue & Action
        self._boxes_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._boxes_row.setContentsMargins(0, 0, 0, 0)
        self._boxes_row.setSpacing(8)

        self.clue_box = QFrame()
        self.clue_box.setObjectName("AtlasClueBox")
        self.clue_box.setMinimumWidth(0)
        self.clue_box.setStyleSheet(
            "QFrame#AtlasClueBox { background:#141824; border:1px solid #353D52;"
            " border-left:3px solid #F3CA63; border-radius:6px; }"
        )
        cb_l = QVBoxLayout(self.clue_box)
        cb_l.setContentsMargins(9, 7, 9, 8)
        cb_l.setSpacing(3)
        self.clue_hdr_lbl = _WrapLabel()
        self.clue_hdr_lbl.setStyleSheet("color:#F3CA63;font-size:10px;font-weight:800;background:transparent;")
        self.clue_body_lbl = _WrapLabel()
        self.clue_body_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
        cb_l.addWidget(self.clue_hdr_lbl)
        cb_l.addWidget(self.clue_body_lbl)
        cb_l.addStretch(1)
        self._boxes_row.addWidget(self.clue_box, 1)

        self.action_box = QFrame()
        self.action_box.setObjectName("AtlasActionBox")
        self.action_box.setMinimumWidth(0)
        self.action_box.setStyleSheet(
            "QFrame#AtlasActionBox { background:#101A19; border:1px solid #274840;"
            " border-left:3px solid #5CE09A; border-radius:6px; }"
        )
        ab_l = QVBoxLayout(self.action_box)
        ab_l.setContentsMargins(9, 7, 9, 8)
        ab_l.setSpacing(3)
        self.action_hdr_lbl = _WrapLabel()
        self.action_hdr_lbl.setStyleSheet("color:#5CE09A;font-size:10px;font-weight:800;background:transparent;")
        self.action_body_lbl = _WrapLabel()
        self.action_body_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
        ab_l.addWidget(self.action_hdr_lbl)
        ab_l.addWidget(self.action_body_lbl)
        ab_l.addStretch(1)
        self._boxes_row.addWidget(self.action_box, 1)

        dl.addLayout(self._boxes_row)
        root.addWidget(self.detail_card)

    def _apply_outer_theme(self) -> None:
        self.setStyleSheet(
            f"QFrame#InteractiveAtlasAccessWidget {{"
            f" background:#121622; border:1px solid #2B364F;"
            f" border-top:2px solid {self._accent}; border-radius:8px;"
            f"}}"
        )
        self.title_lbl.setStyleSheet(
            f"color:{self._accent};font-size:13px;font-weight:800;background:transparent;"
        )

    def _rebuild_step_buttons(self) -> None:
        for b in self._step_btns:
            self._step_btn_group.removeButton(b)
        self._step_btns.clear()
        _clear_layout(self._step_grid)

        if not self._nodes:
            self._step_bar_wrap.hide()
            return
        self._step_bar_wrap.show()

        for idx, node in enumerate(self._nodes):
            btn = _ShrinkButton(min_hint_cap=30)
            btn.setObjectName("AtlasStepBtn")
            btn.setCheckable(True)
            btn.setChecked(idx == self._selected_idx)
            btn.setFixedHeight(26)
            nc = _safe_color(node.color, self._accent).name()
            btn.setStyleSheet(
                f"QPushButton#AtlasStepBtn {{"
                f" background:#151B29; color:#C9D4EB; border:1px solid #2D3852;"
                f" border-radius:5px; padding:2px 7px; font-size:10px; font-weight:700;"
                f"}}"
                f"QPushButton#AtlasStepBtn:hover {{ border-color:{nc}; background:#1C2436; }}"
                f"QPushButton#AtlasStepBtn:checked {{"
                f" background:#282010; color:#FFF4CE; border:1.5px solid #F3CA63;"
                f"}}"
            )
            self._step_btn_group.addButton(btn, idx)
            self._step_btns.append(btn)

        self._reflow_step_buttons(self.width() if self.width() > 0 else 960, force=True)

    def _reflow_step_buttons(self, width: int, *, force: bool = False) -> None:
        if not self._step_btns:
            return
        n = len(self._step_btns)
        cols = n if width >= 700 else min(2, n)
        if not force and cols == self._step_cols:
            return
        self._step_cols = cols
        while self._step_grid.count():
            self._step_grid.takeAt(0)
        for c in range(max(4, n)):
            self._step_grid.setColumnStretch(c, 0)
        for idx, btn in enumerate(self._step_btns):
            self._step_grid.addWidget(btn, idx // cols, idx % cols)
        for c in range(cols):
            self._step_grid.setColumnStretch(c, 1)

    def _render_selected_detail(self) -> None:
        if not self._nodes:
            self.detail_card.hide()
            return
        self.detail_card.show()
        idx = max(0, min(self._selected_idx, len(self._nodes) - 1))
        node = self._nodes[idx]
        nc_hex = _safe_color(node.color, self._accent).name()

        self.detail_card.setStyleSheet(
            f"QFrame#AtlasAccessDetailCard {{"
            f" background:#0F141F; border:1px solid #2C364E;"
            f" border-left:3.5px solid {nc_hex}; border-radius:7px;"
            f"}}"
        )
        _clear_layout(self._det_icon_host)
        self._det_icon_host.addWidget(
            _make_socket_box(
                node.icon_id,
                box_size=46,
                icon_size=38,
                border_hex=nc_hex,
                bg_hex="#0B0F19",
            ),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

        self.det_step_pill.setText(f"#{node.step}")
        self.det_step_pill.setStyleSheet(_pill_qss(nc_hex, "#FFF5D6", "#1D2231"))
        self.det_title_lbl.setText(loc_text(node.label))
        sub_txt = loc_text(node.sublabel).strip()
        self.det_sub_lbl.setText(sub_txt)
        self.det_sub_lbl.setVisible(bool(sub_txt))

        self.clue_hdr_lbl.setText(f"◈ {t('endgame.access.clue_label')}")
        self.clue_body_lbl.setText(loc_text(node.visual_clue))
        self.action_hdr_lbl.setText(f"▸ {t('endgame.access.action_label')}")
        self.action_body_lbl.setText(loc_text(node.action))

        for i, btn in enumerate(self._step_btns):
            btn.blockSignals(True)
            btn.setChecked(i == idx)
            btn.blockSignals(False)

    def selected_index(self) -> int:
        return self._selected_idx

    def select_step(self, index: int) -> None:
        if not self._nodes:
            return
        clamped = max(0, min(int(index), len(self._nodes) - 1))
        self._selected_idx = clamped
        self.map_canvas.set_selected_index(clamped)
        self._render_selected_detail()
        self.step_selected.emit(clamped)

    def set_nodes(
        self,
        nodes: Sequence[PediaAtlasAccessNode],
        *,
        accent: str = "#F3CA63",
        atlas_map_image_id: str = "",
    ) -> None:
        self._nodes = list(nodes)
        self._accent = accent or "#F3CA63"
        if atlas_map_image_id:
            self._atlas_map_image_id = str(atlas_map_image_id).strip()
        self._selected_idx = 0
        self.map_canvas.set_nodes(self._nodes, accent=self._accent)
        self._apply_outer_theme()
        self._rebuild_step_buttons()
        self.retranslate_ui()

    def _open_map_preview_dialog(self) -> None:
        path = resolve_atlas_map_image_path(self._atlas_map_image_id)
        if path is not None and path.is_file():
            dlg = _AtlasMapZoomDialog(path, loc_text(self.title_lbl.text()).replace("✦", "").strip(), self)
            dlg.exec()

    def retranslate_ui(self) -> None:
        self.title_lbl.setText(f"✦ {t(self._title_key)}")
        self.subtitle_lbl.setText(t(self._subtitle_key))
        map_label = t("endgame.access.ingame_map_label")
        self.map_preview_btn.setText(f"🗺 {map_label}".replace("&", "&&"))
        map_path = resolve_atlas_map_image_path(self._atlas_map_image_id)
        has_map = bool(map_path and map_path.is_file())
        self.map_preview_btn.setVisible(has_map)
        self.map_preview_card.setVisible(has_map)
        if has_map and map_path is not None:
            pm = QPixmap(str(map_path))
            if not pm.isNull():
                scaled = pm.scaled(
                    156,
                    86,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.map_preview_thumb.setIcon(QIcon(scaled))
            self.map_preview_caption.setText(f"🗺 {map_label}")
            self.map_preview_thumb.setToolTip(map_label)
        for idx, btn in enumerate(self._step_btns):
            if idx < len(self._nodes):
                nd = self._nodes[idx]
                lbl = loc_text(nd.label).strip()
                short_lbl = lbl if len(lbl) <= 22 else (lbl[:20].rstrip() + "…")
                btn.setText(f"{nd.step}. {short_lbl}".replace("&", "&&"))
                btn.setToolTip(f"{nd.step}. {lbl}")
        self.map_canvas.update()
        self._render_selected_detail()

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        self._reflow_step_buttons(width)
        box_dir = (
            QBoxLayout.Direction.LeftToRight
            if width >= 680
            else QBoxLayout.Direction.TopToBottom
        )
        if self._boxes_row.direction() != box_dir:
            self._boxes_row.setDirection(box_dir)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.width() > 0:
            self.apply_responsive_width(self.width())


# ---------------------------------------------------------------------------
# 3. BossBattleShowcaseWidget + _BossArtworkBanner
# ---------------------------------------------------------------------------

_DMG_TYPE_PALETTE: dict[str, tuple[str, str, str]] = {
    # type -> (border, fg, bg)
    "physical": ("#94A3B8", "#E2E8F0", "#1E2430"),
    "fire": ("#F97316", "#FED7AA", "#2D160C"),
    "cold": ("#38BDF8", "#BAE6FD", "#0D2234"),
    "lightning": ("#FACC15", "#FEF08A", "#2A220B"),
    "chaos": ("#C084FC", "#F3E8FF", "#231233"),
}

_DANGER_PALETTE: dict[str, tuple[str, str, str, str]] = {
    # danger -> (border/accent, fg, bg, i18n_key)
    "oneshot": ("#DC2626", "#FECACA", "#3A1014", "endgame.boss.danger.oneshot"),
    "high": ("#D97706", "#FDE68A", "#33200B", "endgame.boss.danger.high"),
    "hazard": ("#9333EA", "#E9D5FF", "#251138", "endgame.boss.danger.hazard"),
}


class _BossArtworkBanner(QWidget):
    """16:9 boss görselini kırpmadan/bozmadan, alt koyu degrade isim şeridiyle çizen tuval."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BossArtworkBanner")
        self.setMinimumWidth(0)
        self.setMinimumHeight(195)
        self.setMaximumHeight(248)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._pixmap: QPixmap = QPixmap()
        self._boss_name: str = ""
        self._epithet: str = ""
        self._accent: str = "#F3CA63"

    def set_boss_visual(
        self,
        image_id: str,
        boss_name: str,
        epithet: str,
        *,
        accent: str = "#F3CA63",
    ) -> None:
        self._pixmap = load_boss_artwork_pixmap(image_id)
        self._boss_name = boss_name
        self._epithet = epithet
        self._accent = accent or "#F3CA63"
        self.update()

    def set_banner_height(self, height: int) -> None:
        h = max(170, min(255, int(height)))
        if self.minimumHeight() != h or self.maximumHeight() != h:
            self.setFixedHeight(h)

    def paintEvent(self, _event) -> None:  # noqa: N802
        w = float(self.width())
        h = float(self.height())
        if w <= 4 or h <= 4:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 8.0, 8.0)
        p.setClipPath(clip)

        if not self._pixmap.isNull():
            scaled = self._pixmap.scaled(
                int(math.ceil(w)),
                int(math.ceil(h)),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = max(0, (scaled.width() - int(round(w))) // 2)
            # Bias crop slightly toward upper-center so boss head/silhouette stays centered
            sy = max(0, int((scaled.height() - int(round(h))) * 0.32))
            p.drawPixmap(
                QRectF(0.0, 0.0, w, h),
                scaled,
                QRectF(float(sx), float(sy), w, h),
            )
        else:
            acc = _safe_color(self._accent, "#C89B3C")
            fb = QLinearGradient(0.0, 0.0, w, h)
            fb.setColorAt(0.0, QColor("#1D1418"))
            fb.setColorAt(0.55, QColor("#121522"))
            fb.setColorAt(1.0, _with_alpha(acc, 90))
            p.fillRect(rect, fb)

        # Dark vignette top edge & strong readable bottom scrim
        top_scrim = QLinearGradient(0.0, 0.0, 0.0, h * 0.25)
        top_scrim.setColorAt(0.0, QColor(8, 10, 16, 130))
        top_scrim.setColorAt(1.0, QColor(8, 10, 16, 0))
        p.fillRect(QRectF(0.0, 0.0, w, h * 0.26), top_scrim)

        bot_scrim = QLinearGradient(0.0, h * 0.42, 0.0, h)
        bot_scrim.setColorAt(0.0, QColor(7, 9, 14, 0))
        bot_scrim.setColorAt(0.55, QColor(7, 9, 14, 200))
        bot_scrim.setColorAt(1.0, QColor(7, 9, 14, 245))
        p.fillRect(QRectF(0.0, h * 0.40, w, h * 0.62), bot_scrim)

        # Boss Name + Epithet text overlay on bottom scrim
        text_w = max(40.0, w - 24.0)
        name_font = QFont(self.font())
        name_font.setPixelSize(16 if w >= 320 else 14)
        name_font.setBold(True)
        fm_n = QFontMetrics(name_font)

        epi_font = QFont(self.font())
        epi_font.setPixelSize(11)
        epi_font.setItalic(True)
        fm_e = QFontMetrics(epi_font)

        epi_h = float(fm_e.height()) if self._epithet else 0.0
        name_h = float(fm_n.height())
        base_y = h - 10.0 - epi_h - (2.0 if self._epithet else 0.0) - name_h

        p.setFont(name_font)
        p.setPen(QColor("#FFF4D2"))
        p.drawText(
            QRectF(12.0, base_y, text_w, name_h + 2.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            fm_n.elidedText(self._boss_name, Qt.TextElideMode.ElideRight, int(text_w)),
        )

        if self._epithet:
            p.setFont(epi_font)
            p.setPen(QColor("#E3C77C"))
            p.drawText(
                QRectF(12.0, base_y + name_h + 2.0, text_w, epi_h + 2.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                fm_e.elidedText(self._epithet, Qt.TextElideMode.ElideRight, int(text_w)),
            )

        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_safe_color(self._accent, "#C89B3C"), 1.6))
        p.drawRoundedRect(rect, 8.0, 8.0)
        p.end()


class BossBattleShowcaseWidget(QFrame):
    """Etkinlik boss'ları için interaktif Boss Vitrini, Savaş Taktikleri ve Özel Ödüller bileşeni."""

    market_search_requested = Signal(str)

    def __init__(
        self,
        bosses: Sequence[PediaBossEntry],
        *,
        accent: str = "#F3CA63",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BossBattleShowcaseWidget")
        self.setMinimumWidth(0)
        self.setStyleSheet("QFrame#BossBattleShowcaseWidget { background:transparent; border:none; }")

        self._bosses: list[PediaBossEntry] = list(bosses)
        self._accent: str = accent or "#F3CA63"
        self._selected_idx: int = 0
        self._last_width: int = 1040

        self._selector_btns: list[QPushButton] = []
        self._selector_group = QButtonGroup(self)
        self._selector_group.setExclusive(True)
        self._selector_group.idClicked.connect(self.select_boss)

        self._ability_cards: list[QFrame] = []
        self._ability_cols: int = 0
        self._drop_cards: list[QFrame] = []
        self._drop_cols: int = 0
        self._drop_market_btns: dict[str, QPushButton] = {}

        self._build_ui()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # 1. Optional Boss Selector Bar (shown if len(bosses) > 1)
        self.selector_bar = QFrame()
        self.selector_bar.setObjectName("BossSelectorBar")
        self.selector_bar.setMinimumWidth(0)
        self.selector_bar.setStyleSheet(
            "QFrame#BossSelectorBar { background:#111622; border:1px solid #2A354E; border-radius:7px; }"
        )
        sb_lay = QHBoxLayout(self.selector_bar)
        sb_lay.setContentsMargins(10, 6, 10, 6)
        sb_lay.setSpacing(6)
        self.selector_lbl = QLabel()
        self.selector_lbl.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:800;background:transparent;")
        sb_lay.addWidget(self.selector_lbl)
        self._selector_chips_lay = QHBoxLayout()
        self._selector_chips_lay.setContentsMargins(0, 0, 0, 0)
        self._selector_chips_lay.setSpacing(6)
        sb_lay.addLayout(self._selector_chips_lay)
        sb_lay.addStretch(1)
        root.addWidget(self.selector_bar)

        # 2. Hero Boss Visual + Dossier Card
        self.hero_card = QFrame()
        self.hero_card.setObjectName("BossHeroCard")
        self.hero_card.setMinimumWidth(0)
        self._hero_box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.hero_card)
        self._hero_box.setContentsMargins(12, 11, 12, 12)
        self._hero_box.setSpacing(12)

        self.artwork_banner = _BossArtworkBanner()
        self._hero_box.addWidget(self.artwork_banner, 5)

        dossier_col = QVBoxLayout()
        dossier_col.setContentsMargins(0, 0, 0, 0)
        dossier_col.setSpacing(6)

        self.lore_lbl = _WrapLabel()
        self.lore_lbl.setStyleSheet(
            "color:#E8D5A3;font-size:11px;font-style:italic;background:transparent;"
        )
        dossier_col.addWidget(self.lore_lbl)

        # Entry key + requirement row
        entry_frame = QFrame()
        entry_frame.setObjectName("BossEntryFrame")
        entry_frame.setMinimumWidth(0)
        entry_frame.setStyleSheet(
            "QFrame#BossEntryFrame { background:#111623; border:1px solid #2B364F; border-radius:6px; }"
        )
        ef_lay = QHBoxLayout(entry_frame)
        ef_lay.setContentsMargins(8, 6, 8, 6)
        ef_lay.setSpacing(8)
        self._entry_icon_host = QVBoxLayout()
        self._entry_icon_host.setContentsMargins(0, 0, 0, 0)
        ef_lay.addLayout(self._entry_icon_host, 0)
        self.entry_lbl = _WrapLabel()
        self.entry_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
        ef_lay.addWidget(self.entry_lbl, 1)
        dossier_col.addWidget(entry_frame)

        self.watch_video_btn = _ShrinkButton(min_hint_cap=44)
        self.watch_video_btn.setObjectName("BossWatchVideoBtn")
        self.watch_video_btn.setFixedHeight(26)
        self.watch_video_btn.clicked.connect(self._open_boss_video)
        self.watch_video_btn.setStyleSheet(
            "QPushButton#BossWatchVideoBtn {"
            " background:#2D1515; color:#FCA5A5; border:1.5px solid #EF4444;"
            " border-radius:5px; padding:2px 10px; font-size:11px; font-weight:800;"
            "}"
            "QPushButton#BossWatchVideoBtn:hover {"
            " background:#3F1D1D; color:#FEE2E2; border-color:#F87171;"
            "}"
        )
        dossier_col.addWidget(self.watch_video_btn)

        # Arena + Difficulty rows
        self.arena_lbl = _WrapLabel()
        self.arena_lbl.setStyleSheet("color:#CBD5E8;font-size:11px;background:transparent;")
        dossier_col.addWidget(self.arena_lbl)

        self.diff_lbl = _WrapLabel()
        self.diff_lbl.setStyleSheet("color:#CBD5E8;font-size:11px;background:transparent;")
        dossier_col.addWidget(self.diff_lbl)

        # Damage Types Badges Row
        dmg_row = QHBoxLayout()
        dmg_row.setContentsMargins(0, 0, 0, 0)
        dmg_row.setSpacing(5)
        self.dmg_title_lbl = QLabel()
        self.dmg_title_lbl.setStyleSheet("color:#9EB0CF;font-size:10px;font-weight:700;background:transparent;")
        dmg_row.addWidget(self.dmg_title_lbl)
        self._dmg_badges_lay = QHBoxLayout()
        self._dmg_badges_lay.setContentsMargins(0, 0, 0, 0)
        self._dmg_badges_lay.setSpacing(4)
        dmg_row.addLayout(self._dmg_badges_lay)
        dmg_row.addStretch(1)
        dossier_col.addLayout(dmg_row)

        # Defenses Tip & Arena Hazards highlight boxes
        self.defenses_box = QFrame()
        self.defenses_box.setObjectName("BossDefensesBox")
        self.defenses_box.setMinimumWidth(0)
        self.defenses_box.setStyleSheet(
            "QFrame#BossDefensesBox { background:#0F1C24; border:1px solid #244759;"
            " border-left:3px solid #38BDF8; border-radius:5px; }"
        )
        df_l = QVBoxLayout(self.defenses_box)
        df_l.setContentsMargins(9, 6, 9, 6)
        df_l.setSpacing(2)
        self.defenses_lbl = _WrapLabel()
        self.defenses_lbl.setStyleSheet("color:#D9EEFF;font-size:10.5px;background:transparent;")
        df_l.addWidget(self.defenses_lbl)
        dossier_col.addWidget(self.defenses_box)

        self.hazards_box = QFrame()
        self.hazards_box.setObjectName("BossHazardsBox")
        self.hazards_box.setMinimumWidth(0)
        self.hazards_box.setStyleSheet(
            "QFrame#BossHazardsBox { background:#201810; border:1px solid #593E1E;"
            " border-left:3px solid #F59E0B; border-radius:5px; }"
        )
        hz_l = QVBoxLayout(self.hazards_box)
        hz_l.setContentsMargins(9, 6, 9, 6)
        hz_l.setSpacing(2)
        self.hazards_lbl = _WrapLabel()
        self.hazards_lbl.setStyleSheet("color:#FDEBC8;font-size:10.5px;background:transparent;")
        hz_l.addWidget(self.hazards_lbl)
        dossier_col.addWidget(self.hazards_box)

        dossier_col.addStretch(1)
        self._hero_box.addLayout(dossier_col, 6)
        root.addWidget(self.hero_card)

        # 3. Abilities & Dodge Tactics Section
        self.abilities_hdr_lbl = _WrapLabel()
        self.abilities_hdr_lbl.setObjectName("BossAbilitiesTitle")
        root.addWidget(self.abilities_hdr_lbl)

        self._abilities_wrap = QWidget()
        self._abilities_wrap.setMinimumWidth(0)
        self._abilities_grid = QGridLayout(self._abilities_wrap)
        self._abilities_grid.setContentsMargins(0, 0, 0, 0)
        self._abilities_grid.setSpacing(8)
        root.addWidget(self._abilities_wrap)

        # 4. Boss-Exclusive Drops Strip
        self.drops_hdr_lbl = _WrapLabel()
        self.drops_hdr_lbl.setObjectName("BossDropsTitle")
        root.addWidget(self.drops_hdr_lbl)

        self._drops_wrap = QWidget()
        self._drops_wrap.setMinimumWidth(0)
        self._drops_grid = QGridLayout(self._drops_wrap)
        self._drops_grid.setContentsMargins(0, 0, 0, 0)
        self._drops_grid.setSpacing(8)
        root.addWidget(self._drops_wrap)

    def _rebuild_selector_chips(self) -> None:
        for b in self._selector_btns:
            self._selector_group.removeButton(b)
        self._selector_btns.clear()
        _clear_layout(self._selector_chips_lay)

        if len(self._bosses) <= 1:
            self.selector_bar.hide()
            return
        self.selector_bar.show()

        for idx, boss in enumerate(self._bosses):
            btn = _ShrinkButton(loc_text(boss.name).replace("&", "&&"), min_hint_cap=40)
            btn.setObjectName("BossSelectChip")
            btn.setCheckable(True)
            btn.setChecked(idx == self._selected_idx)
            btn.setFixedHeight(26)
            btn.setStyleSheet(
                f"QPushButton#BossSelectChip {{"
                f" background:#161C2A; color:#C8D3E8; border:1px solid #2F3A54;"
                f" border-radius:5px; padding:2px 10px; font-size:11px; font-weight:700;"
                f"}}"
                f"QPushButton#BossSelectChip:hover {{ border-color:{self._accent}; background:#1F273A; }}"
                f"QPushButton#BossSelectChip:checked {{"
                f" background:#2C2210; color:#FFF4CE; border:1.5px solid #F3CA63;"
                f"}}"
            )
            self._selector_group.addButton(btn, idx)
            self._selector_chips_lay.addWidget(btn)
            self._selector_btns.append(btn)

    def _render_active_boss(self) -> None:
        if not self._bosses:
            self.hero_card.hide()
            self.abilities_hdr_lbl.hide()
            self._abilities_wrap.hide()
            self.drops_hdr_lbl.hide()
            self._drops_wrap.hide()
            return

        self.hero_card.show()
        idx = max(0, min(self._selected_idx, len(self._bosses) - 1))
        boss = self._bosses[idx]
        acc = self._accent

        self.hero_card.setStyleSheet(
            f"QFrame#BossHeroCard {{"
            f" background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #141824, stop:1 #11141E);"
            f" border:1px solid #2F3A54; border-top:2.5px solid {acc}; border-radius:8px;"
            f"}}"
        )
        self.artwork_banner.set_boss_visual(
            boss.image_id,
            loc_text(boss.name),
            loc_text(boss.epithet),
            accent=acc,
        )

        lore_txt = loc_text(boss.lore).strip()
        self.lore_lbl.setText(lore_txt)
        self.lore_lbl.setVisible(bool(lore_txt))

        _clear_layout(self._entry_icon_host)
        self._entry_icon_host.addWidget(
            _make_socket_box(
                boss.entry_key_icon_id or "waystone_t15",
                box_size=38,
                icon_size=30,
                border_hex=acc,
                bg_hex="#0B0F19",
            ),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )
        self.entry_lbl.setText(
            f"<b style='color:{acc};'>{html.escape(t('endgame.boss.entry_label'))}:</b> "
            f"{html.escape(loc_text(boss.entry_requirement))}"
        )

        self.arena_lbl.setText(
            f"<b style='color:#9EB0CF;'>{html.escape(t('endgame.boss.arena_label'))}:</b> "
            f"{html.escape(loc_text(boss.arena))}"
        )
        self.diff_lbl.setText(
            f"<b style='color:#9EB0CF;'>{html.escape(t('endgame.boss.difficulty_label'))}:</b> "
            f"{html.escape(loc_text(boss.difficulty_tiers))}"
        )

        self.dmg_title_lbl.setText(f"{t('endgame.boss.damage_label')}:")
        _clear_layout(self._dmg_badges_lay)
        for dt in boss.damage_types:
            bd, fg, bg = _DMG_TYPE_PALETTE.get(dt, ("#94A3B8", "#E2E8F0", "#1E2430"))
            lbl_txt = t(f"endgame.dmg.{dt}")
            self._dmg_badges_lay.addWidget(_PillBadge(lbl_txt, _pill_qss(bd, fg, bg)))

        def_txt = loc_text(boss.defenses_tip).strip()
        self.defenses_lbl.setText(
            f"<b style='color:#38BDF8;'>🛡 {html.escape(t('endgame.boss.defenses_label'))}:</b> "
            f"{html.escape(def_txt)}"
        )
        self.defenses_box.setVisible(bool(def_txt))

        haz_txt = loc_text(boss.arena_layout_note).strip()
        self.hazards_lbl.setText(
            f"<b style='color:#F59E0B;'>⚠ {html.escape(t('endgame.boss.arena_hazards_label'))}:</b> "
            f"{html.escape(haz_txt)}"
        )
        self.hazards_box.setVisible(bool(haz_txt))

        # Abilities cards
        self.abilities_hdr_lbl.setText(f"⚔ {t('endgame.boss.abilities_title')}")
        self.abilities_hdr_lbl.setStyleSheet(
            f"color:{acc};font-size:13px;font-weight:800;padding-left:2px;background:transparent;"
        )
        self._ability_cards.clear()
        _clear_layout(self._abilities_grid)

        if boss.abilities:
            self.abilities_hdr_lbl.show()
            self._abilities_wrap.show()
            for ab in boss.abilities:
                self._ability_cards.append(self._make_ability_card(ab))
            self._reflow_abilities_grid(self._last_width, force=True)
        else:
            self.abilities_hdr_lbl.hide()
            self._abilities_wrap.hide()

        # Boss-exclusive drops
        self.drops_hdr_lbl.setText(f"✦ {t('endgame.boss.drops_title')}")
        self.drops_hdr_lbl.setStyleSheet(
            "color:#FFC08A;font-size:13px;font-weight:800;padding-left:2px;background:transparent;"
        )
        self._drop_cards.clear()
        self._drop_market_btns.clear()
        _clear_layout(self._drops_grid)

        if boss.signature_drops:
            self.drops_hdr_lbl.show()
            self._drops_wrap.show()
            for dr in boss.signature_drops:
                self._drop_cards.append(self._make_drop_card(dr))
            self._reflow_drops_grid(self._last_width, force=True)
        else:
            self.drops_hdr_lbl.hide()
            self._drops_wrap.hide()

        for i, btn in enumerate(self._selector_btns):
            btn.blockSignals(True)
            btn.setChecked(i == idx)
            btn.blockSignals(False)

        video_url = getattr(boss, "video_url", "").strip()
        if video_url:
            vid_lbl = t("endgame.boss.watch_video")
            if not vid_lbl.startswith("▶"):
                vid_lbl = f"▶ {vid_lbl}"
            self.watch_video_btn.setText(vid_lbl.replace("&", "&&"))
            self.watch_video_btn.show()
        else:
            self.watch_video_btn.hide()

    def _open_boss_video(self) -> None:
        idx = max(0, min(self._selected_idx, len(self._bosses) - 1))
        if idx < len(self._bosses):
            url = self._bosses[idx].video_url.strip()
            if url:
                QDesktopServices.openUrl(QUrl(url))

    def _make_ability_card(self, ab: PediaBossAbility) -> QFrame:
        bd_hex, fg_hex, bg_hex, d_key = _DANGER_PALETTE.get(
            ab.danger, _DANGER_PALETTE["high"]
        )
        card = QFrame()
        card.setObjectName("BossAbilityCard")
        card.setMinimumWidth(0)
        card.setStyleSheet(
            f"QFrame#BossAbilityCard {{"
            f" background:#121723; border:1px solid #2A344B;"
            f" border-left:3.5px solid {bd_hex}; border-radius:7px;"
            f"}}"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(10, 8, 10, 9)
        cl.setSpacing(5)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(6)
        nm_lbl = _WrapLabel(loc_text(ab.name))
        nm_lbl.setStyleSheet("color:#F4F7FF;font-size:12px;font-weight:800;background:transparent;")
        hdr.addWidget(nm_lbl, 1)

        phase_txt = loc_text(ab.phase).strip()
        if phase_txt:
            hdr.addWidget(
                _PillBadge(phase_txt, _pill_qss("#42506E", "#CBD5E8", "#171D2B")),
                0,
                Qt.AlignmentFlag.AlignTop,
            )

        danger_pill = _PillBadge(t(d_key), _pill_qss(bd_hex, fg_hex, bg_hex))
        danger_pill.setObjectName("BossDangerBadge")
        hdr.addWidget(danger_pill, 0, Qt.AlignmentFlag.AlignTop)
        cl.addLayout(hdr)

        tele_lbl = _WrapLabel(
            f"<b style='color:#FBBF24;'>{html.escape(t('endgame.boss.telegraph_label'))}:</b> "
            f"{html.escape(loc_text(ab.telegraph))}"
        )
        tele_lbl.setStyleSheet("color:#D4DDF0;font-size:11px;background:transparent;")
        cl.addWidget(tele_lbl)

        cp_box = QFrame()
        cp_box.setObjectName("BossCounterplayBox")
        cp_box.setMinimumWidth(0)
        cp_box.setStyleSheet(
            "QFrame#BossCounterplayBox { background:#0F1E18; border:1px solid #244F3D; border-radius:5px; }"
        )
        cpl = QVBoxLayout(cp_box)
        cpl.setContentsMargins(8, 5, 8, 5)
        cp_lbl = _WrapLabel(
            f"<b style='color:#5CE09A;'>▸ {html.escape(t('endgame.boss.counterplay_label'))}:</b> "
            f"{html.escape(loc_text(ab.counterplay))}"
        )
        cp_lbl.setStyleSheet("color:#D4F5E3;font-size:10.5px;background:transparent;")
        cpl.addWidget(cp_lbl)
        cl.addWidget(cp_box)
        cl.addStretch(1)
        return card

    def _make_drop_card(self, dr: PediaBossDrop) -> QFrame:
        card = QFrame()
        card.setObjectName("BossDropCard")
        card.setMinimumWidth(0)
        card.setStyleSheet(
            "QFrame#BossDropCard { background:#131722; border:1px solid #3A2A1E;"
            " border-left:3px solid #AF6025; border-radius:7px; }"
            "QFrame#BossDropCard:hover { border-color:#D88948; background:#181D2B; }"
        )
        row = QHBoxLayout(card)
        row.setContentsMargins(9, 8, 9, 8)
        row.setSpacing(9)

        row.addWidget(
            _make_socket_box(
                dr.icon_id,
                box_size=48,
                icon_size=40,
                border_hex="#AF6025",
                bg_hex="#140D09",
            ),
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        nm_lbl = _WrapLabel(loc_text(dr.name))
        nm_lbl.setStyleSheet("color:#FFC994;font-size:11.5px;font-weight:800;background:transparent;")
        col.addWidget(nm_lbl)

        if dr.market_query:
            mbtn = _ShrinkButton(
                f"🔍 {t('endgame.boss.search_market')}".replace("&", "&&"),
                min_hint_cap=36,
            )
            mbtn.setObjectName("BossDropMarketBtn")
            mbtn.setFixedHeight(23)
            mbtn.setToolTip(dr.market_query)
            mbtn.setStyleSheet(
                "QPushButton#BossDropMarketBtn {"
                " background:#221A10; color:#FFE59E; border:1px solid #C89B3C;"
                " border-radius:4px; padding:2px 8px; font-size:10px; font-weight:700;"
                "}"
                "QPushButton#BossDropMarketBtn:hover {"
                " background:#332614; color:#FFF7DD; border-color:#FFE082;"
                "}"
            )
            mbtn.clicked.connect(
                lambda _c=False, q=dr.market_query: self.market_search_requested.emit(q)
            )
            col.addWidget(mbtn, 0, Qt.AlignmentFlag.AlignLeft)
            self._drop_market_btns[dr.market_query] = mbtn

        col.addStretch(1)
        row.addLayout(col, 1)
        return card

    def _reflow_abilities_grid(self, width: int, *, force: bool = False) -> None:
        if not self._ability_cards:
            return
        cols = 2 if width >= 820 else 1
        if not force and cols == self._ability_cols:
            return
        self._ability_cols = cols
        while self._abilities_grid.count():
            self._abilities_grid.takeAt(0)
        self._abilities_grid.setColumnStretch(0, 0)
        self._abilities_grid.setColumnStretch(1, 0)
        total = len(self._ability_cards)
        for idx, card in enumerate(self._ability_cards):
            if cols == 2 and total % 2 == 1 and idx == total - 1:
                self._abilities_grid.addWidget(card, idx // 2, 0, 1, 2)
            else:
                self._abilities_grid.addWidget(card, idx // cols, idx % cols)
        for c in range(cols):
            self._abilities_grid.setColumnStretch(c, 1)

    def _reflow_drops_grid(self, width: int, *, force: bool = False) -> None:
        if not self._drop_cards:
            return
        max_cols = 3 if width >= 960 else (2 if width >= 640 else 1)
        cols = max(1, min(max_cols, len(self._drop_cards)))
        if not force and cols == self._drop_cols:
            return
        self._drop_cols = cols
        while self._drops_grid.count():
            self._drops_grid.takeAt(0)
        for c in range(3):
            self._drops_grid.setColumnStretch(c, 0)
        for idx, card in enumerate(self._drop_cards):
            self._drops_grid.addWidget(card, idx // cols, idx % cols)
        for c in range(cols):
            self._drops_grid.setColumnStretch(c, 1)

    def selected_boss_index(self) -> int:
        return self._selected_idx

    def select_boss(self, index: int) -> None:
        if not self._bosses:
            return
        clamped = max(0, min(int(index), len(self._bosses) - 1))
        self._selected_idx = clamped
        self._render_active_boss()

    def set_bosses(
        self,
        bosses: Sequence[PediaBossEntry],
        *,
        accent: str = "#F3CA63",
    ) -> None:
        self._bosses = list(bosses)
        self._accent = accent or "#F3CA63"
        self._selected_idx = 0
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.selector_lbl.setText(t("endgame.boss.select_label"))
        self._rebuild_selector_chips()
        self._render_active_boss()

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        self._last_width = int(width)
        wide = width >= 820
        hero_dir = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if self._hero_box.direction() != hero_dir:
            self._hero_box.setDirection(hero_dir)
        self.artwork_banner.set_banner_height(228 if wide else 196)
        self._reflow_abilities_grid(width)
        self._reflow_drops_grid(width)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.width() > 0:
            self.apply_responsive_width(self.width())


# ---------------------------------------------------------------------------
# 4. MasterDossierVisualPanel
# ---------------------------------------------------------------------------

_BENEFIT_CATEGORY_PALETTE: dict[str, tuple[str, str, str]] = {
    # category -> (border/accent, fg, bg)
    "crafting": ("#EAB308", "#FEF08A", "#2B220D"),
    "loot": ("#22C55E", "#BBF7D0", "#0E2618"),
    "progression": ("#38BDF8", "#BAE6FD", "#0E2233"),
    "economy": ("#A855F7", "#E9D5FF", "#221233"),
}


class MasterDossierVisualPanel(QFrame):
    """Atlas Ustaları karşılaşma sekmesi için Hikaye + İnteraktif Konum Haritası + 2x2 Fayda Paneli."""

    def __init__(
        self,
        master_pedia: PediaMasterEncounter,
        *,
        master_id: str,
        accent: str = "#F3CA63",
        crest_pixmap: QPixmap | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MasterDossierVisualPanel")
        self.setMinimumWidth(0)
        self.setStyleSheet("QFrame#MasterDossierVisualPanel { background:transparent; border:none; }")

        self._pedia: PediaMasterEncounter = master_pedia
        self._master_id: str = master_id
        self._accent: str = accent or "#F3CA63"
        self._crest_pixmap: QPixmap | None = crest_pixmap
        self._benefit_cards: list[tuple[QFrame, _PillBadge, _WrapLabel, _WrapLabel, PediaMasterBenefit]] = []
        self._benefit_cols: int = 2

        self._build_ui()
        self._apply_master_content()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # 1. Master Lore Card
        self.lore_card = QFrame()
        self.lore_card.setObjectName("MasterLoreCard")
        self.lore_card.setMinimumWidth(0)
        lc_row = QHBoxLayout(self.lore_card)
        lc_row.setContentsMargins(12, 10, 12, 11)
        lc_row.setSpacing(12)

        self._crest_host = QVBoxLayout()
        self._crest_host.setContentsMargins(0, 0, 0, 0)
        lc_row.addLayout(self._crest_host, 0)

        lc_col = QVBoxLayout()
        lc_col.setContentsMargins(0, 0, 0, 0)
        lc_col.setSpacing(5)

        self.lore_title_lbl = _WrapLabel()
        self.lore_title_lbl.setObjectName("MasterLoreTitle")
        lc_col.addWidget(self.lore_title_lbl)

        self.lore_quote_frame = QFrame()
        self.lore_quote_frame.setObjectName("MasterLoreQuoteFrame")
        self.lore_quote_frame.setMinimumWidth(0)
        lqf = QVBoxLayout(self.lore_quote_frame)
        lqf.setContentsMargins(9, 5, 9, 5)
        self.lore_quote_lbl = _WrapLabel()
        self.lore_quote_lbl.setStyleSheet(
            "color:#F7DF9C;font-size:11px;font-style:italic;font-weight:600;background:transparent;"
        )
        lqf.addWidget(self.lore_quote_lbl)
        lc_col.addWidget(self.lore_quote_frame)

        self.lore_story_lbl = _WrapLabel()
        self.lore_story_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
        lc_col.addWidget(self.lore_story_lbl)
        lc_row.addLayout(lc_col, 1)
        root.addWidget(self.lore_card)

        # 2. Interactive Atlas Location Map
        self.location_map = InteractiveAtlasAccessWidget(
            self._pedia.atlas_location_nodes,
            title_key="endgame.master.location_title",
            subtitle_key="endgame.master.location_subtitle",
            accent=self._accent,
        )
        root.addWidget(self.location_map)

        # 3. Player Benefits 2x2 Grid
        self.benefits_title_lbl = _WrapLabel()
        self.benefits_title_lbl.setObjectName("MasterBenefitsTitle")
        root.addWidget(self.benefits_title_lbl)

        self._benefits_wrap = QWidget()
        self._benefits_wrap.setMinimumWidth(0)
        self._benefits_grid = QGridLayout(self._benefits_wrap)
        self._benefits_grid.setContentsMargins(0, 0, 0, 0)
        self._benefits_grid.setSpacing(8)
        root.addWidget(self._benefits_wrap)

    def _apply_master_content(self) -> None:
        acc = self._accent
        self.lore_card.setStyleSheet(
            f"QFrame#MasterLoreCard {{"
            f" background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #141825, stop:1 #10141F);"
            f" border:1px solid #2D3852; border-left:4px solid {acc}; border-radius:8px;"
            f"}}"
        )
        self.lore_title_lbl.setStyleSheet(
            f"color:{acc};font-size:13px;font-weight:800;background:transparent;"
        )
        self.lore_quote_frame.setStyleSheet(
            f"QFrame#MasterLoreQuoteFrame {{"
            f" background:#171B28; border:1px solid #2A3348;"
            f" border-left:3px solid {acc}; border-radius:5px;"
            f"}}"
        )

        _clear_layout(self._crest_host)
        self._crest_host.addWidget(
            _make_socket_box(
                "waystone_t15",
                box_size=56,
                icon_size=46,
                border_hex=acc,
                bg_hex="#0C101A",
                custom_pixmap=self._crest_pixmap,
            ),
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        self._crest_host.addStretch(1)

        self.location_map.set_nodes(self._pedia.atlas_location_nodes, accent=acc)
        self.location_map.setVisible(bool(self._pedia.atlas_location_nodes))

        # Rebuild benefit cards
        self._benefit_cards.clear()
        _clear_layout(self._benefits_grid)
        benefits = getattr(self._pedia, "player_benefits", ())
        for bf in benefits:
            bd_hex, fg_hex, bg_hex = _BENEFIT_CATEGORY_PALETTE.get(
                bf.category, _BENEFIT_CATEGORY_PALETTE["progression"]
            )
            card = QFrame()
            card.setObjectName("MasterBenefitCard")
            card.setMinimumWidth(0)
            card.setStyleSheet(
                f"QFrame#MasterBenefitCard {{"
                f" background:#121723; border:1px solid #2A344B;"
                f" border-left:3.5px solid {bd_hex}; border-radius:7px;"
                f"}}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 9)
            cl.setSpacing(5)

            top_r = QHBoxLayout()
            top_r.setContentsMargins(0, 0, 0, 0)
            top_r.setSpacing(6)
            badge = _PillBadge("", _pill_qss(bd_hex, fg_hex, bg_hex))
            top_r.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            title = _WrapLabel()
            title.setStyleSheet(f"color:{fg_hex};font-size:12px;font-weight:800;background:transparent;")
            top_r.addWidget(title, 1)
            cl.addLayout(top_r)

            desc = _WrapLabel()
            desc.setStyleSheet("color:#CFD8EA;font-size:11px;background:transparent;")
            cl.addWidget(desc)
            cl.addStretch(1)
            self._benefit_cards.append((card, badge, title, desc, bf))

        has_benefits = bool(self._benefit_cards)
        self.benefits_title_lbl.setVisible(has_benefits)
        self._benefits_wrap.setVisible(has_benefits)
        self._reflow_benefits_grid(self._benefit_cols, force=True)

    def _reflow_benefits_grid(self, cols: int, *, force: bool = False) -> None:
        cols = 2 if cols >= 2 else 1
        if not force and cols == self._benefit_cols:
            return
        self._benefit_cols = cols
        while self._benefits_grid.count():
            self._benefits_grid.takeAt(0)
        self._benefits_grid.setColumnStretch(0, 0)
        self._benefits_grid.setColumnStretch(1, 0)
        for idx, (card, *_rest) in enumerate(self._benefit_cards):
            self._benefits_grid.addWidget(card, idx // cols, idx % cols)
        for c in range(cols):
            self._benefits_grid.setColumnStretch(c, 1)
        self._benefits_grid.invalidate()
        self._benefits_wrap.updateGeometry()

    def set_master(
        self,
        master_pedia: PediaMasterEncounter,
        *,
        master_id: str,
        accent: str = "#F3CA63",
        crest_pixmap: QPixmap | None = None,
    ) -> None:
        self._pedia = master_pedia
        self._master_id = master_id
        self._accent = accent or "#F3CA63"
        self._crest_pixmap = crest_pixmap
        self._apply_master_content()
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.lore_title_lbl.setText(f"◈ {t('endgame.master.lore_title')}")
        q_txt = loc_text(getattr(self._pedia, "lore_quote", {})).strip()
        if q_txt:
            self.lore_quote_lbl.setText(f"“{q_txt}”")
            self.lore_quote_frame.show()
        else:
            self.lore_quote_frame.hide()
        s_txt = loc_text(getattr(self._pedia, "lore_story", {})).strip()
        self.lore_story_lbl.setText(s_txt)
        self.lore_card.setVisible(bool(q_txt or s_txt))

        self.location_map.retranslate_ui()

        self.benefits_title_lbl.setText(f"✦ {t('endgame.master.benefits_title')}")
        self.benefits_title_lbl.setStyleSheet(
            f"color:{self._accent};font-size:12px;font-weight:800;padding-left:2px;background:transparent;"
        )
        for _card, badge, title, desc, bf in self._benefit_cards:
            b_txt = loc_text(bf.badge).strip()
            badge.setText(b_txt)
            badge.setVisible(bool(b_txt))
            title.setText(loc_text(bf.title))
            desc.setText(loc_text(bf.desc))

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        self.location_map.apply_responsive_width(width)
        self._reflow_benefits_grid(2 if width >= 760 else 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.width() > 0:
            self.apply_responsive_width(self.width())


__all__ = [
    "ActivityLoreHeroCard",
    "BossBattleShowcaseWidget",
    "InteractiveAtlasAccessWidget",
    "MasterDossierVisualPanel",
    "MechanicDeepDiveSection",
    "_AtlasAccessMapCanvas",
    "clear_visual_widget_pixmap_caches",
    "load_boss_artwork_pixmap",
    "load_visual_item_pixmap",
]

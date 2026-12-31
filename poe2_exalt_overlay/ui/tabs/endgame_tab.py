"""PoE 2 1.0 Oyun Sonu (Endgame) Rehberi — Yatay 10 Sekmeli Görsel Atlas Ağaçları, Mekanik & Eşya Ansiklopedisi, Conquerors, Ustalar ve Kontrol Listesi."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import html
from pathlib import Path
import sys
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...atlas_tree_map import (
    AtlasTreeMap,
    load_atlas_tree_map,
    match_recommended_node_ids,
    prune_atlas_disconnected_nodes,
    reset_atlas_tree_map_cache,
    search_atlas_nodes,
    shortest_atlas_path_to_node,
)
from ...build_profile import BuildProfile
from ...conquerors_client import (
    ATLAS_POE2DB_URL,
    CONQUERORS_NEWS_API_URL,
    CONQUERORS_POE2DB_URL,
    FACTION_COLORS,
    FACTION_ORDER,
    CastleRecord,
    ConquerorsSnapshot,
    filter_castles,
    is_frontline_castle,
)
from ...endgame_guide import (
    ENDGAME_GOALS,
    MAX_MASTER_POINTS,
    AtlasMasterGuide,
    AtlasNodeDecisionGuide,
    AtlasTreeDetailedGuide,
    AtlasTreeGuide,
    AtlasTreePreset,
    EndgameGuideData,
    EndgameRecommendation,
    clear_endgame_cache,
    load_atlas_tree_guides,
    load_endgame_checklist,
    load_endgame_guide,
    load_master_allocations,
    loc_list,
    loc_text,
    recommend_choice_option,
    recommend_endgame_for_build,
    recommend_preset_for_tree,
    save_endgame_checklist,
    save_master_allocations,
)
from ...endgame_pedia import (
    EndgamePediaData,
    PediaLootItem,
    clear_endgame_pedia_cache,
    load_endgame_pedia,
)
from ...i18n import t
from ..atlas_tree_canvas import AtlasTreeCanvas, clear_atlas_art_cache, make_atlas_tree_icon
from ..castle_map_canvas import CastleWarMapCanvas
from ..endgame_visual_widgets import (
    ActivityLoreHeroCard,
    BossBattleShowcaseWidget,
    InteractiveAtlasAccessWidget,
    MasterDossierVisualPanel,
    MechanicDeepDiveSection,
    clear_visual_widget_pixmap_caches,
)
from ..master_stone_tablet import (
    MASTER_VISUAL_THEMES,
    MasterStoneTabletWidget,
    _get_styled_crest_pixmap,
    _MasterLoadoutCard,
    clear_glyph_pixmap_cache,
    get_master_crest_pixmap,
    glyph_display_name,
)

MISOXSHIRU_ABYSS_VIDEO_URL = "https://youtu.be/Euogs6ywvmw"

# Exact 10-tab horizontal top sub-tab bar order mandated by user UX redesign:
TOP_TAB_ORDER: tuple[str, ...] = (
    "core",        # [0] Ana Atlas
    "abyss",       # [1] Abyss
    "breach",      # [2] Breach
    "delirium",    # [3] Delirium
    "expedition",  # [4] Expedition
    "ritual",      # [5] Ritual
    "temple",      # [6] Vaal Temple
    "conquerors",  # [7] Conquerors
    "masters",     # [8] Atlas Ustaları
    "guide",       # [9] Rehber · Kontrol
)
ATLAS_TOP_TAB_IDS: tuple[str, ...] = TOP_TAB_ORDER[:7]
ATLAS_TREE_TO_TOP_INDEX: dict[str, int] = {tid: idx for idx, tid in enumerate(ATLAS_TOP_TAB_IDS)}

_MASTER_ORDER: tuple[str, ...] = ("doryani", "hilda", "jado")
_MASTER_SHORT_NAMES: dict[str, dict[str, str]] = {
    "doryani": {
        "tr": "Doryani",
        "en": "Doryani",
        "zh": "多里亚尼 (Doryani)",
        "zh-tw": "多里亞尼 (Doryani)",
    },
    "hilda": {
        "tr": "Hilda",
        "en": "Hilda",
        "zh": "希尔达 (Hilda)",
        "zh-tw": "希爾達 (Hilda)",
    },
    "jado": {
        "tr": "Jado",
        "en": "Jado",
        "zh": "贾多 (Jado)",
        "zh-tw": "賈多 (Jado)",
    },
}

_LOOT_CATEGORY_PALETTE: dict[str, tuple[str, str, str, str]] = {
    # category -> (socket_border_hex, socket_bg_hex, badge_bg_hex, title_fg_hex)
    "keys": ("#D8A848", "#0B0F19", "#2A2110", "#FFE59E"),
    "currency": ("#5EC4E8", "#0A111B", "#112334", "#CCF2FF"),
    "uniques": ("#AF6025", "#130C08", "#2B160B", "#FFC08A"),
}

_NPC_TO_TOP_TAB: dict[str, int] = {
    "varric": 7,            # Conquerors
    "makoru": 4,            # Expedition
    "ailith": 2,            # Breach
    "aoife": 5,             # Ritual
    "lurking_creature": 1,  # Abyss
    "tangmazu_willow": 3,   # Delirium
    "doryani_temple": 6,    # Vaal Temple
}

# ---------------------------------------------------------------------------
# Official PoE 2 Endgame Item & Master Crest Icon Loaders (Cached Lossless PNGs)
# ---------------------------------------------------------------------------

_ENDGAME_ITEM_PIXMAP_CACHE: dict[tuple[str, int], QPixmap] = {}
_MASTER_TAB_PIXMAP_CACHE: dict[tuple[str, int, bool], QPixmap] = {}


def clear_endgame_item_pixmap_cache() -> None:
    """Clears all cached endgame item and master crest tab `QPixmap` buffers."""
    _ENDGAME_ITEM_PIXMAP_CACHE.clear()
    _MASTER_TAB_PIXMAP_CACHE.clear()


def _resolve_endgame_item_icon_path(icon_id: str) -> Path | None:
    slug = str(icon_id or "").strip()
    if not slug:
        return None
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "poe2_exalt_overlay" / "assets" / "endgame_items" / f"{slug}.png")
        candidates.append(Path(meipass) / "assets" / "endgame_items" / f"{slug}.png")
    pkg_root = Path(__file__).resolve().parent.parent.parent  # poe2_exalt_overlay/
    candidates.append(pkg_root / "assets" / "endgame_items" / f"{slug}.png")
    for cand in candidates:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _make_fallback_item_pixmap(icon_id: str, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(icon_id or "item"))
    palettes = ("#D8A848", "#5EC4E8", "#AF6025", "#5CE09A")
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


def get_endgame_item_pixmap(icon_id: str, size: int = 56) -> QPixmap:
    """Returns a crisp centered `size x size` `QPixmap` for `assets/endgame_items/<icon_id>.png`."""
    slug = str(icon_id or "").strip()
    target = max(16, int(size))
    cache_key = (slug, target)
    cached = _ENDGAME_ITEM_PIXMAP_CACHE.get(cache_key)
    if cached is not None and not cached.isNull():
        return cached

    path = _resolve_endgame_item_icon_path(slug)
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
            ox = (target - scaled.width()) // 2
            oy = (target - scaled.height()) // 2
            p.drawPixmap(ox, oy, scaled)
            p.end()
            _ENDGAME_ITEM_PIXMAP_CACHE[cache_key] = canvas
            return canvas

    fallback = _make_fallback_item_pixmap(slug, target)
    _ENDGAME_ITEM_PIXMAP_CACHE[cache_key] = fallback
    return fallback


def _resolve_master_tab_asset_path(master_id: str, *, active: bool = True) -> Path | None:
    mid = str(master_id or "doryani").strip().lower()
    state = "active" if active else "inactive"
    rel_names = (f"tab_{mid}_{state}.png", f"tab_{mid}_active.png", f"crest_{mid}.png")
    pkg_root = Path(__file__).resolve().parent.parent.parent
    meipass = getattr(sys, "_MEIPASS", None)
    for fname in rel_names:
        candidates: list[Path] = []
        if meipass:
            candidates.append(Path(meipass) / "poe2_exalt_overlay" / "assets" / "masters" / fname)
            candidates.append(Path(meipass) / "assets" / "masters" / fname)
        candidates.append(pkg_root / "assets" / "masters" / fname)
        for cand in candidates:
            try:
                if cand.is_file():
                    return cand
            except OSError:
                continue
    return None


def get_master_tab_pixmap(master_id: str, size: int = 22, *, active: bool = True) -> QPixmap:
    """Returns official Master crest `QPixmap` (`tab_{id}_active.png` or `crest_{id}.png`) scaled to `size`."""
    mid = str(master_id or "doryani").strip().lower()
    target = max(14, int(size))
    key = (mid, target, bool(active))
    cached = _MASTER_TAB_PIXMAP_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached

    src_pm: QPixmap | None = None
    tab_path = _resolve_master_tab_asset_path(mid, active=active)
    if tab_path is not None and tab_path.name.startswith("tab_"):
        loaded = QPixmap(str(tab_path))
        if not loaded.isNull():
            src_pm = loaded
    if src_pm is None:
        src_pm = _get_styled_crest_pixmap(mid, active=active)
    if src_pm.isNull():
        src_pm = get_master_crest_pixmap(mid)

    scaled = src_pm.scaled(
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
    _MASTER_TAB_PIXMAP_CACHE[key] = canvas
    return canvas


def _load_pedia_safe() -> EndgamePediaData:
    """Loads `EndgamePediaData` from `endgame_pedia.py`."""
    return load_endgame_pedia()


def _clear_pedia_cache_safe() -> None:
    clear_endgame_pedia_cache()


# ---------------------------------------------------------------------------
# Layout & Shrink-Safe Responsive UI Helpers
# ---------------------------------------------------------------------------


def _clear_layout_safe(layout: QLayout) -> None:
    """Dinamik yerleşimdeki tüm alt widget'ları hayalet çizim bırakmadan temizler."""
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
                _clear_layout_safe(sub)


def _make_scroll_area(content: QWidget, *, min_w: int = 0, min_h: int = 110) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setMinimumHeight(min_h)
    area.setMinimumWidth(min_w)
    content.setMinimumWidth(0)
    area.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    if not content.objectName():
        content.setObjectName("EndgameScrollInner")
    content.setStyleSheet(f"QWidget#{content.objectName()} {{ background: transparent; }}")
    area.setWidget(content)
    return area


def _pill_style(border_hex: str, text_hex: str, bg_hex: str = "#161B28") -> str:
    return (
        f"background:{bg_hex};color:{text_hex};border:1px solid {border_hex};"
        "border-radius:4px;padding:2px 7px;font-size:10px;font-weight:700;"
    )


def _card_frame(object_name: str = "SurfaceCard", extra_qss: str = "") -> QFrame:
    frame = QFrame()
    frame.setObjectName(object_name)
    frame.setMinimumWidth(0)
    if extra_qss:
        qss = extra_qss if "{" in extra_qss else f"QFrame#{object_name} {{ {extra_qss} }}"
        frame.setStyleSheet(qss)
    return frame


def _make_item_socket_frame(
    icon_id: str,
    *,
    box_size: int = 64,
    icon_size: int = 56,
    border_hex: str = "#D8A848",
    bg_hex: str = "#0B0F19",
    custom_pixmap: QPixmap | None = None,
) -> QFrame:
    """Dark obsidian-gold PoE 2 item socket frame displaying a real centered item/mechanic PNG."""
    sock = QFrame()
    sock.setObjectName("PoeItemSocket")
    sock.setFixedSize(box_size, box_size)
    sock.setStyleSheet(
        f"QFrame#PoeItemSocket {{"
        f" background-color:{bg_hex};"
        f" border:1.5px solid {border_hex};"
        f" border-radius:6px;"
        f"}}"
    )
    lay = QVBoxLayout(sock)
    lay.setContentsMargins(2, 2, 2, 2)
    lay.setSpacing(0)
    ic_lbl = QLabel()
    ic_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    ic_lbl.setStyleSheet("background:transparent;border:none;")
    pm = custom_pixmap if (custom_pixmap is not None and not custom_pixmap.isNull()) else get_endgame_item_pixmap(icon_id, icon_size)
    ic_lbl.setPixmap(pm)
    lay.addWidget(ic_lbl, 1, Qt.AlignmentFlag.AlignCenter)
    return sock


def _truncate_visual_width(text: str, max_units: int = 16) -> str:
    """CJK/tam-genişlik karakterleri 2 birim sayarak çip etiketini tüm dillerde sabit piksel genişliğinde keser."""
    s = (text or "").strip()
    if not s:
        return ""
    units = 0
    out_chars: list[str] = []
    for ch in s:
        w = 2 if ord(ch) >= 0x2E80 else 1
        if units + w > max_units:
            return "".join(out_chars).rstrip(" ·,&-—") + "…"
        out_chars.append(ch)
        units += w
    return s


class _ChoiceOptionRowFrame(QFrame):
    """PoE 2 oyun içi '1 / 2 / 3' çoktan seçmeli düğüm inceleyici satırı (tıklanabilir kart)."""

    clicked = Signal(int)

    def __init__(self, option_index: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.option_index = int(option_index)
        self.setObjectName("ChoiceOptionRow")
        self.setMinimumWidth(0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def click(self) -> None:
        self.clicked.emit(self.option_index)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.option_index)
            event.accept()
            return
        super().mousePressEvent(event)


class _MastersWrapLabel(QLabel):
    """Word-wrapping QLabel that preserves heightForWidth while contributing 0px to minWidth."""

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
        return QSize(min(sh.width(), 220), sh.height())


class _MastersPillLabel(QLabel):
    """Single-line-preferred pill badge QLabel that wraps & shrinks to 0px minWidth when narrow."""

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
        natural_w = fm.horizontalAdvance(self.text()) + 20
        sh = super().sizeHint()
        return QSize(min(260, max(natural_w, sh.width())), max(20, sh.height()))


class _MastersChipButton(QPushButton):
    """Shrink-safe QPushButton that never inflates horizontal minimumSizeHint across verbose locales."""

    def __init__(self, text: str = "", *, min_hint_cap: int = 34, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._min_hint_cap = min_hint_cap
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(min(self._min_hint_cap, sh.width()), sh.height())


class EndgameTabWidget(QWidget):
    """Dashboard 'Oyun Sonu (Endgame)' sekmesi — 10 Yatay Üst Sekme + Tam Genişlik Atlas + Mekanik & Eşya Rehberi."""

    open_cheatsheet_requested = Signal(str, str)  # (section, query)
    open_market_search_requested = Signal(str)
    open_regex_chips_requested = Signal(list)
    open_build_tab_requested = Signal()
    open_ascendancy_tab_requested = Signal()
    open_craft_tab_requested = Signal()
    open_shop_tab_requested = Signal()
    open_exchange_subtab_requested = Signal()
    conquerors_refresh_requested = Signal(bool)  # (force)
    open_url_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None, *, checklist_path: Path | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(0)
        self._checklist_path = checklist_path
        self._data: EndgameGuideData = load_endgame_guide()
        self._tree_guides: dict[str, AtlasTreeDetailedGuide] = load_atlas_tree_guides()
        self._atlas_map: AtlasTreeMap = load_atlas_tree_map()
        self._pedia: Any = _load_pedia_safe()
        self._profile: BuildProfile | None = None
        self._goal: str = "build_auto"
        self._search_query: str = ""
        self._selected_tree_id: str = "core"
        self._selected_preset_by_tree: dict[str, str | None] = {}
        self._manual_preset_trees: set[str] = set()
        self._custom_allocated_by_tree: dict[str, frozenset[int]] = {}
        self._user_choice_overrides: dict[tuple[str, int], int] = {}

        # Loot category filter state ("all" | "keys" | "currency" | "uniques")
        self._atlas_loot_cat: str = "all"
        self._conq_loot_cat: str = "all"

        saved_master, self._master_allocations = load_master_allocations(self._checklist_path)
        self._selected_master_id: str = saved_master or "doryani"
        init_alloc = self._master_allocations.get(self._selected_master_id) or []
        if init_alloc:
            self._selected_glyph_id: str = init_alloc[0]
        else:
            init_master = next(
                (m for m in self._data.atlas_masters if m.id == self._selected_master_id),
                None,
            )
            self._selected_glyph_id = (
                init_master.glyphs[0].id
                if (init_master is not None and init_master.glyphs and init_master.id != "doryani")
                else "stitch_the_flesh"
            )
        self._master_rules_visible: bool = True
        self._last_responsive_width: int = 1240
        self._is_two_col_wide: bool = True
        self._is_step_wide: int = 4

        self._npc_category: str = "all"
        self._npc_grid_cols: int = 2
        self._npc_card_widgets: list[QWidget] = []
        self._checked_ids: set[str] = load_endgame_checklist(self._checklist_path)
        self._rec: EndgameRecommendation = recommend_endgame_for_build(None, self._goal)

        self._conquerors_snapshot: ConquerorsSnapshot | None = None
        self._conquerors_loading: bool = False
        self._conquerors_auto_requested: bool = False
        self._conq_faction_filter: str = "all"
        self._conq_status_filter: str = "all"
        self._conq_search_text: str = ""
        self._selected_castle_index: int | None = None

        self._tree_btn_refs: dict[str, QPushButton] = {}
        self._preset_btn_refs: dict[str, QPushButton] = {}
        self._choice_opt_refs: dict[int, _ChoiceOptionRowFrame] = {}
        self._atlas_loot_cat_btns: dict[str, QPushButton] = {}
        self._conq_loot_cat_btns: dict[str, QPushButton] = {}
        self._loot_market_btns: dict[str, QPushButton] = {}
        self._master_reward_market_btns: dict[str, QPushButton] = {}
        self.master_sel_btns: dict[str, QPushButton] = {}
        self._master_btn_refs: dict[str, QPushButton] = {}
        self._glyph_btn_refs: dict[str, QPushButton] = {}
        self._loadout_btn_refs: list[_MasterLoadoutCard] = []
        self._npc_chip_refs: dict[str, QPushButton] = {}
        self._checkbox_refs: dict[str, QCheckBox] = {}
        self._conq_fac_chips: dict[str, QPushButton] = {}
        self._conq_status_chips: dict[str, QPushButton] = {}
        self._atlas_guide_visual_widgets: list[QWidget] = []
        self._conq_guide_visual_widgets: list[QWidget] = []
        self._atlas_boss_showcase: BossBattleShowcaseWidget | None = None
        self._conq_boss_showcase: BossBattleShowcaseWidget | None = None
        self._master_dossier_panel: MasterDossierVisualPanel | None = None
        self._responsive_dirty: set[str] = set()
        self._saved_horiz_ratio: float = 0.35

        from ..theme import ensure_fusion_style

        ensure_fusion_style()
        self._build_ui()
        self.retranslate_ui()

    # ------------------------------------------------------------------
    # Top-Level UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # --- Row 1: Compact Header + Build DNA + Goal + Search ---
        header_card = _card_frame("GoldCard")
        hdr_lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, header_card)
        hdr_lay.setContentsMargins(10, 6, 10, 6)
        hdr_lay.setSpacing(6)
        self._endgame_hdr_box = hdr_lay

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_lbl = QLabel()
        self.title_lbl.setMinimumWidth(0)
        self.title_lbl.setStyleSheet("color:#F3CA63;font-size:14px;font-weight:700;background:transparent;")
        self.title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.subtitle_lbl = QLabel()
        self.subtitle_lbl.setMinimumWidth(0)
        self.subtitle_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        self.subtitle_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.subtitle_lbl)
        hdr_lay.addLayout(title_col, 1)

        hdr_ctrl_row = QHBoxLayout()
        hdr_ctrl_row.setContentsMargins(0, 0, 0, 0)
        hdr_ctrl_row.setSpacing(6)

        self.dna_pill = _MastersPillLabel("", _pill_style("#3E4C6C", "#DDE6F7", "#141A26"))
        self.dna_pill.setObjectName("BadgePill")
        hdr_ctrl_row.addWidget(self.dna_pill)

        self.jump_build_btn = _MastersChipButton(min_hint_cap=36)
        self.jump_build_btn.setObjectName("ChipButton")
        self.jump_build_btn.setFixedHeight(25)
        self.jump_build_btn.clicked.connect(self.open_build_tab_requested.emit)
        hdr_ctrl_row.addWidget(self.jump_build_btn)

        self.goal_combo = QComboBox()
        self.goal_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.goal_combo.setMinimumContentsLength(17)
        self.goal_combo.setMinimumWidth(90)
        self.goal_combo.setFixedHeight(25)
        self.goal_combo.currentIndexChanged.connect(self._on_goal_changed)
        hdr_ctrl_row.addWidget(self.goal_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(80)
        self.search_edit.setMaximumWidth(195)
        self.search_edit.setFixedHeight(25)
        self.search_edit.textChanged.connect(self._on_search_changed)
        hdr_ctrl_row.addWidget(self.search_edit, 1)
        hdr_lay.addLayout(hdr_ctrl_row)

        root.addWidget(header_card)

        # --- Row 2: 10 Horizontal Top Tabs (7 Atlas Trees + Conquerors + Atlas Ustaları + Rehber · Kontrol) ---
        self.mode_frame = _card_frame("ModeSwitchFrame")
        self._mode_grid = QGridLayout(self.mode_frame)
        self._mode_grid.setContentsMargins(6, 4, 6, 4)
        self._mode_grid.setHorizontalSpacing(4)
        self._mode_grid.setVerticalSpacing(4)

        self.sub_group = QButtonGroup(self)
        self.sub_group.setExclusive(True)
        self.sub_btns: list[QPushButton] = []
        for idx, tab_id in enumerate(TOP_TAB_ORDER):
            btn = _MastersChipButton(min_hint_cap=32)
            btn.setObjectName("ModeTabBtn")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setFixedHeight(27)
            btn.setIconSize(QSize(16, 16))
            btn.setStyleSheet(
                "QPushButton#ModeTabBtn { padding: 2px 7px; font-size: 11px; font-weight: 700; }"
            )
            if tab_id in ATLAS_TREE_TO_TOP_INDEX:
                btn.setIcon(make_atlas_tree_icon(tab_id, 16, active=True))
                self._tree_btn_refs[tab_id] = btn
            self.sub_group.addButton(btn, idx)
            self.sub_btns.append(btn)

        self.boss_guide_btn = _MastersChipButton(min_hint_cap=38)
        self.boss_guide_btn.setObjectName("GoldOutlineBtn")
        self.boss_guide_btn.setFixedHeight(26)
        self.boss_guide_btn.setStyleSheet("padding: 2px 8px; font-size: 11px; font-weight: 700;")
        self.boss_guide_btn.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", ""))

        self._mode_layout_mode: str = ""
        self._relayout_mode_bar(self._last_responsive_width)
        root.addWidget(self.mode_frame)

        # --- Row 3: 10-Page Main Content Stack (0..6 host single shared AtlasTreeWorkspace!) ---
        self.sub_stack = QStackedWidget()
        self.sub_stack.setMinimumWidth(0)
        self.sub_group.idClicked.connect(self._on_sub_tab_clicked)

        self._atlas_host_pages: list[QWidget] = []
        self._atlas_host_lays: list[QVBoxLayout] = []
        for _idx in range(len(ATLAS_TOP_TAB_IDS)):
            host = QWidget()
            host.setMinimumWidth(0)
            h_lay = QVBoxLayout(host)
            h_lay.setContentsMargins(0, 0, 0, 0)
            h_lay.setSpacing(0)
            self._atlas_host_pages.append(host)
            self._atlas_host_lays.append(h_lay)
            self.sub_stack.addWidget(host)

        self._build_shared_atlas_workspace()
        self._atlas_host_lays[0].addWidget(self.atlas_workspace)

        self._build_conquerors_page()  # [7]
        self._build_masters_page()     # [8]
        self._build_guide_ref_page()   # [9]

        root.addWidget(self.sub_stack, 1)

    def _make_subnav_strip(
        self,
        count: int,
        on_clicked: Callable[[int], None],
    ) -> tuple[QFrame, QButtonGroup, list[QPushButton]]:
        strip = _card_frame(
            "SubNavStrip",
            "QFrame#SubNavStrip { background:#111622; border:1px solid #283249; border-radius:6px; }",
        )
        lay = QHBoxLayout(strip)
        lay.setContentsMargins(5, 3, 5, 3)
        lay.setSpacing(5)
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        btns: list[QPushButton] = []
        for idx in range(count):
            b = _MastersChipButton(min_hint_cap=30)
            b.setObjectName("SubNavBtn")
            b.setCheckable(True)
            b.setChecked(idx == 0)
            b.setFixedHeight(26)
            b.setIconSize(QSize(15, 15))
            grp.addButton(b, idx)
            lay.addWidget(b)
            btns.append(b)
        lay.addStretch(1)
        grp.idClicked.connect(on_clicked)
        return strip, grp, btns

    # ------------------------------------------------------------------
    # Shared 7-Tree Atlas Workspace (Top Tabs 0..6, 3 Inner Sub-Tabs)
    # ------------------------------------------------------------------

    def _build_shared_atlas_workspace(self) -> None:
        self.atlas_workspace = QWidget()
        self.atlas_workspace.setMinimumWidth(0)
        ws_lay = QVBoxLayout(self.atlas_workspace)
        ws_lay.setContentsMargins(0, 0, 0, 0)
        ws_lay.setSpacing(6)

        (
            self.atlas_inner_strip,
            self.atlas_inner_group,
            self.atlas_inner_btns,
        ) = self._make_subnav_strip(4, self._on_atlas_inner_tab_clicked)
        ws_lay.addWidget(self.atlas_inner_strip)

        self.atlas_inner_stack = QStackedWidget()
        self.atlas_inner_stack.setMinimumWidth(0)
        ws_lay.addWidget(self.atlas_inner_stack, 1)

        # --- Inner Sub-Tab 0: <Adı> Atlas Ağacı (Left ~35% Tree Canvas | Right ~65% Explanations) ---
        self.atlas_detail_inner = QWidget()
        self.atlas_detail_inner.setMinimumWidth(0)
        self.atlas_detail_lay = QVBoxLayout(self.atlas_detail_inner)
        self.atlas_detail_lay.setContentsMargins(2, 2, 2, 4)
        self.atlas_detail_lay.setSpacing(6)

        self.atlas_hero_lay = QVBoxLayout()
        self.atlas_hero_lay.setContentsMargins(0, 0, 0, 0)
        self.atlas_detail_lay.addLayout(self.atlas_hero_lay, 0)

        self.atlas_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.atlas_splitter.setObjectName("AtlasWorkspaceSplitter")
        self.atlas_splitter.setMinimumWidth(0)
        self.atlas_splitter.setChildrenCollapsible(False)
        self.atlas_splitter.setHandleWidth(6)
        self.atlas_splitter.setStyleSheet(
            "QSplitter#AtlasWorkspaceSplitter::handle:horizontal {"
            " background:#1D2536; border-left:1px solid #2A354E; border-right:1px solid #101520;"
            " margin:2px 1px; border-radius:2px;"
            "}"
            "QSplitter#AtlasWorkspaceSplitter::handle:horizontal:hover { background:#C89B3C; }"
            "QSplitter#AtlasWorkspaceSplitter::handle:vertical {"
            " background:#1D2536; border-top:1px solid #2A354E; border-bottom:1px solid #101520;"
            " margin:1px 2px; border-radius:2px;"
            "}"
            "QSplitter#AtlasWorkspaceSplitter::handle:vertical:hover { background:#C89B3C; }"
        )

        # Pane 0 (Left ~35%): Compact Tree Toolbar + Full-Height AtlasTreeCanvas
        self.atlas_left_tree_card = _card_frame("SurfaceCard")
        c_lay = QVBoxLayout(self.atlas_left_tree_card)
        c_lay.setContentsMargins(7, 6, 7, 7)
        c_lay.setSpacing(4)

        tb = QHBoxLayout()
        tb.setSpacing(4)
        self.atlas_view_single_btn = _MastersChipButton(min_hint_cap=28)
        self.atlas_view_single_btn.setObjectName("ChipButton")
        self.atlas_view_single_btn.setCheckable(True)
        self.atlas_view_single_btn.setChecked(True)
        self.atlas_view_single_btn.setFixedHeight(24)
        self.atlas_view_single_btn.clicked.connect(lambda: self._set_atlas_overview(False))

        self.atlas_view_all_btn = _MastersChipButton(min_hint_cap=28)
        self.atlas_view_all_btn.setObjectName("ChipButton")
        self.atlas_view_all_btn.setCheckable(True)
        self.atlas_view_all_btn.setFixedHeight(24)
        self.atlas_view_all_btn.clicked.connect(lambda: self._set_atlas_overview(True))

        self.atlas_view_grp = QButtonGroup(self)
        self.atlas_view_grp.setExclusive(True)
        self.atlas_view_grp.addButton(self.atlas_view_single_btn, 0)
        self.atlas_view_grp.addButton(self.atlas_view_all_btn, 1)
        tb.addWidget(self.atlas_view_single_btn)
        tb.addWidget(self.atlas_view_all_btn)
        tb.addStretch(1)

        self.atlas_zoom_out_btn = QPushButton("−")
        self.atlas_zoom_out_btn.setObjectName("ChipButton")
        self.atlas_zoom_out_btn.setFixedSize(24, 24)
        self.atlas_zoom_out_btn.setStyleSheet("padding:0px;font-size:14px;font-weight:700;")
        self.atlas_zoom_out_btn.clicked.connect(lambda: self.atlas_canvas.zoom_by(1.0 / 1.25))

        self.atlas_zoom_in_btn = QPushButton("+")
        self.atlas_zoom_in_btn.setObjectName("ChipButton")
        self.atlas_zoom_in_btn.setFixedSize(24, 24)
        self.atlas_zoom_in_btn.setStyleSheet("padding:0px;font-size:14px;font-weight:700;")
        self.atlas_zoom_in_btn.clicked.connect(lambda: self.atlas_canvas.zoom_by(1.25))

        self.atlas_fit_btn = _MastersChipButton(min_hint_cap=26)
        self.atlas_fit_btn.setObjectName("ChipButton")
        self.atlas_fit_btn.setFixedHeight(24)
        self.atlas_fit_btn.clicked.connect(lambda: self.atlas_canvas.fit_current())

        tb.addWidget(self.atlas_zoom_out_btn)
        tb.addWidget(self.atlas_zoom_in_btn)
        tb.addWidget(self.atlas_fit_btn)
        c_lay.addLayout(tb)

        self.atlas_legend_lbl = _MastersWrapLabel()
        self.atlas_legend_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        c_lay.addWidget(self.atlas_legend_lbl)

        # Persistent AtlasTreeCanvas (shared across all 7 trees, fills 100% of left pane height!)
        self.atlas_canvas = AtlasTreeCanvas(self._atlas_map)
        self.atlas_canvas.setMinimumWidth(0)
        self.atlas_canvas.setMinimumHeight(250)
        self.atlas_canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.atlas_canvas.node_selected.connect(self._on_atlas_node_selected)
        self.atlas_canvas.node_toggle_requested.connect(self.toggle_atlas_node_allocation)
        self.atlas_canvas.tree_clicked_in_overview.connect(self._on_atlas_overview_tree_clicked)
        c_lay.addWidget(self.atlas_canvas, 1)

        # Pane 1 (Right ~65%): Dedicated Scrollable Explanations (Meta Rota + Inspector + Quick Stages)
        self.atlas_right_inner = QWidget()
        self.atlas_right_inner.setObjectName("AtlasRightScrollInner")
        self.atlas_right_inner.setMinimumWidth(0)
        self.atlas_right_lay = QVBoxLayout(self.atlas_right_inner)
        self.atlas_right_lay.setContentsMargins(2, 0, 4, 6)
        self.atlas_right_lay.setSpacing(7)

        # 1. 1-Click Meta Preset Route Selector Bar
        self.atlas_preset_wrap = _card_frame(
            "AtlasPresetBar",
            "QFrame#AtlasPresetBar { background:#111725; border:1px solid #2A354E; border-radius:6px; }",
        )
        self.atlas_preset_lay = QVBoxLayout(self.atlas_preset_wrap)
        self.atlas_preset_lay.setContentsMargins(8, 5, 8, 5)
        self.atlas_preset_lay.setSpacing(4)
        self.atlas_right_lay.addWidget(self.atlas_preset_wrap)

        # 2. Rich Node Decision Guide & In-Game [1 / 2 / 3] Choice Inspector Card
        self.atlas_inspector_card = _card_frame(
            "AtlasInspectorCard",
            "QFrame#AtlasInspectorCard { background:#101520; border:1px solid #2E3A55; border-radius:6px; }",
        )
        self.atlas_inspector_card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        i_root = QVBoxLayout(self.atlas_inspector_card)
        i_root.setContentsMargins(10, 7, 10, 8)
        i_root.setSpacing(6)

        i_hdr = QHBoxLayout()
        i_hdr.setSpacing(6)
        self.atlas_node_badge = _MastersPillLabel("", _pill_style("#3E4C6C", "#DDE6F7", "#141A26"))
        i_hdr.addWidget(self.atlas_node_badge, 0, Qt.AlignmentFlag.AlignTop)

        self.atlas_node_tier_pill = _MastersPillLabel()
        self.atlas_node_tier_pill.hide()
        i_hdr.addWidget(self.atlas_node_tier_pill, 0, Qt.AlignmentFlag.AlignTop)

        self.atlas_node_preset_pill = _MastersPillLabel()
        self.atlas_node_preset_pill.hide()
        i_hdr.addWidget(self.atlas_node_preset_pill, 0, Qt.AlignmentFlag.AlignTop)

        self.atlas_node_info_lbl = _MastersWrapLabel()
        self.atlas_node_info_lbl.setStyleSheet("color:#D9E2F3;font-size:11px;background:transparent;")
        i_hdr.addWidget(self.atlas_node_info_lbl, 1)

        self.atlas_node_plan_btn = _MastersChipButton(min_hint_cap=28)
        self.atlas_node_plan_btn.setObjectName("AtlasNodePlanBtn")
        self.atlas_node_plan_btn.setMinimumWidth(0)
        self.atlas_node_plan_btn.setFixedHeight(22)
        self.atlas_node_plan_btn.clicked.connect(self._on_inspector_plan_btn_clicked)
        self.atlas_node_plan_btn.hide()
        i_hdr.addWidget(self.atlas_node_plan_btn, 0, Qt.AlignmentFlag.AlignTop)
        i_root.addLayout(i_hdr)

        self.atlas_node_guide_box = _card_frame(
            "AtlasNodeGuideBox",
            "QFrame#AtlasNodeGuideBox { background:#151B29; border:1px solid #2A354D;"
            " border-left:3px solid #E8B84B; border-radius:5px; }",
        )
        g_lay = QVBoxLayout(self.atlas_node_guide_box)
        g_lay.setContentsMargins(9, 6, 9, 6)
        g_lay.setSpacing(3)
        self.atlas_node_guide_lbl = _MastersWrapLabel()
        self.atlas_node_guide_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
        g_lay.addWidget(self.atlas_node_guide_lbl)
        self.atlas_node_guide_box.hide()
        i_root.addWidget(self.atlas_node_guide_box)

        self.atlas_choice_box = _card_frame(
            "AtlasChoiceBox",
            "QFrame#AtlasChoiceBox { background:#141210; border:1px solid #7A5E29; border-radius:6px; }",
        )
        ch_lay = QVBoxLayout(self.atlas_choice_box)
        ch_lay.setContentsMargins(9, 7, 9, 8)
        ch_lay.setSpacing(5)
        self.atlas_choice_note_lbl = _MastersWrapLabel()
        self.atlas_choice_note_lbl.setStyleSheet(
            "color:#E8D39E;font-size:10px;font-style:italic;background:transparent;"
        )
        ch_lay.addWidget(self.atlas_choice_note_lbl)
        self.atlas_choice_options_lay = QVBoxLayout()
        self.atlas_choice_options_lay.setContentsMargins(0, 0, 0, 0)
        self.atlas_choice_options_lay.setSpacing(5)
        ch_lay.addLayout(self.atlas_choice_options_lay)
        self.atlas_choice_box.hide()
        i_root.addWidget(self.atlas_choice_box)

        self.atlas_right_lay.addWidget(self.atlas_inspector_card)

        # 3. Active-Tree Progression Stages & Traps Quick-Reference Card (with 1-click `⌖` canvas focus)
        self.atlas_quick_stages_wrap = _card_frame(
            "AtlasQuickStagesCard",
            "QFrame#AtlasQuickStagesCard { background:#101520; border:1px solid #263148; border-radius:6px; }",
        )
        self.atlas_quick_stages_lay = QVBoxLayout(self.atlas_quick_stages_wrap)
        self.atlas_quick_stages_lay.setContentsMargins(9, 7, 9, 8)
        self.atlas_quick_stages_lay.setSpacing(5)
        self.atlas_right_lay.addWidget(self.atlas_quick_stages_wrap)
        self.atlas_right_lay.addStretch(1)

        self.atlas_right_scroll = _make_scroll_area(self.atlas_right_inner, min_w=0, min_h=120)

        self.atlas_splitter.addWidget(self.atlas_left_tree_card)
        self.atlas_splitter.addWidget(self.atlas_right_scroll)
        self.atlas_splitter.setStretchFactor(0, 35)
        self.atlas_splitter.setStretchFactor(1, 65)
        self.atlas_splitter.setSizes([385, 715])
        self.atlas_splitter.splitterMoved.connect(self._on_atlas_splitter_moved)

        self.atlas_detail_lay.addWidget(self.atlas_splitter, 1)

        self.atlas_detail_scroll = _make_scroll_area(self.atlas_detail_inner, min_w=0, min_h=110)
        self.atlas_inner_stack.addWidget(self.atlas_detail_scroll)

        # --- Inner Sub-Tab 1: Rehber & Öneriler (Visual Mechanic Loop + Deep-Dive + Stages & Traps) ---
        self.atlas_guide_inner = QWidget()
        self.atlas_guide_inner.setMinimumWidth(0)
        self.atlas_guide_lay = QVBoxLayout(self.atlas_guide_inner)
        self.atlas_guide_lay.setContentsMargins(2, 2, 2, 8)
        self.atlas_guide_lay.setSpacing(8)
        self.atlas_guide_scroll = _make_scroll_area(self.atlas_guide_inner, min_w=0, min_h=110)
        self.atlas_inner_stack.addWidget(self.atlas_guide_scroll)

        # --- Inner Sub-Tab 2: Elde Edilen Eşyalar (Visual Exclusive Drops & Loot Table) ---
        self.atlas_loot_inner = QWidget()
        self.atlas_loot_inner.setMinimumWidth(0)
        self.atlas_loot_lay = QVBoxLayout(self.atlas_loot_inner)
        self.atlas_loot_lay.setContentsMargins(2, 2, 2, 8)
        self.atlas_loot_lay.setSpacing(8)
        self.atlas_loot_scroll = _make_scroll_area(self.atlas_loot_inner, min_w=0, min_h=110)
        self.atlas_inner_stack.addWidget(self.atlas_loot_scroll)

        # --- Inner Sub-Tab 3: Bosslar & Savaş (Interactive Boss Battle Showcase) ---
        self.atlas_bosses_inner = QWidget()
        self.atlas_bosses_inner.setMinimumWidth(0)
        self.atlas_bosses_lay = QVBoxLayout(self.atlas_bosses_inner)
        self.atlas_bosses_lay.setContentsMargins(2, 2, 2, 8)
        self.atlas_bosses_lay.setSpacing(8)
        self.atlas_bosses_scroll = _make_scroll_area(self.atlas_bosses_inner, min_w=0, min_h=110)
        self.atlas_inner_stack.addWidget(self.atlas_bosses_scroll)

    # ------------------------------------------------------------------
    # Top Tab [7]: Conquerors (4 Nested Sub-Tabs)
    # ------------------------------------------------------------------

    def _build_conquerors_page(self) -> None:
        self.conq_page = QWidget()
        self.conq_page.setMinimumWidth(0)
        cp_lay = QVBoxLayout(self.conq_page)
        cp_lay.setContentsMargins(0, 0, 0, 0)
        cp_lay.setSpacing(6)

        (
            self.conq_inner_strip,
            self.conq_inner_group,
            self.conq_inner_btns,
        ) = self._make_subnav_strip(4, self._on_conq_inner_tab_clicked)
        cp_lay.addWidget(self.conq_inner_strip)

        self.conq_inner_stack = QStackedWidget()
        self.conq_inner_stack.setMinimumWidth(0)
        cp_lay.addWidget(self.conq_inner_stack, 1)

        # --- Conquerors Sub-Tab 0: Canlı Kale Haritası ---
        self.conq_map_inner = QWidget()
        self.conq_map_inner.setMinimumWidth(0)
        cm_lay = QVBoxLayout(self.conq_map_inner)
        cm_lay.setContentsMargins(2, 2, 2, 8)
        cm_lay.setSpacing(8)

        live_card = _card_frame("GoldCard")
        lc_lay = QVBoxLayout(live_card)
        lc_lay.setContentsMargins(10, 8, 10, 9)
        lc_lay.setSpacing(6)

        self._conq_hdr_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._conq_hdr_box.setSpacing(6)

        lh_left = QHBoxLayout()
        lh_left.setSpacing(6)
        self.conq_live_title_lbl = _MastersWrapLabel()
        self.conq_live_title_lbl.setStyleSheet("color:#F3CA63;font-size:13px;font-weight:700;background:transparent;")
        lh_left.addWidget(self.conq_live_title_lbl, 1)
        self.conq_league_pill = _MastersPillLabel(
            "Conquerors of Wraeclast",
            _pill_style("#9C7221", "#F8D476", "#211B11"),
        )
        lh_left.addWidget(self.conq_league_pill)
        self.conq_update_lbl = _MastersWrapLabel()
        self.conq_update_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        lh_left.addWidget(self.conq_update_lbl)
        self._conq_hdr_box.addLayout(lh_left, 1)

        lh_right = QHBoxLayout()
        lh_right.setSpacing(5)
        self.conq_refresh_btn = _MastersChipButton(min_hint_cap=34)
        self.conq_refresh_btn.setObjectName("GoldButton")
        self.conq_refresh_btn.setFixedHeight(25)
        self.conq_refresh_btn.clicked.connect(lambda: self.conquerors_refresh_requested.emit(True))
        lh_right.addWidget(self.conq_refresh_btn)

        self.conq_poe2db_btn = _MastersChipButton("PoE2DB ↗", min_hint_cap=34)
        self.conq_poe2db_btn.setObjectName("ChipButton")
        self.conq_poe2db_btn.setFixedHeight(25)
        self.conq_poe2db_btn.clicked.connect(lambda: self.open_url_requested.emit(CONQUERORS_POE2DB_URL))
        lh_right.addWidget(self.conq_poe2db_btn)

        self.conq_api_btn = _MastersChipButton("API #13210 ↗", min_hint_cap=36)
        self.conq_api_btn.setObjectName("ChipButton")
        self.conq_api_btn.setFixedHeight(25)
        self.conq_api_btn.clicked.connect(lambda: self.open_url_requested.emit(CONQUERORS_NEWS_API_URL))
        lh_right.addWidget(self.conq_api_btn)
        lh_right.addStretch(0)
        self._conq_hdr_box.addLayout(lh_right, 0)
        lc_lay.addLayout(self._conq_hdr_box)

        self.conq_score_bar = QFrame()
        self.conq_score_bar.setMinimumWidth(0)
        self.conq_score_bar.setFixedHeight(20)
        self.conq_score_bar.setStyleSheet("background:#111520;border:1px solid #2A344B;border-radius:5px;")
        self.conq_score_lay = QHBoxLayout(self.conq_score_bar)
        self.conq_score_lay.setContentsMargins(0, 0, 0, 0)
        self.conq_score_lay.setSpacing(1)
        lc_lay.addWidget(self.conq_score_bar)

        self.conq_stats_row = QHBoxLayout()
        self.conq_stats_row.setSpacing(6)
        lc_lay.addLayout(self.conq_stats_row)

        # Responsive 2-part filter bar
        self._conq_flt_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._conq_flt_box.setSpacing(5)

        self._conq_flt_chips_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._conq_flt_chips_box.setSpacing(4)

        factions_row = QHBoxLayout()
        factions_row.setContentsMargins(0, 0, 0, 0)
        factions_row.setSpacing(4)
        for fk in ("all", "Maraketh", "Ezomyte", "Karui"):
            fb = _MastersChipButton("All" if fk == "all" else fk, min_hint_cap=28)
            fb.setObjectName("ChipButton")
            fb.setCheckable(True)
            fb.setChecked(fk == "all")
            fb.setFixedHeight(23)
            if fk in FACTION_COLORS:
                fb.setStyleSheet(
                    f"QPushButton {{ border:1px solid {FACTION_COLORS[fk]}; color:{FACTION_COLORS[fk]};"
                    " background:#141822; border-radius:4px; padding:2px 7px; font-size:10px; font-weight:700; }"
                    f" QPushButton:checked {{ background:{FACTION_COLORS[fk]}; color:#0B0E14; }}"
                )
            fb.clicked.connect(lambda _c=False, f=fk: self._set_conq_faction(f))
            factions_row.addWidget(fb)
            self._conq_fac_chips[fk] = fb
        factions_row.addStretch(0)
        self._conq_flt_chips_box.addLayout(factions_row)

        self._conq_flt_sep = QLabel("·")
        self._conq_flt_sep.setStyleSheet("color:#4B556D;background:transparent;")
        self._conq_flt_chips_box.addWidget(self._conq_flt_sep)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(4)
        for sk in ("all", "under_attack", "blood_moon", "frontline", "destroyed"):
            sb = _MastersChipButton(min_hint_cap=28)
            sb.setObjectName("ChipButton")
            sb.setCheckable(True)
            sb.setChecked(sk == "all")
            sb.setFixedHeight(23)
            sb.clicked.connect(lambda _c=False, s=sk: self._set_conq_status(s))
            status_row.addWidget(sb)
            self._conq_status_chips[sk] = sb
        status_row.addStretch(1)
        self._conq_flt_chips_box.addLayout(status_row, 1)
        self._conq_flt_box.addLayout(self._conq_flt_chips_box, 1)

        flt_search = QHBoxLayout()
        flt_search.setSpacing(5)
        self.conq_search_edit = QLineEdit()
        self.conq_search_edit.setClearButtonEnabled(True)
        self.conq_search_edit.setMinimumWidth(90)
        self.conq_search_edit.setMaximumWidth(175)
        self.conq_search_edit.setFixedHeight(23)
        self.conq_search_edit.textChanged.connect(self._on_conq_search_changed)
        flt_search.addWidget(self.conq_search_edit, 1)

        self.conq_fit_btn = _MastersChipButton(min_hint_cap=30)
        self.conq_fit_btn.setObjectName("ChipButton")
        self.conq_fit_btn.setFixedHeight(23)
        self.conq_fit_btn.clicked.connect(lambda: self.castle_canvas.fit_all())
        flt_search.addWidget(self.conq_fit_btn)
        self._conq_flt_box.addLayout(flt_search, 0)
        lc_lay.addLayout(self._conq_flt_box)

        self._conq_map_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._conq_map_box.setSpacing(8)
        self.castle_canvas = CastleWarMapCanvas()
        self.castle_canvas.setMinimumWidth(0)
        self.castle_canvas.setMinimumHeight(315)
        self.castle_canvas.castle_selected.connect(self._on_castle_selected)
        self._conq_map_box.addWidget(self.castle_canvas, 3)

        side_panel = _card_frame(
            "SurfaceCard",
            "QFrame#SurfaceCard { background:#101520; border:1px solid #2A344B; border-radius:6px; }",
        )
        side_panel.setMinimumWidth(0)
        sp_lay = QVBoxLayout(side_panel)
        sp_lay.setContentsMargins(9, 8, 9, 8)
        sp_lay.setSpacing(6)

        self.conq_insp_lbl = _MastersWrapLabel()
        self.conq_insp_lbl.setStyleSheet("color:#DCE4F5;font-size:11px;background:transparent;")
        sp_lay.addWidget(self.conq_insp_lbl)

        self.conq_hotspots_hdr = _MastersWrapLabel()
        self.conq_hotspots_hdr.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
        sp_lay.addWidget(self.conq_hotspots_hdr)

        hot_inner = QWidget()
        hot_inner.setMinimumWidth(0)
        self.conq_hotspots_lay = QVBoxLayout(hot_inner)
        self.conq_hotspots_lay.setContentsMargins(0, 0, 0, 0)
        self.conq_hotspots_lay.setSpacing(4)
        sp_lay.addWidget(_make_scroll_area(hot_inner, min_w=0, min_h=110), 1)
        self._conq_map_box.addWidget(side_panel, 2)
        lc_lay.addLayout(self._conq_map_box)

        cm_lay.addWidget(live_card)
        cm_lay.addStretch(1)
        self.conq_map_scroll = _make_scroll_area(self.conq_map_inner, min_w=0, min_h=110)
        self.conq_inner_stack.addWidget(self.conq_map_scroll)

        # --- Conquerors Sub-Tab 1: Sezon Rehberi & Taktikler ---
        self.conq_guide_inner = QWidget()
        self.conq_guide_inner.setMinimumWidth(0)
        self.conq_guide_lay = QVBoxLayout(self.conq_guide_inner)
        self.conq_guide_lay.setContentsMargins(2, 2, 2, 8)
        self.conq_guide_lay.setSpacing(8)
        self.conq_guide_scroll = _make_scroll_area(self.conq_guide_inner, min_w=0, min_h=110)
        self.conq_inner_stack.addWidget(self.conq_guide_scroll)

        # --- Conquerors Sub-Tab 2: Elde Edilen Eşyalar ---
        self.conq_loot_inner = QWidget()
        self.conq_loot_inner.setMinimumWidth(0)
        self.conq_loot_lay = QVBoxLayout(self.conq_loot_inner)
        self.conq_loot_lay.setContentsMargins(2, 2, 2, 8)
        self.conq_loot_lay.setSpacing(8)
        self.conq_loot_scroll = _make_scroll_area(self.conq_loot_inner, min_w=0, min_h=110)
        self.conq_inner_stack.addWidget(self.conq_loot_scroll)

        # --- Conquerors Sub-Tab 3: Bosslar & Savaş ---
        self.conq_bosses_inner = QWidget()
        self.conq_bosses_inner.setMinimumWidth(0)
        self.conq_bosses_lay = QVBoxLayout(self.conq_bosses_inner)
        self.conq_bosses_lay.setContentsMargins(2, 2, 2, 8)
        self.conq_bosses_lay.setSpacing(8)
        self.conq_bosses_scroll = _make_scroll_area(self.conq_bosses_inner, min_w=0, min_h=110)
        self.conq_inner_stack.addWidget(self.conq_bosses_scroll)

        self.sub_stack.addWidget(self.conq_page)

    # ------------------------------------------------------------------
    # Top Tab [8]: Atlas Ustaları (Doryani | Hilda | Jado + 2 Inner Sub-Tabs)
    # ------------------------------------------------------------------

    def _build_masters_page(self) -> None:
        self.masters_page = QWidget()
        self.masters_page.setMinimumWidth(0)
        mp_lay = QVBoxLayout(self.masters_page)
        mp_lay.setContentsMargins(0, 0, 0, 0)
        mp_lay.setSpacing(6)

        # 1. Top Master Selector Sub-Tabs (Doryani | Hilda | Jado with official Master Crest PNGs)
        self.master_sel_strip = _card_frame(
            "MasterSelectorStrip",
            "QFrame#MasterSelectorStrip { background:#0F131D; border:1px solid #352E22; border-radius:6px; }",
        )
        ms_lay = QHBoxLayout(self.master_sel_strip)
        ms_lay.setContentsMargins(6, 4, 6, 4)
        ms_lay.setSpacing(6)

        self.master_sel_group = QButtonGroup(self)
        self.master_sel_group.setExclusive(True)
        for idx, mid in enumerate(_MASTER_ORDER):
            mbtn = _MastersChipButton(min_hint_cap=42)
            mbtn.setObjectName("SubNavBtn")
            mbtn.setCheckable(True)
            mbtn.setChecked(mid == self._selected_master_id)
            mbtn.setFixedHeight(30)
            mbtn.setIconSize(QSize(20, 20))
            mbtn.setIcon(QIcon(get_master_tab_pixmap(mid, 20, active=True)))
            self.master_sel_group.addButton(mbtn, idx)
            mbtn.clicked.connect(lambda _c=False, m_id=mid: self._on_master_crest_clicked(m_id))
            ms_lay.addWidget(mbtn)
            self.master_sel_btns[mid] = mbtn
        ms_lay.addStretch(1)
        mp_lay.addWidget(self.master_sel_strip)

        # 2. Selected Master's 2 Inner Sub-Tabs: [{Usta} Yetenek Ağacı | Oyun İçi Karşılaşma & Ödüller]
        (
            self.master_inner_strip,
            self.master_inner_group,
            self.master_inner_btns,
        ) = self._make_subnav_strip(2, self._on_master_inner_tab_clicked)
        mp_lay.addWidget(self.master_inner_strip)

        self.master_inner_stack = QStackedWidget()
        self.master_inner_stack.setMinimumWidth(0)
        mp_lay.addWidget(self.master_inner_stack, 1)

        # --- Master Inner Sub-Tab 0: {Usta} Yetenek Ağacı (Carved Stone Tablet + Loadout Cards) ---
        self.master_tree_inner = QWidget()
        self.master_tree_inner.setMinimumWidth(0)
        mt_lay = QVBoxLayout(self.master_tree_inner)
        mt_lay.setContentsMargins(2, 2, 2, 8)
        mt_lay.setSpacing(8)
        self.master_tree_lay = mt_lay

        self.master_rules_banner = _card_frame("GoldCard")
        self.master_rules_banner.setMinimumWidth(0)
        rb = QVBoxLayout(self.master_rules_banner)
        rb.setContentsMargins(11, 7, 11, 7)
        rb.setSpacing(2)
        self.master_rules_title_lbl = _MastersWrapLabel()
        self.master_rules_title_lbl.setStyleSheet(
            "color:#F3CA63;font-size:12px;font-weight:700;background:transparent;"
        )
        self.master_rules_body_lbl = _MastersWrapLabel()
        self.master_rules_body_lbl.setStyleSheet(
            "color:#D4DDF0;font-size:11px;background:transparent;"
        )
        rb.addWidget(self.master_rules_title_lbl)
        rb.addWidget(self.master_rules_body_lbl)
        mt_lay.addWidget(self.master_rules_banner)

        self.master_outer_card = _card_frame("SurfaceCard")
        self.master_outer_card.setMinimumWidth(0)
        self._master_panel_box = QBoxLayout(
            QBoxLayout.Direction.LeftToRight,
            self.master_outer_card,
        )
        self._master_panel_box.setContentsMargins(10, 9, 10, 9)
        self._master_panel_box.setSpacing(12)

        self.master_tablet = MasterStoneTabletWidget(self.master_outer_card)
        self.master_tablet.master_selected.connect(self._on_master_crest_clicked)
        self.master_tablet.glyph_clicked.connect(self._on_master_glyph_clicked)
        self.master_tablet.glyph_right_clicked.connect(self._on_master_glyph_right_clicked)
        self.master_tablet.inspector_toggle_clicked.connect(self._on_master_glyph_clicked)
        self.master_tablet.reset_points_requested.connect(self._reset_master_points)
        self.master_tablet.rules_clicked.connect(self._toggle_master_rules_banner)
        self._master_panel_box.addWidget(self.master_tablet, 0)

        self.master_info_lay = QVBoxLayout()
        self.master_info_lay.setContentsMargins(0, 0, 0, 0)
        self.master_info_lay.setSpacing(6)
        self._master_panel_box.addLayout(self.master_info_lay, 1)

        mt_lay.addWidget(self.master_outer_card)
        mt_lay.addStretch(1)

        self.master_tree_scroll = _make_scroll_area(self.master_tree_inner, min_w=0, min_h=110)
        self.master_inner_stack.addWidget(self.master_tree_scroll)

        # --- Master Inner Sub-Tab 1: Oyun İçi Karşılaşma & Ödüller ---
        self.master_enc_inner = QWidget()
        self.master_enc_inner.setMinimumWidth(0)
        self.master_enc_lay = QVBoxLayout(self.master_enc_inner)
        self.master_enc_lay.setContentsMargins(2, 2, 2, 8)
        self.master_enc_lay.setSpacing(8)
        self.master_enc_scroll = _make_scroll_area(self.master_enc_inner, min_w=0, min_h=110)
        self.master_inner_stack.addWidget(self.master_enc_scroll)

        self.sub_stack.addWidget(self.masters_page)

    # ------------------------------------------------------------------
    # Top Tab [9]: Rehber · Kontrol (3 Nested Sub-Tabs)
    # ------------------------------------------------------------------

    def _build_guide_ref_page(self) -> None:
        self.guide_page = QWidget()
        self.guide_page.setMinimumWidth(0)
        gp_lay = QVBoxLayout(self.guide_page)
        gp_lay.setContentsMargins(0, 0, 0, 0)
        gp_lay.setSpacing(6)

        (
            self.ref_inner_strip,
            self.ref_inner_group,
            self.ref_inner_btns,
        ) = self._make_subnav_strip(3, self._on_ref_inner_tab_clicked)
        gp_lay.addWidget(self.ref_inner_strip)

        self.ref_inner_stack = QStackedWidget()
        self.ref_inner_stack.setMinimumWidth(0)
        gp_lay.addWidget(self.ref_inner_stack, 1)

        # --- Ref Sub-Tab 0: Waystone & Pinnacle Bosslar ---
        self.rules_inner = QWidget()
        self.rules_inner.setMinimumWidth(0)
        self.rules_lay = QVBoxLayout(self.rules_inner)
        self.rules_lay.setContentsMargins(2, 2, 2, 8)
        self.rules_lay.setSpacing(8)
        self.rules_scroll = _make_scroll_area(self.rules_inner, min_w=0, min_h=110)
        self.ref_inner_stack.addWidget(self.rules_scroll)

        # --- Ref Sub-Tab 1: Sığınak & Kamp NPC'leri ---
        self.npcs_inner = QWidget()
        self.npcs_inner.setMinimumWidth(0)
        self.npcs_lay = QVBoxLayout(self.npcs_inner)
        self.npcs_lay.setContentsMargins(2, 2, 2, 8)
        self.npcs_lay.setSpacing(8)

        self._npc_hdr_box = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._npc_hdr_box.setContentsMargins(2, 2, 2, 0)
        self._npc_hdr_box.setSpacing(6)

        self.npc_section_title_lbl = _MastersWrapLabel()
        self.npc_section_title_lbl.setStyleSheet(
            "color:#F3CA63;font-size:13px;font-weight:700;background:transparent;"
        )
        self._npc_hdr_box.addWidget(self.npc_section_title_lbl, 1)

        npc_chips_row = QHBoxLayout()
        npc_chips_row.setContentsMargins(0, 0, 0, 0)
        npc_chips_row.setSpacing(5)
        for cat_key in ("all", "conquerors", "trade_craft", "league"):
            cb = _MastersChipButton(min_hint_cap=30)
            cb.setObjectName("ChipButton")
            cb.setCheckable(True)
            cb.setChecked(self._npc_category == cat_key)
            cb.setMinimumWidth(0)
            cb.setFixedHeight(24)
            cb.clicked.connect(lambda _c=False, ck=cat_key: self._set_npc_category(ck))
            npc_chips_row.addWidget(cb)
            self._npc_chip_refs[cat_key] = cb
        self._npc_hdr_box.addLayout(npc_chips_row, 0)
        self.npcs_lay.addLayout(self._npc_hdr_box)

        # Quick-Jump Toolbar to Exchange / Shop / Craft / Ascendancy
        npc_quick_card = _card_frame(
            "SurfaceCard",
            "QFrame#SurfaceCard { background:#111724; border:1px solid #2A354E; border-radius:6px; }",
        )
        nq_lay = QHBoxLayout(npc_quick_card)
        nq_lay.setContentsMargins(8, 5, 8, 5)
        nq_lay.setSpacing(6)
        self.npc_jump_exchange_btn = _MastersChipButton(min_hint_cap=32)
        self.npc_jump_exchange_btn.setObjectName("GoldOutlineBtn")
        self.npc_jump_exchange_btn.setFixedHeight(24)
        self.npc_jump_exchange_btn.clicked.connect(self.open_exchange_subtab_requested.emit)
        nq_lay.addWidget(self.npc_jump_exchange_btn)

        self.npc_jump_shop_btn = _MastersChipButton(min_hint_cap=32)
        self.npc_jump_shop_btn.setObjectName("ChipButton")
        self.npc_jump_shop_btn.setFixedHeight(24)
        self.npc_jump_shop_btn.clicked.connect(self.open_shop_tab_requested.emit)
        nq_lay.addWidget(self.npc_jump_shop_btn)

        self.npc_jump_craft_btn = _MastersChipButton(min_hint_cap=32)
        self.npc_jump_craft_btn.setObjectName("ChipButton")
        self.npc_jump_craft_btn.setFixedHeight(24)
        self.npc_jump_craft_btn.clicked.connect(self.open_craft_tab_requested.emit)
        nq_lay.addWidget(self.npc_jump_craft_btn)

        self.npc_jump_asc_btn = _MastersChipButton(min_hint_cap=32)
        self.npc_jump_asc_btn.setObjectName("ChipButton")
        self.npc_jump_asc_btn.setFixedHeight(24)
        self.npc_jump_asc_btn.clicked.connect(self.open_ascendancy_tab_requested.emit)
        nq_lay.addWidget(self.npc_jump_asc_btn)
        nq_lay.addStretch(1)
        self.npcs_lay.addWidget(npc_quick_card)

        self.npc_grid_wrap = QWidget()
        self.npc_grid_wrap.setMinimumWidth(0)
        self.npc_grid_lay = QGridLayout(self.npc_grid_wrap)
        self.npc_grid_lay.setContentsMargins(0, 0, 0, 0)
        self.npc_grid_lay.setSpacing(8)
        self.npcs_lay.addWidget(self.npc_grid_wrap)
        self.npcs_lay.addStretch(1)

        self.npcs_scroll = _make_scroll_area(self.npcs_inner, min_w=0, min_h=110)
        self.ref_inner_stack.addWidget(self.npcs_scroll)

        # --- Ref Sub-Tab 2: İlerleme Kontrol Listesi ---
        self.chk_inner = QWidget()
        self.chk_inner.setMinimumWidth(0)
        self.chk_lay = QVBoxLayout(self.chk_inner)
        self.chk_lay.setContentsMargins(2, 2, 2, 8)
        self.chk_lay.setSpacing(8)
        self.chk_scroll = _make_scroll_area(self.chk_inner, min_w=0, min_h=110)
        self.ref_inner_stack.addWidget(self.chk_scroll)

        self.sub_stack.addWidget(self.guide_page)

    # ------------------------------------------------------------------
    # Navigation & Public API
    # ------------------------------------------------------------------

    def _attach_atlas_workspace_to_host(self, top_index: int) -> None:
        if 0 <= top_index < len(self._atlas_host_lays):
            host = self._atlas_host_pages[top_index]
            if self.atlas_workspace.parentWidget() is not host:
                self._atlas_host_lays[top_index].addWidget(self.atlas_workspace)

    def _activate_top_tab(self, index: int, *, fit_atlas: bool = True) -> None:
        if not (0 <= index < len(self.sub_btns)):
            return
        self.sub_group.blockSignals(True)
        self.sub_btns[index].setChecked(True)
        self.sub_group.blockSignals(False)

        if index < len(ATLAS_TOP_TAB_IDS):
            tid = ATLAS_TOP_TAB_IDS[index]
            self._attach_atlas_workspace_to_host(index)
            self.sub_stack.setCurrentIndex(index)
            if self._selected_tree_id != tid:
                self._selected_tree_id = tid
                self._atlas_loot_cat = "all"
                self._render_active_atlas_workspace(fit_canvas=fit_atlas)
            else:
                self._update_atlas_inner_tab_labels()
                self._sync_atlas_scroll_geometry()
        else:
            self.sub_stack.setCurrentIndex(index)
            if index == 7:
                if self._conquerors_snapshot is None and not self._conquerors_auto_requested:
                    self._conquerors_auto_requested = True
                    self.conquerors_refresh_requested.emit(False)
            elif index == 8:
                self.apply_responsive_width(self._effective_responsive_width())
                self._sync_master_scroll_geometry()
            elif index == 9:
                self.apply_responsive_width(self._effective_responsive_width())
        self._flush_active_responsive_dirty()

    def _flush_active_responsive_dirty(self) -> None:
        if not self._responsive_dirty:
            return
        top_idx = self.sub_stack.currentIndex()
        if top_idx < len(ATLAS_TOP_TAB_IDS):
            inner_idx = self.atlas_inner_stack.currentIndex()
            if inner_idx == 1 and "atlas_guide" in self._responsive_dirty:
                self._responsive_dirty.discard("atlas_guide")
                self._render_atlas_guide_subtab()
            elif inner_idx == 2 and "atlas_loot" in self._responsive_dirty:
                self._responsive_dirty.discard("atlas_loot")
                self._render_atlas_loot_subtab()
        elif top_idx == 7:
            inner_idx = self.conq_inner_stack.currentIndex()
            if inner_idx == 1 and "conq_guide" in self._responsive_dirty:
                self._responsive_dirty.discard("conq_guide")
                self._render_conquerors_guide()
            elif inner_idx == 2 and "conq_loot" in self._responsive_dirty:
                self._responsive_dirty.discard("conq_loot")
                self._render_conquerors_loot()
        elif top_idx == 8:
            inner_idx = self.master_inner_stack.currentIndex()
            if inner_idx == 1 and "master_enc" in self._responsive_dirty:
                self._responsive_dirty.discard("master_enc")
                cur_m = self._current_master()
                if cur_m is not None:
                    self._render_master_encounter_subtab(cur_m)
        elif top_idx == 9:
            inner_idx = self.ref_inner_stack.currentIndex()
            if inner_idx == 0 and "rules" in self._responsive_dirty:
                self._responsive_dirty.discard("rules")
                self._render_rules_subtab()
            elif inner_idx == 2 and "checklist" in self._responsive_dirty:
                self._responsive_dirty.discard("checklist")
                self._render_checklist_subtab()

    def _on_sub_tab_clicked(self, index: int) -> None:
        self._activate_top_tab(index, fit_atlas=True)

    def set_sub_tab(self, index: int) -> None:
        self._activate_top_tab(index, fit_atlas=True)

    def set_atlas_inner_tab(self, index: int) -> None:
        if 0 <= index < len(self.atlas_inner_btns):
            self.atlas_inner_group.blockSignals(True)
            self.atlas_inner_btns[index].setChecked(True)
            self.atlas_inner_group.blockSignals(False)
            self.atlas_inner_stack.setCurrentIndex(index)
            self._flush_active_responsive_dirty()
            if index == 0:
                self._sync_atlas_scroll_geometry()

    def _on_atlas_inner_tab_clicked(self, index: int) -> None:
        self.atlas_inner_stack.setCurrentIndex(index)
        self._flush_active_responsive_dirty()
        if index == 0:
            self._sync_atlas_scroll_geometry()

    def set_conquerors_inner_tab(self, index: int) -> None:
        if 0 <= index < len(self.conq_inner_btns):
            self.conq_inner_group.blockSignals(True)
            self.conq_inner_btns[index].setChecked(True)
            self.conq_inner_group.blockSignals(False)
            self.conq_inner_stack.setCurrentIndex(index)
            self._flush_active_responsive_dirty()

    def _on_conq_inner_tab_clicked(self, index: int) -> None:
        self.conq_inner_stack.setCurrentIndex(index)
        self._flush_active_responsive_dirty()

    def set_master_inner_tab(self, index: int) -> None:
        if 0 <= index < len(self.master_inner_btns):
            self.master_inner_group.blockSignals(True)
            self.master_inner_btns[index].setChecked(True)
            self.master_inner_group.blockSignals(False)
            self.master_inner_stack.setCurrentIndex(index)
            self._flush_active_responsive_dirty()
            if index == 0:
                self._sync_master_scroll_geometry()

    def _on_master_inner_tab_clicked(self, index: int) -> None:
        self.master_inner_stack.setCurrentIndex(index)
        self._flush_active_responsive_dirty()
        if index == 0:
            self._sync_master_scroll_geometry()

    def set_guide_inner_tab(self, index: int) -> None:
        if 0 <= index < len(self.ref_inner_btns):
            self.ref_inner_group.blockSignals(True)
            self.ref_inner_btns[index].setChecked(True)
            self.ref_inner_group.blockSignals(False)
            self.ref_inner_stack.setCurrentIndex(index)
            self._flush_active_responsive_dirty()

    def _on_ref_inner_tab_clicked(self, index: int) -> None:
        self.ref_inner_stack.setCurrentIndex(index)
        self._flush_active_responsive_dirty()

    def set_build_profile(self, profile: BuildProfile | None) -> None:
        self._profile = profile
        self._recompute_recommendations()
        self._refresh_header_pills()
        self._render_all()

    def focus_atlas_node(self, tree_id: str, node_name: str) -> None:
        """Verilen Atlas ağacının üst sekmesine + Ağaç iç sekmesine geçip düğümü görsel tuvalde odaklar."""
        self._select_tree(tree_id)
        self.set_atlas_inner_tab(0)
        self._set_atlas_overview(False)
        graph = self._atlas_map.trees.get(tree_id)
        if graph is None:
            return
        q = (node_name or "").strip().lower()
        target = next(
            (nd for nd in graph.nodes.values() if nd.name.strip().lower() == q),
            None,
        )
        if target is None:
            target = next(
                (nd for nd in graph.nodes.values() if q and q in nd.name.strip().lower()),
                None,
            )
        if target is not None:
            self.atlas_canvas.focus_node(tree_id, target.node_id)
            self._on_atlas_node_selected(tree_id, target.node_id)

    def set_conquerors_loading(self, loading: bool) -> None:
        self._conquerors_loading = bool(loading)
        self.conq_refresh_btn.setEnabled(not self._conquerors_loading)
        if self._conquerors_loading:
            self.castle_canvas.set_empty_text(t("dash.endgame.conq.loading"))
            self.conq_update_lbl.setText(t("dash.endgame.conq.loading"))
        else:
            self._render_conquerors_live()

    def set_conquerors_snapshot(self, snapshot: ConquerorsSnapshot | None) -> None:
        self._conquerors_snapshot = snapshot
        self._conquerors_loading = False
        self.conq_refresh_btn.setEnabled(True)
        self.castle_canvas.set_snapshot(snapshot, fit=True)
        self._render_conquerors_live()

    def reload_data(self) -> None:
        reset_atlas_tree_map_cache()
        clear_endgame_cache()
        _clear_pedia_cache_safe()
        clear_atlas_art_cache()
        clear_glyph_pixmap_cache()
        clear_endgame_item_pixmap_cache()
        clear_visual_widget_pixmap_caches()

        self._atlas_map = load_atlas_tree_map()
        self.atlas_canvas.set_tree_map(self._atlas_map)
        self._data = load_endgame_guide()
        self._tree_guides = load_atlas_tree_guides()
        self._pedia = _load_pedia_safe()

        for idx, tid in enumerate(ATLAS_TOP_TAB_IDS):
            self.sub_btns[idx].setIcon(make_atlas_tree_icon(tid, 16, active=True))
            self._tree_btn_refs[tid] = self.sub_btns[idx]
        for mid, mbtn in self.master_sel_btns.items():
            mbtn.setIcon(QIcon(get_master_tab_pixmap(mid, 20, active=True)))

        for tid in list(self._custom_allocated_by_tree):
            g = self._atlas_map.trees.get(tid)
            if g is None:
                self._custom_allocated_by_tree.pop(tid, None)
                continue
            valid_nodes = {nid for nid in self._custom_allocated_by_tree[tid] if nid in g.nodes}
            if valid_nodes - {g.start_id}:
                self._custom_allocated_by_tree[tid] = frozenset(valid_nodes | {g.start_id})
            else:
                self._custom_allocated_by_tree.pop(tid, None)
                if self._selected_preset_by_tree.get(tid) == "__custom__":
                    self._selected_preset_by_tree[tid] = None

        valid_masters = {
            m.id: {g.id for g in m.glyphs if g.id}
            for m in self._data.atlas_masters
            if m.id
        }
        revalidated: dict[str, list[str]] = {}
        for mid, valid_gids in valid_masters.items():
            clean_list: list[str] = []
            for gid in self._master_allocations.get(mid, []):
                if gid in valid_gids and gid not in clean_list:
                    clean_list.append(gid)
                if len(clean_list) >= MAX_MASTER_POINTS:
                    break
            revalidated[mid] = clean_list
        self._master_allocations = revalidated
        if valid_masters and self._selected_master_id not in valid_masters:
            self._selected_master_id = (
                "doryani" if "doryani" in valid_masters else next(iter(valid_masters))
            )
        cur_m = self._current_master()
        if cur_m is not None and cur_m.glyphs:
            valid_cur = {g.id for g in cur_m.glyphs}
            if self._selected_glyph_id not in valid_cur:
                cur_alloc = self._master_allocations.get(cur_m.id, [])
                self._selected_glyph_id = cur_alloc[0] if cur_alloc else cur_m.glyphs[0].id

        self._recompute_recommendations()
        self._render_all()

    def reload_hot_data(self) -> None:
        self.reload_data()

    def retranslate_ui(self) -> None:
        self.title_lbl.setText(t("dash.endgame.title"))
        self.subtitle_lbl.setText(t("dash.endgame.subtitle", ver=self._data.game_version))
        self.jump_build_btn.setText(t("dash.endgame.btn_build"))
        self.search_edit.setPlaceholderText(t("dash.endgame.search_ph"))
        self.boss_guide_btn.setText(t("dash.endgame.btn_boss_guide"))
        if hasattr(self, "master_tablet"):
            self.master_tablet.retranslate_ui()

        self.atlas_view_single_btn.setText(t("dash.endgame.atlas.view_single"))
        self.atlas_view_all_btn.setText(t("dash.endgame.atlas.view_all7"))
        self.atlas_fit_btn.setText(t("dash.endgame.atlas.fit"))
        self.atlas_legend_lbl.setText(t("dash.endgame.atlas.plan_hint"))
        self.atlas_legend_lbl.setToolTip(
            f"{t('dash.endgame.atlas.plan_hint')}\n{t('dash.endgame.atlas.legend')}"
        )

        self.conq_inner_btns[0].setText(t("dash.endgame.conq.tab_map").replace("&", "&&"))
        self.conq_inner_btns[1].setText(t("dash.endgame.conq.tab_guide").replace("&", "&&"))
        self.conq_inner_btns[2].setText(t("dash.endgame.conq.tab_loot").replace("&", "&&"))
        if len(self.conq_inner_btns) > 3:
            self.conq_inner_btns[3].setText(t("endgame.subtab.bosses").replace("&", "&&"))
            conq_entry = self._pedia.mechanics.get("conquerors")
            conq_b_icon = getattr(conq_entry, "boss_icon_id", "") if conq_entry is not None else ""
            if conq_b_icon:
                self.conq_inner_btns[3].setIcon(QIcon(get_endgame_item_pixmap(conq_b_icon, 16)))

        self.ref_inner_btns[0].setText(t("dash.endgame.ref.tab_rules").replace("&", "&&"))
        self.ref_inner_btns[1].setText(t("dash.endgame.ref.tab_npcs").replace("&", "&&"))
        self.ref_inner_btns[2].setText(t("dash.endgame.ref.tab_checklist").replace("&", "&&"))

        self.npc_jump_exchange_btn.setText(t("dash.endgame.btn_open_exchange").replace("&", "&&"))
        self.npc_jump_shop_btn.setText(t("dash.endgame.btn_open_shop").replace("&", "&&"))
        self.npc_jump_craft_btn.setText(t("dash.endgame.btn_open_craft").replace("&", "&&"))
        self.npc_jump_asc_btn.setText(f"{t('dash.tab.ascendancy')} →".replace("&", "&&"))

        self.conq_live_title_lbl.setText(t("dash.endgame.conq.live_title"))
        self.conq_refresh_btn.setText(t("dash.endgame.conq.refresh_btn"))
        self.conq_search_edit.setPlaceholderText(t("dash.endgame.conq.search_ph"))
        self.conq_fit_btn.setText(t("dash.endgame.atlas.fit"))
        self.conq_hotspots_hdr.setText(t("dash.endgame.conq.hotspots"))
        self._conq_fac_chips["all"].setText(t("dash.endgame.conq.flt_all"))
        status_labels = {
            "all": "dash.endgame.conq.flt_all",
            "under_attack": "dash.endgame.conq.flt_attack",
            "blood_moon": "dash.endgame.conq.flt_blood_moon",
            "frontline": "dash.endgame.conq.flt_frontline",
            "destroyed": "dash.endgame.conq.flt_destroyed",
        }
        for sk, lk in status_labels.items():
            self._conq_status_chips[sk].setText(t(lk))

        self.goal_combo.blockSignals(True)
        self.goal_combo.clear()
        for gk in ENDGAME_GOALS:
            self.goal_combo.addItem(t(f"dash.endgame.goal.{gk}"), gk)
        g_idx = self.goal_combo.findData(self._goal)
        if g_idx >= 0:
            self.goal_combo.setCurrentIndex(g_idx)
        self.goal_combo.blockSignals(False)

        self._recompute_recommendations()
        self._refresh_header_pills()
        self._update_subtab_labels()
        self._render_all()

    # ------------------------------------------------------------------
    # Search, Recommendations & Label Refresh
    # ------------------------------------------------------------------

    def _on_goal_changed(self, _index: int) -> None:
        val = self.goal_combo.currentData()
        if isinstance(val, str) and val in ENDGAME_GOALS:
            self._goal = val
            self._recompute_recommendations()
            self._render_all()

    def _on_search_changed(self, text: str) -> None:
        self._search_query = (text or "").strip().lower()
        counts = self._count_matches()
        if self._search_query:
            cur_idx = self.sub_stack.currentIndex()
            if 0 <= cur_idx < len(counts) and counts[cur_idx] == 0:
                first_hit = next((i for i, cnt in enumerate(counts) if cnt > 0), -1)
                if first_hit >= 0:
                    self._activate_top_tab(first_hit, fit_atlas=False)
        self._update_subtab_labels()
        self._render_all()

    def _recompute_recommendations(self) -> None:
        self._rec = recommend_endgame_for_build(self._profile, self._goal)
        for tid, tg in self._tree_guides.items():
            if tid not in self._manual_preset_trees and tg.presets:
                rec_pid = recommend_preset_for_tree(tid, self._profile, self._goal)
                self._selected_preset_by_tree[tid] = rec_pid or tg.presets[0].id

    def _refresh_header_pills(self) -> None:
        if self._profile is not None and self._profile.dna_summary():
            self.dna_pill.setText(f"DNA: {self._profile.dna_summary()}")
            self.dna_pill.setStyleSheet(_pill_style("#C89B3C", "#F8D476", "#231E12"))
        elif self._profile is not None and self._profile.preset_key and self._profile.preset_key != "custom":
            self.dna_pill.setText(f"Preset: {self._profile.preset_key}")
            self.dna_pill.setStyleSheet(_pill_style("#6E8BFF", "#CFE0FF", "#161E30"))
        else:
            self.dna_pill.setText(t("dash.endgame.no_dna"))
            self.dna_pill.setStyleSheet(_pill_style("#343E57", "#8B95AC", "#141822"))

    def _matches_query(self, *blobs: str) -> bool:
        if not self._search_query:
            return True
        hay = " ".join(blobs).lower()
        return self._search_query in hay

    def _tree_guide_search_blob(self, tree_id: str) -> str:
        tg = self._tree_guides.get(tree_id)
        if tg is None:
            return ""
        parts: list[str] = []
        for pr in tg.presets:
            parts.append(f"{loc_text(pr.name)} {loc_text(pr.summary)} {pr.source_credit}")
        for nd in tg.nodes.values():
            parts.append(f"{nd.name} {loc_text(nd.what_it_does)} {loc_text(nd.decision_guide)}")
            for opt in nd.options:
                parts.append(f"{loc_text(opt.name)} {loc_text(opt.effect)} {loc_text(opt.when_to_pick)}")
        return " ".join(parts)

    def _pedia_mechanic_search_blob(self, mech_id: str) -> str:
        entry = self._pedia.mechanics.get(mech_id)
        if entry is None:
            return ""
        parts = [
            loc_text(entry.how_it_spawns),
            loc_text(entry.boss_unlock),
            loc_text(entry.dna_synergy),
            loc_text(getattr(entry, "lore_quote", {})),
            loc_text(getattr(entry, "lore_story", {})),
        ]
        for st in entry.steps:
            parts.append(f"{loc_text(st.title)} {loc_text(st.desc)}")
        for dd in getattr(entry, "mechanic_deep_dive", ()):
            parts.append(f"{loc_text(dd.tag)} {loc_text(dd.title)} {loc_text(dd.body)}")
        for nd in getattr(entry, "atlas_access_nodes", ()):
            parts.append(
                f"{loc_text(nd.label)} {loc_text(nd.sublabel)} "
                f"{loc_text(nd.visual_clue)} {loc_text(nd.action)}"
            )
        for bs in getattr(entry, "bosses", ()):
            parts.append(
                f"{bs.id} {loc_text(bs.name)} {loc_text(bs.epithet)} "
                f"{loc_text(bs.arena)} {loc_text(bs.lore)}"
            )
            for ab in bs.abilities:
                parts.append(f"{loc_text(ab.name)} {loc_text(ab.telegraph)} {loc_text(ab.counterplay)}")
        for it in entry.items:
            parts.append(
                f"{it.market_query} {loc_text(it.name)} {loc_text(it.badge)} "
                f"{loc_text(it.source)} {loc_text(it.effect)} {loc_text(it.tip)}"
            )
        return " ".join(parts)

    def _count_tree_matches(self, tree_id: str) -> int:
        tr = next((x for x in self._data.atlas_trees if x.id == tree_id), None)
        hits = 0
        if tree_id in self._atlas_map.trees:
            hits += len(search_atlas_nodes(self._atlas_map.trees[tree_id], self._search_query))
        if tr is not None and self._matches_query(
            tr.id,
            tr.start_label,
            loc_text(tr.name),
            loc_text(tr.summary),
            loc_text(tr.hub),
            loc_text(tr.boss),
            " ".join(n.name + " " + loc_text(n.desc) for st in tr.stages for n in st.nodes),
            " ".join(loc_list(tr.traps)),
            self._tree_guide_search_blob(tree_id),
            self._pedia_mechanic_search_blob(tree_id),
        ):
            hits = max(1, hits)
        if tree_id == "abyss":
            hits += sum(
                1
                for f in self._data.abyss_factions
                if self._matches_query(
                    f.id,
                    loc_text(f.name),
                    loc_text(f.monsters),
                    loc_text(f.lichborn),
                    loc_text(f.chest),
                    loc_text(f.omen),
                    loc_text(f.mod_pool),
                )
            )
        elif tree_id == "temple":
            tg = self._data.temple_guide
            if self._matches_query(
                loc_text(tg.title),
                " ".join(loc_list(tg.bullets)),
                " ".join(r.name + " " + loc_text(r.desc) for r in tg.rooms),
                " ".join(loc_text(s.title) + " " + loc_text(s.desc) for s in tg.unlock_steps),
                " ".join(tg.key_notables),
            ):
                hits = max(1, hits)
        return hits

    def _count_matches(self) -> tuple[int, ...]:
        if not self._search_query:
            return tuple(-1 for _ in TOP_TAB_ORDER)

        tree_counts = [self._count_tree_matches(tid) for tid in ATLAS_TOP_TAB_IDS]

        cg = self._data.conquerors_guide
        c_conq = sum(
            1
            for cf in cg.factions
            if self._matches_query(
                cf.name,
                loc_text(cf.stronghold),
                loc_text(cf.scaling),
                loc_text(cf.signature_troops),
                loc_text(cf.counter_tip),
            )
        )
        if c_conq == 0 and self._matches_query(
            loc_text(cg.title),
            loc_text(cg.subtitle),
            " ".join(loc_text(s.title) + " " + loc_text(s.desc) for s in cg.loop_steps),
            self._pedia_mechanic_search_blob("conquerors"),
        ):
            c_conq = 1

        c_masters = 0
        for m in self._data.atlas_masters:
            pm = self._pedia.masters.get(m.id)
            pm_blob = ""
            if pm is not None:
                pm_blob = " ".join(
                    [
                        loc_text(pm.first_meeting),
                        loc_text(pm.where_found),
                        loc_text(pm.map_activation),
                        loc_text(pm.exclusive_mechanic),
                        loc_text(getattr(pm, "lore_quote", {})),
                        loc_text(getattr(pm, "lore_story", {})),
                        " ".join(
                            f"{loc_text(nd.label)} {loc_text(nd.visual_clue)} {loc_text(nd.action)}"
                            for nd in getattr(pm, "atlas_location_nodes", ())
                        ),
                        " ".join(
                            f"{loc_text(bf.badge)} {loc_text(bf.title)} {loc_text(bf.desc)}"
                            for bf in getattr(pm, "player_benefits", ())
                        ),
                        " ".join(f"{r.market_query} {loc_text(r.name)} {loc_text(r.desc)}" for r in pm.rewards),
                    ]
                )
            if self._matches_query(
                m.id,
                loc_text(m.name),
                loc_text(m.role),
                loc_text(m.shop_note),
                " ".join(
                    f"{g.id} {g.name} {glyph_display_name(g)} {loc_text(g.effect)} {loc_text(g.tip)}"
                    for g in m.glyphs
                ),
                " ".join(loc_text(lo.title) for lo in m.loadouts),
                pm_blob,
            ):
                c_masters += 1

        c_guide = (
            sum(
                1
                for n in self._data.endgame_npcs
                if self._matches_query(
                    n.name,
                    loc_text(n.role),
                    loc_text(n.location),
                    " ".join(loc_list(n.bullets)),
                )
            )
            + sum(1 for c in self._data.checklist_items if self._matches_query(loc_text(c.text)))
            + sum(
                1
                for q in self._data.quick_rules
                if self._matches_query(loc_text(q.title), " ".join(loc_list(q.bullets)))
            )
            + sum(
                1
                for b in self._data.pinnacle_bosses
                if self._matches_query(b.name, b.hub, b.key, b.pts)
            )
        )

        return (*tree_counts, c_conq, c_masters, c_guide)

    def _update_subtab_labels(self) -> None:
        counts = self._count_matches()
        rec_set = set(self._rec.recommended_trees)
        for idx, tab_id in enumerate(TOP_TAB_ORDER):
            base_lbl = t(f"dash.endgame.top.{tab_id}")
            lbl = f"{base_lbl} ({counts[idx]})" if counts[idx] >= 0 else base_lbl
            self.sub_btns[idx].setText(lbl.replace("&", "&&"))

            if tab_id in ATLAS_TREE_TO_TOP_INDEX:
                pts_pair = self._tree_allocated_points(tab_id)
                pts_txt = f" ({pts_pair[0]}/{pts_pair[1]})" if pts_pair is not None else ""
                rec_txt = f" · {t('dash.endgame.recommended_badge')}" if tab_id in rec_set else ""
                self.sub_btns[idx].setToolTip(f"{base_lbl}{pts_txt}{rec_txt}")
            else:
                self.sub_btns[idx].setToolTip(base_lbl)

        self._update_atlas_inner_tab_labels()
        self._update_master_tab_labels()
        # Re-check responsive mode bar wrapping in case verbose locale widened button sizeHints
        self._mode_layout_mode = ""
        self._relayout_mode_bar(self._effective_responsive_width())

    def _update_atlas_inner_tab_labels(self) -> None:
        tid = self._selected_tree_id
        if tid == "core":
            tree_tab_lbl = t("dash.endgame.inner.core_tree")
        else:
            top_name = t(f"dash.endgame.top.{tid}")
            tree_tab_lbl = t("dash.endgame.inner.tree_fmt", name=top_name)
        self.atlas_inner_btns[0].setText(tree_tab_lbl.replace("&", "&&"))
        self.atlas_inner_btns[0].setIcon(make_atlas_tree_icon(tid, 15, active=True))
        self.atlas_inner_btns[1].setText(t("dash.endgame.inner.guide").replace("&", "&&"))
        self.atlas_inner_btns[2].setText(t("dash.endgame.inner.loot").replace("&", "&&"))
        if len(self.atlas_inner_btns) > 3:
            self.atlas_inner_btns[3].setText(t("endgame.subtab.bosses").replace("&", "&&"))
            entry = self._pedia.mechanics.get(tid)
            b_icon = getattr(entry, "boss_icon_id", "") if entry is not None else ""
            if b_icon:
                self.atlas_inner_btns[3].setIcon(QIcon(get_endgame_item_pixmap(b_icon, 16)))

    def _master_short_label(self, master_id: str) -> str:
        entry = _MASTER_SHORT_NAMES.get(master_id)
        if entry:
            return loc_text(entry)
        return master_id.capitalize()

    def _update_master_tab_labels(self) -> None:
        for mid, mbtn in self.master_sel_btns.items():
            short_nm = self._master_short_label(mid)
            used = len(self._master_allocations.get(mid, ()))
            star = "★ " if mid == self._rec.recommended_master else ""
            is_sel = mid == self._selected_master_id
            mbtn.blockSignals(True)
            mbtn.setChecked(is_sel)
            mbtn.blockSignals(False)
            mbtn.setIcon(QIcon(get_master_tab_pixmap(mid, 20, active=is_sel)))
            mbtn.setText(f"{star}{short_nm} ({used}/{MAX_MASTER_POINTS})".replace("&", "&&"))

        cur_short = self._master_short_label(self._selected_master_id)
        self.master_inner_btns[0].setText(
            t("dash.endgame.masters.tab_tree_fmt", name=cur_short).replace("&", "&&")
        )
        self.master_inner_btns[0].setIcon(
            QIcon(get_master_tab_pixmap(self._selected_master_id, 15, active=True))
        )
        self.master_inner_btns[1].setText(
            t("dash.endgame.masters.tab_encounter").replace("&", "&&")
        )

    def _render_all(self) -> None:
        self._loot_market_btns.clear()
        self._master_reward_market_btns.clear()
        self._update_subtab_labels()
        self._render_active_atlas_workspace(fit_canvas=True)
        self._render_conquerors_live()
        self._render_conquerors_guide()
        self._render_conquerors_loot()
        self._render_conquerors_bosses()
        self._render_masters_page()
        self._render_guide_ref_page()
        self._responsive_dirty.clear()

    # ------------------------------------------------------------------
    # Atlas Trees (Top Tabs 0..6): Tree Canvas, Guide & Loot Sub-Tabs
    # ------------------------------------------------------------------

    def _tree_point_cap(self, tree_id: str) -> int:
        tg = self._tree_guides.get(tree_id)
        if tg is not None and tg.presets:
            return int(tg.presets[0].cap)
        if tree_id == "core":
            return 75
        graph = self._atlas_map.trees.get(tree_id)
        return max(1, len(graph.nodes) - 1) if graph is not None else 35

    def _tree_allocated_points(self, tree_id: str) -> tuple[int, int] | None:
        custom_ids = self._custom_allocated_by_tree.get(tree_id)
        if custom_ids and self._selected_preset_by_tree.get(tree_id) == "__custom__":
            graph = self._atlas_map.trees.get(tree_id)
            pts = len(set(custom_ids) - ({graph.start_id} if graph is not None else set()))
            if pts > 0:
                return (pts, self._tree_point_cap(tree_id))
        act_pr = self._active_preset_for_tree(tree_id)
        if act_pr is not None:
            return (act_pr.points, act_pr.cap)
        return (0, self._tree_point_cap(tree_id))

    def _active_preset_for_tree(self, tree_id: str) -> AtlasTreePreset | None:
        tg = self._tree_guides.get(tree_id)
        if tg is None or not tg.presets:
            return None
        if tree_id not in self._selected_preset_by_tree:
            rec_pid = recommend_preset_for_tree(tree_id, self._profile, self._goal)
            self._selected_preset_by_tree[tree_id] = rec_pid or tg.presets[0].id
        pid = self._selected_preset_by_tree.get(tree_id)
        if not pid or pid == "__custom__":
            return None
        return next((p for p in tg.presets if p.id == pid), None)

    def _effective_choice_for_node(
        self,
        tree_id: str,
        node_id: int,
        preset: AtlasTreePreset | None = None,
    ) -> int:
        override = self._user_choice_overrides.get((tree_id, node_id))
        if override is not None:
            return override
        act_preset = preset if preset is not None else self._active_preset_for_tree(tree_id)
        return recommend_choice_option(tree_id, node_id, self._profile, self._goal, preset=act_preset)

    def select_tree_preset(self, tree_id: str, preset_id: str | None) -> None:
        """Seçili ağaç için 1-tık Meta Preset rotasını (veya None = Serbest görünümü) uygular."""
        self._custom_allocated_by_tree.pop(tree_id, None)
        self._manual_preset_trees.add(tree_id)
        self._selected_preset_by_tree[tree_id] = preset_id or None
        for key in [k for k in self._user_choice_overrides if k[0] == tree_id]:
            del self._user_choice_overrides[key]
        self._sync_atlas_canvas_highlights()
        self._update_subtab_labels()
        if tree_id == self._selected_tree_id:
            self._render_atlas_tree_subtab(fit_canvas=False)

    def _on_inspector_plan_btn_clicked(self) -> None:
        sel = self.atlas_canvas.selected_node
        if sel is not None:
            self.toggle_atlas_node_allocation(sel[0], sel[1])

    def toggle_atlas_node_allocation(self, tree_id: str, node_id: int) -> bool:
        """Mobalytics tarzı BFS en kısa yol tahsisi veya bağlantısız dal budamalı kaldırma uygular."""
        graph = self._atlas_map.trees.get(tree_id)
        if graph is None or node_id not in graph.nodes:
            return False
        nd = graph.nodes[node_id]
        if nd.kind == "start" or node_id == graph.start_id:
            return False

        cap = self._tree_point_cap(tree_id)
        cur_alloc = set(self.atlas_canvas.allocated_ids(tree_id))
        if node_id in cur_alloc:
            new_alloc = prune_atlas_disconnected_nodes(graph, cur_alloc, node_id)
        else:
            path = shortest_atlas_path_to_node(graph, cur_alloc, node_id)
            if not path:
                return False
            candidate = (cur_alloc | set(path) | {graph.start_id}) & set(graph.nodes)
            if len(candidate - {graph.start_id}) > cap:
                return False
            new_alloc = frozenset(candidate)

        prev_pr = self._active_preset_for_tree(tree_id)
        if prev_pr is not None:
            for c_nid, c_opt in prev_pr.selected_choices.items():
                self._user_choice_overrides.setdefault((tree_id, int(c_nid)), int(c_opt))

        self._manual_preset_trees.add(tree_id)
        non_start_pts = len(set(new_alloc) - {graph.start_id})
        if non_start_pts > 0:
            self._custom_allocated_by_tree[tree_id] = frozenset(new_alloc)
            self._selected_preset_by_tree[tree_id] = "__custom__"
        else:
            self._custom_allocated_by_tree.pop(tree_id, None)
            self._selected_preset_by_tree[tree_id] = None

        self._sync_atlas_canvas_highlights()
        self.atlas_canvas.select_node(tree_id, int(node_id))
        self._update_subtab_labels()
        if tree_id == self._selected_tree_id:
            self._render_atlas_tree_subtab(fit_canvas=False)
        return True

    def select_choice_option(self, tree_id: str, node_id: int, option_index: int) -> None:
        """Çoktan seçmeli (1/2/3/...) bir düğümün aktif alt seçeneğini değiştirir ve tuvale yansıtır."""
        graph = self._atlas_map.trees.get(tree_id)
        if graph is None or node_id not in graph.nodes:
            return
        self._user_choice_overrides[(tree_id, node_id)] = int(option_index)
        self.atlas_canvas.set_active_choices(tree_id, {int(node_id): int(option_index)})
        self.atlas_canvas.select_node(tree_id, int(node_id))
        self._on_atlas_node_selected(tree_id, int(node_id))

    def _select_tree(self, tree_id: str) -> None:
        idx = ATLAS_TREE_TO_TOP_INDEX.get(tree_id, 0)
        tid = ATLAS_TOP_TAB_IDS[idx]
        self._selected_tree_id = tid
        self._atlas_loot_cat = "all"
        self._attach_atlas_workspace_to_host(idx)
        self.sub_group.blockSignals(True)
        self.sub_btns[idx].setChecked(True)
        self.sub_group.blockSignals(False)
        self.sub_stack.setCurrentIndex(idx)
        self._render_active_atlas_workspace(fit_canvas=True)
        if hasattr(self, "atlas_detail_scroll"):
            self.atlas_detail_scroll.verticalScrollBar().setValue(0)
        if hasattr(self, "atlas_right_scroll"):
            self.atlas_right_scroll.verticalScrollBar().setValue(0)

    def _set_atlas_overview(self, enabled: bool) -> None:
        self.atlas_view_single_btn.setChecked(not enabled)
        self.atlas_view_all_btn.setChecked(enabled)
        self.atlas_canvas.setMinimumHeight(280 if enabled else 250)
        self._sync_atlas_scroll_geometry()
        self.atlas_canvas.set_overview_mode(enabled)
        self.atlas_canvas.fit_current()
        if hasattr(self, "atlas_detail_scroll"):
            self.atlas_detail_scroll.verticalScrollBar().setValue(0)
        if hasattr(self, "atlas_right_scroll"):
            self.atlas_right_scroll.verticalScrollBar().setValue(0)

    def _on_atlas_overview_tree_clicked(self, tree_id: str) -> None:
        idx = ATLAS_TREE_TO_TOP_INDEX.get(tree_id, 0)
        tid = ATLAS_TOP_TAB_IDS[idx]
        self._selected_tree_id = tid
        self._attach_atlas_workspace_to_host(idx)
        self.sub_group.blockSignals(True)
        self.sub_btns[idx].setChecked(True)
        self.sub_group.blockSignals(False)
        self.sub_stack.setCurrentIndex(idx)
        self._render_active_atlas_workspace(fit_canvas=False)

    def _render_active_atlas_workspace(self, *, fit_canvas: bool = True) -> None:
        self._update_atlas_inner_tab_labels()
        self._render_atlas_tree_subtab(fit_canvas=fit_canvas)
        self._render_atlas_guide_subtab()
        self._render_atlas_loot_subtab()
        self._render_atlas_bosses_subtab()

    def _current_atlas_tree_guide(self) -> AtlasTreeGuide | None:
        if not self._data.atlas_trees:
            return None
        return next(
            (tr for tr in self._data.atlas_trees if tr.id == self._selected_tree_id),
            self._data.atlas_trees[0],
        )

    def _render_atlas_tree_subtab(self, *, fit_canvas: bool = True) -> None:
        _clear_layout_safe(self.atlas_hero_lay)
        selected_tree = self._current_atlas_tree_guide()
        if selected_tree is None:
            return

        rec_set = set(self._rec.recommended_trees)
        self._sync_atlas_canvas_highlights()
        self._render_preset_bar(selected_tree.id, selected_tree.accent)
        self._render_quick_stages_card(selected_tree)
        self.atlas_canvas.set_tree(
            selected_tree.id,
            fit=fit_canvas and not self.atlas_canvas.overview_mode,
        )

        cur_sel = self.atlas_canvas.selected_node
        if cur_sel is None or cur_sel[0] != selected_tree.id:
            g = self._atlas_map.trees.get(selected_tree.id)
            tg = self._tree_guides.get(selected_tree.id)
            sig_id = (
                tg.signature_node_id
                if (tg and g and tg.signature_node_id in g.nodes)
                else (g.start_id if g else 0)
            )
            if g is not None and sig_id in g.nodes:
                self.atlas_canvas.select_node(selected_tree.id, sig_id)
                self._on_atlas_node_selected(selected_tree.id, sig_id)
        else:
            self._on_atlas_node_selected(cur_sel[0], cur_sel[1])

        # Compact Hero Header Card (kept tight vertically so the 35%/65% split below gets maximum height)
        hero = _card_frame(
            "GoldCard",
            f"QFrame#GoldCard {{ border:1px solid {selected_tree.accent}; border-radius:8px; background:#151924; }}",
        )
        h_lay = QVBoxLayout(hero)
        h_lay.setContentsMargins(10, 6, 10, 6)
        h_lay.setSpacing(3)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        emb_lbl = QLabel()
        emb_lbl.setPixmap(make_atlas_tree_icon(selected_tree.id, 28, active=True).pixmap(28, 28))
        emb_lbl.setFixedSize(30, 30)
        emb_lbl.setStyleSheet("background:transparent;")
        top_row.addWidget(emb_lbl)

        t_lbl = _MastersWrapLabel(loc_text(selected_tree.name))
        t_lbl.setStyleSheet(f"color:{selected_tree.accent};font-size:14px;font-weight:800;background:transparent;")
        top_row.addWidget(t_lbl, 1)

        if selected_tree.start_label:
            st_pill = _MastersPillLabel(
                selected_tree.start_label,
                _pill_style("#4C5B7A", "#E6EEF9", "#131926"),
            )
            top_row.addWidget(st_pill)

        hero_pts_pair = self._tree_allocated_points(selected_tree.id)
        hero_cap_txt = (
            f"{hero_pts_pair[0]}/{hero_pts_pair[1]}"
            if hero_pts_pair is not None
            else selected_tree.cap
        )
        self.atlas_cap_pill = _MastersPillLabel(
            t("dash.endgame.atlas.cap_pill", cap=hero_cap_txt),
            _pill_style(selected_tree.accent, "#FFF6DA", "#1C2130"),
        )
        top_row.addWidget(self.atlas_cap_pill)

        if selected_tree.id in rec_set:
            rec_pill = _MastersPillLabel(
                t("dash.endgame.recommended_badge"),
                _pill_style("#C89B3C", "#F8D476", "#2B2210"),
            )
            top_row.addWidget(rec_pill)
        h_lay.addLayout(top_row)

        meta_lbl = _MastersWrapLabel(
            f"<b>{html.escape(t('dash.endgame.atlas.hub'))}:</b> {html.escape(loc_text(selected_tree.hub))}  ·  "
            f"<b>{html.escape(t('dash.endgame.atlas.boss'))}:</b> {html.escape(loc_text(selected_tree.boss))}  —  "
            f"<span style='color:#DCE5F5;'>{html.escape(loc_text(selected_tree.summary))}</span>"
        )
        meta_lbl.setStyleSheet("color:#C7D0E4;font-size:11px;background:transparent;")
        h_lay.addWidget(meta_lbl)

        if selected_tree.id in self._rec.tree_reasons:
            reason_box = _card_frame(
                "SurfaceCard",
                "QFrame#SurfaceCard { background:#241F12; border:1px solid #8A6D29; border-radius:5px; }",
            )
            rb_lay = QHBoxLayout(reason_box)
            rb_lay.setContentsMargins(8, 3, 8, 3)
            r_lbl = _MastersWrapLabel(f"★ {loc_text(self._rec.tree_reasons[selected_tree.id])}")
            r_lbl.setStyleSheet("color:#F8D476;font-size:10px;font-weight:600;background:transparent;")
            rb_lay.addWidget(r_lbl)
            h_lay.addWidget(reason_box)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        if selected_tree.market_query:
            mkt_btn = _MastersChipButton(
                t("dash.endgame.btn_market", item=selected_tree.market_query).replace("&", "&&"),
                min_hint_cap=36,
            )
            mkt_btn.setObjectName("GoldButton")
            mkt_btn.setFixedHeight(23)
            mkt_btn.clicked.connect(
                lambda _c=False, q=selected_tree.market_query: self.open_market_search_requested.emit(q)
            )
            act_row.addWidget(mkt_btn)

        poe2db_btn = _MastersChipButton(t("dash.endgame.atlas.poe2db_btn"), min_hint_cap=32)
        poe2db_btn.setObjectName("ChipButton")
        poe2db_btn.setFixedHeight(23)
        poe2db_btn.clicked.connect(lambda: self.open_url_requested.emit(ATLAS_POE2DB_URL))
        act_row.addWidget(poe2db_btn)

        guide_jump_btn = _MastersChipButton(
            f"{t('dash.endgame.inner.guide')} →".replace("&", "&&"),
            min_hint_cap=34,
        )
        guide_jump_btn.setObjectName("GoldOutlineBtn")
        guide_jump_btn.setFixedHeight(23)
        guide_jump_btn.clicked.connect(lambda: self.set_atlas_inner_tab(1))
        act_row.addWidget(guide_jump_btn)

        loot_jump_btn = _MastersChipButton(
            f"{t('dash.endgame.inner.loot')} →".replace("&", "&&"),
            min_hint_cap=34,
        )
        loot_jump_btn.setObjectName("ChipButton")
        loot_jump_btn.setFixedHeight(23)
        loot_jump_btn.clicked.connect(lambda: self.set_atlas_inner_tab(2))
        act_row.addWidget(loot_jump_btn)

        act_row.addStretch(1)
        h_lay.addLayout(act_row)

        self.atlas_hero_lay.addWidget(hero)
        if self.atlas_detail_inner.isVisible():
            hero.show()
        self._sync_atlas_scroll_geometry()

    def _focus_quick_stage_node(self, tree_id: str, node_id: int) -> None:
        if self.atlas_canvas.overview_mode:
            self._set_atlas_overview(False)
        self.atlas_canvas.focus_node(tree_id, node_id)
        self._on_atlas_node_selected(tree_id, node_id)
        if hasattr(self, "atlas_right_scroll"):
            self.atlas_right_scroll.verticalScrollBar().setValue(0)

    def _render_quick_stages_card(self, selected_tree: AtlasTreeGuide) -> None:
        _clear_layout_safe(self.atlas_quick_stages_lay)
        traps = loc_list(selected_tree.traps)
        if not selected_tree.stages and not traps:
            self.atlas_quick_stages_wrap.hide()
            return
        self.atlas_quick_stages_wrap.show()

        cur_graph = self._atlas_map.trees.get(selected_tree.id)
        for st in selected_tree.stages:
            st_box = _card_frame(
                "SurfaceCard",
                "QFrame#SurfaceCard { background:#141A27; border:1px solid #28334B; border-radius:5px; }",
            )
            s_lay = QVBoxLayout(st_box)
            s_lay.setContentsMargins(8, 6, 8, 6)
            s_lay.setSpacing(3)

            s_hdr = QHBoxLayout()
            s_hdr.setSpacing(6)
            rng_pill = _MastersPillLabel(
                f"{st.range_label} pts",
                _pill_style(selected_tree.accent, "#FFF6DA", "#192030"),
            )
            s_hdr.addWidget(rng_pill, 0, Qt.AlignmentFlag.AlignTop)
            st_title = _MastersWrapLabel(loc_text(st.title))
            st_title.setStyleSheet("color:#F0F4FC;font-size:11px;font-weight:700;background:transparent;")
            s_hdr.addWidget(st_title, 1)
            s_lay.addLayout(s_hdr)

            for nd in st.nodes:
                matched_node = None
                if cur_graph is not None:
                    m_ids = match_recommended_node_ids(cur_graph, [nd.name])
                    if m_ids:
                        matched_node = cur_graph.nodes.get(sorted(m_ids)[0])
                row_l = QHBoxLayout()
                row_l.setSpacing(6)
                nd_lbl = _MastersWrapLabel(
                    f"• <b style='color:#F3CA63;'>{html.escape(nd.name)}</b> — {html.escape(loc_text(nd.desc))}"
                )
                nd_lbl.setStyleSheet("color:#CBD4E6;font-size:10px;background:transparent;")
                row_l.addWidget(nd_lbl, 1)
                if matched_node is not None:
                    focus_btn = QPushButton("⌖")
                    focus_btn.setObjectName("ChipButton")
                    focus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    focus_btn.setFixedSize(24, 21)
                    focus_btn.setStyleSheet("padding:0px;font-size:13px;font-weight:700;")
                    focus_btn.setToolTip(matched_node.name)
                    focus_btn.clicked.connect(
                        lambda _c=False, tid=selected_tree.id, nid=matched_node.node_id: self._focus_quick_stage_node(
                            tid, nid
                        )
                    )
                    row_l.addWidget(focus_btn, 0, Qt.AlignmentFlag.AlignTop)
                s_lay.addLayout(row_l)

            self.atlas_quick_stages_lay.addWidget(st_box)

        if traps:
            trap_box = _card_frame(
                "WarningBanner",
                "QFrame#WarningBanner { background:#201414; border:1px solid #68322E; border-radius:5px; }",
            )
            tr_lay = QVBoxLayout(trap_box)
            tr_lay.setContentsMargins(8, 5, 8, 6)
            tr_lay.setSpacing(2)
            tr_hdr = _MastersWrapLabel(f"⚠ {t('dash.endgame.atlas.traps_title')}")
            tr_hdr.setStyleSheet("color:#F59D73;font-size:10px;font-weight:700;background:transparent;")
            tr_lay.addWidget(tr_hdr)
            for tip in traps:
                tl = _MastersWrapLabel(f"• {tip}")
                tl.setStyleSheet("color:#F7D7C7;font-size:10px;background:transparent;")
                tr_lay.addWidget(tl)
            self.atlas_quick_stages_lay.addWidget(trap_box)

    def _render_preset_bar(self, tree_id: str, accent: str) -> None:
        _clear_layout_safe(self.atlas_preset_lay)
        self._preset_btn_refs.clear()
        tg = self._tree_guides.get(tree_id)
        if tg is None or not tg.presets:
            self.atlas_preset_wrap.hide()
            return
        self.atlas_preset_wrap.show()

        active_pr = self._active_preset_for_tree(tree_id)
        custom_ids = self._custom_allocated_by_tree.get(tree_id)
        is_custom = bool(custom_ids) and self._selected_preset_by_tree.get(tree_id) == "__custom__"
        rec_pid = recommend_preset_for_tree(tree_id, self._profile, self._goal)

        top_r = QHBoxLayout()
        top_r.setSpacing(5)
        lbl = QLabel(t("dash.endgame.atlas.preset_lbl"))
        lbl.setStyleSheet("color:#F3CA63;font-size:10px;font-weight:700;background:transparent;")
        top_r.addWidget(lbl)

        if is_custom and custom_ids:
            g = self._atlas_map.trees.get(tree_id)
            c_pts = len(set(custom_ids) - ({g.start_id} if g is not None else set()))
            c_cap = self._tree_point_cap(tree_id)
            custom_pill = _MastersPillLabel(
                t("dash.endgame.atlas.custom_route_badge", pts=c_pts, cap=c_cap),
                _pill_style("#5CE09A", "#D3FFE7", "#11261C"),
            )
            custom_pill.setObjectName("AtlasCustomRoutePill")
            top_r.addWidget(custom_pill)

        top_r.addStretch(1)

        free_btn = _MastersChipButton(t("dash.endgame.atlas.preset_none").replace("&", "&&"), min_hint_cap=28)
        free_btn.setObjectName("ChipButton")
        free_btn.setCheckable(True)
        free_btn.setChecked(active_pr is None and not is_custom)
        free_btn.setFixedHeight(23)
        free_btn.setStyleSheet("padding:2px 7px;font-size:10px;")
        free_btn.clicked.connect(lambda _c=False, tid=tree_id: self.select_tree_preset(tid, None))
        top_r.addWidget(free_btn)
        self._preset_btn_refs["__free__"] = free_btn
        self.atlas_preset_lay.addLayout(top_r)

        pr_grid = QGridLayout()
        pr_grid.setContentsMargins(0, 0, 0, 0)
        pr_grid.setHorizontalSpacing(5)
        pr_grid.setVerticalSpacing(4)
        eff_w = self._effective_responsive_width()
        cols = 3 if (len(tg.presets) == 3 and eff_w >= 960) else (2 if len(tg.presets) >= 2 and eff_w >= 640 else 1)
        for idx, pr in enumerate(tg.presets):
            is_act = active_pr is not None and active_pr.id == pr.id
            is_rec = pr.id == rec_pid
            star = "★ " if is_rec else ""
            full_name = loc_text(pr.name)
            short_title = _truncate_visual_width(full_name, max_units=22)
            btn_txt = f"{star}{short_title} ({pr.points}/{pr.cap})".replace("&", "&&")
            p_btn = QPushButton(btn_txt)
            p_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            p_btn.setCheckable(True)
            p_btn.setChecked(is_act)
            p_btn.setMinimumWidth(0)
            p_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            p_btn.setFixedHeight(24)
            p_btn.setToolTip(f"{full_name} ({pr.points}/{pr.cap})\n{loc_text(pr.summary)}\n— {pr.source_credit}")
            if is_act:
                p_btn.setStyleSheet(
                    "QPushButton { background:#2D2310; border:1px solid #F3CA63; color:#FFF3CE;"
                    " border-radius:4px; padding:2px 6px; font-size:10px; font-weight:700; }"
                )
            else:
                bd = "#7E6428" if is_rec else "#2D374E"
                fg = "#F8D476" if is_rec else "#C8D3E8"
                p_btn.setStyleSheet(
                    f"QPushButton {{ background:#161C2A; border:1px solid {bd}; color:{fg};"
                    " border-radius:4px; padding:2px 6px; font-size:10px; font-weight:600; }"
                    f" QPushButton:hover {{ border-color:{accent}; background:#1E2638; }}"
                )
            p_btn.clicked.connect(lambda _c=False, tid=tree_id, pid=pr.id: self.select_tree_preset(tid, pid))
            pr_grid.addWidget(p_btn, idx // cols, idx % cols)
            self._preset_btn_refs[pr.id] = p_btn
        for c in range(cols):
            pr_grid.setColumnStretch(c, 1)
        self.atlas_preset_lay.addLayout(pr_grid)

        if active_pr is not None:
            bot_r = QHBoxLayout()
            bot_r.setSpacing(6)
            pts_badge = t("dash.endgame.atlas.preset_pts", pts=active_pr.points, cap=active_pr.cap)
            sum_lbl = _MastersWrapLabel(
                f"<b style='color:#F3CA63;'>{html.escape(loc_text(active_pr.name))} [{html.escape(pts_badge)}]:</b> "
                f"{html.escape(loc_text(active_pr.summary))} "
                f"<span style='color:#8D9AB5;'>— {html.escape(active_pr.source_credit)}</span>"
            )
            sum_lbl.setStyleSheet("color:#D4DDF0;font-size:10px;background:transparent;")
            bot_r.addWidget(sum_lbl, 1)

            if active_pr.source_url:
                src_btn = _MastersChipButton(t("dash.endgame.atlas.preset_src_btn"), min_hint_cap=28)
                src_btn.setObjectName("GoldOutlineBtn")
                src_btn.setFixedHeight(23)
                src_btn.setStyleSheet("padding:2px 8px;font-size:10px;")
                src_btn.setToolTip(f"{active_pr.source_credit}\n{active_pr.source_url}")
                src_btn.clicked.connect(
                    lambda _c=False, u=active_pr.source_url: self.open_url_requested.emit(u)
                )
                bot_r.addWidget(src_btn, 0, Qt.AlignmentFlag.AlignTop)
            if active_pr.secondary_url:
                sec_btn = _MastersChipButton(t("dash.endgame.atlas.preset_tree_btn"), min_hint_cap=28)
                sec_btn.setObjectName("ChipButton")
                sec_btn.setFixedHeight(23)
                sec_btn.setStyleSheet("padding:2px 8px;font-size:10px;")
                sec_btn.setToolTip(active_pr.secondary_url)
                sec_btn.clicked.connect(
                    lambda _c=False, u=active_pr.secondary_url: self.open_url_requested.emit(u)
                )
                bot_r.addWidget(sec_btn, 0, Qt.AlignmentFlag.AlignTop)

            self.atlas_preset_lay.addLayout(bot_r)

    def _on_atlas_node_selected(self, tree_id: str, node_id: int) -> None:
        graph = self._atlas_map.trees.get(tree_id)
        if graph is None:
            return
        nd = graph.nodes.get(node_id)
        if nd is None:
            return

        _clear_layout_safe(self.atlas_choice_options_lay)
        self._choice_opt_refs.clear()

        tg = self._tree_guides.get(tree_id)
        nd_guide: AtlasNodeDecisionGuide | None = tg.nodes.get(node_id) if tg else None
        active_pr = self._active_preset_for_tree(tree_id)
        cur_alloc = set(self.atlas_canvas.allocated_ids(tree_id))
        in_route = (node_id in cur_alloc) and nd.kind != "start"

        if nd.is_choice:
            self.atlas_node_badge.setText(f"◈ {t('dash.endgame.atlas.choice_badge')}")
            self.atlas_node_badge.setStyleSheet(_pill_style("#E8B84B", "#FFF5D6", "#2E2310"))
        else:
            kind_colors = {
                "start": ("#FFF3C4", "#3B3117", graph.accent),
                "keystone": ("#FFE39C", "#2E2212", "#FFD966"),
                "notable": ("#DDF3FF", "#162436", graph.accent),
                "small": ("#CBD5E8", "#161B28", "#4B5670"),
            }
            fg, bg, bd = kind_colors.get(nd.kind, kind_colors["small"])
            self.atlas_node_badge.setText(nd.kind.upper())
            self.atlas_node_badge.setStyleSheet(_pill_style(bd, fg, bg))

        if nd_guide is not None and nd_guide.tier:
            tier = nd_guide.tier
            if tier == "S":
                self.atlas_node_tier_pill.setText("TIER S")
                self.atlas_node_tier_pill.setStyleSheet(_pill_style("#F3CA63", "#FFF4CC", "#302510"))
            elif tier == "A":
                self.atlas_node_tier_pill.setText("TIER A")
                self.atlas_node_tier_pill.setStyleSheet(_pill_style("#5CE09A", "#D3FFE7", "#11291E"))
            elif tier == "Trap":
                self.atlas_node_tier_pill.setText(t("dash.endgame.atlas.tier_trap"))
                self.atlas_node_tier_pill.setStyleSheet(_pill_style("#F06A5C", "#FFDAD5", "#331616"))
            else:
                self.atlas_node_tier_pill.setText(f"TIER {tier}")
                self.atlas_node_tier_pill.setStyleSheet(_pill_style("#5FA8FF", "#DCEBFF", "#142238"))
            self.atlas_node_tier_pill.show()
        else:
            self.atlas_node_tier_pill.hide()

        if in_route:
            self.atlas_node_preset_pill.setText(t("dash.endgame.atlas.in_preset_badge"))
            self.atlas_node_preset_pill.setStyleSheet(_pill_style("#C89B3C", "#FFE8A3", "#251E10"))
            self.atlas_node_preset_pill.show()
        else:
            self.atlas_node_preset_pill.hide()

        if nd.kind == "start" or node_id == graph.start_id:
            self.atlas_node_plan_btn.hide()
        else:
            used_pts = len(cur_alloc - {graph.start_id})
            cap_pts = self._tree_point_cap(tree_id)
            if node_id in cur_alloc:
                self.atlas_node_plan_btn.setEnabled(True)
                self.atlas_node_plan_btn.setText(
                    t("dash.endgame.atlas.btn_plan_remove").replace("&", "&&")
                )
                self.atlas_node_plan_btn.setStyleSheet(
                    "QPushButton { background:#13281E; border:1px solid #5CE09A; color:#D4FFE8;"
                    " border-radius:4px; padding:1px 7px; font-size:10px; font-weight:700; }"
                    " QPushButton:hover { background:#1A3628; border-color:#8FF2BC; }"
                )
                self.atlas_node_plan_btn.show()
            else:
                bfs_path = shortest_atlas_path_to_node(graph, cur_alloc, node_id)
                path_cost = len(bfs_path)
                if path_cost > 0 and used_pts + path_cost <= cap_pts:
                    self.atlas_node_plan_btn.setEnabled(True)
                    self.atlas_node_plan_btn.setText(
                        t("dash.endgame.atlas.btn_plan_alloc", cost=path_cost).replace("&", "&&")
                    )
                    self.atlas_node_plan_btn.setStyleSheet(
                        "QPushButton { background:#251D0F; border:1px solid #E8B84B; color:#FFF1C4;"
                        " border-radius:4px; padding:1px 7px; font-size:10px; font-weight:700; }"
                        " QPushButton:hover { background:#332713; border-color:#FFE28A; }"
                    )
                    self.atlas_node_plan_btn.show()
                else:
                    self.atlas_node_plan_btn.setEnabled(False)
                    self.atlas_node_plan_btn.setText(
                        t("dash.endgame.atlas.btn_plan_cap", pts=used_pts, cap=cap_pts).replace("&", "&&")
                    )
                    self.atlas_node_plan_btn.setStyleSheet(
                        "QPushButton { background:#151821; border:1px solid #363F54; color:#7E889F;"
                        " border-radius:4px; padding:1px 7px; font-size:10px; font-weight:600; }"
                    )
                    self.atlas_node_plan_btn.show()

        if nd.stats:
            escaped_stats = [
                html.escape(sub)
                for st in nd.stats
                for sub in st.splitlines()
                if sub.strip()
            ]
            stats_txt = "<br>".join(f"• {s}" for s in escaped_stats)
        else:
            stats_txt = f"<i>{html.escape(graph.start_label)}</i>"
        self.atlas_node_info_lbl.setText(
            f"<b style='color:{graph.accent};font-size:12px;'>{html.escape(nd.name or graph.start_label)}</b> "
            f"<span style='color:#7E879E;'>({html.escape(graph.start_label)})</span><br>{stats_txt}"
        )

        if nd_guide is not None and (nd_guide.what_it_does or nd_guide.decision_guide):
            is_trap = nd_guide.tier == "Trap"
            left_col = "#F06A5C" if is_trap else ("#F3CA63" if nd_guide.tier == "S" else graph.accent)
            bg_col = "#221518" if is_trap else "#141A28"
            bd_col = "#6E3030" if is_trap else "#2A354D"
            self.atlas_node_guide_box.setStyleSheet(
                f"QFrame#AtlasNodeGuideBox {{ background:{bg_col}; border:1px solid {bd_col};"
                f" border-left:3px solid {left_col}; border-radius:5px; }}"
            )
            what_txt = html.escape(loc_text(nd_guide.what_it_does))
            dec_txt = html.escape(loc_text(nd_guide.decision_guide))
            self.atlas_node_guide_lbl.setText(
                f"<b style='color:#9EB3D6;'>{html.escape(t('dash.endgame.atlas.what_lbl'))}:</b> {what_txt}<br>"
                f"<b style='color:{'#FF9E92' if is_trap else '#F8D476'};'>"
                f"{html.escape(t('dash.endgame.atlas.decision_lbl'))}:</b> {dec_txt}"
            )
            self.atlas_node_guide_box.show()
        else:
            self.atlas_node_guide_box.hide()

        has_guide_opts = nd_guide is not None and bool(nd_guide.options)
        if nd.is_choice or has_guide_opts:
            is_wave_choice = nd_guide is not None and nd_guide.choice_context == "simulacrum_wave"
            self.atlas_choice_note_lbl.setText(
                t("dash.endgame.atlas.choice_wave_note")
                if is_wave_choice
                else t("dash.endgame.atlas.choice_free_note")
            )

            rec_opt = recommend_choice_option(tree_id, node_id, self._profile, self._goal, preset=active_pr)
            active_opt = self._effective_choice_for_node(tree_id, node_id, preset=active_pr)
            preset_opt = active_pr.selected_choices.get(node_id, 0) if active_pr is not None else 0

            options_list = list(nd_guide.options) if has_guide_opts and nd_guide is not None else []
            if not options_list and nd.choices:
                from ...endgame_guide import AtlasNodeChoiceGuide

                options_list = [
                    AtlasNodeChoiceGuide(
                        index=c.index,
                        name={"tr": c.label, "en": c.label, "zh": c.label},
                        stat={"tr": " · ".join(c.stats), "en": " · ".join(c.stats), "zh": " · ".join(c.stats)},
                        effect={"tr": " · ".join(c.stats), "en": " · ".join(c.stats), "zh": " · ".join(c.stats)},
                        when_to_pick={"tr": "", "en": "", "zh": ""},
                    )
                    for c in nd.choices
                ]

            compact_grid = len(options_list) >= 5
            grid_widget: QWidget | None = None
            grid_lay: QGridLayout | None = None
            if compact_grid:
                grid_widget = QWidget()
                grid_widget.setMinimumWidth(0)
                grid_lay = QGridLayout(grid_widget)
                grid_lay.setContentsMargins(0, 0, 0, 0)
                grid_lay.setSpacing(5)

            for i, opt in enumerate(options_list):
                is_act = opt.index == active_opt
                is_rec = opt.index == rec_opt
                is_pr_pick = preset_opt == opt.index

                row_frame = _ChoiceOptionRowFrame(opt.index)
                if is_act:
                    row_frame.setStyleSheet(
                        "QFrame#ChoiceOptionRow { background:#241D11; border:1.5px solid #E8B84B; border-radius:5px; }"
                        "QFrame#ChoiceOptionRow:hover { background:#2C2314; border-color:#FFE082; }"
                    )
                elif is_rec:
                    row_frame.setStyleSheet(
                        "QFrame#ChoiceOptionRow { background:#1A1914; border:1px solid #8A6E2F; border-radius:5px; }"
                        "QFrame#ChoiceOptionRow:hover { background:#232017; border-color:#D6A848; }"
                    )
                else:
                    row_frame.setStyleSheet(
                        "QFrame#ChoiceOptionRow { background:#151923; border:1px solid #2B344A; border-radius:5px; }"
                        "QFrame#ChoiceOptionRow:hover { background:#1C2231; border-color:#5C6F99; }"
                    )
                row_frame.clicked.connect(
                    lambda idx, tid=tree_id, nid=node_id: self.select_choice_option(tid, nid, idx)
                )

                rl = QHBoxLayout(row_frame)
                rl.setContentsMargins(7, 5, 8, 5)
                rl.setSpacing(8)

                num_lbl = QLabel(str(opt.index))
                num_lbl.setFixedSize(23, 23)
                num_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                if is_act:
                    num_lbl.setStyleSheet(
                        "background:#E8B84B;color:#0D1017;border:1px solid #FFF2C2;"
                        "border-radius:4px;font-size:11px;font-weight:800;"
                    )
                else:
                    num_lbl.setStyleSheet(
                        "background:#251E12;color:#E8C878;border:1px solid #8B6D2E;"
                        "border-radius:4px;font-size:11px;font-weight:800;"
                    )
                rl.addWidget(num_lbl, 0, Qt.AlignmentFlag.AlignTop)

                col = QVBoxLayout()
                col.setContentsMargins(0, 0, 0, 0)
                col.setSpacing(2)

                hdr_r = QHBoxLayout()
                hdr_r.setSpacing(5)
                opt_title = _MastersWrapLabel(loc_text(opt.name))
                opt_title.setTextFormat(Qt.TextFormat.PlainText)
                opt_title.setStyleSheet(
                    f"color:{'#FFF3CE' if is_act else '#DCE5F7'};font-size:11px;font-weight:700;background:transparent;"
                )
                hdr_r.addWidget(opt_title, 1)

                if is_rec:
                    rec_p = _MastersPillLabel(
                        t("dash.endgame.recommended_badge"),
                        _pill_style("#D6A848", "#FFE89E", "#2D230F"),
                    )
                    hdr_r.addWidget(rec_p, 0, Qt.AlignmentFlag.AlignTop)
                if is_pr_pick and not compact_grid:
                    pr_p = _MastersPillLabel(
                        t("dash.endgame.atlas.opt_preset_badge"),
                        _pill_style("#5CE09A", "#C9FFE2", "#11261C"),
                    )
                    hdr_r.addWidget(pr_p, 0, Qt.AlignmentFlag.AlignTop)
                if is_act:
                    act_p = _MastersPillLabel(
                        t("dash.endgame.atlas.opt_active_badge"),
                        _pill_style("#E8B84B", "#FFF6DC", "#382B12"),
                    )
                    hdr_r.addWidget(act_p, 0, Qt.AlignmentFlag.AlignTop)
                col.addLayout(hdr_r)

                if not compact_grid:
                    eff_txt = html.escape(loc_text(opt.effect))
                    when_txt = html.escape(loc_text(opt.when_to_pick))
                    lines_html: list[str] = []
                    if eff_txt:
                        lines_html.append(
                            f"<b style='color:#9EB3D6;'>{html.escape(t('dash.endgame.atlas.opt_effect_lbl'))}:</b> {eff_txt}"
                        )
                    if when_txt:
                        lines_html.append(
                            f"<b style='color:#F3CA63;'>{html.escape(t('dash.endgame.atlas.opt_when_lbl'))}:</b> {when_txt}"
                        )
                    if lines_html:
                        det_lbl = _MastersWrapLabel("<br>".join(lines_html))
                        det_lbl.setStyleSheet("color:#CFD8EA;font-size:10px;background:transparent;")
                        col.addWidget(det_lbl)

                rl.addLayout(col, 1)
                self._choice_opt_refs[opt.index] = row_frame

                if compact_grid and grid_lay is not None:
                    grid_cols = 2 if self._effective_responsive_width() >= 720 else 1
                    grid_lay.addWidget(row_frame, i // grid_cols, i % grid_cols)
                else:
                    self.atlas_choice_options_lay.addWidget(row_frame)

            if compact_grid and grid_widget is not None and grid_lay is not None:
                grid_cols = 2 if self._effective_responsive_width() >= 720 else 1
                for gc in range(grid_cols):
                    grid_lay.setColumnStretch(gc, 1)
                self.atlas_choice_options_lay.addWidget(grid_widget)
                sel_opt_obj = next((o for o in options_list if o.index == active_opt), options_list[0])
                detail_card = _card_frame(
                    "ChoiceActiveDetail",
                    "QFrame#ChoiceActiveDetail { background:#1A1610; border:1px solid #6E5626; border-radius:5px; }",
                )
                dl = QVBoxLayout(detail_card)
                dl.setContentsMargins(8, 5, 8, 6)
                dl.setSpacing(2)
                dl_lbl = _MastersWrapLabel(
                    f"<b style='color:#FFE49C;'>[{sel_opt_obj.index}] {html.escape(loc_text(sel_opt_obj.name))}</b><br>"
                    f"<b style='color:#9EB3D6;'>{html.escape(t('dash.endgame.atlas.opt_effect_lbl'))}:</b> "
                    f"{html.escape(loc_text(sel_opt_obj.effect))}<br>"
                    f"<b style='color:#F3CA63;'>{html.escape(t('dash.endgame.atlas.opt_when_lbl'))}:</b> "
                    f"{html.escape(loc_text(sel_opt_obj.when_to_pick))}"
                )
                dl_lbl.setStyleSheet("color:#DCE5F5;font-size:10px;background:transparent;")
                dl.addWidget(dl_lbl)
                self.atlas_choice_options_lay.addWidget(detail_card)

            self.atlas_choice_box.show()
        else:
            self.atlas_choice_box.hide()

        self._sync_atlas_scroll_geometry()

    def _on_atlas_splitter_moved(self, _pos: int, _index: int) -> None:
        if hasattr(self, "atlas_splitter") and self.atlas_splitter.orientation() == Qt.Orientation.Horizontal:
            sz = self.atlas_splitter.sizes()
            tot = sum(sz)
            if len(sz) == 2 and tot >= 400:
                self._saved_horiz_ratio = max(0.22, min(0.58, sz[0] / tot))
        self._sync_atlas_scroll_geometry()

    def _sync_atlas_scroll_geometry(self) -> None:
        """Dinamik düğüm/dil/preset/splitter değişiminde dış ve sağ QScrollArea iç boyutlarını sıfır taşma ile senkronlar."""
        if not hasattr(self, "atlas_detail_inner") or not hasattr(self, "atlas_detail_scroll"):
            return
        managed_toggles = {
            self.atlas_node_tier_pill,
            self.atlas_node_preset_pill,
            self.atlas_node_plan_btn,
            self.atlas_node_guide_box,
            self.atlas_choice_box,
            self.atlas_preset_wrap,
            getattr(self, "atlas_quick_stages_wrap", None),
        }
        right_inner = getattr(self, "atlas_right_inner", None)
        right_scroll = getattr(self, "atlas_right_scroll", None)
        if right_inner is not None and self.atlas_detail_inner.isVisible():
            for ch in right_inner.findChildren(QWidget):
                if ch in managed_toggles:
                    continue
                anc = ch.parentWidget()
                hidden_anc = False
                while anc is not None and anc is not right_inner:
                    if anc in managed_toggles and anc.isHidden():
                        hidden_anc = True
                        break
                    anc = anc.parentWidget()
                if not hidden_anc:
                    ch.show()

        is_vertical = (
            hasattr(self, "atlas_splitter")
            and self.atlas_splitter.orientation() == Qt.Orientation.Vertical
        )
        vp = self.atlas_detail_scroll.viewport()
        vp_w = vp.width()
        vp_h = vp.height()
        fallback_w = max(320, self._effective_responsive_width() - 20)
        target_w = vp_w if vp_w > 160 else max(fallback_w, self.atlas_detail_inner.width())

        if is_vertical and right_inner is not None and right_scroll is not None:
            # Vertical (< 860px) single-page scroll mode:
            # Top tree pane keeps a crisp ~295px height (fitting 100% of tree),
            # bottom right_scroll expands to its full natural content height with NO nested scrollbar!
            for ch in right_inner.findChildren(QWidget):
                lay = ch.layout()
                if lay is not None:
                    lay.invalidate()
            self.atlas_preset_wrap.updateGeometry()
            self.atlas_inspector_card.updateGeometry()
            if hasattr(self, "atlas_quick_stages_wrap"):
                self.atlas_quick_stages_wrap.updateGeometry()
            right_inner.updateGeometry()

            def _calc_right_natural_h(outer_w: int) -> int:
                rw = max(180, outer_w - 8)
                self.atlas_right_lay.invalidate()
                h = (
                    self.atlas_right_lay.totalHeightForWidth(rw)
                    if self.atlas_right_lay.hasHeightForWidth()
                    else self.atlas_right_lay.totalMinimumSize().height()
                )
                return max(180, h, self.atlas_right_lay.totalMinimumSize().height())

            if hasattr(self, "atlas_left_tree_card"):
                self.atlas_left_tree_card.setMaximumHeight(298)
                if self.atlas_left_tree_card.layout() is not None:
                    self.atlas_left_tree_card.layout().invalidate()
                self.atlas_left_tree_card.updateGeometry()
            if hasattr(self, "atlas_canvas"):
                self.atlas_canvas.setMinimumHeight(235)

            right_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            r_nat_h = _calc_right_natural_h(target_w)
            right_scroll.setMinimumHeight(r_nat_h + 4)
            self.atlas_splitter.setSizes([292, r_nat_h + 4])
            self.atlas_splitter.updateGeometry()
            self.atlas_detail_inner.updateGeometry()

            self.atlas_detail_lay.invalidate()
            req_h = (
                self.atlas_detail_lay.totalHeightForWidth(target_w)
                if self.atlas_detail_lay.hasHeightForWidth() and target_w > 0
                else self.atlas_detail_lay.totalMinimumSize().height()
            )
            req_h = max(
                req_h,
                self.atlas_detail_lay.totalMinimumSize().height(),
                self.atlas_detail_lay.totalSizeHint().height(),
                vp_h,
            )
            if target_w > 0 and req_h > 0:
                self.atlas_detail_inner.resize(target_w, req_h)
                vp_w2 = vp.width()
                if 160 < vp_w2 < target_w:
                    r_nat_h = _calc_right_natural_h(vp_w2)
                    right_scroll.setMinimumHeight(r_nat_h + 4)
                    self.atlas_splitter.setSizes([292, r_nat_h + 4])
                    self.atlas_splitter.updateGeometry()
                    self.atlas_detail_lay.invalidate()
                    req_h2 = (
                        self.atlas_detail_lay.totalHeightForWidth(vp_w2)
                        if self.atlas_detail_lay.hasHeightForWidth()
                        else req_h
                    )
                    req_h2 = max(
                        req_h2,
                        self.atlas_detail_lay.totalMinimumSize().height(),
                        self.atlas_detail_lay.totalSizeHint().height(),
                        vp.height(),
                    )
                    self.atlas_detail_inner.resize(vp_w2, req_h2)
            self.atlas_detail_lay.activate()

            rvp = right_scroll.viewport()
            r_final_w = rvp.width() if rvp.width() > 120 else max(180, (vp.width() if vp.width() > 160 else target_w) - 8)
            self.atlas_right_lay.invalidate()
            r_final_h = max(
                r_nat_h,
                rvp.height(),
                self.atlas_right_lay.totalHeightForWidth(r_final_w)
                if self.atlas_right_lay.hasHeightForWidth()
                else self.atlas_right_lay.totalMinimumSize().height(),
            )
            if r_final_w > 0 and r_final_h > 0:
                right_inner.resize(r_final_w, r_final_h)
            self.atlas_right_lay.activate()
            return

        # Horizontal (>= 860px) desktop split mode:
        # 1. Outer atlas_detail_scroll / atlas_detail_inner sync
        if hasattr(self, "atlas_left_tree_card"):
            if self.atlas_left_tree_card.layout() is not None:
                self.atlas_left_tree_card.layout().invalidate()
            self.atlas_left_tree_card.updateGeometry()
        if hasattr(self, "atlas_splitter"):
            self.atlas_splitter.updateGeometry()
        self.atlas_detail_inner.updateGeometry()

        self.atlas_detail_lay.invalidate()
        if self.atlas_detail_lay.hasHeightForWidth() and target_w > 0:
            req_h = self.atlas_detail_lay.totalHeightForWidth(target_w)
        else:
            req_h = self.atlas_detail_lay.totalMinimumSize().height()
        req_h = max(
            req_h,
            self.atlas_detail_lay.totalMinimumSize().height(),
            self.atlas_detail_lay.totalSizeHint().height(),
            vp_h,
        )
        if target_w > 0 and req_h > 0:
            self.atlas_detail_inner.resize(target_w, req_h)
            vp_w2 = vp.width()
            if 160 < vp_w2 < target_w:
                if self.atlas_detail_lay.hasHeightForWidth():
                    req_h2 = max(
                        self.atlas_detail_lay.totalHeightForWidth(vp_w2),
                        self.atlas_detail_lay.totalMinimumSize().height(),
                        vp.height(),
                    )
                else:
                    req_h2 = req_h
                self.atlas_detail_inner.resize(vp_w2, req_h2)
        self.atlas_detail_lay.activate()

        # 2. Inner right-pane atlas_right_scroll / atlas_right_inner sync (Frame-0 & Frame-1 zero squash!)
        if right_inner is not None and right_scroll is not None:
            for ch in right_inner.findChildren(QWidget):
                lay = ch.layout()
                if lay is not None:
                    lay.invalidate()
            self.atlas_preset_wrap.updateGeometry()
            self.atlas_inspector_card.updateGeometry()
            if hasattr(self, "atlas_quick_stages_wrap"):
                self.atlas_quick_stages_wrap.updateGeometry()
            right_inner.updateGeometry()

            rvp = right_scroll.viewport()
            rvp_w = rvp.width()
            rvp_h = rvp.height()
            r_fallback_w = max(220, int(round(target_w * (1.0 - self._saved_horiz_ratio))) - 18)
            r_target_w = rvp_w if rvp_w > 120 else max(r_fallback_w, right_inner.width())
            self.atlas_right_lay.invalidate()
            if self.atlas_right_lay.hasHeightForWidth() and r_target_w > 0:
                r_req_h = self.atlas_right_lay.totalHeightForWidth(r_target_w)
            else:
                r_req_h = self.atlas_right_lay.totalMinimumSize().height()
            r_req_h = max(
                r_req_h,
                self.atlas_right_lay.totalMinimumSize().height(),
                self.atlas_right_lay.totalSizeHint().height(),
                rvp_h,
            )
            if r_target_w > 0 and r_req_h > 0:
                right_inner.resize(r_target_w, r_req_h)
                rvp_w2 = rvp.width()
                if 100 < rvp_w2 < r_target_w:
                    if self.atlas_right_lay.hasHeightForWidth():
                        r_req_h2 = max(
                            self.atlas_right_lay.totalHeightForWidth(rvp_w2),
                            self.atlas_right_lay.totalMinimumSize().height(),
                            rvp.height(),
                        )
                    else:
                        r_req_h2 = r_req_h
                    right_inner.resize(rvp_w2, r_req_h2)
            self.atlas_right_lay.activate()

    def _sync_atlas_canvas_highlights(self) -> None:
        for tr in self._data.atlas_trees:
            graph = self._atlas_map.trees.get(tr.id)
            if graph is None:
                continue
            stage_names = [nd.name for st in tr.stages for nd in st.nodes]
            rec_ids = match_recommended_node_ids(graph, stage_names)
            self.atlas_canvas.set_recommended_ids(tr.id, rec_ids)
            srch_ids = search_atlas_nodes(graph, self._search_query) if self._search_query else ()
            self.atlas_canvas.set_search_matched_ids(tr.id, srch_ids)

            tg = self._tree_guides.get(tr.id)
            if tg is not None:
                self.atlas_canvas.set_node_tiers(
                    tr.id,
                    {nid: ng.tier for nid, ng in tg.nodes.items()},
                )
                act_pr = self._active_preset_for_tree(tr.id)
                eff_choices = {
                    nid: self._effective_choice_for_node(tr.id, nid, preset=act_pr)
                    for nid, gnd in graph.nodes.items()
                    if gnd.is_choice
                }
                self.atlas_canvas.set_active_choices(tr.id, eff_choices)
                custom_alloc = self._custom_allocated_by_tree.get(tr.id)
                if custom_alloc and self._selected_preset_by_tree.get(tr.id) == "__custom__":
                    self.atlas_canvas.set_allocated_path(tr.id, custom_alloc)
                elif act_pr is not None:
                    self.atlas_canvas.set_allocated_path(tr.id, act_pr.allocated_node_ids)
                else:
                    self.atlas_canvas.set_allocated_path(tr.id, ())

    def _focus_canvas_node(self, tree_id: str, node_id: int) -> None:
        self._select_tree(tree_id)
        self.set_atlas_inner_tab(0)
        self._set_atlas_overview(False)
        self.atlas_canvas.focus_node(tree_id, node_id)
        self._on_atlas_node_selected(tree_id, node_id)

    # ------------------------------------------------------------------
    # Atlas Inner Sub-Tab 1: Rehber & Öneriler (Visual Mechanic Loop & Deep-Dive)
    # ------------------------------------------------------------------

    def _build_mechanic_overview_and_steps(
        self,
        target_lay: QVBoxLayout,
        *,
        mech_id: str,
        title_txt: str,
        accent: str,
        how_to_earn_txt: str = "",
        hub_txt: str = "",
        boss_txt: str = "",
        fallback_summary: str = "",
        is_recommended: bool = False,
        rec_reason: str = "",
        on_open_tree: Callable[[], None] | None = None,
        on_open_loot: Callable[[], None] | None = None,
        on_open_bosses: Callable[[], None] | None = None,
        visual_store: list[QWidget] | None = None,
    ) -> None:
        entry = self._pedia.mechanics.get(mech_id)
        banner_icon = getattr(entry, "banner_icon_id", "") or "waystone_t15"
        boss_icon = getattr(entry, "boss_icon_id", "") or banner_icon
        eff_w = self._effective_responsive_width()

        # 1. Visual Lore Hero Card (top of every activity's Guide & Mechanics sub-tab)
        if entry is not None and (getattr(entry, "lore_quote", None) or getattr(entry, "lore_story", None)):
            lore_hero = ActivityLoreHeroCard(
                entry,
                accent=accent,
                show_boss_cta=(on_open_bosses is not None and bool(getattr(entry, "bosses", ()))),
            )
            if on_open_bosses is not None:
                lore_hero.jump_to_bosses.connect(on_open_bosses)
            lore_hero.apply_responsive_width(eff_w)
            target_lay.addWidget(lore_hero)
            if visual_store is not None:
                visual_store.append(lore_hero)

        # 2. Interactive Atlas Access Map Widget ("Haritada Nereden & Nasıl Erişilir?")
        access_nodes = getattr(entry, "atlas_access_nodes", ()) if entry is not None else ()
        if access_nodes:
            access_widget = InteractiveAtlasAccessWidget(
                access_nodes,
                title_key="endgame.access.title",
                subtitle_key="endgame.access.subtitle",
                accent=accent,
                atlas_map_image_id=getattr(entry, "atlas_map_image_id", ""),
            )
            access_widget.apply_responsive_width(eff_w)
            target_lay.addWidget(access_widget)
            if visual_store is not None:
                visual_store.append(access_widget)

        # 3. Mechanic Deep-Dive Section ("Mekanik Nasıl Çalışır?")
        deep_dives = getattr(entry, "mechanic_deep_dive", ()) if entry is not None else ()
        if deep_dives:
            deep_section = MechanicDeepDiveSection(deep_dives, accent=accent)
            deep_section.apply_responsive_width(eff_w)
            target_lay.addWidget(deep_section)
            if visual_store is not None:
                visual_store.append(deep_section)

        hero = _card_frame(
            "GoldCard",
            f"QFrame#GoldCard {{ background:#141925; border:1px solid {accent}; border-radius:8px; }}",
        )
        h_lay = QVBoxLayout(hero)
        h_lay.setContentsMargins(12, 10, 12, 10)
        h_lay.setSpacing(8)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        hdr_row.addWidget(
            _make_item_socket_frame(
                banner_icon,
                box_size=64,
                icon_size=56,
                border_hex=accent,
                bg_hex="#0B0F19",
            ),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

        hdr_mid = QVBoxLayout()
        hdr_mid.setSpacing(3)
        title_line = QHBoxLayout()
        title_line.setSpacing(7)
        if mech_id in ATLAS_TREE_TO_TOP_INDEX:
            emblem_lbl = QLabel()
            emblem_lbl.setPixmap(make_atlas_tree_icon(mech_id, 26, active=True).pixmap(26, 26))
            emblem_lbl.setFixedSize(28, 28)
            emblem_lbl.setStyleSheet("background:transparent;")
            title_line.addWidget(emblem_lbl)

        t_lbl = _MastersWrapLabel(title_txt)
        t_lbl.setStyleSheet(f"color:{accent};font-size:15px;font-weight:800;background:transparent;")
        title_line.addWidget(t_lbl, 1)

        if is_recommended:
            title_line.addWidget(
                _MastersPillLabel(
                    t("dash.endgame.recommended_badge"),
                    _pill_style("#C89B3C", "#F8D476", "#2B2210"),
                )
            )
        hdr_mid.addLayout(title_line)

        if hub_txt or boss_txt:
            meta_parts: list[str] = []
            if hub_txt:
                meta_parts.append(f"<b>{html.escape(t('dash.endgame.atlas.hub'))}:</b> {html.escape(hub_txt)}")
            if boss_txt:
                meta_parts.append(f"<b>{html.escape(t('dash.endgame.atlas.boss'))}:</b> {html.escape(boss_txt)}")
            meta_lbl = _MastersWrapLabel("  ·  ".join(meta_parts))
            meta_lbl.setStyleSheet("color:#C4CFE5;font-size:11px;background:transparent;")
            hdr_mid.addWidget(meta_lbl)

        jump_row = QHBoxLayout()
        jump_row.setSpacing(6)
        if on_open_tree is not None:
            tree_lbl = (
                t("dash.endgame.inner.core_tree")
                if mech_id == "core"
                else t("dash.endgame.inner.tree_fmt", name=t(f"dash.endgame.top.{mech_id}"))
            )
            jb_tree = _MastersChipButton(f"⌖ {tree_lbl} →".replace("&", "&&"), min_hint_cap=34)
            jb_tree.setObjectName("GoldButton")
            jb_tree.setFixedHeight(24)
            jb_tree.clicked.connect(on_open_tree)
            jump_row.addWidget(jb_tree)
        if on_open_loot is not None:
            jb_loot = _MastersChipButton(
                f"{t('dash.endgame.inner.loot')} →".replace("&", "&&"),
                min_hint_cap=34,
            )
            jb_loot.setObjectName("GoldOutlineBtn")
            jb_loot.setFixedHeight(24)
            jb_loot.clicked.connect(on_open_loot)
            jump_row.addWidget(jb_loot)
        jump_row.addStretch(1)
        hdr_mid.addLayout(jump_row)
        hdr_row.addLayout(hdr_mid, 1)
        h_lay.addLayout(hdr_row)

        # 2x2 Responsive Mechanic Info Grid
        info_wrap = QWidget()
        info_wrap.setMinimumWidth(0)
        info_grid = QGridLayout(info_wrap)
        info_grid.setContentsMargins(0, 0, 0, 0)
        info_grid.setSpacing(7)

        how_spawns = loc_text(entry.how_it_spawns) if entry is not None else fallback_summary
        dna_syn = loc_text(entry.dna_synergy) if entry is not None else ""
        if rec_reason and dna_syn:
            dna_combined = f"★ {rec_reason}\n{dna_syn}"
        else:
            dna_combined = f"★ {rec_reason}" if rec_reason else (dna_syn or fallback_summary)
        boss_unlk = loc_text(entry.boss_unlock) if entry is not None else boss_txt

        info_specs: list[tuple[str, str, str, str | None]] = [
            (t("dash.endgame.pedia.sec_encounter"), how_spawns or fallback_summary, accent, None),
            (t("dash.endgame.pedia.sec_dna_tips"), dna_combined, "#F3CA63", None),
        ]
        if how_to_earn_txt:
            info_specs.append((t("dash.endgame.atlas.earn"), how_to_earn_txt, "#5CE09A", None))
        if boss_unlk:
            info_specs.append((t("dash.endgame.pedia.sec_boss_unlock"), boss_unlk, "#E88B4C", boss_icon))

        cols = 2 if self._effective_responsive_width() >= 820 else 1
        for idx, (sec_title, sec_body, bd_col, opt_icon) in enumerate(info_specs):
            sub_c = _card_frame(
                "SurfaceCard",
                f"QFrame#SurfaceCard {{ background:#101520; border:1px solid #283249;"
                f" border-left:3px solid {bd_col}; border-radius:6px; }}",
            )
            sc_row = QHBoxLayout(sub_c)
            sc_row.setContentsMargins(9, 7, 9, 7)
            sc_row.setSpacing(8)
            if opt_icon:
                sc_row.addWidget(
                    _make_item_socket_frame(
                        opt_icon,
                        box_size=46,
                        icon_size=40,
                        border_hex=bd_col,
                        bg_hex="#0B0F19",
                    ),
                    0,
                    Qt.AlignmentFlag.AlignTop,
                )
            sc_col = QVBoxLayout()
            sc_col.setSpacing(2)
            sh_lbl = _MastersWrapLabel(sec_title)
            sh_lbl.setStyleSheet(f"color:{bd_col};font-size:11px;font-weight:700;background:transparent;")
            sb_lbl = _MastersWrapLabel(sec_body)
            sb_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
            sc_col.addWidget(sh_lbl)
            sc_col.addWidget(sb_lbl)
            sc_col.addStretch(1)
            sc_row.addLayout(sc_col, 1)
            info_grid.addWidget(sub_c, idx // cols, idx % cols)
        for c in range(cols):
            info_grid.setColumnStretch(c, 1)
        h_lay.addWidget(info_wrap)
        target_lay.addWidget(hero)

        # Visual Step-by-Step Mechanic Loop (3–4 cards with 48x48 PNG item/mechanic sockets)
        steps = getattr(entry, "steps", ()) if entry is not None else ()
        if steps:
            loop_hdr = _MastersWrapLabel(t("dash.endgame.pedia.sec_loop"))
            loop_hdr.setStyleSheet(
                f"color:{accent};font-size:12px;font-weight:800;padding-left:2px;background:transparent;"
            )
            target_lay.addWidget(loop_hdr)

            steps_wrap = QWidget()
            steps_wrap.setMinimumWidth(0)
            s_grid = QGridLayout(steps_wrap)
            s_grid.setContentsMargins(0, 0, 0, 0)
            s_grid.setSpacing(8)

            eff_w = self._effective_responsive_width()
            if eff_w >= 1020:
                s_cols = max(1, min(4, len(steps)))
            elif eff_w >= 720:
                s_cols = 2
            else:
                s_cols = 1

            for idx, st in enumerate(steps):
                st_card = _card_frame(
                    "SurfaceCard",
                    f"QFrame#SurfaceCard {{ background:#131824; border:1px solid #2B3449;"
                    f" border-top:2px solid {accent}; border-radius:7px; }}",
                )
                stl = QVBoxLayout(st_card)
                stl.setContentsMargins(10, 8, 10, 9)
                stl.setSpacing(5)

                st_top = QHBoxLayout()
                st_top.setSpacing(8)
                st_top.addWidget(
                    _make_item_socket_frame(
                        st.icon_id,
                        box_size=48,
                        icon_size=42,
                        border_hex=accent,
                        bg_hex="#0B0F19",
                    ),
                    0,
                    Qt.AlignmentFlag.AlignTop,
                )

                st_tcol = QVBoxLayout()
                st_tcol.setSpacing(2)
                num_pill = _MastersPillLabel(
                    str(st.num),
                    _pill_style(accent, "#FFF5D6", "#1C2130"),
                )
                st_tcol.addWidget(num_pill, 0, Qt.AlignmentFlag.AlignLeft)
                st_title = _MastersWrapLabel(loc_text(st.title))
                st_title.setStyleSheet("color:#F3F7FF;font-size:11px;font-weight:700;background:transparent;")
                st_tcol.addWidget(st_title)
                st_top.addLayout(st_tcol, 1)
                stl.addLayout(st_top)

                st_desc = _MastersWrapLabel(loc_text(st.desc))
                st_desc.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
                stl.addWidget(st_desc)
                stl.addStretch(1)
                s_grid.addWidget(st_card, idx // s_cols, idx % s_cols)

            for c in range(s_cols):
                s_grid.setColumnStretch(c, 1)
            target_lay.addWidget(steps_wrap)

    def _render_atlas_guide_subtab(self) -> None:
        self._atlas_guide_visual_widgets.clear()
        _clear_layout_safe(self.atlas_guide_lay)
        selected_tree = self._current_atlas_tree_guide()
        if selected_tree is None:
            return

        rec_set = set(self._rec.recommended_trees)
        rec_reason = (
            loc_text(self._rec.tree_reasons[selected_tree.id])
            if selected_tree.id in self._rec.tree_reasons
            else ""
        )
        earn_full = loc_text(selected_tree.how_to_earn)
        rules_note = loc_text(selected_tree.rules_note)
        if rules_note:
            earn_full = f"{earn_full}\n• {rules_note}" if earn_full else rules_note

        self._build_mechanic_overview_and_steps(
            self.atlas_guide_lay,
            mech_id=selected_tree.id,
            title_txt=loc_text(selected_tree.name),
            accent=selected_tree.accent,
            how_to_earn_txt=earn_full,
            hub_txt=loc_text(selected_tree.hub),
            boss_txt=loc_text(selected_tree.boss),
            fallback_summary=loc_text(selected_tree.summary),
            is_recommended=(selected_tree.id in rec_set),
            rec_reason=rec_reason,
            on_open_tree=lambda: self.set_atlas_inner_tab(0),
            on_open_loot=lambda: self.set_atlas_inner_tab(2),
            on_open_bosses=lambda: self.set_atlas_inner_tab(3),
            visual_store=self._atlas_guide_visual_widgets,
        )

        # Mechanic-Specific Deep-Dive Sections
        if selected_tree.id == "abyss":
            self._append_abyss_deep_dive(self.atlas_guide_lay)
        elif selected_tree.id == "temple":
            self._append_temple_deep_dive(self.atlas_guide_lay)

        # Progression Stage Cards (0-20 / 20-45 / 45-75 etc.) with 1-click Node Jump (`⌖`)
        cur_graph = self._atlas_map.trees.get(selected_tree.id)
        for st in selected_tree.stages:
            st_card = _card_frame("SurfaceCard")
            s_lay = QVBoxLayout(st_card)
            s_lay.setContentsMargins(11, 8, 11, 9)
            s_lay.setSpacing(5)

            s_hdr = QHBoxLayout()
            rng_pill = _MastersPillLabel(
                f"{st.range_label} pts",
                _pill_style(selected_tree.accent, "#FFF6DA", "#192030"),
            )
            s_hdr.addWidget(rng_pill)
            st_title = _MastersWrapLabel(loc_text(st.title))
            st_title.setStyleSheet("color:#F0F4FC;font-size:12px;font-weight:700;background:transparent;")
            s_hdr.addWidget(st_title, 1)
            s_lay.addLayout(s_hdr)

            for nd in st.nodes:
                matched_node = None
                if cur_graph is not None:
                    m_ids = match_recommended_node_ids(cur_graph, [nd.name])
                    if m_ids:
                        matched_node = cur_graph.nodes.get(sorted(m_ids)[0])
                row_l = QHBoxLayout()
                row_l.setSpacing(6)
                nd_lbl = _MastersWrapLabel(
                    f"• <b style='color:#F3CA63;'>{html.escape(nd.name)}</b> — {html.escape(loc_text(nd.desc))}"
                )
                nd_lbl.setStyleSheet("color:#CBD4E6;font-size:11px;background:transparent;")
                row_l.addWidget(nd_lbl, 1)
                if matched_node is not None:
                    focus_btn = QPushButton("⌖")
                    focus_btn.setObjectName("ChipButton")
                    focus_btn.setFixedSize(26, 22)
                    focus_btn.setStyleSheet("padding:0px;font-size:13px;font-weight:700;")
                    focus_btn.setToolTip(matched_node.name)
                    focus_btn.clicked.connect(
                        lambda _c=False, tid=selected_tree.id, nid=matched_node.node_id: self._focus_canvas_node(
                            tid, nid
                        )
                    )
                    row_l.addWidget(focus_btn, 0, Qt.AlignmentFlag.AlignTop)
                s_lay.addLayout(row_l)

            self.atlas_guide_lay.addWidget(st_card)

        traps = loc_list(selected_tree.traps)
        if traps:
            trap_card = _card_frame("WarningBanner")
            tr_lay = QVBoxLayout(trap_card)
            tr_lay.setContentsMargins(11, 8, 11, 8)
            tr_lay.setSpacing(3)
            tr_hdr = _MastersWrapLabel(f"⚠ {t('dash.endgame.atlas.traps_title')}")
            tr_hdr.setStyleSheet("color:#F59D73;font-size:11px;font-weight:700;background:transparent;")
            tr_lay.addWidget(tr_hdr)
            for tip in traps:
                tl = _MastersWrapLabel(f"• {tip}")
                tl.setStyleSheet("color:#F7D7C7;font-size:11px;background:transparent;")
                tr_lay.addWidget(tl)
            self.atlas_guide_lay.addWidget(trap_card)

        self.atlas_guide_lay.addStretch(1)

    def _append_abyss_deep_dive(self, target_lay: QVBoxLayout) -> None:
        verdict = _card_frame("GoldCard")
        v_lay = QVBoxLayout(verdict)
        v_lay.setContentsMargins(11, 9, 11, 9)
        v_lay.setSpacing(5)

        v_hdr = QBoxLayout(
            QBoxLayout.Direction.LeftToRight
            if self._effective_responsive_width() >= 900
            else QBoxLayout.Direction.TopToBottom
        )
        v_hdr.setSpacing(6)

        v_title_row = QHBoxLayout()
        v_title_row.setSpacing(8)
        emb = QLabel()
        emb.setPixmap(make_atlas_tree_icon("abyss", 26, active=True).pixmap(26, 26))
        emb.setStyleSheet("background:transparent;")
        v_title_row.addWidget(emb)
        vt = _MastersWrapLabel(t("dash.endgame.abyss.verdict_title"))
        vt.setStyleSheet("color:#5CE09A;font-size:13px;font-weight:700;background:transparent;")
        v_title_row.addWidget(vt, 1)
        v_hdr.addLayout(v_title_row, 1)

        v_btns = QHBoxLayout()
        v_btns.setSpacing(5)
        vid_btn = _MastersChipButton(t("dash.endgame.abyss.video_btn"), min_hint_cap=30)
        vid_btn.setObjectName("ChipButton")
        vid_btn.setFixedHeight(24)
        vid_btn.setToolTip(MISOXSHIRU_ABYSS_VIDEO_URL)
        vid_btn.clicked.connect(lambda: self.open_url_requested.emit(MISOXSHIRU_ABYSS_VIDEO_URL))
        v_btns.addWidget(vid_btn)

        vile_btn = _MastersChipButton(t("dash.endgame.abyss.vile_btn"), min_hint_cap=34)
        vile_btn.setObjectName("GoldButton")
        vile_btn.setFixedHeight(24)
        vile_btn.clicked.connect(lambda: self.focus_atlas_node("abyss", "Vile Treasures"))
        v_btns.addWidget(vile_btn)

        bop_btn = _MastersChipButton("Balance of Power →", min_hint_cap=34)
        bop_btn.setObjectName("GoldOutlineBtn")
        bop_btn.setFixedHeight(24)
        bop_btn.clicked.connect(lambda: self.focus_atlas_node("abyss", "Balance of Power"))
        v_btns.addWidget(bop_btn)

        map_pill = _MastersPillLabel(
            t("dash.endgame.abyss.map_pick", name=self._rec.mapping_abyss_faction.title()),
            _pill_style("#5CE09A", "#C7FFE0", "#12241C"),
        )
        v_btns.addWidget(map_pill)
        craft_pill = _MastersPillLabel(
            t("dash.endgame.abyss.craft_pick", name=self._rec.crafting_abyss_faction.title()),
            _pill_style("#C89B3C", "#F8D476", "#231E12"),
        )
        v_btns.addWidget(craft_pill)
        v_btns.addStretch(0)
        v_hdr.addLayout(v_btns, 0)
        v_lay.addLayout(v_hdr)

        v_body = _MastersWrapLabel(loc_text(self._rec.abyss_reason))
        v_body.setStyleSheet("color:#DDE6F7;font-size:11px;background:transparent;")
        v_lay.addWidget(v_body)
        target_lay.addWidget(verdict)

        # 4 Abyss Faction Comparison Cards
        grid_wrap = QWidget()
        grid_wrap.setMinimumWidth(0)
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)

        fac_icons = {
            "amanamu": "omen_of_the_liege",
            "kurgal": "omen_of_the_blackblooded",
            "ulaman": "omen_of_the_sovereign",
            "anarchy": "omen_of_abyssal_echoes",
        }
        cols = 2 if self._effective_responsive_width() >= 820 else 1
        for i, fac in enumerate(self._data.abyss_factions):
            is_map_rec = fac.id == self._rec.mapping_abyss_faction
            is_craft_rec = fac.id == self._rec.crafting_abyss_faction
            border = "#C89B3C" if (is_map_rec or is_craft_rec) else "#2B3449"
            card = _card_frame(
                "SurfaceCard",
                f"QFrame#SurfaceCard {{ background:#131824; border:1px solid {border};"
                f" border-top:3px solid {fac.accent}; border-radius:7px; }}",
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 9)
            cl.setSpacing(5)

            hdr_row = QHBoxLayout()
            hdr_row.setSpacing(8)
            hdr_row.addWidget(
                _make_item_socket_frame(
                    fac_icons.get(fac.id, "abyss_precursor_tablet"),
                    box_size=42,
                    icon_size=36,
                    border_hex=fac.accent,
                    bg_hex="#0B0F19",
                ),
                0,
                Qt.AlignmentFlag.AlignTop,
            )
            title_col = QVBoxLayout()
            title_col.setSpacing(2)
            name_lbl = _MastersWrapLabel(loc_text(fac.title_short))
            name_lbl.setStyleSheet(f"color:{fac.accent};font-size:13px;font-weight:700;background:transparent;")
            title_col.addWidget(name_lbl)
            role_lbl = _MastersWrapLabel(loc_text(fac.role_badge))
            role_lbl.setStyleSheet("color:#F3CA63;font-size:10px;font-weight:600;background:transparent;")
            title_col.addWidget(role_lbl)
            hdr_row.addLayout(title_col, 1)

            if is_map_rec:
                hdr_row.addWidget(
                    _MastersPillLabel(
                        t("dash.endgame.abyss.badge_map"),
                        _pill_style("#5CE09A", "#C7FFE0", "#11241B"),
                    ),
                    0,
                    Qt.AlignmentFlag.AlignTop,
                )
            if is_craft_rec:
                hdr_row.addWidget(
                    _MastersPillLabel(
                        t("dash.endgame.abyss.badge_craft"),
                        _pill_style("#C89B3C", "#F8D476", "#231E12"),
                    ),
                    0,
                    Qt.AlignmentFlag.AlignTop,
                )
            cl.addLayout(hdr_row)

            for field_key, field_val in (
                ("dash.endgame.abyss.lbl_monsters", fac.monsters),
                ("dash.endgame.abyss.lbl_lichborn", fac.lichborn),
                ("dash.endgame.abyss.lbl_chest", fac.chest),
                ("dash.endgame.abyss.lbl_omen", fac.omen),
                ("dash.endgame.abyss.lbl_mods", fac.mod_pool),
            ):
                fl = _MastersWrapLabel(
                    f"<b style='color:#9EB0CF;'>{html.escape(t(field_key))}:</b> "
                    f"{html.escape(loc_text(field_val))}"
                )
                fl.setStyleSheet("color:#D2DBED;font-size:10px;background:transparent;")
                cl.addWidget(fl)

            verd_lbl = _MastersWrapLabel(loc_text(fac.verdict))
            verd_lbl.setStyleSheet(
                "color:#EAEFFA;font-size:10px;font-style:italic;background:#1A2131;"
                "border-radius:4px;padding:5px;"
            )
            cl.addWidget(verd_lbl)
            cl.addStretch(1)

            if fac.market_query:
                mb = _MastersChipButton(
                    t("dash.endgame.btn_market_short", item=fac.market_query).replace("&", "&&"),
                    min_hint_cap=36,
                )
                mb.setObjectName("ChipButton")
                mb.setFixedHeight(25)
                mb.clicked.connect(lambda _c=False, q=fac.market_query: self.open_market_search_requested.emit(q))
                cl.addWidget(mb)
            grid.addWidget(card, i // cols, i % cols)
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        target_lay.addWidget(grid_wrap)

        # Well of Souls · Desecration 3 Steps
        well_card = _card_frame("SurfaceCard")
        w_lay = QVBoxLayout(well_card)
        w_lay.setContentsMargins(11, 9, 11, 10)
        w_lay.setSpacing(6)
        w_hdr = QHBoxLayout()
        wt = _MastersWrapLabel(t("dash.endgame.abyss.well_title"))
        wt.setStyleSheet("color:#5CE09A;font-size:12px;font-weight:700;background:transparent;")
        w_hdr.addWidget(wt, 1)
        btn_craft = _MastersChipButton(t("dash.endgame.btn_open_craft").replace("&", "&&"), min_hint_cap=32)
        btn_craft.setObjectName("ChipButton")
        btn_craft.setFixedHeight(24)
        btn_craft.clicked.connect(self.open_craft_tab_requested.emit)
        w_hdr.addWidget(btn_craft)
        btn_omen = _MastersChipButton(t("dash.endgame.btn_omen_guide").replace("&", "&&"), min_hint_cap=32)
        btn_omen.setObjectName("GoldOutlineBtn")
        btn_omen.setFixedHeight(24)
        btn_omen.clicked.connect(lambda: self.open_cheatsheet_requested.emit("crafting", "omen"))
        w_hdr.addWidget(btn_omen)
        w_lay.addLayout(w_hdr)

        steps_box = QBoxLayout(
            QBoxLayout.Direction.LeftToRight
            if self._effective_responsive_width() >= 780
            else QBoxLayout.Direction.TopToBottom
        )
        steps_box.setSpacing(8)
        for st in self._data.well_of_souls_steps:
            sc = _card_frame(
                "SurfaceCard",
                "QFrame#SurfaceCard { background:#101520; border:1px solid #2A3844; border-radius:6px; }",
            )
            sl = QVBoxLayout(sc)
            sl.setContentsMargins(9, 7, 9, 7)
            sl.setSpacing(3)
            st_t = _MastersWrapLabel(f"{st.num}. {loc_text(st.title)}")
            st_t.setStyleSheet("color:#70E69A;font-size:11px;font-weight:700;background:transparent;")
            st_d = _MastersWrapLabel(loc_text(st.desc))
            st_d.setStyleSheet("color:#C8D3E6;font-size:10px;background:transparent;")
            sl.addWidget(st_t)
            sl.addWidget(st_d)
            sl.addStretch(1)
            steps_box.addWidget(sc, 1)
        w_lay.addLayout(steps_box)
        target_lay.addWidget(well_card)

    def _append_temple_deep_dive(self, target_lay: QVBoxLayout) -> None:
        tg = self._data.temple_guide

        console_card = _card_frame(
            "GoldCard",
            "QFrame#GoldCard { background:#161924; border:1px solid #E8A84C; border-radius:8px; }",
        )
        hl = QVBoxLayout(console_card)
        hl.setContentsMargins(11, 9, 11, 9)
        hl.setSpacing(6)
        hr = QHBoxLayout()
        hr.setSpacing(8)
        tt = _MastersWrapLabel(loc_text(tg.title))
        tt.setStyleSheet("color:#E8A84C;font-size:13px;font-weight:700;background:transparent;")
        hr.addWidget(tt, 1)
        cb = _MastersPillLabel(
            loc_text(tg.cost_badge),
            _pill_style("#9C7221", "#F8D476", "#211B11"),
        )
        hr.addWidget(cb)
        hl.addLayout(hr)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        open_tree = _MastersChipButton(t("dash.endgame.temple.open_tree_btn").replace("&", "&&"), min_hint_cap=34)
        open_tree.setObjectName("GoldButton")
        open_tree.setFixedHeight(25)
        open_tree.clicked.connect(lambda: self.focus_atlas_node("temple", "Transcendent Progress"))
        act_row.addWidget(open_tree)

        az_btn = _MastersChipButton(t("dash.endgame.btn_atziri_guide").replace("&", "&&"), min_hint_cap=34)
        az_btn.setObjectName("GoldOutlineBtn")
        az_btn.setFixedHeight(25)
        az_btn.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", "atziri"))
        act_row.addWidget(az_btn)

        mkt_btn = _MastersChipButton(
            t("dash.endgame.btn_market", item="Temple Tablet").replace("&", "&&"),
            min_hint_cap=34,
        )
        mkt_btn.setObjectName("ChipButton")
        mkt_btn.setFixedHeight(25)
        mkt_btn.clicked.connect(lambda: self.open_market_search_requested.emit("Temple Tablet"))
        act_row.addWidget(mkt_btn)
        act_row.addStretch(1)
        hl.addLayout(act_row)

        for b in loc_list(tg.bullets):
            bl = _MastersWrapLabel(f"• {b}")
            bl.setStyleSheet("color:#D2DBED;font-size:11px;background:transparent;")
            hl.addWidget(bl)
        hf = _MastersWrapLabel(f"⚠ {loc_text(tg.hotfix_note)}")
        hf.setStyleSheet(
            "color:#F5A67B;font-size:10px;background:#2A1812;border:1px solid #7E432D;"
            "border-radius:5px;padding:6px 8px;"
        )
        hl.addWidget(hf)
        target_lay.addWidget(console_card)

        if tg.unlock_steps:
            u_card = _card_frame("SurfaceCard")
            ul = QVBoxLayout(u_card)
            ul.setContentsMargins(11, 8, 11, 9)
            ul.setSpacing(6)
            uh = _MastersWrapLabel(t("dash.endgame.temple.unlock_title"))
            uh.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
            ul.addWidget(uh)
            sr = QBoxLayout(
                QBoxLayout.Direction.LeftToRight
                if self._effective_responsive_width() >= 780
                else QBoxLayout.Direction.TopToBottom
            )
            sr.setSpacing(8)
            for st in tg.unlock_steps:
                sc = _card_frame(
                    "SurfaceCard",
                    "QFrame#SurfaceCard { background:#101520; border:1px solid #4A3E26; border-radius:6px; }",
                )
                sl = QVBoxLayout(sc)
                sl.setContentsMargins(10, 8, 10, 8)
                sl.setSpacing(4)
                st_t = _MastersWrapLabel(f"{st.num}. {loc_text(st.title)}")
                st_t.setStyleSheet("color:#FFE09E;font-size:11px;font-weight:700;background:transparent;")
                st_d = _MastersWrapLabel(loc_text(st.desc))
                st_d.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
                sl.addWidget(st_t)
                sl.addWidget(st_d)
                sl.addStretch(1)
                sr.addWidget(sc, 1)
            ul.addLayout(sr)
            target_lay.addWidget(u_card)

        if tg.rooms:
            r_hdr = _MastersWrapLabel(t("dash.endgame.temple.rooms_title"))
            r_hdr.setStyleSheet("color:#E8A84C;font-size:12px;font-weight:700;padding-left:2px;background:transparent;")
            target_lay.addWidget(r_hdr)
            rw = QWidget()
            rw.setMinimumWidth(0)
            rg = QGridLayout(rw)
            rg.setContentsMargins(0, 0, 0, 0)
            rg.setSpacing(8)
            cols = 2 if self._effective_responsive_width() >= 820 else 1
            for i, rm in enumerate(tg.rooms):
                rc = _card_frame(
                    "SurfaceCard",
                    f"QFrame#SurfaceCard {{ background:#131824; border:1px solid #2B3449;"
                    f" border-left:3px solid {rm.accent}; border-radius:6px; }}",
                )
                rl = QVBoxLayout(rc)
                rl.setContentsMargins(10, 8, 10, 8)
                rl.setSpacing(3)
                rh_r = QHBoxLayout()
                rn = _MastersWrapLabel(rm.name)
                rn.setStyleSheet(f"color:{rm.accent};font-size:12px;font-weight:700;background:transparent;")
                rh_r.addWidget(rn, 1)
                tp = _MastersPillLabel(
                    loc_text(rm.tier),
                    _pill_style(rm.accent, "#FFF6DA", "#192030"),
                )
                rh_r.addWidget(tp)
                rl.addLayout(rh_r)
                rd = _MastersWrapLabel(loc_text(rm.desc))
                rd.setStyleSheet("color:#CFD8EA;font-size:10px;background:transparent;")
                rl.addWidget(rd)
                rg.addWidget(rc, i // cols, i % cols)
            for c in range(cols):
                rg.setColumnStretch(c, 1)
            target_lay.addWidget(rw)

        if tg.key_notables:
            n_card = _card_frame("SurfaceCard")
            nl = QVBoxLayout(n_card)
            nl.setContentsMargins(11, 8, 11, 9)
            nl.setSpacing(5)
            nh = _MastersWrapLabel(t("dash.endgame.temple.notables_title"))
            nh.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
            nl.addWidget(nh)
            ng = QGridLayout()
            ng.setSpacing(6)
            n_cols = 3 if self._effective_responsive_width() >= 860 else 2
            for idx, nb_name in enumerate(tg.key_notables):
                nb_btn = _MastersChipButton(f"⌖ {nb_name}".replace("&", "&&"), min_hint_cap=36)
                nb_btn.setObjectName("ChipButton")
                nb_btn.setFixedHeight(25)
                nb_btn.clicked.connect(
                    lambda _c=False, nm=nb_name: self.focus_atlas_node("temple", nm)
                )
                ng.addWidget(nb_btn, idx // n_cols, idx % n_cols)
            for c in range(n_cols):
                ng.setColumnStretch(c, 1)
            nl.addLayout(ng)
            target_lay.addWidget(n_card)

    # ------------------------------------------------------------------
    # Shared Visual PoE 2 Loot & Exclusive Drops Renderer (Atlas + Conquerors)
    # ------------------------------------------------------------------

    def _set_atlas_loot_category(self, category: str) -> None:
        self._atlas_loot_cat = category
        self._render_atlas_loot_subtab()

    def _set_conq_loot_category(self, category: str) -> None:
        self._conq_loot_cat = category
        self._render_conquerors_loot()

    def _render_atlas_loot_subtab(self) -> None:
        _clear_layout_safe(self.atlas_loot_lay)
        self._atlas_loot_cat_btns.clear()
        selected_tree = self._current_atlas_tree_guide()
        tid = selected_tree.id if selected_tree is not None else self._selected_tree_id
        accent = selected_tree.accent if selected_tree is not None else "#F3CA63"
        entry = self._pedia.mechanics.get(tid)
        items = getattr(entry, "items", ()) if entry is not None else ()
        mech_title = t(f"dash.endgame.top.{tid}")
        self._populate_pedia_loot_layout(
            self.atlas_loot_lay,
            mechanic_name=mech_title,
            items=items,
            active_cat=self._atlas_loot_cat,
            cat_btn_store=self._atlas_loot_cat_btns,
            on_cat_selected=self._set_atlas_loot_category,
            accent=accent,
        )

    def _render_conquerors_loot(self) -> None:
        _clear_layout_safe(self.conq_loot_lay)
        self._conq_loot_cat_btns.clear()
        entry = self._pedia.mechanics.get("conquerors")
        items = getattr(entry, "items", ()) if entry is not None else ()
        self._populate_pedia_loot_layout(
            self.conq_loot_lay,
            mechanic_name=t("dash.endgame.top.conquerors"),
            items=items,
            active_cat=self._conq_loot_cat,
            cat_btn_store=self._conq_loot_cat_btns,
            on_cat_selected=self._set_conq_loot_category,
            accent="#F3CA63",
        )

    def _render_atlas_bosses_subtab(self) -> None:
        self._atlas_boss_showcase = None
        _clear_layout_safe(self.atlas_bosses_lay)
        selected_tree = self._current_atlas_tree_guide()
        tid = selected_tree.id if selected_tree is not None else self._selected_tree_id
        accent = selected_tree.accent if selected_tree is not None else "#F3CA63"
        entry = self._pedia.mechanics.get(tid)
        bosses = getattr(entry, "bosses", ()) if entry is not None else ()
        if not bosses:
            empty_lbl = _MastersWrapLabel(t("dash.endgame.no_matches"))
            empty_lbl.setStyleSheet("color:#8B95AC;padding:12px;font-size:12px;")
            self.atlas_bosses_lay.addWidget(empty_lbl)
            self.atlas_bosses_lay.addStretch(1)
            return
        showcase = BossBattleShowcaseWidget(bosses, accent=accent)
        showcase.market_search_requested.connect(self.open_market_search_requested.emit)
        showcase.apply_responsive_width(self._effective_responsive_width())
        self.atlas_bosses_lay.addWidget(showcase)
        self.atlas_bosses_lay.addStretch(1)
        self._atlas_boss_showcase = showcase

    def _render_conquerors_bosses(self) -> None:
        self._conq_boss_showcase = None
        _clear_layout_safe(self.conq_bosses_lay)
        entry = self._pedia.mechanics.get("conquerors")
        bosses = getattr(entry, "bosses", ()) if entry is not None else ()
        if not bosses:
            empty_lbl = _MastersWrapLabel(t("dash.endgame.no_matches"))
            empty_lbl.setStyleSheet("color:#8B95AC;padding:12px;font-size:12px;")
            self.conq_bosses_lay.addWidget(empty_lbl)
            self.conq_bosses_lay.addStretch(1)
            return
        showcase = BossBattleShowcaseWidget(bosses, accent="#F3CA63")
        showcase.market_search_requested.connect(self.open_market_search_requested.emit)
        showcase.apply_responsive_width(self._effective_responsive_width())
        self.conq_bosses_lay.addWidget(showcase)
        self.conq_bosses_lay.addStretch(1)
        self._conq_boss_showcase = showcase

    def _populate_pedia_loot_layout(
        self,
        target_lay: QVBoxLayout,
        *,
        mechanic_name: str,
        items: Sequence[Any],
        active_cat: str,
        cat_btn_store: dict[str, QPushButton],
        on_cat_selected: Callable[[str], None],
        accent: str,
    ) -> None:
        hdr_card = _card_frame(
            "GoldCard",
            f"QFrame#GoldCard {{ background:#151924; border:1px solid {accent}; border-radius:8px; }}",
        )
        hl = QVBoxLayout(hdr_card)
        hl.setContentsMargins(11, 8, 11, 9)
        hl.setSpacing(6)

        t_lbl = _MastersWrapLabel(t("dash.endgame.pedia.loot_title_fmt", name=mechanic_name))
        t_lbl.setStyleSheet(f"color:{accent};font-size:14px;font-weight:800;background:transparent;")
        hl.addWidget(t_lbl)

        sub_lbl = _MastersWrapLabel(t("dash.endgame.pedia.loot_subtitle"))
        sub_lbl.setStyleSheet("color:#B5C0D6;font-size:11px;background:transparent;")
        hl.addWidget(sub_lbl)

        cat_counts = {
            "all": len(items),
            "keys": sum(1 for it in items if getattr(it, "category", "") == "keys"),
            "currency": sum(1 for it in items if getattr(it, "category", "") == "currency"),
            "uniques": sum(1 for it in items if getattr(it, "category", "") == "uniques"),
        }
        chips_grid = QGridLayout()
        chips_grid.setContentsMargins(0, 0, 0, 0)
        chips_grid.setSpacing(5)
        chip_cols = 4 if self._effective_responsive_width() >= 780 else 2
        cat_specs = (
            ("all", "dash.endgame.pedia.cat_all"),
            ("keys", "dash.endgame.pedia.cat_keys"),
            ("currency", "dash.endgame.pedia.cat_currency"),
            ("uniques", "dash.endgame.pedia.cat_uniques"),
        )
        for idx, (ck, lk) in enumerate(cat_specs):
            cb = _MastersChipButton(t(lk, n=cat_counts[ck]).replace("&", "&&"), min_hint_cap=34)
            cb.setObjectName("ChipButton")
            cb.setCheckable(True)
            cb.setChecked(active_cat == ck)
            cb.setFixedHeight(25)
            cb.clicked.connect(lambda _c=False, cat=ck: on_cat_selected(cat))
            chips_grid.addWidget(cb, idx // chip_cols, idx % chip_cols)
            cat_btn_store[ck] = cb
        for c in range(chip_cols):
            chips_grid.setColumnStretch(c, 1)
        hl.addLayout(chips_grid)
        target_lay.addWidget(hdr_card)

        cat_filtered = [
            it for it in items if active_cat == "all" or getattr(it, "category", "") == active_cat
        ]
        if self._search_query:
            q_filtered = [
                it
                for it in cat_filtered
                if self._matches_query(
                    it.id,
                    it.market_query,
                    loc_text(it.name),
                    loc_text(it.badge),
                    loc_text(it.source),
                    loc_text(it.effect),
                    loc_text(it.tip),
                )
            ]
            shown_items = q_filtered if q_filtered else cat_filtered
        else:
            shown_items = cat_filtered

        if not shown_items:
            empty_lbl = _MastersWrapLabel(t("dash.endgame.no_matches"))
            empty_lbl.setStyleSheet("color:#8B95AC;padding:10px;font-size:12px;")
            target_lay.addWidget(empty_lbl)
            target_lay.addStretch(1)
            return

        grid_wrap = QWidget()
        grid_wrap.setMinimumWidth(0)
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)

        cols = 2 if self._effective_responsive_width() >= 860 else 1
        for idx, item in enumerate(shown_items):
            cat = str(getattr(item, "category", "currency") or "currency")
            sock_bd, sock_bg, badge_bg, title_fg = _LOOT_CATEGORY_PALETTE.get(
                cat,
                _LOOT_CATEGORY_PALETTE["currency"],
            )
            card = _card_frame(
                "PediaLootCard",
                f"QFrame#PediaLootCard {{ background:#121723; border:1px solid #2A344B;"
                f" border-left:3px solid {sock_bd}; border-radius:7px; }}"
                f"QFrame#PediaLootCard:hover {{ border-color:{sock_bd}; background:#161C2B; }}",
            )
            c_row = QHBoxLayout(card)
            c_row.setContentsMargins(10, 9, 10, 9)
            c_row.setSpacing(10)

            socket = _make_item_socket_frame(
                item.icon_id,
                box_size=64,
                icon_size=56,
                border_hex=sock_bd,
                bg_hex=sock_bg,
            )
            socket.setToolTip(f"{loc_text(item.name)}\n{item.market_query}")
            c_row.addWidget(socket, 0, Qt.AlignmentFlag.AlignTop)

            info_col = QVBoxLayout()
            info_col.setContentsMargins(0, 0, 0, 0)
            info_col.setSpacing(4)

            top_r = QHBoxLayout()
            top_r.setSpacing(6)
            nm_lbl = _MastersWrapLabel(loc_text(item.name))
            nm_lbl.setStyleSheet(f"color:{title_fg};font-size:12px;font-weight:800;background:transparent;")
            top_r.addWidget(nm_lbl, 1)

            badge_txt = loc_text(item.badge)
            if badge_txt:
                top_r.addWidget(
                    _MastersPillLabel(
                        badge_txt,
                        _pill_style(sock_bd, title_fg, badge_bg),
                    ),
                    0,
                    Qt.AlignmentFlag.AlignTop,
                )
            info_col.addLayout(top_r)

            src_txt = loc_text(item.source)
            if src_txt:
                src_lbl = _MastersWrapLabel(
                    f"<b style='color:#9EB0CF;'>{html.escape(t('dash.endgame.pedia.source_lbl'))}</b> "
                    f"{html.escape(src_txt)}"
                )
                src_lbl.setStyleSheet("color:#C2CCE0;font-size:10px;background:transparent;")
                info_col.addWidget(src_lbl)

            eff_txt = loc_text(item.effect)
            if eff_txt:
                eff_lbl = _MastersWrapLabel(eff_txt)
                eff_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
                info_col.addWidget(eff_lbl)

            tip_txt = loc_text(item.tip)
            if tip_txt:
                tip_lbl = _MastersWrapLabel(f"★ {tip_txt}")
                tip_lbl.setStyleSheet(
                    "color:#F2D283;font-size:10px;background:#171D2B;border-radius:4px;padding:4px 6px;"
                )
                info_col.addWidget(tip_lbl)

            info_col.addStretch(1)

            if item.market_query:
                act_r = QHBoxLayout()
                act_r.setContentsMargins(0, 2, 0, 0)
                act_r.addStretch(1)
                m_btn = _MastersChipButton(
                    t("dash.endgame.pedia.search_market_btn").replace("&", "&&"),
                    min_hint_cap=36,
                )
                m_btn.setObjectName("GoldOutlineBtn")
                m_btn.setFixedHeight(24)
                m_btn.setToolTip(item.market_query)
                m_btn.setStyleSheet(
                    f"QPushButton {{ background:#1F1A10; border:1px solid {sock_bd}; color:#FFE59E;"
                    " border-radius:4px; padding:2px 9px; font-size:10px; font-weight:700; }"
                    "QPushButton:hover { background:#2D2414; border-color:#FFE082; color:#FFF7DD; }"
                )
                m_btn.clicked.connect(
                    lambda _c=False, q=item.market_query: self.open_market_search_requested.emit(q)
                )
                act_r.addWidget(m_btn)
                info_col.addLayout(act_r)
                self._loot_market_btns[item.id] = m_btn

            c_row.addLayout(info_col, 1)
            grid.addWidget(card, idx // cols, idx % cols)

        for c in range(cols):
            grid.setColumnStretch(c, 1)
        target_lay.addWidget(grid_wrap)
        target_lay.addStretch(1)

    # ------------------------------------------------------------------
    # Top Tab [7]: Conquerors of Wraeclast (Live Map + Season Guide)
    # ------------------------------------------------------------------

    def _set_conq_faction(self, faction: str) -> None:
        self._conq_faction_filter = faction
        for fk, btn in self._conq_fac_chips.items():
            btn.setChecked(fk == faction)
        self._apply_conquerors_filters()

    def _set_conq_status(self, status: str) -> None:
        self._conq_status_filter = status
        for sk, btn in self._conq_status_chips.items():
            btn.setChecked(sk == status)
        self._apply_conquerors_filters()

    def _on_conq_search_changed(self, text: str) -> None:
        self._conq_search_text = (text or "").strip()
        self._apply_conquerors_filters()

    def _apply_conquerors_filters(self) -> None:
        snap = self._conquerors_snapshot
        if snap is None:
            return
        matched = filter_castles(
            snap,
            faction=self._conq_faction_filter,
            status=self._conq_status_filter,
            search=self._conq_search_text,
        )
        is_active = (
            self._conq_faction_filter != "all"
            or self._conq_status_filter != "all"
            or bool(self._conq_search_text)
        )
        self.castle_canvas.set_filter_matches([c.index for c in matched], filter_active=is_active)

    def _on_castle_selected(self, castle_index: int) -> None:
        self._selected_castle_index = castle_index
        snap = self._conquerors_snapshot
        if snap is None:
            return
        c = snap.by_index().get(castle_index)
        if c is None:
            return
        fac_hex = FACTION_COLORS.get(c.faction, "#CBD5E8")
        flags_list: list[str] = []
        if c.under_attack:
            flags_list.append("<span style='color:#FF8570;'>⚔ Under Attack</span>")
        if c.blood_moon:
            flags_list.append("<span style='color:#F289D8;'>☾ Blood Moon</span>")
        if c.destroyed:
            flags_list.append("<span style='color:#D48888;'>× Destroyed</span>")
        flag_line = (" · " + " / ".join(flags_list)) if flags_list else ""
        adj_txt = ", ".join(f"#{a}" for a in c.adjacent_indices) or "—"
        self.conq_insp_lbl.setText(
            f"<b style='color:{fac_hex};font-size:12px;'>#{c.index} · {html.escape(c.faction)}</b>{flag_line}<br>"
            f"<b>{html.escape(t('dash.endgame.conq.owner_lbl'))}:</b> {html.escape(c.account or '—')}<br>"
            f"<b>{html.escape(t('dash.endgame.conq.commanders_lbl'))}:</b> {c.commanders}  ·  "
            f"<b>{html.escape(t('dash.endgame.conq.strength_lbl'))}:</b> {int(round(c.relative_strength * 100))}%<br>"
            f"<b>Pos:</b> ({c.block_x}, {c.block_y})  ·  <b>{html.escape(t('dash.endgame.conq.adjacent_lbl'))}:</b> {adj_txt}<br>"
            f"<span style='color:#8D99B3;font-size:10px;'>{html.escape(c.captured or '')}</span>"
        )

    def _render_conquerors_live(self) -> None:
        _clear_layout_safe(self.conq_score_lay)
        _clear_layout_safe(self.conq_stats_row)
        _clear_layout_safe(self.conq_hotspots_lay)

        snap = self._conquerors_snapshot
        if snap is None:
            self.castle_canvas.set_empty_text(
                t("dash.endgame.conq.loading") if self._conquerors_loading else t("dash.endgame.conq.empty")
            )
            self.conq_update_lbl.setText("")
            self.conq_insp_lbl.setText(t("dash.endgame.conq.inspector_hint"))
            self.conq_hotspots_lay.addStretch(1)
            return

        self.conq_league_pill.setText(snap.league)
        upd_txt = snap.last_update.replace("T", " ").replace("Z", " UTC") if snap.last_update else "—"
        if snap.error and not snap.castles:
            self.conq_update_lbl.setText(f"⚠ {snap.error}")
            self.castle_canvas.set_empty_text(f"⚠ {snap.error}")
            self.conq_insp_lbl.setText(t("dash.endgame.conq.inspector_hint"))
            self.conq_hotspots_lay.addStretch(1)
            return
        err_suffix = f" · ⚠ {snap.error}" if snap.error else ""
        self.conq_update_lbl.setText(t("dash.endgame.conq.last_update", ts=upd_txt) + err_suffix)

        total = max(1, len(snap.castles))
        for fac in FACTION_ORDER:
            cnt = snap.faction_counts.get(fac, 0)
            if cnt <= 0:
                continue
            seg = QLabel(f"{fac} {cnt}")
            seg.setMinimumWidth(0)
            seg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            seg.setStyleSheet(
                f"background:{FACTION_COLORS[fac]};color:#0A0D13;font-size:10px;font-weight:800;border-radius:3px;"
            )
            self.conq_score_lay.addWidget(seg, cnt)

            cmds = snap.faction_commanders.get(fac, 0)
            pill = _MastersPillLabel(
                f"{fac}: {cnt}/{total} · ♛ {cmds}",
                _pill_style(FACTION_COLORS[fac], "#F4F7FC", "#141925"),
            )
            self.conq_stats_row.addWidget(pill)

        for lbl_txt, bd_col, fg_col in (
            (f"⚔ {snap.under_attack_count}", "#FF6E5A", "#FFD5CE"),
            (f"☾ {snap.blood_moon_count}", "#D86BD0", "#FFD4FA"),
            (f"× {snap.destroyed_count}", "#8E4B4B", "#E5B0B0"),
        ):
            p = _MastersPillLabel(lbl_txt, _pill_style(bd_col, fg_col, "#18131A"))
            self.conq_stats_row.addWidget(p)
        self.conq_stats_row.addStretch(1)

        self._apply_conquerors_filters()
        if self._selected_castle_index is not None:
            self._on_castle_selected(self._selected_castle_index)
        else:
            self.conq_insp_lbl.setText(t("dash.endgame.conq.inspector_hint"))

        by_idx = snap.by_index()
        hotspots: list[CastleRecord] = [
            c for c in snap.castles if c.under_attack or c.blood_moon or c.destroyed
        ]
        if len(hotspots) < 8:
            front = [
                c
                for c in snap.castles
                if c not in hotspots and is_frontline_castle(c, by_idx)
            ]
            front.sort(key=lambda x: x.commanders, reverse=True)
            hotspots.extend(front[: 8 - len(hotspots)])

        for c in hotspots[:10]:
            badge = "⚔" if c.under_attack else ("☾" if c.blood_moon else ("×" if c.destroyed else "●"))
            fac_hex = FACTION_COLORS.get(c.faction, "#CBD5E8")
            btn = _MastersChipButton(
                f"{badge} #{c.index} {c.faction} · ♛{c.commanders} ({int(round(c.relative_strength * 100))}%)",
                min_hint_cap=36,
            )
            btn.setFixedHeight(24)
            btn.setStyleSheet(
                f"QPushButton {{ text-align:left; background:#141A26; border:1px solid #2A344B;"
                f" border-left:3px solid {fac_hex}; border-radius:4px; color:#DCE4F5; font-size:10px; padding:2px 6px; }}"
                f" QPushButton:hover {{ border-color:{fac_hex}; background:#1E2638; }}"
            )
            btn.clicked.connect(
                lambda _c=False, idx=c.index: (
                    self.castle_canvas.select_castle(idx, focus=True),
                    self._on_castle_selected(idx),
                )
            )
            self.conq_hotspots_lay.addWidget(btn)
        self.conq_hotspots_lay.addStretch(1)

    def _render_conquerors_guide(self) -> None:
        self._conq_guide_visual_widgets.clear()
        _clear_layout_safe(self.conq_guide_lay)
        cg = self._data.conquerors_guide

        self._build_mechanic_overview_and_steps(
            self.conq_guide_lay,
            mech_id="conquerors",
            title_txt=loc_text(cg.title) or t("dash.endgame.conq.guide_title"),
            accent="#F3CA63",
            fallback_summary=loc_text(cg.subtitle),
            on_open_loot=lambda: self.set_conquerors_inner_tab(2),
            on_open_bosses=lambda: self.set_conquerors_inner_tab(3),
            visual_store=self._conq_guide_visual_widgets,
        )

        if cg.factions:
            f_box = QBoxLayout(
                QBoxLayout.Direction.LeftToRight
                if self._effective_responsive_width() >= 860
                else QBoxLayout.Direction.TopToBottom
            )
            f_box.setSpacing(8)
            for cf in cg.factions:
                fc = _card_frame(
                    "SurfaceCard",
                    f"QFrame#SurfaceCard {{ background:#131824; border:1px solid #2B3449;"
                    f" border-top:3px solid {cf.accent}; border-radius:7px; }}",
                )
                fl = QVBoxLayout(fc)
                fl.setContentsMargins(10, 8, 10, 9)
                fl.setSpacing(4)
                fh = QHBoxLayout()
                fn = _MastersWrapLabel(cf.name)
                fn.setStyleSheet(f"color:{cf.accent};font-size:13px;font-weight:700;background:transparent;")
                fh.addWidget(fn, 1)
                sh = _MastersPillLabel(
                    loc_text(cf.stronghold),
                    _pill_style(cf.accent, "#FFF6DA", "#192030"),
                )
                fh.addWidget(sh)
                fl.addLayout(fh)
                sb = _MastersWrapLabel(loc_text(cf.style_badge))
                sb.setStyleSheet("color:#F3CA63;font-size:10px;font-weight:600;background:transparent;")
                fl.addWidget(sb)
                for txt in (loc_text(cf.scaling), loc_text(cf.signature_troops), loc_text(cf.counter_tip)):
                    if txt:
                        tl = _MastersWrapLabel(f"• {txt}")
                        tl.setStyleSheet("color:#CFD8EA;font-size:10px;background:transparent;")
                        fl.addWidget(tl)
                fl.addStretch(1)
                f_box.addWidget(fc, 1)
            self.conq_guide_lay.addLayout(f_box)

        tips = loc_list(cg.tips)
        if tips or cg.market_queries:
            tc = _card_frame("SurfaceCard")
            tl_lay = QVBoxLayout(tc)
            tl_lay.setContentsMargins(11, 8, 11, 9)
            tl_lay.setSpacing(4)
            th = _MastersWrapLabel(t("dash.endgame.conq.tips_title"))
            th.setStyleSheet("color:#5CE09A;font-size:11px;font-weight:700;background:transparent;")
            tl_lay.addWidget(th)
            for tip in tips:
                lb = _MastersWrapLabel(f"• {tip}")
                lb.setStyleSheet("color:#D2DBED;font-size:10px;background:transparent;")
                tl_lay.addWidget(lb)
            if cg.market_queries:
                mr = QHBoxLayout()
                mr.setSpacing(6)
                for mq in cg.market_queries:
                    mb = _MastersChipButton(
                        t("dash.endgame.btn_market_short", item=mq).replace("&", "&&"),
                        min_hint_cap=34,
                    )
                    mb.setObjectName("ChipButton")
                    mb.setFixedHeight(24)
                    mb.clicked.connect(lambda _c=False, q=mq: self.open_market_search_requested.emit(q))
                    mr.addWidget(mb)
                mr.addStretch(1)
                tl_lay.addLayout(mr)
            self.conq_guide_lay.addWidget(tc)

        self.conq_guide_lay.addStretch(1)

    # ------------------------------------------------------------------
    # Top Tab [8]: Atlas Ustaları (Per-Master Selector + Tree & Encounter Sub-Tabs)
    # ------------------------------------------------------------------

    def _current_master(self) -> AtlasMasterGuide | None:
        if not self._data.atlas_masters:
            return None
        return next(
            (m for m in self._data.atlas_masters if m.id == self._selected_master_id),
            self._data.atlas_masters[0],
        )

    def _toggle_master_rules_banner(self) -> None:
        self._master_rules_visible = not self._master_rules_visible
        if hasattr(self, "master_rules_banner"):
            self.master_rules_banner.setVisible(self._master_rules_visible)
        self._sync_master_scroll_geometry()

    def _select_master(self, master_id: str) -> None:
        master = next((m for m in self._data.atlas_masters if m.id == master_id), None)
        if master is None:
            if not self._data.atlas_masters:
                return
            master = self._data.atlas_masters[0]
        self._selected_master_id = master.id
        cur_alloc = list(self._master_allocations.get(master.id, []))
        valid_gids = {g.id for g in master.glyphs}
        first_alloc = next((gid for gid in cur_alloc if gid in valid_gids), "")
        if first_alloc:
            self._selected_glyph_id = first_alloc
        elif master.glyphs:
            self._selected_glyph_id = master.glyphs[0].id
        self._update_master_tab_labels()
        self._sync_master_tablet_and_info(master)
        self._render_master_encounter_subtab(master)
        self._sync_master_scroll_geometry()

    def _on_master_crest_clicked(self, master_id: str) -> None:
        self._select_master(master_id)
        save_master_allocations(
            self._master_allocations,
            active_master=self._selected_master_id,
            checklist_path=self._checklist_path,
        )

    def _select_glyph(self, glyph_id: str) -> None:
        self._selected_glyph_id = glyph_id
        cur_alloc = list(self._master_allocations.get(self._selected_master_id, []))
        self.master_tablet.update_allocation_visuals(
            cur_alloc,
            self._master_allocations,
            selected_glyph_id=self._selected_glyph_id,
        )
        self._sync_master_scroll_geometry()

    def _persist_and_refresh_master_allocations(self) -> None:
        save_master_allocations(
            self._master_allocations,
            active_master=self._selected_master_id,
            checklist_path=self._checklist_path,
        )
        cur_alloc = list(self._master_allocations.get(self._selected_master_id, []))
        self.master_tablet.update_allocation_visuals(
            cur_alloc,
            self._master_allocations,
            selected_glyph_id=self._selected_glyph_id,
        )
        for card in self._loadout_btn_refs:
            card.set_allocated_ids(cur_alloc)
        self._update_master_tab_labels()
        self._sync_master_scroll_geometry()

    def _on_master_glyph_clicked(self, glyph_id: str) -> None:
        master = self._current_master()
        valid_ids = {g.id for g in master.glyphs} if master is not None else set()
        if valid_ids and glyph_id not in valid_ids:
            return
        self._selected_glyph_id = glyph_id
        alloc = [
            gid
            for gid in self._master_allocations.get(self._selected_master_id, [])
            if not valid_ids or gid in valid_ids
        ]
        if glyph_id in alloc:
            self._master_allocations[self._selected_master_id] = [
                gid for gid in alloc if gid != glyph_id
            ]
            self._persist_and_refresh_master_allocations()
        elif len(alloc) < MAX_MASTER_POINTS:
            alloc.append(glyph_id)
            self._master_allocations[self._selected_master_id] = alloc
            self._persist_and_refresh_master_allocations()
        else:
            self.master_tablet.update_allocation_visuals(
                alloc,
                self._master_allocations,
                selected_glyph_id=self._selected_glyph_id,
            )
            self.master_tablet.flash_points_cap_warning()
            self._sync_master_scroll_geometry()

    def _on_master_glyph_right_clicked(self, glyph_id: str) -> None:
        master = self._current_master()
        valid_ids = {g.id for g in master.glyphs} if master is not None else set()
        if valid_ids and glyph_id not in valid_ids:
            return
        self._selected_glyph_id = glyph_id
        alloc = [
            gid
            for gid in self._master_allocations.get(self._selected_master_id, [])
            if not valid_ids or gid in valid_ids
        ]
        if glyph_id in alloc:
            self._master_allocations[self._selected_master_id] = [
                gid for gid in alloc if gid != glyph_id
            ]
            self._persist_and_refresh_master_allocations()
        else:
            self.master_tablet.update_allocation_visuals(
                alloc,
                self._master_allocations,
                selected_glyph_id=self._selected_glyph_id,
            )
            self._sync_master_scroll_geometry()

    def _reset_master_points(self) -> None:
        self._master_allocations[self._selected_master_id] = []
        self._persist_and_refresh_master_allocations()

    def apply_master_loadout(self, glyph_ids: tuple[str, ...] | list[str]) -> None:
        master = self._current_master()
        valid_ids = {g.id for g in master.glyphs} if master is not None else set()
        cleaned: list[str] = []
        for raw_gid in glyph_ids:
            gid = str(raw_gid or "").strip()
            if gid and (not valid_ids or gid in valid_ids) and gid not in cleaned:
                cleaned.append(gid)
            if len(cleaned) >= MAX_MASTER_POINTS:
                break
        self._master_allocations[self._selected_master_id] = cleaned
        if cleaned:
            self._selected_glyph_id = cleaned[0]
        self._persist_and_refresh_master_allocations()

    def _render_masters_page(self) -> None:
        self.master_rules_title_lbl.setText(t("dash.endgame.masters.banner_title"))
        self.master_rules_body_lbl.setText(t("dash.endgame.masters.banner_body"))
        self.master_rules_banner.setVisible(self._master_rules_visible)

        cur_master = self._current_master()
        if cur_master is not None:
            self._selected_master_id = cur_master.id
            valid_gids = {g.id for g in cur_master.glyphs}
            if self._selected_glyph_id not in valid_gids:
                cur_alloc = self._master_allocations.get(cur_master.id, [])
                first_alloc = next((gid for gid in cur_alloc if gid in valid_gids), "")
                if first_alloc:
                    self._selected_glyph_id = first_alloc
                elif cur_master.glyphs:
                    self._selected_glyph_id = cur_master.glyphs[0].id
            self._update_master_tab_labels()
            self._sync_master_tablet_and_info(cur_master)
            self._render_master_encounter_subtab(cur_master)
        self._sync_master_scroll_geometry()

    def _sync_master_tablet_and_info(self, master: AtlasMasterGuide) -> None:
        self.master_tablet.set_masters_catalog(
            self._data.atlas_masters,
            recommended_master=self._rec.recommended_master,
            master_reason=loc_text(self._rec.master_reason),
        )
        cur_alloc = list(self._master_allocations.get(master.id, []))
        self.master_tablet.set_master_state(
            master,
            allocated_ids=cur_alloc,
            all_allocations=self._master_allocations,
            selected_glyph_id=self._selected_glyph_id,
            recommended_master=self._rec.recommended_master,
            search_query=self._search_query,
        )
        self._selected_glyph_id = self.master_tablet.selected_glyph_id
        self._master_btn_refs = dict(self.master_tablet.crest_buttons)
        self._glyph_btn_refs = dict(self.master_tablet.glyph_buttons)
        self._render_master_info_panel(master, cur_alloc)

    def _render_master_info_panel(self, master: AtlasMasterGuide, cur_alloc: list[str]) -> None:
        _clear_layout_safe(self.master_info_lay)
        self._loadout_btn_refs.clear()

        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(0, 0, 0, 0)
        hdr_row.setSpacing(6)
        m_title = _MastersWrapLabel(loc_text(master.name))
        m_title.setStyleSheet(
            f"color:{master.accent};font-size:13px;font-weight:800;background:transparent;"
        )
        hdr_row.addWidget(m_title, 1)

        prio_txt = loc_text(master.priority_badge)
        if prio_txt:
            prio_pill = _MastersPillLabel(
                prio_txt,
                _pill_style(master.accent, "#F2F6FC", "#161B28"),
            )
            hdr_row.addWidget(prio_pill, 0, Qt.AlignmentFlag.AlignTop)
        self.master_info_lay.addLayout(hdr_row)

        if master.id == self._rec.recommended_master:
            rec_card = _card_frame(
                "MasterRecCallout",
                "QFrame#MasterRecCallout { background:#211B10; border:1px solid #9E7B32;"
                " border-left:3px solid #F3CA63; border-radius:5px; }",
            )
            rec_lay = QVBoxLayout(rec_card)
            rec_lay.setContentsMargins(8, 5, 8, 6)
            rec_lay.setSpacing(3)
            rec_badge = _MastersPillLabel(
                t("dash.endgame.masters.rec_master_badge"),
                _pill_style("#D6A848", "#FFF1B8", "#2E2410"),
            )
            rec_lay.addWidget(rec_badge, 0, Qt.AlignmentFlag.AlignLeft)
            reason_txt = loc_text(self._rec.master_reason)
            if reason_txt:
                reason_lbl = _MastersWrapLabel(reason_txt)
                reason_lbl.setStyleSheet(
                    "color:#F6E7C1;font-size:10px;font-weight:600;background:transparent;"
                )
                rec_lay.addWidget(reason_lbl)
            self.master_info_lay.addWidget(rec_card)

        role_lbl = _MastersWrapLabel(loc_text(master.role))
        role_lbl.setStyleSheet("color:#E6ECF8;font-size:11px;font-weight:600;background:transparent;")
        self.master_info_lay.addWidget(role_lbl)

        enc_jump = _MastersChipButton(
            f"{t('dash.endgame.masters.tab_encounter')} →".replace("&", "&&"),
            min_hint_cap=36,
        )
        enc_jump.setObjectName("GoldOutlineBtn")
        enc_jump.setFixedHeight(24)
        enc_jump.clicked.connect(lambda: self.set_master_inner_tab(1))
        self.master_info_lay.addWidget(enc_jump, 0, Qt.AlignmentFlag.AlignLeft)

        lo_hdr = _MastersWrapLabel(t("dash.endgame.masters.loadouts_title"))
        lo_hdr.setStyleSheet("color:#5CE09A;font-size:11px;font-weight:700;background:transparent;")
        self.master_info_lay.addWidget(lo_hdr)
        for lo in master.loadouts:
            card = _MasterLoadoutCard(master, lo, allocated_ids=cur_alloc)
            card.loadout_selected.connect(self.apply_master_loadout)
            self.master_info_lay.addWidget(card)
            self._loadout_btn_refs.append(card)

        self.master_info_lay.addStretch(1)

    def _render_master_encounter_subtab(self, master: AtlasMasterGuide) -> None:
        self._master_dossier_panel = None
        _clear_layout_safe(self.master_enc_lay)
        self._master_reward_market_btns.clear()

        theme = MASTER_VISUAL_THEMES.get(master.id, MASTER_VISUAL_THEMES["doryani"])
        pedia_m = self._pedia.masters.get(master.id)

        # 1. Master Portrait/Crest Hero Card (64x64 crest socket + Name + Role + Priority Badge)
        hero = _card_frame(
            "GoldCard",
            f"QFrame#GoldCard {{ background:#151823; border:1px solid {master.accent}; border-radius:8px; }}",
        )
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(12)

        crest_pm = get_master_tab_pixmap(master.id, 54, active=True)
        hl.addWidget(
            _make_item_socket_frame(
                "",
                box_size=64,
                icon_size=54,
                border_hex=master.accent,
                bg_hex=theme.badge_bg,
                custom_pixmap=crest_pm,
            ),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

        h_col = QVBoxLayout()
        h_col.setSpacing(4)
        top_r = QHBoxLayout()
        top_r.setSpacing(7)
        nm_lbl = _MastersWrapLabel(loc_text(master.name))
        nm_lbl.setStyleSheet(f"color:{master.accent};font-size:15px;font-weight:800;background:transparent;")
        top_r.addWidget(nm_lbl, 1)

        prio_txt = loc_text(master.priority_badge)
        if prio_txt:
            top_r.addWidget(
                _MastersPillLabel(prio_txt, _pill_style(master.accent, "#FFF5DC", theme.badge_bg)),
                0,
                Qt.AlignmentFlag.AlignTop,
            )
        if master.id == self._rec.recommended_master:
            top_r.addWidget(
                _MastersPillLabel(
                    t("dash.endgame.masters.rec_master_badge"),
                    _pill_style("#D6A848", "#FFF1B8", "#2E2410"),
                ),
                0,
                Qt.AlignmentFlag.AlignTop,
            )
        h_col.addLayout(top_r)

        role_lbl = _MastersWrapLabel(loc_text(master.role))
        role_lbl.setStyleSheet("color:#DCE5F5;font-size:11px;font-weight:600;background:transparent;")
        h_col.addWidget(role_lbl)

        btn_r = QHBoxLayout()
        tree_jump = _MastersChipButton(
            f"⌖ {t('dash.endgame.masters.tab_tree_fmt', name=self._master_short_label(master.id))} →".replace("&", "&&"),
            min_hint_cap=36,
        )
        tree_jump.setObjectName("GoldButton")
        tree_jump.setFixedHeight(24)
        tree_jump.clicked.connect(lambda: self.set_master_inner_tab(0))
        btn_r.addWidget(tree_jump)
        btn_r.addStretch(1)
        h_col.addLayout(btn_r)
        hl.addLayout(h_col, 1)
        self.master_enc_lay.addWidget(hero)

        # 1B. Master Lore + Interactive Atlas Location Map + 2x2 Player Benefits Grid
        if pedia_m is not None and (
            getattr(pedia_m, "lore_story", None)
            or getattr(pedia_m, "atlas_location_nodes", ())
            or getattr(pedia_m, "player_benefits", ())
        ):
            dossier = MasterDossierVisualPanel(
                pedia_m,
                master_id=master.id,
                accent=master.accent,
                crest_pixmap=crest_pm,
            )
            dossier.apply_responsive_width(self._effective_responsive_width())
            self.master_enc_lay.addWidget(dossier)
            self._master_dossier_panel = dossier

        # 2. 2x2 Visual Encounter Info Grid
        enc_wrap = QWidget()
        enc_wrap.setMinimumWidth(0)
        enc_grid = QGridLayout(enc_wrap)
        enc_grid.setContentsMargins(0, 0, 0, 0)
        enc_grid.setSpacing(8)

        first_meet = loc_text(pedia_m.first_meeting) if pedia_m is not None else ""
        where_found = loc_text(pedia_m.where_found) if pedia_m is not None else ""
        map_act = loc_text(pedia_m.map_activation) if pedia_m is not None else t("dash.endgame.masters.banner_body")
        excl_mech = loc_text(pedia_m.exclusive_mechanic) if pedia_m is not None else ""
        shop_txt = loc_text(master.shop_note)
        mech_full = f"{excl_mech}\n\n★ {shop_txt}" if (excl_mech and shop_txt) else (excl_mech or shop_txt)

        enc_cards = (
            (t("dash.endgame.masters.sec_first_meet"), first_meet or loc_text(master.role), master.accent),
            (t("dash.endgame.masters.sec_where"), where_found or "Precursor Fortress · Endgame Atlas", "#5EC4E8"),
            (t("dash.endgame.masters.sec_activation"), map_act, "#F3CA63"),
            (t("dash.endgame.masters.sec_mechanic"), mech_full, "#5CE09A"),
        )
        cols = 2 if self._effective_responsive_width() >= 820 else 1
        for idx, (stitle, sbody, bd_hex) in enumerate(enc_cards):
            ec = _card_frame(
                "SurfaceCard",
                f"QFrame#SurfaceCard {{ background:#121723; border:1px solid #2A344B;"
                f" border-left:3px solid {bd_hex}; border-radius:6px; }}",
            )
            el = QVBoxLayout(ec)
            el.setContentsMargins(10, 8, 10, 9)
            el.setSpacing(4)
            et = _MastersWrapLabel(stitle)
            et.setStyleSheet(f"color:{bd_hex};font-size:11px;font-weight:800;background:transparent;")
            eb = _MastersWrapLabel(sbody)
            eb.setStyleSheet("color:#DCE5F5;font-size:11px;background:transparent;")
            el.addWidget(et)
            el.addWidget(eb)
            el.addStretch(1)
            enc_grid.addWidget(ec, idx // cols, idx % cols)
        for c in range(cols):
            enc_grid.setColumnStretch(c, 1)
        self.master_enc_lay.addWidget(enc_wrap)

        # 3. 4 Skill Points Quest Progression Milestones
        if master.unlock_steps:
            q_hdr = _MastersWrapLabel(t("dash.endgame.masters.sec_quests"))
            q_hdr.setStyleSheet(
                f"color:{master.accent};font-size:12px;font-weight:800;padding-left:2px;background:transparent;"
            )
            self.master_enc_lay.addWidget(q_hdr)

            q_wrap = QWidget()
            q_wrap.setMinimumWidth(0)
            q_grid = QGridLayout(q_wrap)
            q_grid.setContentsMargins(0, 0, 0, 0)
            q_grid.setSpacing(8)
            q_cols = 4 if self._effective_responsive_width() >= 1040 else (2 if self._effective_responsive_width() >= 680 else 1)
            for idx, st in enumerate(master.unlock_steps):
                qc = _card_frame(
                    "SurfaceCard",
                    f"QFrame#SurfaceCard {{ background:#131824; border:1px solid #2B3449;"
                    f" border-top:2px solid {master.accent}; border-radius:6px; }}",
                )
                ql = QVBoxLayout(qc)
                ql.setContentsMargins(9, 7, 9, 8)
                ql.setSpacing(4)
                pt_pill = _MastersPillLabel(
                    f"P{st.pt}",
                    _pill_style(master.accent, "#FFF6DA", theme.badge_bg),
                )
                ql.addWidget(pt_pill, 0, Qt.AlignmentFlag.AlignLeft)
                qt_lbl = _MastersWrapLabel(loc_text(st.text))
                qt_lbl.setStyleSheet("color:#DCE5F5;font-size:10px;background:transparent;")
                ql.addWidget(qt_lbl)
                ql.addStretch(1)
                q_grid.addWidget(qc, idx // q_cols, idx % q_cols)
            for c in range(q_cols):
                q_grid.setColumnStretch(c, 1)
            self.master_enc_lay.addWidget(q_wrap)

        # 4. Signature Rewards, Shop & Loot Cards
        rewards = getattr(pedia_m, "rewards", ()) if pedia_m is not None else ()
        if rewards:
            r_hdr = _MastersWrapLabel(t("dash.endgame.masters.sec_rewards"))
            r_hdr.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:800;padding-left:2px;background:transparent;")
            self.master_enc_lay.addWidget(r_hdr)

            r_wrap = QWidget()
            r_wrap.setMinimumWidth(0)
            r_grid = QGridLayout(r_wrap)
            r_grid.setContentsMargins(0, 0, 0, 0)
            r_grid.setSpacing(8)
            r_cols = 2 if self._effective_responsive_width() >= 820 else 1
            for idx, rw in enumerate(rewards):
                rc = _card_frame(
                    "SurfaceCard",
                    f"QFrame#SurfaceCard {{ background:#121723; border:1px solid #2A344B;"
                    f" border-left:3px solid {master.accent}; border-radius:7px; }}",
                )
                rl = QHBoxLayout(rc)
                rl.setContentsMargins(10, 8, 10, 8)
                rl.setSpacing(10)
                rl.addWidget(
                    _make_item_socket_frame(
                        rw.icon_id,
                        box_size=64,
                        icon_size=56,
                        border_hex=master.accent,
                        bg_hex="#0B0F19",
                    ),
                    0,
                    Qt.AlignmentFlag.AlignTop,
                )
                rc_col = QVBoxLayout()
                rc_col.setSpacing(3)
                rt_row = QHBoxLayout()
                rt_row.setSpacing(6)
                rn_lbl = _MastersWrapLabel(loc_text(rw.name))
                rn_lbl.setStyleSheet("color:#FFF0C2;font-size:12px;font-weight:800;background:transparent;")
                rt_row.addWidget(rn_lbl, 1)
                rb_txt = loc_text(rw.badge)
                if rb_txt:
                    rt_row.addWidget(
                        _MastersPillLabel(rb_txt, _pill_style(master.accent, "#FFF5DC", theme.badge_bg)),
                        0,
                        Qt.AlignmentFlag.AlignTop,
                    )
                rc_col.addLayout(rt_row)

                rd_lbl = _MastersWrapLabel(loc_text(rw.desc))
                rd_lbl.setStyleSheet("color:#CFD8EA;font-size:11px;background:transparent;")
                rc_col.addWidget(rd_lbl)
                rc_col.addStretch(1)

                if rw.market_query:
                    ar = QHBoxLayout()
                    ar.addStretch(1)
                    mb = _MastersChipButton(
                        t("dash.endgame.pedia.search_market_btn").replace("&", "&&"),
                        min_hint_cap=36,
                    )
                    mb.setObjectName("GoldOutlineBtn")
                    mb.setFixedHeight(24)
                    mb.setToolTip(rw.market_query)
                    mb.clicked.connect(
                        lambda _c=False, q=rw.market_query: self.open_market_search_requested.emit(q)
                    )
                    ar.addWidget(mb)
                    rc_col.addLayout(ar)
                    self._master_reward_market_btns[rw.id] = mb

                rl.addLayout(rc_col, 1)
                r_grid.addWidget(rc, idx // r_cols, idx % r_cols)
            for c in range(r_cols):
                r_grid.setColumnStretch(c, 1)
            self.master_enc_lay.addWidget(r_wrap)

        self.master_enc_lay.addStretch(1)

    def _sync_master_scroll_geometry(self) -> None:
        if not hasattr(self, "master_tree_inner") or not hasattr(self, "master_tree_scroll"):
            return
        if self.master_tablet.layout() is not None:
            self.master_tablet.layout().invalidate()
        self.master_tablet.updateGeometry()
        self._master_panel_box.invalidate()
        self.master_outer_card.updateGeometry()
        self.master_tree_lay.invalidate()
        self.master_tree_inner.updateGeometry()

        vp = self.master_tree_scroll.viewport()
        vp_w = vp.width()
        vp_h = vp.height()
        min_w = self.master_tree_lay.totalMinimumSize().width()
        target_w = max(min_w, vp_w) if vp_w > 160 else max(min_w, self.master_tree_inner.width(), 300)
        if self.master_tree_lay.hasHeightForWidth() and target_w > 0:
            req_h = self.master_tree_lay.totalHeightForWidth(target_w)
        else:
            req_h = self.master_tree_lay.totalMinimumSize().height()
        req_h = max(req_h, self.master_tree_lay.totalSizeHint().height(), vp_h)
        if target_w > 0 and req_h > 0:
            self.master_tree_inner.resize(target_w, req_h)
            vp_w2 = vp.width()
            if 160 < vp_w2 < target_w:
                target_w2 = max(min_w, vp_w2)
                if self.master_tree_lay.hasHeightForWidth():
                    req_h2 = max(
                        self.master_tree_lay.totalHeightForWidth(target_w2),
                        self.master_tree_lay.totalMinimumSize().height(),
                        vp.height(),
                    )
                else:
                    req_h2 = req_h
                self.master_tree_inner.resize(target_w2, req_h2)
        self.master_tree_lay.activate()

    # ------------------------------------------------------------------
    # Top Tab [9]: Rehber · Kontrol (Waystones & Bosses | NPCs | Checklist)
    # ------------------------------------------------------------------

    def _render_guide_ref_page(self) -> None:
        self._render_rules_subtab()
        self._render_npcs_section()
        self._render_checklist_subtab()

    def _render_rules_subtab(self) -> None:
        _clear_layout_safe(self.rules_lay)

        top_split = QBoxLayout(
            QBoxLayout.Direction.LeftToRight
            if self._effective_responsive_width() >= 900
            else QBoxLayout.Direction.TopToBottom
        )
        top_split.setSpacing(8)

        # Left: Waystone Table + Fail-on-Death Warning Banner
        left_col = QVBoxLayout()
        left_col.setSpacing(8)

        ws_card = _card_frame("SurfaceCard")
        wl = QVBoxLayout(ws_card)
        wl.setContentsMargins(11, 9, 11, 9)
        wl.setSpacing(5)
        wt = _MastersWrapLabel(t("dash.endgame.chk.ws_title"))
        wt.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        wl.addWidget(wt)
        wgrid = QGridLayout()
        wgrid.setSpacing(4)
        for col_i, hkey in enumerate(("mods", "base_rev", "dor_rev", "tab_slots")):
            hl = _MastersWrapLabel(t(f"dash.endgame.chk.ws.{hkey}"))
            hl.setStyleSheet("color:#9EB0CF;font-size:10px;font-weight:700;background:transparent;")
            wgrid.addWidget(hl, 0, col_i)
        for row_i, r in enumerate(self._data.waystone_table, start=1):
            c0 = _MastersWrapLabel(r.mods)
            c1 = _MastersWrapLabel(r.base_revives)
            c2 = _MastersWrapLabel(r.doryani_revives)
            c3 = _MastersWrapLabel(r.tablet_slots)
            c0.setStyleSheet("color:#DCE4F5;font-size:10px;background:transparent;")
            c1.setStyleSheet(
                f"color:{'#F46E6E' if '0' in r.base_revives else '#CBD5E8'};font-size:10px;"
                "font-weight:700;background:transparent;"
            )
            c2.setStyleSheet("color:#5CE09A;font-size:10px;font-weight:700;background:transparent;")
            c3.setStyleSheet("color:#F8D476;font-size:10px;font-weight:600;background:transparent;")
            wgrid.addWidget(c0, row_i, 0)
            wgrid.addWidget(c1, row_i, 1)
            wgrid.addWidget(c2, row_i, 2)
            wgrid.addWidget(c3, row_i, 3)
        wl.addLayout(wgrid)
        left_col.addWidget(ws_card)

        fod = _card_frame("WarningBanner")
        fl = QVBoxLayout(fod)
        fl.setContentsMargins(11, 8, 11, 8)
        fl.setSpacing(3)
        ft = _MastersWrapLabel(f"☠ {t('dash.endgame.chk.fod_title')}")
        ft.setStyleSheet("color:#F48B8B;font-size:11px;font-weight:700;background:transparent;")
        fb = _MastersWrapLabel("  ·  ".join(self._data.fail_on_death_maps))
        fb.setStyleSheet("color:#F8D4D4;font-size:10px;background:transparent;")
        fl.addWidget(ft)
        fl.addWidget(fb)
        left_col.addWidget(fod)
        left_col.addStretch(1)
        top_split.addLayout(left_col, 1)

        # Right: 9 Pinnacle Bosses Table
        pb_card = _card_frame("SurfaceCard")
        pbl = QVBoxLayout(pb_card)
        pbl.setContentsMargins(11, 8, 11, 9)
        pbl.setSpacing(4)
        pbh = QHBoxLayout()
        pbt = _MastersWrapLabel(t("dash.endgame.chk.pinnacle_title"))
        pbt.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        pbh.addWidget(pbt, 1)
        pbb = _MastersChipButton(t("dash.endgame.btn_boss_guide"), min_hint_cap=34)
        pbb.setObjectName("GoldOutlineBtn")
        pbb.setFixedHeight(23)
        pbb.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", ""))
        pbh.addWidget(pbb)
        pbl.addLayout(pbh)
        for boss in self._data.pinnacle_bosses:
            bl = _MastersWrapLabel(
                f"• <b style='color:#F8D476;'>{html.escape(boss.name)}</b> ({html.escape(boss.hub)}) — "
                f"{html.escape(boss.key)} <span style='color:#5CE09A;'>[{html.escape(boss.pts)}]</span>"
            )
            bl.setStyleSheet("color:#C7D2E8;font-size:10px;background:transparent;")
            pbl.addWidget(bl)
        pbl.addStretch(1)
        top_split.addWidget(pb_card, 1)
        self.rules_lay.addLayout(top_split)

        # Quick Rules Grid
        shown_rules = [
            q
            for q in self._data.quick_rules
            if self._matches_query(loc_text(q.title), " ".join(loc_list(q.bullets)))
        ]
        if shown_rules:
            qr_wrap = QWidget()
            qr_wrap.setMinimumWidth(0)
            qr_grid = QGridLayout(qr_wrap)
            qr_grid.setContentsMargins(0, 0, 0, 0)
            qr_grid.setSpacing(8)
            cols = 2 if self._effective_responsive_width() >= 820 else 1
            for idx, q in enumerate(shown_rules):
                qc = _card_frame("SurfaceCard")
                ql = QVBoxLayout(qc)
                ql.setContentsMargins(11, 8, 11, 8)
                ql.setSpacing(3)
                qt = _MastersWrapLabel(loc_text(q.title))
                qt.setStyleSheet("color:#8FB8FF;font-size:11px;font-weight:700;background:transparent;")
                ql.addWidget(qt)
                for b in loc_list(q.bullets):
                    bl = _MastersWrapLabel(f"• {b}")
                    bl.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
                    ql.addWidget(bl)
                ql.addStretch(1)
                qr_grid.addWidget(qc, idx // cols, idx % cols)
            for c in range(cols):
                qr_grid.setColumnStretch(c, 1)
            self.rules_lay.addWidget(qr_wrap)

        self.rules_lay.addStretch(1)

    def _set_npc_category(self, category: str) -> None:
        self._npc_category = category
        self._render_npcs_section()

    def _render_npcs_section(self) -> None:
        self.npc_section_title_lbl.setText(t("dash.endgame.npcs.section_title"))
        for cat_key, cb in self._npc_chip_refs.items():
            cb.setText(t(f"dash.endgame.npcs.cat.{cat_key}").replace("&", "&&"))
            cb.setChecked(self._npc_category == cat_key)

        self._npc_card_widgets.clear()
        _clear_layout_safe(self.npc_grid_lay)

        shown_npcs = [
            n
            for n in self._data.endgame_npcs
            if (self._npc_category == "all" or n.category == self._npc_category)
            and self._matches_query(
                n.name,
                loc_text(n.role),
                loc_text(n.location),
                " ".join(loc_list(n.bullets)),
            )
        ]
        for npc in shown_npcs:
            nc = _card_frame("SurfaceCard")
            nc.setMinimumWidth(0)
            nl = QVBoxLayout(nc)
            nl.setContentsMargins(10, 8, 10, 8)
            nl.setSpacing(4)
            nhr = QHBoxLayout()
            nhr.setContentsMargins(0, 0, 0, 0)
            nhr.setSpacing(6)
            nn = _MastersWrapLabel(npc.name)
            nn.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
            nhr.addWidget(nn, 1)
            loc_p = _MastersPillLabel(
                loc_text(npc.location),
                _pill_style("#39445E", "#B8C4DC", "#141925"),
            )
            nhr.addWidget(loc_p, 0, Qt.AlignmentFlag.AlignTop)
            nl.addLayout(nhr)

            nr = _MastersWrapLabel(loc_text(npc.role))
            nr.setStyleSheet("color:#8FB8FF;font-size:10px;font-weight:600;background:transparent;")
            nl.addWidget(nr)
            for b in loc_list(npc.bullets):
                bl = _MastersWrapLabel(f"• {b}")
                bl.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
                nl.addWidget(bl)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(5)
            if npc.jump == "exchange":
                jb = _MastersChipButton(t("dash.endgame.btn_open_exchange").replace("&", "&&"), min_hint_cap=32)
                jb.setObjectName("ChipButton")
                jb.setFixedHeight(23)
                jb.clicked.connect(self.open_exchange_subtab_requested.emit)
                btn_row.addWidget(jb)
            elif npc.jump == "shop":
                jb = _MastersChipButton(t("dash.endgame.btn_open_shop").replace("&", "&&"), min_hint_cap=32)
                jb.setObjectName("ChipButton")
                jb.setFixedHeight(23)
                jb.clicked.connect(self.open_shop_tab_requested.emit)
                btn_row.addWidget(jb)
            elif npc.id == "farrow":
                jb = _MastersChipButton(t("dash.endgame.btn_open_craft").replace("&", "&&"), min_hint_cap=32)
                jb.setObjectName("ChipButton")
                jb.setFixedHeight(23)
                jb.clicked.connect(self.open_craft_tab_requested.emit)
                btn_row.addWidget(jb)
            elif npc.id in _NPC_TO_TOP_TAB:
                top_idx = _NPC_TO_TOP_TAB[npc.id]
                top_tid = TOP_TAB_ORDER[top_idx]
                jb = _MastersChipButton(f"{t(f'dash.endgame.top.{top_tid}')} →".replace("&", "&&"), min_hint_cap=32)
                jb.setObjectName("ChipButton")
                jb.setFixedHeight(23)
                jb.clicked.connect(lambda _c=False, ti=top_idx: self.set_sub_tab(ti))
                btn_row.addWidget(jb)
                if npc.id == "lurking_creature":
                    cb_btn = _MastersChipButton(t("dash.endgame.btn_open_craft").replace("&", "&&"), min_hint_cap=32)
                    cb_btn.setObjectName("GoldOutlineBtn")
                    cb_btn.setFixedHeight(23)
                    cb_btn.clicked.connect(self.open_craft_tab_requested.emit)
                    btn_row.addWidget(cb_btn)
            btn_row.addStretch(1)
            nl.addLayout(btn_row)

            nl.addStretch(1)
            self._npc_card_widgets.append(nc)

        target_cols = 2 if self._effective_responsive_width() >= 760 else 1
        self._reflow_npc_grid(cols=target_cols, force=True)
        self.npc_grid_wrap.setVisible(bool(self._npc_card_widgets))

    def _reflow_npc_grid(self, *, cols: int, force: bool = False) -> None:
        cols = 2 if cols >= 2 else 1
        if not force and self._npc_grid_cols == cols:
            return
        self._npc_grid_cols = cols
        while self.npc_grid_lay.count():
            self.npc_grid_lay.takeAt(0)
        self.npc_grid_lay.setColumnStretch(0, 0)
        self.npc_grid_lay.setColumnStretch(1, 0)
        for idx, card in enumerate(self._npc_card_widgets):
            self.npc_grid_lay.addWidget(card, idx // cols, idx % cols)
        for c in range(cols):
            self.npc_grid_lay.setColumnStretch(c, 1)
        self.npc_grid_lay.invalidate()
        self.npc_grid_wrap.updateGeometry()

    def _on_checklist_toggled(self, item_id: str, checked: bool) -> None:
        if checked:
            self._checked_ids.add(item_id)
        else:
            self._checked_ids.discard(item_id)
        save_endgame_checklist(self._checked_ids, self._checklist_path)
        self._update_checklist_progress()

    def _reset_checklist(self) -> None:
        self._checked_ids.clear()
        save_endgame_checklist(self._checked_ids, self._checklist_path)
        for cb in self._checkbox_refs.values():
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        self._update_checklist_progress()

    def _update_checklist_progress(self) -> None:
        total = len(self._data.checklist_items)
        done = sum(1 for item in self._data.checklist_items if item.id in self._checked_ids)
        if hasattr(self, "_chk_progress_pill"):
            self._chk_progress_pill.setText(f"{done} / {total}")
        if hasattr(self, "_chk_progress_bar"):
            self._chk_progress_bar.setMaximum(max(1, total))
            self._chk_progress_bar.setValue(done)

    def _render_checklist_subtab(self) -> None:
        _clear_layout_safe(self.chk_lay)
        self._checkbox_refs.clear()

        read_card = _card_frame("GoldCard")
        rl = QVBoxLayout(read_card)
        rl.setContentsMargins(11, 9, 11, 9)
        rl.setSpacing(4)
        rh = QHBoxLayout()
        rt = _MastersWrapLabel(t("dash.endgame.chk.readiness_title"))
        rt.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        rh.addWidget(rt, 1)
        rb_btn = _MastersChipButton(t("dash.endgame.btn_build"), min_hint_cap=32)
        rb_btn.setObjectName("ChipButton")
        rb_btn.setFixedHeight(23)
        rb_btn.clicked.connect(self.open_build_tab_requested.emit)
        rh.addWidget(rb_btn)
        rl.addLayout(rh)

        if self._rec.readiness_checks:
            for chk in self._rec.readiness_checks:
                status = chk["status"]
                if status == "ok":
                    sym, col = "✔", "#5CE09A"
                elif status == "fail":
                    sym, col = "✖", "#F46E6E"
                else:
                    sym, col = "⚠", "#F3CA63"
                cl = _MastersWrapLabel(
                    f"<span style='color:{col};font-weight:700;'>{sym}</span> {html.escape(loc_text(chk['label']))}"
                )
                cl.setStyleSheet("color:#DDE6F7;font-size:11px;background:transparent;")
                rl.addWidget(cl)
        else:
            empty_r = _MastersWrapLabel(t("dash.endgame.chk.no_profile"))
            empty_r.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
            rl.addWidget(empty_r)
        self.chk_lay.addWidget(read_card)

        chk_card = _card_frame("SurfaceCard")
        c_lay = QVBoxLayout(chk_card)
        c_lay.setContentsMargins(11, 9, 11, 9)
        c_lay.setSpacing(6)
        ch = QHBoxLayout()
        ct = _MastersWrapLabel(t("dash.endgame.chk.list_title"))
        ct.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        ch.addWidget(ct, 1)
        self._chk_progress_pill = _MastersPillLabel(
            "0 / 0",
            _pill_style("#C89B3C", "#F8D476", "#231E12"),
        )
        self._chk_progress_pill.setObjectName("GoldPill")
        ch.addWidget(self._chk_progress_pill)
        self.chk_reset_btn = _MastersChipButton(t("dash.endgame.chk.reset_btn"), min_hint_cap=34)
        self.chk_reset_btn.setObjectName("ChipButton")
        self.chk_reset_btn.setFixedHeight(23)
        self.chk_reset_btn.clicked.connect(self._reset_checklist)
        ch.addWidget(self.chk_reset_btn)
        c_lay.addLayout(ch)

        self._chk_progress_bar = QProgressBar()
        self._chk_progress_bar.setMinimumWidth(0)
        self._chk_progress_bar.setFixedHeight(8)
        self._chk_progress_bar.setTextVisible(False)
        self._chk_progress_bar.setStyleSheet(
            "QProgressBar { background:#11151E; border:1px solid #2A344B; border-radius:4px; }"
            "QProgressBar::chunk { background:#C89B3C; border-radius:3px; }"
        )
        c_lay.addWidget(self._chk_progress_bar)

        grouped: dict[str, list[Any]] = {}
        for item in self._data.checklist_items:
            if not self._matches_query(loc_text(item.text), item.group):
                continue
            grouped.setdefault(item.group, []).append(item)

        grp_grid = QGridLayout()
        grp_grid.setContentsMargins(0, 0, 0, 0)
        grp_grid.setSpacing(8)
        g_cols = 2 if self._effective_responsive_width() >= 900 else 1
        active_groups = [
            gk
            for gk in ("basics", "fortress_atlas", "masters", "leagues_conquerors")
            if grouped.get(gk)
        ]
        for g_idx, g_key in enumerate(active_groups):
            items = grouped[g_key]
            g_box = _card_frame(
                "SurfaceCard",
                "QFrame#SurfaceCard { background:#111622; border:1px solid #263047; border-radius:6px; }",
            )
            gl_lay = QVBoxLayout(g_box)
            gl_lay.setContentsMargins(9, 7, 9, 8)
            gl_lay.setSpacing(4)
            gl = _MastersWrapLabel(t(f"dash.endgame.chk.grp.{g_key}"))
            gl.setStyleSheet("color:#8FB8FF;font-size:11px;font-weight:700;background:transparent;")
            gl_lay.addWidget(gl)
            for item in items:
                row_w = QWidget()
                row_w.setMinimumWidth(0)
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 1, 0, 1)
                row_l.setSpacing(6)
                cb = QCheckBox()
                cb.setChecked(item.id in self._checked_ids)
                cb.setStyleSheet("background:transparent;")
                cb.setFixedWidth(20)
                cb.toggled.connect(lambda checked, iid=item.id: self._on_checklist_toggled(iid, checked))
                txt_lbl = _MastersWrapLabel(loc_text(item.text))
                txt_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
                txt_lbl.setStyleSheet("color:#DCE4F5;font-size:11px;background:transparent;")
                txt_lbl.mousePressEvent = (
                    lambda _ev, box=cb: box.setChecked(not box.isChecked())
                )  # type: ignore[method-assign]
                row_l.addWidget(cb, 0, Qt.AlignmentFlag.AlignTop)
                row_l.addWidget(txt_lbl, 1)
                gl_lay.addWidget(row_w)
                self._checkbox_refs[item.id] = cb
            gl_lay.addStretch(1)
            grp_grid.addWidget(g_box, g_idx // g_cols, g_idx % g_cols)
        for c in range(g_cols):
            grp_grid.setColumnStretch(c, 1)
        c_lay.addLayout(grp_grid)

        self._update_checklist_progress()
        self.chk_lay.addWidget(chk_card)
        self.chk_lay.addStretch(1)

    # ------------------------------------------------------------------
    # Responsive Mode Bar & Viewport Reflow
    # ------------------------------------------------------------------

    def _relayout_mode_bar(self, width: int) -> None:
        all_btns = [*self.sub_btns, self.boss_guide_btn]
        natural_1row_w = sum(btn.sizeHint().width() for btn in all_btns) + 4 * max(0, len(all_btns) - 1) + 26

        if width >= 1340 and natural_1row_w <= width:
            target_mode = "1row"
        elif width >= 860:
            target_mode = "2row"
        else:
            target_mode = "3row"

        if getattr(self, "_mode_layout_mode", "") == target_mode:
            return
        self._mode_layout_mode = target_mode

        while self._mode_grid.count():
            self._mode_grid.takeAt(0)
        for c in range(13):
            self._mode_grid.setColumnStretch(c, 0)

        if target_mode == "1row":
            for i, btn in enumerate(self.sub_btns):
                self._mode_grid.addWidget(btn, 0, i)
            self._mode_grid.setColumnStretch(len(self.sub_btns), 1)
            self._mode_grid.addWidget(self.boss_guide_btn, 0, len(self.sub_btns) + 1)
        elif target_mode == "2row":
            # 2 clean rows: 6 + 5 (boss_guide_btn spans cols 4..5 for generous verbose-locale room)
            for i in range(6):
                self._mode_grid.addWidget(self.sub_btns[i], 0, i)
            for j in range(4):
                self._mode_grid.addWidget(self.sub_btns[6 + j], 1, j)
            self._mode_grid.addWidget(self.boss_guide_btn, 1, 4, 1, 2)
            for c in range(6):
                self._mode_grid.setColumnStretch(c, 1)
        else:
            # 3 clean rows: 4 + 4 + 3 (boss_guide_btn spans cols 2..3)
            for i in range(4):
                self._mode_grid.addWidget(self.sub_btns[i], 0, i)
            for j in range(4):
                self._mode_grid.addWidget(self.sub_btns[4 + j], 1, j)
            self._mode_grid.addWidget(self.sub_btns[8], 2, 0)
            self._mode_grid.addWidget(self.sub_btns[9], 2, 1)
            self._mode_grid.addWidget(self.boss_guide_btn, 2, 2, 1, 2)
            for c in range(4):
                self._mode_grid.setColumnStretch(c, 1)

    def _effective_responsive_width(self) -> int:
        if self.isVisible() and self.width() > 0:
            return self.width()
        return self._last_responsive_width

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        prev_w = self._last_responsive_width
        prev_two_col = self._is_two_col_wide
        prev_step_cols = self._is_step_wide
        prev_preset_cols = 3 if prev_w >= 960 else (2 if prev_w >= 640 else 1)
        new_preset_cols = 3 if width >= 960 else (2 if width >= 640 else 1)
        self._last_responsive_width = int(width)
        self._is_two_col_wide = width >= 860
        self._is_step_wide = 4 if width >= 1020 else (2 if width >= 720 else 1)

        if hasattr(self, "_endgame_hdr_box"):
            hdr_dir = QBoxLayout.Direction.TopToBottom if width < 860 else QBoxLayout.Direction.LeftToRight
            if self._endgame_hdr_box.direction() != hdr_dir:
                self._endgame_hdr_box.setDirection(hdr_dir)
        if hasattr(self, "goal_combo"):
            target_mcl = 17 if width >= 960 else 9
            if self.goal_combo.minimumContentsLength() != target_mcl:
                self.goal_combo.setMinimumContentsLength(target_mcl)

        if hasattr(self, "_mode_grid"):
            self._relayout_mode_bar(width)

        sp_orient = Qt.Orientation.Vertical if width < 860 else Qt.Orientation.Horizontal
        orient_changed = False
        if hasattr(self, "atlas_splitter") and self.atlas_splitter.orientation() != sp_orient:
            orient_changed = True
            if sp_orient == Qt.Orientation.Vertical:
                sz = self.atlas_splitter.sizes()
                tot = sum(sz)
                if len(sz) == 2 and tot >= 600:
                    self._saved_horiz_ratio = max(0.24, min(0.55, sz[0] / tot))
                self.atlas_splitter.setOrientation(Qt.Orientation.Vertical)
                if hasattr(self, "atlas_left_tree_card"):
                    self.atlas_left_tree_card.setMaximumHeight(298)
                if hasattr(self, "atlas_canvas"):
                    self.atlas_canvas.setMinimumHeight(235)
                if hasattr(self, "atlas_right_scroll"):
                    self.atlas_right_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            else:
                if hasattr(self, "atlas_left_tree_card"):
                    self.atlas_left_tree_card.setMaximumHeight(16777215)
                if hasattr(self, "atlas_canvas"):
                    self.atlas_canvas.setMinimumHeight(280 if self.atlas_canvas.overview_mode else 250)
                if hasattr(self, "atlas_right_scroll"):
                    self.atlas_right_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
                    self.atlas_right_scroll.setMinimumHeight(120)
                self.atlas_splitter.setOrientation(Qt.Orientation.Horizontal)
                avail_w = max(840, int(width) - 20)
                left_w = max(230, int(round(avail_w * self._saved_horiz_ratio)))
                right_w = max(360, avail_w - left_w)
                self.atlas_splitter.setSizes([left_w, right_w])

        for box_name, threshold in (
            ("_conq_hdr_box", 860),
            ("_conq_flt_box", 980),
            ("_conq_flt_chips_box", 880),
            ("_conq_map_box", 860),
            ("_master_panel_box", 930),
            ("_npc_hdr_box", 760),
        ):
            box = getattr(self, box_name, None)
            if box is not None:
                b_dir = QBoxLayout.Direction.LeftToRight if width >= threshold else QBoxLayout.Direction.TopToBottom
                if box.direction() != b_dir:
                    box.setDirection(b_dir)
        if hasattr(self, "_conq_flt_sep"):
            self._conq_flt_sep.setVisible(width >= 880)

        if hasattr(self, "master_tablet"):
            self.master_tablet.set_compact_portrait_mode(width < 690)

        if hasattr(self, "npc_grid_lay"):
            self._reflow_npc_grid(cols=(2 if width >= 760 else 1))

        if prev_preset_cols != new_preset_cols:
            sel_tree = self._current_atlas_tree_guide()
            if sel_tree is not None:
                self._render_preset_bar(sel_tree.id, sel_tree.accent)

        if (prev_w >= 720) != (width >= 720) and hasattr(self, "atlas_canvas"):
            cur_sel = self.atlas_canvas.selected_node
            if cur_sel is not None:
                self._on_atlas_node_selected(cur_sel[0], cur_sel[1])

        # Re-flow dynamic 2-col/1-col grids cleanly when crossing responsive breakpoints
        # (defer off-screen tabs until visited so live resize stays snappy)
        if prev_two_col != self._is_two_col_wide or prev_step_cols != self._is_step_wide:
            self._responsive_dirty.update(
                ("atlas_guide", "atlas_loot", "conq_guide", "conq_loot", "master_enc", "rules", "checklist")
            )
            self._flush_active_responsive_dirty()

        for vw in (
            *self._atlas_guide_visual_widgets,
            *self._conq_guide_visual_widgets,
            self._atlas_boss_showcase,
            self._conq_boss_showcase,
            self._master_dossier_panel,
        ):
            if vw is not None and hasattr(vw, "apply_responsive_width"):
                vw.apply_responsive_width(width)

        self._sync_atlas_scroll_geometry()
        if orient_changed:
            if hasattr(self, "atlas_detail_scroll"):
                self.atlas_detail_scroll.verticalScrollBar().setValue(0)
            if hasattr(self, "atlas_right_scroll"):
                self.atlas_right_scroll.verticalScrollBar().setValue(0)
            if hasattr(self, "atlas_canvas") and not self.atlas_canvas._user_adjusted_view:
                self.atlas_canvas.fit_current()
        self._sync_master_scroll_geometry()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.width() > 0:
            self.apply_responsive_width(self.width())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.apply_responsive_width(self.width())

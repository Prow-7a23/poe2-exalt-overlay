"""PoE 2 1.0 Oyun Sonu (Endgame) Rehberi — Görsel 7 Atlas Ağacı, Abyss, Vaal Temple, Conquerors (Canlı), Ustalar ve Kontrol Listesi."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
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
from ...i18n import t
from ..atlas_tree_canvas import AtlasTreeCanvas, clear_atlas_art_cache, make_atlas_tree_icon
from ..castle_map_canvas import CastleWarMapCanvas
from ..master_stone_tablet import (
    MasterStoneTabletWidget,
    _MasterLoadoutCard,
    clear_glyph_pixmap_cache,
    glyph_display_name,
)

MISOXSHIRU_ABYSS_VIDEO_URL = "https://youtu.be/Euogs6ywvmw"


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


def _make_scroll_area(content: QWidget, *, min_w: int = 0, min_h: int = 120) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setMinimumHeight(min_h)
    if min_w > 0:
        area.setMinimumWidth(min_w)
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
    if extra_qss:
        qss = extra_qss if "{" in extra_qss else f"QFrame#{object_name} {{ {extra_qss} }}"
        frame.setStyleSheet(qss)
    return frame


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
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def minimumSizeHint(self) -> QSize:
        sh = super().minimumSizeHint()
        return QSize(min(self._min_hint_cap, sh.width()), sh.height())


class EndgameTabWidget(QWidget):
    """Dashboard 'Oyun Sonu (Endgame)' sekmesi — 6 alt sekme + Görsel Atlas + Canlı Conquerors Haritası."""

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
        self._checklist_path = checklist_path
        self._data: EndgameGuideData = load_endgame_guide()
        self._tree_guides: dict[str, AtlasTreeDetailedGuide] = load_atlas_tree_guides()
        self._atlas_map: AtlasTreeMap = load_atlas_tree_map()
        self._profile: BuildProfile | None = None
        self._goal: str = "build_auto"
        self._search_query: str = ""
        self._selected_tree_id: str = "core"
        self._selected_preset_by_tree: dict[str, str | None] = {}
        self._manual_preset_trees: set[str] = set()
        self._custom_allocated_by_tree: dict[str, frozenset[int]] = {}
        self._user_choice_overrides: dict[tuple[str, int], int] = {}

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
        self._last_responsive_width: int = 1210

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
        self._master_btn_refs: dict[str, QPushButton] = {}
        self._glyph_btn_refs: dict[str, QPushButton] = {}
        self._loadout_btn_refs: list[_MasterLoadoutCard] = []
        self._npc_chip_refs: dict[str, QPushButton] = {}
        self._checkbox_refs: dict[str, QCheckBox] = {}
        self._conq_fac_chips: dict[str, QPushButton] = {}
        self._conq_status_chips: dict[str, QPushButton] = {}

        from ..theme import ensure_fusion_style

        ensure_fusion_style()
        self._build_ui()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # --- Satır 1: Kompakt Header + Build DNA + Hedef + Arama ---
        header_card = _card_frame("GoldCard")
        hdr_lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, header_card)
        hdr_lay.setContentsMargins(10, 7, 10, 7)
        hdr_lay.setSpacing(6)
        self._endgame_hdr_box = hdr_lay

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_lbl = QLabel()
        self.title_lbl.setStyleSheet("color:#F3CA63;font-size:14px;font-weight:700;background:transparent;")
        self.title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.subtitle_lbl = QLabel()
        self.subtitle_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        self.subtitle_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.subtitle_lbl)
        hdr_lay.addLayout(title_col, 1)

        hdr_ctrl_row = QHBoxLayout()
        hdr_ctrl_row.setContentsMargins(0, 0, 0, 0)
        hdr_ctrl_row.setSpacing(6)

        self.dna_pill = QLabel()
        self.dna_pill.setObjectName("BadgePill")
        self.dna_pill.setStyleSheet(_pill_style("#3E4C6C", "#DDE6F7", "#141A26"))
        hdr_ctrl_row.addWidget(self.dna_pill)

        self.jump_build_btn = QPushButton()
        self.jump_build_btn.setObjectName("ChipButton")
        self.jump_build_btn.setFixedHeight(26)
        self.jump_build_btn.clicked.connect(self.open_build_tab_requested.emit)
        hdr_ctrl_row.addWidget(self.jump_build_btn)

        self.goal_combo = QComboBox()
        self.goal_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.goal_combo.setMinimumContentsLength(10)
        self.goal_combo.setMinimumWidth(110)
        self.goal_combo.setFixedHeight(26)
        self.goal_combo.currentIndexChanged.connect(self._on_goal_changed)
        hdr_ctrl_row.addWidget(self.goal_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(100)
        self.search_edit.setMaximumWidth(190)
        self.search_edit.setFixedHeight(26)
        self.search_edit.textChanged.connect(self._on_search_changed)
        hdr_ctrl_row.addWidget(self.search_edit, 1)
        hdr_lay.addLayout(hdr_ctrl_row)

        root.addWidget(header_card)

        # --- Satır 2: 6 Alt Sekme Anahtarı + Boss Rehberi Butonu (dar pencerede 2 satıra kırılır) ---
        mode_frame = _card_frame("ModeSwitchFrame")
        self._mode_grid = QGridLayout(mode_frame)
        self._mode_grid.setContentsMargins(6, 4, 6, 4)
        self._mode_grid.setHorizontalSpacing(5)
        self._mode_grid.setVerticalSpacing(4)

        self.sub_group = QButtonGroup(self)
        self.sub_group.setExclusive(True)
        self.sub_btns: list[QPushButton] = []
        for idx in range(6):
            btn = QPushButton()
            btn.setObjectName("ModeTabBtn")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setFixedHeight(27)
            btn.setIconSize(QSize(16, 16))
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            self.sub_group.addButton(btn, idx)
            self.sub_btns.append(btn)
        # Abyss & Temple alt sekme butonlarına resmi sembol ikonları
        self.sub_btns[0].setIcon(make_atlas_tree_icon("core", 16, active=True))
        self.sub_btns[1].setIcon(make_atlas_tree_icon("abyss", 16, active=True))
        self.sub_btns[2].setIcon(make_atlas_tree_icon("temple", 16, active=True))

        self.boss_guide_btn = QPushButton()
        self.boss_guide_btn.setObjectName("GoldOutlineBtn")
        self.boss_guide_btn.setFixedHeight(26)
        self.boss_guide_btn.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", ""))
        self._mode_layout_cols = 0
        self._relayout_mode_bar(wide=True)

        root.addWidget(mode_frame)

        # --- Ana İçerik Yığını (6 Alt Sekme) ---
        self.sub_stack = QStackedWidget()
        self.sub_group.idClicked.connect(self._on_sub_tab_clicked)

        self._build_atlas_page()
        self._build_abyss_page()
        self._build_temple_page()
        self._build_conquerors_page()
        self._build_npcs_page()
        self._build_checklist_page()

        root.addWidget(self.sub_stack, 1)

    def _on_sub_tab_clicked(self, index: int) -> None:
        self.sub_stack.setCurrentIndex(index)
        if index == 3 and self._conquerors_snapshot is None and not self._conquerors_auto_requested:
            self._conquerors_auto_requested = True
            self.conquerors_refresh_requested.emit(False)
        elif index == 4:
            self.apply_responsive_width(self._effective_responsive_width())

    # --- Sayfa Yapıları ---

    def _build_atlas_page(self) -> None:
        self.atlas_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.atlas_splitter.setChildrenCollapsible(False)

        self.atlas_rail_inner = QWidget()
        self.atlas_rail_lay = QVBoxLayout(self.atlas_rail_inner)
        self.atlas_rail_lay.setContentsMargins(4, 4, 6, 4)
        self.atlas_rail_lay.setSpacing(6)
        self.atlas_rail_scroll = _make_scroll_area(self.atlas_rail_inner, min_w=230, min_h=120)

        # Sağ bölme: kalıcı hero + kalıcı görsel tuval + aşama kartları
        self.atlas_detail_inner = QWidget()
        self.atlas_detail_lay = QVBoxLayout(self.atlas_detail_inner)
        self.atlas_detail_lay.setContentsMargins(6, 4, 4, 8)
        self.atlas_detail_lay.setSpacing(8)

        self.atlas_hero_lay = QVBoxLayout()
        self.atlas_hero_lay.setContentsMargins(0, 0, 0, 0)
        self.atlas_detail_lay.addLayout(self.atlas_hero_lay)

        # Kalıcı Görsel Atlas Tuval Kartı (pan/zoom/QPainterPath önbelleği asla silinmez!)
        canvas_card = _card_frame("SurfaceCard")
        c_lay = QVBoxLayout(canvas_card)
        c_lay.setContentsMargins(8, 7, 8, 7)
        c_lay.setSpacing(5)

        tb = QHBoxLayout()
        tb.setSpacing(6)
        self.atlas_view_single_btn = QPushButton()
        self.atlas_view_single_btn.setObjectName("ChipButton")
        self.atlas_view_single_btn.setCheckable(True)
        self.atlas_view_single_btn.setChecked(True)
        self.atlas_view_single_btn.setFixedHeight(24)
        self.atlas_view_single_btn.clicked.connect(lambda: self._set_atlas_overview(False))

        self.atlas_view_all_btn = QPushButton()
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

        self.atlas_zoom_out_btn = QPushButton("−")
        self.atlas_zoom_out_btn.setObjectName("ChipButton")
        self.atlas_zoom_out_btn.setFixedSize(26, 24)
        self.atlas_zoom_out_btn.setStyleSheet("padding:0px;font-size:14px;font-weight:700;")
        self.atlas_zoom_out_btn.clicked.connect(lambda: self.atlas_canvas.zoom_by(1.0 / 1.25))
        self.atlas_zoom_in_btn = QPushButton("+")
        self.atlas_zoom_in_btn.setObjectName("ChipButton")
        self.atlas_zoom_in_btn.setFixedSize(26, 24)
        self.atlas_zoom_in_btn.setStyleSheet("padding:0px;font-size:14px;font-weight:700;")
        self.atlas_zoom_in_btn.clicked.connect(lambda: self.atlas_canvas.zoom_by(1.25))
        self.atlas_fit_btn = QPushButton()
        self.atlas_fit_btn.setObjectName("ChipButton")
        self.atlas_fit_btn.setFixedHeight(24)
        self.atlas_fit_btn.clicked.connect(lambda: self.atlas_canvas.fit_current())
        tb.addWidget(self.atlas_zoom_out_btn)
        tb.addWidget(self.atlas_zoom_in_btn)
        tb.addWidget(self.atlas_fit_btn)

        self.atlas_legend_lbl = QLabel()
        self.atlas_legend_lbl.setMinimumWidth(0)
        self.atlas_legend_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.atlas_legend_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.atlas_legend_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        tb.addWidget(self.atlas_legend_lbl, 1)
        c_lay.addLayout(tb)

        # 1-Tık Meta Preset Rota Seçici Çubuğu
        self.atlas_preset_wrap = _card_frame(
            "AtlasPresetBar",
            "QFrame#AtlasPresetBar { background:#111725; border:1px solid #2A354E; border-radius:6px; }",
        )
        self.atlas_preset_lay = QVBoxLayout(self.atlas_preset_wrap)
        self.atlas_preset_lay.setContentsMargins(8, 5, 8, 5)
        self.atlas_preset_lay.setSpacing(4)
        c_lay.addWidget(self.atlas_preset_wrap)

        self.atlas_canvas = AtlasTreeCanvas(self._atlas_map)
        self.atlas_canvas.setMinimumHeight(310)
        self.atlas_canvas.node_selected.connect(self._on_atlas_node_selected)
        self.atlas_canvas.node_toggle_requested.connect(self.toggle_atlas_node_allocation)
        self.atlas_canvas.tree_clicked_in_overview.connect(self._on_atlas_overview_tree_clicked)
        c_lay.addWidget(self.atlas_canvas)

        # Zengin Düğüm Karar Rehberi & Oyun İçi (1 / 2 / 3) Çoktan Seçmeli İnceleyici Paneli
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
        self.atlas_node_badge = QLabel()
        self.atlas_node_badge.setStyleSheet(_pill_style("#3E4C6C", "#DDE6F7", "#141A26"))
        i_hdr.addWidget(self.atlas_node_badge, 0, Qt.AlignmentFlag.AlignTop)

        self.atlas_node_tier_pill = QLabel()
        self.atlas_node_tier_pill.hide()
        i_hdr.addWidget(self.atlas_node_tier_pill, 0, Qt.AlignmentFlag.AlignTop)

        self.atlas_node_preset_pill = QLabel()
        self.atlas_node_preset_pill.hide()
        i_hdr.addWidget(self.atlas_node_preset_pill, 0, Qt.AlignmentFlag.AlignTop)

        self.atlas_node_info_lbl = QLabel()
        self.atlas_node_info_lbl.setWordWrap(True)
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
        self.atlas_node_guide_lbl = QLabel()
        self.atlas_node_guide_lbl.setWordWrap(True)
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
        self.atlas_choice_note_lbl = QLabel()
        self.atlas_choice_note_lbl.setWordWrap(True)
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

        c_lay.addWidget(self.atlas_inspector_card)

        self.atlas_detail_lay.addWidget(canvas_card)

        self.atlas_stages_lay = QVBoxLayout()
        self.atlas_stages_lay.setContentsMargins(0, 0, 0, 0)
        self.atlas_stages_lay.setSpacing(7)
        self.atlas_detail_lay.addLayout(self.atlas_stages_lay)
        self.atlas_detail_lay.addStretch(1)

        self.atlas_detail_scroll = _make_scroll_area(self.atlas_detail_inner, min_w=340, min_h=120)
        self.atlas_splitter.addWidget(self.atlas_rail_scroll)
        self.atlas_splitter.addWidget(self.atlas_detail_scroll)
        self.atlas_splitter.setSizes([265, 895])
        self.sub_stack.addWidget(self.atlas_splitter)

    def _build_abyss_page(self) -> None:
        self.abyss_inner = QWidget()
        self.abyss_lay = QVBoxLayout(self.abyss_inner)
        self.abyss_lay.setContentsMargins(4, 4, 4, 8)
        self.abyss_lay.setSpacing(8)
        self.abyss_scroll = _make_scroll_area(self.abyss_inner, min_h=120)
        self.sub_stack.addWidget(self.abyss_scroll)

    def _build_temple_page(self) -> None:
        self.temple_inner = QWidget()
        self.temple_lay = QVBoxLayout(self.temple_inner)
        self.temple_lay.setContentsMargins(4, 4, 4, 8)
        self.temple_lay.setSpacing(8)
        self.temple_scroll = _make_scroll_area(self.temple_inner, min_h=120)
        self.sub_stack.addWidget(self.temple_scroll)

    def _build_conquerors_page(self) -> None:
        self.conq_inner = QWidget()
        self.conq_lay = QVBoxLayout(self.conq_inner)
        self.conq_lay.setContentsMargins(4, 4, 4, 8)
        self.conq_lay.setSpacing(8)

        # Kalıcı Canlı Kale Savaşı Bölümü
        live_card = _card_frame("GoldCard")
        lc_lay = QVBoxLayout(live_card)
        lc_lay.setContentsMargins(11, 9, 11, 9)
        lc_lay.setSpacing(6)

        lh = QHBoxLayout()
        lh.setSpacing(6)
        self.conq_live_title_lbl = QLabel()
        self.conq_live_title_lbl.setStyleSheet("color:#F3CA63;font-size:13px;font-weight:700;background:transparent;")
        lh.addWidget(self.conq_live_title_lbl)
        self.conq_league_pill = QLabel("Conquerors of Wraeclast")
        self.conq_league_pill.setStyleSheet(_pill_style("#9C7221", "#F8D476", "#211B11"))
        lh.addWidget(self.conq_league_pill)
        self.conq_update_lbl = QLabel()
        self.conq_update_lbl.setStyleSheet("color:#9DA7BE;font-size:10px;background:transparent;")
        lh.addWidget(self.conq_update_lbl)
        lh.addStretch(1)

        self.conq_refresh_btn = QPushButton()
        self.conq_refresh_btn.setObjectName("GoldButton")
        self.conq_refresh_btn.setFixedHeight(25)
        self.conq_refresh_btn.clicked.connect(lambda: self.conquerors_refresh_requested.emit(True))
        lh.addWidget(self.conq_refresh_btn)

        self.conq_poe2db_btn = QPushButton("PoE2DB ↗")
        self.conq_poe2db_btn.setObjectName("ChipButton")
        self.conq_poe2db_btn.setFixedHeight(25)
        self.conq_poe2db_btn.clicked.connect(lambda: self.open_url_requested.emit(CONQUERORS_POE2DB_URL))
        lh.addWidget(self.conq_poe2db_btn)

        self.conq_api_btn = QPushButton("API #13210 ↗")
        self.conq_api_btn.setObjectName("ChipButton")
        self.conq_api_btn.setFixedHeight(25)
        self.conq_api_btn.clicked.connect(lambda: self.open_url_requested.emit(CONQUERORS_NEWS_API_URL))
        lh.addWidget(self.conq_api_btn)
        lc_lay.addLayout(lh)

        # Fraksiyon skor barı (dinamik güncellenir)
        self.conq_score_bar = QFrame()
        self.conq_score_bar.setFixedHeight(20)
        self.conq_score_bar.setStyleSheet("background:#111520;border:1px solid #2A344B;border-radius:5px;")
        self.conq_score_lay = QHBoxLayout(self.conq_score_bar)
        self.conq_score_lay.setContentsMargins(0, 0, 0, 0)
        self.conq_score_lay.setSpacing(1)
        lc_lay.addWidget(self.conq_score_bar)

        self.conq_stats_row = QHBoxLayout()
        self.conq_stats_row.setSpacing(6)
        lc_lay.addLayout(self.conq_stats_row)

        # Filtre satırı
        flt_row = QHBoxLayout()
        flt_row.setSpacing(5)
        for fk in ("all", "Maraketh", "Ezomyte", "Karui"):
            fb = QPushButton("All" if fk == "all" else fk)
            fb.setObjectName("ChipButton")
            fb.setCheckable(True)
            fb.setChecked(fk == "all")
            fb.setFixedHeight(23)
            if fk in FACTION_COLORS:
                fb.setStyleSheet(
                    f"QPushButton {{ border:1px solid {FACTION_COLORS[fk]}; color:{FACTION_COLORS[fk]};"
                    " background:#141822; border-radius:4px; padding:2px 8px; font-size:10px; font-weight:700; }"
                    f" QPushButton:checked {{ background:{FACTION_COLORS[fk]}; color:#0B0E14; }}"
                )
            fb.clicked.connect(lambda _c=False, f=fk: self._set_conq_faction(f))
            flt_row.addWidget(fb)
            self._conq_fac_chips[fk] = fb

        sep = QLabel("·")
        sep.setStyleSheet("color:#4B556D;background:transparent;")
        flt_row.addWidget(sep)

        for sk in ("all", "under_attack", "blood_moon", "frontline", "destroyed"):
            sb = QPushButton()
            sb.setObjectName("ChipButton")
            sb.setCheckable(True)
            sb.setChecked(sk == "all")
            sb.setFixedHeight(23)
            sb.clicked.connect(lambda _c=False, s=sk: self._set_conq_status(s))
            flt_row.addWidget(sb)
            self._conq_status_chips[sk] = sb

        flt_row.addStretch(1)
        self.conq_search_edit = QLineEdit()
        self.conq_search_edit.setClearButtonEnabled(True)
        self.conq_search_edit.setFixedWidth(155)
        self.conq_search_edit.setFixedHeight(23)
        self.conq_search_edit.textChanged.connect(self._on_conq_search_changed)
        flt_row.addWidget(self.conq_search_edit)

        self.conq_fit_btn = QPushButton()
        self.conq_fit_btn.setObjectName("ChipButton")
        self.conq_fit_btn.setFixedHeight(23)
        self.conq_fit_btn.clicked.connect(lambda: self.castle_canvas.fit_all())
        flt_row.addWidget(self.conq_fit_btn)
        lc_lay.addLayout(flt_row)

        # Harita + Sağ İnceleyici / Sıcak Noktalar
        map_row = QHBoxLayout()
        map_row.setSpacing(8)
        self.castle_canvas = CastleWarMapCanvas()
        self.castle_canvas.setMinimumHeight(305)
        self.castle_canvas.castle_selected.connect(self._on_castle_selected)
        map_row.addWidget(self.castle_canvas, 3)

        side_panel = _card_frame(
            "SurfaceCard",
            "QFrame#SurfaceCard { background:#101520; border:1px solid #2A344B; border-radius:6px; }",
        )
        side_panel.setMinimumWidth(250)
        sp_lay = QVBoxLayout(side_panel)
        sp_lay.setContentsMargins(9, 8, 9, 8)
        sp_lay.setSpacing(6)

        self.conq_insp_lbl = QLabel()
        self.conq_insp_lbl.setWordWrap(True)
        self.conq_insp_lbl.setStyleSheet("color:#DCE4F5;font-size:11px;background:transparent;")
        sp_lay.addWidget(self.conq_insp_lbl)

        self.conq_hotspots_hdr = QLabel()
        self.conq_hotspots_hdr.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
        sp_lay.addWidget(self.conq_hotspots_hdr)

        hot_inner = QWidget()
        self.conq_hotspots_lay = QVBoxLayout(hot_inner)
        self.conq_hotspots_lay.setContentsMargins(0, 0, 0, 0)
        self.conq_hotspots_lay.setSpacing(4)
        sp_lay.addWidget(_make_scroll_area(hot_inner, min_h=120), 1)
        map_row.addWidget(side_panel, 2)
        lc_lay.addLayout(map_row)

        self.conq_lay.addWidget(live_card)

        # Çevrimdışı Conquerors Rehber Bölümü (dinamik yenilenir)
        self.conq_guide_lay = QVBoxLayout()
        self.conq_guide_lay.setContentsMargins(0, 0, 0, 0)
        self.conq_guide_lay.setSpacing(8)
        self.conq_lay.addLayout(self.conq_guide_lay)
        self.conq_lay.addStretch(1)

        self.conq_scroll = _make_scroll_area(self.conq_inner, min_h=120)
        self.sub_stack.addWidget(self.conq_scroll)

    def _build_npcs_page(self) -> None:
        self.npcs_inner = QWidget()
        self.npcs_inner.setMinimumWidth(0)
        self.npcs_lay = QVBoxLayout(self.npcs_inner)
        self.npcs_lay.setContentsMargins(4, 4, 4, 8)
        self.npcs_lay.setSpacing(8)

        # 1. Toggleable / compact PoE 2 1.0 Master Rules Banner (visible by default; `(i)` button toggles it)
        self.master_rules_banner = _card_frame("GoldCard")
        self.master_rules_banner.setMinimumWidth(0)
        rb = QVBoxLayout(self.master_rules_banner)
        rb.setContentsMargins(12, 7, 12, 7)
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
        self.npcs_lay.addWidget(self.master_rules_banner)

        # 2. Persistent Carved Stone Tablet (Left) + Dynamic Master Strategy & Loadout Cards (Right)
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

        self.npcs_lay.addWidget(self.master_outer_card)

        # 3. Bottom Endgame NPCs Section (responsive header + reflowable 2-col / 1-col grid)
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
            cb = _MastersChipButton()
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

        self.npc_grid_wrap = QWidget()
        self.npc_grid_wrap.setMinimumWidth(0)
        self.npc_grid_lay = QGridLayout(self.npc_grid_wrap)
        self.npc_grid_lay.setContentsMargins(0, 0, 0, 0)
        self.npc_grid_lay.setSpacing(8)
        self.npcs_lay.addWidget(self.npc_grid_wrap)

        self.npcs_lay.addStretch(1)
        self.npcs_scroll = _make_scroll_area(self.npcs_inner, min_h=120)
        self.sub_stack.addWidget(self.npcs_scroll)

    def _build_checklist_page(self) -> None:
        self.checklist_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.checklist_splitter.setChildrenCollapsible(False)

        self.chk_left_inner = QWidget()
        self.chk_left_lay = QVBoxLayout(self.chk_left_inner)
        self.chk_left_lay.setContentsMargins(4, 4, 6, 8)
        self.chk_left_lay.setSpacing(8)
        self.chk_left_scroll = _make_scroll_area(self.chk_left_inner, min_w=280, min_h=120)

        self.chk_right_inner = QWidget()
        self.chk_right_lay = QVBoxLayout(self.chk_right_inner)
        self.chk_right_lay.setContentsMargins(6, 4, 4, 8)
        self.chk_right_lay.setSpacing(8)
        self.chk_right_scroll = _make_scroll_area(self.chk_right_inner, min_w=300, min_h=120)

        self.checklist_splitter.addWidget(self.chk_left_scroll)
        self.checklist_splitter.addWidget(self.chk_right_scroll)
        self.checklist_splitter.setSizes([520, 640])
        self.sub_stack.addWidget(self.checklist_splitter)

    # --- Public API ---

    def set_build_profile(self, profile: BuildProfile | None) -> None:
        self._profile = profile
        self._recompute_recommendations()
        self._refresh_header_pills()
        self._render_all()

    def set_sub_tab(self, index: int) -> None:
        if 0 <= index < len(self.sub_btns):
            self.sub_btns[index].setChecked(True)
            self.sub_stack.setCurrentIndex(index)
            if index == 3 and self._conquerors_snapshot is None and not self._conquerors_auto_requested:
                self._conquerors_auto_requested = True
                self.conquerors_refresh_requested.emit(False)
            elif index == 4:
                self.apply_responsive_width(self._effective_responsive_width())

    def focus_atlas_node(self, tree_id: str, node_name: str) -> None:
        """Verilen Atlas ağacına geçip adı eşleşen gerçek düğümü görsel tuvalde odaklar."""
        self.set_sub_tab(0)
        self._selected_tree_id = tree_id
        self._set_atlas_overview(False)
        self._render_atlas_page()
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
        clear_atlas_art_cache()
        clear_glyph_pixmap_cache()
        self._atlas_map = load_atlas_tree_map()
        self.atlas_canvas.set_tree_map(self._atlas_map)
        self._data = load_endgame_guide()
        self._tree_guides = load_atlas_tree_guides()

        self.sub_btns[0].setIcon(make_atlas_tree_icon("core", 16, active=True))
        self.sub_btns[1].setIcon(make_atlas_tree_icon("abyss", 16, active=True))
        self.sub_btns[2].setIcon(make_atlas_tree_icon("temple", 16, active=True))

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

    # --- Internal Slots ---

    def _on_goal_changed(self, _index: int) -> None:
        val = self.goal_combo.currentData()
        if isinstance(val, str) and val in ENDGAME_GOALS:
            self._goal = val
            self._recompute_recommendations()
            self._render_all()

    def _on_search_changed(self, text: str) -> None:
        self._search_query = (text or "").strip().lower()
        self._update_subtab_labels()
        self._render_all()

    def _recompute_recommendations(self) -> None:
        self._rec = recommend_endgame_for_build(self._profile, self._goal)
        # Kullanıcı manuel preset kilitlemediyse her ağacı aktif hedef/Build DNA meta rotasına eşitle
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

    def _count_matches(self) -> tuple[int, int, int, int, int, int]:
        if not self._search_query:
            return (-1, -1, -1, -1, -1, -1)
        c_atlas = sum(
            1
            for tr in self._data.atlas_trees
            if self._matches_query(
                tr.id,
                tr.start_label,
                loc_text(tr.name),
                loc_text(tr.summary),
                loc_text(tr.hub),
                loc_text(tr.boss),
                " ".join(n.name + " " + loc_text(n.desc) for st in tr.stages for n in st.nodes),
                " ".join(loc_list(tr.traps)),
                self._tree_guide_search_blob(tr.id),
            )
            or (
                tr.id in self._atlas_map.trees
                and bool(search_atlas_nodes(self._atlas_map.trees[tr.id], self._search_query))
            )
        )
        c_abyss = sum(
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
        tg = self._data.temple_guide
        c_temple = int(
            self._matches_query(
                loc_text(tg.title),
                " ".join(loc_list(tg.bullets)),
                " ".join(r.name + " " + loc_text(r.desc) for r in tg.rooms),
                " ".join(loc_text(s.title) + " " + loc_text(s.desc) for s in tg.unlock_steps),
                " ".join(tg.key_notables),
            )
        )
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
        ):
            c_conq = 1
        c_npcs = sum(
            1
            for m in self._data.atlas_masters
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
            )
        ) + sum(
            1
            for n in self._data.endgame_npcs
            if self._matches_query(
                n.name,
                loc_text(n.role),
                loc_text(n.location),
                " ".join(loc_list(n.bullets)),
            )
        )
        c_chk = sum(
            1 for c in self._data.checklist_items if self._matches_query(loc_text(c.text))
        ) + sum(
            1
            for q in self._data.quick_rules
            if self._matches_query(loc_text(q.title), " ".join(loc_list(q.bullets)))
        )
        return (c_atlas, c_abyss, c_temple, c_conq, c_npcs, c_chk)

    def _update_subtab_labels(self) -> None:
        base_keys = (
            "dash.endgame.sub.atlas",
            "dash.endgame.sub.abyss",
            "dash.endgame.sub.temple",
            "dash.endgame.sub.conquerors",
            "dash.endgame.sub.npcs",
            "dash.endgame.sub.checklist",
        )
        counts = self._count_matches()
        for idx, key in enumerate(base_keys):
            lbl = t(key)
            if counts[idx] >= 0:
                lbl = f"{lbl} ({counts[idx]})"
            self.sub_btns[idx].setText(lbl)

    def _render_all(self) -> None:
        self._update_subtab_labels()
        self._render_atlas_page()
        self._render_abyss_page()
        self._render_temple_page()
        self._render_conquerors_live()
        self._render_conquerors_guide()
        self._render_npcs_page()
        self._render_checklist_page()

    # --- Sub-Tab 0: Atlas Trees (7) + Visual Canvas + Choice/Decision Inspector ---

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
        return None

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
        # Yeni preset seçildiğinde o ağacın manuel alt-seçenek geçersiz kılmalarını sıfırla
        for key in [k for k in self._user_choice_overrides if k[0] == tree_id]:
            del self._user_choice_overrides[key]
        self._sync_atlas_canvas_highlights()
        if tree_id == self._selected_tree_id:
            self._render_atlas_page(fit_canvas=False)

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
        self._render_atlas_page(fit_canvas=False)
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
        self._selected_tree_id = tree_id
        self.atlas_canvas.set_tree(tree_id, fit=True)
        self._render_atlas_page()

    def _set_atlas_overview(self, enabled: bool) -> None:
        self.atlas_view_single_btn.setChecked(not enabled)
        self.atlas_view_all_btn.setChecked(enabled)
        self.atlas_canvas.setMinimumHeight(440 if enabled else 310)
        self._sync_atlas_scroll_geometry()
        self.atlas_canvas.set_overview_mode(enabled)
        self.atlas_canvas.fit_current()
        if enabled and hasattr(self, "atlas_detail_scroll"):
            self.atlas_detail_scroll.ensureWidgetVisible(self.atlas_canvas, 0, 8)
        elif not enabled and hasattr(self, "atlas_detail_scroll"):
            self.atlas_detail_scroll.verticalScrollBar().setValue(0)

    def _on_atlas_overview_tree_clicked(self, tree_id: str) -> None:
        self._selected_tree_id = tree_id
        self._render_atlas_page(fit_canvas=False)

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

        free_btn = QPushButton(t("dash.endgame.atlas.preset_none").replace("&", "&&"))
        free_btn.setObjectName("ChipButton")
        free_btn.setCheckable(True)
        free_btn.setChecked(active_pr is None and not is_custom)
        free_btn.setMinimumWidth(0)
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
        cols = 2 if len(tg.presets) >= 3 else max(1, len(tg.presets))
        for idx, pr in enumerate(tg.presets):
            is_act = active_pr is not None and active_pr.id == pr.id
            is_rec = pr.id == rec_pid
            star = "★ " if is_rec else ""
            full_name = loc_text(pr.name)
            short_title = _truncate_visual_width(full_name, max_units=18)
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
            sum_lbl = QLabel(
                f"<b style='color:#F3CA63;'>{html.escape(loc_text(active_pr.name))} [{html.escape(pts_badge)}]:</b> "
                f"{html.escape(loc_text(active_pr.summary))} "
                f"<span style='color:#8D9AB5;'>— {html.escape(active_pr.source_credit)}</span>"
            )
            sum_lbl.setWordWrap(True)
            sum_lbl.setStyleSheet("color:#D4DDF0;font-size:10px;background:transparent;")
            bot_r.addWidget(sum_lbl, 1)

            if active_pr.source_url:
                src_btn = QPushButton(t("dash.endgame.atlas.preset_src_btn"))
                src_btn.setObjectName("GoldOutlineBtn")
                src_btn.setFixedHeight(23)
                src_btn.setStyleSheet("padding:2px 8px;font-size:10px;")
                src_btn.setToolTip(f"{active_pr.source_credit}\n{active_pr.source_url}")
                src_btn.clicked.connect(
                    lambda _c=False, u=active_pr.source_url: self.open_url_requested.emit(u)
                )
                bot_r.addWidget(src_btn, 0, Qt.AlignmentFlag.AlignTop)
            if active_pr.secondary_url:
                sec_btn = QPushButton(t("dash.endgame.atlas.preset_tree_btn"))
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

        # 1. Kind / Choice Rozeti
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

        # 2. Tier Rozeti (S / A / B / ⚠ Tuzak)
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

        # 3. Aktif Rota Dahil Rozeti & Mobalytics BFS Rota Planlama Aksiyon Çipi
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

        # 4. Düğüm Başlığı & Temel Oyun İçi Stat Satırları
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

        # 5. Keystone / Notable Karar Rehberi Kutusu (Ne İşe Yarar & Alırsam Ne Olur?)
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

        # 6. Oyun İçi Çoktan Seçmeli (1 / 2 / 3 / ...) Etkileşimli Seçenek Listesi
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
            preset_opt = (
                active_pr.selected_choices.get(node_id, 0)
                if active_pr is not None
                else 0
            )

            options_list = list(nd_guide.options) if has_guide_opts and nd_guide is not None else []
            if not options_list and nd.choices:
                # Yedek: atlas_tree_map.json ham seçeneklerinden oluştur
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

                # PoE 2 oyun içi [1] [2] [3] altın kare numara rozeti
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
                opt_title = QLabel(loc_text(opt.name))
                opt_title.setTextFormat(Qt.TextFormat.PlainText)
                opt_title.setWordWrap(True)
                opt_title.setStyleSheet(
                    f"color:{'#FFF3CE' if is_act else '#DCE5F7'};font-size:11px;font-weight:700;background:transparent;"
                )
                hdr_r.addWidget(opt_title, 1)

                if is_rec:
                    rec_p = QLabel(t("dash.endgame.recommended_badge"))
                    rec_p.setStyleSheet(_pill_style("#D6A848", "#FFE89E", "#2D230F"))
                    hdr_r.addWidget(rec_p, 0, Qt.AlignmentFlag.AlignTop)
                if is_pr_pick and not compact_grid:
                    pr_p = QLabel(t("dash.endgame.atlas.opt_preset_badge"))
                    pr_p.setStyleSheet(_pill_style("#5CE09A", "#C9FFE2", "#11261C"))
                    hdr_r.addWidget(pr_p, 0, Qt.AlignmentFlag.AlignTop)
                if is_act:
                    act_p = QLabel(t("dash.endgame.atlas.opt_active_badge"))
                    act_p.setStyleSheet(_pill_style("#E8B84B", "#FFF6DC", "#382B12"))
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
                        det_lbl = QLabel("<br>".join(lines_html))
                        det_lbl.setWordWrap(True)
                        det_lbl.setStyleSheet("color:#CFD8EA;font-size:10px;background:transparent;")
                        col.addWidget(det_lbl)

                rl.addLayout(col, 1)
                self._choice_opt_refs[opt.index] = row_frame

                if compact_grid and grid_lay is not None:
                    grid_lay.addWidget(row_frame, i // 2, i % 2)
                else:
                    self.atlas_choice_options_lay.addWidget(row_frame)

            if compact_grid and grid_widget is not None and grid_lay is not None:
                grid_lay.setColumnStretch(0, 1)
                grid_lay.setColumnStretch(1, 1)
                self.atlas_choice_options_lay.addWidget(grid_widget)
                # 5+ seçenekli düğümlerde aktif seçeneğin tam açıklamasını hemen altında göster
                sel_opt_obj = next((o for o in options_list if o.index == active_opt), options_list[0])
                detail_card = _card_frame(
                    "ChoiceActiveDetail",
                    "QFrame#ChoiceActiveDetail { background:#1A1610; border:1px solid #6E5626; border-radius:5px; }",
                )
                dl = QVBoxLayout(detail_card)
                dl.setContentsMargins(8, 5, 8, 6)
                dl.setSpacing(2)
                dl_lbl = QLabel(
                    f"<b style='color:#FFE49C;'>[{sel_opt_obj.index}] {html.escape(loc_text(sel_opt_obj.name))}</b><br>"
                    f"<b style='color:#9EB3D6;'>{html.escape(t('dash.endgame.atlas.opt_effect_lbl'))}:</b> "
                    f"{html.escape(loc_text(sel_opt_obj.effect))}<br>"
                    f"<b style='color:#F3CA63;'>{html.escape(t('dash.endgame.atlas.opt_when_lbl'))}:</b> "
                    f"{html.escape(loc_text(sel_opt_obj.when_to_pick))}"
                )
                dl_lbl.setWordWrap(True)
                dl_lbl.setStyleSheet("color:#DCE5F5;font-size:10px;background:transparent;")
                dl.addWidget(dl_lbl)
                self.atlas_choice_options_lay.addWidget(detail_card)

            self.atlas_choice_box.show()
        else:
            self.atlas_choice_box.hide()

        self._sync_atlas_scroll_geometry()

    def _sync_atlas_scroll_geometry(self) -> None:
        """Dinamik düğüm/dil/preset değişiminde QScrollArea iç genişlik ve yüksekliğini ilk karede senkronlar."""
        managed_toggles = {
            self.atlas_node_tier_pill,
            self.atlas_node_preset_pill,
            self.atlas_node_plan_btn,
            self.atlas_node_guide_box,
            self.atlas_choice_box,
            self.atlas_preset_wrap,
        }
        if self.atlas_detail_inner.isVisible():
            for ch in self.atlas_detail_inner.findChildren(QWidget):
                if ch in managed_toggles:
                    continue
                anc = ch.parentWidget()
                hidden_anc = False
                while anc is not None and anc is not self.atlas_detail_inner:
                    if anc in managed_toggles and anc.isHidden():
                        hidden_anc = True
                        break
                    anc = anc.parentWidget()
                if not hidden_anc:
                    ch.show()
        for ch in self.atlas_detail_inner.findChildren(QWidget):
            lay = ch.layout()
            if lay is not None:
                lay.invalidate()
        self.atlas_inspector_card.updateGeometry()
        self.atlas_detail_inner.updateGeometry()
        vp = self.atlas_detail_scroll.viewport()
        vp_w = vp.width()
        vp_h = vp.height()
        target_w = vp_w if vp_w > 200 else max(340, self.atlas_detail_inner.width())
        self.atlas_detail_lay.invalidate()
        if self.atlas_detail_lay.hasHeightForWidth() and target_w > 0:
            req_h = self.atlas_detail_lay.totalHeightForWidth(target_w)
        else:
            req_h = self.atlas_detail_lay.totalMinimumSize().height()
        req_h = max(req_h, self.atlas_detail_lay.totalSizeHint().height(), vp_h)
        if target_w > 0 and req_h > 0:
            self.atlas_detail_inner.resize(target_w, req_h)
        self.atlas_detail_lay.activate()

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

    def _render_atlas_page(self, *, fit_canvas: bool = True) -> None:
        _clear_layout_safe(self.atlas_rail_lay)
        _clear_layout_safe(self.atlas_hero_lay)
        _clear_layout_safe(self.atlas_stages_lay)
        self._tree_btn_refs.clear()

        rec_set = set(self._rec.recommended_trees)
        visible_trees: list[AtlasTreeGuide] = []
        for tr in self._data.atlas_trees:
            blob_nodes = " ".join(n.name + " " + loc_text(n.desc) for st in tr.stages for n in st.nodes)
            canvas_hit = (
                bool(self._search_query)
                and tr.id in self._atlas_map.trees
                and bool(search_atlas_nodes(self._atlas_map.trees[tr.id], self._search_query))
            )
            if canvas_hit or self._matches_query(
                tr.id,
                tr.start_label,
                loc_text(tr.name),
                loc_text(tr.summary),
                loc_text(tr.hub),
                loc_text(tr.boss),
                blob_nodes,
                " ".join(loc_list(tr.traps)),
                self._tree_guide_search_blob(tr.id),
            ):
                visible_trees.append(tr)

        if not visible_trees:
            empty_lbl = QLabel(t("dash.endgame.no_matches"))
            empty_lbl.setStyleSheet("color:#8B95AC;padding:12px;font-size:12px;")
            self.atlas_rail_lay.addWidget(empty_lbl)
            self.atlas_rail_lay.addStretch(1)
            return

        if all(tr.id != self._selected_tree_id for tr in visible_trees):
            self._selected_tree_id = visible_trees[0].id

        selected_tree = next(tr for tr in visible_trees if tr.id == self._selected_tree_id)
        self._sync_atlas_canvas_highlights()
        self._render_preset_bar(selected_tree.id, selected_tree.accent)
        self.atlas_canvas.set_tree(
            selected_tree.id,
            fit=fit_canvas and not self.atlas_canvas.overview_mode,
        )

        # Ağaca geçildiğinde henüz düğüm seçili değilse imza Choice Keystone'unu (örn. Vile Treasures) otomatik seç
        cur_sel = self.atlas_canvas.selected_node
        if cur_sel is None or cur_sel[0] != selected_tree.id:
            g = self._atlas_map.trees.get(selected_tree.id)
            tg = self._tree_guides.get(selected_tree.id)
            sig_id = tg.signature_node_id if (tg and g and tg.signature_node_id in g.nodes) else (g.start_id if g else 0)
            if g is not None and sig_id in g.nodes:
                self.atlas_canvas.select_node(selected_tree.id, sig_id)
                self._on_atlas_node_selected(selected_tree.id, sig_id)
        else:
            self._on_atlas_node_selected(cur_sel[0], cur_sel[1])

        rail_hdr = QLabel(t("dash.endgame.atlas.rail_title"))
        rail_hdr.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;padding:2px 4px;background:transparent;")
        self.atlas_rail_lay.addWidget(rail_hdr)

        for tr in visible_trees:
            is_sel = tr.id == selected_tree.id
            is_rec = tr.id in rec_set
            pts_pair = self._tree_allocated_points(tr.id)
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(make_atlas_tree_icon(tr.id, 26, active=is_sel))
            btn.setIconSize(QSize(24, 24))
            star = "★ " if is_rec else ""
            sname = loc_text(tr.short_name)
            if pts_pair is not None:
                # "(0/35)" yerine aktif meta preset veya özel BFS plan puanını "(33/35)" göster
                base_sname = sname.split("(")[0].strip() if "0/" in sname else sname
                btn.setText(f" {star}{base_sname} ({pts_pair[0]}/{pts_pair[1]})")
            else:
                btn.setText(f" {star}{sname}" if tr.cap in sname else f" {star}{sname} · {tr.cap}")
            if tr.start_label:
                btn.setToolTip(f"{tr.start_label}\n{loc_text(tr.summary)}")
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setFixedHeight(40)
            border = tr.accent if is_sel else ("#8B6D2B" if is_rec else "#2B3449")
            bg = "#1F2638" if is_sel else ("#1C1B17" if is_rec else "#131823")
            fg = "#FFF3CE" if is_sel else ("#F3CA63" if is_rec else "#D6DEEF")
            btn.setStyleSheet(
                f"QPushButton {{ text-align:left; padding:5px 8px; border:1px solid {border};"
                f" border-left:4px solid {tr.accent}; border-radius:6px; background:{bg}; color:{fg};"
                f" font-weight:{'700' if is_sel else '600'}; font-size:11px; }}"
                f" QPushButton:hover {{ border-color:{tr.accent}; background:#222A3D; }}"
            )
            btn.clicked.connect(lambda _c=False, tid=tr.id: self._select_tree(tid))
            self.atlas_rail_lay.addWidget(btn)
            self._tree_btn_refs[tr.id] = btn

        self.atlas_rail_lay.addStretch(1)

        # Hero Card
        hero = _card_frame(
            "GoldCard",
            f"QFrame#GoldCard {{ border:1px solid {selected_tree.accent}; border-radius:8px; background:#151924; }}",
        )
        h_lay = QVBoxLayout(hero)
        h_lay.setContentsMargins(12, 9, 12, 9)
        h_lay.setSpacing(5)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        emb_lbl = QLabel()
        emb_lbl.setPixmap(make_atlas_tree_icon(selected_tree.id, 32, active=True).pixmap(32, 32))
        emb_lbl.setFixedSize(34, 34)
        top_row.addWidget(emb_lbl)

        t_lbl = QLabel(loc_text(selected_tree.name))
        t_lbl.setStyleSheet(f"color:{selected_tree.accent};font-size:15px;font-weight:700;background:transparent;")
        t_lbl.setWordWrap(True)
        top_row.addWidget(t_lbl, 1)

        if selected_tree.start_label:
            st_pill = QLabel(selected_tree.start_label)
            st_pill.setStyleSheet(_pill_style("#4C5B7A", "#E6EEF9", "#131926"))
            top_row.addWidget(st_pill)

        hero_pts_pair = self._tree_allocated_points(selected_tree.id)
        hero_cap_txt = (
            f"{hero_pts_pair[0]}/{hero_pts_pair[1]}"
            if hero_pts_pair is not None
            else selected_tree.cap
        )
        cap_pill = QLabel(t("dash.endgame.atlas.cap_pill", cap=hero_cap_txt))
        cap_pill.setStyleSheet(_pill_style(selected_tree.accent, "#FFF6DA", "#1C2130"))
        top_row.addWidget(cap_pill)

        if selected_tree.id in rec_set:
            rec_pill = QLabel(t("dash.endgame.recommended_badge"))
            rec_pill.setStyleSheet(_pill_style("#C89B3C", "#F8D476", "#2B2210"))
            top_row.addWidget(rec_pill)
        h_lay.addLayout(top_row)

        meta_lbl = QLabel(
            f"<b>{t('dash.endgame.atlas.hub')}:</b> {loc_text(selected_tree.hub)}  ·  "
            f"<b>{t('dash.endgame.atlas.boss')}:</b> {loc_text(selected_tree.boss)}"
        )
        meta_lbl.setWordWrap(True)
        meta_lbl.setStyleSheet("color:#C7D0E4;font-size:11px;background:transparent;")
        h_lay.addWidget(meta_lbl)

        sum_lbl = QLabel(loc_text(selected_tree.summary))
        sum_lbl.setWordWrap(True)
        sum_lbl.setStyleSheet("color:#E6ECF8;font-size:11px;background:transparent;")
        h_lay.addWidget(sum_lbl)

        if selected_tree.id in self._rec.tree_reasons:
            reason_box = _card_frame(
                "SurfaceCard",
                "QFrame#SurfaceCard { background:#241F12; border:1px solid #8A6D29; border-radius:6px; }",
            )
            rb_lay = QHBoxLayout(reason_box)
            rb_lay.setContentsMargins(9, 5, 9, 5)
            r_lbl = QLabel(f"★ {loc_text(self._rec.tree_reasons[selected_tree.id])}")
            r_lbl.setWordWrap(True)
            r_lbl.setStyleSheet("color:#F8D476;font-size:11px;font-weight:600;background:transparent;")
            rb_lay.addWidget(r_lbl)
            h_lay.addWidget(reason_box)

        earn_lbl = QLabel(f"<b>{t('dash.endgame.atlas.earn')}:</b> {loc_text(selected_tree.how_to_earn)}")
        earn_lbl.setWordWrap(True)
        earn_lbl.setStyleSheet("color:#B5BED4;font-size:10px;background:transparent;")
        h_lay.addWidget(earn_lbl)

        act_row = QHBoxLayout()
        if selected_tree.market_query:
            mkt_btn = QPushButton(t("dash.endgame.btn_market", item=selected_tree.market_query))
            mkt_btn.setObjectName("GoldButton")
            mkt_btn.setFixedHeight(25)
            mkt_btn.clicked.connect(
                lambda _c=False, q=selected_tree.market_query: self.open_market_search_requested.emit(q)
            )
            act_row.addWidget(mkt_btn)
        poe2db_btn = QPushButton(t("dash.endgame.atlas.poe2db_btn"))
        poe2db_btn.setObjectName("ChipButton")
        poe2db_btn.setFixedHeight(25)
        poe2db_btn.clicked.connect(lambda: self.open_url_requested.emit(ATLAS_POE2DB_URL))
        act_row.addWidget(poe2db_btn)
        if selected_tree.id == "abyss":
            ab_btn = QPushButton(t("dash.endgame.btn_open_abyss"))
            ab_btn.setObjectName("GoldOutlineBtn")
            ab_btn.setFixedHeight(25)
            ab_btn.clicked.connect(lambda: self.set_sub_tab(1))
            act_row.addWidget(ab_btn)
        elif selected_tree.id == "temple":
            tm_btn = QPushButton(t("dash.endgame.btn_open_temple"))
            tm_btn.setObjectName("GoldOutlineBtn")
            tm_btn.setFixedHeight(25)
            tm_btn.clicked.connect(lambda: self.set_sub_tab(2))
            act_row.addWidget(tm_btn)
        act_row.addStretch(1)
        h_lay.addLayout(act_row)

        self.atlas_hero_lay.addWidget(hero)

        # Stages & clickable real node chips
        cur_graph = self._atlas_map.trees.get(selected_tree.id)
        for st in selected_tree.stages:
            st_card = _card_frame("SurfaceCard")
            s_lay = QVBoxLayout(st_card)
            s_lay.setContentsMargins(11, 8, 11, 9)
            s_lay.setSpacing(5)

            s_hdr = QHBoxLayout()
            rng_pill = QLabel(f"{st.range_label} pts")
            rng_pill.setStyleSheet(_pill_style(selected_tree.accent, "#FFF6DA", "#192030"))
            s_hdr.addWidget(rng_pill)
            st_title = QLabel(loc_text(st.title))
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
                nd_lbl = QLabel(f"• <b style='color:#F3CA63;'>{nd.name}</b> — {loc_text(nd.desc)}")
                nd_lbl.setWordWrap(True)
                nd_lbl.setStyleSheet("color:#CBD4E6;font-size:11px;background:transparent;")
                row_l.addWidget(nd_lbl, 1)
                if matched_node is not None:
                    focus_btn = QPushButton("⌖")
                    focus_btn.setObjectName("ChipButton")
                    focus_btn.setFixedSize(26, 22)
                    focus_btn.setStyleSheet("padding:0px;font-size:13px;font-weight:700;")
                    focus_btn.setToolTip(matched_node.name)
                    focus_btn.clicked.connect(
                        lambda _c=False, tid=selected_tree.id, nid=matched_node.node_id: self._focus_canvas_node(tid, nid)
                    )
                    row_l.addWidget(focus_btn, 0, Qt.AlignmentFlag.AlignTop)
                s_lay.addLayout(row_l)

            self.atlas_stages_lay.addWidget(st_card)

        traps = loc_list(selected_tree.traps)
        if traps:
            trap_card = _card_frame("WarningBanner")
            tr_lay = QVBoxLayout(trap_card)
            tr_lay.setContentsMargins(11, 8, 11, 8)
            tr_lay.setSpacing(3)
            tr_hdr = QLabel(f"⚠ {t('dash.endgame.atlas.traps_title')}")
            tr_hdr.setStyleSheet("color:#F59D73;font-size:11px;font-weight:700;background:transparent;")
            tr_lay.addWidget(tr_hdr)
            for tip in traps:
                tl = QLabel(f"• {tip}")
                tl.setWordWrap(True)
                tl.setStyleSheet("color:#F7D7C7;font-size:11px;background:transparent;")
                tr_lay.addWidget(tl)
            self.atlas_stages_lay.addWidget(trap_card)

        self._sync_atlas_scroll_geometry()

    def _focus_canvas_node(self, tree_id: str, node_id: int) -> None:
        self._set_atlas_overview(False)
        self.atlas_canvas.focus_node(tree_id, node_id)
        self._on_atlas_node_selected(tree_id, node_id)

    # --- Sub-Tab 1: Abyss (Dedicated) ---

    def _render_abyss_page(self) -> None:
        _clear_layout_safe(self.abyss_lay)

        verdict = _card_frame("GoldCard")
        v_lay = QVBoxLayout(verdict)
        v_lay.setContentsMargins(12, 9, 12, 9)
        v_lay.setSpacing(5)
        v_hdr = QHBoxLayout()
        v_hdr.setSpacing(8)
        emb = QLabel()
        emb.setPixmap(make_atlas_tree_icon("abyss", 28, active=True).pixmap(28, 28))
        v_hdr.addWidget(emb)
        vt = QLabel(t("dash.endgame.abyss.verdict_title"))
        vt.setStyleSheet("color:#5CE09A;font-size:13px;font-weight:700;background:transparent;")
        v_hdr.addWidget(vt)
        v_hdr.addStretch(1)
        vid_btn = QPushButton(t("dash.endgame.abyss.video_btn"))
        vid_btn.setObjectName("ChipButton")
        vid_btn.setFixedHeight(24)
        vid_btn.setToolTip(MISOXSHIRU_ABYSS_VIDEO_URL)
        vid_btn.clicked.connect(lambda: self.open_url_requested.emit(MISOXSHIRU_ABYSS_VIDEO_URL))
        v_hdr.addWidget(vid_btn)
        vile_btn = QPushButton(t("dash.endgame.abyss.vile_btn"))
        vile_btn.setObjectName("GoldButton")
        vile_btn.setFixedHeight(24)
        vile_btn.clicked.connect(lambda: self.focus_atlas_node("abyss", "Vile Treasures"))
        v_hdr.addWidget(vile_btn)
        tree_btn = QPushButton("Balance of Power →")
        tree_btn.setObjectName("GoldOutlineBtn")
        tree_btn.setFixedHeight(24)
        tree_btn.clicked.connect(lambda: self.focus_atlas_node("abyss", "Balance of Power"))
        v_hdr.addWidget(tree_btn)
        map_pill = QLabel(t("dash.endgame.abyss.map_pick", name=self._rec.mapping_abyss_faction.title()))
        map_pill.setStyleSheet(_pill_style("#5CE09A", "#C7FFE0", "#12241C"))
        v_hdr.addWidget(map_pill)
        craft_pill = QLabel(t("dash.endgame.abyss.craft_pick", name=self._rec.crafting_abyss_faction.title()))
        craft_pill.setStyleSheet(_pill_style("#C89B3C", "#F8D476", "#231E12"))
        v_hdr.addWidget(craft_pill)
        v_lay.addLayout(v_hdr)

        v_body = QLabel(loc_text(self._rec.abyss_reason))
        v_body.setWordWrap(True)
        v_body.setStyleSheet("color:#DDE6F7;font-size:11px;background:transparent;")
        v_lay.addWidget(v_body)
        self.abyss_lay.addWidget(verdict)

        grid_wrap = QWidget()
        grid = QGridLayout(grid_wrap)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        shown_factions = [
            f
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
        ]
        for i, fac in enumerate(shown_factions):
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
            name_lbl = QLabel(loc_text(fac.title_short))
            name_lbl.setStyleSheet(f"color:{fac.accent};font-size:13px;font-weight:700;background:transparent;")
            hdr_row.addWidget(name_lbl, 1)
            if is_map_rec:
                mp = QLabel(t("dash.endgame.abyss.badge_map"))
                mp.setStyleSheet(_pill_style("#5CE09A", "#C7FFE0", "#11241B"))
                hdr_row.addWidget(mp)
            if is_craft_rec:
                cp = QLabel(t("dash.endgame.abyss.badge_craft"))
                cp.setStyleSheet(_pill_style("#C89B3C", "#F8D476", "#231E12"))
                hdr_row.addWidget(cp)
            cl.addLayout(hdr_row)
            role_lbl = QLabel(loc_text(fac.role_badge))
            role_lbl.setWordWrap(True)
            role_lbl.setStyleSheet("color:#F3CA63;font-size:10px;font-weight:600;background:transparent;")
            cl.addWidget(role_lbl)
            for field_key, field_val in (
                ("dash.endgame.abyss.lbl_monsters", fac.monsters),
                ("dash.endgame.abyss.lbl_lichborn", fac.lichborn),
                ("dash.endgame.abyss.lbl_chest", fac.chest),
                ("dash.endgame.abyss.lbl_omen", fac.omen),
                ("dash.endgame.abyss.lbl_mods", fac.mod_pool),
            ):
                fl = QLabel(f"<b style='color:#9EB0CF;'>{t(field_key)}:</b> {loc_text(field_val)}")
                fl.setWordWrap(True)
                fl.setStyleSheet("color:#D2DBED;font-size:10px;background:transparent;")
                cl.addWidget(fl)
            verd_lbl = QLabel(loc_text(fac.verdict))
            verd_lbl.setWordWrap(True)
            verd_lbl.setStyleSheet(
                "color:#EAEFFA;font-size:10px;font-style:italic;background:#1A2131;"
                "border-radius:4px;padding:5px;"
            )
            cl.addWidget(verd_lbl)
            cl.addStretch(1)
            if fac.market_query:
                mb = QPushButton(t("dash.endgame.btn_market_short", item=fac.market_query))
                mb.setObjectName("ChipButton")
                mb.setFixedHeight(25)
                mb.clicked.connect(lambda _c=False, q=fac.market_query: self.open_market_search_requested.emit(q))
                cl.addWidget(mb)
            grid.addWidget(card, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        if shown_factions:
            self.abyss_lay.addWidget(grid_wrap)

        well_card = _card_frame("SurfaceCard")
        w_lay = QVBoxLayout(well_card)
        w_lay.setContentsMargins(12, 9, 12, 10)
        w_lay.setSpacing(6)
        w_hdr = QHBoxLayout()
        wt = QLabel(t("dash.endgame.abyss.well_title"))
        wt.setStyleSheet("color:#5CE09A;font-size:12px;font-weight:700;background:transparent;")
        w_hdr.addWidget(wt, 1)
        btn_craft = QPushButton(t("dash.endgame.btn_open_craft"))
        btn_craft.setObjectName("ChipButton")
        btn_craft.setFixedHeight(24)
        btn_craft.clicked.connect(self.open_craft_tab_requested.emit)
        w_hdr.addWidget(btn_craft)
        btn_omen = QPushButton(t("dash.endgame.btn_omen_guide"))
        btn_omen.setObjectName("GoldOutlineBtn")
        btn_omen.setFixedHeight(24)
        btn_omen.clicked.connect(lambda: self.open_cheatsheet_requested.emit("crafting", "omen"))
        w_hdr.addWidget(btn_omen)
        w_lay.addLayout(w_hdr)
        steps_row = QHBoxLayout()
        steps_row.setSpacing(8)
        for st in self._data.well_of_souls_steps:
            sc = _card_frame(
                "SurfaceCard",
                "QFrame#SurfaceCard { background:#101520; border:1px solid #2A3844; border-radius:6px; }",
            )
            sl = QVBoxLayout(sc)
            sl.setContentsMargins(9, 7, 9, 7)
            sl.setSpacing(3)
            st_t = QLabel(f"{st.num}. {loc_text(st.title)}")
            st_t.setWordWrap(True)
            st_t.setStyleSheet("color:#70E69A;font-size:11px;font-weight:700;background:transparent;")
            st_d = QLabel(loc_text(st.desc))
            st_d.setWordWrap(True)
            st_d.setStyleSheet("color:#C8D3E6;font-size:10px;background:transparent;")
            sl.addWidget(st_t)
            sl.addWidget(st_d)
            sl.addStretch(1)
            steps_row.addWidget(sc, 1)
        w_lay.addLayout(steps_row)
        self.abyss_lay.addWidget(well_card)
        self.abyss_lay.addStretch(1)

    # --- Sub-Tab 2: Vaal Temple (Dedicated) ---

    def _render_temple_page(self) -> None:
        _clear_layout_safe(self.temple_lay)
        tg = self._data.temple_guide

        hero = _card_frame(
            "GoldCard",
            "QFrame#GoldCard { background:#161924; border:1px solid #E8A84C; border-radius:8px; }",
        )
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(12, 10, 12, 10)
        hl.setSpacing(6)
        hr = QHBoxLayout()
        hr.setSpacing(8)
        emb = QLabel()
        emb.setPixmap(make_atlas_tree_icon("temple", 32, active=True).pixmap(32, 32))
        hr.addWidget(emb)
        tt = QLabel(loc_text(tg.title))
        tt.setStyleSheet("color:#E8A84C;font-size:14px;font-weight:700;background:transparent;")
        hr.addWidget(tt, 1)
        cb = QLabel(loc_text(tg.cost_badge))
        cb.setStyleSheet(_pill_style("#9C7221", "#F8D476", "#211B11"))
        hr.addWidget(cb)
        hl.addLayout(hr)

        act_row = QHBoxLayout()
        open_tree = QPushButton(t("dash.endgame.temple.open_tree_btn"))
        open_tree.setObjectName("GoldButton")
        open_tree.setFixedHeight(25)
        open_tree.clicked.connect(lambda: self.focus_atlas_node("temple", "Transcendent Progress"))
        act_row.addWidget(open_tree)
        az_btn = QPushButton(t("dash.endgame.btn_atziri_guide"))
        az_btn.setObjectName("GoldOutlineBtn")
        az_btn.setFixedHeight(25)
        az_btn.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", "atziri"))
        act_row.addWidget(az_btn)
        mkt_btn = QPushButton(t("dash.endgame.btn_market", item="Temple Tablet"))
        mkt_btn.setObjectName("ChipButton")
        mkt_btn.setFixedHeight(25)
        mkt_btn.clicked.connect(lambda: self.open_market_search_requested.emit("Temple Tablet"))
        act_row.addWidget(mkt_btn)
        act_row.addStretch(1)
        hl.addLayout(act_row)
        self.temple_lay.addWidget(hero)

        if tg.unlock_steps:
            u_card = _card_frame("SurfaceCard")
            ul = QVBoxLayout(u_card)
            ul.setContentsMargins(12, 9, 12, 10)
            ul.setSpacing(6)
            uh = QLabel(t("dash.endgame.temple.unlock_title"))
            uh.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
            ul.addWidget(uh)
            sr = QHBoxLayout()
            sr.setSpacing(8)
            for st in tg.unlock_steps:
                sc = _card_frame(
                    "SurfaceCard",
                    "QFrame#SurfaceCard { background:#101520; border:1px solid #4A3E26; border-radius:6px; }",
                )
                sl = QVBoxLayout(sc)
                sl.setContentsMargins(10, 8, 10, 8)
                sl.setSpacing(4)
                st_t = QLabel(f"{st.num}. {loc_text(st.title)}")
                st_t.setWordWrap(True)
                st_t.setStyleSheet("color:#FFE09E;font-size:11px;font-weight:700;background:transparent;")
                st_d = QLabel(loc_text(st.desc))
                st_d.setWordWrap(True)
                st_d.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
                sl.addWidget(st_t)
                sl.addWidget(st_d)
                sl.addStretch(1)
                sr.addWidget(sc, 1)
            ul.addLayout(sr)
            self.temple_lay.addWidget(u_card)

        if tg.rooms:
            r_hdr = QLabel(t("dash.endgame.temple.rooms_title"))
            r_hdr.setStyleSheet("color:#E8A84C;font-size:12px;font-weight:700;padding-left:2px;background:transparent;")
            self.temple_lay.addWidget(r_hdr)
            rw = QWidget()
            rg = QGridLayout(rw)
            rg.setContentsMargins(0, 0, 0, 0)
            rg.setSpacing(8)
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
                rn = QLabel(rm.name)
                rn.setStyleSheet(f"color:{rm.accent};font-size:12px;font-weight:700;background:transparent;")
                rh_r.addWidget(rn, 1)
                tp = QLabel(loc_text(rm.tier))
                tp.setStyleSheet(_pill_style(rm.accent, "#FFF6DA", "#192030"))
                rh_r.addWidget(tp)
                rl.addLayout(rh_r)
                rd = QLabel(loc_text(rm.desc))
                rd.setWordWrap(True)
                rd.setStyleSheet("color:#CFD8EA;font-size:10px;background:transparent;")
                rl.addWidget(rd)
                rg.addWidget(rc, i // 2, i % 2)
            rg.setColumnStretch(0, 1)
            rg.setColumnStretch(1, 1)
            self.temple_lay.addWidget(rw)

        if tg.key_notables:
            n_card = _card_frame("SurfaceCard")
            nl = QVBoxLayout(n_card)
            nl.setContentsMargins(12, 8, 12, 9)
            nl.setSpacing(5)
            nh = QLabel(t("dash.endgame.temple.notables_title"))
            nh.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
            nl.addWidget(nh)
            nr = QHBoxLayout()
            nr.setSpacing(6)
            for nb_name in tg.key_notables:
                nb_btn = QPushButton(f"⌖ {nb_name}")
                nb_btn.setObjectName("ChipButton")
                nb_btn.setFixedHeight(25)
                nb_btn.clicked.connect(
                    lambda _c=False, nm=nb_name: self.focus_atlas_node("temple", nm)
                )
                nr.addWidget(nb_btn)
            nr.addStretch(1)
            nl.addLayout(nr)
            self.temple_lay.addWidget(n_card)

        rules_card = _card_frame("SurfaceCard")
        rl = QVBoxLayout(rules_card)
        rl.setContentsMargins(12, 9, 12, 9)
        rl.setSpacing(4)
        for b in loc_list(tg.bullets):
            bl = QLabel(f"• {b}")
            bl.setWordWrap(True)
            bl.setStyleSheet("color:#D2DBED;font-size:11px;background:transparent;")
            rl.addWidget(bl)
        hf = QLabel(f"⚠ {loc_text(tg.hotfix_note)}")
        hf.setWordWrap(True)
        hf.setStyleSheet(
            "color:#F5A67B;font-size:10px;background:#2A1812;border:1px solid #7E432D;"
            "border-radius:5px;padding:6px 8px;"
        )
        rl.addWidget(hf)
        self.temple_lay.addWidget(rules_card)
        self.temple_lay.addStretch(1)

    # --- Sub-Tab 3: Conquerors of Wraeclast (Live 100-Castle Map + Guide) ---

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
            f"<b style='color:{fac_hex};font-size:12px;'>#{c.index} · {c.faction}</b>{flag_line}<br>"
            f"<b>{t('dash.endgame.conq.owner_lbl')}:</b> {c.account or '—'}<br>"
            f"<b>{t('dash.endgame.conq.commanders_lbl')}:</b> {c.commanders}  ·  "
            f"<b>{t('dash.endgame.conq.strength_lbl')}:</b> {int(round(c.relative_strength * 100))}%<br>"
            f"<b>Pos:</b> ({c.block_x}, {c.block_y})  ·  <b>{t('dash.endgame.conq.adjacent_lbl')}:</b> {adj_txt}<br>"
            f"<span style='color:#8D99B3;font-size:10px;'>{c.captured}</span>"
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
            seg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            seg.setStyleSheet(
                f"background:{FACTION_COLORS[fac]};color:#0A0D13;font-size:10px;font-weight:800;border-radius:3px;"
            )
            self.conq_score_lay.addWidget(seg, cnt)

            cmds = snap.faction_commanders.get(fac, 0)
            pill = QLabel(f"{fac}: {cnt}/{total} · ♛ {cmds}")
            pill.setStyleSheet(_pill_style(FACTION_COLORS[fac], "#F4F7FC", "#141925"))
            self.conq_stats_row.addWidget(pill)

        for lbl_txt, bd_col, fg_col in (
            (f"⚔ {snap.under_attack_count}", "#FF6E5A", "#FFD5CE"),
            (f"☾ {snap.blood_moon_count}", "#D86BD0", "#FFD4FA"),
            (f"× {snap.destroyed_count}", "#8E4B4B", "#E5B0B0"),
        ):
            p = QLabel(lbl_txt)
            p.setStyleSheet(_pill_style(bd_col, fg_col, "#18131A"))
            self.conq_stats_row.addWidget(p)
        self.conq_stats_row.addStretch(1)

        self._apply_conquerors_filters()
        if self._selected_castle_index is not None:
            self._on_castle_selected(self._selected_castle_index)
        else:
            self.conq_insp_lbl.setText(t("dash.endgame.conq.inspector_hint"))

        # Sıcak noktalar: önce UnderAttack / BloodMoon / Destroyed, sonra en güçlü cephe kaleleri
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
            btn = QPushButton(f"{badge} #{c.index} {c.faction} · ♛{c.commanders} ({int(round(c.relative_strength*100))}%)")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
        _clear_layout_safe(self.conq_guide_lay)
        cg = self._data.conquerors_guide
        if not cg.factions and not cg.loop_steps:
            return

        gh = QLabel(loc_text(cg.title) or t("dash.endgame.conq.guide_title"))
        gh.setStyleSheet("color:#F3CA63;font-size:13px;font-weight:700;padding-left:2px;background:transparent;")
        self.conq_guide_lay.addWidget(gh)

        if cg.factions:
            f_row = QHBoxLayout()
            f_row.setSpacing(8)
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
                fn = QLabel(cf.name)
                fn.setStyleSheet(f"color:{cf.accent};font-size:13px;font-weight:700;background:transparent;")
                fh.addWidget(fn, 1)
                sh = QLabel(loc_text(cf.stronghold))
                sh.setStyleSheet(_pill_style(cf.accent, "#FFF6DA", "#192030"))
                fh.addWidget(sh)
                fl.addLayout(fh)
                sb = QLabel(loc_text(cf.style_badge))
                sb.setStyleSheet("color:#F3CA63;font-size:10px;font-weight:600;background:transparent;")
                fl.addWidget(sb)
                for txt in (loc_text(cf.scaling), loc_text(cf.signature_troops), loc_text(cf.counter_tip)):
                    if txt:
                        tl = QLabel(f"• {txt}")
                        tl.setWordWrap(True)
                        tl.setStyleSheet("color:#CFD8EA;font-size:10px;background:transparent;")
                        fl.addWidget(tl)
                fl.addStretch(1)
                f_row.addWidget(fc, 1)
            self.conq_guide_lay.addLayout(f_row)

        if cg.loop_steps:
            lh = QLabel(t("dash.endgame.conq.loop_title"))
            lh.setStyleSheet("color:#8FB8FF;font-size:12px;font-weight:700;padding-left:2px;background:transparent;")
            self.conq_guide_lay.addWidget(lh)
            lr = QHBoxLayout()
            lr.setSpacing(8)
            for st in cg.loop_steps:
                sc = _card_frame("SurfaceCard")
                sl = QVBoxLayout(sc)
                sl.setContentsMargins(9, 7, 9, 8)
                sl.setSpacing(3)
                st_t = QLabel(f"{st.num}. {loc_text(st.title)}")
                st_t.setWordWrap(True)
                st_t.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
                st_d = QLabel(loc_text(st.desc))
                st_d.setWordWrap(True)
                st_d.setStyleSheet("color:#C8D3E6;font-size:10px;background:transparent;")
                sl.addWidget(st_t)
                sl.addWidget(st_d)
                sl.addStretch(1)
                lr.addWidget(sc, 1)
            self.conq_guide_lay.addLayout(lr)

        tips = loc_list(cg.tips)
        if tips or cg.market_queries:
            tc = _card_frame("SurfaceCard")
            tl_lay = QVBoxLayout(tc)
            tl_lay.setContentsMargins(11, 8, 11, 9)
            tl_lay.setSpacing(4)
            th = QLabel(t("dash.endgame.conq.tips_title"))
            th.setStyleSheet("color:#5CE09A;font-size:11px;font-weight:700;background:transparent;")
            tl_lay.addWidget(th)
            for tip in tips:
                lb = QLabel(f"• {tip}")
                lb.setWordWrap(True)
                lb.setStyleSheet("color:#D2DBED;font-size:10px;background:transparent;")
                tl_lay.addWidget(lb)
            if cg.market_queries:
                mr = QHBoxLayout()
                mr.setSpacing(6)
                for mq in cg.market_queries:
                    mb = QPushButton(t("dash.endgame.btn_market_short", item=mq))
                    mb.setObjectName("ChipButton")
                    mb.setFixedHeight(24)
                    mb.clicked.connect(lambda _c=False, q=mq: self.open_market_search_requested.emit(q))
                    mr.addWidget(mb)
                mr.addStretch(1)
                tl_lay.addLayout(mr)
            self.conq_guide_lay.addWidget(tc)

    # --- Sub-Tab 4: Atlas Masters (Carved Stone Tablet) & Endgame NPCs ---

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
        self._sync_npcs_scroll_geometry()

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
        self._sync_master_tablet_and_info(master)
        self._sync_npcs_scroll_geometry()

    def _on_master_crest_clicked(self, master_id: str) -> None:
        self._select_master(master_id)
        save_master_allocations(
            self._master_allocations,
            active_master=self._selected_master_id,
            checklist_path=self._checklist_path,
        )

    def _select_glyph(self, glyph_id: str) -> None:
        """Non-mutating inspection setter (updates selection ring & live inspector without changing points)."""
        self._selected_glyph_id = glyph_id
        cur_alloc = list(self._master_allocations.get(self._selected_master_id, []))
        self.master_tablet.update_allocation_visuals(
            cur_alloc,
            self._master_allocations,
            selected_glyph_id=self._selected_glyph_id,
        )
        self._sync_npcs_scroll_geometry()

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
        self._sync_npcs_scroll_geometry()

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
            self._sync_npcs_scroll_geometry()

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
            self._sync_npcs_scroll_geometry()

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

    def _set_npc_category(self, category: str) -> None:
        self._npc_category = category
        self._render_npcs_section()
        self._sync_npcs_scroll_geometry()

    def _render_npcs_page(self) -> None:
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
            self._sync_master_tablet_and_info(cur_master)

        self._render_npcs_section()
        self._sync_npcs_scroll_geometry()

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
            rec_card.setMinimumWidth(0)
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

        shop_txt = loc_text(master.shop_note)
        if shop_txt:
            shop_lbl = _MastersWrapLabel(shop_txt)
            shop_lbl.setStyleSheet(
                "color:#F5C878;font-size:10px;background:#201B12;border:1px solid #765B26;"
                "border-radius:5px;padding:5px 7px;"
            )
            self.master_info_lay.addWidget(shop_lbl)

        lo_hdr = _MastersWrapLabel(t("dash.endgame.masters.loadouts_title"))
        lo_hdr.setStyleSheet("color:#5CE09A;font-size:11px;font-weight:700;background:transparent;")
        self.master_info_lay.addWidget(lo_hdr)
        for lo in master.loadouts:
            card = _MasterLoadoutCard(master, lo, allocated_ids=cur_alloc)
            card.loadout_selected.connect(self.apply_master_loadout)
            self.master_info_lay.addWidget(card)
            self._loadout_btn_refs.append(card)

        q_hdr = _MastersWrapLabel(t("dash.endgame.masters.unlock_title"))
        q_hdr.setStyleSheet(
            f"color:{master.accent};font-size:11px;font-weight:700;background:transparent;"
        )
        self.master_info_lay.addWidget(q_hdr)
        for st in master.unlock_steps:
            sl = _MastersWrapLabel(
                f"<b style='color:#F3CA63;'>P{html.escape(st.pt)}:</b> {html.escape(loc_text(st.text))}"
            )
            sl.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
            self.master_info_lay.addWidget(sl)

        self.master_info_lay.addStretch(1)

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
            if npc.jump == "exchange":
                jb = _MastersChipButton(t("dash.endgame.btn_open_exchange").replace("&", "&&"))
                jb.setObjectName("ChipButton")
                jb.setMinimumWidth(0)
                jb.setFixedHeight(23)
                jb.clicked.connect(self.open_exchange_subtab_requested.emit)
                nl.addWidget(jb, 0, Qt.AlignmentFlag.AlignLeft)
            elif npc.jump == "shop":
                jb = _MastersChipButton(t("dash.endgame.btn_open_shop").replace("&", "&&"))
                jb.setObjectName("ChipButton")
                jb.setMinimumWidth(0)
                jb.setFixedHeight(23)
                jb.clicked.connect(self.open_shop_tab_requested.emit)
                nl.addWidget(jb, 0, Qt.AlignmentFlag.AlignLeft)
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

    def _sync_npcs_scroll_geometry(self) -> None:
        """Synchronizes Sub-Tab 4 scroll inner width & height on Frame 0 & Frame 1 with zero overflow."""
        if not hasattr(self, "npcs_inner") or not hasattr(self, "npcs_scroll"):
            return
        if self.npcs_inner.isVisible():
            for ch in self.npcs_inner.findChildren(QWidget):
                if (
                    ch is self.master_rules_banner
                    or ch is self.npc_grid_wrap
                    or ch is self.master_tablet
                ):
                    continue
                anc = ch.parentWidget()
                skip = False
                while anc is not None and anc is not self.npcs_inner:
                    if anc is self.master_tablet:
                        skip = True
                        break
                    if (anc is self.master_rules_banner or anc is self.npc_grid_wrap) and anc.isHidden():
                        skip = True
                        break
                    anc = anc.parentWidget()
                if not skip:
                    ch.show()

        for ch in self.npcs_inner.findChildren(QWidget):
            if ch is self.master_tablet or self.master_tablet.isAncestorOf(ch):
                continue
            lay = ch.layout()
            if lay is not None:
                lay.invalidate()

        if self.master_tablet.layout() is not None:
            self.master_tablet.layout().invalidate()
        self.master_tablet.updateGeometry()
        self._master_panel_box.invalidate()
        self.master_outer_card.updateGeometry()
        self._npc_hdr_box.invalidate()
        self.npc_grid_lay.invalidate()
        self.npc_grid_wrap.updateGeometry()
        self.npcs_lay.invalidate()
        self.npcs_inner.updateGeometry()

        vp = self.npcs_scroll.viewport()
        vp_w = vp.width()
        vp_h = vp.height()
        min_w = self.npcs_lay.totalMinimumSize().width()
        target_w = max(min_w, vp_w) if vp_w > 160 else max(min_w, self.npcs_inner.width(), 320)
        if self.npcs_lay.hasHeightForWidth() and target_w > 0:
            req_h = self.npcs_lay.totalHeightForWidth(target_w)
        else:
            req_h = self.npcs_lay.totalMinimumSize().height()
        req_h = max(req_h, self.npcs_lay.totalSizeHint().height(), vp_h)
        if target_w > 0 and req_h > 0:
            self.npcs_inner.resize(target_w, req_h)
            vp_w2 = vp.width()
            if 160 < vp_w2 < target_w:
                target_w2 = max(min_w, vp_w2)
                if self.npcs_lay.hasHeightForWidth():
                    req_h2 = max(
                        self.npcs_lay.totalHeightForWidth(target_w2),
                        self.npcs_lay.totalMinimumSize().height(),
                        vp.height(),
                    )
                else:
                    req_h2 = req_h
                self.npcs_inner.resize(target_w2, req_h2)
        self.npcs_lay.activate()

    # --- Sub-Tab 5: Rules, Waystone Table & Persistent Checklist ---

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

    def _render_checklist_page(self) -> None:
        _clear_layout_safe(self.chk_left_lay)
        _clear_layout_safe(self.chk_right_lay)
        self._checkbox_refs.clear()

        read_card = _card_frame("GoldCard")
        rl = QVBoxLayout(read_card)
        rl.setContentsMargins(11, 9, 11, 9)
        rl.setSpacing(4)
        rh = QHBoxLayout()
        rt = QLabel(t("dash.endgame.chk.readiness_title"))
        rt.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        rh.addWidget(rt, 1)
        rb_btn = QPushButton(t("dash.endgame.btn_build"))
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
                cl = QLabel(f"<span style='color:{col};font-weight:700;'>{sym}</span> {loc_text(chk['label'])}")
                cl.setWordWrap(True)
                cl.setStyleSheet("color:#DDE6F7;font-size:11px;background:transparent;")
                rl.addWidget(cl)
        else:
            empty_r = QLabel(t("dash.endgame.chk.no_profile"))
            empty_r.setWordWrap(True)
            empty_r.setStyleSheet("color:#9DA7BE;font-size:11px;background:transparent;")
            rl.addWidget(empty_r)
        self.chk_left_lay.addWidget(read_card)

        chk_card = _card_frame("SurfaceCard")
        c_lay = QVBoxLayout(chk_card)
        c_lay.setContentsMargins(11, 9, 11, 9)
        c_lay.setSpacing(6)
        ch = QHBoxLayout()
        ct = QLabel(t("dash.endgame.chk.list_title"))
        ct.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        ch.addWidget(ct, 1)
        self._chk_progress_pill = QLabel("0 / 0")
        self._chk_progress_pill.setObjectName("GoldPill")
        self._chk_progress_pill.setStyleSheet(_pill_style("#C89B3C", "#F8D476", "#231E12"))
        ch.addWidget(self._chk_progress_pill)
        reset_btn = QPushButton(t("dash.endgame.chk.reset_btn"))
        reset_btn.setObjectName("ChipButton")
        reset_btn.setFixedHeight(23)
        reset_btn.clicked.connect(self._reset_checklist)
        ch.addWidget(reset_btn)
        c_lay.addLayout(ch)

        self._chk_progress_bar = QProgressBar()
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
        for g_key in ("basics", "fortress_atlas", "masters", "leagues_conquerors"):
            items = grouped.get(g_key)
            if not items:
                continue
            gl = QLabel(t(f"dash.endgame.chk.grp.{g_key}"))
            gl.setStyleSheet("color:#8FB8FF;font-size:11px;font-weight:700;padding-top:4px;background:transparent;")
            c_lay.addWidget(gl)
            for item in items:
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 1, 0, 1)
                row_l.setSpacing(6)
                cb = QCheckBox()
                cb.setChecked(item.id in self._checked_ids)
                cb.setStyleSheet("background:transparent;")
                cb.setFixedWidth(20)
                cb.toggled.connect(lambda checked, iid=item.id: self._on_checklist_toggled(iid, checked))
                txt_lbl = QLabel(loc_text(item.text))
                txt_lbl.setWordWrap(True)
                txt_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
                txt_lbl.setStyleSheet("color:#DCE4F5;font-size:11px;background:transparent;")
                txt_lbl.mousePressEvent = (
                    lambda _ev, box=cb: box.setChecked(not box.isChecked())
                )  # type: ignore[method-assign]
                row_l.addWidget(cb, 0, Qt.AlignmentFlag.AlignTop)
                row_l.addWidget(txt_lbl, 1)
                c_lay.addWidget(row_w)
                self._checkbox_refs[item.id] = cb

        self._update_checklist_progress()
        self.chk_left_lay.addWidget(chk_card)
        self.chk_left_lay.addStretch(1)

        ws_card = _card_frame("SurfaceCard")
        wl = QVBoxLayout(ws_card)
        wl.setContentsMargins(11, 9, 11, 9)
        wl.setSpacing(5)
        wt = QLabel(t("dash.endgame.chk.ws_title"))
        wt.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        wl.addWidget(wt)
        wgrid = QGridLayout()
        wgrid.setSpacing(4)
        for col_i, hkey in enumerate(("mods", "base_rev", "dor_rev", "tab_slots")):
            hl = QLabel(t(f"dash.endgame.chk.ws.{hkey}"))
            hl.setStyleSheet("color:#9EB0CF;font-size:10px;font-weight:700;background:transparent;")
            wgrid.addWidget(hl, 0, col_i)
        for row_i, r in enumerate(self._data.waystone_table, start=1):
            c0 = QLabel(r.mods)
            c1 = QLabel(r.base_revives)
            c2 = QLabel(r.doryani_revives)
            c3 = QLabel(r.tablet_slots)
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
        self.chk_right_lay.addWidget(ws_card)

        fod = _card_frame("WarningBanner")
        fl = QVBoxLayout(fod)
        fl.setContentsMargins(11, 8, 11, 8)
        fl.setSpacing(3)
        ft = QLabel(f"☠ {t('dash.endgame.chk.fod_title')}")
        ft.setStyleSheet("color:#F48B8B;font-size:11px;font-weight:700;background:transparent;")
        fb = QLabel("  ·  ".join(self._data.fail_on_death_maps))
        fb.setWordWrap(True)
        fb.setStyleSheet("color:#F8D4D4;font-size:10px;background:transparent;")
        fl.addWidget(ft)
        fl.addWidget(fb)
        self.chk_right_lay.addWidget(fod)

        for q in self._data.quick_rules:
            if not self._matches_query(loc_text(q.title), " ".join(loc_list(q.bullets))):
                continue
            qc = _card_frame("SurfaceCard")
            ql = QVBoxLayout(qc)
            ql.setContentsMargins(11, 8, 11, 8)
            ql.setSpacing(3)
            qt = QLabel(loc_text(q.title))
            qt.setStyleSheet("color:#8FB8FF;font-size:11px;font-weight:700;background:transparent;")
            ql.addWidget(qt)
            for b in loc_list(q.bullets):
                bl = QLabel(f"• {b}")
                bl.setWordWrap(True)
                bl.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
                ql.addWidget(bl)
            self.chk_right_lay.addWidget(qc)

        pb_card = _card_frame("SurfaceCard")
        pbl = QVBoxLayout(pb_card)
        pbl.setContentsMargins(11, 8, 11, 9)
        pbl.setSpacing(4)
        pbh = QHBoxLayout()
        pbt = QLabel(t("dash.endgame.chk.pinnacle_title"))
        pbt.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;background:transparent;")
        pbh.addWidget(pbt, 1)
        pbb = QPushButton(t("dash.endgame.btn_boss_guide"))
        pbb.setObjectName("GoldOutlineBtn")
        pbb.setFixedHeight(23)
        pbb.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", ""))
        pbh.addWidget(pbb)
        pbl.addLayout(pbh)
        for boss in self._data.pinnacle_bosses:
            bl = QLabel(
                f"• <b style='color:#F8D476;'>{boss.name}</b> ({boss.hub}) — {boss.key} "
                f"<span style='color:#5CE09A;'>[{boss.pts}]</span>"
            )
            bl.setWordWrap(True)
            bl.setStyleSheet("color:#C7D2E8;font-size:10px;background:transparent;")
            pbl.addWidget(bl)
        self.chk_right_lay.addWidget(pb_card)
        self.chk_right_lay.addStretch(1)

    def _relayout_mode_bar(self, *, wide: bool) -> None:
        target_cols = 7 if wide else 4
        if getattr(self, "_mode_layout_cols", 0) == target_cols:
            return
        self._mode_layout_cols = target_cols
        while self._mode_grid.count():
            self._mode_grid.takeAt(0)
        for c in range(8):
            self._mode_grid.setColumnStretch(c, 0)
        if wide:
            for i, btn in enumerate(self.sub_btns):
                self._mode_grid.addWidget(btn, 0, i)
            self._mode_grid.setColumnStretch(len(self.sub_btns), 1)
            self._mode_grid.addWidget(self.boss_guide_btn, 0, len(self.sub_btns) + 1)
        else:
            all_btns = [*self.sub_btns, self.boss_guide_btn]
            for i, btn in enumerate(all_btns):
                self._mode_grid.addWidget(btn, i // 4, i % 4)
            for c in range(4):
                self._mode_grid.setColumnStretch(c, 1)

    def _effective_responsive_width(self) -> int:
        if self.isVisible() and self.width() > 0:
            return self.width()
        return self._last_responsive_width

    def apply_responsive_width(self, width: int) -> None:
        if width <= 0:
            return
        self._last_responsive_width = int(width)
        if hasattr(self, "_endgame_hdr_box"):
            hdr_dir = QBoxLayout.Direction.TopToBottom if width < 860 else QBoxLayout.Direction.LeftToRight
            if self._endgame_hdr_box.direction() != hdr_dir:
                self._endgame_hdr_box.setDirection(hdr_dir)
        if hasattr(self, "_mode_grid"):
            self._relayout_mode_bar(wide=(width >= 980))
        sp_orient = Qt.Orientation.Vertical if width < 880 else Qt.Orientation.Horizontal
        for sp_name in ("atlas_splitter", "checklist_splitter"):
            sp = getattr(self, sp_name, None)
            if sp is not None and sp.orientation() != sp_orient:
                sp.setOrientation(sp_orient)

        if hasattr(self, "_master_panel_box"):
            mp_dir = (
                QBoxLayout.Direction.LeftToRight
                if width >= 930
                else QBoxLayout.Direction.TopToBottom
            )
            if self._master_panel_box.direction() != mp_dir:
                self._master_panel_box.setDirection(mp_dir)
        if hasattr(self, "master_tablet"):
            self.master_tablet.set_compact_portrait_mode(width < 690)
        if hasattr(self, "_npc_hdr_box"):
            nh_dir = (
                QBoxLayout.Direction.LeftToRight
                if width >= 760
                else QBoxLayout.Direction.TopToBottom
            )
            if self._npc_hdr_box.direction() != nh_dir:
                self._npc_hdr_box.setDirection(nh_dir)
        if hasattr(self, "npc_grid_lay"):
            self._reflow_npc_grid(cols=(2 if width >= 760 else 1))
        self._sync_npcs_scroll_geometry()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.width() > 0:
            self.apply_responsive_width(self.width())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.apply_responsive_width(self.width())


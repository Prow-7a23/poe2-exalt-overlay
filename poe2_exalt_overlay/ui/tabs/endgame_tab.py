"""PoE 2 1.0 Oyun Sonu (Endgame) Rehberi, Atlas Ağaçları, Abyss ve Atlas Ustaları sekmesi."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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

from ...build_profile import BuildProfile
from ...endgame_guide import (
    ENDGAME_GOALS,
    AtlasMasterGuide,
    AtlasTreeGuide,
    EndgameGuideData,
    EndgameRecommendation,
    load_endgame_checklist,
    load_endgame_guide,
    loc_list,
    loc_text,
    recommend_endgame_for_build,
    save_endgame_checklist,
)
from ...i18n import t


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
    content.setStyleSheet("background: transparent;")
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
        frame.setStyleSheet(extra_qss)
    return frame


class EndgameTabWidget(QWidget):
    """Dashboard 'Oyun Sonu (Endgame)' sekmesi — 4 alt sekme + Build DNA uyumlu öneriler."""

    open_cheatsheet_requested = Signal(str, str)  # (section, query)
    open_market_search_requested = Signal(str)
    open_regex_chips_requested = Signal(list)
    open_build_tab_requested = Signal()
    open_ascendancy_tab_requested = Signal()
    open_craft_tab_requested = Signal()
    open_shop_tab_requested = Signal()
    open_exchange_subtab_requested = Signal()

    def __init__(self, parent: QWidget | None = None, *, checklist_path: Path | None = None) -> None:
        super().__init__(parent)
        self._checklist_path = checklist_path
        self._data: EndgameGuideData = load_endgame_guide()
        self._profile: BuildProfile | None = None
        self._goal: str = "build_auto"
        self._search_query: str = ""
        self._selected_tree_id: str = "core"
        self._selected_master_id: str = "doryani"
        self._selected_glyph_id: str = "stitch_the_flesh"
        self._npc_category: str = "all"
        self._checked_ids: set[str] = load_endgame_checklist(self._checklist_path)
        self._rec: EndgameRecommendation = recommend_endgame_for_build(None, self._goal)
        self._tree_btn_refs: dict[str, QPushButton] = {}
        self._master_btn_refs: dict[str, QPushButton] = {}
        self._glyph_btn_refs: dict[str, QPushButton] = {}
        self._npc_chip_refs: dict[str, QPushButton] = {}
        self._checkbox_refs: dict[str, QCheckBox] = {}

        self._build_ui()
        self.retranslate_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # --- Satır 1: Kompakt Header + Build DNA + Hedef + Arama ---
        header_card = _card_frame("GoldCard")
        hdr_lay = QHBoxLayout(header_card)
        hdr_lay.setContentsMargins(10, 7, 10, 7)
        hdr_lay.setSpacing(8)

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

        self.dna_pill = QLabel()
        self.dna_pill.setObjectName("BadgePill")
        self.dna_pill.setStyleSheet(_pill_style("#3E4C6C", "#DDE6F7", "#141A26"))
        hdr_lay.addWidget(self.dna_pill)

        self.jump_build_btn = QPushButton()
        self.jump_build_btn.setObjectName("ChipButton")
        self.jump_build_btn.setFixedHeight(26)
        self.jump_build_btn.clicked.connect(self.open_build_tab_requested.emit)
        hdr_lay.addWidget(self.jump_build_btn)

        self.goal_combo = QComboBox()
        self.goal_combo.setMinimumWidth(155)
        self.goal_combo.setFixedHeight(26)
        self.goal_combo.currentIndexChanged.connect(self._on_goal_changed)
        hdr_lay.addWidget(self.goal_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(160)
        self.search_edit.setFixedHeight(26)
        self.search_edit.textChanged.connect(self._on_search_changed)
        hdr_lay.addWidget(self.search_edit)

        root.addWidget(header_card)

        # --- Satır 2: 4 Alt Sekme Anahtarı + Boss Rehberi Butonu ---
        mode_frame = _card_frame("ModeSwitchFrame")
        mode_lay = QHBoxLayout(mode_frame)
        mode_lay.setContentsMargins(6, 4, 6, 4)
        mode_lay.setSpacing(6)

        self.sub_group = QButtonGroup(self)
        self.sub_group.setExclusive(True)
        self.sub_btns: list[QPushButton] = []
        for idx in range(4):
            btn = QPushButton()
            btn.setObjectName("ModeTabBtn")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setFixedHeight(28)
            self.sub_group.addButton(btn, idx)
            mode_lay.addWidget(btn)
            self.sub_btns.append(btn)

        mode_lay.addStretch(1)

        self.boss_guide_btn = QPushButton()
        self.boss_guide_btn.setObjectName("GoldOutlineBtn")
        self.boss_guide_btn.setFixedHeight(26)
        self.boss_guide_btn.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", ""))
        mode_lay.addWidget(self.boss_guide_btn)

        root.addWidget(mode_frame)

        # --- Ana İçerik Yığını (4 Alt Sekme) ---
        self.sub_stack = QStackedWidget()
        self.sub_group.idClicked.connect(self.sub_stack.setCurrentIndex)

        self._build_atlas_page()
        self._build_abyss_page()
        self._build_npcs_page()
        self._build_checklist_page()

        root.addWidget(self.sub_stack, 1)

    def _build_atlas_page(self) -> None:
        self.atlas_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.atlas_splitter.setChildrenCollapsible(False)

        self.atlas_rail_inner = QWidget()
        self.atlas_rail_lay = QVBoxLayout(self.atlas_rail_inner)
        self.atlas_rail_lay.setContentsMargins(4, 4, 6, 4)
        self.atlas_rail_lay.setSpacing(6)
        self.atlas_rail_scroll = _make_scroll_area(self.atlas_rail_inner, min_w=220, min_h=120)

        self.atlas_detail_inner = QWidget()
        self.atlas_detail_lay = QVBoxLayout(self.atlas_detail_inner)
        self.atlas_detail_lay.setContentsMargins(6, 4, 4, 4)
        self.atlas_detail_lay.setSpacing(8)
        self.atlas_detail_scroll = _make_scroll_area(self.atlas_detail_inner, min_w=300, min_h=120)

        self.atlas_splitter.addWidget(self.atlas_rail_scroll)
        self.atlas_splitter.addWidget(self.atlas_detail_scroll)
        self.atlas_splitter.setSizes([285, 875])
        self.sub_stack.addWidget(self.atlas_splitter)

    def _build_abyss_page(self) -> None:
        self.abyss_inner = QWidget()
        self.abyss_lay = QVBoxLayout(self.abyss_inner)
        self.abyss_lay.setContentsMargins(4, 4, 4, 8)
        self.abyss_lay.setSpacing(8)
        self.abyss_scroll = _make_scroll_area(self.abyss_inner, min_h=120)
        self.sub_stack.addWidget(self.abyss_scroll)

    def _build_npcs_page(self) -> None:
        self.npcs_inner = QWidget()
        self.npcs_lay = QVBoxLayout(self.npcs_inner)
        self.npcs_lay.setContentsMargins(4, 4, 4, 8)
        self.npcs_lay.setSpacing(8)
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

    def reload_data(self) -> None:
        self._data = load_endgame_guide()
        self._recompute_recommendations()
        self._render_all()

    def retranslate_ui(self) -> None:
        self.title_lbl.setText(t("dash.endgame.title"))
        self.subtitle_lbl.setText(t("dash.endgame.subtitle", ver=self._data.game_version))
        self.jump_build_btn.setText(t("dash.endgame.btn_build"))
        self.search_edit.setPlaceholderText(t("dash.endgame.search_ph"))
        self.boss_guide_btn.setText(t("dash.endgame.btn_boss_guide"))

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

    def _count_matches(self) -> tuple[int, int, int, int]:
        if not self._search_query:
            return (-1, -1, -1, -1)
        c_atlas = sum(
            1
            for tr in self._data.atlas_trees
            if self._matches_query(
                tr.id,
                loc_text(tr.name),
                loc_text(tr.summary),
                loc_text(tr.hub),
                loc_text(tr.boss),
                " ".join(n.name + " " + loc_text(n.desc) for st in tr.stages for n in st.nodes),
                " ".join(loc_list(tr.traps)),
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
        if self._matches_query(
            loc_text(self._data.temple_guide.title),
            " ".join(loc_list(self._data.temple_guide.bullets)),
        ):
            c_abyss += 1
        c_npcs = sum(
            1
            for m in self._data.atlas_masters
            if self._matches_query(
                m.id,
                loc_text(m.name),
                loc_text(m.role),
                " ".join(g.name + " " + loc_text(g.effect) for g in m.glyphs),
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
            1
            for c in self._data.checklist_items
            if self._matches_query(loc_text(c.text))
        ) + sum(
            1
            for q in self._data.quick_rules
            if self._matches_query(loc_text(q.title), " ".join(loc_list(q.bullets)))
        )
        return (c_atlas, c_abyss, c_npcs, c_chk)

    def _update_subtab_labels(self) -> None:
        base_keys = (
            "dash.endgame.sub.atlas",
            "dash.endgame.sub.abyss",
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
        self._render_npcs_page()
        self._render_checklist_page()

    # --- Sub-Tab 0: Atlas Trees (7) ---

    def _select_tree(self, tree_id: str) -> None:
        self._selected_tree_id = tree_id
        self._render_atlas_page()

    def _render_atlas_page(self) -> None:
        _clear_layout_safe(self.atlas_rail_lay)
        _clear_layout_safe(self.atlas_detail_lay)
        self._tree_btn_refs.clear()

        rec_set = set(self._rec.recommended_trees)
        visible_trees: list[AtlasTreeGuide] = []
        for tr in self._data.atlas_trees:
            blob_nodes = " ".join(n.name + " " + loc_text(n.desc) for st in tr.stages for n in st.nodes)
            if self._matches_query(
                tr.id,
                loc_text(tr.name),
                loc_text(tr.summary),
                loc_text(tr.hub),
                loc_text(tr.boss),
                blob_nodes,
                " ".join(loc_list(tr.traps)),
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

        rail_hdr = QLabel(t("dash.endgame.atlas.rail_title"))
        rail_hdr.setStyleSheet("color:#F3CA63;font-size:11px;font-weight:700;padding:2px 4px;background:transparent;")
        self.atlas_rail_lay.addWidget(rail_hdr)

        for tr in visible_trees:
            is_sel = tr.id == selected_tree.id
            is_rec = tr.id in rec_set
            btn = QPushButton()
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            star = "★ " if is_rec else ""
            sname = loc_text(tr.short_name)
            btn.setText(f"{star}{sname}" if tr.cap in sname else f"{star}{sname}  ·  {tr.cap}")
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setFixedHeight(38)
            border = tr.accent if is_sel else ("#8B6D2B" if is_rec else "#2B3449")
            bg = "#1F2638" if is_sel else ("#1C1B17" if is_rec else "#131823")
            fg = "#FFF3CE" if is_sel else ("#F3CA63" if is_rec else "#D6DEEF")
            btn.setStyleSheet(
                f"QPushButton {{ text-align:left; padding:6px 10px; border:1px solid {border};"
                f" border-left:4px solid {tr.accent}; border-radius:6px; background:{bg}; color:{fg};"
                f" font-weight:{'700' if is_sel else '600'}; font-size:11px; }}"
                f" QPushButton:hover {{ border-color:{tr.accent}; background:#222A3D; }}"
            )
            btn.clicked.connect(lambda _c=False, tid=tr.id: self._select_tree(tid))
            self.atlas_rail_lay.addWidget(btn)
            self._tree_btn_refs[tr.id] = btn

        self.atlas_rail_lay.addStretch(1)

        # Right Detail Pane
        hero = _card_frame(
            "GoldCard",
            f"QFrame#GoldCard {{ border:1px solid {selected_tree.accent}; border-radius:8px; background:#151924; }}",
        )
        h_lay = QVBoxLayout(hero)
        h_lay.setContentsMargins(12, 10, 12, 10)
        h_lay.setSpacing(6)

        top_row = QHBoxLayout()
        t_lbl = QLabel(loc_text(selected_tree.name))
        t_lbl.setStyleSheet(f"color:{selected_tree.accent};font-size:15px;font-weight:700;background:transparent;")
        t_lbl.setWordWrap(True)
        top_row.addWidget(t_lbl, 1)

        cap_pill = QLabel(t("dash.endgame.atlas.cap_pill", cap=selected_tree.cap))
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
            rb_lay.setContentsMargins(9, 6, 9, 6)
            r_lbl = QLabel(f"★ {loc_text(self._rec.tree_reasons[selected_tree.id])}")
            r_lbl.setWordWrap(True)
            r_lbl.setStyleSheet("color:#F8D476;font-size:11px;font-weight:600;background:transparent;")
            rb_lay.addWidget(r_lbl)
            h_lay.addWidget(reason_box)

        earn_lbl = QLabel(f"<b>{t('dash.endgame.atlas.earn')}:</b> {loc_text(selected_tree.how_to_earn)}")
        earn_lbl.setWordWrap(True)
        earn_lbl.setStyleSheet("color:#B5BED4;font-size:11px;background:transparent;")
        h_lay.addWidget(earn_lbl)

        rule_lbl = QLabel(loc_text(selected_tree.rules_note))
        rule_lbl.setWordWrap(True)
        rule_lbl.setStyleSheet("color:#90A0BE;font-size:10px;font-style:italic;background:transparent;")
        h_lay.addWidget(rule_lbl)

        act_row = QHBoxLayout()
        if selected_tree.market_query:
            mkt_btn = QPushButton(t("dash.endgame.btn_market", item=selected_tree.market_query))
            mkt_btn.setObjectName("GoldButton")
            mkt_btn.setFixedHeight(26)
            mkt_btn.clicked.connect(
                lambda _c=False, q=selected_tree.market_query: self.open_market_search_requested.emit(q)
            )
            act_row.addWidget(mkt_btn)
        if selected_tree.id == "abyss":
            ab_btn = QPushButton(t("dash.endgame.btn_open_abyss"))
            ab_btn.setObjectName("GoldOutlineBtn")
            ab_btn.setFixedHeight(26)
            ab_btn.clicked.connect(lambda: self.set_sub_tab(1))
            act_row.addWidget(ab_btn)
        elif selected_tree.id == "temple":
            az_btn = QPushButton(t("dash.endgame.btn_atziri_guide"))
            az_btn.setObjectName("GoldOutlineBtn")
            az_btn.setFixedHeight(26)
            az_btn.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", "atziri"))
            act_row.addWidget(az_btn)
        act_row.addStretch(1)
        h_lay.addLayout(act_row)

        self.atlas_detail_lay.addWidget(hero)

        # Roadmap Stages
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
                nd_lbl = QLabel(f"• <b style='color:#F3CA63;'>{nd.name}</b> — {loc_text(nd.desc)}")
                nd_lbl.setWordWrap(True)
                nd_lbl.setStyleSheet("color:#CBD4E6;font-size:11px;background:transparent;")
                s_lay.addWidget(nd_lbl)

            self.atlas_detail_lay.addWidget(st_card)

        # Traps Warning Banner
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
            self.atlas_detail_lay.addWidget(trap_card)

        self.atlas_detail_lay.addStretch(1)

    # --- Sub-Tab 1: Abyss (Balance of Power) & Temple ---

    def _render_abyss_page(self) -> None:
        _clear_layout_safe(self.abyss_lay)

        # Verdict Card
        verdict = _card_frame("GoldCard")
        v_lay = QVBoxLayout(verdict)
        v_lay.setContentsMargins(12, 9, 12, 9)
        v_lay.setSpacing(4)
        v_hdr = QHBoxLayout()
        vt = QLabel(t("dash.endgame.abyss.verdict_title"))
        vt.setStyleSheet("color:#F3CA63;font-size:13px;font-weight:700;background:transparent;")
        v_hdr.addWidget(vt)
        v_hdr.addStretch(1)
        map_pill = QLabel(
            t("dash.endgame.abyss.map_pick", name=self._rec.mapping_abyss_faction.title())
        )
        map_pill.setStyleSheet(_pill_style("#5CE09A", "#C7FFE0", "#12241C"))
        v_hdr.addWidget(map_pill)
        craft_pill = QLabel(
            t("dash.endgame.abyss.craft_pick", name=self._rec.crafting_abyss_faction.title())
        )
        craft_pill.setStyleSheet(_pill_style("#C89B3C", "#F8D476", "#231E12"))
        v_hdr.addWidget(craft_pill)
        v_lay.addLayout(v_hdr)

        v_body = QLabel(loc_text(self._rec.abyss_reason))
        v_body.setWordWrap(True)
        v_body.setStyleSheet("color:#DDE6F7;font-size:11px;background:transparent;")
        v_lay.addWidget(v_body)
        self.abyss_lay.addWidget(verdict)

        # 4-Column Balance of Power Factions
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

        # Well of Souls 3-Step Card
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

        # Atziri's Temple Card
        tg = self._data.temple_guide
        if self._matches_query(loc_text(tg.title), " ".join(loc_list(tg.bullets)), loc_text(tg.hotfix_note)):
            t_card = _card_frame("SurfaceCard")
            tl = QVBoxLayout(t_card)
            tl.setContentsMargins(12, 9, 12, 10)
            tl.setSpacing(5)
            th = QHBoxLayout()
            tt = QLabel(loc_text(tg.title))
            tt.setStyleSheet("color:#E8A84C;font-size:12px;font-weight:700;background:transparent;")
            th.addWidget(tt, 1)
            cb = QLabel(loc_text(tg.cost_badge))
            cb.setStyleSheet(_pill_style("#9C7221", "#F8D476", "#211B11"))
            th.addWidget(cb)
            az_btn = QPushButton(t("dash.endgame.btn_atziri_guide"))
            az_btn.setObjectName("GoldOutlineBtn")
            az_btn.setFixedHeight(24)
            az_btn.clicked.connect(lambda: self.open_cheatsheet_requested.emit("bosses", "atziri"))
            th.addWidget(az_btn)
            tl.addLayout(th)
            for b in loc_list(tg.bullets):
                bl = QLabel(f"• {b}")
                bl.setWordWrap(True)
                bl.setStyleSheet("color:#D2DBED;font-size:11px;background:transparent;")
                tl.addWidget(bl)
            hf = QLabel(f"⚠ {loc_text(tg.hotfix_note)}")
            hf.setWordWrap(True)
            hf.setStyleSheet(
                "color:#F5A67B;font-size:10px;background:#2A1812;border:1px solid #7E432D;"
                "border-radius:5px;padding:5px 8px;"
            )
            tl.addWidget(hf)
            self.abyss_lay.addWidget(t_card)

        self.abyss_lay.addStretch(1)

    # --- Sub-Tab 2: Atlas Masters (4×3 Interactive Grid) & Endgame NPCs ---

    def _select_master(self, master_id: str) -> None:
        self._selected_master_id = master_id
        master = next((m for m in self._data.atlas_masters if m.id == master_id), None)
        if master and master.glyphs:
            self._selected_glyph_id = master.glyphs[0].id
        self._render_npcs_page()

    def _select_glyph(self, glyph_id: str) -> None:
        self._selected_glyph_id = glyph_id
        self._render_npcs_page()

    def _set_npc_category(self, category: str) -> None:
        self._npc_category = category
        self._render_npcs_page()

    def _render_npcs_page(self) -> None:
        _clear_layout_safe(self.npcs_lay)
        self._master_btn_refs.clear()
        self._glyph_btn_refs.clear()
        self._npc_chip_refs.clear()

        # Golden Rule Banner
        rules_banner = _card_frame("GoldCard")
        rb = QVBoxLayout(rules_banner)
        rb.setContentsMargins(12, 8, 12, 8)
        rb.setSpacing(2)
        rt = QLabel(t("dash.endgame.masters.banner_title"))
        rt.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
        rd = QLabel(t("dash.endgame.masters.banner_body"))
        rd.setWordWrap(True)
        rd.setStyleSheet("color:#D4DDF0;font-size:11px;background:transparent;")
        rb.addWidget(rt)
        rb.addWidget(rd)
        self.npcs_lay.addWidget(rules_banner)

        # Master Selector Row
        m_row = QHBoxLayout()
        m_row.setSpacing(8)
        for master in self._data.atlas_masters:
            is_sel = master.id == self._selected_master_id
            is_rec = master.id == self._rec.recommended_master
            star = "★ " if is_rec else ""
            btn = QPushButton(f"{star}{loc_text(master.name)}  ·  {loc_text(master.priority_badge)}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(34)
            border = master.accent if is_sel else "#2C354B"
            bg = "#212536" if is_sel else "#131823"
            fg = "#FFF3CE" if is_sel else "#C7D2E8"
            btn.setStyleSheet(
                f"QPushButton {{ border:1px solid {border}; border-bottom:3px solid {master.accent};"
                f" border-radius:6px; padding:4px 10px; background:{bg}; color:{fg}; font-size:11px;"
                f" font-weight:{'700' if is_sel else '600'}; }}"
                f" QPushButton:hover {{ background:#262C42; }}"
            )
            btn.clicked.connect(lambda _c=False, mid=master.id: self._select_master(mid))
            m_row.addWidget(btn, 1)
            self._master_btn_refs[master.id] = btn
        self.npcs_lay.addLayout(m_row)

        cur_master = next(
            (m for m in self._data.atlas_masters if m.id == self._selected_master_id),
            self._data.atlas_masters[0],
        )
        self._render_master_panel(cur_master)

        # Other Endgame NPCs Header + Category Filter Chips
        npc_hdr_row = QHBoxLayout()
        npc_hdr_row.setSpacing(6)
        nh = QLabel(t("dash.endgame.npcs.section_title"))
        nh.setStyleSheet("color:#F3CA63;font-size:13px;font-weight:700;background:transparent;")
        npc_hdr_row.addWidget(nh)
        npc_hdr_row.addStretch(1)
        for cat_key in ("all", "conquerors", "trade_craft", "league"):
            cb = QPushButton(t(f"dash.endgame.npcs.cat.{cat_key}"))
            cb.setObjectName("ChipButton")
            cb.setCheckable(True)
            cb.setChecked(self._npc_category == cat_key)
            cb.setFixedHeight(24)
            cb.clicked.connect(lambda _c=False, ck=cat_key: self._set_npc_category(ck))
            npc_hdr_row.addWidget(cb)
            self._npc_chip_refs[cat_key] = cb
        self.npcs_lay.addLayout(npc_hdr_row)

        # 2-Column NPC Grid
        npc_wrap = QWidget()
        npc_grid = QGridLayout(npc_wrap)
        npc_grid.setContentsMargins(0, 0, 0, 0)
        npc_grid.setSpacing(8)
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
        for idx, npc in enumerate(shown_npcs):
            nc = _card_frame("SurfaceCard")
            nl = QVBoxLayout(nc)
            nl.setContentsMargins(10, 8, 10, 8)
            nl.setSpacing(4)
            nhr = QHBoxLayout()
            nn = QLabel(npc.name)
            nn.setStyleSheet("color:#F3CA63;font-size:12px;font-weight:700;background:transparent;")
            nhr.addWidget(nn, 1)
            loc_p = QLabel(loc_text(npc.location))
            loc_p.setStyleSheet(_pill_style("#39445E", "#B8C4DC", "#141925"))
            nhr.addWidget(loc_p)
            nl.addLayout(nhr)

            nr = QLabel(loc_text(npc.role))
            nr.setWordWrap(True)
            nr.setStyleSheet("color:#8FB8FF;font-size:10px;font-weight:600;background:transparent;")
            nl.addWidget(nr)
            for b in loc_list(npc.bullets):
                bl = QLabel(f"• {b}")
                bl.setWordWrap(True)
                bl.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
                nl.addWidget(bl)
            if npc.jump == "exchange":
                jb = QPushButton(t("dash.endgame.btn_open_exchange"))
                jb.setObjectName("ChipButton")
                jb.setFixedHeight(23)
                jb.clicked.connect(self.open_exchange_subtab_requested.emit)
                nl.addWidget(jb, 0, Qt.AlignmentFlag.AlignLeft)
            elif npc.jump == "shop":
                jb = QPushButton(t("dash.endgame.btn_open_shop"))
                jb.setObjectName("ChipButton")
                jb.setFixedHeight(23)
                jb.clicked.connect(self.open_shop_tab_requested.emit)
                nl.addWidget(jb, 0, Qt.AlignmentFlag.AlignLeft)
            npc_grid.addWidget(nc, idx // 2, idx % 2)
        npc_grid.setColumnStretch(0, 1)
        npc_grid.setColumnStretch(1, 1)
        if shown_npcs:
            self.npcs_lay.addWidget(npc_wrap)

        self.npcs_lay.addStretch(1)

    def _render_master_panel(self, master: AtlasMasterGuide) -> None:
        outer = _card_frame("SurfaceCard")
        o_lay = QHBoxLayout(outer)
        o_lay.setContentsMargins(10, 9, 10, 9)
        o_lay.setSpacing(10)

        # Left: Interactive 4×3 Vaal Glyph Grid
        grid_col = QVBoxLayout()
        grid_col.setSpacing(5)
        gh = QLabel(f"{loc_text(master.name)} — {t('dash.endgame.masters.grid_hint')}")
        gh.setStyleSheet(f"color:{master.accent};font-size:11px;font-weight:700;background:transparent;")
        grid_col.addWidget(gh)

        glyph_grid = QGridLayout()
        glyph_grid.setSpacing(6)
        cur_glyph = next((g for g in master.glyphs if g.id == self._selected_glyph_id), master.glyphs[0])

        for g in master.glyphs:
            is_sel = g.id == cur_glyph.id
            star = "★ " if g.recommended else ""
            gb = QPushButton(f"T{g.row} · {star}{g.name}")
            gb.setCursor(Qt.CursorShape.PointingHandCursor)
            gb.setMinimumSize(145, 42)
            gb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if is_sel:
                g_qss = (
                    f"QPushButton {{ background:#2B1416; border:2px solid #F05252;"
                    f" border-radius:6px; color:#FFF3E0; font-size:10px; font-weight:700; padding:4px 6px; }}"
                )
            elif g.recommended:
                g_qss = (
                    f"QPushButton {{ background:#211F16; border:1px solid #B58E38;"
                    f" border-radius:6px; color:#F8D476; font-size:10px; font-weight:600; padding:4px 6px; }}"
                    f" QPushButton:hover {{ border-color:#F3CA63; background:#2B271A; }}"
                )
            else:
                g_qss = (
                    f"QPushButton {{ background:#161A24; border:1px solid #30394E;"
                    f" border-radius:6px; color:#C4CEE4; font-size:10px; font-weight:500; padding:4px 6px; }}"
                    f" QPushButton:hover {{ border-color:{master.accent}; background:#1F2536; }}"
                )
            gb.setStyleSheet(g_qss)
            gb.clicked.connect(lambda _c=False, gid=g.id: self._select_glyph(gid))
            glyph_grid.addWidget(gb, g.row - 1, g.col - 1)
            self._glyph_btn_refs[g.id] = gb

        grid_col.addLayout(glyph_grid)

        # Selected Glyph Inspector
        insp = _card_frame(
            "SurfaceCard",
            f"QFrame#SurfaceCard {{ background:#1B1618; border:1px solid #F05252; border-radius:6px; }}",
        )
        il = QVBoxLayout(insp)
        il.setContentsMargins(9, 7, 9, 7)
        il.setSpacing(3)
        it = QLabel(f"T{cur_glyph.row} · {cur_glyph.name}")
        it.setStyleSheet("color:#FFE0C2;font-size:12px;font-weight:700;background:transparent;")
        ie = QLabel(loc_text(cur_glyph.effect))
        ie.setWordWrap(True)
        ie.setStyleSheet("color:#E6ECF8;font-size:11px;background:transparent;")
        itip = QLabel(loc_text(cur_glyph.tip))
        itip.setWordWrap(True)
        itip.setStyleSheet("color:#F8D476;font-size:10px;font-weight:600;background:transparent;")
        il.addWidget(it)
        il.addWidget(ie)
        il.addWidget(itip)
        grid_col.addWidget(insp)
        o_lay.addLayout(grid_col, 3)

        # Right: Role + Unlock Questline + Recommended Loadouts
        info_col = QVBoxLayout()
        info_col.setSpacing(6)
        role_lbl = QLabel(loc_text(master.role))
        role_lbl.setWordWrap(True)
        role_lbl.setStyleSheet("color:#E6ECF8;font-size:11px;font-weight:600;background:transparent;")
        info_col.addWidget(role_lbl)

        shop_lbl = QLabel(loc_text(master.shop_note))
        shop_lbl.setWordWrap(True)
        shop_lbl.setStyleSheet(
            "color:#F5C878;font-size:10px;background:#201B12;border:1px solid #765B26;"
            "border-radius:5px;padding:5px 7px;"
        )
        info_col.addWidget(shop_lbl)

        q_hdr = QLabel(t("dash.endgame.masters.unlock_title"))
        q_hdr.setStyleSheet(f"color:{master.accent};font-size:11px;font-weight:700;background:transparent;")
        info_col.addWidget(q_hdr)
        for st in master.unlock_steps:
            sl = QLabel(f"<b style='color:#F3CA63;'>P{st.pt}:</b> {loc_text(st.text)}")
            sl.setWordWrap(True)
            sl.setStyleSheet("color:#CBD5E8;font-size:10px;background:transparent;")
            info_col.addWidget(sl)

        lo_hdr = QLabel(t("dash.endgame.masters.loadouts_title"))
        lo_hdr.setStyleSheet("color:#5CE09A;font-size:11px;font-weight:700;background:transparent;")
        info_col.addWidget(lo_hdr)
        for lo in master.loadouts:
            ll = QLabel(
                f"• <b style='color:#DCE4F5;'>{loc_text(lo.title)}:</b> "
                f"<span style='color:#F8D476;'>{' + '.join(lo.glyphs)}</span>"
            )
            ll.setWordWrap(True)
            ll.setStyleSheet("color:#C5CEE2;font-size:10px;background:transparent;")
            info_col.addWidget(ll)

        info_col.addStretch(1)
        o_lay.addLayout(info_col, 2)
        self.npcs_lay.addWidget(outer)

    # --- Sub-Tab 3: Rules, Waystone Table & Persistent Checklist ---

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

        # Left 1: Live Build Readiness Card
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

        # Left 2: Persistent Checklist Card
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

        # Right 1: Waystone Mods -> Revives & Tablet Slots Table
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

        # Right 2: 6 Fail-on-Death Maps Warning Banner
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

        # Right 3: 4 Quick Rule Cards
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

        # Right 4: 9 Pinnacle Bosses Summary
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

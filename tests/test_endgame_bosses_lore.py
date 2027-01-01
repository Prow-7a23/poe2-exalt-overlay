"""PoE 2 1.0 v1.69.0 Endgame Bosses, Lore & Interactive Visual Atlas Guides QA tests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QBoxLayout, QFrame

from poe2_exalt_overlay.endgame_pedia import (
    PEDIA_MASTER_IDS,
    PEDIA_MECHANIC_IDS,
    SHARED_ATLAS_MAP_IMAGE_IDS,
    SHARED_BOSS_IMAGE_IDS,
    clear_endgame_pedia_cache,
    load_endgame_pedia,
    loc_text,
    resolve_atlas_map_image_path,
    resolve_boss_image_path,
)
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.ui.endgame_visual_widgets import (
    ActivityLoreHeroCard,
    BossBattleShowcaseWidget,
    InteractiveAtlasAccessWidget,
    MasterDossierVisualPanel,
    MechanicDeepDiveSection,
    clear_visual_widget_pixmap_caches,
    load_boss_artwork_pixmap,
)
from poe2_exalt_overlay.ui.tabs.endgame_tab import EndgameTabWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _flush_qt_deletes(app: QApplication) -> None:
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_endgame_pedia_schema_v2_mechanics_bosses_and_masters() -> None:
    """Validate schema v2 completeness across all 8 mechanics and 3 Atlas masters."""
    _ensure_app()
    clear_endgame_pedia_cache()
    clear_visual_widget_pixmap_caches()
    pedia = load_endgame_pedia()

    assert tuple(pedia.mechanics.keys()) == PEDIA_MECHANIC_IDS
    assert len(pedia.mechanics) == 8
    assert tuple(pedia.masters.keys()) == PEDIA_MASTER_IDS
    assert len(pedia.masters) == 3

    # 1. All 8 mechanics: lore, deep dive, 4 atlas access nodes, >= 1 boss with valid PNG, >=4 abilities, >=1 drop
    for mech_id in PEDIA_MECHANIC_IDS:
        entry = pedia.mechanics[mech_id]
        for lang in ("tr", "en", "zh"):
            assert entry.lore_quote.get(lang, "").strip(), f"{mech_id}: missing lore_quote[{lang}]"
            assert entry.lore_story.get(lang, "").strip(), f"{mech_id}: missing lore_story[{lang}]"
            assert loc_text(entry.lore_quote, lang)
            assert loc_text(entry.lore_story, lang)
        assert loc_text(entry.lore_story, "tr") != loc_text(entry.lore_story, "en")

        assert len(entry.mechanic_deep_dive) >= 3, (
            f"{mech_id}: expected >= 3 mechanic_deep_dive items, got {len(entry.mechanic_deep_dive)}"
        )
        for idx, dd in enumerate(entry.mechanic_deep_dive):
            for lang in ("tr", "en", "zh"):
                assert dd.title.get(lang, "").strip(), f"{mech_id}.deep_dive[{idx}].title[{lang}] empty"
                assert dd.body.get(lang, "").strip(), f"{mech_id}.deep_dive[{idx}].body[{lang}] empty"
                assert dd.tag.get(lang, "").strip(), f"{mech_id}.deep_dive[{idx}].tag[{lang}] empty"

        assert len(entry.atlas_access_nodes) == 4, (
            f"{mech_id}: expected 4 atlas_access_nodes, got {len(entry.atlas_access_nodes)}"
        )
        for idx, node in enumerate(entry.atlas_access_nodes):
            assert node.step == idx + 1
            assert node.node_type
            assert node.color
            assert node.icon_id
            for lang in ("tr", "en", "zh"):
                assert node.label.get(lang, "").strip(), f"{mech_id}.atlas_access_nodes[{idx}].label[{lang}] empty"
                assert node.visual_clue.get(lang, "").strip(), (
                    f"{mech_id}.atlas_access_nodes[{idx}].visual_clue[{lang}] empty"
                )
                assert node.action.get(lang, "").strip(), f"{mech_id}.atlas_access_nodes[{idx}].action[{lang}] empty"

        assert len(entry.bosses) >= 1, f"{mech_id}: expected >= 1 boss"
        for boss in entry.bosses:
            assert boss.id
            assert boss.image_id
            img_path = resolve_boss_image_path(boss.image_id)
            assert img_path is not None and img_path.is_file() and img_path.stat().st_size > 0, (
                f"{mech_id}/{boss.id}: missing PNG for image_id={boss.image_id!r}"
            )
            qimg = QImage(str(img_path))
            assert not qimg.isNull(), f"{mech_id}/{boss.id}: null QImage for {img_path}"
            pm = load_boss_artwork_pixmap(boss.image_id)
            assert not pm.isNull(), f"{mech_id}/{boss.id}: null QPixmap for {boss.image_id}"

            assert len(boss.damage_types) >= 1
            for lang in ("tr", "en", "zh"):
                assert boss.name.get(lang, "").strip(), f"{boss.id}: missing name[{lang}]"
                assert boss.epithet.get(lang, "").strip(), f"{boss.id}: missing epithet[{lang}]"
                assert boss.arena.get(lang, "").strip(), f"{boss.id}: missing arena[{lang}]"
                assert boss.entry_requirement.get(lang, "").strip(), f"{boss.id}: missing entry_requirement[{lang}]"
                assert boss.difficulty_tiers.get(lang, "").strip(), f"{boss.id}: missing difficulty_tiers[{lang}]"
                assert boss.defenses_tip.get(lang, "").strip(), f"{boss.id}: missing defenses_tip[{lang}]"
                assert boss.lore.get(lang, "").strip(), f"{boss.id}: missing lore[{lang}]"
                assert boss.arena_layout_note.get(lang, "").strip(), f"{boss.id}: missing arena_layout_note[{lang}]"

            assert len(boss.abilities) >= 4, (
                f"{mech_id}/{boss.id}: expected >= 4 abilities, got {len(boss.abilities)}"
            )
            for ab_idx, ab in enumerate(boss.abilities):
                assert ab.danger in ("oneshot", "high", "hazard")
                for lang in ("tr", "en", "zh"):
                    assert ab.name.get(lang, "").strip(), f"{boss.id}.abilities[{ab_idx}].name[{lang}] empty"
                    assert ab.telegraph.get(lang, "").strip(), f"{boss.id}.abilities[{ab_idx}].telegraph[{lang}] empty"
                    assert ab.counterplay.get(lang, "").strip(), (
                        f"{boss.id}.abilities[{ab_idx}].counterplay[{lang}] empty"
                    )

            assert len(boss.signature_drops) >= 1, f"{mech_id}/{boss.id}: expected >= 1 signature_drop"
            for dr in boss.signature_drops:
                assert dr.icon_id
                assert dr.market_query.strip()
                for lang in ("tr", "en", "zh"):
                    assert dr.name.get(lang, "").strip(), f"{boss.id}.drop[{dr.icon_id}].name[{lang}] empty"

    # 2. All 3 masters: lore, >= 3 atlas_location_nodes, 4 player_benefits
    for master_id in ("doryani", "hilda", "jado"):
        m_enc = pedia.masters[master_id]
        for lang in ("tr", "en", "zh"):
            assert m_enc.lore_quote.get(lang, "").strip(), f"{master_id}: missing lore_quote[{lang}]"
            assert m_enc.lore_story.get(lang, "").strip(), f"{master_id}: missing lore_story[{lang}]"
        assert loc_text(m_enc.lore_story, "tr") != loc_text(m_enc.lore_story, "en")

        assert len(m_enc.atlas_location_nodes) >= 3, (
            f"{master_id}: expected >= 3 atlas_location_nodes, got {len(m_enc.atlas_location_nodes)}"
        )
        for idx, node in enumerate(m_enc.atlas_location_nodes):
            assert node.step == idx + 1
            for lang in ("tr", "en", "zh"):
                assert node.label.get(lang, "").strip()
                assert node.visual_clue.get(lang, "").strip()
                assert node.action.get(lang, "").strip()

        assert len(m_enc.player_benefits) == 4, (
            f"{master_id}: expected 4 player_benefits, got {len(m_enc.player_benefits)}"
        )
        for idx, bf in enumerate(m_enc.player_benefits):
            assert bf.category in ("crafting", "loot", "progression", "economy")
            for lang in ("tr", "en", "zh"):
                assert bf.badge.get(lang, "").strip(), f"{master_id}.player_benefits[{idx}].badge[{lang}] empty"
                assert bf.title.get(lang, "").strip(), f"{master_id}.player_benefits[{idx}].title[{lang}] empty"
                assert bf.desc.get(lang, "").strip(), f"{master_id}.player_benefits[{idx}].desc[{lang}] empty"


def test_resolve_boss_image_path_alias_and_traversal_safety() -> None:
    """Verify boss_kulemak alias resolution, all shared boss PNGs, and traversal rejection."""
    alias_path = resolve_boss_image_path("boss_kulemak")
    canonical_path = resolve_boss_image_path("boss_abyss_lich")
    assert alias_path is not None
    assert canonical_path is not None
    assert alias_path == canonical_path
    assert alias_path.name == "boss_abyss_lich.png"
    assert alias_path.is_file()

    # .png suffix normalization on alias
    assert resolve_boss_image_path("boss_kulemak.png") == canonical_path

    # All shared boss image IDs resolve to real PNGs
    for boss_img_id in SHARED_BOSS_IMAGE_IDS:
        resolved = resolve_boss_image_path(boss_img_id)
        assert resolved is not None and resolved.is_file(), f"Missing boss asset: {boss_img_id}"

    # Path traversal and invalid slug safety
    for bad_slug in (
        "../secret",
        "../../etc/passwd",
        "..\\secret",
        "sub/boss_xesht",
        "sub\\boss_xesht",
        "",
        "   ",
        ".png",
        "nonexistent_boss_xyz",
    ):
        assert resolve_boss_image_path(bad_slug) is None, f"Expected None for {bad_slug!r}"


def test_interactive_atlas_access_widget_step_selection() -> None:
    """Selecting steps 0..3 updates visual clue & action text and emits step_selected."""
    app = _ensure_app()
    set_language("tr")
    pedia = load_endgame_pedia()
    nodes = pedia.mechanics["core"].atlas_access_nodes
    assert len(nodes) == 4

    widget = InteractiveAtlasAccessWidget(nodes, accent="#F3CA63")
    widget.setStyleSheet(DARK_QSS)
    widget.resize(980, 420)
    widget.show()
    app.processEvents()

    emitted: list[int] = []
    widget.step_selected.connect(emitted.append)

    try:
        for step_idx in range(4):
            widget._step_btns[step_idx].click()
            app.processEvents()
            assert widget.selected_index() == step_idx
            assert emitted[-1] == step_idx
            node = nodes[step_idx]
            assert widget.clue_body_lbl.text() == loc_text(node.visual_clue, "tr")
            assert widget.action_body_lbl.text() == loc_text(node.action, "tr")
            assert widget.det_title_lbl.text() == loc_text(node.label, "tr")

        assert emitted == [0, 1, 2, 3]

        # Direct programmatic select_step also emits and updates canvas
        emitted.clear()
        widget.select_step(2)
        app.processEvents()
        assert emitted == [2]
        assert widget.map_canvas._selected_idx == 2
        assert widget.clue_body_lbl.text() == loc_text(nodes[2].visual_clue, "tr")
        assert not widget.grab().isNull()
    finally:
        widget.close()
        widget.deleteLater()
        _flush_qt_deletes(app)


def test_boss_battle_showcase_widget_switch_artwork_abilities_and_market() -> None:
    """Switch between Arbiter of Ash and Citadel Guardians on core, check art, abilities & market signal."""
    app = _ensure_app()
    set_language("tr")
    pedia = load_endgame_pedia()
    core_bosses = pedia.mechanics["core"].bosses
    assert len(core_bosses) >= 2

    widget = BossBattleShowcaseWidget(core_bosses, accent="#F3CA63")
    widget.setStyleSheet(DARK_QSS)
    widget.resize(1120, 760)
    widget.show()
    app.processEvents()

    market_hits: list[str] = []
    widget.market_search_requested.connect(market_hits.append)

    try:
        assert widget.selector_bar.isVisible()
        assert len(widget._selector_btns) == len(core_bosses)

        # Boss 0: Arbiter of Ash
        assert widget.selected_boss_index() == 0
        assert not widget.artwork_banner._pixmap.isNull()
        assert len(widget._ability_cards) == len(core_bosses[0].abilities)
        assert len(widget._ability_cards) >= 4
        assert len(widget._drop_market_btns) >= 1

        first_query = core_bosses[0].signature_drops[0].market_query
        assert first_query in widget._drop_market_btns
        widget._drop_market_btns[first_query].click()
        app.processEvents()
        assert market_hits == [first_query]

        # Switch to Boss 1: Citadel Guardians
        widget._selector_btns[1].click()
        app.processEvents()
        assert widget.selected_boss_index() == 1
        assert not widget.artwork_banner._pixmap.isNull()
        assert widget.artwork_banner._boss_name == loc_text(core_bosses[1].name, "tr")
        assert len(widget._ability_cards) == len(core_bosses[1].abilities)
        assert len(widget._ability_cards) >= 4

        second_query = core_bosses[1].signature_drops[0].market_query
        assert second_query in widget._drop_market_btns
        market_hits.clear()
        widget._drop_market_btns[second_query].click()
        app.processEvents()
        assert market_hits == [second_query]

        # Switch back to Boss 0 programmatically
        widget.select_boss(0)
        app.processEvents()
        assert widget.selected_boss_index() == 0
        assert not widget.artwork_banner._pixmap.isNull()
        assert not widget.grab().isNull()
    finally:
        widget.close()
        widget.deleteLater()
        _flush_qt_deletes(app)


def test_activity_lore_hero_card_jump_to_bosses_switches_endgame_tab(tmp_path: Path) -> None:
    """Clicking ActivityLoreHeroCard CTA switches EndgameTabWidget inner stack to index 3 (Bosslar & Savaş)."""
    app = _ensure_app()
    set_language("tr")

    tab = EndgameTabWidget(checklist_path=tmp_path / "chk.json")
    tab.setStyleSheet(DARK_QSS)
    tab.resize(1380, 860)
    tab.show()
    app.processEvents()

    try:
        # Core -> inner sub-tab 1 (Rehber & Öneriler)
        tab.set_sub_tab(0)
        tab.set_atlas_inner_tab(1)
        app.processEvents()
        assert tab.atlas_inner_stack.currentIndex() == 1

        hero_cards = tab.atlas_guide_inner.findChildren(ActivityLoreHeroCard)
        assert len(hero_cards) == 1
        hero = hero_cards[0]
        assert hero.boss_cta_btn.isVisible()

        jump_hits: list[int] = []
        hero.jump_to_bosses.connect(lambda: jump_hits.append(1))

        hero.boss_cta_btn.click()
        app.processEvents()

        assert jump_hits == [1]
        assert tab.atlas_inner_stack.currentIndex() == 3
        assert tab.atlas_inner_btns[3].text().replace("&&", "&") == "Bosslar & Savaş"
        assert tab._atlas_boss_showcase is not None
        assert not tab._atlas_boss_showcase.artwork_banner._pixmap.isNull()
    finally:
        tab.close()
        tab.deleteLater()
        _flush_qt_deletes(app)


def test_master_dossier_visual_panel_all_masters_and_trilingual_retranslate() -> None:
    """MasterDossierVisualPanel renders for doryani/hilda/jado and retranslate_ui updates across tr/en/zh."""
    app = _ensure_app()
    set_language("tr")
    pedia = load_endgame_pedia()

    accents = {"doryani": "#5EC4E8", "hilda": "#F3CA63", "jado": "#5CE09A"}
    for master_id in ("doryani", "hilda", "jado"):
        m_pedia = pedia.masters[master_id]
        panel = MasterDossierVisualPanel(m_pedia, master_id=master_id, accent=accents[master_id])
        panel.setStyleSheet(DARK_QSS)
        panel.resize(1040, 760)
        panel.show()
        app.processEvents()

        try:
            assert panel.lore_card.isVisible()
            assert panel.location_map.isVisible()
            assert len(panel._benefit_cards) == 4
            benefit_frames = [
                f for f in panel.findChildren(QFrame) if f.objectName() == "MasterBenefitCard"
            ]
            assert len(benefit_frames) == 4

            captured_stories: dict[str, str] = {}
            captured_titles: dict[str, str] = {}
            for lang in ("tr", "en", "zh"):
                set_language(lang)
                panel.retranslate_ui()
                app.processEvents()
                story = panel.lore_story_lbl.text().strip()
                title = panel.lore_title_lbl.text().strip()
                assert story == loc_text(m_pedia.lore_story, lang).strip()
                assert title
                assert panel.benefits_title_lbl.text().strip()
                assert panel.location_map.clue_body_lbl.text().strip() == loc_text(
                    m_pedia.atlas_location_nodes[0].visual_clue, lang
                ).strip()
                captured_stories[lang] = story
                captured_titles[lang] = title

            # Distinct translations across tr / en / zh
            assert captured_stories["tr"] != captured_stories["en"]
            assert captured_stories["en"] != captured_stories["zh"]
            assert captured_titles["tr"] != captured_titles["en"]
            assert not panel.grab().isNull()
        finally:
            panel.close()
            panel.deleteLater()
            _flush_qt_deletes(app)

    set_language("tr")


def test_responsive_narrow_and_wide_resize_without_exceptions(tmp_path: Path) -> None:
    """Verify narrow (760x640) and wide (1380x860) resizes across all new widgets & EndgameTabWidget."""
    app = _ensure_app()
    set_language("tr")
    pedia = load_endgame_pedia()

    # 1. Standalone visual widgets narrow <-> wide reflow checks
    core_entry = pedia.mechanics["core"]
    hero = ActivityLoreHeroCard(core_entry, accent="#F3CA63")
    deep = MechanicDeepDiveSection(core_entry.mechanic_deep_dive, accent="#F3CA63")
    access = InteractiveAtlasAccessWidget(core_entry.atlas_access_nodes, accent="#F3CA63")
    boss = BossBattleShowcaseWidget(core_entry.bosses, accent="#F3CA63")
    master = MasterDossierVisualPanel(pedia.masters["doryani"], master_id="doryani", accent="#5EC4E8")

    standalone_widgets = (hero, deep, access, boss, master)
    try:
        for w in standalone_widgets:
            w.setStyleSheet(DARK_QSS)
            w.show()
            for size in ((760, 640), (1380, 860), (760, 640)):
                w.resize(*size)
                app.processEvents()
                assert not w.grab().isNull()

        # Verify explicit responsive direction/column transitions
        boss.apply_responsive_width(720)
        assert boss._hero_box.direction() == QBoxLayout.Direction.TopToBottom
        assert boss._ability_cols == 1
        boss.apply_responsive_width(1280)
        assert boss._hero_box.direction() == QBoxLayout.Direction.LeftToRight
        assert boss._ability_cols == 2

        deep.apply_responsive_width(700)
        assert deep._cols == 1
        deep.apply_responsive_width(1200)
        assert deep._cols == 2

        master.apply_responsive_width(700)
        assert master._benefit_cols == 1
        master.apply_responsive_width(1200)
        assert master._benefit_cols == 2
    finally:
        for w in standalone_widgets:
            w.close()
            w.deleteLater()
        _flush_qt_deletes(app)

    # 2. Full EndgameTabWidget narrow (760x640) & wide (1380x860) resize across Guide, Bosses & Masters
    tab = EndgameTabWidget(checklist_path=tmp_path / "resp_chk.json")
    tab.setStyleSheet(DARK_QSS)
    tab.show()
    try:
        for width, height in ((760, 640), (1380, 860)):
            tab.resize(width, height)
            app.processEvents()

            # Core -> Guide & Recommendations (Lore + Access Map + Deep Dive)
            tab.set_sub_tab(0)
            tab.set_atlas_inner_tab(1)
            app.processEvents()
            assert not tab.grab().isNull()

            # Core -> Bosses & Combat
            tab.set_atlas_inner_tab(3)
            app.processEvents()
            assert not tab.grab().isNull()

            # Breach -> Bosses & Combat (Xesht)
            tab.set_sub_tab(2)
            tab.set_atlas_inner_tab(3)
            app.processEvents()
            assert not tab.grab().isNull()

            # Atlas Masters -> Doryani -> Encounter/Lore sub-tab
            tab.set_sub_tab(8)
            tab.set_master_inner_tab(1)
            app.processEvents()
            assert tab._master_dossier_panel is not None
            assert not tab.grab().isNull()
    finally:
        tab.close()
        tab.deleteLater()
        _flush_qt_deletes(app)


def test_atlas_maps_and_boss_videos() -> None:
    """Validate real atlas map & boss PNGs (>30 KB), distinct YouTube URLs, and Abyss 3-boss roster."""
    pedia = load_endgame_pedia()
    items_dir = Path(__file__).resolve().parents[1] / "poe2_exalt_overlay" / "assets" / "endgame_items"

    for mech_id, entry in pedia.mechanics.items():
        assert entry.atlas_map_image_id, f"{mech_id} missing atlas_map_image_id"
        assert entry.atlas_map_image_id in SHARED_ATLAS_MAP_IMAGE_IDS
        map_path = resolve_atlas_map_image_path(entry.atlas_map_image_id)
        assert map_path is not None and map_path.is_file() and map_path.stat().st_size > 30_000, (
            f"{mech_id}: missing or too-small map image for atlas_map_image_id={entry.atlas_map_image_id}"
        )

    video_urls: list[str] = []
    for mech_id, entry in pedia.mechanics.items():
        for boss in entry.bosses:
            boss_path = resolve_boss_image_path(boss.image_id)
            assert boss_path is not None and boss_path.is_file() and boss_path.stat().st_size > 30_000, (
                f"{mech_id}/{boss.id}: missing or too-small boss image {boss.image_id}"
            )
            assert boss.video_url, f"{mech_id}/{boss.id}: missing video_url"
            assert boss.video_url.startswith("https://www.youtube.com/watch?v=")
            video_urls.append(boss.video_url)
            if boss.entry_key_icon_id:
                assert (items_dir / f"{boss.entry_key_icon_id}.png").is_file(), (
                    f"{mech_id}/{boss.id}: invalid entry_key_icon_id={boss.entry_key_icon_id}"
                )
            for dr in boss.signature_drops:
                if dr.icon_id:
                    assert (items_dir / f"{dr.icon_id}.png").is_file(), (
                        f"{mech_id}/{boss.id}: invalid drop icon_id={dr.icon_id}"
                    )

    assert len(video_urls) == 11
    assert len(set(video_urls)) == 11, "Every boss should have its own distinct YouTube boss fight video URL"

    abyss_boss_ids = {b.id for b in pedia.mechanics["abyss"].bosses}
    assert "tasgul" in abyss_boss_ids
    assert "vandroth" in abyss_boss_ids
    assert any("kulemak" in b.id.lower() or "lich" in b.id.lower() for b in pedia.mechanics["abyss"].bosses)



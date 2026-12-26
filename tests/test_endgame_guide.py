"""PoE 2 1.0 Oyun Sonu (Endgame) veri bütünlüğü, Build DNA öneri ve UI smoke testleri."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.build_profile import BuildProfile
from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.endgame_guide import (
    clear_endgame_cache,
    load_endgame_checklist,
    load_endgame_guide,
    loc_list,
    loc_text,
    recommend_endgame_for_build,
    save_endgame_checklist,
)
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.tabs.endgame_tab import EndgameTabWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25"
)


def test_endgame_guide_json_completeness_and_trilingual_parity() -> None:
    clear_endgame_cache()
    data = load_endgame_guide()

    assert [tr.id for tr in data.atlas_trees] == [
        "core",
        "breach",
        "expedition",
        "delirium",
        "ritual",
        "abyss",
        "temple",
    ]
    assert [f.id for f in data.abyss_factions] == ["amanamu", "kurgal", "ulaman", "anarchy"]
    assert [m.id for m in data.atlas_masters] == ["doryani", "hilda", "jado"]
    assert len(data.endgame_npcs) == 10
    assert len(data.waystone_table) == 7
    assert len(data.pinnacle_bosses) == 9
    assert len(data.fail_on_death_maps) == 6
    assert len(data.checklist_items) >= 12

    for master in data.atlas_masters:
        assert len(master.glyphs) == 12
        coords = {(g.row, g.col) for g in master.glyphs}
        assert coords == {(r, c) for r in range(1, 5) for c in range(1, 4)}
        assert len(master.unlock_steps) == 4
        for lang in ("tr", "en", "zh"):
            assert loc_text(master.name, lang)
            assert loc_text(master.role, lang)
            for g in master.glyphs:
                assert loc_text(g.effect, lang)
                assert loc_text(g.tip, lang)

    for tr in data.atlas_trees:
        for lang in ("tr", "en", "zh"):
            assert loc_text(tr.name, lang)
            assert loc_text(tr.summary, lang)
            assert loc_text(tr.how_to_earn, lang)
            assert len(loc_list(tr.traps, lang)) >= 2

    for fac in data.abyss_factions:
        for lang in ("tr", "en", "zh"):
            assert loc_text(fac.name, lang)
            assert loc_text(fac.lichborn, lang)
            assert loc_text(fac.chest, lang)
            assert loc_text(fac.mod_pool, lang)

    for item in data.checklist_items:
        for lang in ("tr", "en", "zh"):
            assert loc_text(item.text, lang)


def test_endgame_recommendations_by_build_dna_and_goals() -> None:
    empty_rec = recommend_endgame_for_build(None, "build_auto")
    assert empty_rec.has_build_dna is False
    assert "core" in empty_rec.recommended_trees
    assert empty_rec.mapping_abyss_faction == "ulaman"
    assert empty_rec.recommended_master == "doryani"

    lightning_attack = BuildProfile(
        level=80,
        damage_types=["lightning"],
        playstyle_tags=["attack", "projectile"],
        defence_layers=["evasion"],
        fire_res=75,
        cold_res=60,
        lightning_res=75,
        chaos_res=20,
        spirit_total=100,
        spirit_reserved=120,
    )
    rec_la = recommend_endgame_for_build(lightning_attack, "build_auto")
    assert rec_la.crafting_abyss_faction == "ulaman"
    assert rec_la.mapping_abyss_faction == "ulaman"
    assert "breach" in rec_la.recommended_trees
    assert rec_la.recommended_master == "hilda"  # lv < 84 climb
    by_id = {c["id"]: c["status"] for c in rec_la.readiness_checks}
    assert by_id["ele_res"] == "fail"
    assert by_id["chaos_res"] == "warn"
    assert by_id["spirit"] == "fail"

    fire_minion = BuildProfile(
        level=91,
        damage_types=["fire", "chaos"],
        playstyle_tags=["minion"],
        defence_layers=["armour"],
        fire_res=75,
        cold_res=75,
        lightning_res=75,
        chaos_res=55,
        spirit_total=200,
        spirit_reserved=160,
    )
    rec_fm = recommend_endgame_for_build(fire_minion, "build_auto")
    assert rec_fm.crafting_abyss_faction == "amanamu"
    assert rec_fm.mapping_abyss_faction == "amanamu"
    assert "abyss" in rec_fm.recommended_trees
    fm_checks = {c["id"]: c["status"] for c in rec_fm.readiness_checks}
    assert fm_checks["ele_res"] == "ok"
    assert fm_checks["chaos_res"] == "ok"
    assert fm_checks["spirit"] == "ok"
    assert fm_checks["level"] == "ok"

    cold_es_spell = BuildProfile(
        level=88,
        damage_types=["cold"],
        playstyle_tags=["spell", "crit"],
        defence_layers=["es"],
    )
    rec_ces = recommend_endgame_for_build(cold_es_spell, "build_auto")
    assert rec_ces.crafting_abyss_faction == "kurgal"
    assert "delirium" in rec_ces.recommended_trees

    assert recommend_endgame_for_build(None, "currency_fast").mapping_abyss_faction == "amanamu"
    assert recommend_endgame_for_build(None, "currency_fast").recommended_master == "jado"
    assert recommend_endgame_for_build(None, "boss_rush").recommended_master == "hilda"
    assert recommend_endgame_for_build(None, "xp_safe").mapping_abyss_faction == "ulaman"
    assert recommend_endgame_for_build(None, "xp_safe").recommended_master == "doryani"


def test_endgame_checklist_roundtrip(tmp_path: Path) -> None:
    store = tmp_path / "endgame_checklist.json"
    assert load_endgame_checklist(store) == set()
    save_endgame_checklist({"fix_ele_res_60", "doryani_stitch"}, store)
    assert load_endgame_checklist(store) == {"fix_ele_res_60", "doryani_stitch"}
    save_endgame_checklist(set(), store)
    assert load_endgame_checklist(store) == set()


def test_endgame_tab_ui_smoke_signals_and_previews(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    set_language("tr")
    chk_path = tmp_path / "chk.json"
    profile = BuildProfile(
        level=86,
        damage_types=["lightning"],
        playstyle_tags=["attack", "melee"],
        defence_layers=["evasion"],
        fire_res=75,
        cold_res=68,
        lightning_res=75,
        chaos_res=15,
        spirit_total=120,
        spirit_reserved=100,
    )
    tab = EndgameTabWidget(checklist_path=chk_path)
    tab.setStyleSheet(DARK_QSS)
    tab.resize(1180, 680)
    tab.set_build_profile(profile)
    tab.show()
    app.processEvents()

    try:
        # Cross-tab signals
        cs_hits: list[tuple[str, str]] = []
        mkt_hits: list[str] = []
        ex_hits: list[int] = []
        shop_hits: list[int] = []
        tab.open_cheatsheet_requested.connect(lambda sec, q: cs_hits.append((sec, q)))
        tab.open_market_search_requested.connect(mkt_hits.append)
        tab.open_exchange_subtab_requested.connect(lambda: ex_hits.append(1))
        tab.open_shop_tab_requested.connect(lambda: shop_hits.append(1))

        tab.boss_guide_btn.click()
        assert cs_hits[-1] == ("bosses", "")

        # Sub-tab 0: Atlas trees
        tab.set_sub_tab(0)
        app.processEvents()
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_atlas_preview.png"))
        assert len(tab._tree_btn_refs) == 7
        tab._select_tree("breach")
        app.processEvents()
        tab._select_tree("abyss")
        app.processEvents()

        # Sub-tab 1: Abyss & Temple
        tab.set_sub_tab(1)
        app.processEvents()
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_abyss_preview.png"))

        # Sub-tab 2: Atlas Masters (4x3 grid) & NPCs
        tab.set_sub_tab(2)
        app.processEvents()
        assert len(tab._master_btn_refs) == 3
        assert len(tab._glyph_btn_refs) == 12
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_masters_preview.png"))
        tab._select_master("hilda")
        app.processEvents()
        assert "mighty_prey" in tab._glyph_btn_refs
        tab._select_master("jado")
        app.processEvents()
        assert "partial_translations" in tab._glyph_btn_refs
        tab._select_master("doryani")
        app.processEvents()

        # Sub-tab 3: Checklist persistence & progress
        tab.set_sub_tab(3)
        app.processEvents()
        tab._checkbox_refs["doryani_stitch"].setChecked(True)
        tab._checkbox_refs["fix_ele_res_60"].setChecked(True)
        app.processEvents()
        assert load_endgame_checklist(chk_path) == {"doryani_stitch", "fix_ele_res_60"}
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_checklist_preview.png"))

        # Live search filtering
        tab.search_edit.setText("Amanamu")
        app.processEvents()
        assert "Abyss" in tab.sub_btns[1].text()
        tab.search_edit.setText("")
        app.processEvents()

        # Language switch TR -> EN -> ZH -> TR
        for lang in ("en", "zh", "tr"):
            set_language(lang)
            tab.retranslate_ui()
            app.processEvents()
        assert tab.sub_btns[0].text().startswith("Atlas")

        # Dashboard integration + compact height guardrail
        dash = DashboardWindow(AppConfig(language="tr"))
        dash.setStyleSheet(DARK_QSS)
        dash.resize(1240, 760)
        try:
            assert dash.tabs.count() == 12
            assert dash.tabs.tabText(8) == "Oyun Sonu"
            assert dash.minimumSizeHint().height() <= 660
            dash.open_endgame_tab(2)
            assert dash.tabs.currentIndex() == 8
            assert dash.endgame_tab.sub_stack.currentIndex() == 2
        finally:
            dash.close()
    finally:
        tab.close()
        set_language("tr")

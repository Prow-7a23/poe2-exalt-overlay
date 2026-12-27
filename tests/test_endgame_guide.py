"""PoE 2 1.0 Oyun Sonu (Endgame) veri bütünlüğü, Atlas haritası, Conquerors API ve UI testleri."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QPushButton

from poe2_exalt_overlay.atlas_tree_map import (
    ATLAS_TREE_ORDER,
    find_nearest_atlas_node,
    is_connected_atlas_path,
    load_atlas_tree_map,
    match_recommended_node_ids,
    reset_atlas_tree_map_cache,
    search_atlas_nodes,
    shortest_atlas_path_to_node,
)
from poe2_exalt_overlay.build_profile import BuildProfile
from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.conquerors_client import (
    CONQUERORS_DEFAULT_LEAGUE,
    ConquerorsClient,
    build_castles_api_url,
    filter_castles,
    parse_castles_payload,
    resolve_conquerors_league,
)
from poe2_exalt_overlay.endgame_guide import (
    MAX_MASTER_POINTS,
    clear_endgame_cache,
    load_atlas_tree_guides,
    load_endgame_checklist,
    load_endgame_guide,
    load_master_allocations,
    loc_list,
    loc_text,
    master_allocations_store_path,
    recommend_choice_option,
    recommend_endgame_for_build,
    recommend_preset_for_tree,
    save_endgame_checklist,
    save_master_allocations,
)
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.ui.atlas_tree_canvas import (
    AtlasTreeCanvas,
    clear_atlas_art_cache,
    get_atlas_bg_pixmap,
    get_atlas_btn_pixmap,
    get_atlas_frame_pixmap,
    get_atlas_skill_icon_pair,
    get_atlas_start_pixmap,
)
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.master_stone_tablet import (
    MasterStoneTabletWidget,
    _GlyphTileButton,
    _MasterCrestTabButton,
    _MasterLoadoutCard,
    get_glyph_state_pixmaps,
    resolve_loadout_glyph_ids,
)
from poe2_exalt_overlay.ui.tabs.endgame_tab import EndgameTabWidget
from poe2_exalt_overlay.ui.theme import DARK_QSS

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25"
)


def _sample_castles_payload(count: int = 100) -> dict:
    factions = ("Maraketh", "Ezomyte", "Karui")
    data: list[dict] = []
    idx = 0
    for row in range(10):
        for col in range(10):
            if idx >= count:
                break
            bx = -18 + col * 4
            by = 2 + row * 2
            if col < 4 and row < 7:
                fac = "Maraketh"
            elif col >= 6 or (col >= 4 and row < 4):
                fac = "Ezomyte"
            else:
                fac = "Karui"
            adj: list[int] = []
            if col > 0:
                adj.append(idx - 1)
            if col < 9:
                adj.append(idx + 1)
            if row > 0:
                adj.append(idx - 10)
            if row < 9:
                adj.append(idx + 10)
            flags: dict[str, bool] = {}
            if idx in (13, 34, 65):
                flags["UnderAttack"] = True
            if idx in (44, 55):
                flags["BloodMoon"] = True
            if idx in (72,):
                flags["Destroyed"] = True
            data.append(
                {
                    "index": idx,
                    "block_x": bx,
                    "block_y": by,
                    "faction": fac,
                    "account": f"Exile#{1000 + idx}" if idx % 3 == 0 else None,
                    "captured": "2026-12-26T20:00:00Z",
                    "relative_strength": round(0.2 + ((idx * 17) % 80) / 100.0, 2),
                    "commanders": 1 + (idx % 9),
                    "adjacent_castle_indices": adj,
                    "flags": flags,
                }
            )
            idx += 1
    assert len({d["faction"] for d in data}) == len(factions)
    return {"data": data, "meta": {"last_update": "2026-12-26T23:55:00Z"}}


def test_pure_python_endgame_modules_have_no_qt_imports() -> None:
    code = (
        "import sys\n"
        "import poe2_exalt_overlay.atlas_tree_map\n"
        "import poe2_exalt_overlay.conquerors_client\n"
        "import poe2_exalt_overlay.endgame_guide\n"
        "qt = [m for m in sys.modules if m.startswith('PySide6') or m.startswith('shiboken6')]\n"
        "assert not qt, f'Unexpected Qt imports: {qt}'\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_atlas_tree_map_and_helpers(monkeypatch) -> None:
    reset_atlas_tree_map_cache()
    amap = load_atlas_tree_map()
    assert list(amap.trees.keys()) == list(ATLAS_TREE_ORDER)

    expected_counts = {
        "core": 337,
        "breach": 33,
        "expedition": 25,
        "delirium": 32,
        "ritual": 37,
        "abyss": 36,
        "temple": 37,
    }
    for tid, count in expected_counts.items():
        tree = amap.trees[tid]
        assert len(tree.nodes) == count, f"{tid}: {len(tree.nodes)} != {count}"
        assert tree.start_id in tree.nodes
        assert tree.start_label.startswith("Atlas ")
        assert tree.start_label.endswith("Start")
        for nd in tree.nodes.values():
            for st in nd.stats:
                assert "[" not in st or "|" not in st, f"Raw PoE2DB bracket left in stat: {st!r}"

    # Match recommended nodes, nearest lookup, and stat/name search
    ritual = amap.trees["ritual"]
    start_node = ritual.nodes[ritual.start_id]
    nearest = find_nearest_atlas_node(ritual, start_node.x + 5, start_node.y - 5, max_dist=50.0)
    assert nearest is not None and nearest.node_id == start_node.node_id
    assert search_atlas_nodes(ritual, "Ritual")

    sample_notable = next(n for n in ritual.nodes.values() if n.kind in ("notable", "keystone") and len(n.name) >= 5)
    assert sample_notable.node_id in match_recommended_node_ids(ritual, [f"Pick {sample_notable.name} first"])

    # PermissionError resilience on hot data lookup
    def _deny(_name: str):
        raise PermissionError("simulated denied hot data")

    monkeypatch.setattr("poe2_exalt_overlay.atlas_tree_map.resolve_data_file", _deny)
    reset_atlas_tree_map_cache()
    fallback_map = load_atlas_tree_map()
    assert len(fallback_map.trees) == 7
    reset_atlas_tree_map_cache()


def test_conquerors_client_parser_filters_and_cache() -> None:
    assert resolve_conquerors_league("Standard") == CONQUERORS_DEFAULT_LEAGUE
    assert resolve_conquerors_league("HC Conquerors of Wraeclast") == "HC Conquerors of Wraeclast"
    assert build_castles_api_url("Standard").endswith("Conquerors%20of%20Wraeclast")

    payload = _sample_castles_payload(100)
    snap = parse_castles_payload(payload, league="Standard")
    assert snap.error is None
    assert len(snap.castles) == 100
    assert snap.last_update == "2026-12-26T23:55:00Z"
    assert snap.under_attack_count == 3
    assert snap.blood_moon_count == 2
    assert snap.destroyed_count == 1
    assert sum(snap.faction_counts.values()) == 100
    assert len(filter_castles(snap, status="under_attack")) == 3
    assert len(filter_castles(snap, status="blood_moon")) == 2
    assert len(filter_castles(snap, status="destroyed")) == 1
    assert len(filter_castles(snap, status="frontline")) > 0
    assert len(filter_castles(snap, faction="Maraketh")) == snap.faction_counts["Maraketh"]
    assert len(filter_castles(snap, search="#13")) == 1

    calls = {"n": 0}
    fail_mode = {"on": False}

    def _handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if fail_mode["on"]:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(200, json=payload)

    http = httpx.Client(transport=httpx.MockTransport(_handler))
    client = ConquerorsClient(http_client=http)
    try:
        s1 = client.fetch_castles("Conquerors of Wraeclast")
        s2 = client.fetch_castles("Conquerors of Wraeclast")
        assert calls["n"] == 1
        assert len(s1.castles) == 100 and len(s2.castles) == 100

        fail_mode["on"] = True
        client._cache.clear()
        s_err = client.fetch_castles("Conquerors of Wraeclast", force=True)
        assert s_err.error is not None
        assert len(s_err.castles) == 0
    finally:
        http.close()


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
        assert tr.start_label.startswith("Atlas ")
        for lang in ("tr", "en", "zh"):
            assert loc_text(tr.name, lang)
            assert loc_text(tr.summary, lang)
            assert loc_text(tr.how_to_earn, lang)
            assert len(loc_list(tr.traps, lang)) >= 2

    assert len(data.temple_guide.unlock_steps) == 3
    assert len(data.temple_guide.rooms) == 5
    assert len(data.temple_guide.key_notables) == 5
    for lang in ("tr", "en", "zh"):
        for step in data.temple_guide.unlock_steps:
            assert loc_text(step.title, lang)
            assert loc_text(step.desc, lang)
        for rm in data.temple_guide.rooms:
            assert rm.name
            assert loc_text(rm.tier, lang)
            assert loc_text(rm.desc, lang)

    assert len(data.conquerors_guide.factions) == 3
    assert len(data.conquerors_guide.loop_steps) == 4
    for lang in ("tr", "en", "zh"):
        assert loc_text(data.conquerors_guide.title, lang)
        assert len(data.conquerors_guide.loop_steps) == 4
        assert len(loc_list(data.conquerors_guide.tips, lang)) == 4
        for cf in data.conquerors_guide.factions:
            assert loc_text(cf.stronghold, lang)
            assert loc_text(cf.scaling, lang)
            assert loc_text(cf.signature_troops, lang)
            assert loc_text(cf.counter_tip, lang)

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
    assert rec_la.recommended_master == "hilda"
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
    tab.resize(1220, 700)
    tab.set_build_profile(profile)
    tab.show()
    app.processEvents()

    try:
        assert len(tab.sub_btns) == 6
        assert tab.sub_btns[1].text() == "Abyss"
        assert "Temple" in tab.sub_btns[2].text()
        assert "Conquerors" in tab.sub_btns[3].text()

        # Cross-tab signals
        cs_hits: list[tuple[str, str]] = []
        mkt_hits: list[str] = []
        ex_hits: list[int] = []
        shop_hits: list[int] = []
        url_hits: list[str] = []
        conq_hits: list[bool] = []
        tab.open_cheatsheet_requested.connect(lambda sec, q: cs_hits.append((sec, q)))
        tab.open_market_search_requested.connect(mkt_hits.append)
        tab.open_exchange_subtab_requested.connect(lambda: ex_hits.append(1))
        tab.open_shop_tab_requested.connect(lambda: shop_hits.append(1))
        tab.open_url_requested.connect(url_hits.append)
        tab.conquerors_refresh_requested.connect(conq_hits.append)

        tab.boss_guide_btn.click()
        assert cs_hits[-1] == ("bosses", "")

        # Sub-tab 0: Atlas trees (Single Ritual + All 7 Overview + Node click + Emblems)
        tab.set_sub_tab(0)
        assert len(tab._tree_btn_refs) == 7
        for tid, btn in tab._tree_btn_refs.items():
            assert not btn.icon().isNull(), f"Missing emblem icon on {tid}"
        tab._select_tree("ritual")
        app.processEvents()
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_atlas_preview.png"))

        tab.atlas_view_all_btn.click()
        app.processEvents()
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_atlas_all7_preview.png"))

        tab.atlas_view_single_btn.click()
        tab._select_tree("abyss")
        app.processEvents()

        # Sub-tab 1: Dedicated Abyss
        tab.set_sub_tab(1)
        app.processEvents()
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_abyss_preview.png"))

        # Sub-tab 2: Dedicated Vaal Temple + Notable jump back to Atlas tree
        tab.set_sub_tab(2)
        app.processEvents()
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_temple_preview.png"))
        temple_notable = load_endgame_guide().temple_guide.key_notables[0]
        tab.focus_atlas_node("temple", temple_notable)
        app.processEvents()
        assert tab.sub_stack.currentIndex() == 0
        assert tab._selected_tree_id == "temple"

        # Sub-tab 3: Conquerors (Live War Map) with realistic 100-castle snapshot
        tab.set_sub_tab(3)
        snap = parse_castles_payload(_sample_castles_payload(100), league="Conquerors of Wraeclast")
        tab.set_conquerors_snapshot(snap)
        tab._on_castle_selected(13)
        tab.conq_refresh_btn.click()
        assert conq_hits[-1] is True
        tab.conq_poe2db_btn.click()
        assert "Conquerors_of_Wraeclast" in url_hits[-1]
        app.processEvents()
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_conquerors_preview.png"))
        tab.conq_search_edit.setText("13")
        app.processEvents()
        tab.conq_search_edit.setText("")
        app.processEvents()

        # Sub-tab 4: Atlas Masters (4x3 grid) & NPCs
        tab.set_sub_tab(4)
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

        # Sub-tab 5: Rules & Checklist persistence
        tab.set_sub_tab(5)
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
            assert dash.tabs.count() == 6
            assert dash.tabs.tabText(3) == "Oyun Sonu · Ascendancy"
            assert dash._end_asc_btns["endgame"].text() == "Oyun Sonu"
            assert dash.minimumSizeHint().height() <= 660
            dash.open_endgame_tab(2)
            assert dash.tabs.currentIndex() == 3
            assert dash._end_asc_stack.currentIndex() == 0
            assert dash.endgame_tab.sub_stack.currentIndex() == 2
            dash.open_endgame_tab(4)
            assert dash.endgame_tab.sub_stack.currentIndex() == 4
            dash.set_conquerors_snapshot(snap)
            assert len(dash.endgame_tab.castle_canvas._snapshot.castles) == 100
        finally:
            dash.close()
    finally:
        tab.close()
        set_language("tr")


def test_atlas_choice_nodes_decision_guides_and_connected_presets(monkeypatch) -> None:
    reset_atlas_tree_map_cache()
    clear_endgame_cache()
    amap = load_atlas_tree_map()
    guides = load_atlas_tree_guides()
    assert set(guides.keys()) == set(ATLAS_TREE_ORDER)

    expected_choice_counts = {
        "core": 27,
        "breach": 4,
        "expedition": 6,
        "delirium": 1,
        "ritual": 2,
        "abyss": 3,
        "temple": 1,
    }

    # Verify Vile Treasures (25524) exact 1/2/3 in-game sub-options
    abyss_tree = amap.trees["abyss"]
    vile = abyss_tree.nodes[25524]
    assert vile.is_choice is True
    assert [(c.index, c.label) for c in vile.choices] == [
        (1, "Abyssal Eyes"),
        (2, "Omens"),
        (3, "Lineage Supports"),
    ]
    assert 25524 in search_atlas_nodes(abyss_tree, "Abyssal Eyes")
    assert 25524 in search_atlas_nodes(abyss_tree, "Lineage Supports")

    # Verify Balance of Power (965) exact 1..4 in-game sub-options
    bop = abyss_tree.nodes[965]
    assert [(c.index, c.label) for c in bop.choices] == [
        (1, "Amanamu"),
        (2, "Kurgal"),
        (3, "Ulaman"),
        (4, "Any Faction"),
    ]

    # Verify all 268 Keystones/Notables, 44 Choice Keystones, and 21 BFS-connected Meta Presets
    total_guides = 0
    for tid in ATLAS_TREE_ORDER:
        tree = amap.trees[tid]
        tg = guides[tid]
        assert tg.signature_node_id in tree.nodes
        choice_nodes = [n for n in tree.nodes.values() if n.is_choice]
        assert len(choice_nodes) == expected_choice_counts[tid], f"{tid} choice count mismatch"

        for nid, nd in tree.nodes.items():
            if nd.kind not in ("keystone", "notable"):
                continue
            total_guides += 1
            ng = tg.nodes.get(nid)
            assert ng is not None, f"Missing decision guide for {tid}/{nid} ({nd.name})"
            assert ng.tier in ("S", "A", "B", "Trap")
            for lang in ("tr", "en", "zh"):
                w_txt = loc_text(ng.what_it_does, lang)
                d_txt = loc_text(ng.decision_guide, lang)
                assert w_txt, f"Missing what_it_does {tid}/{nid}/{lang}"
                assert d_txt, f"Missing decision_guide {tid}/{nid}/{lang}"
            assert loc_text(ng.decision_guide, "tr") != loc_text(ng.decision_guide, "en")

            if nd.is_choice:
                assert ng.is_choice is True
                assert len(ng.options) == len(nd.choices)
                assert 1 <= ng.default_choice <= len(ng.options)
                for opt in ng.options:
                    for lang in ("tr", "en", "zh"):
                        assert loc_text(opt.name, lang)
                        assert loc_text(opt.effect, lang)
                        assert loc_text(opt.when_to_pick, lang)

        assert len(tg.presets) == 3
        for pr in tg.presets:
            assert is_connected_atlas_path(tree, pr.allocated_node_ids), f"Preset disconnected: {tid}/{pr.id}"
            assert pr.points == len(set(pr.allocated_node_ids) - {tree.start_id})
            assert 0 < pr.points <= pr.cap
            assert pr.source_credit
            assert pr.source_url.startswith("https://")
            for lang in ("tr", "en", "zh"):
                assert loc_text(pr.name, lang)
                assert loc_text(pr.summary, lang)
            for c_nid, opt_idx in pr.selected_choices.items():
                assert c_nid in tg.nodes
                assert 1 <= opt_idx <= len(tg.nodes[c_nid].options)

    assert total_guides == 268
    assert guides["breach"].nodes[7110].tier == "Trap"  # Reactive Hiveseeding trap
    assert len(guides["delirium"].nodes[55251].options) == 3  # Simulacrum wave-choice guide

    # MisoxShiru Abyss video & Mobalytics attribution check
    misox_pr = guides["abyss"].presets[0]
    assert "youtu.be/Euogs6ywvmw" in misox_pr.source_url
    assert "mobalytics.gg" in misox_pr.secondary_url
    assert misox_pr.selected_choices[25524] == 2  # Vile Treasures -> 2 (Omens)
    assert misox_pr.selected_choices[965] == 1    # Balance of Power -> 1 (Amanamu)

    # Goal & Build DNA dynamic choice recommendation checks
    assert recommend_choice_option("abyss", 25524, None, "currency_fast") == 2  # Omens
    assert recommend_choice_option("abyss", 25524, None, "boss_rush") == 3      # Lineage Supports
    assert recommend_choice_option("abyss", 965, None, "currency_fast") == 1    # Amanamu
    assert recommend_choice_option("abyss", 965, None, "xp_safe") == 3          # Ulaman

    es_caster = BuildProfile(level=90, damage_types=["cold"], playstyle_tags=["spell"], defence_layers=["es"])
    ev_bow = BuildProfile(level=90, damage_types=["lightning"], playstyle_tags=["bow", "projectile"], defence_layers=["evasion"])
    low_lv = BuildProfile(level=72, damage_types=["phys"], playstyle_tags=["melee"], defence_layers=["armour"])
    assert recommend_choice_option("core", 41868, es_caster, "build_auto") == 3  # Intelligence
    assert recommend_choice_option("core", 41868, ev_bow, "build_auto") == 2     # Dexterity
    assert recommend_choice_option("core", 41868, low_lv, "build_auto") == 1     # Strength
    assert recommend_choice_option("expedition", 42673, low_lv, "currency_fast") == 2  # <80 safe 0 Runic Mods
    assert "ulaman" in recommend_preset_for_tree("abyss", ev_bow, "build_auto")
    assert "boss" in recommend_preset_for_tree("abyss", ev_bow, "boss_rush")

    # PermissionError resilience on hot-data lookup
    def _deny_guides(_name: str):
        raise PermissionError("simulated denied hot data")

    monkeypatch.setattr("poe2_exalt_overlay.endgame_guide.resolve_data_file", _deny_guides)
    clear_endgame_cache()
    assert len(load_atlas_tree_guides()) == 7
    clear_endgame_cache()


def test_endgame_choice_inspector_and_preset_ui_interactions(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    set_language("tr")
    tab = EndgameTabWidget(checklist_path=tmp_path / "chk_choice.json")
    tab.setStyleSheet(DARK_QSS)
    tab.resize(1260, 820)
    tab.show()
    app.processEvents()

    try:
        opened_urls: list[str] = []
        tab.open_url_requested.connect(opened_urls.append)

        # Switch to Abyss: Vile Treasures (25524) auto-selected with 1/2/3 options & MisoxShiru 33/35 preset active
        tab._select_tree("abyss")
        app.processEvents()
        app.processEvents()

        assert tab.atlas_canvas.selected_node == ("abyss", 25524)
        assert not tab.atlas_choice_box.isHidden()
        assert not tab.atlas_node_guide_box.isHidden()
        assert not tab.atlas_node_tier_pill.isHidden()
        assert tab.atlas_node_tier_pill.text() == "TIER S"
        assert set(tab._choice_opt_refs.keys()) == {1, 2, 3}
        assert tab.atlas_canvas.active_choice("abyss", 25524) == 2
        assert len(tab.atlas_canvas.allocated_ids("abyss")) == 34  # 33 pts + start node
        assert "(33/35)" in tab._tree_btn_refs["abyss"].text()

        # Save Abyss Vile Treasures preview screenshot (top canvas + scrolled 1/2/3 choice inspector)
        if ARTIFACT_DIR.is_dir():
            tab.grab().save(str(ARTIFACT_DIR / "endgame_abyss_vile_treasures_top.png"))
            vbar = tab.atlas_detail_scroll.verticalScrollBar()
            vbar.setValue(min(vbar.maximum(), 460))
            app.processEvents()
            tab.grab().save(str(ARTIFACT_DIR / "endgame_abyss_vile_treasures_inspector.png"))
            vbar.setValue(0)
            app.processEvents()

        # Interactive clicking on Choice options [1] -> [3] -> [2] updates canvas socket number live
        tab._choice_opt_refs[1].click()
        app.processEvents()
        assert tab.atlas_canvas.active_choice("abyss", 25524) == 1

        tab._choice_opt_refs[3].click()
        app.processEvents()
        assert tab.atlas_canvas.active_choice("abyss", 25524) == 3

        tab._choice_opt_refs[2].click()
        app.processEvents()
        assert tab.atlas_canvas.active_choice("abyss", 25524) == 2

        # Switch preset to Ulaman Currency Chests (24/35) -> auto-updates Balance of Power (965) to [3] Ulaman
        tab._preset_btn_refs["abyss_ulaman_chests_craft"].click()
        app.processEvents()
        assert tab.atlas_canvas.active_choice("abyss", 965) == 3
        assert "(24/35)" in tab._tree_btn_refs["abyss"].text()

        # Free View clears allocated gold path
        tab._preset_btn_refs["__free__"].click()
        app.processEvents()
        assert len(tab.atlas_canvas.allocated_ids("abyss")) == 0
        assert "(0/35)" in tab._tree_btn_refs["abyss"].text()

        # Re-activate MisoxShiru preset and test Breach Trap badge + Core 6-option compact grid
        tab._preset_btn_refs["abyss_misox_omen_currency"].click()
        app.processEvents()

        tab.focus_atlas_node("breach", "Reactive Hiveseeding")
        app.processEvents()
        assert "TUZAK" in tab.atlas_node_tier_pill.text()
        assert tab.atlas_choice_box.isHidden()
        assert not tab.atlas_node_guide_box.isHidden()

        tab.focus_atlas_node("core", "The Chosen Path")
        app.processEvents()
        assert set(tab._choice_opt_refs.keys()) == {1, 2, 3, 4, 5, 6}
        tab._choice_opt_refs[3].click()
        app.processEvents()
        assert tab.atlas_canvas.active_choice("core", 4434) == 3

        # Dedicated Abyss sub-tab Vile Treasures jump button
        tab.set_sub_tab(1)
        app.processEvents()
        tab.focus_atlas_node("abyss", "Vile Treasures")
        app.processEvents()
        assert tab.sub_stack.currentIndex() == 0
        assert tab.atlas_canvas.selected_node == ("abyss", 25524)
    finally:
        tab.close()
        set_language("tr")


def test_endgame_dashboard_no_horizontal_clip_or_frame1_squash_and_reload(tmp_path: Path) -> None:
    import importlib.util

    # 1. Standalone build_atlas_tree_guides.py fallback without devbox scratch dir
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "build_atlas_tree_guides.py"
    spec = importlib.util.spec_from_file_location("build_atlas_tree_guides", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fallback_doc = mod.build_guides(scratch_dir=tmp_path / "nonexistent_scratch", fetch_cn=False)
    assert sum(len(t["nodes"]) for t in fallback_doc["trees"].values()) == 268
    assert sum(len(t["presets"]) for t in fallback_doc["trees"].values()) == 21

    # 2. DashboardWindow (1240x760 & 1155x720) zero horizontal overflow, frame-1 zero squash, and reload_data
    app = QApplication.instance() or QApplication([])
    dash = DashboardWindow(AppConfig(language="tr"))
    dash.setStyleSheet(DARK_QSS)
    dash.resize(1240, 760)
    dash.show()
    dash.open_endgame_tab(0)
    app.processEvents()

    try:
        tab = dash.endgame_tab

        # Frame-0 AND Frame-1 (single processEvents) height check — zero vertical squash!
        for tid in ("abyss", "ritual", "breach"):
            tab._select_tree(tid)
            assert tab.atlas_inspector_card.minimumSizeHint().height() > 180
            assert tab.atlas_inspector_card.height() >= tab.atlas_inspector_card.minimumSizeHint().height() - 4
            app.processEvents()
            assert tab.atlas_inspector_card.height() >= tab.atlas_inspector_card.minimumSizeHint().height() - 4

        # Stage focus_btn ("⌖") must have padding:0px so glyph is not clipped
        focus_btns = [b for b in tab.atlas_detail_inner.findChildren(type(tab.atlas_fit_btn)) if b.text() == "⌖"]
        assert focus_btns
        for fb in focus_btns:
            assert "padding:0px" in fb.styleSheet()

        # Hot-data reload_data must update AtlasTreeCanvas._map to the newly loaded map instance
        old_map = tab.atlas_canvas._map
        tab.reload_data()
        assert tab.atlas_canvas._map is tab._atlas_map
        assert tab.atlas_canvas._map is not old_map

        # Multi-locale & multi-size zero-overflow check on Sub-Tab 4 (Atlas Masters Carved Stone Tablet & NPCs)
        dash.open_endgame_tab(4)
        app.processEvents()
        assert dash.minimumSizeHint().height() <= 660
        for w, h in ((1240, 760), (1155, 720), (720, 600), (680, 480)):
            dash.resize(w, h)
            app.processEvents()
            expected_compact = w < 720
            assert tab.master_tablet.is_compact_portrait_mode() is expected_compact, (
                f"Expected compact_portrait_mode={expected_compact} at {w}x{h}"
            )
            if w >= 1155:
                assert dash.minimumSizeHint().height() <= 660
            assert tab.minimumSizeHint().height() <= 360
            for lang in ("tr", "en", "zh", "de", "ja", "ru"):
                set_language(lang)
                tab.retranslate_ui()
                app.processEvents()
                assert tab.master_tablet.is_compact_portrait_mode() is expected_compact
                assert tab.minimumSizeHint().height() <= 360
                for mid in ("doryani", "hilda", "jado"):
                    tab._select_master(mid)
                    app.processEvents()
                    npcs_inner_w = tab.npcs_inner.width()
                    npcs_vp_w = tab.npcs_scroll.viewport().width()
                    assert npcs_inner_w <= npcs_vp_w, (
                        f"Sub-Tab 4 horizontal overflow at {w}x{h} lang={lang} master={mid}: "
                        f"inner={npcs_inner_w} > vp={npcs_vp_w}"
                    )

        # Multi-locale & multi-size horizontal fit check across all 7 trees
        set_language("tr")
        dash.resize(1240, 760)
        dash.open_endgame_tab(0)
        app.processEvents()
        for w, h in ((1240, 760), (1155, 720)):
            dash.resize(w, h)
            app.processEvents()
            for lang in ("tr", "en", "zh", "de", "ja", "ru"):
                set_language(lang)
                tab.retranslate_ui()
                app.processEvents()
                for tid in ATLAS_TREE_ORDER:
                    tab._select_tree(tid)
                    app.processEvents()
                    inner_w = tab.atlas_detail_inner.width()
                    vp_w = tab.atlas_detail_scroll.viewport().width()
                    assert inner_w <= vp_w, (
                        f"Horizontal overflow at {w}x{h} lang={lang} tree={tid}: inner={inner_w} > vp={vp_w}"
                    )
                if (w, h) == (1240, 760) and lang in ("tr", "zh") and ARTIFACT_DIR.is_dir():
                    tab._select_tree("abyss")
                    app.processEvents()
                    dash.grab().save(str(ARTIFACT_DIR / f"endgame_dash_abyss_fixed_{lang}.png"))
    finally:
        dash.close()
        set_language("tr")


def test_master_allocations_persistence_roundtrip(tmp_path: Path) -> None:
    chk_path = tmp_path / "chk.json"
    masters_path = master_allocations_store_path(chk_path)
    assert masters_path == tmp_path / "chk_masters.json"

    # 1. Non-existent chk.json seeds 4 default recommended glyphs per Master in memory without writing disk
    active_m, seeded = load_master_allocations(chk_path)
    assert active_m == "doryani"
    assert set(seeded.keys()) == {"doryani", "hilda", "jado"}
    guide = load_endgame_guide()
    valid_by_master = {m.id: {g.id for g in m.glyphs} for m in guide.atlas_masters}
    for mid, alloc in seeded.items():
        assert len(alloc) == MAX_MASTER_POINTS == 4
        assert len(set(alloc)) == 4
        assert set(alloc) <= valid_by_master[mid]
    assert not chk_path.exists()
    assert not masters_path.exists()

    # Optional unseeded empty load when file is missing
    active_empty, unseeded = load_master_allocations(chk_path, seed_defaults_if_missing=False)
    assert active_empty == "doryani"
    assert unseeded == {"doryani": [], "hilda": [], "jado": []}

    # 2. Saving custom <= 4 glyphs persists atomically to chk_masters.json without touching chk.json
    custom = {
        "doryani": ["stitch_the_flesh", "disengaged_safeties"],
        "hilda": ["mighty_prey"],
        "jado": ["keen_appraisal", "partial_translations", "long_days"],
    }
    save_master_allocations(custom, active_master="hilda", checklist_path=chk_path)
    assert masters_path.exists()
    assert not chk_path.exists()
    loaded_active, loaded_custom = load_master_allocations(chk_path)
    assert loaded_active == "hilda"
    assert loaded_custom == custom

    # 3. Clamping > 4 glyphs to 4, deduplicating, and filtering unknown glyph/master IDs
    dor_all = [g.id for g in next(m for m in guide.atlas_masters if m.id == "doryani").glyphs]
    noisy = {
        "doryani": [
            "nonexistent_glyph_xyz",
            dor_all[0],
            dor_all[1],
            dor_all[0],  # duplicate
            dor_all[2],
            dor_all[3],
            dor_all[4],  # 5th valid -> must be clamped at 4
            dor_all[5],  # 6th valid -> must be clamped at 4
        ],
        "hilda": ["fake_hilda_glyph", "breeding_season"],
        "jado": ["keen_appraisal"],
        "unknown_master": ["stitch_the_flesh"],
    }
    save_master_allocations(noisy, active_master="unknown_master", checklist_path=chk_path)
    clamped_active, clamped_allocs = load_master_allocations(chk_path)
    assert clamped_active == "doryani"
    assert clamped_allocs["doryani"] == dor_all[:4]
    assert clamped_allocs["hilda"] == ["breeding_season"]
    assert clamped_allocs["jado"] == ["keen_appraisal"]
    assert "unknown_master" not in clamped_allocs

    # 4. Explicit [] Reset persists empty list across subsequent seeded loads
    save_master_allocations(
        {"doryani": [], "hilda": [], "jado": []},
        active_master="jado",
        checklist_path=chk_path,
    )
    reset_active, reset_allocs = load_master_allocations(chk_path, seed_defaults_if_missing=True)
    assert reset_active == "jado"
    assert reset_allocs == {"doryani": [], "hilda": [], "jado": []}

    # 5. 100% isolation from load_endgame_checklist / save_endgame_checklist
    assert load_endgame_checklist(chk_path) == set()
    save_endgame_checklist({"fix_ele_res_60", "doryani_stitch"}, chk_path)
    assert load_endgame_checklist(chk_path) == {"fix_ele_res_60", "doryani_stitch"}
    assert load_master_allocations(chk_path) == ("jado", {"doryani": [], "hilda": [], "jado": []})
    raw_chk = json.loads(chk_path.read_text(encoding="utf-8"))
    assert "allocations" not in raw_chk


def _send_right_click(widget: QPushButton) -> None:
    center = widget.rect().center()
    pos = QPointF(center)
    gpos = QPointF(widget.mapToGlobal(center))
    press_ev = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        pos,
        gpos,
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release_ev = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        pos,
        gpos,
        Qt.MouseButton.RightButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, press_ev)
    QApplication.sendEvent(widget, release_ev)


def test_master_stone_tablet_interactions_and_loadouts(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    set_language("tr")
    guide = load_endgame_guide()

    # 1. All 36 glyph (unallocated, allocated) QPixmap pairs across Doryani, Hilda, Jado must be distinct
    pair_count = 0
    for master in guide.atlas_masters:
        for glyph in master.glyphs:
            unalloc_pm, alloc_pm = get_glyph_state_pixmaps(master.id, glyph.id)
            assert not unalloc_pm.isNull(), f"Null unallocated pixmap for {master.id}/{glyph.id}"
            assert not alloc_pm.isNull(), f"Null allocated pixmap for {master.id}/{glyph.id}"
            assert unalloc_pm.toImage() != alloc_pm.toImage(), (
                f"Allocated rune glow did not alter image for {master.id}/{glyph.id}"
            )
            pair_count += 1
        for lo in master.loadouts:
            resolved = resolve_loadout_glyph_ids(master, lo)
            assert len(resolved) == MAX_MASTER_POINTS == 4
    assert pair_count == 36

    # 2. Interactive Stone Tablet point allocation, 4/4 cap guard, right-click removal, and 1-click loadouts
    chk_path = tmp_path / "chk.json"
    masters_path = master_allocations_store_path(chk_path)
    tab = EndgameTabWidget(checklist_path=chk_path)
    tab.setStyleSheet(DARK_QSS)
    tab.resize(1240, 760)
    tab.set_sub_tab(4)
    tab.show()
    app.processEvents()

    try:
        assert not chk_path.exists()
        assert not masters_path.exists()
        assert isinstance(tab.master_tablet, MasterStoneTabletWidget)
        assert len(tab._master_btn_refs) == 3
        assert all(
            isinstance(btn, _MasterCrestTabButton) and isinstance(btn, QPushButton)
            for btn in tab._master_btn_refs.values()
        )
        assert len(tab._glyph_btn_refs) == 12
        assert all(
            isinstance(btn, _GlyphTileButton) and isinstance(btn, QPushButton)
            for btn in tab._glyph_btn_refs.values()
        )
        assert len(tab.master_tablet.allocated_ids) == 4

        # Toggle rules banner via `(i)` antique-bronze medallion
        assert tab.master_rules_banner.isVisible() is True
        tab.master_tablet.rules_btn.click()
        app.processEvents()
        assert tab.master_rules_banner.isVisible() is False
        tab.master_tablet.rules_btn.click()
        app.processEvents()
        assert tab.master_rules_banner.isVisible() is True

        # Reset -> 0/4
        tab.master_tablet.reset_btn.click()
        app.processEvents()
        assert len(tab.master_tablet.allocated_ids) == 0
        assert not tab.master_tablet.reset_btn.isEnabled()
        assert "0/4" in tab.master_tablet._header_arch.points_lbl.text()

        # Click 4 glyph tiles -> 4/4
        dor_gids = list(tab._glyph_btn_refs.keys())
        for gid in dor_gids[:4]:
            tab._glyph_btn_refs[gid].click()
            app.processEvents()
        assert list(tab.master_tablet.allocated_ids) == dor_gids[:4]
        assert "4/4" in tab.master_tablet._header_arch.points_lbl.text()

        # Click a 5th tile -> cap stays 4/4 while _selected_glyph_id inspects the 5th tile!
        fifth_gid = dor_gids[4]
        tab._glyph_btn_refs[fifth_gid].click()
        app.processEvents()
        assert list(tab.master_tablet.allocated_ids) == dor_gids[:4]
        assert tab._selected_glyph_id == fifth_gid
        assert tab.master_tablet.selected_glyph_id == fifth_gid

        # Right-click an allocated tile -> removes it -> 3/4
        _send_right_click(tab._glyph_btn_refs[dor_gids[3]])
        app.processEvents()
        assert list(tab.master_tablet.allocated_ids) == dor_gids[:3]
        assert tab._selected_glyph_id == dor_gids[3]
        assert "3/4" in tab.master_tablet._header_arch.points_lbl.text()

        # Right-click an unallocated tile -> inspects-only without altering 3/4
        _send_right_click(tab._glyph_btn_refs[dor_gids[5]])
        app.processEvents()
        assert list(tab.master_tablet.allocated_ids) == dor_gids[:3]
        assert tab._selected_glyph_id == dor_gids[5]

        # Click every _MasterLoadoutCard across all 3 Masters + capture crisp 1240x760 previews
        persisted_expected: dict[str, tuple[str, ...]] = {}
        for mid in ("doryani", "hilda", "jado"):
            tab._master_btn_refs[mid].click()
            app.processEvents()
            assert tab._selected_master_id == mid
            assert len(tab._glyph_btn_refs) == 12
            assert len(tab._loadout_btn_refs) >= 1
            for card in tab._loadout_btn_refs:
                assert isinstance(card, _MasterLoadoutCard)
                assert len(card.glyph_ids) == 4
                card.click()
                app.processEvents()
                assert tuple(tab.master_tablet.allocated_ids) == card.glyph_ids
                assert all(tab._glyph_btn_refs[g].is_allocated for g in card.glyph_ids)
                assert card.is_active_loadout is True

            # Leave lead meta loadout [0] active for persistence check & visual preview
            tab._loadout_btn_refs[0].click()
            app.processEvents()
            persisted_expected[mid] = tab._loadout_btn_refs[0].glyph_ids
            if ARTIFACT_DIR.is_dir():
                tab.grab().save(str(ARTIFACT_DIR / f"endgame_masters_{mid}_preview.png"))

        # Localized glyph search (Turkish name_i18n) matches Sub-Tab 4
        tab.search_edit.setText("Eti Dik")
        app.processEvents()
        assert "(0)" not in tab.sub_btns[4].text()
        tab.search_edit.setText("")
        app.processEvents()

        # Verify persistence across a fresh EndgameTabWidget(checklist_path=chk_path) instance
        tab_fresh = EndgameTabWidget(checklist_path=chk_path)
        try:
            assert tab_fresh._selected_master_id == "jado"
            assert {k: tuple(v) for k, v in tab_fresh._master_allocations.items()} == persisted_expected
            assert tuple(tab_fresh.master_tablet.allocated_ids) == persisted_expected["jado"]
            assert not chk_path.exists()
        finally:
            tab_fresh.close()

        # Narrow < 720px DashboardWindow preview (680x560) showing compact top portrait strip & stacked layout
        dash = DashboardWindow(AppConfig(language="tr"))
        dash.setStyleSheet(DARK_QSS)
        dash.resize(680, 560)
        dash.show()
        dash.open_endgame_tab(4)
        app.processEvents()
        try:
            assert dash.endgame_tab.master_tablet.is_compact_portrait_mode() is True
            assert (
                dash.endgame_tab.npcs_inner.width()
                <= dash.endgame_tab.npcs_scroll.viewport().width()
            )
            if ARTIFACT_DIR.is_dir():
                dash.endgame_tab.master_tablet.rules_btn.click()
                app.processEvents()
                dash.grab().save(str(ARTIFACT_DIR / "endgame_masters_narrow_720_preview.png"))
        finally:
            dash.close()
    finally:
        tab.close()
        set_language("tr")


def _send_canvas_mouse_click(
    canvas: AtlasTreeCanvas,
    pos: QPointF,
    button: Qt.MouseButton,
    *,
    double_click: bool = False,
) -> None:
    gpos = QPointF(canvas.mapToGlobal(QPoint(int(round(pos.x())), int(round(pos.y())))))
    ev_type = QEvent.Type.MouseButtonDblClick if double_click else QEvent.Type.MouseButtonPress
    press_ev = QMouseEvent(
        ev_type,
        pos,
        gpos,
        button,
        button,
        Qt.KeyboardModifier.NoModifier,
    )
    release_ev = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        pos,
        gpos,
        button,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(canvas, press_ev)
    QApplication.sendEvent(canvas, release_ev)


def test_mobalytics_atlas_canvas_art_and_interactive_bfs_planning(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    set_language("tr")
    clear_atlas_art_cache()
    amap = load_atlas_tree_map()
    guides = load_atlas_tree_guides()

    # 1. Verify all 7 stone backdrops, 9 Precursor node frames, 7 start medallions, 6 league buttons, and 530/530 circular icons
    for tid in ATLAS_TREE_ORDER:
        bg_pm = get_atlas_bg_pixmap(tid)
        assert not bg_pm.isNull(), f"Missing stone backdrop bg_{tid}.png"
        st_pm = get_atlas_start_pixmap(tid)
        assert not st_pm.isNull(), f"Missing start medallion start_{tid}.png"
        if tid != "core":
            btn_pm = get_atlas_btn_pixmap(tid)
            assert not btn_pm.isNull(), f"Missing league button emblem btn_{tid}.png"

    for kind in ("small", "notable", "keystone"):
        for state in ("active", "can", "normal"):
            fr_pm = get_atlas_frame_pixmap(kind, state)
            assert not fr_pm.isNull(), f"Missing node frame frame_{kind}_{state}.png"

    non_start_count = 0
    for tid in ATLAS_TREE_ORDER:
        for nd in amap.trees[tid].nodes.values():
            if nd.kind == "start":
                continue
            non_start_count += 1
            act_pm, dim_pm = get_atlas_skill_icon_pair(nd.icon)
            assert not act_pm.isNull(), f"Null active circular icon for {tid}/{nd.node_id} ({nd.icon})"
            assert not dim_pm.isNull(), f"Null dimmed circular icon for {tid}/{nd.node_id} ({nd.icon})"
            assert (act_pm.width(), act_pm.height()) == (76, 76)
            assert (dim_pm.width(), dim_pm.height()) == (76, 76)
            assert act_pm.toImage() != dim_pm.toImage(), f"Dimmed socket identical to active for {nd.icon}"
    assert non_start_count == 530

    # 2. Interactive Mobalytics BFS shortest-path allocation, disconnected branch pruning, and point cap guard
    tab = EndgameTabWidget(checklist_path=tmp_path / "chk_moba.json")
    tab.setStyleSheet(DARK_QSS)
    tab.resize(1240, 760)
    tab.show()
    app.processEvents()

    try:
        tab._select_tree("temple")
        tab._preset_btn_refs["__free__"].click()
        app.processEvents()

        temple_graph = amap.trees["temple"]
        assert temple_graph.start_id == 14255
        assert len(tab.atlas_canvas.allocated_ids("temple")) == 0
        assert "(0/36)" in tab._tree_btn_refs["temple"].text()

        # Single Left-Click on Atziri's Assets (6151) ONLY inspects — never mutates allocated_ids!
        atziri_nd = temple_graph.nodes[6151]
        atziri_sp = tab.atlas_canvas._world_to_screen(float(atziri_nd.x), float(atziri_nd.y))
        _send_canvas_mouse_click(tab.atlas_canvas, atziri_sp, Qt.MouseButton.LeftButton)
        app.processEvents()
        assert tab.atlas_canvas.selected_node == ("temple", 6151)
        assert len(tab.atlas_canvas.allocated_ids("temple")) == 0
        assert not tab.atlas_node_plan_btn.isHidden()
        assert tab.atlas_node_plan_btn.isEnabled()
        assert "+6P" in tab.atlas_node_plan_btn.text()

        # BFS shortest-path allocation to Atziri's Assets (6151) from start (14255) -> 6 points
        assert tab.toggle_atlas_node_allocation("temple", 6151) is True
        app.processEvents()
        alloc_6 = tab.atlas_canvas.allocated_ids("temple")
        assert 14255 in alloc_6 and 6151 in alloc_6
        assert is_connected_atlas_path(temple_graph, alloc_6)
        pts_6 = len(alloc_6 - {14255})
        assert pts_6 == 6
        assert "(6/36)" in tab._tree_btn_refs["temple"].text()
        assert tab.atlas_preset_wrap.findChild(type(tab.dna_pill), "AtlasCustomRoutePill") is not None

        # Toggle intermediate node Bloodrite Vestments (20973) -> prunes disconnected downstream nodes (57157, 6151)
        assert 20973 in alloc_6
        assert tab.toggle_atlas_node_allocation("temple", 20973) is True
        app.processEvents()
        alloc_pruned = tab.atlas_canvas.allocated_ids("temple")
        assert 20973 not in alloc_pruned and 6151 not in alloc_pruned
        assert is_connected_atlas_path(temple_graph, alloc_pruned)
        assert len(alloc_pruned - {14255}) == 3
        assert "(3/36)" in tab._tree_btn_refs["temple"].text()

        # Right-Click on Atziri's Assets (6151) on canvas re-allocates shortest path (+3P -> 6/36)
        atziri_sp = tab.atlas_canvas._world_to_screen(float(atziri_nd.x), float(atziri_nd.y))
        _send_canvas_mouse_click(tab.atlas_canvas, atziri_sp, Qt.MouseButton.RightButton)
        app.processEvents()
        assert 6151 in tab.atlas_canvas.allocated_ids("temple")
        assert "(6/36)" in tab._tree_btn_refs["temple"].text()

        # Left Double-Click on leaf node Atziri's Assets (6151) removes only the leaf (6/36 -> 5/36)
        _send_canvas_mouse_click(
            tab.atlas_canvas,
            atziri_sp,
            Qt.MouseButton.LeftButton,
            double_click=True,
        )
        app.processEvents()
        assert 6151 not in tab.atlas_canvas.allocated_ids("temple")
        assert len(tab.atlas_canvas.allocated_ids("temple") - {14255}) == 5
        assert "(5/36)" in tab._tree_btn_refs["temple"].text()

        # Inspector plan chip button click allocates selected node 6151 back to (6/36)
        assert tab.atlas_canvas.selected_node == ("temple", 6151)
        tab.atlas_node_plan_btn.click()
        app.processEvents()
        assert 6151 in tab.atlas_canvas.allocated_ids("temple")
        assert "(6/36)" in tab._tree_btn_refs["temple"].text()

        # Start node hides planner toggle button and cannot be removed
        tab.atlas_canvas.select_node("temple", 14255)
        tab._on_atlas_node_selected("temple", 14255)
        assert tab.atlas_node_plan_btn.isHidden()
        assert tab.toggle_atlas_node_allocation("temple", 14255) is False

        # Core cap (75/75) enforcement check
        tab._select_tree("core")
        tab._preset_btn_refs["__free__"].click()
        app.processEvents()
        core_graph = amap.trees["core"]
        for cand_nid in sorted(core_graph.nodes):
            if cand_nid == core_graph.start_id:
                continue
            cur_core = tab.atlas_canvas.allocated_ids("core")
            used_core = len(cur_core - {core_graph.start_id})
            if used_core >= 73:
                break
            step_path = shortest_atlas_path_to_node(core_graph, cur_core, cand_nid)
            if 0 < len(step_path) <= (75 - used_core):
                assert tab.toggle_atlas_node_allocation("core", cand_nid) is True

        cur_core = tab.atlas_canvas.allocated_ids("core")
        used_core = len(cur_core - {core_graph.start_id})
        assert 73 <= used_core <= 75
        over_cap_nid = next(
            nid
            for nid in sorted(core_graph.nodes)
            if nid not in cur_core
            and nid != core_graph.start_id
            and used_core + len(shortest_atlas_path_to_node(core_graph, cur_core, nid)) > 75
        )
        assert tab.toggle_atlas_node_allocation("core", over_cap_nid) is False
        assert len(tab.atlas_canvas.allocated_ids("core") - {core_graph.start_id}) == used_core
        tab.atlas_canvas.select_node("core", over_cap_nid)
        tab._on_atlas_node_selected("core", over_cap_nid)
        assert not tab.atlas_node_plan_btn.isEnabled()

        # Unified 7-Tree Constellation overview zoom + pan + click check
        tab._set_atlas_overview(True)
        app.processEvents()
        z_before = tab.atlas_canvas._zoom
        wheel_ev = QWheelEvent(
            QPointF(tab.atlas_canvas.rect().center()),
            QPointF(tab.atlas_canvas.mapToGlobal(tab.atlas_canvas.rect().center())),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(tab.atlas_canvas, wheel_ev)
        app.processEvents()
        assert tab.atlas_canvas._zoom > z_before
        tab.atlas_canvas.fit_current()
        app.processEvents()

        temple_start_sp = tab.atlas_canvas._world_to_screen(
            float(temple_graph.nodes[14255].x),
            float(temple_graph.nodes[14255].y),
        )
        _send_canvas_mouse_click(tab.atlas_canvas, temple_start_sp, Qt.MouseButton.LeftButton)
        app.processEvents()
        assert tab._selected_tree_id == "temple"
        assert tab.atlas_canvas.current_tree_id == "temple"
    finally:
        tab.close()

    # 3. High-clarity standalone Mobalytics visual preview PNGs
    if ARTIFACT_DIR.is_dir():
        preview_canvas = AtlasTreeCanvas(amap)
        preview_canvas.setStyleSheet(DARK_QSS)
        for tid in ATLAS_TREE_ORDER:
            tg = guides[tid]
            pr = tg.presets[0]
            preview_canvas.set_node_tiers(tid, {nid: ng.tier for nid, ng in tg.nodes.items()})
            preview_canvas.set_allocated_path(
                tid,
                pr.allocated_node_ids,
                selected_choices=dict(pr.selected_choices),
            )
        preview_canvas.show()
        try:
            # 3a. Vaal Temple close-up at 960x720
            preview_canvas.set_overview_mode(False)
            preview_canvas.resize(960, 720)
            preview_canvas.set_tree("temple", fit=True)
            app.processEvents()
            preview_canvas.fit_current()
            app.processEvents()
            preview_canvas.grab().save(str(ARTIFACT_DIR / "atlas_moba_temple_canvas_preview.png"))

            # 3b. Core Atlas full astrolabe fortress view at 960x780
            preview_canvas.resize(960, 780)
            preview_canvas.set_tree("core", fit=True)
            app.processEvents()
            preview_canvas.fit_current()
            app.processEvents()
            preview_canvas.grab().save(str(ARTIFACT_DIR / "atlas_moba_core_canvas_preview.png"))

            # 3c. Unified 7-tree Mobalytics constellation at 1120x780
            preview_canvas.resize(1120, 780)
            preview_canvas.set_tree("temple", fit=False)
            preview_canvas.set_overview_mode(True)
            app.processEvents()
            preview_canvas.fit_current()
            app.processEvents()
            preview_canvas.grab().save(str(ARTIFACT_DIR / "atlas_moba_all7_constellation_preview.png"))
        finally:
            preview_canvas.close()

    set_language("tr")





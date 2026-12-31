"""PoE 2 1.0 Oyun Sonu (Endgame) veri bütünlüğü, Atlas haritası, Conquerors API ve UI testleri."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import httpx
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, qInstallMessageHandler
from PySide6.QtGui import QImage, QMouseEvent, QPixmap, QWheelEvent
from PySide6.QtWidgets import QApplication, QFrame, QPushButton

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
from poe2_exalt_overlay.endgame_pedia import (
    PEDIA_LOOT_CATEGORIES,
    PEDIA_MASTER_IDS,
    PEDIA_MECHANIC_IDS,
    SHARED_PEDIA_ICON_IDS,
    clear_endgame_pedia_cache,
    load_endgame_pedia,
    loc_text as pedia_loc_text,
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
from poe2_exalt_overlay.ui.tabs.endgame_tab import (
    ATLAS_TOP_TAB_IDS,
    TOP_TAB_ORDER,
    EndgameTabWidget,
    clear_endgame_item_pixmap_cache,
    get_endgame_item_pixmap,
)
from poe2_exalt_overlay.ui.theme import DARK_QSS

ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25"
)


def _flush_qt_deletes(app: QApplication) -> None:
    app.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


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
        "import poe2_exalt_overlay.endgame_pedia\n"
        "qt = [m for m in sys.modules if m.startswith('PySide6') or m.startswith('shiboken6')]\n"
        "assert not qt, f'Unexpected Qt imports: {qt}'\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_atlas_tree_map_and_helpers(monkeypatch) -> None:
    reset_atlas_tree_map_cache()
    amap = load_atlas_tree_map()
    assert list(amap.trees.keys()) == list(ATLAS_TREE_ORDER)

    assert amap.version.startswith("1.0")
    expected_counts = {
        "core": 81,
        "breach": 33,
        "expedition": 25,
        "delirium": 32,
        "ritual": 37,
        "abyss": 36,
        "temple": 37,
    }
    assert sum(expected_counts.values()) == 281
    for tid, count in expected_counts.items():
        tree = amap.trees[tid]
        assert len(tree.nodes) == count, f"{tid}: {len(tree.nodes)} != {count}"
        assert tree.start_id in tree.nodes
        assert tree.start_label.startswith("Atlas ")
        assert tree.start_label.endswith("Start")
        for nd in tree.nodes.values():
            for st in nd.stats:
                assert "[" not in st or "|" not in st, f"Raw PoE2DB bracket left in stat: {st!r}"
                assert "dummy_display" not in st.lower(), f"Internal dummy stat left in {tid}/{nd.node_id}: {st!r}"
            for opt in nd.choices:
                for cst in opt.stats:
                    assert "[" not in cst or "|" not in cst, f"Raw PoE2DB bracket left in choice stat: {cst!r}"

    # Verify PoE 2 1.0.1 flagship Core monolith & Abyss passive nodes exist
    core_tree = amap.trees["core"]
    core_by_name = {nd.name: nd for nd in core_tree.nodes.values()}
    for flagship_core in (
        "Divine Power",
        "The Chosen Path",
        "Mountain Mastery",
        "Water Mastery",
        "History of the Precursors",
        "The Journey Ahead",
    ):
        assert flagship_core in core_by_name, f"Missing PoE 2 1.0 flagship Core node: {flagship_core!r}"
    assert abs(core_by_name["Divine Power"].x) <= 5 and core_by_name["Divine Power"].y <= -5500
    assert abs(core_by_name["The Chosen Path"].x) <= 5 and len(core_by_name["The Chosen Path"].choices) == 6

    abyss_tree = amap.trees["abyss"]
    abyss_by_name = {nd.name: nd for nd in abyss_tree.nodes.values()}
    for flagship_abyss in ("Balance of Power", "Vile Treasures", "Armaments of Evil"):
        assert flagship_abyss in abyss_by_name, f"Missing PoE 2 1.0 Abyss node: {flagship_abyss!r}"

    # Verify 1.0.1 Mobalytics vertical monolith + 3-left / 3-right constellation coordinates (obsolete 0.5 crescent gone)
    core_start = core_tree.nodes[core_tree.start_id]
    assert abs(core_start.x) < 25
    assert abs((core_tree.bounds[0] + core_tree.bounds[2]) / 2.0) < 25.0
    assert all(-1050 < nd.x < 1050 and nd.y < 0 for nd in core_tree.nodes.values())

    for left_tid in ("ritual", "delirium", "breach"):
        lt = amap.trees[left_tid]
        assert lt.nodes[lt.start_id].x < -2500, f"{left_tid} start_x not in left column"
        assert (lt.bounds[0] + lt.bounds[2]) / 2.0 < -2500.0, f"{left_tid} center_x not < -2500"
        assert sum(n.x for n in lt.nodes.values()) / len(lt.nodes) < -2500.0
        assert all(n.x < -2350 and n.y < 0 for n in lt.nodes.values())
    assert (
        amap.trees["ritual"].nodes[amap.trees["ritual"].start_id].y
        < amap.trees["delirium"].nodes[amap.trees["delirium"].start_id].y
        < amap.trees["breach"].nodes[amap.trees["breach"].start_id].y
    )

    for right_tid in ("abyss", "expedition", "temple"):
        rt = amap.trees[right_tid]
        assert rt.nodes[rt.start_id].x > 2500, f"{right_tid} start_x not in right column"
        assert (rt.bounds[0] + rt.bounds[2]) / 2.0 > 2500.0, f"{right_tid} center_x not > 2500"
        assert sum(n.x for n in rt.nodes.values()) / len(rt.nodes) > 2500.0
        assert all(n.x > 2350 and n.y < 0 for n in rt.nodes.values())
    assert (
        amap.trees["abyss"].nodes[amap.trees["abyss"].start_id].y
        < amap.trees["expedition"].nodes[amap.trees["expedition"].start_id].y
        < amap.trees["temple"].nodes[amap.trees["temple"].start_id].y
    )

    # Match recommended nodes, nearest lookup, and stat/name search
    ritual = amap.trees["ritual"]
    start_node = ritual.nodes[ritual.start_id]
    nearest = find_nearest_atlas_node(ritual, start_node.x + 5, start_node.y - 5, max_dist=50.0)
    assert nearest is not None and nearest.node_id == start_node.node_id
    assert search_atlas_nodes(ritual, "Ritual")

    sample_notable = next(
        n for n in ritual.nodes.values() if n.kind in ("notable", "keystone", "choice") and len(n.name) >= 5
    )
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


def test_endgame_pedia_completeness_trilingual_parity_and_icons(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    clear_endgame_pedia_cache()
    clear_endgame_item_pixmap_cache()
    pedia = load_endgame_pedia()

    assert tuple(pedia.mechanics.keys()) == (
        "core",
        "abyss",
        "breach",
        "delirium",
        "expedition",
        "ritual",
        "temple",
        "conquerors",
    ) == PEDIA_MECHANIC_IDS
    assert tuple(pedia.masters.keys()) == ("doryani", "hilda", "jado") == PEDIA_MASTER_IDS

    assets_dir = Path(__file__).resolve().parent.parent / "poe2_exalt_overlay" / "assets" / "endgame_items"
    raw_pedia_path = Path(__file__).resolve().parent.parent / "poe2_exalt_overlay" / "data" / "endgame_mechanics_pedia.json"
    raw_pedia = json.loads(raw_pedia_path.read_text(encoding="utf-8"))

    referenced_icons: set[str] = set(SHARED_PEDIA_ICON_IDS)

    def _collect_json_icons(node) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("icon_id", "banner_icon_id", "boss_icon_id") and isinstance(v, str) and v.strip():
                    referenced_icons.add(v.strip())
                else:
                    _collect_json_icons(v)
        elif isinstance(node, list):
            for elem in node:
                _collect_json_icons(elem)

    _collect_json_icons(raw_pedia)

    for mech_id in PEDIA_MECHANIC_IDS:
        entry = pedia.mechanics[mech_id]
        assert entry.id == mech_id
        assert entry.banner_icon_id
        assert entry.boss_icon_id
        referenced_icons.add(entry.banner_icon_id)
        referenced_icons.add(entry.boss_icon_id)

        for lang in ("tr", "en", "zh"):
            assert entry.how_it_spawns.get(lang, "").strip(), f"Missing {mech_id}.how_it_spawns[{lang}]"
            assert entry.boss_unlock.get(lang, "").strip(), f"Missing {mech_id}.boss_unlock[{lang}]"
            assert entry.dna_synergy.get(lang, "").strip(), f"Missing {mech_id}.dna_synergy[{lang}]"
            assert pedia_loc_text(entry.how_it_spawns, lang)
            assert pedia_loc_text(entry.boss_unlock, lang)
            assert pedia_loc_text(entry.dna_synergy, lang)
        assert pedia_loc_text(entry.how_it_spawns, "tr") != pedia_loc_text(entry.how_it_spawns, "en")

        assert 3 <= len(entry.steps) <= 4, f"{mech_id}: expected 3..4 steps, got {len(entry.steps)}"
        for st in entry.steps:
            assert st.num
            assert st.icon_id
            referenced_icons.add(st.icon_id)
            for lang in ("tr", "en", "zh"):
                assert st.title.get(lang, "").strip(), f"Missing {mech_id}.step[{st.num}].title[{lang}]"
                assert st.desc.get(lang, "").strip(), f"Missing {mech_id}.step[{st.num}].desc[{lang}]"

        assert 7 <= len(entry.items) <= 13, f"{mech_id}: expected 7..13 items, got {len(entry.items)}"
        cats = {it.category for it in entry.items}
        assert cats == set(PEDIA_LOOT_CATEGORIES), f"{mech_id}: missing categories in {cats}"
        for it in entry.items:
            assert it.id
            assert it.icon_id
            assert it.market_query.strip()
            referenced_icons.add(it.icon_id)
            for lang in ("tr", "en", "zh"):
                assert it.name.get(lang, "").strip(), f"Missing {mech_id}.item[{it.id}].name[{lang}]"
                assert it.badge.get(lang, "").strip(), f"Missing {mech_id}.item[{it.id}].badge[{lang}]"
                assert it.source.get(lang, "").strip(), f"Missing {mech_id}.item[{it.id}].source[{lang}]"
                assert it.effect.get(lang, "").strip(), f"Missing {mech_id}.item[{it.id}].effect[{lang}]"
                assert it.tip.get(lang, "").strip(), f"Missing {mech_id}.item[{it.id}].tip[{lang}]"

    for master_id in PEDIA_MASTER_IDS:
        m_enc = pedia.masters[master_id]
        assert m_enc.id == master_id
        for lang in ("tr", "en", "zh"):
            assert m_enc.first_meeting.get(lang, "").strip(), f"Missing {master_id}.first_meeting[{lang}]"
            assert m_enc.where_found.get(lang, "").strip(), f"Missing {master_id}.where_found[{lang}]"
            assert m_enc.map_activation.get(lang, "").strip(), f"Missing {master_id}.map_activation[{lang}]"
            assert m_enc.exclusive_mechanic.get(lang, "").strip(), f"Missing {master_id}.exclusive_mechanic[{lang}]"
        assert pedia_loc_text(m_enc.first_meeting, "tr") != pedia_loc_text(m_enc.first_meeting, "en")

        assert 3 <= len(m_enc.rewards) <= 4, f"{master_id}: expected 3..4 rewards, got {len(m_enc.rewards)}"
        for rw in m_enc.rewards:
            assert rw.id
            assert rw.icon_id
            assert rw.market_query.strip()
            referenced_icons.add(rw.icon_id)
            for lang in ("tr", "en", "zh"):
                assert rw.name.get(lang, "").strip(), f"Missing {master_id}.reward[{rw.id}].name[{lang}]"
                assert rw.badge.get(lang, "").strip(), f"Missing {master_id}.reward[{rw.id}].badge[{lang}]"
                assert rw.desc.get(lang, "").strip(), f"Missing {master_id}.reward[{rw.id}].desc[{lang}]"

    # Verify every single referenced icon_id exists on disk as RGBA PNG and loads cleanly as QImage & QPixmap
    assert len(referenced_icons) >= 79
    for icon_id in sorted(referenced_icons):
        png_path = assets_dir / f"{icon_id}.png"
        assert png_path.is_file() and png_path.stat().st_size > 0, f"Missing PNG asset: {png_path}"
        qimg = QImage(str(png_path))
        assert not qimg.isNull(), f"Null QImage for {png_path}"
        assert qimg.width() == 64 and qimg.height() == 64, f"Expected 64x64 for {png_path}, got {qimg.size()}"
        assert qimg.hasAlphaChannel(), f"Expected RGBA alpha channel on {png_path}"
        qpm = QPixmap(str(png_path))
        assert not qpm.isNull(), f"Null QPixmap for {png_path}"
        helper_pm = get_endgame_item_pixmap(icon_id, 56)
        assert not helper_pm.isNull() and (helper_pm.width(), helper_pm.height()) == (56, 56)

    # PermissionError fallback resilience on hot-data lookup
    def _deny_pedia(_name: str):
        raise PermissionError("simulated denied hot pedia data")

    monkeypatch.setattr("poe2_exalt_overlay.endgame_pedia.resolve_data_file", _deny_pedia)
    clear_endgame_pedia_cache()
    fallback_pedia = load_endgame_pedia()
    assert tuple(fallback_pedia.mechanics.keys()) == PEDIA_MECHANIC_IDS
    assert tuple(fallback_pedia.masters.keys()) == PEDIA_MASTER_IDS
    clear_endgame_pedia_cache()


def test_endgame_tab_ui_smoke_signals_and_previews(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    set_language("tr")
    pedia = load_endgame_pedia()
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
    tab.resize(1380, 860)
    tab.set_build_profile(profile)
    tab.show()
    app.processEvents()

    try:
        # 1. Exact 10-tab horizontal top bar order & icons
        assert TOP_TAB_ORDER == (
            "core",
            "abyss",
            "breach",
            "delirium",
            "expedition",
            "ritual",
            "temple",
            "conquerors",
            "masters",
            "guide",
        )
        assert ATLAS_TOP_TAB_IDS == TOP_TAB_ORDER[:7]
        assert len(tab.sub_btns) == 10
        assert tab.sub_stack.count() == 10
        assert tab.sub_btns[0].text() == "Ana Atlas"
        assert tab.sub_btns[1].text() == "Abyss"
        assert tab.sub_btns[2].text() == "Breach"
        assert tab.sub_btns[3].text() == "Delirium"
        assert tab.sub_btns[4].text() == "Expedition"
        assert tab.sub_btns[5].text() == "Ritual"
        assert "Vaal Temple" in tab.sub_btns[6].text()
        assert "Conquerors" in tab.sub_btns[7].text()
        assert tab.sub_btns[8].text() == "Atlas Ustaları"
        assert "NPC" not in tab.sub_btns[8].text().upper()
        assert "Rehber" in tab.sub_btns[9].text()

        assert len(tab._tree_btn_refs) == 7
        for idx, tid in enumerate(ATLAS_TOP_TAB_IDS):
            btn = tab.sub_btns[idx]
            assert tab._tree_btn_refs[tid] is btn
            assert not btn.icon().isNull(), f"Missing emblem icon on top tab [{idx}] {tid}"

        # Cross-tab signals
        cs_hits: list[tuple[str, str]] = []
        mkt_hits: list[str] = []
        ex_hits: list[int] = []
        shop_hits: list[int] = []
        craft_hits: list[int] = []
        asc_hits: list[int] = []
        url_hits: list[str] = []
        conq_hits: list[bool] = []
        tab.open_cheatsheet_requested.connect(lambda sec, q: cs_hits.append((sec, q)))
        tab.open_market_search_requested.connect(mkt_hits.append)
        tab.open_exchange_subtab_requested.connect(lambda: ex_hits.append(1))
        tab.open_shop_tab_requested.connect(lambda: shop_hits.append(1))
        tab.open_craft_tab_requested.connect(lambda: craft_hits.append(1))
        tab.open_ascendancy_tab_requested.connect(lambda: asc_hits.append(1))
        tab.open_url_requested.connect(url_hits.append)
        tab.conquerors_refresh_requested.connect(conq_hits.append)

        tab.boss_guide_btn.click()
        assert cs_hits[-1] == ("bosses", "")

        # 2. Nested 3 sub-tabs inside ALL 7 Atlas Tree top tabs ([0..6]):
        #    [0] <Adı> Atlas Ağacı | [1] Rehber & Öneriler | [2] Elde Edilen Eşyalar
        shared_canvas = tab.atlas_canvas
        assert len(tab.atlas_inner_btns) == 4
        for idx, tid in enumerate(ATLAS_TOP_TAB_IDS):
            tab.set_sub_tab(idx)
            app.processEvents()
            assert tab.sub_stack.currentIndex() == idx
            assert tab._selected_tree_id == tid
            assert tab.atlas_canvas is shared_canvas
            assert tab.atlas_canvas.current_tree_id == tid

            expected_tree_lbl = "Ana Atlas Ağacı" if tid == "core" else f"{tab.sub_btns[idx].text()} Atlas Ağacı"
            assert tab.atlas_inner_btns[0].text().replace("&&", "&") == expected_tree_lbl
            assert tab.atlas_inner_btns[1].text().replace("&&", "&") == "Rehber & Öneriler"
            assert tab.atlas_inner_btns[2].text().replace("&&", "&") == "Elde Edilen Eşyalar"
            assert tab.atlas_inner_btns[3].text().replace("&&", "&") == "Bosslar & Savaş"

            # Sub-tab 0: <Adı> Atlas Ağacı
            tab.set_atlas_inner_tab(0)
            app.processEvents()
            assert tab.atlas_inner_stack.currentIndex() == 0
            assert "/" in tab.atlas_cap_pill.text()

            # Sub-tab 1: Rehber & Öneriler (real PoeItemSocket icons + Abyss 4-faction & Temple rooms)
            tab.set_atlas_inner_tab(1)
            app.processEvents()
            assert tab.atlas_inner_stack.currentIndex() == 1
            guide_sockets = [
                f for f in tab.atlas_guide_inner.findChildren(QFrame) if f.objectName() == "PoeItemSocket"
            ]
            assert len(guide_sockets) >= 4, f"Expected >=4 PoeItemSocket icons in {tid} guide"
            if tid == "abyss":
                # Verify 4 Abyss faction cards (Amanamu, Kurgal, Ulaman, Any Faction / Anarchy) + Well of Souls
                assert len(guide_sockets) >= 8
                abyss_btns = [b.text().replace("&&", "&") for b in tab.atlas_guide_inner.findChildren(QPushButton)]
                assert any("Vile Treasures" in bt for bt in abyss_btns)
                assert any("Balance of Power" in bt for bt in abyss_btns)
            elif tid == "temple":
                # Verify Vaal Temple unlock steps, 5 rooms & notable jump buttons
                temple_btns = [b.text().replace("&&", "&") for b in tab.atlas_guide_inner.findChildren(QPushButton)]
                temple_notable = load_endgame_guide().temple_guide.key_notables[0]
                assert any(temple_notable in bt for bt in temple_btns)

            # Sub-tab 2: Elde Edilen Eşyalar (category filter chips + 1-click open_market_search_requested)
            tab.set_atlas_inner_tab(2)
            app.processEvents()
            assert tab.atlas_inner_stack.currentIndex() == 2
            assert set(tab._atlas_loot_cat_btns.keys()) == {"all", "keys", "currency", "uniques"}
            mech_items = pedia.mechanics[tid].items
            loot_cards_all = [
                f for f in tab.atlas_loot_inner.findChildren(QFrame) if f.objectName() == "PediaLootCard"
            ]
            assert len(loot_cards_all) == len(mech_items)

            # Filter by uniques and reset to all
            tab._atlas_loot_cat_btns["uniques"].click()
            app.processEvents()
            loot_cards_uniques = [
                f for f in tab.atlas_loot_inner.findChildren(QFrame) if f.objectName() == "PediaLootCard"
            ]
            assert len(loot_cards_uniques) == sum(1 for it in mech_items if it.category == "uniques")
            tab._atlas_loot_cat_btns["all"].click()
            app.processEvents()

            first_item = mech_items[0]
            assert first_item.id in tab._loot_market_btns
            mkt_hits.clear()
            tab._loot_market_btns[first_item.id].click()
            assert mkt_hits == [first_item.market_query]

        # Test All-7 Constellation overview & Vaal Temple notable jump back to sub-tab 0
        tab.set_sub_tab(5)  # Ritual
        tab.set_atlas_inner_tab(0)
        tab.atlas_view_all_btn.click()
        app.processEvents()
        assert tab.atlas_canvas.overview_mode is True
        tab.atlas_view_single_btn.click()
        app.processEvents()
        assert tab.atlas_canvas.overview_mode is False

        temple_notable = load_endgame_guide().temple_guide.key_notables[0]
        tab.set_sub_tab(6)
        tab.set_atlas_inner_tab(1)
        tab.focus_atlas_node("temple", temple_notable)
        app.processEvents()
        assert tab.sub_stack.currentIndex() == 6
        assert tab._selected_tree_id == "temple"
        assert tab.atlas_inner_stack.currentIndex() == 0

        # 3. Top Tab [7]: Conquerors (Canlı Kale Haritası | Sezon Rehberi | Elde Edilen Eşyalar)
        conq_hits.clear()
        tab.set_sub_tab(7)
        app.processEvents()
        assert conq_hits == [False]  # Auto-refresh emitted on first visit
        assert len(tab.conq_inner_btns) == 4
        assert "Canlı Kale Haritası" in tab.conq_inner_btns[0].text().replace("&&", "&")
        assert "Sezon Rehberi" in tab.conq_inner_btns[1].text().replace("&&", "&")
        assert tab.conq_inner_btns[2].text().replace("&&", "&") == "Elde Edilen Eşyalar"
        assert tab.conq_inner_btns[3].text().replace("&&", "&") == "Bosslar & Savaş"

        snap = parse_castles_payload(_sample_castles_payload(100), league="Conquerors of Wraeclast")
        tab.set_conquerors_snapshot(snap)
        tab._on_castle_selected(13)
        tab.conq_refresh_btn.click()
        assert conq_hits[-1] is True
        tab.conq_poe2db_btn.click()
        assert "Conquerors_of_Wraeclast" in url_hits[-1]
        tab.conq_search_edit.setText("13")
        app.processEvents()
        tab.conq_search_edit.setText("")
        app.processEvents()

        tab.set_conquerors_inner_tab(1)
        app.processEvents()
        assert tab.conq_inner_stack.currentIndex() == 1
        conq_guide_sockets = [
            f for f in tab.conq_guide_inner.findChildren(QFrame) if f.objectName() == "PoeItemSocket"
        ]
        assert len(conq_guide_sockets) >= 4

        tab.set_conquerors_inner_tab(2)
        app.processEvents()
        assert tab.conq_inner_stack.currentIndex() == 2
        assert set(tab._conq_loot_cat_btns.keys()) == {"all", "keys", "currency", "uniques"}
        conq_item = pedia.mechanics["conquerors"].items[0]
        assert conq_item.id in tab._loot_market_btns
        mkt_hits.clear()
        tab._loot_market_btns[conq_item.id].click()
        assert mkt_hits == [conq_item.market_query]

        # 4. Top Tab [8]: Atlas Ustaları (Doryani | Hilda | Jado + {Usta} Yetenek Ağacı & Oyun İçi Karşılaşma & Ödüller)
        tab.set_sub_tab(8)
        app.processEvents()
        assert set(tab.master_sel_btns.keys()) == {"doryani", "hilda", "jado"}
        assert len(tab.master_inner_btns) == 2
        assert len(tab._master_btn_refs) == 3
        assert len(tab._glyph_btn_refs) == 12

        for mid, expected_short in (("doryani", "Doryani"), ("hilda", "Hilda"), ("jado", "Jado")):
            tab.master_sel_btns[mid].click()
            app.processEvents()
            assert tab._selected_master_id == mid
            assert tab.master_sel_btns[mid].isChecked() is True
            assert not tab.master_sel_btns[mid].icon().isNull()
            assert tab.master_inner_btns[0].text().replace("&&", "&") == f"{expected_short} Yetenek Ağacı"
            assert tab.master_inner_btns[1].text().replace("&&", "&") == "Oyun İçi Karşılaşma & Ödüller"

            # Inner sub-tab 0: {Usta} Yetenek Ağacı
            tab.set_master_inner_tab(0)
            app.processEvents()
            assert tab.master_inner_stack.currentIndex() == 0
            assert len(tab._glyph_btn_refs) == 12

            # Inner sub-tab 1: Oyun İçi Karşılaşma & Ödüller
            tab.set_master_inner_tab(1)
            app.processEvents()
            assert tab.master_inner_stack.currentIndex() == 1
            enc_sockets = [
                f for f in tab.master_enc_inner.findChildren(QFrame) if f.objectName() == "PoeItemSocket"
            ]
            assert len(enc_sockets) >= 4
            rw0 = pedia.masters[mid].rewards[0]
            assert rw0.id in tab._master_reward_market_btns
            mkt_hits.clear()
            tab._master_reward_market_btns[rw0.id].click()
            assert mkt_hits == [rw0.market_query]

        tab._select_master("hilda")
        assert "mighty_prey" in tab._glyph_btn_refs
        tab._select_master("jado")
        assert "partial_translations" in tab._glyph_btn_refs
        tab._select_master("doryani")
        tab.set_master_inner_tab(0)
        app.processEvents()

        # 5. Top Tab [9]: Rehber · Kontrol (Waystone & Pinnacle | NPC'ler | Kontrol Listesi)
        tab.set_sub_tab(9)
        app.processEvents()
        assert len(tab.ref_inner_btns) == 3
        assert "Waystone & Pinnacle" in tab.ref_inner_btns[0].text().replace("&&", "&")
        assert "NPC" in tab.ref_inner_btns[1].text().replace("&&", "&")
        assert "Kontrol Listesi" in tab.ref_inner_btns[2].text().replace("&&", "&")

        # Sub-tab 0: Waystone & Pinnacle
        tab.set_guide_inner_tab(0)
        app.processEvents()
        assert tab.ref_inner_stack.currentIndex() == 0

        # Sub-tab 1: NPC'ler (category filters + quick jumps)
        tab.set_guide_inner_tab(1)
        app.processEvents()
        assert tab.ref_inner_stack.currentIndex() == 1
        assert set(tab._npc_chip_refs.keys()) == {"all", "conquerors", "trade_craft", "league"}
        tab.npc_jump_exchange_btn.click()
        tab.npc_jump_shop_btn.click()
        tab.npc_jump_craft_btn.click()
        tab.npc_jump_asc_btn.click()
        assert len(ex_hits) >= 1 and len(shop_hits) >= 1 and len(craft_hits) >= 1 and len(asc_hits) >= 1

        # Sub-tab 2: Kontrol Listesi persistence
        tab.set_guide_inner_tab(2)
        app.processEvents()
        assert tab.ref_inner_stack.currentIndex() == 2
        tab._checkbox_refs["doryani_stitch"].setChecked(True)
        tab._checkbox_refs["fix_ele_res_60"].setChecked(True)
        app.processEvents()
        assert load_endgame_checklist(chk_path) == {"doryani_stitch", "fix_ele_res_60"}

        # 6. Live search filtering + auto-tab jump
        tab.search_edit.setText("Amanamu")
        app.processEvents()
        assert "Abyss (" in tab.sub_btns[1].text()
        tab.search_edit.setText("")
        app.processEvents()

        # 7. Language switch across all 12 locales — Top Tab [8] (Masters) must NEVER contain 'NPC' or 'PNJ'
        for lang in ("tr", "en", "zh", "zh_tw", "de", "es", "fr", "ja", "ko", "pt", "ru", "th"):
            set_language(lang)
            tab.retranslate_ui()
            app.processEvents()
            masters_top_txt = tab.sub_btns[8].text().upper()
            assert "NPC" not in masters_top_txt and "PNJ" not in masters_top_txt, (
                f"Unexpected NPC suffix on top tab [8] in {lang}: {tab.sub_btns[8].text()!r}"
            )
        set_language("tr")
        tab.retranslate_ui()
        app.processEvents()
        assert tab.sub_btns[0].text() == "Ana Atlas"

        # 8. Dashboard integration + compact height guardrail
        dash = DashboardWindow(AppConfig(language="tr"))
        dash.setStyleSheet(DARK_QSS)
        dash.resize(1240, 760)
        try:
            assert dash.tabs.count() == 6
            assert dash.tabs.tabText(3) == "Oyun Sonu · Ascendancy"
            assert dash._end_asc_btns["endgame"].text() == "Oyun Sonu"
            assert dash.minimumSizeHint().height() <= 660
            dash.open_endgame_tab(6)
            assert dash.tabs.currentIndex() == 3
            assert dash._end_asc_stack.currentIndex() == 0
            assert dash.endgame_tab.sub_stack.currentIndex() == 6
            assert dash.endgame_tab._selected_tree_id == "temple"
            dash.open_endgame_tab(8)
            assert dash.endgame_tab.sub_stack.currentIndex() == 8
            dash.set_conquerors_snapshot(snap)
            assert len(dash.endgame_tab.castle_canvas._snapshot.castles) == 100
        finally:
            dash.close()
            dash.deleteLater()
    finally:
        tab.close()
        tab.deleteLater()
        _flush_qt_deletes(app)
        set_language("tr")


def test_atlas_choice_nodes_decision_guides_and_connected_presets(monkeypatch) -> None:
    reset_atlas_tree_map_cache()
    clear_endgame_cache()
    amap = load_atlas_tree_map()
    guides = load_atlas_tree_guides()
    assert set(guides.keys()) == set(ATLAS_TREE_ORDER)

    expected_choice_counts = {
        "core": 30,
        "breach": 4,
        "expedition": 6,
        "delirium": 1,
        "ritual": 2,
        "abyss": 4,
        "temple": 1,
    }
    assert sum(expected_choice_counts.values()) == 48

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

    # Verify Balance of Power (965) exact 1..4 in-game sub-options & 1.0.1 Armaments of Evil (59874) 1..3 choice keystone
    bop = abyss_tree.nodes[965]
    assert [(c.index, c.label) for c in bop.choices] == [
        (1, "Amanamu"),
        (2, "Kurgal"),
        (3, "Ulaman"),
        (4, "Any Faction"),
    ]
    armaments = abyss_tree.nodes[59874]
    assert armaments.is_choice is True and len(armaments.choices) == 3

    # Verify Core 1.0.1 The Chosen Path (55675, 6 options) & Divine Power (23554)
    core_tree = amap.trees["core"]
    assert core_tree.nodes[55675].name == "The Chosen Path"
    assert len(core_tree.nodes[55675].choices) == 6
    assert core_tree.nodes[23554].name == "Divine Power"

    # Verify all 172 Choice/Notable nodes (+5 Core Unique Map nodes = 177 total guides), 48 Choice Keystones, and 21 BFS-connected Meta Presets
    total_choice_and_notable_guides = 0
    for tid in ATLAS_TREE_ORDER:
        tree = amap.trees[tid]
        tg = guides[tid]
        assert tg.signature_node_id in tree.nodes
        choice_nodes = [n for n in tree.nodes.values() if n.is_choice]
        assert len(choice_nodes) == expected_choice_counts[tid], f"{tid} choice count mismatch"

        for nid, ng in tg.nodes.items():
            assert nid in tree.nodes, f"Orphan guide entry {tid}/{nid}"
            assert ng.tier in ("S", "A", "B", "Trap")
            for lang in ("tr", "en", "zh"):
                assert loc_text(ng.what_it_does, lang), f"Missing what_it_does {tid}/{nid}/{lang}"
                assert loc_text(ng.decision_guide, lang), f"Missing decision_guide {tid}/{nid}/{lang}"
            assert loc_text(ng.decision_guide, "tr") != loc_text(ng.decision_guide, "en")

        for nid, nd in tree.nodes.items():
            if nd.kind not in ("choice", "keystone", "notable"):
                continue
            total_choice_and_notable_guides += 1
            ng = tg.nodes.get(nid)
            assert ng is not None, f"Missing decision guide for {tid}/{nid} ({nd.name})"

            if nd.is_choice:
                assert ng.is_choice is True
                assert len(ng.options) == len(nd.choices), f"{tid}/{nid} option_guides count != choices"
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
            assert 0 < pr.points <= pr.cap == tg.cap
            assert pr.source_credit
            assert pr.source_url.startswith("https://")
            for lang in ("tr", "en", "zh"):
                assert loc_text(pr.name, lang)
                assert loc_text(pr.summary, lang)
            alloc_choices = {nid for nid in pr.allocated_node_ids if tree.nodes[nid].is_choice}
            assert alloc_choices <= set(pr.selected_choices.keys()), (
                f"Missing choice selection in {tid}/{pr.id}: {alloc_choices - set(pr.selected_choices.keys())}"
            )
            for c_nid, opt_idx in pr.selected_choices.items():
                assert c_nid in pr.allocated_node_ids, f"Unallocated choice {c_nid} in {tid}/{pr.id}"
                assert c_nid in tg.nodes
                assert 1 <= opt_idx <= len(tg.nodes[c_nid].options)

    assert total_choice_and_notable_guides == 172
    assert sum(len(tg.nodes) for tg in guides.values()) == 177
    assert 23554 in guides["core"].presets[0].allocated_node_ids  # Divine Power route climbs to apex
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
    assert recommend_choice_option("core", 55675, None, "currency_fast") == 1   # Strongboxes
    assert recommend_choice_option("core", 55675, None, "boss_rush") == 6       # Summoning Circles

    fire_minion = BuildProfile(level=90, damage_types=["fire", "chaos"], playstyle_tags=["minion"], defence_layers=["armour"])
    ev_bow = BuildProfile(level=90, damage_types=["lightning"], playstyle_tags=["bow", "projectile"], defence_layers=["evasion"])
    low_lv = BuildProfile(level=72, damage_types=["phys"], playstyle_tags=["melee"], defence_layers=["armour"])
    assert recommend_choice_option("abyss", 965, fire_minion, "build_auto") == 1  # Amanamu
    assert recommend_choice_option("abyss", 965, ev_bow, "build_auto") == 3       # Ulaman
    assert recommend_choice_option("abyss", 35469, low_lv, "currency_fast") == 3      # <80 safe +20% extra Abyss
    assert recommend_choice_option("expedition", 42673, low_lv, "currency_fast") == 2  # <80 safe 0 Runic Mods
    assert recommend_choice_option("ritual", 20223, low_lv, "currency_fast") == 1      # <80 safe 0 extra altar damage
    assert recommend_choice_option("core", 1242, fire_minion, "build_auto") == 3       # 1.0.1 Well-equipped Opponents -> Int
    assert recommend_choice_option("core", 1242, ev_bow, "build_auto") == 2            # 1.0.1 Well-equipped Opponents -> Dex
    assert recommend_choice_option("core", 8652, low_lv, "build_auto") == 1            # 1.0.1 Craftsman's Creed -> Str
    assert recommend_choice_option("core", 8652, low_lv, "xp_safe") == 4               # 1.0.1 Craftsman's Creed xp_safe -> No Prefix
    assert recommend_choice_option("core", 16758, low_lv, "boss_rush") == 1            # <80 The Journey Ahead safe +10% Pack Size
    assert recommend_choice_option("abyss", 59874, low_lv, "build_auto") == 3          # <80 Armaments of Evil max Sockets
    assert recommend_choice_option("abyss", 59874, fire_minion, "build_auto") == 2     # Lv90+ Armaments of Evil 10% 2x Desecrated
    assert recommend_choice_option("abyss", 25524, fire_minion, "build_auto") == 2     # Vile Treasures -> Omens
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

        # Switch to Abyss (Top Tab [1]): Vile Treasures (25524) auto-selected with 1/2/3 options & MisoxShiru 33/35 preset active
        tab._select_tree("abyss")
        app.processEvents()
        app.processEvents()

        assert tab.sub_stack.currentIndex() == 1
        assert tab.atlas_canvas.selected_node == ("abyss", 25524)
        assert not tab.atlas_choice_box.isHidden()
        assert not tab.atlas_node_guide_box.isHidden()
        assert not tab.atlas_node_tier_pill.isHidden()
        assert tab.atlas_node_tier_pill.text() == "TIER S"
        assert set(tab._choice_opt_refs.keys()) == {1, 2, 3}
        assert tab.atlas_canvas.active_choice("abyss", 25524) == 2
        assert len(tab.atlas_canvas.allocated_ids("abyss")) == 34  # 33 pts + start node
        assert "33/35" in tab.atlas_cap_pill.text()
        assert "(33/35)" in tab._tree_btn_refs["abyss"].toolTip()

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
        assert "24/35" in tab.atlas_cap_pill.text()
        assert "(24/35)" in tab._tree_btn_refs["abyss"].toolTip()

        # Free View clears allocated gold path
        tab._preset_btn_refs["__free__"].click()
        app.processEvents()
        assert len(tab.atlas_canvas.allocated_ids("abyss")) == 0
        assert "0/35" in tab.atlas_cap_pill.text()
        assert "(0/35)" in tab._tree_btn_refs["abyss"].toolTip()

        # Re-activate MisoxShiru preset and test Breach Trap badge + Core 6-option compact grid + Divine Power apex
        tab._preset_btn_refs["abyss_misox_omen_currency"].click()
        app.processEvents()

        tab.focus_atlas_node("breach", "Reactive Hiveseeding")
        app.processEvents()
        assert tab.sub_stack.currentIndex() == 2
        assert "TUZAK" in tab.atlas_node_tier_pill.text()
        assert tab.atlas_choice_box.isHidden()
        assert not tab.atlas_node_guide_box.isHidden()

        tab.focus_atlas_node("core", "The Chosen Path")
        app.processEvents()
        assert tab.sub_stack.currentIndex() == 0
        assert tab.atlas_canvas.selected_node == ("core", 55675)
        assert set(tab._choice_opt_refs.keys()) == {1, 2, 3, 4, 5, 6}
        tab._choice_opt_refs[3].click()
        app.processEvents()
        assert tab.atlas_canvas.active_choice("core", 55675) == 3

        tab.focus_atlas_node("core", "Divine Power")
        app.processEvents()
        assert tab.atlas_canvas.selected_node == ("core", 23554)
        assert tab.atlas_choice_box.isHidden()
        assert not tab.atlas_node_guide_box.isHidden()
        assert tab.atlas_node_tier_pill.text() == "TIER S"

        # Abyss -> Rehber & Öneriler inner sub-tab Vile Treasures jump button jumps to Abyss Atlas Ağacı
        tab.set_sub_tab(1)
        tab.set_atlas_inner_tab(1)
        app.processEvents()
        vile_jump_btn = next(
            b for b in tab.atlas_guide_inner.findChildren(QPushButton) if "Vile Treasures" in b.text()
        )
        vile_jump_btn.click()
        app.processEvents()
        assert tab.sub_stack.currentIndex() == 1
        assert tab.atlas_inner_stack.currentIndex() == 0
        assert tab.atlas_canvas.selected_node == ("abyss", 25524)
    finally:
        tab.close()
        tab.deleteLater()
        _flush_qt_deletes(app)
        set_language("tr")


def test_endgame_dashboard_no_horizontal_clip_or_frame1_squash_and_reload(tmp_path: Path, capsys) -> None:
    # 1. Verify PoE 2 1.0.1 bundled guides & stage jump targets resolve 100% across all 7 trees
    amap_check = load_atlas_tree_map()
    guides_check = load_atlas_tree_guides()
    eguide_check = load_endgame_guide()
    assert sum(len(t.nodes) for t in guides_check.values()) == 177
    assert sum(len(t.presets) for t in guides_check.values()) == 21
    for tr_guide in eguide_check.atlas_trees:
        t_graph = amap_check.trees[tr_guide.id]
        for st in tr_guide.stages:
            for sn in st.nodes:
                assert match_recommended_node_ids(t_graph, [sn.name]), (
                    f"Unresolved 1.0.1 stage jump target in {tr_guide.id}: {sn.name!r}"
                )

    # 2. DashboardWindow responsive stress test (720px, 960px, 1380px + 680px compact),
    #    tr/en/zh/de hot-switch, zero horizontal overflow, frame-1 zero squash, reload_data, and zero QWidget::mapTo warnings
    app = QApplication.instance() or QApplication([])
    qt_messages: list[str] = []

    def _qt_msg_handler(_mode, _ctx, message: str) -> None:
        qt_messages.append(message)

    prev_handler = qInstallMessageHandler(_qt_msg_handler)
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

        # Stage focus_btn ("⌖") in Rehber & Öneriler must have padding:0px and jump to sub-tab 0 when clicked
        tab.set_atlas_inner_tab(1)
        app.processEvents()
        focus_btns = [b for b in tab.atlas_guide_inner.findChildren(QPushButton) if b.text() == "⌖"]
        assert focus_btns
        for fb in focus_btns:
            assert "padding:0px" in fb.styleSheet()
        focus_btns[0].click()
        app.processEvents()
        assert tab.atlas_inner_stack.currentIndex() == 0

        # Hot-data reload_data must update AtlasTreeCanvas._map and reload pedia data cleanly
        old_map = tab.atlas_canvas._map
        old_pedia = tab._pedia
        tab.reload_data()
        assert tab.atlas_canvas._map is tab._atlas_map
        assert tab.atlas_canvas._map is not old_map
        assert tab._pedia is not old_pedia

        # Compact portrait check at < 720px DashboardWindow (680x480)
        dash.open_endgame_tab(8)
        dash.resize(680, 480)
        app.processEvents()
        assert tab.master_tablet.is_compact_portrait_mode() is True
        assert tab.minimumSizeHint().height() <= 440

        # Responsive width stress test (680px, 720px, 960px, 1380px, 1920px) + tr/en/zh/de/fr/es hot-switch
        # across ALL 10 top tabs & all nested sub-tabs with zero horizontal overflow
        test_resolutions = ((680, 560), (720, 620), (960, 720), (1380, 860), (1920, 1040))
        for lang in ("tr", "en", "zh", "de", "fr", "es"):
            set_language(lang)
            tab.retranslate_ui()
            app.processEvents()

            for top_idx in range(10):
                tab.set_sub_tab(top_idx)
                app.processEvents()

                if top_idx < 7:
                    for w, h in test_resolutions:
                        dash.resize(w, h)
                        app.processEvents()
                        assert tab.master_tablet.is_compact_portrait_mode() is (w < 720)
                        if w >= 1155:
                            assert dash.minimumSizeHint().height() <= 660
                        assert tab.minimumSizeHint().height() <= 440
                        assert tab.mode_frame.width() <= tab.width(), (
                            f"Top mode_frame overflow at {w}x{h} lang={lang}: {tab.mode_frame.width()} > {tab.width()}"
                        )
                        for inner_i, scroll, inner in (
                            (0, tab.atlas_detail_scroll, tab.atlas_detail_inner),
                            (1, tab.atlas_guide_scroll, tab.atlas_guide_inner),
                            (2, tab.atlas_loot_scroll, tab.atlas_loot_inner),
                        ):
                            tab.set_atlas_inner_tab(inner_i)
                            app.processEvents()
                            assert inner.width() <= scroll.viewport().width(), (
                                f"Atlas[{TOP_TAB_ORDER[top_idx]}] inner={inner_i} horizontal overflow at {w}x{h} "
                                f"lang={lang}: inner={inner.width()} > vp={scroll.viewport().width()}"
                            )
                            if inner_i == 0:
                                assert tab.atlas_right_inner.width() <= tab.atlas_right_scroll.viewport().width(), (
                                    f"Atlas[{TOP_TAB_ORDER[top_idx]}] right_scroll horizontal overflow at {w}x{h} "
                                    f"lang={lang}: right_inner={tab.atlas_right_inner.width()} > "
                                    f"rvp={tab.atlas_right_scroll.viewport().width()}"
                                )
                elif top_idx == 7:
                    for w, h in test_resolutions:
                        dash.resize(w, h)
                        app.processEvents()
                        assert tab.mode_frame.width() <= tab.width()
                        for inner_i, scroll, inner in (
                            (0, tab.conq_map_scroll, tab.conq_map_inner),
                            (1, tab.conq_guide_scroll, tab.conq_guide_inner),
                            (2, tab.conq_loot_scroll, tab.conq_loot_inner),
                        ):
                            tab.set_conquerors_inner_tab(inner_i)
                            app.processEvents()
                            assert inner.width() <= scroll.viewport().width(), (
                                f"Conquerors inner={inner_i} horizontal overflow at {w}x{h} "
                                f"lang={lang}: inner={inner.width()} > vp={scroll.viewport().width()}"
                            )
                elif top_idx == 8:
                    for mid in ("doryani", "hilda", "jado"):
                        tab._select_master(mid)
                        for w, h in test_resolutions:
                            dash.resize(w, h)
                            app.processEvents()
                            assert tab.master_tablet.is_compact_portrait_mode() is (w < 720)
                            assert tab.mode_frame.width() <= tab.width()
                            for inner_i, scroll, inner in (
                                (0, tab.master_tree_scroll, tab.master_tree_inner),
                                (1, tab.master_enc_scroll, tab.master_enc_inner),
                            ):
                                tab.set_master_inner_tab(inner_i)
                                app.processEvents()
                                assert inner.width() <= scroll.viewport().width(), (
                                    f"Master={mid} inner={inner_i} horizontal overflow at {w}x{h} "
                                    f"lang={lang}: inner={inner.width()} > vp={scroll.viewport().width()}"
                                )
                elif top_idx == 9:
                    for w, h in test_resolutions:
                        dash.resize(w, h)
                        app.processEvents()
                        assert tab.mode_frame.width() <= tab.width()
                        for inner_i, scroll, inner in (
                            (0, tab.rules_scroll, tab.rules_inner),
                            (1, tab.npcs_scroll, tab.npcs_inner),
                            (2, tab.chk_scroll, tab.chk_inner),
                        ):
                            tab.set_guide_inner_tab(inner_i)
                            app.processEvents()
                            assert inner.width() <= scroll.viewport().width(), (
                                f"Guide/Ref inner={inner_i} horizontal overflow at {w}x{h} "
                                f"lang={lang}: inner={inner.width()} > vp={scroll.viewport().width()}"
                            )
            _flush_qt_deletes(app)

        map_to_warnings = [m for m in qt_messages if "QWidget::mapTo" in m]
        assert not map_to_warnings, f"Unexpected QWidget::mapTo warnings: {map_to_warnings}"
        captured_err = capsys.readouterr().err
        assert "QWidget::mapTo" not in captured_err
    finally:
        qInstallMessageHandler(prev_handler)
        dash.close()
        dash.deleteLater()
        _flush_qt_deletes(app)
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
    tab.set_sub_tab(8)
    tab.set_master_inner_tab(0)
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

        # Click every _MasterLoadoutCard across all 3 Masters + verify outer master_sel_btns sync
        persisted_expected: dict[str, tuple[str, ...]] = {}
        for mid in ("doryani", "hilda", "jado"):
            tab._master_btn_refs[mid].click()
            app.processEvents()
            assert tab._selected_master_id == mid
            assert tab.master_sel_btns[mid].isChecked() is True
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

            # Leave lead meta loadout [0] active for persistence check
            tab._loadout_btn_refs[0].click()
            app.processEvents()
            persisted_expected[mid] = tab._loadout_btn_refs[0].glyph_ids

        # Localized glyph search (Turkish name_i18n) matches Top Tab [8] (Atlas Ustaları)
        tab.search_edit.setText("Eti Dik")
        app.processEvents()
        assert "(0)" not in tab.sub_btns[8].text()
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
            tab_fresh.deleteLater()

        # Narrow < 720px DashboardWindow check (680x560) showing compact top portrait strip & stacked layout
        dash = DashboardWindow(AppConfig(language="tr"))
        dash.setStyleSheet(DARK_QSS)
        dash.resize(680, 560)
        dash.show()
        dash.open_endgame_tab(8)
        app.processEvents()
        try:
            assert dash.endgame_tab.master_tablet.is_compact_portrait_mode() is True
            dash.open_endgame_tab(9)
            dash.endgame_tab.set_guide_inner_tab(1)
            app.processEvents()
            assert (
                dash.endgame_tab.npcs_inner.width()
                <= dash.endgame_tab.npcs_scroll.viewport().width()
            )
        finally:
            dash.close()
            dash.deleteLater()
    finally:
        tab.close()
        tab.deleteLater()
        _flush_qt_deletes(app)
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

    # 1. Verify all 7 stone backdrops, 9 Precursor node frames, 7 start medallions, 6 league buttons,
    #    100% of amap.icons (87/87), and all 274/274 non-start node circular icons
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

    assert len(amap.icons) == 87
    for icon_key in amap.icons:
        act_pm, dim_pm = get_atlas_skill_icon_pair(icon_key)
        assert not act_pm.isNull(), f"Null active circular pixmap for amap.icons entry {icon_key!r}"
        assert not dim_pm.isNull(), f"Null dimmed circular pixmap for amap.icons entry {icon_key!r}"
        assert (act_pm.width(), act_pm.height()) == (76, 76)
        assert (dim_pm.width(), dim_pm.height()) == (76, 76)
        act_img = act_pm.toImage()
        dim_img = dim_pm.toImage()
        assert act_img != dim_img, f"Dimmed pixmap identical to active for {icon_key!r}"
        assert act_img.pixelColor(0, 0).alpha() == 0, f"Expected transparent circular mask corner on {icon_key!r}"
        assert act_img.pixelColor(38, 38).alpha() == 255, f"Expected opaque center disc on {icon_key!r}"

    non_start_count = 0
    for tid in ATLAS_TREE_ORDER:
        for nd in amap.trees[tid].nodes.values():
            if nd.kind == "start":
                continue
            non_start_count += 1
            assert nd.icon in amap.icons, f"Node icon {nd.icon!r} missing from amap.icons ({tid}/{nd.node_id})"
            act_pm, dim_pm = get_atlas_skill_icon_pair(nd.icon)
            assert not act_pm.isNull(), f"Null active circular icon for {tid}/{nd.node_id} ({nd.icon})"
            assert not dim_pm.isNull(), f"Null dimmed circular icon for {tid}/{nd.node_id} ({nd.icon})"
            assert (act_pm.width(), act_pm.height()) == (76, 76)
            assert (dim_pm.width(), dim_pm.height()) == (76, 76)
            assert act_pm.toImage() != dim_pm.toImage(), f"Dimmed socket identical to active for {nd.icon}"
    assert non_start_count == 274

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
        assert "0/36" in tab.atlas_cap_pill.text()
        assert "(0/36)" in tab._tree_btn_refs["temple"].toolTip()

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
        assert "6/36" in tab.atlas_cap_pill.text()
        assert "(6/36)" in tab._tree_btn_refs["temple"].toolTip()
        assert tab.atlas_preset_wrap.findChild(type(tab.dna_pill), "AtlasCustomRoutePill") is not None

        # Toggle intermediate node Bloodrite Vestments (20973) -> prunes disconnected downstream nodes (57157, 6151)
        assert 20973 in alloc_6
        assert tab.toggle_atlas_node_allocation("temple", 20973) is True
        app.processEvents()
        alloc_pruned = tab.atlas_canvas.allocated_ids("temple")
        assert 20973 not in alloc_pruned and 6151 not in alloc_pruned
        assert is_connected_atlas_path(temple_graph, alloc_pruned)
        assert len(alloc_pruned - {14255}) == 3
        assert "3/36" in tab.atlas_cap_pill.text()
        assert "(3/36)" in tab._tree_btn_refs["temple"].toolTip()

        # Right-Click on Atziri's Assets (6151) on canvas re-allocates shortest path (+3P -> 6/36)
        atziri_sp = tab.atlas_canvas._world_to_screen(float(atziri_nd.x), float(atziri_nd.y))
        _send_canvas_mouse_click(tab.atlas_canvas, atziri_sp, Qt.MouseButton.RightButton)
        app.processEvents()
        assert 6151 in tab.atlas_canvas.allocated_ids("temple")
        assert "6/36" in tab.atlas_cap_pill.text()
        assert "(6/36)" in tab._tree_btn_refs["temple"].toolTip()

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
        assert "5/36" in tab.atlas_cap_pill.text()
        assert "(5/36)" in tab._tree_btn_refs["temple"].toolTip()

        # Inspector plan chip button click allocates selected node 6151 back to (6/36)
        assert tab.atlas_canvas.selected_node == ("temple", 6151)
        tab.atlas_node_plan_btn.click()
        app.processEvents()
        assert 6151 in tab.atlas_canvas.allocated_ids("temple")
        assert "6/36" in tab.atlas_cap_pill.text()
        assert "(6/36)" in tab._tree_btn_refs["temple"].toolTip()

        # Start node hides planner toggle button and cannot be removed
        tab.atlas_canvas.select_node("temple", 14255)
        tab._on_atlas_node_selected("temple", 14255)
        assert tab.atlas_node_plan_btn.isHidden()
        assert tab.toggle_atlas_node_allocation("temple", 14255) is False

        # Core cap (75/75 out of 80 allocatable 1.0.1 Core nodes) enforcement check
        tab._select_tree("core")
        tab._preset_btn_refs["__free__"].click()
        app.processEvents()
        core_graph = amap.trees["core"]
        for cand_nid in sorted(core_graph.nodes):
            if cand_nid == core_graph.start_id:
                continue
            cur_core = tab.atlas_canvas.allocated_ids("core")
            used_core = len(cur_core - {core_graph.start_id})
            if used_core >= 75:
                break
            step_path = shortest_atlas_path_to_node(core_graph, cur_core, cand_nid)
            if 0 < len(step_path) <= (75 - used_core):
                assert tab.toggle_atlas_node_allocation("core", cand_nid) is True

        cur_core = tab.atlas_canvas.allocated_ids("core")
        used_core = len(cur_core - {core_graph.start_id})
        assert used_core == 75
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
        tab.deleteLater()
        _flush_qt_deletes(app)

    # 3. High-DPI (2x Retina) PoE 2 1.0.1 Mobalytics 1:1 visual verification PNGs
    if ARTIFACT_DIR.is_dir():
        def _save_hidpi(widget, filename: str, dpr: int = 2) -> None:
            pm = QPixmap(widget.width() * dpr, widget.height() * dpr)
            pm.setDevicePixelRatio(float(dpr))
            widget.render(pm)
            assert pm.save(str(ARTIFACT_DIR / filename))

        preview_tab = EndgameTabWidget(checklist_path=tmp_path / "chk_v164_preview.json")
        preview_tab.setStyleSheet(DARK_QSS)
        preview_tab.resize(1460, 1380)
        preview_tab.show()
        app.processEvents()
        try:
            # 3a. Tümü (7 Ağaç) constellation view: central Core monolith + 3 left + 3 right medallions
            preview_tab._select_tree("core")
            preview_tab._set_atlas_overview(True)
            preview_tab.atlas_canvas.setMinimumHeight(760)
            preview_tab._sync_atlas_scroll_geometry()
            app.processEvents()
            preview_tab.atlas_canvas.fit_current()
            preview_tab.atlas_canvas.select_node("core", 23554)
            preview_tab._on_atlas_node_selected("core", 23554)
            preview_tab.atlas_detail_scroll.verticalScrollBar().setValue(0)
            app.processEvents()
            _save_hidpi(preview_tab, "atlas_v164_all7_moba_match.png")

            # 3b. Ana Atlas single-tree view with Divine Power route allocated & Divine Power inspected
            preview_tab._set_atlas_overview(False)
            preview_tab._select_tree("core")
            preview_tab._preset_btn_refs["core_divine_power_tablet_engine"].click()
            preview_tab.atlas_canvas.setMinimumHeight(740)
            preview_tab.resize(1460, 1400)
            preview_tab._sync_atlas_scroll_geometry()
            app.processEvents()
            preview_tab.atlas_canvas.fit_current()
            preview_tab.atlas_canvas.select_node("core", 23554)
            preview_tab._on_atlas_node_selected("core", 23554)
            preview_tab.atlas_detail_scroll.verticalScrollBar().setValue(0)
            app.processEvents()
            _save_hidpi(preview_tab, "atlas_v164_core_divine_power.png")

            # 3c. Abyss 1.0 single-tree view with 33/35 route & Vile Treasures [1/2/3] inspected
            preview_tab._select_tree("abyss")
            preview_tab._preset_btn_refs["abyss_misox_omen_currency"].click()
            preview_tab.atlas_canvas.setMinimumHeight(680)
            preview_tab.resize(1460, 1520)
            preview_tab._sync_atlas_scroll_geometry()
            app.processEvents()
            preview_tab.atlas_canvas.fit_current()
            preview_tab.atlas_canvas.select_node("abyss", 25524)
            preview_tab._on_atlas_node_selected("abyss", 25524)
            preview_tab.atlas_detail_scroll.verticalScrollBar().setValue(0)
            app.processEvents()
            _save_hidpi(preview_tab, "atlas_v164_abyss_10_tree.png")
        finally:
            preview_tab.close()
            preview_tab.deleteLater()
            _flush_qt_deletes(app)

    set_language("tr")


def test_atlas_left_tree_right_explanations_split_and_responsive_reflow(tmp_path: Path, capsys) -> None:
    app = QApplication.instance() or QApplication([])
    set_language("tr")
    amap = load_atlas_tree_map()
    qt_messages: list[str] = []

    def _qt_msg_handler(_mode, _ctx, message: str) -> None:
        qt_messages.append(message)

    prev_handler = qInstallMessageHandler(_qt_msg_handler)
    try:
        # 1. Legacy pre-v1.63 ui_layout ("endgame_atlas": [230, 950]) must NOT override the 35%/65% split
        legacy_cfg = AppConfig(language="tr", ui_layout={"splitters": {"endgame_atlas": [230, 950]}})
        dash_legacy = DashboardWindow(legacy_cfg)
        dash_legacy.setStyleSheet(DARK_QSS)
        dash_legacy.resize(1380, 860)
        dash_legacy.show()
        dash_legacy.open_endgame_tab(0)
        app.processEvents()
        try:
            leg_sizes = dash_legacy.endgame_tab.atlas_splitter.sizes()
            assert len(leg_sizes) == 2 and sum(leg_sizes) > 0
            leg_ratio = leg_sizes[0] / sum(leg_sizes)
            assert 0.28 <= leg_ratio <= 0.42, f"Legacy splitter config leaked into v1.64.1 split: {leg_sizes}"
        finally:
            dash_legacy.close()
            dash_legacy.deleteLater()
            _flush_qt_deletes(app)

        # 2. Standalone EndgameTabWidget horizontal (1380x860) -> vertical (720x620, 680x560) -> restored horizontal
        standalone_tab = EndgameTabWidget(checklist_path=tmp_path / "chk_split_standalone.json")
        standalone_tab.setStyleSheet(DARK_QSS)
        standalone_tab.resize(1380, 860)
        standalone_tab.show()
        app.processEvents()
        try:
            assert standalone_tab.atlas_splitter.isVisible() is True
            assert standalone_tab.atlas_splitter.orientation() == Qt.Orientation.Horizontal
            st_sz = standalone_tab.atlas_splitter.sizes()
            assert 0.28 <= (st_sz[0] / sum(st_sz)) <= 0.42
            for nw, nh in ((720, 620), (680, 560)):
                standalone_tab.resize(nw, nh)
                app.processEvents()
                assert standalone_tab.atlas_splitter.orientation() == Qt.Orientation.Vertical
                assert (
                    standalone_tab.atlas_splitter.widget(0).geometry().y()
                    < standalone_tab.atlas_splitter.widget(1).geometry().y()
                )
            standalone_tab.resize(1380, 860)
            app.processEvents()
            assert standalone_tab.atlas_splitter.orientation() == Qt.Orientation.Horizontal
            st_restored = standalone_tab.atlas_splitter.sizes()
            assert 0.28 <= (st_restored[0] / sum(st_restored)) <= 0.42
        finally:
            standalone_tab.close()
            standalone_tab.deleteLater()
            _flush_qt_deletes(app)

        # 3. DashboardWindow desktop widths (1380x860 & 1920x1040) across ALL 7 Atlas trees
        #    (Ana Atlas + Abyss, Breach, Delirium, Expedition, Ritual, Vaal Temple)
        profile = BuildProfile(
            level=88,
            damage_types=["fire", "lightning"],
            playstyle_tags=["attack", "bleed"],
            defence_layers=["armour", "evasion"],
            fire_res=75,
            cold_res=75,
            lightning_res=75,
            chaos_res=45,
            spirit_total=160,
            spirit_reserved=140,
        )
        dash = DashboardWindow(AppConfig(language="tr"))
        dash.setStyleSheet(DARK_QSS)
        dash.endgame_tab.set_build_profile(profile)
        dash.resize(1380, 860)
        dash.show()
        dash.open_endgame_tab(0)
        app.processEvents()
        try:
            tab = dash.endgame_tab
            assert tab.atlas_splitter.count() == 2
            left_pane = tab.atlas_splitter.widget(0)
            right_pane = tab.atlas_splitter.widget(1)
            assert left_pane is tab.atlas_left_tree_card
            assert right_pane is tab.atlas_right_scroll
            assert left_pane.isAncestorOf(tab.atlas_canvas)
            assert right_pane.isAncestorOf(tab.atlas_preset_wrap)
            assert right_pane.isAncestorOf(tab.atlas_inspector_card)
            assert right_pane.isAncestorOf(tab.atlas_quick_stages_wrap)

            for w, h in ((1380, 860), (1920, 1040)):
                dash.resize(w, h)
                app.processEvents()
                for idx, tid in enumerate(ATLAS_TOP_TAB_IDS):
                    tab.set_sub_tab(idx)
                    tab.set_atlas_inner_tab(0)
                    tab._set_atlas_overview(False)
                    app.processEvents()

                    assert tab.atlas_splitter.isVisible() is True, f"{tid} @ {w}x{h} splitter not visible"
                    assert tab.atlas_splitter.orientation() == Qt.Orientation.Horizontal, (
                        f"{tid} @ {w}x{h} expected Horizontal splitter"
                    )
                    assert left_pane.geometry().x() < right_pane.geometry().x(), (
                        f"{tid} @ {w}x{h} left pane x={left_pane.geometry().x()} >= right x={right_pane.geometry().x()}"
                    )
                    assert tab.atlas_canvas.isVisible() is True
                    assert tab.atlas_preset_wrap.isVisible() is True
                    assert tab.atlas_inspector_card.isVisible() is True
                    assert tab.atlas_quick_stages_wrap.isVisible() is True

                    canvas_x = tab.atlas_canvas.mapTo(tab.atlas_splitter, QPoint(0, 0)).x()
                    preset_x = tab.atlas_preset_wrap.mapTo(tab.atlas_splitter, QPoint(0, 0)).x()
                    inspector_x = tab.atlas_inspector_card.mapTo(tab.atlas_splitter, QPoint(0, 0)).x()
                    assert canvas_x < preset_x and canvas_x < inspector_x, (
                        f"{tid} @ {w}x{h} canvas_x={canvas_x} not left of preset_x={preset_x} / inspector_x={inspector_x}"
                    )

                    sz = tab.atlas_splitter.sizes()
                    assert len(sz) == 2 and sum(sz) > 0
                    ratio = sz[0] / sum(sz)
                    geom_ratio = left_pane.width() / (left_pane.width() + right_pane.width())
                    assert 0.28 <= ratio <= 0.42, f"{tid} @ {w}x{h} ratio={ratio:.4f} out of [0.28, 0.42] (sz={sz})"
                    assert 0.28 <= geom_ratio <= 0.42, (
                        f"{tid} @ {w}x{h} geom_ratio={geom_ratio:.4f} out of [0.28, 0.42]"
                    )

                    # Verify tree nodes auto-fit cleanly inside the left canvas pane without clipping or tiny scale
                    cw, ch = tab.atlas_canvas.width(), tab.atlas_canvas.height()
                    pts = [
                        tab.atlas_canvas._world_to_screen(float(nd.x), float(nd.y))
                        for nd in amap.trees[tid].nodes.values()
                    ]
                    min_sx = min(p.x() for p in pts)
                    max_sx = max(p.x() for p in pts)
                    min_sy = min(p.y() for p in pts)
                    max_sy = max(p.y() for p in pts)
                    assert min_sx >= 0.0 and max_sx <= cw and min_sy >= 0.0 and max_sy <= ch, (
                        f"{tid} @ {w}x{h} tree clipped outside canvas {cw}x{ch}: "
                        f"x=[{min_sx:.1f}, {max_sx:.1f}], y=[{min_sy:.1f}, {max_sy:.1f}]"
                    )
                    span_pct = max((max_sx - min_sx) / cw, (max_sy - min_sy) / ch)
                    assert span_pct >= 0.55, f"{tid} @ {w}x{h} tree rendered too small (span_pct={span_pct:.2f})"
                _flush_qt_deletes(app)

            # Quick-stage focus button ("⌖") inside right pane focuses node on left canvas
            tab.set_sub_tab(0)
            tab.set_atlas_inner_tab(0)
            app.processEvents()
            quick_focus_btns = [
                b for b in tab.atlas_quick_stages_wrap.findChildren(QPushButton) if b.text() == "⌖"
            ]
            assert quick_focus_btns
            quick_focus_btns[0].click()
            app.processEvents()
            assert tab.atlas_inner_stack.currentIndex() == 0
            assert tab.atlas_canvas.selected_node is not None
            assert tab.atlas_canvas.selected_node[0] == "core"

            # 4. Narrow widths (< 860px: 720x680, 720x620, 680x560) switch to single-scrollbar top-aligned Vertical
            #    with 100% fitted tree; widening back to 1380x860 restores Horizontal ~35%/65%
            tab._select_tree("core")
            app.processEvents()
            for nw, nh in ((720, 680), (720, 620), (680, 560)):
                dash.resize(nw, nh)
                tab.atlas_canvas.fit_current()
                app.processEvents()
                assert tab.atlas_splitter.orientation() == Qt.Orientation.Vertical, (
                    f"Expected Vertical orientation at {nw}x{nh}"
                )
                assert left_pane.geometry().y() < right_pane.geometry().y(), (
                    f"Expected tree pane above explanations pane at {nw}x{nh}"
                )
                assert 260 <= tab.atlas_left_tree_card.height() <= 325, (
                    f"Unexpected vertical tree card height at {nw}x{nh}: {tab.atlas_left_tree_card.height()}"
                )
                assert tab.atlas_detail_scroll.verticalScrollBar().value() == 0
                assert tab.atlas_right_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
                assert not tab.atlas_right_scroll.verticalScrollBar().isVisible(), (
                    f"Double-nested vertical scrollbar detected at {nw}x{nh}"
                )
                assert tab.atlas_detail_inner.height() >= tab.atlas_detail_inner.sizeHint().height() - 4
                assert tab.atlas_detail_inner.width() <= tab.atlas_detail_scroll.viewport().width()
                assert tab.atlas_right_inner.width() <= tab.atlas_right_scroll.viewport().width()

                # Verify 100% of Ana Atlas nodes (Atlas Start through Divine Power) fit inside vertical canvas
                vcw, vch = tab.atlas_canvas.width(), tab.atlas_canvas.height()
                v_pts = [
                    tab.atlas_canvas._world_to_screen(float(nd.x), float(nd.y))
                    for nd in amap.trees["core"].nodes.values()
                ]
                assert min(p.x() for p in v_pts) >= 0.0 and max(p.x() for p in v_pts) <= vcw
                assert min(p.y() for p in v_pts) >= 0.0 and max(p.y() for p in v_pts) <= vch

            dash.resize(1380, 860)
            app.processEvents()
            assert tab.atlas_splitter.orientation() == Qt.Orientation.Horizontal
            assert tab.atlas_right_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
            assert left_pane.geometry().x() < right_pane.geometry().x()
            restored_sz = tab.atlas_splitter.sizes()
            restored_ratio = restored_sz[0] / sum(restored_sz)
            assert 0.28 <= restored_ratio <= 0.42, (
                f"Restored 1380x860 ratio={restored_ratio:.4f} out of [0.28, 0.42] (sz={restored_sz})"
            )

            # 5. Render 3 high-DPI (2x) v1.64.1 DashboardWindow visual verification PNGs
            if ARTIFACT_DIR.is_dir():
                def _save_dash_hidpi(filename: str, dpr: int = 2) -> None:
                    pm = QPixmap(dash.width() * dpr, dash.height() * dpr)
                    pm.setDevicePixelRatio(float(dpr))
                    dash.render(pm)
                    assert pm.save(str(ARTIFACT_DIR / filename))

                # 5a. 1920x1040 Ana Atlas Ağacı (~35% left tree + ~65% right Meta Rota + The Journey Ahead / Divine Power route)
                dash.resize(1920, 1040)
                app.processEvents()
                tab.set_sub_tab(0)
                tab.set_atlas_inner_tab(0)
                tab._set_atlas_overview(False)
                tab._select_tree("core")
                tab._preset_btn_refs["core_divine_power_tablet_engine"].click()
                app.processEvents()
                tab.atlas_canvas.fit_current()
                tab.atlas_canvas.select_node("core", 16758)
                tab._on_atlas_node_selected("core", 16758)
                tab.atlas_detail_scroll.verticalScrollBar().setValue(0)
                tab.atlas_right_scroll.verticalScrollBar().setValue(0)
                app.processEvents()
                _save_dash_hidpi("atlas_v1641_wide_1920_core.png")

                # 5b. 1380x860 Abyss Atlas Ağacı (~35% left tree + ~65% right Vile Treasures [1/2/3])
                dash.resize(1380, 860)
                app.processEvents()
                tab._select_tree("abyss")
                tab._preset_btn_refs["abyss_misox_omen_currency"].click()
                app.processEvents()
                tab.atlas_canvas.fit_current()
                tab.atlas_canvas.select_node("abyss", 25524)
                tab._on_atlas_node_selected("abyss", 25524)
                tab.atlas_detail_scroll.verticalScrollBar().setValue(0)
                tab.atlas_right_scroll.verticalScrollBar().setValue(0)
                app.processEvents()
                _save_dash_hidpi("atlas_v1641_1380_abyss.png")

                # 5c. 720px narrow half-screen responsive vertical reflow (top-aligned, single scrollbar, full fitted tree)
                dash.resize(720, 1020)
                app.processEvents()
                tab._select_tree("core")
                tab._preset_btn_refs["core_divine_power_tablet_engine"].click()
                app.processEvents()
                tab.atlas_canvas.fit_current()
                tab.atlas_canvas.select_node("core", 23554)
                tab._on_atlas_node_selected("core", 23554)
                tab.atlas_right_scroll.verticalScrollBar().setValue(0)
                tab.atlas_detail_scroll.verticalScrollBar().setValue(0)
                app.processEvents()
                _save_dash_hidpi("atlas_v1641_narrow_720_responsive.png")
        finally:
            dash.close()
            dash.deleteLater()
            _flush_qt_deletes(app)

        map_to_warnings = [m for m in qt_messages if "QWidget::mapTo" in m]
        assert not map_to_warnings, f"Unexpected QWidget::mapTo warnings: {map_to_warnings}"
        captured_err = capsys.readouterr().err
        assert "QWidget::mapTo" not in captured_err
    finally:
        qInstallMessageHandler(prev_handler)
        set_language("tr")


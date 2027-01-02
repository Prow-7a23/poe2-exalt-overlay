"""Comprehensive tests for 1-click PoB2 code / share-link character & 1-for-1 Paperdoll sync."""

from __future__ import annotations

import base64
import json
import zlib
from pathlib import Path
from typing import Any

import httpx
import pytest
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language, t
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.poe_oauth import (
    PoEOAuthClient,
    PoEOAuthStore,
    SyncedCharacter,
    classes_match_for_pob_character,
    looks_like_pob2_clipboard,
    parse_pob2_character_input,
)
from poe2_exalt_overlay.ui.app import PoE2OverlayController
from poe2_exalt_overlay.ui.pob_import_dialog import PoBImportDialog


def _encode_pob_code(xml_text: str) -> str:
    compressed = zlib.compress(xml_text.encode("utf-8"), level=9)
    return base64.urlsafe_b64encode(compressed).decode("ascii")


def _kizilyara_ritualist_xml(
    *,
    char_name: str = "KizilYara",
    level: int = 58,
    include_gloves: bool = False,
) -> str:
    gloves_item = ""
    gloves_slot = ""
    if include_gloves:
        gloves_item = """
        <Item id="9">
Rarity: RARE
Grip Keepers
Wrapped Mitts
Evasion Rating: 84
Requirements:
Level: 35
Implicits: 0
+45 to Maximum Life
+18% to Cold Resistance
        </Item>"""
        gloves_slot = '<Slot name="Gloves" itemId="9"/>'

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
    <Build level="{level}" targetVersion="0_4" className="Huntress" ascendClassName="Ritualist" characterName="{char_name}" league="Conquerors of Wraeclast" mainSocketGroup="1">
        <PlayerStat stat="FireResist" value="75"/>
        <PlayerStat stat="ColdResist" value="72"/>
        <PlayerStat stat="LightningResist" value="75"/>
        <PlayerStat stat="ChaosResist" value="28"/>
        <PlayerStat stat="Spirit" value="160"/>
    </Build>
    <Tree activeSpec="1">
        <Spec id="1" treeVersion="0_4" classId="2" ascendClassId="3" nodes="101,102,103,104"/>
    </Tree>
    <Skills activeSkillSet="1">
        <SkillSet id="1">
            <Skill enabled="true" label="Main">
                <Gem nameSpec="Lightning Spear" level="14" quality="10" enabled="true"/>
                <Gem nameSpec="Martial Tempo" level="1" quality="0" enabled="true"/>
            </Skill>
        </SkillSet>
    </Skills>
    <Items activeItemSet="1">
        <Item id="1">
Rarity: RARE
Storm Impaler
Hardwood Spear
Physical Damage: 58-104
Critical Hit Chance: 6.00%
Attacks per Second: 1.60
Requirements:
Level: 52
Implicits: 0
Adds 14 to 42 Lightning Damage
18% increased Attack Speed
        </Item>
        <Item id="2">
Rarity: RARE
Aegis Ward
Wooden Buckler
Evasion Rating: 140
Requirements:
Level: 48
Implicits: 0
+65 to Maximum Life
+24% to Fire Resistance
        </Item>
        <Item id="3">
Rarity: RARE
Swap Bow
Recurve Bow
Physical Damage: 40-85
Critical Hit Chance: 5.00%
Attacks per Second: 1.35
Implicits: 0
Adds 10 to 25 Cold Damage
        </Item>
        <Item id="4">
Rarity: RARE
Third Set Mace
Slim Mace
Physical Damage: 50-80
Critical Hit Chance: 5.00%
Attacks per Second: 1.40
Implicits: 0
80% increased Physical Damage
        </Item>
        <Item id="5">
Rarity: RARE
Crimson Band
Ruby Ring
Requirements:
Level: 54
Implicits: 1
+25% to Fire Resistance
+74 to Maximum Life
+29% to Lightning Resistance
        </Item>
        <Item id="6">
Rarity: RARE
Sapphire Coil
Sapphire Ring
Requirements:
Level: 58
Implicits: 1
+25% to Cold Resistance
+81 to Maximum Life
+22 to Intelligence
        </Item>
        <Item id="7">
Rarity: RARE
Ritualist Signet
Amethyst Ring
Requirements:
Level: 57
Implicits: 1
+13% to Chaos Resistance
+68 to Maximum Life
+19% to Chaos Resistance
        </Item>
        <Item id="8">
Rarity: RARE
Storm Torc
Solar Amulet
Requirements:
Level: 50
Implicits: 1
+15 to Spirit
Allocates Wild Storm
+25 to Spirit
+58 to Maximum Life
        </Item>
        <Item id="10">
Rarity: MAGIC
Grounding Thawing Charm of Guarding
Thawing Charm
Implicits: 0
20% increased Duration
        </Item>
        <Item id="11">
Rarity: RARE
Mind Spark
Sapphire
Implicits: 0
12% increased Lightning Damage
6% increased Attack Speed
        </Item>{gloves_item}
        <ItemSet id="1">
            <Slot name="Weapon 1" itemId="1"/>
            <Slot name="Weapon 2" itemId="2"/>
            <Slot name="Weapon 1 Swap" itemId="3"/>
            <Slot name="Weapon 1 Set 3" itemId="4"/>
            <Slot name="Ring 1" itemId="5"/>
            <Slot name="Ring 2" itemId="6"/>
            <Slot name="Ring 3" itemId="7"/>
            <Slot name="Amulet" itemId="8"/>
            <Slot name="Charm 1" itemId="10"/>
            <Slot name="Belt Jewel Socket 1" itemId="11"/>
            {gloves_slot}
        </ItemSet>
    </Items>
</PathOfBuilding2>
"""


def _elektriksoku_stormweaver_xml(char_name: str = "") -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
    <Build level="81" targetVersion="0_4" className="Sorceress" ascendClassName="Stormweaver" characterName="{char_name}" league="Conquerors of Wraeclast" mainSocketGroup="1"/>
    <Tree activeSpec="1">
        <Spec id="1" nodes="201,202,203,204,205"/>
    </Tree>
    <Skills activeSkillSet="1">
        <SkillSet id="1">
            <Skill enabled="true">
                <Gem nameSpec="Spark" level="19" quality="20" enabled="true"/>
                <Gem nameSpec="Archmage" level="18" quality="0" enabled="true"/>
            </Skill>
        </SkillSet>
    </Skills>
    <Items activeItemSet="1">
        <Item id="1">
Rarity: RARE
Tempest Rod
Attuned Wand
Requirements:
Level: 78
Implicits: 0
94% increased Spell Damage
+3 to Level of all Lightning Spell Skills
        </Item>
        <Item id="2">
Rarity: RARE
Arcane Loop
Gold Ring
Requirements:
Level: 75
Implicits: 0
+110 to Maximum Mana
22% increased Cast Speed
        </Item>
        <ItemSet id="1">
            <Slot name="Weapon 1" itemId="1"/>
            <Slot name="Ring 1" itemId="2"/>
        </ItemSet>
    </Items>
</PathOfBuilding2>
"""


def test_pob2_real_1_0_slots_3_rings_offhand_set3_and_code_roundtrip() -> None:
    xml_text = _kizilyara_ritualist_xml(char_name="KizilYara", level=58)
    pob_code = _encode_pob_code(xml_text)

    assert looks_like_pob2_clipboard(pob_code) is True
    assert looks_like_pob2_clipboard(xml_text) is True
    assert looks_like_pob2_clipboard("https://poe.ninja/poe2/pob/abc123") is True
    assert looks_like_pob2_clipboard("Rarity: Rare\nDoom Finger\nRuby Ring\n--------\n+50 to Maximum Life") is False
    assert looks_like_pob2_clipboard("hello world") is False

    parsed = parse_pob2_character_input(pob_code)
    assert parsed.has_explicit_name is True
    ch = parsed.character
    assert ch.name == "KizilYara"
    assert ch.level == 58
    assert ch.char_class == "Ritualist"
    assert ch.base_class == "Huntress"
    assert ch.ascendancy_class == "Ritualist"
    assert ch.league == "Conquerors of Wraeclast"

    # Real PoB2 1.0 Weapon 2 -> Set 1 Offhand ("İkinci El"), Swap -> Set 2, Set 3 -> Set 3
    assert ch.equipped_by_slot["Silah (Ana El)"].name == "Storm Impaler"
    assert ch.equipped_by_slot["İkinci El"].name == "Aegis Ward"
    assert ch.equipped_by_slot["Silah II (Ana El)"].name == "Swap Bow"
    assert ch.equipped_by_slot["Silah III (Ana El)"].name == "Third Set Mace"

    # All 3 Ritualist rings + Amulet anoint + Charm + Jewel socket
    assert ch.equipped_by_slot["Yüzük 1"].name == "Crimson Band"
    assert ch.equipped_by_slot["Yüzük 2"].name == "Sapphire Coil"
    assert ch.equipped_by_slot["Yüzük 3"].name == "Ritualist Signet"
    assert ch.equipped_by_slot["Kolye"].name == "Storm Torc"
    assert ch.equipped_by_slot["Tılsım 1"].base_type == "Thawing Charm"
    assert "Item Socket 1" not in ch.equipped_by_slot
    assert len(ch.jewels) == 1 and ch.jewels[0].name == "Mind Spark"
    assert ch.anoint_notable_name == "Wild Storm"
    assert set(ch.passive_hashes) == {101, 102, 103, 104}
    assert parsed.profile.spirit_total == 160
    assert parsed.profile.fire_res == 75

    # Class matching helper for nameless PoB codes
    assert classes_match_for_pob_character("Ritualist", ch) is True
    assert classes_match_for_pob_character("Huntress", ch) is True
    assert classes_match_for_pob_character("Stormweaver", ch) is False


def test_pob2_share_links_all_supported_sites() -> None:
    pob_code = _encode_pob_code(_kizilyara_ritualist_xml(char_name="KizilYara", level=58))
    seen_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen_urls.append(url)
        if "maxroll.gg/poe2/api/pob/" in url:
            return httpx.Response(200, text=json.dumps({"pob": pob_code}))
        if url in (
            "https://pobb.in/pob/AbCd12",
            "https://poe.ninja/poe2/pob/raw/Nj99",
            "https://poe2db.tw/pob/Tw77/raw",
            "https://api.pob.codes/Pc55/raw",
        ):
            return httpx.Response(200, text=pob_code)
        return httpx.Response(404, text="Not found")

    http = httpx.Client(transport=httpx.MockTransport(_handler))
    try:
        for share_url in (
            "https://pobb.in/AbCd12",
            "https://poe.ninja/poe2/pob/Nj99",
            "https://maxroll.gg/poe2/pob/Mx33",
            "https://poe2db.tw/pob/Tw77",
            "https://pob.codes/b/Pc55",
            "pob2://pobbin/AbCd12",
            "pob2://pobb.in/AbCd12",
        ):
            res = parse_pob2_character_input(share_url, http_client=http)
            assert res.character.name == "KizilYara"
            assert "Yüzük 3" in res.character.equipped_by_slot
        assert len(seen_urls) == 7
    finally:
        http.close()


def test_one_click_header_pob_paste_replaces_stale_paperdoll_1_for_1_and_multi_char_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = QApplication.instance() or QApplication([])
    set_language("tr")

    cfg_dir = tmp_path / "pob_sync_cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: cfg_dir)

    ctrl = PoE2OverlayController(
        app,
        config=AppConfig(
            language="tr",
            account_name="akinba#0985",
            league="Conquerors of Wraeclast",
        ),
    )

    def _sync_spawn(fn: Any, on_done: Any, on_err: Any = None) -> None:
        try:
            res = fn()
        except Exception as exc:
            if on_err is not None:
                on_err(str(exc))
            return
        on_done(res)

    monkeypatch.setattr(ctrl, "_spawn", _sync_spawn)

    try:
        dash = ctrl.dashboard
        dash.show()
        app.processEvents()

        # 1) Clean unauthenticated UI: 📋 PoB visible, ↻ hidden, local_builds_dir removed
        assert not ctrl.poe_oauth.is_authenticated
        assert dash.hdr_pob_paste_btn.isVisible()
        assert dash.hdr_char_sync_btn.isHidden()
        assert dash.hdr_oauth_connect_btn.isVisible()
        assert not hasattr(dash, "local_builds_dir_edit")
        assert not hasattr(dash, "local_builds_browse_btn")
        assert hasattr(dash, "settings_pob_paste_btn")

        # 2) Seed KizilYara with stale Lv56 Ring 2 + stale Gloves (reproducing user's screenshot bug)
        stale_ring = parse_item_text(
            "Item Class: Rings\nRarity: Rare\nOld Lv56 Ring\nIron Ring\n--------\nRequirements:\nLevel: 56\n--------\n+20 to Maximum Life"
        )
        stale_gloves = parse_item_text(
            "Item Class: Gloves\nRarity: Rare\nStale Mitts\nWrapped Mitts\n--------\nRequirements:\nLevel: 40\n--------\n+30 to Maximum Life"
        )
        ctrl._apply_synced_character(
            SyncedCharacter(
                name="KizilYara",
                char_class="Ritualist",
                base_class="Huntress",
                ascendancy_class="Ritualist",
                league="Conquerors of Wraeclast",
                level=56,
                equipped_by_slot={
                    "Yüzük 2": stale_ring,
                    "Eldiven": stale_gloves,
                },
            ),
            identifier="pob:KizilYara",
            replace_gear=True,
        )
        ctrl.poe_oauth.save_imported_pob_character(ctrl._synced_character, ctrl._build_profile)
        assert dash._equipped_gear["Yüzük 2"].name == "Old Lv56 Ring"
        assert "Eldiven" in dash._equipped_gear
        assert "Yüzük 1" not in dash._equipped_gear

        # 3) Copy nameless Ritualist Lv58 PoB code (3 rings, NO gloves) -> 1-click 📋 PoB updates KizilYara without modal!
        prompt_calls: list[str] = []
        monkeypatch.setattr(
            ctrl,
            "_prompt_pob_character_name",
            lambda *_a, **_kw: (prompt_calls.append("called") or "ShouldNotPrompt"),
        )
        nameless_ritualist_code = _encode_pob_code(
            _kizilyara_ritualist_xml(char_name="", level=58, include_gloves=False)
        )
        app.clipboard().setText(nameless_ritualist_code)
        dash.hdr_pob_paste_btn.click()
        app.processEvents()

        assert prompt_calls == []  # Active Ritualist matched automatically!
        assert ctrl._synced_character is not None
        assert ctrl._synced_character.name == "KizilYara"
        assert ctrl._synced_character.level == 58
        assert dash._equipped_gear["Yüzük 1"].name == "Crimson Band"
        assert dash._equipped_gear["Yüzük 2"].name == "Sapphire Coil"  # Stale Lv56 ring replaced!
        assert dash._equipped_gear["Yüzük 3"].name == "Ritualist Signet"  # 3rd ring populated!
        assert dash._equipped_gear["İkinci El"].name == "Aegis Ward"  # Set 1 Offhand populated!
        assert "Eldiven" not in dash._equipped_gear  # Unequipped gloves cleared 1-for-1!
        assert not dash.hdr_char_tree_btn.isHidden()

        # 4) Copy nameless Stormweaver Lv81 PoB code -> class mismatch prompts for character name -> saves ElektrikSoku
        monkeypatch.setattr(ctrl, "_prompt_pob_character_name", lambda *_a, **_kw: "ElektrikSoku")
        storm_code = _encode_pob_code(_elektriksoku_stormweaver_xml(char_name=""))
        app.clipboard().setText(storm_code)
        dash.hdr_pob_paste_btn.click()
        app.processEvents()

        assert ctrl._synced_character.name == "ElektrikSoku"
        assert ctrl._synced_character.level == 81
        assert dash._equipped_gear["Silah (Ana El)"].name == "Tempest Rod"
        assert "Yüzük 3" not in dash._equipped_gear
        assert dash.hdr_char_combo.count() == 2

        # 5) Switch dropdown back to KizilYara -> 3 rings & Lv58 restored immediately!
        kizil_idx = dash.hdr_char_combo.findData("pob:KizilYara")
        assert kizil_idx >= 0
        dash.hdr_char_combo.setCurrentIndex(kizil_idx)
        app.processEvents()
        assert ctrl._synced_character.name == "KizilYara"
        assert ctrl._synced_character.level == 58
        assert dash._equipped_gear["Yüzük 3"].name == "Ritualist Signet"
        assert ctrl.dock.hud_char_lbl.text() == "KizilYara (58)"

        # 6) BuildTab PoB import also syncs full character + Paperdoll!
        kizil_with_gloves_code = _encode_pob_code(
            _kizilyara_ritualist_xml(char_name="KizilYara", level=59, include_gloves=True)
        )
        dash.build_tab.import_edit.setText(kizil_with_gloves_code)
        dash.build_tab.import_btn.click()
        app.processEvents()
        assert ctrl._synced_character.level == 59
        assert dash._equipped_gear["Eldiven"].name == "Grip Keepers"

        # 7) Non-PoB clipboard (e.g. in-game Rarity: Rare item) opens PoBImportDialog instead of failing
        opened_dialogs: list[str] = []
        monkeypatch.setattr(ctrl, "_open_pob_import_dialog", lambda: opened_dialogs.append("opened"))
        app.clipboard().setText("Item Class: Rings\nRarity: Rare\nDoom Loop\nRuby Ring")
        dash.hdr_pob_paste_btn.click()
        assert len(opened_dialogs) == 1

        # 8) Delete both PoB characters -> cleans pob_characters.json, equipped_gear.json, and resets UI
        ctrl._delete_pob_character("pob:KizilYara")
        app.processEvents()
        assert ctrl._synced_character is not None
        assert ctrl._synced_character.name == "ElektrikSoku"

        ctrl._delete_pob_character("pob:ElektrikSoku")
        app.processEvents()
        assert ctrl._synced_character is None
        assert ctrl.poe_oauth.store.load_pob_characters() == []
        assert dash.hdr_char_combo.isHidden()
        assert dash.hdr_pob_paste_btn.isVisible()  # 📋 PoB remains accessible at 0 chars!

        # 9) Verify PoBImportDialog instantiates and renders cleanly
        dlg = PoBImportDialog(
            dash,
            saved_characters=[],
        )
        assert dlg.windowTitle() == t("char.pob.dlg_title")
        dlg.close()
    finally:
        ctrl._cleanup()
        for attr in ("dashboard", "overlay", "dock", "live_search_win", "cheatsheet", "stash_highlight"):
            win = getattr(ctrl, attr, None)
            if win is not None:
                win.close()
                win.deleteLater()
        app.processEvents()
        set_language("tr")

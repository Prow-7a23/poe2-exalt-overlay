"""Comprehensive tests for PoE 2 Zero-Client-ID (PoB2 / BuildPlanner / poe.ninja) & Official OAuth 2.1 PKCE Character Sync."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QScrollArea

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.i18n import set_language, t
from poe2_exalt_overlay.passive_tree_map import load_passive_tree_map
from poe2_exalt_overlay.poe_oauth import (
    DEFAULT_OAUTH_CLIENT_ID,
    LOCAL_BUILD_LEAGUE_LABEL,
    OAUTH_DEFAULT_CLIENT_APPROVED,
    OAUTH_SCOPES,
    OAUTH_TOKEN_URL,
    POE_API_BASE_URL,
    POE_NINJA_PROFILE_API_URL,
    PoEOAuthClient,
    PoEOAuthError,
    PoEOAuthStore,
    build_authorize_url,
    discover_local_poe2_characters,
    fetch_poe_ninja_characters,
    generate_pkce_pair,
    is_oauth_client_pending_approval,
    load_local_poe2_character,
    normalize_poe_ninja_account_key,
    normalize_redirect_uri,
    parse_build_planner_character,
    parse_pob2_xml_character,
)
from poe2_exalt_overlay.ui.app import PoE2OverlayController
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.passive_tree_dialog import PassiveTreePickerDialog
from poe2_exalt_overlay.ui.theme import DARK_QSS


def _get_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    if app.styleSheet() != DARK_QSS:
        app.setStyleSheet(DARK_QSS)
    return app


def _free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _sample_tree_node_ids(count: int = 8) -> list[int]:
    tree = load_passive_tree_map()
    assert tree is not None and len(tree.nodes) > 100
    picked: list[int] = []
    for edge in tree.edges:
        if edge.src_id not in picked:
            picked.append(edge.src_id)
        if edge.dst_id not in picked:
            picked.append(edge.dst_id)
        if len(picked) >= count:
            break
    return picked[:count]


def _build_full_pob2_xml(
    *,
    char_name: str = "AkinDeadeye",
    level: int = 88,
    passive_nodes: list[int] | None = None,
    ws1_node: int | None = None,
    ws2_node: int | None = None,
) -> str:
    nodes = list(passive_nodes or [101, 102, 103, 104])
    ws1 = ws1_node if ws1_node is not None else 201
    ws2 = ws2_node if ws2_node is not None else 202
    nodes_csv = ",".join(str(n) for n in nodes)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
    <Build level="{level}" targetVersion="0_4" className="Ranger" ascendClassName="Deadeye" characterName="{char_name}" mainSocketGroup="1">
        <PlayerStat stat="FireResist" value="76"/>
        <PlayerStat stat="ColdResist" value="75"/>
        <PlayerStat stat="LightningResist" value="79"/>
        <PlayerStat stat="ChaosResist" value="44"/>
        <PlayerStat stat="Str" value="95"/>
        <PlayerStat stat="Dex" value="285"/>
        <PlayerStat stat="Int" value="110"/>
        <PlayerStat stat="Spirit" value="180"/>
        <PlayerStat stat="SpiritReserved" value="120"/>
    </Build>
    <Import lastAccountHash="" accountName="AkinExile#1234" characterName="{char_name}" lastLeague="Dawn of the Hunt"/>
    <Tree activeSpec="1">
        <Spec id="1" nodes="{nodes_csv}" weaponSet1Nodes="{ws1}" weaponSet2Nodes="{ws2}">
            <Sockets>
                <Socket nodeId="54321" itemId="15"/>
            </Sockets>
        </Spec>
    </Tree>
    <Skills activeSkillSet="1">
        <SkillSet id="1">
            <Skill enabled="true" label="Main Clear">
                <Gem nameSpec="Lightning Arrow" level="20" quality="20" enabled="true"/>
                <Gem nameSpec="Martial Tempo" level="1" quality="0" support="true" enabled="true"/>
                <Gem nameSpec="Lightning Infusion" level="1" quality="0" support="true" enabled="true"/>
                <Gem nameSpec="Primal Armament" level="1" quality="0" support="true" enabled="true"/>
            </Skill>
            <Skill enabled="true" label="Spirit Aura">
                <Gem nameSpec="Herald of Thunder" level="19" quality="15" enabled="true"/>
                <Gem nameSpec="Magnified Effect" support="true" enabled="true"/>
            </Skill>
            <Skill enabled="false">
                <Gem nameSpec="Disabled Skill" level="1" enabled="true"/>
            </Skill>
        </SkillSet>
    </Skills>
    <Items activeItemSet="1">
        <Item id="1" variant="1">
Rarity: RARE
Tempest Fang
Expert Dualstring Bow
Variant: 1 (Default)
Selected Variant: 1
Crafted: true
Prefix: {{range:0.8}}LocalIncreasedPhysicalDamagePercent6
Quality: 20
Sockets: S S
LevelReq: 75
Implicits: 2
{{rune}}20% increased Physical Damage
Bow Attacks fire an additional Arrow
{{fractured}}135% increased Physical Damage
{{range:0.5}}Adds (20-30) to (180-200) Lightning Damage
18% increased Attack Speed
+34 to Dexterity
        </Item>
        <Item id="2">
Rarity: RARE
Gale Flight
Broadhead Quiver
LevelReq: 70
Implicits: 1
10% increased Attack Speed with Bows
Adds 12 to 28 Physical Damage to Attacks
24% increased Projectile Speed
+28 to Dexterity
        </Item>
        <Item id="3">
Rarity: RARE
Storm Rod
Chiming Staff
LevelReq: 72
Implicits: 1
Grants Skill: Level 18 Sigil of Power
+4 to Level of all Lightning Spell Skills
88% increased Spell Damage
22% increased Cast Speed
        </Item>
        <Item id="4">
Rarity: RARE
Arcane Crest
Threaded Focus
Energy Shield: 165
LevelReq: 70
Implicits: 0
+65 to maximum Energy Shield
+29% to Cold Resistance
+25 to Intelligence
        </Item>
        <Item id="5">
Rarity: RARE
Third Arsenal Blade
Broad Greatsword
Physical Damage: 180-320
Critical Hit Chance: 5.00%
Attacks per Second: 1.30
LevelReq: 74
Implicits: 0
145% increased Physical Damage
Causes Bleeding on Hit
+30 to Strength
        </Item>
        <Item id="6">
Rarity: RARE
Iron Bulwark
Tower Shield
Armour: 420
Block Chance: 26%
LevelReq: 72
Implicits: 0
+110 to maximum Life
+31% to Fire Resistance
        </Item>
        <Item id="7">
Rarity: RARE
Gale Visage
Expert Hunter Hood
Evasion Rating: 460
LevelReq: 75
Implicits: 0
+120 to maximum Life
+36% to Cold Resistance
+24% to Chaos Resistance
        </Item>
        <Item id="8">
Rarity: RARE
Vortex Coat
Expert Pathfinder Coat
Evasion Rating: 1020
LevelReq: 78
Implicits: 0
+155 to maximum Life
+42% to Fire Resistance
+39% to Cold Resistance
+48 to Spirit
        </Item>
        <Item id="9">
Rarity: RARE
Thunder Grips
Expert Gauze Wraps
Evasion Rating: 240
LevelReq: 74
Implicits: 0
Adds 10 to 44 Lightning Damage to Attacks
16% increased Attack Speed
+95 to maximum Life
        </Item>
        <Item id="10">
Rarity: RARE
Wind Stride
Expert Lizardscale Boots
Evasion Rating: 290
LevelReq: 76
Implicits: 0
35% increased Movement Speed
+115 to maximum Life
+38% to Lightning Resistance
        </Item>
        <Item id="11">
Rarity: RARE
Soul Torc
Solar Amulet
LevelReq: 75
Implicits: 2
{{enchant}}Allocates Wild Storm
+15 to Spirit
+36 to Intelligence
+28 to Strength
+37% to Lightning Resistance
+23% to Chaos Resistance
        </Item>
        <Item id="12">
Rarity: RARE
Storm Band
Topaz Ring
LevelReq: 70
Implicits: 1
+28% to Lightning Resistance
+88 to maximum Life
Adds 8 to 40 Lightning Damage to Attacks
+25% to Fire Resistance
        </Item>
        <Item id="13">
Rarity: RARE
Frost Loop
Sapphire Ring
LevelReq: 70
Implicits: 1
+27% to Cold Resistance
+92 to maximum Life
+26% to Chaos Resistance
+24 to Dexterity
        </Item>
        <Item id="16">
Rarity: RARE
Bonus Band
Amethyst Ring
LevelReq: 72
Implicits: 1
+19% to Chaos Resistance
+80 to maximum Life
+21% to Fire Resistance
        </Item>
        <Item id="17">
Rarity: RARE
Titan Cinch
Heavy Belt
LevelReq: 73
Implicits: 1
+32 to Strength
+130 to maximum Life
+34% to Fire Resistance
+20% to Cold Resistance
        </Item>
        <Item id="14">
Rarity: RARE
Hypnotic Spark
Emerald
Implicits: 0
14% increased Attack Damage
12% increased Projectile Damage
7% increased Attack Speed with Bows
        </Item>
        <Item id="15">
Rarity: RARE
Tempest Eye
Sapphire
Implicits: 0
15% increased Lightning Damage
12% increased Critical Damage Bonus
        </Item>
        <ItemSet id="1" useSecondWeaponSet="false">
            <Slot name="Weapon 1" itemId="1"/>
            <Slot name="Offhand 1" itemId="2"/>
            <Slot name="Weapon 2" itemId="3"/>
            <Slot name="Offhand 2" itemId="4"/>
            <Slot name="Weapon 3" itemId="5"/>
            <Slot name="Offhand 3" itemId="6"/>
            <Slot name="Helmet" itemId="7"/>
            <Slot name="Body Armour" itemId="8"/>
            <Slot name="Gloves" itemId="9"/>
            <Slot name="Boots" itemId="10"/>
            <Slot name="Amulet" itemId="11"/>
            <Slot name="Ring 1" itemId="12"/>
            <Slot name="Ring 2" itemId="13"/>
            <Slot name="Ring 3" itemId="16"/>
            <Slot name="Belt" itemId="17"/>
            <Slot name="Jewel 1" itemId="14"/>
        </ItemSet>
    </Items>
</PathOfBuilding2>
"""


def _build_ggg_planner_json(*, name: str = "TitanSlammer", ascendancy: str = "Warrior1") -> str:
    payload = {
        "name": name,
        "ascendancy": ascendancy,
        "league": "Dawn of the Hunt",
        "passives": [
            {"id": 1101, "level_interval": [1, 30]},
            {"id": 1102, "level_interval": [31, 60], "weapon_set": 0},
            {"id": 1103, "level_interval": [61, 84], "weapon_set": 1},
            "Wild Storm",
        ],
        "skills": [
            {
                "id": "Metadata/Items/Gems/SkillGemEarthquake",
                "level": 19,
                "quality": 20,
                "level_interval": [52, 84],
                "support_skills": [
                    {"id": "Metadata/Items/Gems/SupportGemHeavySwing"},
                    "Metadata/Items/Gems/SupportGemBrutality",
                ],
            },
            {
                "id": "Metadata/Items/Gems/SkillGemHammerOfTheGods",
                "level": 20,
                "supports": ["Metadata/Items/Gems/SupportGemFistOfWar"],
            },
        ],
        "inventory_slots": [
            {
                "inventory_id": "weapon1",
                "item_text": (
                    "Rarity: Rare\n"
                    "World Splitter\n"
                    "Expert Temple Maul\n"
                    "Physical Damage: 240-410\n"
                    "Critical Hit Chance: 5.00%\n"
                    "Attacks per Second: 1.15\n"
                    "Implicits: 0\n"
                    "160% increased Physical Damage\n"
                    "+35 to Strength"
                ),
            },
            {
                "inventory_id": "amulet1",
                "item_text": (
                    "Rarity: Rare\n"
                    "Earth Torc\n"
                    "Amber Amulet\n"
                    "Implicits: 2\n"
                    "{enchant}Allocates Wild Storm\n"
                    "+25 to Strength\n"
                    "+95 to maximum Life\n"
                    "+33% to Fire Resistance"
                ),
            },
        ],
    }
    return json.dumps(payload, indent=2)


def test_pob2_xml_full_character_sync_and_poe1_rejection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])
    node_ids = _sample_tree_node_ids(6)
    core_nodes = node_ids[:4]
    ws1_node, ws2_node = node_ids[4], node_ids[5]

    xml_text = _build_full_pob2_xml(
        char_name="AkinDeadeye",
        level=88,
        passive_nodes=core_nodes,
        ws1_node=ws1_node,
        ws2_node=ws2_node,
    )
    xml_file = tmp_path / "AkinDeadeye.xml"
    xml_file.write_text(xml_text, encoding="utf-8")

    synced, pob_prof = load_local_poe2_character(xml_file)
    assert synced.name == "AkinDeadeye"
    assert synced.level == 88
    assert synced.char_class == "Deadeye"
    assert synced.base_class == "Ranger"
    assert synced.ascendancy_class == "Deadeye"
    assert synced.account_name == "AkinExile#1234"
    assert synced.league == "Dawn of the Hunt"

    # Weapon Sets 1-3 + Armour + Rings 1-3 + Amulet + Belt + Jewel slot
    expected_slots = {
        "Silah (Ana El)",
        "İkinci El",
        "Silah II (Ana El)",
        "İkinci El II",
        "Silah III (Ana El)",
        "İkinci El III",
        "Kask",
        "Zırh",
        "Eldiven",
        "Çizme",
        "Kolye",
        "Yüzük 1",
        "Yüzük 2",
        "Diğer Ekipman",
        "Kemer",
    }
    assert expected_slots.issubset(set(synced.equipped_by_slot.keys()))
    bow = synced.equipped_by_slot["Silah (Ana El)"]
    assert bow.name == "Tempest Fang"
    assert "Dualstring Bow" in bow.base_type
    assert bow.item_class == "Bows"
    bow_mod_texts = [m.clean_text for m in bow.mods]
    assert any("135% increased Physical Damage" in txt for txt in bow_mod_texts)
    assert any("Adds 25 to 190 Lightning Damage" in txt for txt in bow_mod_texts)

    # Amulet Allocates enchant -> anoint notable detection
    assert synced.anoint_notable_name == "Wild Storm"
    assert synced.anoint_notable_id > 0

    # Both <Slot name="Jewel 1"> and <Tree><Sockets><Socket itemId="15"/> extracted
    assert len(synced.jewels) == 2
    assert {j.name for j in synced.jewels} == {"Hypnotic Spark", "Tempest Eye"}

    # Active skills & support gems extracted (disabled skill skipped)
    assert len(synced.skills) == 2
    assert synced.skills[0].name == "Lightning Arrow"
    assert synced.skills[0].level == 20
    assert synced.skills[0].quality == 20
    assert synced.skills[0].supports == ["Martial Tempo", "Lightning Infusion", "Primal Armament"]
    assert synced.skills[1].name == "Herald of Thunder"

    # Passive tree hashes + Weapon Set 1 & 2 specialisation nodes + Version 7 URL
    alloc = synced.allocated_passive_set()
    assert set(core_nodes).issubset(alloc)
    assert ws1_node in alloc and ws2_node in alloc
    ws_map = synced.weapon_set_node_map()
    assert ws_map[ws1_node] == 1
    assert ws_map[ws2_node] == 2
    tree_url = synced.passive_tree_url()
    assert tree_url.startswith("https://pathofexile2.com/game/passive-skill-tree/")

    # Exact PoB2 <PlayerStat> resistances, attributes, spirit, and DNA preserved
    assert pob_prof is not None
    assert pob_prof.source == "pob2"
    assert pob_prof.fire_res == 76
    assert pob_prof.cold_res == 75
    assert pob_prof.lightning_res == 79
    assert pob_prof.chaos_res == 44
    assert pob_prof.spirit_total == 180
    assert pob_prof.spirit_reserved == 120
    assert pob_prof.spirit_deficit() == 0
    assert "lightning" in pob_prof.damage_types

    # PoE 1 XML builds MUST be rejected cleanly
    poe1_samples = [
        '<PathOfBuilding><Build level="95" targetVersion="3_25" className="Ranger" ascendClassName="Deadeye"/></PathOfBuilding>',
        '<PathOfBuilding><Build level="92" game="poe1" className="Witch" ascendClassName="Necromancer"/></PathOfBuilding>',
        '<PathOfBuilding><Build level="90" className="Marauder" ascendClassName="Juggernaut"/></PathOfBuilding>',
        '<PathOfBuilding><Build level="90" className="Shadow" ascendClassName="Trickster"/></PathOfBuilding>',
    ]
    for idx, bad_xml in enumerate(poe1_samples):
        with pytest.raises(PoEOAuthError):
            parse_pob2_xml_character(bad_xml)
        (tmp_path / f"poe1_bad_{idx}.xml").write_text(bad_xml, encoding="utf-8")

    # Local discovery finds AkinDeadeye.xml and ignores all 4 PoE 1 XML files
    discovered = discover_local_poe2_characters(tmp_path)
    assert len(discovered) == 1
    summary, fpath = discovered[0]
    assert fpath.resolve() == xml_file.resolve()
    assert summary.name == "AkinDeadeye"
    assert summary.char_class == "Deadeye"
    assert summary.level == 88
    assert summary.league == LOCAL_BUILD_LEAGUE_LABEL


def test_official_ggg_build_planner_dot_build_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])

    sub_dir = tmp_path / "BuildPlanner" / "Season2"
    sub_dir.mkdir(parents=True)
    build_file = sub_dir / "TitanSlammer.build"
    build_file.write_text(_build_ggg_planner_json(name="TitanSlammer", ascendancy="Warrior1"), encoding="utf-8")

    synced = parse_build_planner_character(build_file.read_text(encoding="utf-8"))
    assert synced.name == "TitanSlammer"
    assert synced.char_class == "Titan"
    assert synced.base_class == "Warrior"
    assert synced.ascendancy_class == "Titan"
    assert synced.level == 84
    assert {1101, 1102, 1103}.issubset(synced.allocated_passive_set())
    assert synced.weapon_set_node_map()[1102] == 1
    assert synced.weapon_set_node_map()[1103] == 2
    assert len(synced.skills) == 2
    assert synced.skills[0].name == "Earthquake"
    assert synced.skills[0].supports == ["Heavy Swing", "Brutality"]
    assert synced.skills[1].name == "Hammer Of The Gods"
    assert "Silah (Ana El)" in synced.equipped_by_slot
    assert "Kolye" in synced.equipped_by_slot
    assert synced.anoint_notable_name == "Wild Storm"

    loaded_char, loaded_prof = load_local_poe2_character(build_file)
    assert loaded_char.name == "TitanSlammer"
    assert loaded_prof is not None
    assert loaded_prof.source == "dotbuild"
    assert "phys" in loaded_prof.damage_types

    # Ranger1 slug -> Deadeye
    ranger_snap = parse_build_planner_character(
        json.dumps({"ascendancy": "Ranger1", "skills": ["Metadata/Items/Gems/SkillGemLightningArrow"]}),
        fallback_name="QuickBow.build",
    )
    assert ranger_snap.name == "QuickBow"
    assert ranger_snap.char_class == "Deadeye"
    assert ranger_snap.base_class == "Ranger"

    # PoE 1 .build rejected
    with pytest.raises(PoEOAuthError):
        parse_build_planner_character(json.dumps({"game": "poe1", "name": "OldBuild"}))

    # Depth-2 recursive discovery picks up sub_dir/TitanSlammer.build
    discovered = discover_local_poe2_characters(tmp_path)
    assert len(discovered) == 1
    assert discovered[0][0].name == "TitanSlammer"
    assert discovered[0][0].id == f"local:{build_file}"


def test_poe_ninja_account_sync_and_local_pob2_smart_merge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])

    assert normalize_poe_ninja_account_key("AkinExile#1234") == ("AkinExile#1234", "AkinExile-1234")
    assert normalize_poe_ninja_account_key("AkinExile-1234") == ("AkinExile#1234", "AkinExile-1234")
    assert normalize_poe_ninja_account_key(
        "https://poe.ninja/poe2/profile/AkinExile-1234/character/AkinDeadeye"
    ) == ("AkinExile#1234", "AkinExile-1234")
    with pytest.raises(PoEOAuthError):
        normalize_poe_ninja_account_key("PlainNameWithoutDiscriminator")

    # Save local PoB2 XML for AkinDeadeye so smart-merge enriches poe.ninja character with full gear + passives
    builds_dir = tmp_path / "pob2_builds"
    builds_dir.mkdir()
    pob_xml_path = builds_dir / "AkinDeadeye.xml"
    pob_xml_path.write_text(
        _build_full_pob2_xml(char_name="AkinDeadeye", level=86, passive_nodes=_sample_tree_node_ids(5)),
        encoding="utf-8",
    )

    ninja_requests: list[str] = []

    def _ninja_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        ninja_requests.append(url)
        if url == f"{POE_NINJA_PROFILE_API_URL}/AkinExile-1234/0":
            return httpx.Response(
                200,
                json=[
                    {
                        "name": "AkinDeadeye",
                        "level": 90,
                        "league": "Dawn of the Hunt",
                        "leagueUrl": "dawn-of-the-hunt",
                        "className": "Deadeye",
                        "isCurrent": True,
                        "skills": [
                            {
                                "name": "Lightning Arrow",
                                "icon": "https://web.poecdn.com/image/Art/2DItems/Gems/LightningArrow.png",
                            },
                            {
                                "name": "Wind Dancer",
                                "icon": "https://web.poecdn.com/image/Art/2DItems/Gems/WindDancer.png",
                            },
                        ],
                    },
                    {
                        "name": "AkinStorm",
                        "level": 93,
                        "league": "Standard",
                        "leagueUrl": "standard",
                        "className": "Stormweaver",
                        "isCurrent": False,
                        "skills": [
                            {"name": "Spark", "icon": "https://web.poecdn.com/image/Art/2DItems/Gems/Spark.png"},
                            {"name": "Archmage"},
                        ],
                    },
                ],
            )
        return httpx.Response(404, json={"error": "Not found"})

    mock_http = httpx.Client(transport=httpx.MockTransport(_ninja_handler))
    store = PoEOAuthStore(base_dir=tmp_path / "cfg")
    client = PoEOAuthClient(client_id="", store=store, http_client=mock_http)
    try:
        assert not client.is_authenticated
        entries = fetch_poe_ninja_characters("AkinExile#1234", http_client=mock_http)
        assert len(entries) == 2

        chars = client.list_characters_auto(
            account_name="AkinExile#1234",
            local_builds_dir=str(builds_dir),
        )
        # 2 poe.ninja characters + 1 local PoB2 build entry
        assert len(chars) == 3
        assert chars[0].id == "ninja:dawn-of-the-hunt:AkinDeadeye"
        assert chars[0].current is True
        assert chars[1].id == "ninja:standard:AkinStorm"
        assert chars[2].id == f"local:{pob_xml_path}"

        # Syncing AkinDeadeye from poe.ninja smart-merges local PoB2 equipment, passives, anoint & resistances
        merged_snap, merged_prof = client.sync_character_auto(
            "ninja:dawn-of-the-hunt:AkinDeadeye",
            account_name="AkinExile#1234",
            local_builds_dir=str(builds_dir),
        )
        assert merged_snap.name == "AkinDeadeye"
        assert merged_snap.level == 90  # live poe.ninja level!
        assert merged_snap.league == "Dawn of the Hunt"
        assert merged_snap.account_name == "AkinExile#1234"
        assert "Silah (Ana El)" in merged_snap.equipped_by_slot
        assert "Silah III (Ana El)" in merged_snap.equipped_by_slot
        assert "Zırh" in merged_snap.equipped_by_slot
        assert merged_snap.anoint_notable_name == "Wild Storm"
        assert len(merged_snap.allocated_passive_set()) >= 5
        # Local skill gem levels/supports preserved AND enriched with poe.ninja icon + extra Wind Dancer skill
        la_skill = next(s for s in merged_snap.skills if s.name == "Lightning Arrow")
        assert la_skill.level == 20
        assert "Martial Tempo" in la_skill.supports
        assert la_skill.icon_url.endswith("LightningArrow.png")
        assert any(s.name == "Wind Dancer" for s in merged_snap.skills)
        assert merged_prof is not None
        assert merged_prof.fire_res == 76
        assert merged_prof.spirit_total == 180
        assert merged_prof.level == 90

        # Syncing AkinStorm (no local PoB2 match) produces clean metadata + inferred Stormweaver DNA
        storm_snap, storm_prof = client.sync_character_auto(
            "ninja:standard:AkinStorm",
            account_name="AkinExile#1234",
            local_builds_dir=str(builds_dir),
        )
        assert storm_snap.name == "AkinStorm"
        assert storm_snap.char_class == "Stormweaver"
        assert storm_snap.equipped_by_slot == {}
        assert [s.name for s in storm_snap.skills] == ["Spark", "Archmage"]
        assert storm_prof is not None
        assert "lightning" in storm_prof.damage_types
        assert "spell" in storm_prof.playstyle_tags
        assert "es" in storm_prof.defence_layers
    finally:
        client.close()
        mock_http.close()


def test_end_to_end_controller_and_dashboard_zero_client_id_sync_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _get_app()
    set_language("tr")

    cfg_dir = tmp_path / "app_cfg"
    cfg_dir.mkdir()
    builds_dir = tmp_path / "user_builds"
    builds_dir.mkdir()

    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.default_poe2_build_dirs", lambda: [])
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.default_poe2_build_dirs", lambda: [])
    monkeypatch.setattr("poe2_exalt_overlay.ui.dashboard_window.default_poe2_build_dirs", lambda: [])

    # 1) Config & DashboardWindow Settings roundtrip + responsive check at 720px / 960px / 1360px
    initial_cfg = AppConfig(
        language="tr",
        account_name="",
        oauth_client_id="",
        local_builds_dir=str(builds_dir),
        char_sync_interval_min=15,
    )
    cfg_file = cfg_dir / "config.json"
    initial_cfg.save(cfg_file)
    reloaded_cfg = AppConfig.load(cfg_file)
    assert reloaded_cfg.local_builds_dir == str(builds_dir)
    assert reloaded_cfg.oauth_client_id == ""

    # Write 1 PoB2 XML build and 1 GGG BuildPlanner .build file into builds_dir
    node_ids = _sample_tree_node_ids(6)
    pob_path = builds_dir / "AkinDeadeye.xml"
    pob_path.write_text(
        _build_full_pob2_xml(
            char_name="AkinDeadeye",
            level=88,
            passive_nodes=node_ids[:4],
            ws1_node=node_ids[4],
            ws2_node=node_ids[5],
        ),
        encoding="utf-8",
    )
    time.sleep(0.02)
    planner_path = builds_dir / "TitanSlammer.build"
    planner_path.write_text(_build_ggg_planner_json(name="TitanSlammer", ascendancy="Warrior1"), encoding="utf-8")
    # Make AkinDeadeye.xml the newest mtime so it is `current=True`
    now_ts = time.time()
    os.utime(planner_path, (now_ts - 10, now_ts - 10))
    os.utime(pob_path, (now_ts, now_ts))

    def _mock_ninja(request: httpx.Request) -> httpx.Response:
        if str(request.url) == f"{POE_NINJA_PROFILE_API_URL}/AkinExile-1234/0":
            return httpx.Response(
                200,
                json=[
                    {
                        "name": "AkinDeadeye",
                        "level": 88,
                        "league": "Dawn of the Hunt",
                        "leagueUrl": "dawn-of-the-hunt",
                        "className": "Deadeye",
                        "isCurrent": True,
                        "skills": [{"name": "Lightning Arrow"}],
                    }
                ],
            )
        return httpx.Response(404, json={"error": "Not found"})

    mock_http = httpx.Client(transport=httpx.MockTransport(_mock_ninja))
    ctrl = PoE2OverlayController(app, config=AppConfig(language="tr", char_sync_interval_min=15))
    ctrl.poe_oauth.http.close()
    ctrl.poe_oauth.http = mock_http
    ctrl.poe_oauth._owns_http = False

    opened_desktop_urls: list[str] = []
    monkeypatch.setattr(
        QDesktopServices,
        "openUrl",
        lambda qurl: (opened_desktop_urls.append(qurl.toString()) or True),
    )

    try:
        dash: DashboardWindow = ctrl.dashboard
        dash.open_settings_tab()
        dash.show()
        app.processEvents()

        # Verify primary GoldButton on Sync Now and GoldOutlineBtn on Optional OAuth Authorize
        assert dash.settings_char_sync_btn.objectName() == "GoldButton"
        assert dash.settings_oauth_login_btn.objectName() == "GoldOutlineBtn"
        assert dash.settings_char_sync_btn.isEnabled()

        # Verify responsive layout at 720px, 960px, and 1360px has zero horizontal overflow & compact height
        assert dash.minimumSizeHint().height() <= 660
        settings_scroll = dash.tabs.widget(5).findChild(QScrollArea)
        assert settings_scroll is not None
        settings_inner = settings_scroll.widget()
        assert settings_inner is not None
        for test_w in (720, 960, 1360):
            dash.resize(test_w, 680)
            app.processEvents()
            assert dash.minimumSize().height() <= 480
            assert settings_inner.minimumSizeHint().width() <= settings_scroll.viewport().width()
            for btn in (
                dash.local_builds_browse_btn,
                dash.open_poe_ninja_btn,
                dash.settings_char_sync_btn,
                dash.settings_oauth_login_btn,
                dash.settings_oauth_logout_btn,
            ):
                assert btn.isVisible()
                assert btn.width() >= btn.minimumSizeHint().width()
                assert btn.mapTo(dash, btn.rect().topRight()).x() <= dash.width()

        # Verify poe.ninja profile button URL with empty account vs Name#1234
        dash.account_name_edit.setText("")
        dash.open_poe_ninja_btn.click()
        assert opened_desktop_urls[-1] == "https://poe.ninja/poe2/profile"

        dash.account_name_edit.setText("AkinExile#1234")
        dash.open_poe_ninja_btn.click()
        assert opened_desktop_urls[-1] == "https://poe.ninja/poe2/profile/AkinExile-1234"

        # Verify Browse folder button updates local_builds_dir_edit, saves config, and triggers auto-sync!
        monkeypatch.setattr(
            QFileDialog,
            "getExistingDirectory",
            lambda *_args, **_kwargs: str(builds_dir),
        )
        dash.local_builds_browse_btn.click()

        deadline = time.monotonic() + 4.0
        while (ctrl._char_sync_in_flight or ctrl._synced_character is None) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()

        assert dash.local_builds_dir_edit.text() == str(builds_dir)
        assert ctrl.config.local_builds_dir == str(builds_dir)
        assert AppConfig.load(cfg_file).local_builds_dir == str(builds_dir)

        # Header character bar & periodic auto-sync timer are now active 100% WITHOUT OAuth!
        assert not ctrl.poe_oauth.is_authenticated
        assert ctrl._char_sync_timer.isActive()
        assert not dash.hdr_oauth_connect_btn.isVisible()
        assert dash.hdr_char_league_combo.isVisible()
        assert dash.hdr_char_combo.isVisible()
        assert dash.hdr_char_sync_btn.isVisible()
        assert dash.hdr_char_tree_btn.isVisible()
        assert dash.hdr_char_combo.count() == 3  # 1 poe.ninja + 2 local builds

        # Verify AkinDeadeye synced into Paperdoll, Build DNA, Ascendancy, Craft, Endgame, PassiveTree & Dock
        assert ctrl._synced_character is not None
        assert ctrl._synced_character.name == "AkinDeadeye"
        assert ctrl.config.character_level == 88
        loaded_gear = ctrl.gear_store.load_all()
        assert "Silah (Ana El)" in loaded_gear
        assert "Silah II (Ana El)" in loaded_gear
        assert "Silah III (Ana El)" in loaded_gear
        assert "Zırh" in loaded_gear
        assert "Kolye" in loaded_gear
        assert "Silah (Ana El)" in dash._equipped_gear
        assert ctrl._build_profile.fire_res == 76
        assert ctrl._build_profile.spirit_total == 180
        assert "lightning" in ctrl._build_profile.damage_types
        assert "AkinDeadeye" in dash.build_tab.oauth_char_title_lbl.text()
        assert "AkinDeadeye" in dash.ascendancy_tab.char_sync_btn.text()
        assert ctrl.dock.hud_char_lbl.text() == "AkinDeadeye (88)"

        # Verify PassiveTreePickerDialog renders synced passives cleanly
        tree_dlg = PassiveTreePickerDialog(
            dash,
            initial_notable_id=ctrl._synced_character.anoint_notable_id,
            allocated_ids=ctrl._synced_character.allocated_passive_set(),
            weapon_set_ids=ctrl._synced_character.weapon_set_node_map(),
            character_title=ctrl._synced_character.header_label(),
            viewer_only=True,
        )
        tree_dlg.close()

        # Select TitanSlammer (.build) from header character dropdown -> switches gear, DNA & dock badge!
        titan_idx = dash.hdr_char_combo.findData(f"local:{planner_path}")
        assert titan_idx >= 0
        dash.hdr_char_combo.setCurrentIndex(titan_idx)
        deadline = time.monotonic() + 4.0
        while (
            ctrl._char_sync_in_flight
            or ctrl._synced_character is None
            or ctrl._synced_character.name != "TitanSlammer"
        ) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()

        assert ctrl._synced_character.name == "TitanSlammer"
        assert ctrl._synced_character.char_class == "Titan"
        assert "phys" in ctrl._build_profile.damage_types
        assert ctrl.dock.hud_char_lbl.text() == "TitanSlammer (84)"

        # Clicking `⟳ Şimdi Senkronla` re-syncs cleanly
        dash.settings_char_sync_btn.click()
        deadline = time.monotonic() + 4.0
        while ctrl._char_sync_in_flight and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        app.processEvents()
        assert "TitanSlammer" in dash.oauth_status_lbl.text()

        # Retranslate UI to English and verify new Zero-Client-ID Settings labels
        en_idx = dash.lang_combo.findData("en")
        assert en_idx >= 0
        dash.lang_combo.setCurrentIndex(en_idx)
        app.processEvents()
        assert dash.open_poe_ninja_btn.text() == t("char.sync.ninja_btn", lang="en")
        assert dash.local_builds_browse_btn.text() == t("char.sync.browse_dir_btn", lang="en")
        assert dash.local_builds_dir_edit.placeholderText() == t("char.sync.local_dir_ph", lang="en")
    finally:
        ctrl._cleanup()
        for attr in ("dashboard", "overlay", "dock", "live_search_win", "cheatsheet", "stash_highlight"):
            win = getattr(ctrl, attr, None)
            if win is not None:
                win.close()
                win.deleteLater()
        app.processEvents()
        mock_http.close()
        set_language("tr")


def test_pkce_oauth_flow_and_unapproved_client_id_guidance_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _get_app()
    set_language("tr")

    # 1) PKCE S256 & loopback OAuth token exchange + 401 refresh rotation + list_characters_auto delegation
    verifier, challenge = generate_pkce_pair()
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert challenge == expected

    port = _free_local_port()
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    clean_uri, host, parsed_port, path = normalize_redirect_uri(redirect_uri)
    assert (clean_uri, host, parsed_port, path) == (redirect_uri, "127.0.0.1", port, "/callback")
    auth_url = build_authorize_url(
        client_id="approved_dev_client",
        redirect_uri=clean_uri,
        state="st_abc",
        code_challenge=challenge,
    )
    assert urlparse(auth_url).path == "/oauth/authorize"

    def _oauth_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == OAUTH_TOKEN_URL:
            form = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            if form.get("grant_type") == "authorization_code":
                return httpx.Response(
                    200,
                    json={
                        "access_token": "tok_v1",
                        "refresh_token": "ref_v1",
                        "expires_in": 36000,
                        "username": "AkinExile#1234",
                        "scope": " ".join(OAUTH_SCOPES),
                    },
                )
            if form.get("grant_type") == "refresh_token":
                return httpx.Response(
                    200,
                    json={
                        "access_token": "tok_v2",
                        "refresh_token": "ref_v2",
                        "expires_in": 36000,
                        "username": "AkinExile#1234",
                    },
                )
        if url == f"{POE_API_BASE_URL}/character/poe2":
            if request.headers.get("Authorization") == "Bearer tok_v1":
                return httpx.Response(401, json={"error": {"message": "Expired"}})
            return httpx.Response(
                200,
                json={
                    "characters": [
                        {
                            "id": "c_oauth_1",
                            "name": "OAuthRanger",
                            "realm": "poe2",
                            "class": "Deadeye",
                            "league": "Dawn of the Hunt",
                            "level": 91,
                            "current": True,
                        }
                    ]
                },
            )
        if url == f"{POE_API_BASE_URL}/character/poe2/OAuthRanger":
            return httpx.Response(
                200,
                json={
                    "character": {
                        "id": "c_oauth_1",
                        "name": "OAuthRanger",
                        "realm": "poe2",
                        "class": "Deadeye",
                        "league": "Dawn of the Hunt",
                        "level": 91,
                        "equipment": [],
                        "skills": [],
                        "passives": {"hashes": [101, 102]},
                    }
                },
            )
        return httpx.Response(404)

    mock_http = httpx.Client(transport=httpx.MockTransport(_oauth_handler))
    oauth_client = PoEOAuthClient(
        client_id="approved_dev_client",
        redirect_uri=redirect_uri,
        store=PoEOAuthStore(base_dir=tmp_path / "oauth_store"),
        http_client=mock_http,
    )
    try:
        def _fake_browser(url_to_open: str) -> None:
            st = parse_qs(urlparse(url_to_open).query)["state"][0]

            def _hit() -> None:
                time.sleep(0.04)
                with httpx.Client(timeout=5.0) as local_c:
                    r = local_c.get(f"{redirect_uri}?code=code_123&state={st}")
                    assert r.status_code == 200

            threading.Thread(target=_hit, daemon=True).start()

        oauth_client.run_interactive_pkce_login(_fake_browser, timeout_s=15.0)
        assert oauth_client.is_authenticated

        # When authenticated, list_characters_auto and sync_character_auto delegate to GGG OAuth API
        chars = oauth_client.list_characters_auto(account_name="AkinExile#1234")
        assert len(chars) == 1 and chars[0].name == "OAuthRanger"
        snap, prof = oauth_client.sync_character_auto("OAuthRanger")
        assert snap.name == "OAuthRanger"
        assert prof is None

        raw_url = snap.passive_tree_url()
        b64_part = raw_url.rsplit("/", 1)[-1]
        raw_bytes = base64.urlsafe_b64decode((b64_part + "=" * ((4 - len(b64_part) % 4) % 4)).encode("ascii"))
        ver, _cls_b, _asc_b = struct.unpack(">IBB", raw_bytes[:6])
        assert ver == 7
    finally:
        oauth_client.close()
        mock_http.close()

    # 2) Friendly guidance when GGG rejects an arbitrary client_id with `invalid_client`
    cfg_dir = tmp_path / "ctrl_cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: cfg_dir)

    ctrl = PoE2OverlayController(
        app,
        config=AppConfig(language="tr", oauth_client_id="poe2exalt"),
    )
    try:
        ctrl._oauth_login_seq = 7
        ctrl._on_oauth_login_err(
            7,
            "GGG OAuth yetkilendirme reddedildi: invalid_client — The client id supplied is invalid",
        )
        status_txt = ctrl.dashboard.oauth_status_lbl.text()
        assert "poe2exalt" in status_txt
        assert "invalid_client" in status_txt
    finally:
        ctrl._cleanup()
        for attr in ("dashboard", "overlay", "dock", "live_search_win", "cheatsheet", "stash_highlight"):
            win = getattr(ctrl, attr, None)
            if win is not None:
                win.close()
                win.deleteLater()
        app.processEvents()
        set_language("tr")


def test_is_oauth_client_pending_approval_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    assert DEFAULT_OAUTH_CLIENT_ID == "poe2exaltoverlay"
    assert OAUTH_DEFAULT_CLIENT_APPROVED is False

    assert is_oauth_client_pending_approval("poe2exaltoverlay") is True
    assert is_oauth_client_pending_approval("  PoE2ExaltOverlay ") is True
    assert is_oauth_client_pending_approval("custom_id") is False
    assert is_oauth_client_pending_approval("poe2exalt") is False
    assert is_oauth_client_pending_approval("") is False

    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.OAUTH_DEFAULT_CLIENT_APPROVED", True)
    assert is_oauth_client_pending_approval("poe2exaltoverlay") is False


def test_dashboard_oauth_beta_badge_visibility_and_retranslate(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _get_app()
    set_language("en")
    win = DashboardWindow(AppConfig(language="en", oauth_client_id="poe2exaltoverlay"))
    try:
        assert not win.oauth_beta_badge.isHidden()
        assert not win.oauth_pending_hint.isHidden()
        assert win.oauth_beta_badge.text() == t("char.oauth.beta_badge")
        assert win.oauth_pending_hint.text() == t("char.oauth.pending_hint")
        assert t("char.oauth.beta_badge") in win.hdr_oauth_connect_btn.toolTip()

        # Retranslate updates both badge and hint labels
        set_language("tr")
        win.retranslate_ui()
        assert win.oauth_beta_badge.text() == t("char.oauth.beta_badge")
        assert win.oauth_pending_hint.text() == t("char.oauth.pending_hint")

        # Switching to a custom client_id hides both badge and hint immediately
        win.oauth_client_id_edit.setText("custom_id")
        app.processEvents()
        assert win.oauth_beta_badge.isHidden()
        assert win.oauth_pending_hint.isHidden()
        assert t("char.oauth.beta_badge") not in win.hdr_oauth_connect_btn.toolTip()

        # Switching back to default shows them again
        win.oauth_client_id_edit.setText("poe2exaltoverlay")
        app.processEvents()
        assert not win.oauth_beta_badge.isHidden()
        assert not win.oauth_pending_hint.isHidden()

        # Flipping OAUTH_DEFAULT_CLIENT_APPROVED to True hides them
        monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.OAUTH_DEFAULT_CLIENT_APPROVED", True)
        win._refresh_oauth_pending_ui()
        assert win.oauth_beta_badge.isHidden()
        assert win.oauth_pending_hint.isHidden()
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()
        set_language("tr")


def test_controller_start_oauth_login_guards_pending_default_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _get_app()
    set_language("en")
    cfg_dir = tmp_path / "pending_guard_cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr("poe2_exalt_overlay.config.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.ui.app.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.poe_oauth.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.build_profile.get_config_dir", lambda: cfg_dir)
    monkeypatch.setattr("poe2_exalt_overlay.upgrade_finder.get_config_dir", lambda: cfg_dir)

    ctrl = PoE2OverlayController(
        app,
        config=AppConfig(language="en", oauth_client_id="poe2exaltoverlay"),
    )
    try:
        pkce_called: list[bool] = []
        ninja_refreshed: list[tuple[bool, bool]] = []
        monkeypatch.setattr(
            ctrl.poe_oauth,
            "run_interactive_pkce_login",
            lambda *_a, **_kw: pkce_called.append(True),
        )
        monkeypatch.setattr(
            ctrl,
            "refresh_poe2_character_list",
            lambda *, auto_sync_selected=True, background=False: ninja_refreshed.append(
                (auto_sync_selected, background)
            ),
        )

        # Simulate clicking the primary "Sync via poe.ninja / PoB2" button in QMessageBox
        from PySide6.QtWidgets import QMessageBox

        dialog_seen: dict[str, str] = {}

        def _fake_exec_use_ninja(box: QMessageBox) -> int:
            dialog_seen["title"] = box.windowTitle()
            dialog_seen["text"] = box.text()
            for btn in box.buttons():
                if btn.text() == t("char.oauth.pending_use_ninja"):
                    btn.click()
                    break
            return 0

        monkeypatch.setattr(QMessageBox, "exec", _fake_exec_use_ninja)
        ctrl._start_oauth_login()

        assert pkce_called == []
        assert ctrl._char_sync_in_flight is False
        assert ctrl.dashboard.oauth_status_lbl.text() == t("char.oauth.beta_badge")
        assert dialog_seen["title"] == t("char.oauth.pending_dialog_title")
        assert dialog_seen["text"] == t("char.oauth.pending_dialog_body")
        assert ninja_refreshed == [(True, False)]
    finally:
        ctrl._cleanup()
        for attr in ("dashboard", "overlay", "dock", "live_search_win", "cheatsheet", "stash_highlight"):
            win = getattr(ctrl, attr, None)
            if win is not None:
                win.close()
                win.deleteLater()
        app.processEvents()
        set_language("tr")


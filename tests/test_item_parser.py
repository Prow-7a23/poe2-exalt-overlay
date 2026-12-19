"""item_parser.py birim testleri."""

import pytest

from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.models import ModOrigin
from poe2_exalt_overlay.samples import (
    SAMPLE_ADEPT_RUNE,
    SAMPLE_DIVINE_ORB,
    SAMPLE_RARE_BODY_ARMOUR,
    SAMPLE_RARE_BOW,
    SAMPLE_UNIDENTIFIED_UNIQUE,
    SAMPLE_UNIQUE_WEAPON,
)


def test_parse_rare_bow_with_tiers_and_q20() -> None:
    item = parse_item_text(SAMPLE_RARE_BOW)
    assert item.item_class == "Bows"
    assert item.rarity == "Rare"
    assert item.name == "Vortex Song"
    assert item.base_type == "Gemini Bow"
    assert item.quality == 14
    assert item.item_level == 81
    assert item.rune_sockets == 2
    assert item.weapon is not None

    # Phys avg: (88+165)/2 = 126.5 * 1.38 = 174.57 -> 174.6
    # Ele avg: (24+48)/2 + (14+82)/2 = 36 + 48 = 84 * 1.38 = 115.92 -> 115.9
    assert item.weapon.phys_dps == pytest.approx(174.6, abs=0.2)
    assert item.weapon.ele_dps == pytest.approx(115.9, abs=0.2)
    assert item.weapon.total_dps == pytest.approx(290.5, abs=0.3)
    # Q20 multiplicative: 174.6 * (1.20 / 1.14) = 183.8
    assert item.weapon.pdps_q20 == pytest.approx(183.8, abs=0.3)
    assert item.weapon.total_dps_q20 > item.weapon.total_dps
    assert item.weapon.crit_chance == pytest.approx(7.4)

    implicits = [m for m in item.mods if m.origin == ModOrigin.IMPLICIT]
    assert len(implicits) == 1
    assert implicits[0].clean_text == "Bow Attacks fire an additional Arrow"

    phys_mod = next(m for m in item.mods if "increased Physical Damage" in m.clean_text)
    assert phys_mod.clean_text == "142% increased Physical Damage"
    assert phys_mod.affix_type == "prefix"
    assert phys_mod.tier == 2
    assert phys_mod.roll_min == 135.0
    assert phys_mod.roll_max == 154.0


def test_parse_rare_armour_rune_and_pseudo() -> None:
    item = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    assert item.item_class == "Body Armours"
    assert item.armour is not None
    assert item.armour.energy_shield == 386.0
    assert item.rune_sockets == 2

    rune_mods = [m for m in item.mods if m.origin == ModOrigin.RUNE]
    assert len(rune_mods) == 1
    assert rune_mods[0].clean_text == "36% increased Energy Shield"

    assert item.pseudo_totals["total_life"] == 118.0
    assert item.pseudo_totals["total_ele_res"] == 79.0


def test_parse_unique_skips_flavour_text() -> None:
    item = parse_item_text(SAMPLE_UNIQUE_WEAPON)
    assert item.rarity == "Unique"
    assert item.name == "Runeseeker's Call"
    assert item.base_type == "Runemastered Runic Fork"
    assert not item.unidentified
    texts = [m.clean_text for m in item.mods]
    assert "+4 to Level of all Spell Skills" in texts
    assert "118% increased Spell Damage" in texts
    assert not any("ancient metal" in t for t in texts)


def test_parse_unidentified_unique() -> None:
    item = parse_item_text(SAMPLE_UNIDENTIFIED_UNIQUE)
    assert item.rarity == "Unique"
    assert item.unidentified is True
    assert item.name == ""
    assert item.base_type == "Expert Hexer's Robe"


def test_parse_rune_and_currency_stack() -> None:
    rune = parse_item_text(SAMPLE_ADEPT_RUNE)
    assert rune.name == "Adept Rune"
    assert rune.stack_size == 5
    assert rune.max_stack == 10
    assert rune.mods == []

    div = parse_item_text(SAMPLE_DIVINE_ORB)
    assert div.name == "Divine Orb"
    assert div.stack_size == 3
    assert div.max_stack == 20


def test_parse_magic_waystone_extracts_properties_and_base() -> None:
    from poe2_exalt_overlay.item_parser import parse_trade_api_item
    from poe2_exalt_overlay.samples import SAMPLE_MAGIC_WAYSTONE

    ws = parse_item_text(SAMPLE_MAGIC_WAYSTONE)
    assert ws.item_class == "Waystones"
    assert ws.rarity == "Magic"
    assert ws.name == "Waystone (Tier 1) of Drought"
    assert ws.base_type == "Waystone (Tier 1)"
    assert ws.item_level == 60
    assert ws.waystone_tier == 1
    assert ws.monster_level == 65
    assert ws.waystone_revives == 5
    assert ws.waystone_pack_size == 7
    assert ws.waystone_drop_chance == 15
    assert len(ws.mods) == 1
    assert ws.mods[0].clean_text == "Players gain 21% reduced Flask Charges"
    assert ws.mods[0].affix_type == "suffix"
    assert ws.mods[0].tier == 1

    ws_plain = parse_item_text(
        """Item Class: Waystones
Rarity: Magic
Abundant Waystone (Tier 15) of Drought
--------
Monster Level: 79
Revives Available: 3
Pack Size: +18% (augmented)
Waystone Drop Chance: +120% (augmented)
Item Rarity: +45% (augmented)
--------
Item Level: 81
--------
Players gain 21% reduced Flask Charges
--------
Can be used in a Map Device, allowing you to enter a Map. Waystones can only be used once.
"""
    )
    assert ws_plain.waystone_tier == 15
    assert ws_plain.base_type == "Waystone (Tier 15)"
    assert ws_plain.name == "Abundant Waystone (Tier 15) of Drought"
    assert ws_plain.waystone_rarity == 45
    assert [m.clean_text for m in ws_plain.mods] == ["Players gain 21% reduced Flask Charges"]

    api_ws = parse_trade_api_item(
        {
            "name": "",
            "typeLine": "Waystone (Tier 1) of Drought",
            "baseType": "Waystone (Tier 1)",
            "rarity": "Magic",
            "ilvl": 60,
            "properties": [
                {"name": "Monster Level", "values": [["65", 0]]},
                {"name": "Revives Available", "values": [["5", 0]]},
                {"name": "Pack Size", "values": [["+7%", 1]]},
                {"name": "Waystone Drop Chance", "values": [["+15%", 1]]},
            ],
            "explicitMods": ["Players gain 21% reduced Flask Charges"],
        }
    )
    assert api_ws.item_class == "Waystones"
    assert api_ws.waystone_tier == 1
    assert api_ws.monster_level == 65
    assert api_ws.waystone_revives == 5
    assert api_ws.waystone_pack_size == 7
    assert api_ws.waystone_drop_chance == 15


def test_pseudo_totals_negative_and_dual_mods() -> None:
    item = parse_item_text(
        """Item Class: Body Armours
Rarity: Rare
Cursed Vest
Vaal Regalia
--------
Energy Shield: 200
--------
Item Level: 75
--------
+40% to Fire Resistance
-15% to Fire Resistance
-10% to all Elemental Resistances
+15% to Fire and Cold Resistances
+100 to maximum Life
-25 to maximum Life
+12 to Strength and Dexterity
"""
    )
    # Life: 100 - 25 = 75
    assert item.pseudo_totals["total_life"] == 75.0
    # Ele res: (40 - 15 + 15) fire + 15 cold + (-10 * 3) all ele = 55 - 30 = 25
    assert item.pseudo_totals["total_ele_res"] == 25.0
    assert item.pseudo_totals["total_all_res"] == 25.0
    # Attr: 12 str + 12 dex = 24
    assert item.pseudo_totals["total_attributes"] == 24.0


def test_property_lines_charges_runic_ward_and_range_edge_cases() -> None:
    flask = parse_item_text(
        """Item Class: Life Flasks
Rarity: Magic
Greater Life Flask
--------
Charges: 60
--------
Item Level: 50
"""
    )
    assert flask.mods == []

    helm = parse_item_text(
        """Item Class: Helmets
Rarity: Rare
Ward Helm
Iron Helm
--------
Runic Ward: 150 (augmented)
--------
Item Level: 75
--------
74 (68-79)% increased Armour
5-10% increased Evasion Rating
"""
    )
    assert [m.clean_text for m in helm.mods] == [
        "74% increased Armour",
        "5-10% increased Evasion Rating",
    ]
    assert helm.mods[0].roll_min == 68.0
    assert helm.mods[0].roll_max == 79.0
    assert helm.mods[0].values == [74.0]
    assert helm.mods[1].values == [5.0, 10.0]



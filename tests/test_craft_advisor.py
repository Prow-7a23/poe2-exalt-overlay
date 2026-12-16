"""PoE 2 Craft Advisor analiz ve maliyet motoru birim testleri."""

import pytest

from poe2_exalt_overlay.craft_advisor import CraftAdvisor
from poe2_exalt_overlay.item_parser import parse_item_text, parse_trade_api_item
from poe2_exalt_overlay.models import CurrencyRates, EconomyQuote
from poe2_exalt_overlay.samples import (
    SAMPLE_DESECRATED_SWORD,
    SAMPLE_RARE_BODY_ARMOUR,
    SAMPLE_RARE_BOW,
    SAMPLE_UNIQUE_WEAPON,
)


def _mock_rates() -> CurrencyRates:
    return CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=220.5,
        exalted_per_chaos=7.2,
        currency_to_exalted={"exalted": 1.0, "divine": 220.5, "chaos": 7.2},
    )


def _mock_quotes() -> list[EconomyQuote]:
    specs = [
        ("Blacksmith's Whetstone", "Currency", 1.4),
        ("Arcanist's Etcher", "Currency", 0.75),
        ("Armourer's Scrap", "Currency", 2.25),
        ("Artificer's Orb", "Currency", 1.3),
        ("Exalted Orb", "Currency", 1.0),
        ("Greater Exalted Orb", "Currency", 12.7),
        ("Perfect Exalted Orb", "Currency", 273.4),
        ("Chaos Orb", "Currency", 7.2),
        ("Orb of Alchemy", "Currency", 1.1),
        ("Orb of Transmutation", "Currency", 0.16),
        ("Orb of Augmentation", "Currency", 0.17),
        ("Regal Orb", "Currency", 0.74),
        ("Greater Regal Orb", "Currency", 2.2),
        ("Orb of Annulment", "Currency", 48.3),
        ("Fracturing Orb", "Currency", 368.2),
        ("Divine Orb", "Currency", 220.5),
        ("Vaal Orb", "Currency", 1.92),
        ("Greater Iron Rune", "Runes", 8.75),
        ("Iron Rune", "Runes", 11.4),
        ("Perfect Iron Rune", "Runes", 178.0),
        ("Preserved Jawbone", "Abyss", 3.5),
        ("Gnawed Jawbone", "Abyss", 5.6),
        ("Preserved Rib", "Abyss", 11.7),
        ("Omen of Abyssal Echoes", "Ritual", 566.7),
        ("Omen of Light", "Ritual", 1940.4),
        ("Omen of Greater Exaltation", "Ritual", 7.9),
        ("Omen of Sinistral Exaltation", "Ritual", 6.9),
        ("Omen of the Liege", "Ritual", 2.2),
        ("Omen of Sinistral Necromancy", "Ritual", 78.0),
        ("Omen of Whittling", "Ritual", 507.2),
        ("Perfect Essence of Haste", "Essences", 4.8),
        ("Perfect Essence of Battle", "Essences", 83.3),
    ]
    return [
        EconomyQuote(
            name=name,
            base_type=name,
            category=cat,
            exalted_value=ex,
            divine_value=round(ex / 220.5, 4),
            chaos_value=round(ex / 7.2, 4),
        )
        for name, cat, ex in specs
    ]


def test_parse_desecrated_sword_and_sanctified_lock() -> None:
    item = parse_item_text(SAMPLE_DESECRATED_SWORD)
    assert item.display_title == "Foe Razor (Flourished Longsword)"
    assert item.unrevealed_desecrated is True
    assert item.corrupted is False
    assert item.sanctified is False
    assert item.quality == 0
    assert item.rune_sockets == 0
    assert item.weapon is not None
    assert item.weapon.phys_dps == pytest.approx(162.6, abs=0.2)
    assert item.weapon.pdps_q20 == pytest.approx(195.1, abs=0.2)

    mod_texts = [m.clean_text for m in item.mods]
    assert "Grants Skill: Parry" in mod_texts
    assert "49% increased Physical Damage" in mod_texts
    assert "+2 to Level of all Melee Skills" in mod_texts
    assert "Adds 28 to 49 Physical Damage" in mod_texts
    assert not any("well of souls" in t.lower() for t in mod_texts)

    sanctified = parse_item_text(SAMPLE_DESECRATED_SWORD + "\n--------\nSanctified\n")
    assert sanctified.sanctified is True
    advisor = CraftAdvisor()
    plan_sanc = advisor.build_craft_plan(sanctified, quotes=_mock_quotes(), rates=_mock_rates())
    assert plan_sanc.analysis.is_locked is True
    assert plan_sanc.recommendations == []

    corrupted = parse_item_text(SAMPLE_DESECRATED_SWORD + "\n--------\nCorrupted\n")
    plan_corr = advisor.build_craft_plan(corrupted, quotes=_mock_quotes(), rates=_mock_rates())
    assert plan_corr.analysis.is_locked is True
    assert plan_corr.recommendations == []

    api_item = parse_trade_api_item({
        "name": "Foe Razor",
        "baseType": "Flourished Longsword",
        "frameType": 2,
        "sanctified": True,
        "desecrated": True,
    })
    assert api_item.sanctified is True
    assert api_item.unrevealed_desecrated is True


def test_craft_plan_desecrated_sword_recommendations_and_prices() -> None:
    item = parse_item_text(SAMPLE_DESECRATED_SWORD)
    advisor = CraftAdvisor()
    plan = advisor.build_craft_plan(
        item,
        league="Conquerors of Wraeclast",
        budget_mode="auto",
        goal="auto",
        quotes=_mock_quotes(),
        rates=_mock_rates(),
    )

    an = plan.analysis
    assert an.item_category == "martial_weapon"
    assert an.item_tier_hint == "leveling"
    assert an.occupied_affixes == 4
    assert an.open_affixes == 2
    assert an.prefix_count == 2
    assert an.suffix_count == 1
    assert an.unknown_side_count == 1
    assert an.missing_quality == 20
    assert an.missing_sockets == 2
    assert an.has_desecrated is True
    assert an.unrevealed_desecrated is True

    assert plan.recommendations[0].currency_name == "Well of Souls"
    assert plan.recommendations[0].unit_price_ex == 0.0

    by_name = {r.currency_name: r for r in plan.recommendations}
    assert by_name["Blacksmith's Whetstone"].quantity == 5
    assert by_name["Blacksmith's Whetstone"].total_cost_ex == pytest.approx(7.0, abs=0.05)
    assert by_name["Artificer's Orb"].quantity == 2
    assert by_name["Artificer's Orb"].total_cost_ex == pytest.approx(2.6, abs=0.05)
    assert by_name["Greater Iron Rune"].quantity == 2
    assert by_name["Greater Iron Rune"].total_cost_ex == pytest.approx(17.5, abs=0.05)
    assert by_name["Exalted Orb"].quantity == 2
    assert by_name["Exalted Orb"].total_cost_ex == pytest.approx(2.0, abs=0.05)
    assert plan.safe_total_ex == pytest.approx(29.1, abs=0.05)

    # Zaten Desecrated mod bulunduğu için tekrar Bone önerilmemeli
    assert "Preserved Jawbone" not in by_name
    assert "Gnawed Jawbone" not in by_name

    # Pahalı Abyss Omenleri (Abyssal Echoes, Light) endgame + uyarı içermeli
    assert by_name["Omen of Abyssal Echoes"].budget_tier == "endgame"
    assert by_name["Omen of Abyssal Echoes"].warning
    assert by_name["Omen of Light"].budget_tier == "endgame"
    assert by_name["Omen of Light"].warning


def test_craft_plan_rare_weapon_without_desecrated_suggests_jawbone() -> None:
    advisor = CraftAdvisor()
    quotes = _mock_quotes()
    rates = _mock_rates()

    bow = parse_item_text(SAMPLE_RARE_BOW)
    plan_bow = advisor.build_craft_plan(bow, quotes=quotes, rates=rates)
    assert plan_bow.analysis.occupied_affixes == 6
    assert plan_bow.analysis.open_affixes == 0
    bow_names = {r.currency_name for r in plan_bow.recommendations}
    assert "Exalted Orb" not in bow_names
    assert "Preserved Jawbone" in bow_names
    assert "Omen of the Liege" in bow_names
    assert "Omen of Sinistral Necromancy" in bow_names

    sword_3mod = parse_item_text("""Item Class: Two Hand Swords
Rarity: Rare
Test Blade
Flourished Longsword
--------
Item Level: 55
--------
Grants Skill: Parry (implicit)
--------
75% increased Physical Damage
+22% to Fire Resistance
Adds 12 to 24 Physical Damage
""")
    plan_sw = advisor.build_craft_plan(sword_3mod, quotes=quotes, rates=rates)
    assert plan_sw.analysis.occupied_affixes == 3
    assert plan_sw.analysis.open_affixes == 3
    sw_by_name = {r.currency_name: r for r in plan_sw.recommendations}
    assert "Preserved Jawbone" in sw_by_name
    assert sw_by_name["Exalted Orb"].quantity == 3


def test_craft_plan_rare_armour_6_of_6_and_other_rarities() -> None:
    advisor = CraftAdvisor()
    quotes = _mock_quotes()
    rates = _mock_rates()

    armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    plan_arm = advisor.build_craft_plan(armour, quotes=quotes, rates=rates)
    assert plan_arm.analysis.item_category == "armour"
    assert plan_arm.analysis.occupied_affixes == 6
    assert plan_arm.analysis.open_affixes == 0
    arm_names = {r.currency_name for r in plan_arm.recommendations}
    assert "Exalted Orb" not in arm_names
    assert "Preserved Rib" in arm_names
    assert "Chaos Orb" in arm_names
    assert "Omen of Whittling" in arm_names

    normal_sword = parse_item_text("""Item Class: Two Hand Swords
Rarity: Normal
Flourished Longsword
--------
Item Level: 50
--------
Grants Skill: Parry (implicit)
""")
    plan_norm = advisor.build_craft_plan(normal_sword, quotes=quotes, rates=rates)
    norm_names = {r.currency_name for r in plan_norm.recommendations}
    assert {"Blacksmith's Whetstone", "Artificer's Orb", "Orb of Alchemy", "Orb of Transmutation"} <= norm_names

    magic_sword = parse_item_text("""Item Class: Two Hand Swords
Rarity: Magic
Cruel Flourished Longsword
--------
Item Level: 50
--------
Grants Skill: Parry (implicit)
--------
80% increased Physical Damage
""")
    plan_mag = advisor.build_craft_plan(magic_sword, quotes=quotes, rates=rates)
    assert plan_mag.analysis.occupied_affixes == 1
    assert plan_mag.analysis.open_affixes == 1
    mag_names = {r.currency_name for r in plan_mag.recommendations}
    assert {"Orb of Augmentation", "Regal Orb", "Orb of Alchemy"} <= mag_names

    unique_staff = parse_item_text(SAMPLE_UNIQUE_WEAPON)
    plan_uniq = advisor.build_craft_plan(unique_staff, quotes=quotes, rates=rates)
    uniq_names = {r.currency_name for r in plan_uniq.recommendations}
    assert {"Arcanist's Etcher", "Artificer's Orb", "Vaal Orb"} <= uniq_names
    assert "Exalted Orb" not in uniq_names
    assert "Preserved Jawbone" not in uniq_names

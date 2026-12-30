"""Yükseltme Bul (Upgrade Finder) ve gereksinim ayrıştırıcı testleri."""

from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
import json

import httpx

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.item_parser import parse_item_text, parse_trade_api_item
from poe2_exalt_overlay.models import CurrencyRates, ModOrigin, UpgradeSearchOptions
from poe2_exalt_overlay.samples import SAMPLE_LEVELING_SWORD, SAMPLE_RARE_BODY_ARMOUR
from poe2_exalt_overlay.stat_matcher import StatMatcher, build_seller_trade_url, decode_trade_query_slug
from poe2_exalt_overlay.trade_client import Trade2Client
from poe2_exalt_overlay.upgrade_finder import EquippedGearStore, UpgradeFinder


def _rates() -> CurrencyRates:
    return CurrencyRates(
        league="Standard",
        exalted_per_divine=200.0,
        exalted_per_chaos=6.0,
        currency_to_exalted={"exalted": 1.0, "divine": 200.0, "chaos": 6.0},
    )


def test_parse_leveling_sword_requirements_and_dps() -> None:
    item = parse_item_text(SAMPLE_LEVELING_SWORD)
    assert item.display_title == "Eagle Skewer (Flourished Longsword)"
    assert item.req_level == 33
    assert item.req_str == 39
    assert item.req_dex == 29
    assert item.req_int is None
    assert item.rune_sockets == 2
    assert item.weapon is not None
    assert item.weapon.phys_dps == 140.6
    assert item.weapon.ele_dps == 29.1
    assert item.weapon.total_dps == 169.7

    mod_texts = [m.clean_text for m in item.mods]
    assert not any(t.startswith(("Level:", "Str:", "Dex:", "Int:")) for t in mod_texts)


def test_parse_trade_api_item_extracts_requirements() -> None:
    item_obj = {
        "name": "Tempest Claymore",
        "typeLine": "Broad Greatsword",
        "baseType": "Broad Greatsword",
        "frameType": 2,
        "ilvl": 42,
        "properties": [
            {"name": "Two Handed Sword"},
            {"name": "Physical Damage", "values": [["140-185", 1]]},
            {"name": "Elemental Damage", "values": [["20-40", 4]]},
            {"name": "Critical Hit Chance", "values": [["5.80%", 1]]},
            {"name": "Attacks per Second", "values": [["1.40", 1]]},
        ],
        "requirements": [
            {"name": "Level", "values": [["38", 0]]},
            {"name": "Str", "values": [["44", 0]]},
            {"name": "Dex", "values": [["32", 0]]},
            {"name": "Int", "values": [["18", 0]]},
        ],
        "explicitMods": ["98% increased Physical Damage", "+42 to maximum Life"],
    }
    parsed = parse_trade_api_item(item_obj)
    assert parsed.req_level == 38
    assert parsed.req_str == 44
    assert parsed.req_dex == 32
    assert parsed.req_int == 18
    assert parsed.weapon is not None
    assert parsed.weapon.total_dps > 250.0
    assert "Requirements:" in parsed.raw_text
    assert "Level: 38" in parsed.raw_text


def test_upgrade_filter_rows_and_query_building(tmp_path: Path) -> None:
    cfg = AppConfig(account_name="TestUser#1234")
    matcher = StatMatcher(cache_dir=tmp_path)
    econ = EconomyClient(cache_dir=tmp_path)
    trade = Trade2Client()
    finder = UpgradeFinder(cfg, econ, matcher, trade)

    try:
        sword = parse_item_text(SAMPLE_LEVELING_SWORD)
        rows = finder.build_upgrade_filter_rows(sword, min_gain_pct=10.0, primary_metric="auto")
        dps_rows = [r for r in rows if r.filter_kind == "dps" and r.enabled]
        assert len(dps_rows) == 1
        assert dps_rows[0].min_val is not None and dps_rows[0].min_val >= 186.6
        # Yerel silah modları DPS ile kapsandığı için kilitli olmamalı
        assert not any(r.enabled and r.filter_kind == "" and "Physical Damage" in r.label for r in rows)

        opts_best = UpgradeSearchOptions(
            max_budget=25.0,
            budget_currency="exalted_eq",
            max_level=40,
            min_gain_pct=10.0,
            sort_mode="best_in_budget",
            include_uniques=True,
        )
        q1 = finder.build_upgrade_query(sword, rows, opts_best)
        tf = q1["query"]["filters"]["type_filters"]["filters"]
        assert q1["query"]["type"] == "Flourished Longsword"
        assert "category" not in tf
        assert "rarity" not in tf
        assert q1["query"]["filters"]["equipment_filters"]["filters"]["dps"]["min"] >= 186.6
        assert q1["query"]["filters"]["trade_filters"]["filters"]["price"] == {"max": 25.0}
        assert q1["query"]["filters"]["req_filters"]["filters"]["lvl"] == {"max": 40}
        assert q1["sort"] == {"price": "desc"}

        # Parry işareti kaldırılırsa tüm Two Hand Swords kategorisinde aramalı
        parry_row = next(r for r in rows if r.filter_kind == "intrinsic_skill")
        parry_row.enabled = False
        q_all = finder.build_upgrade_query(sword, rows, opts_best)
        assert "type" not in q_all["query"]
        assert q_all["query"]["filters"]["type_filters"]["filters"]["category"] == {"option": "weapon.twosword"}
        parry_row.enabled = True

        # build_seller_trade_url mevcut price bütçesini ezmemeli (PoE 2 1.0 gzip slug)
        seller_url = build_seller_trade_url("Standard", q1, "FastSeller#999")
        assert seller_url.startswith("https://pathofexile2.com/trade/search/poe2/Standard/H4sI")
        assert "?q=" not in seller_url
        slug = urlparse(seller_url).path.rstrip("/").rsplit("/", 1)[-1]
        embedded_query = decode_trade_query_slug(slug)
        assert isinstance(embedded_query, dict)
        tf_trade = embedded_query["filters"]["trade_filters"]["filters"]
        assert tf_trade["price"] == {"max": 25.0}
        assert tf_trade["account"] == {"input": "FastSeller#999"}

        # Divine + Unique hariç + en ucuz sıralama
        opts_cheap = UpgradeSearchOptions(
            max_budget=2.5,
            budget_currency="divine",
            max_level=None,
            min_gain_pct=20.0,
            sort_mode="cheapest_upgrade",
            include_uniques=False,
        )
        q2 = finder.build_upgrade_query(sword, rows, opts_cheap)
        assert q2["query"]["filters"]["type_filters"]["filters"]["rarity"] == {"option": "nonunique"}
        assert q2["query"]["filters"]["trade_filters"]["filters"]["price"] == {"max": 2.5, "option": "divine"}
        assert "req_filters" not in q2["query"]["filters"]
        assert q2["sort"] == {"price": "asc"}

        # Zırh filtresi: dominant Energy Shield + Can/Direnç pseudo koruması açık olmalı
        armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
        armour_rows = finder.build_upgrade_filter_rows(armour, min_gain_pct=10.0, primary_metric="auto")
        assert any(r.filter_kind == "es" and r.enabled and (r.min_val or 0) >= 420 for r in armour_rows)
        assert any(r.stat_id == "pseudo.pseudo_total_life" and r.enabled for r in armour_rows)
        assert any(r.stat_id == "pseudo.pseudo_total_elemental_resistance" and r.enabled for r in armour_rows)
    finally:
        econ.close()
        trade.close()


def test_upgrade_search_mocks_ranking_and_self_exclusion(tmp_path: Path) -> None:
    fetch_payload = {
        "result": [
            {
                "id": "u_self",
                "listing": {
                    "indexed": "2026-12-15T18:00:00Z",
                    "price": {"amount": 10, "currency": "exalted"},
                    "account": {"name": "TestUser#1234"},
                    "fee": 1200,
                },
                "item": {
                    "name": "My Own Sword",
                    "typeLine": "Flourished Longsword",
                    "baseType": "Flourished Longsword",
                    "frameType": 2,
                    "ilvl": 40,
                    "properties": [
                        {"name": "Two Handed Sword"},
                        {"name": "Physical Damage", "values": [["160-200", 1]]},
                        {"name": "Attacks per Second", "values": [["1.50", 1]]},
                    ],
                    "requirements": [{"name": "Level", "values": [["36", 0]]}],
                    "explicitMods": [],
                },
            },
            {
                "id": "u_best",
                "listing": {
                    "indexed": "2026-12-15T17:45:00Z",
                    "price": {"amount": 18, "currency": "exalted"},
                    "account": {"name": "BladeVendor#777"},
                    "fee": 2500,
                },
                "item": {
                    "name": "Gale Edge",
                    "typeLine": "Broad Greatsword",
                    "baseType": "Broad Greatsword",
                    "frameType": 2,
                    "ilvl": 42,
                    "properties": [
                        {"name": "Two Handed Sword"},
                        {"name": "Physical Damage", "values": [["135-185", 1]]},
                        {"name": "Elemental Damage", "values": [["20-40", 4]]},
                        {"name": "Critical Hit Chance", "values": [["6.00%", 1]]},
                        {"name": "Attacks per Second", "values": [["1.4105", 1]]},
                    ],
                    "requirements": [{"name": "Level", "values": [["38", 0]]}],
                    "explicitMods": [
                        "112% increased Physical Damage",
                        "+52 to maximum Life",
                        "+24% to Fire Resistance",
                    ],
                },
            },
            {
                "id": "u_budget",
                "listing": {
                    "indexed": "2026-12-15T17:30:00Z",
                    "price": {"amount": 7, "currency": "exalted"},
                    "account": {"name": "CheapCraft#111"},
                    "fee": 1400,
                },
                "item": {
                    "name": "Stone Fang",
                    "typeLine": "Flourished Longsword",
                    "baseType": "Flourished Longsword",
                    "frameType": 2,
                    "ilvl": 37,
                    "properties": [
                        {"name": "Two Handed Sword"},
                        {"name": "Physical Damage", "values": [["118-168", 1]]},
                        {"name": "Attacks per Second", "values": [["1.5035", 1]]},
                    ],
                    "requirements": [{"name": "Level", "values": [["35", 0]]}],
                    "explicitMods": ["85% increased Physical Damage"],
                },
            },
        ]
    }

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "/api/trade/search/poe2/" in request.url.path:
            return httpx.Response(200, json={"id": "UPGQ1", "total": 14, "result": ["u_self", "u_best", "u_budget"]})
        if request.method == "GET" and "/api/trade/fetch/" in request.url.path:
            return httpx.Response(200, json=fetch_payload)
        return httpx.Response(404)

    cfg = AppConfig(account_name="TestUser#1234")
    matcher = StatMatcher(cache_dir=tmp_path)
    econ = EconomyClient(cache_dir=tmp_path)
    trade = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(_handler)))
    finder = UpgradeFinder(cfg, econ, matcher, trade)

    try:
        sword = parse_item_text(SAMPLE_LEVELING_SWORD)
        rows = finder.build_upgrade_filter_rows(sword, min_gain_pct=10.0)

        res_best = finder.search_upgrades(
            sword,
            rows,
            UpgradeSearchOptions(max_budget=25.0, max_level=40, sort_mode="best_in_budget"),
            league="Standard",
            rates=_rates(),
        )
        assert res_best.error is None
        assert res_best.total == 14
        assert len(res_best.candidates) == 2  # u_self elenmeli
        assert res_best.candidates[0].listing.listing_id == "u_best"
        assert res_best.candidates[0].verdict == "big_upgrade"
        assert (res_best.candidates[0].primary_gain_pct or 0.0) >= 50.0
        assert any("Toplam DPS" in p for p in res_best.candidates[0].pros)

        res_cheap = finder.search_upgrades(
            sword,
            rows,
            UpgradeSearchOptions(max_budget=25.0, max_level=40, sort_mode="cheapest_upgrade"),
            league="Standard",
            rates=_rates(),
        )
        assert len(res_cheap.candidates) == 2
        assert res_cheap.candidates[0].listing.listing_id == "u_budget"
        assert res_cheap.candidates[0].listing.exalted_value == 7.0
    finally:
        econ.close()
        trade.close()


def test_equipped_gear_store_roundtrip_and_ring_slots(tmp_path: Path) -> None:
    store = EquippedGearStore(path=tmp_path / "equipped_gear.json")
    sword = parse_item_text(SAMPLE_LEVELING_SWORD)
    armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    ring1 = parse_item_text(
        "Item Class: Rings\nRarity: Rare\nStorm Loop\nSapphire Ring\n--------\nItem Level: 40\n+25% to Cold Resistance\n"
    )
    ring2 = parse_item_text(
        "Item Class: Rings\nRarity: Rare\nEmber Band\nRuby Ring\n--------\nItem Level: 42\n+30% to Fire Resistance\n"
    )

    assert store.save_item(sword) == "Silah (Ana El)"
    assert store.save_item(armour) == "Zırh"
    assert store.save_item(ring1) == "Yüzük 1"
    assert store.save_item(ring2) == "Yüzük 2"

    loaded = store.load_all()
    assert list(loaded.keys()) == ["Silah (Ana El)", "Zırh", "Yüzük 1", "Yüzük 2"]
    assert loaded["Silah (Ana El)"].display_title == "Eagle Skewer (Flourished Longsword)"

    store.remove_slot("Zırh")
    loaded2 = store.load_all()
    assert "Zırh" not in loaded2
    assert "Silah (Ana El)" in loaded2


def test_grants_skill_parry_and_fractured_prefix_header(tmp_path: Path) -> None:
    adv_sword_text = """Item Class: Two Hand Swords
Rarity: Rare
Eagle Skewer
Flourished Longsword
--------
Physical Damage: 85-113 (augmented)
Elemental Damage: 15-26 (fire)
Critical Hit Chance: 5.00%
Attacks per Second: 1.42 (augmented)
--------
Requires:
Level: 33
Str: 39
Dex: 29
--------
Sockets: S S
--------
Item Level: 35
--------
16% increased Physical Damage (rune)
Leeches 5% of Physical Damage as Life (rune)
--------
Grants Skill: Parry
--------
{ Fractured Prefix Modifier "Journeyman's" (Tier: 7) — Damage, Physical, Attack }
22(18-24)% increased Physical Damage
+28(20-35) to Accuracy Rating
{ Prefix Modifier "Smouldering" (Tier: 4) — Damage, Elemental, Fire, Attack }
Adds 15(12-18) to 26(22-30) Fire Damage
{ Suffix Modifier "of Quickness" (Tier: 2) — Attack, Speed }
18(16-19)% increased Attack Speed
"""
    item = parse_item_text(adv_sword_text)
    mod_texts = [m.clean_text for m in item.mods]
    assert not any("{" in t or "Modifier" in t for t in mod_texts)

    frac_phys = next(m for m in item.mods if m.clean_text == "22% increased Physical Damage")
    assert frac_phys.origin == ModOrigin.FRACTURED
    assert frac_phys.tier == 7

    parry_mod = next(m for m in item.mods if m.clean_text == "Grants Skill: Parry")
    assert parry_mod is not None

    cfg = AppConfig()
    matcher = StatMatcher(cache_dir=tmp_path)
    econ = EconomyClient(cache_dir=tmp_path)
    trade = Trade2Client()
    finder = UpgradeFinder(cfg, econ, matcher, trade)
    try:
        rows = finder.build_upgrade_filter_rows(item, min_gain_pct=10.0)
        assert rows[0].filter_kind == "dps"
        assert rows[1].origin_tag == "SKILL"
        assert rows[1].label == "Grants Skill: Parry"
        assert rows[1].filter_kind == "intrinsic_skill"
        assert rows[1].stat_id is None
        assert rows[1].enabled is True
        assert "Parry" in rows[1].note

        query = finder.build_upgrade_query(item, rows, UpgradeSearchOptions(max_budget=50.0, max_level=45))
        assert query["query"]["type"] == "Flourished Longsword"
        assert "intrinsic_skill" not in query["query"]["filters"].get("equipment_filters", {}).get("filters", {})
        stat_filters = (query["query"].get("stats") or [{}])[0].get("filters", [])
        assert {"id": "skill.parry"} not in stat_filters

        # Seviyeli Grants Skill: Level 12 Parry hâlâ skill.parry ID'si ile eşleşmeli
        leveled_parry = parse_item_text(adv_sword_text.replace("Grants Skill: Parry", "Grants Skill: Level 12 Parry"))
        leveled_rows = finder.build_upgrade_filter_rows(leveled_parry, min_gain_pct=10.0)
        assert leveled_rows[1].origin_tag == "SKILL"
        assert leveled_rows[1].stat_id == "skill.parry"
        assert leveled_rows[1].enabled is True
        assert leveled_rows[1].min_val == 12.0
        leveled_query = finder.build_upgrade_query(leveled_parry, leveled_rows, UpgradeSearchOptions(max_budget=50.0, max_level=45))
        assert {"id": "skill.parry", "value": {"min": 12.0}} in leveled_query["query"]["stats"][0]["filters"]
    finally:
        econ.close()
        trade.close()


def test_upgrade_search_2h_parry_searches_both_longsword_bases_above_lv79(tmp_path: Path) -> None:
    searched_types: list[str | None] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "/api/trade/search/poe2/" in request.url.path:
            body = json.loads(request.content.decode("utf-8"))
            q_type = body["query"].get("type")
            searched_types.append(q_type)
            if q_type == "Balanced Longsword":
                return httpx.Response(200, json={"id": "Q_BAL", "total": 1, "result": ["id_bal"]})
            return httpx.Response(200, json={"id": "Q_FLO", "total": 1, "result": ["id_flo"]})
        if request.method == "GET" and "/api/trade/fetch/id_bal" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "result": [{
                        "id": "id_bal",
                        "listing": {
                            "indexed": "2026-12-16T10:00:00Z",
                            "price": {"amount": 20, "currency": "exalted"},
                            "account": {"name": "BalSeller#111"},
                        },
                        "item": {
                            "name": "Apex Blade",
                            "typeLine": "Balanced Longsword",
                            "baseType": "Balanced Longsword",
                            "frameType": 2,
                            "ilvl": 82,
                            "properties": [
                                {"name": "Two Handed Sword"},
                                {"name": "Physical Damage", "values": [["210-290", 1]]},
                                {"name": "Attacks per Second", "values": [["1.40", 1]]},
                            ],
                            "requirements": [{"name": "Level", "values": [["79", 0]]}],
                            "grantedSkills": [{"name": "Parry", "values": []}],
                        },
                    }]
                },
            )
        if request.method == "GET" and "/api/trade/fetch/id_flo" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "result": [{
                        "id": "id_flo",
                        "listing": {
                            "indexed": "2026-12-16T10:05:00Z",
                            "price": {"amount": 8, "currency": "exalted"},
                            "account": {"name": "FloSeller#222"},
                        },
                        "item": {
                            "name": "Tempest Edge",
                            "typeLine": "Flourished Longsword",
                            "baseType": "Flourished Longsword",
                            "frameType": 2,
                            "ilvl": 70,
                            "properties": [
                                {"name": "Two Handed Sword"},
                                {"name": "Physical Damage", "values": [["150-210", 1]]},
                                {"name": "Attacks per Second", "values": [["1.38", 1]]},
                            ],
                            "requirements": [{"name": "Level", "values": [["55", 0]]}],
                            "grantedSkills": [{"name": "Parry", "values": []}],
                        },
                    }]
                },
            )
        return httpx.Response(404)

    cfg = AppConfig(account_name="Me#1")
    matcher = StatMatcher(cache_dir=tmp_path)
    econ = EconomyClient(cache_dir=tmp_path)
    trade = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(_handler)))
    finder = UpgradeFinder(cfg, econ, matcher, trade)
    try:
        sword = parse_item_text(SAMPLE_LEVELING_SWORD)
        rows = finder.build_upgrade_filter_rows(sword, min_gain_pct=10.0)

        res85 = finder.search_upgrades(
            sword,
            rows,
            UpgradeSearchOptions(max_budget=50.0, max_level=85, name_query=""),
            league="Standard",
            rates=_rates(),
        )
        assert res85.error is None
        assert searched_types == ["Balanced Longsword", "Flourished Longsword"]
        assert res85.total == 2
        assert [c.item.base_type for c in res85.candidates] == ["Balanced Longsword", "Flourished Longsword"]

        searched_types.clear()
        res65 = finder.search_upgrades(
            sword,
            rows,
            UpgradeSearchOptions(max_budget=50.0, max_level=65, name_query=""),
            league="Standard",
            rates=_rates(),
        )
        assert res65.error is None
        assert searched_types == ["Flourished Longsword"]
        assert [c.item.base_type for c in res65.candidates] == ["Flourished Longsword"]
    finally:
        econ.close()
        trade.close()


def test_upgrade_name_query_base_unique_and_partial_term(tmp_path: Path) -> None:
    cfg = AppConfig()
    matcher = StatMatcher(cache_dir=tmp_path)
    econ = EconomyClient(cache_dir=tmp_path)
    trade = Trade2Client()
    finder = UpgradeFinder(cfg, econ, matcher, trade)
    try:
        sword = parse_item_text(SAMPLE_LEVELING_SWORD)
        suggestions = matcher.suggest_base_names_for_item(sword)
        assert suggestions[:2] == ["Flourished Longsword", "Balanced Longsword"]

        rows = finder.build_upgrade_filter_rows(sword, min_gain_pct=10.0)

        q_exact = finder.build_upgrade_query(
            sword, rows, UpgradeSearchOptions(max_budget=25.0, name_query="Flourished Longsword")
        )
        assert q_exact["query"]["type"] == "Flourished Longsword"
        assert "term" not in q_exact["query"]
        assert "category" not in q_exact["query"]["filters"]["type_filters"]["filters"]

        q_case = finder.build_upgrade_query(
            sword, rows, UpgradeSearchOptions(max_budget=25.0, name_query="balanced longsword")
        )
        assert q_case["query"]["type"] == "Balanced Longsword"

        q_unique = finder.build_upgrade_query(
            sword, rows, UpgradeSearchOptions(max_budget=50.0, include_uniques=False, name_query="Agnar")
        )
        assert q_unique["query"]["name"] == "Agnar"
        assert "type" not in q_unique["query"]
        assert "rarity" not in q_unique["query"]["filters"]["type_filters"]["filters"]

        q_term = finder.build_upgrade_query(
            sword, rows, UpgradeSearchOptions(max_budget=25.0, same_base_only=True, name_query="Longsword")
        )
        assert q_term["query"]["term"] == "Longsword"
        assert "type" not in q_term["query"]
        assert q_term["query"]["filters"]["type_filters"]["filters"]["category"] == {"option": "weapon.twosword"}
    finally:
        econ.close()
        trade.close()


def test_grants_skill_with_level_and_api_granted_skills(tmp_path: Path) -> None:
    sceptre_text = """Item Class: Sceptres
Rarity: Rare
Lightweaver
Shrine Sceptre
--------
Spirit: 100
--------
Requires:
Level: 36
--------
Item Level: 39
--------
Grants Skill: Level 10 Purity of Fire
--------
+32 to maximum Mana
"""
    sceptre = parse_item_text(sceptre_text)
    matcher = StatMatcher(cache_dir=tmp_path)
    rows = matcher.build_filter_rows(sceptre)
    skill_row = next(r for r in rows if r.origin_tag == "SKILL")
    assert skill_row.stat_id == "skill.purity_of_fire"
    assert skill_row.enabled is True
    assert skill_row.min_val == 10.0

    q = matcher.build_trade_query(sceptre, rows)
    assert {"id": "skill.purity_of_fire", "value": {"min": 10.0}} in q["query"]["stats"][0]["filters"]

    api_item = {
        "name": "Warden's Edge",
        "typeLine": "Flourished Longsword",
        "baseType": "Flourished Longsword",
        "frameType": 2,
        "ilvl": 40,
        "properties": [{"name": "Two Handed Sword"}],
        "grantedSkills": [{"name": "Parry", "values": []}],
        "explicitMods": ["90% increased Physical Damage"],
    }
    parsed = parse_trade_api_item(api_item)
    assert any(m.clean_text == "Grants Skill: Parry" for m in parsed.mods)


def test_custom_affix_weapon_search_query_and_ranking(tmp_path: Path) -> None:
    from poe2_exalt_overlay.models import TradeFilterRow

    captured_payloads: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "/api/trade/search/poe2/" in request.url.path:
            captured_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"id": "Q_CUSTOM", "total": 2, "result": ["c_low", "c_high"]})
        if request.method == "GET" and "/api/trade/fetch/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "result": [
                        {
                            "id": "c_low",
                            "listing": {
                                "price": {"amount": 2, "currency": "exalted"},
                                "account": {"name": "SellerLow"},
                                "indexed": "2026-12-17T10:00:00Z",
                            },
                            "item": {
                                "name": "Blood Cleaver",
                                "typeLine": "Broad Greatsword",
                                "baseType": "Broad Greatsword",
                                "frameType": 2,
                                "ilvl": 44,
                                "properties": [
                                    {"name": "Two Handed Sword"},
                                    {"name": "Physical Damage", "values": [["70-100", 1]]},
                                    {"name": "Attacks per Second", "values": [["1.45", 1]]},
                                ],
                                "requirements": [{"name": "Level", "values": [["41", 0]]}],
                                "explicitMods": [
                                    "80% increased Physical Damage",
                                    "14% increased Attack Speed",
                                ],
                            },
                        },
                        {
                            "id": "c_high",
                            "listing": {
                                "price": {"amount": 4, "currency": "exalted"},
                                "account": {"name": "SellerHigh"},
                                "indexed": "2026-12-17T10:05:00Z",
                            },
                            "item": {
                                "name": "Storm Reaver",
                                "typeLine": "Flourished Longsword",
                                "baseType": "Flourished Longsword",
                                "frameType": 2,
                                "ilvl": 45,
                                "properties": [
                                    {"name": "Two Handed Sword"},
                                    {"name": "Physical Damage", "values": [["90-130", 1]]},
                                    {"name": "Attacks per Second", "values": [["1.48", 1]]},
                                ],
                                "requirements": [{"name": "Level", "values": [["44", 0]]}],
                                "explicitMods": [
                                    "110% increased Physical Damage",
                                    "18% increased Attack Speed",
                                ],
                            },
                        },
                    ]
                },
            )
        return httpx.Response(404)

    matcher = StatMatcher(cache_dir=tmp_path)
    entries = matcher.catalog_entries_for_class("Two Hand Swords")
    aps_entry = next(e for e in entries if e["ref"] == "#% increased Attack Speed")
    assert aps_entry["stat_id"] == "explicit.stat_210067635"

    filter_rows = [
        TradeFilterRow(
            label="[STAT] Physical DPS (pDPS)",
            enabled=True,
            filter_kind="pdps",
            origin_tag="STAT",
            min_val=100.0,
        ),
        TradeFilterRow(
            label=aps_entry["ref"],
            enabled=True,
            stat_id=aps_entry["stat_id"],
            origin_tag="LCL",
            min_val=12.0,
        ),
    ]
    opts = UpgradeSearchOptions(
        max_budget=5.0,
        budget_currency="exalted_eq",
        max_level=45,
        instant_only=True,
        sort_mode="pdps_desc",
        search_mode="custom",
        item_class_override="Two Hand Swords",
        rarity_filter="rare",
        match_all_mods=True,
    )

    cfg = AppConfig()
    econ = EconomyClient(cache_dir=tmp_path)
    http_client = httpx.Client(transport=httpx.MockTransport(_handler))
    trade = Trade2Client(http_client=http_client)
    finder = UpgradeFinder(cfg, econ, matcher, trade)
    try:
        res = finder.search_custom(
            "Two Hand Swords",
            filter_rows,
            opts,
            league="Conquerors of Wraeclast",
            rates=CurrencyRates(league="Conquerors of Wraeclast", exalted_per_divine=220.0, exalted_per_chaos=7.0),
        )
        assert len(captured_payloads) == 1
        q = captured_payloads[0]
        eq = q["query"]["filters"]["equipment_filters"]["filters"]
        assert eq["pdps"] == {"min": 100.0}
        req = q["query"]["filters"]["req_filters"]["filters"]
        assert req["lvl"] == {"max": 45}
        tf = q["query"]["filters"]["type_filters"]["filters"]
        assert tf["rarity"] == {"option": "rare"}
        assert tf["category"] == {"option": "weapon.twosword"}
        assert q["query"]["stats"][0]["type"] == "and"
        assert {"id": "explicit.stat_210067635", "value": {"min": 12.0}} in q["query"]["stats"][0]["filters"]
        assert q["sort"] == {"pdps": "desc"}

        assert len(res.candidates) == 2
        assert all(c.primary_gain_pct is None for c in res.candidates)
        assert res.candidates[0].item.name == "Storm Reaver"
        assert res.candidates[0].candidate_primary > res.candidates[1].candidate_primary
        assert any("Attack Speed" in p for p in res.candidates[0].pros)
    finally:
        econ.close()
        trade.close()


def test_stat_catalog_bilingual_search_and_scope_selection(tmp_path: Path) -> None:
    matcher = StatMatcher(cache_dir=tmp_path)
    sword_entries = matcher.catalog_entries_for_class("Two Hand Swords")
    glove_entries = matcher.catalog_entries_for_class("Gloves")

    sword_aps = next(e for e in sword_entries if e["ref"] == "#% increased Attack Speed")
    glove_aps = next(e for e in glove_entries if e["ref"] == "#% increased Attack Speed")

    assert sword_aps["stat_id"] == "explicit.stat_210067635"
    assert glove_aps["stat_id"] == "explicit.stat_681332047"
    assert "saldırı hızı" in sword_aps["search_text"]
    assert "saldırı hızı" in glove_aps["search_text"]

    sword_bases = matcher.suggest_base_names_for_class("Two Hand Swords")
    assert "Flourished Longsword" in sword_bases
    assert "Balanced Longsword" in sword_bases

    life_flask_bases = matcher.suggest_base_names_for_class("Life Flasks")
    assert life_flask_bases
    assert all("mana" not in b.lower() for b in life_flask_bases)


def test_paperdoll_new_slots_flask_charm_and_set2(tmp_path: Path) -> None:
    from poe2_exalt_overlay.upgrade_finder import is_slot_compatible

    store = EquippedGearStore(path=tmp_path / "gear.json")
    life_flask = parse_item_text(
        "Item Class: Life Flasks\nRarity: Magic\nSapping Giant Life Flask\nGiant Life Flask\n--------\n"
        "Recovers 120 Life over 3 Seconds\n"
    )
    mana_flask = parse_item_text(
        "Item Class: Mana Flasks\nRarity: Magic\nGiant Mana Flask\n--------\n"
        "Recovers 85 Mana over 3 Seconds\n"
    )
    charm_1 = parse_item_text(
        "Item Class: Charms\nRarity: Magic\nThawing Charm of Dousing\nThawing Charm\n"
    )
    charm_2 = parse_item_text(
        "Item Class: Charms\nRarity: Magic\nGrounding Charm\n"
    )
    sword = parse_item_text(SAMPLE_LEVELING_SWORD)

    assert store.save_item(life_flask) == "Can Şişesi"
    assert store.save_item(mana_flask) == "Mana Şişesi"
    assert store.save_item(charm_1) == "Tılsım 1"
    assert store.save_item(charm_2) == "Tılsım 2"
    assert store.save_item(sword, slot="Silah II (Ana El)") == "Silah II (Ana El)"

    assert is_slot_compatible(sword, "Kask") is False
    assert store.save_item(sword, slot="Kask") == "Silah (Ana El)"

    loaded = store.load_all()
    for expected in ("Can Şişesi", "Mana Şişesi", "Tılsım 1", "Tılsım 2", "Silah II (Ana El)", "Silah (Ana El)"):
        assert expected in loaded


def test_upgrade_finder_sort_fallbacks_newest_caster_penalties_and_offhand(tmp_path: Path) -> None:
    from poe2_exalt_overlay.models import ItemMod, ParsedItem, TradeListing, WeaponStats
    from poe2_exalt_overlay.upgrade_finder import is_slot_compatible

    cfg = AppConfig()
    matcher = StatMatcher(cache_dir=tmp_path)
    econ = EconomyClient(cache_dir=tmp_path)

    def handler(req: httpx.Request) -> httpx.Response:
        if "/search/poe2/" in str(req.url):
            return httpx.Response(200, json={"id": "UQ1", "total": 2, "result": ["new", "old"]})
        return httpx.Response(
            200,
            json={
                "result": [
                    {
                        "id": "new",
                        "listing": {
                            "price": {"amount": 40, "currency": "exalted"},
                            "account": {"name": "SellerA"},
                            "indexed": "2026-12-19T12:00:00Z",
                        },
                        "item": {"frameType": 2, "name": "New Chest", "typeLine": "Plate", "baseType": "Plate"},
                    },
                    {
                        "id": "old",
                        "listing": {
                            "price": {"amount": 5, "currency": "exalted"},
                            "account": {"name": "SellerB"},
                            "indexed": "2026-12-18T12:00:00Z",
                        },
                        "item": {"frameType": 2, "name": "Old Chest", "typeLine": "Plate", "baseType": "Plate"},
                    },
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    trade = Trade2Client(http_client=client)
    finder = UpgradeFinder(cfg, econ, matcher, trade)
    try:
        # 1. Non-weapon classes fall back DPS sorts to price asc
        for cls in ("Body Armours", "Rings", "Jewels", "Life Flasks"):
            q = finder.build_custom_query(cls, [], UpgradeSearchOptions(sort_mode="pdps_desc", rarity_filter="nonunique"))
            assert q["sort"] == {"price": "asc"}

        # 2. build_upgrade_query respects dps_desc/pdps_desc/newest on weapons
        sword = parse_item_text(SAMPLE_LEVELING_SWORD)
        assert finder.build_upgrade_query(sword, [], UpgradeSearchOptions(sort_mode="dps_desc"))["sort"] == {"dps": "desc"}
        assert finder.build_upgrade_query(sword, [], UpgradeSearchOptions(sort_mode="pdps_desc"))["sort"] == {"pdps": "desc"}
        assert finder.build_upgrade_query(sword, [], UpgradeSearchOptions(sort_mode="newest"))["sort"] == {"indexed": "desc"}

        # 3. search_custom with sort_mode="newest" keeps indexed desc order (not clobbered by price asc)
        res = finder.search_custom(
            "Body Armours",
            [],
            UpgradeSearchOptions(sort_mode="newest", rarity_filter="nonunique"),
            league="Standard",
            rates=CurrencyRates(league="Standard", exalted_per_divine=100.0),
        )
        assert [c.listing.listing_id for c in res.candidates] == ["new", "old"]

        # 4. compare_candidate excludes caster weapons from is_atk & penalizes lost key stats
        cur_wand = ParsedItem(
            raw_text="",
            item_class="Wands",
            rarity="Rare",
            weapon=WeaponStats(total_dps=50.0, phys_dps=50.0),
            rune_sockets=2,
            req_level=40,
            req_int=60,
            mods=[
                ItemMod(raw_text="+2 to Level of all Spell Skills", clean_text="+2 to Level of all Spell Skills", values=[2.0]),
                ItemMod(raw_text="40% increased Spell Damage", clean_text="40% increased Spell Damage", values=[40.0]),
                ItemMod(raw_text="15% increased Cast Speed", clean_text="15% increased Cast Speed", values=[15.0]),
                ItemMod(raw_text="+20% to Chaos Resistance", clean_text="+20% to Chaos Resistance", values=[20.0]),
            ],
        )
        cand_wand = ParsedItem(
            raw_text="",
            item_class="Wands",
            rarity="Rare",
            weapon=WeaponStats(total_dps=80.0, phys_dps=80.0),
            rune_sockets=1,
            req_level=55,
            req_int=90,
            mods=[],
        )
        lst = TradeListing(
            listing_id="w1",
            seller="S",
            indexed="",
            age_text="",
            original_amount=10,
            original_currency="exalted",
            exalted_value=10,
            divine_value=0.1,
            parsed_item=cand_wand,
        )
        comp = finder.compare_candidate(cur_wand, lst)
        assert comp.primary_label != "DPS"
        assert comp.score < 0
        delta_labels = {d.label for d in comp.deltas}
        assert {"Chaos Res", "Sockets", "Req Lv", "Req Int"}.issubset(delta_labels)

        # 5. Offhand rejects 2H Talismans, Traps, All Weapons, Two Hand Melee
        for bad_cls in ("Talismans", "Traps", "All Weapons", "Two Hand Melee"):
            assert is_slot_compatible(ParsedItem(raw_text="", item_class=bad_cls), "İkinci El") is False
            assert is_slot_compatible(ParsedItem(raw_text="", item_class=bad_cls), "İkinci El II") is False
        assert is_slot_compatible(ParsedItem(raw_text="", item_class="Shields"), "İkinci El") is True

        # 6. Atomic save leaves no .tmp files
        store = EquippedGearStore(path=tmp_path / "equipped.json")
        store.save_item(sword)
        assert (tmp_path / "equipped.json").exists()
        assert not list(tmp_path.glob("*.tmp"))
    finally:
        trade.close()
        client.close()
        econ.close()


def test_reduced_attribute_requirements_catalog_and_query() -> None:
    from poe2_exalt_overlay.models import ParsedItem, TradeFilterRow

    matcher = StatMatcher()
    entries = matcher.catalog_entries_for_class("Body Armours")

    for query in ("attribute requ", "reduced attribute", "gereksinim", "属性需求"):
        toks = query.lower().split()
        hits = [e for e in entries if all(tok in e.get("search_text", "") for tok in toks)]
        assert any(h["display"] == "[LCL] #% reduced Attribute Requirements" and h["invert"] is True for h in hits), query

    # "attribute requ" ranks the intuitive reduced option #1 ahead of increased
    first = next(e for e in entries if all(tok in e["search_text"] for tok in ("attribute", "requ")))
    assert first["display"] == "[LCL] #% reduced Attribute Requirements"
    assert first["invert"] is True
    assert first["stat_id"] == "explicit.stat_3639275092"

    # Entering Min=35 sends {"max": -35.0} to Trade2
    row = TradeFilterRow(
        label=first["ref"],
        stat_id=first["stat_id"],
        min_val=35.0,
        enabled=True,
        origin_tag=first["tag"],
        invert=first["invert"],
    )
    payload = matcher.build_trade_query(
        item=ParsedItem(raw_text="", item_class="Body Armours", rarity="Rare"),
        filter_rows=[row],
        use_base_type=False,
        match_all=True,
        instant_only=True,
    )
    assert payload["query"]["stats"] == [
        {"type": "and", "filters": [{"id": "explicit.stat_3639275092", "value": {"max": -35.0}}]}
    ]


def test_poe2_10_uniques_resolve_and_bypass_nonunique_filter(tmp_path: Path) -> None:
    cfg = AppConfig()
    matcher = StatMatcher(cache_dir=tmp_path)
    econ = EconomyClient(cache_dir=tmp_path)
    trade = Trade2Client()
    finder = UpgradeFinder(cfg, econ, matcher, trade)
    try:
        expected_uniques = [
            "Belmund's Bane",
            "Cradle of Blood",
            "Echo of Kalandra",
            "Eshtera's Path",
            "Horns of Brynden",
            "Molten Tenet",
            "Pledge of Absolution",
            "Reverie",
            "Sable Edge",
            "Safrin's Resolve",
            "The Biting Gale",
            "Vow of Naoma",
            "Zaida's Longevity",
        ]
        for u_name in expected_uniques:
            kind, canonical = matcher.resolve_item_name_query(u_name.lower())
            assert kind == "unique", f"{u_name} did not resolve as unique"
            assert canonical == u_name

        # Class suggestions include new PoE 2 1.0 two-hand sword uniques
        th_uniques = matcher.suggest_unique_names_for_class("Two Hand Swords")
        assert "Sable Edge" in th_uniques
        assert "Echo of Kalandra" in th_uniques

        # Even if rarity_filter is 'nonunique', searching Sable Edge strips rarity & category
        q = finder.build_custom_query(
            "Two Hand Swords",
            [],
            UpgradeSearchOptions(max_budget=5.0, budget_currency="divine", name_query="Sable Edge", rarity_filter="nonunique"),
        )
        assert q["query"]["name"] == "Sable Edge"
        assert "term" not in q["query"]
        assert "rarity" not in q["query"]["filters"]["type_filters"]["filters"]
        assert "category" not in q["query"]["filters"]["type_filters"]["filters"]
        assert q["query"]["filters"]["trade_filters"]["filters"]["price"] == {"max": 5.0, "option": "divine"}
    finally:
        econ.close()
        trade.close()


def test_second_weapon_and_offhand_route_to_set_two_without_overwriting(tmp_path: Path) -> None:
    from poe2_exalt_overlay.upgrade_finder import is_slot_compatible

    store = EquippedGearStore(path=tmp_path / "gear.json")
    sword_one = parse_item_text(SAMPLE_LEVELING_SWORD)
    sword_two = parse_item_text("Item Class: Two Hand Swords\nRarity: Unique\nSable Edge\nCovetous Blade\n")
    sword_three = parse_item_text("Item Class: Wands\nRarity: Rare\nGrim Spire\nBone Wand\n")

    # First weapon goes to Silah (Ana El)
    assert store.save_item(sword_one) == "Silah (Ana El)"
    # Second distinct weapon routes automatically to Silah II (Ana El) without overwriting Set I
    assert store.save_item(sword_two) == "Silah II (Ana El)"
    loaded = store.load_all()
    assert loaded["Silah (Ana El)"].display_title == sword_one.display_title
    assert loaded["Silah II (Ana El)"].display_title == sword_two.display_title

    # Re-pasting the same item updates its own slot cleanly
    assert store.save_item(sword_one) == "Silah (Ana El)"
    assert store.save_item(sword_two) == "Silah II (Ana El)"

    # Explicit preferred_weapon_set=2 places a new weapon directly into Set II
    store_set2 = EquippedGearStore(path=tmp_path / "gear_set2.json")
    assert store_set2.save_item(sword_three, preferred_weapon_set=2) == "Silah II (Ana El)"
    assert store_set2.save_item(sword_one, preferred_weapon_set=2) == "Silah (Ana El)"
    loaded2 = store_set2.load_all()
    assert loaded2["Silah II (Ana El)"].display_title == sword_three.display_title
    assert loaded2["Silah (Ana El)"].display_title == sword_one.display_title

    # Explicit slot override still replaces Set I intentionally
    assert store.save_item(sword_three, slot="Silah (Ana El)") == "Silah (Ana El)"
    assert store.load_all()["Silah (Ana El)"].display_title == sword_three.display_title

    # Second distinct offhand routes to İkinci El II
    shield1 = parse_item_text("Item Class: Shields\nRarity: Rare\nIron Aegis\nTower Shield\n")
    shield2 = parse_item_text("Item Class: Foci\nRarity: Rare\nSoul Orb\nCrystal Focus\n")
    shield3 = parse_item_text("Item Class: Bucklers\nRarity: Rare\nWind Guard\nWooden Buckler\n")
    assert store.save_item(shield1) == "İkinci El"
    assert store.save_item(shield2) == "İkinci El II"
    # Third distinct offhand routes to İkinci El III
    assert store.save_item(shield3) == "İkinci El III"

    # Third distinct weapon routes to Silah III (Ana El) when Set I and II are occupied
    sword_four = parse_item_text("Item Class: Bows\nRarity: Rare\nStorm String\nDualstring Bow\n")
    assert store.save_item(sword_four) == "Silah III (Ana El)"
    assert store.save_item(sword_four) == "Silah III (Ana El)"

    # preferred_weapon_set=3 places a new weapon/offhand directly into Set III
    store_set3 = EquippedGearStore(path=tmp_path / "gear_set3.json")
    assert store_set3.save_item(sword_four, preferred_weapon_set=3) == "Silah III (Ana El)"
    assert store_set3.save_item(shield3, preferred_weapon_set=3) == "İkinci El III"
    loaded3 = store_set3.load_all()
    assert loaded3["Silah III (Ana El)"].display_title == sword_four.display_title
    assert loaded3["İkinci El III"].display_title == shield3.display_title
    assert is_slot_compatible(sword_four, "Silah III (Ana El)") is True
    assert is_slot_compatible(shield3, "İkinci El III") is True


def test_norm_gear_char_key_prefixes_and_turkish_folding() -> None:
    from poe2_exalt_overlay.upgrade_finder import _norm_gear_char_key

    assert _norm_gear_char_key("ninja:conquerorsofwraeclast:KIZILYARA") == "kizilyara"
    assert _norm_gear_char_key("client:KizilYara") == "kizilyara"
    assert _norm_gear_char_key("KızılYara") == "kizilyara"
    assert _norm_gear_char_key("local:/home/user/builds/KızılYara.json") == "kizilyara"
    assert _norm_gear_char_key(r"local:C:\Users\Exile\KIZILYARA.xml") == "kizilyara"
    assert _norm_gear_char_key("İSTANBUL") == "istanbul"
    assert _norm_gear_char_key("I\u0307stanbul") == "istanbul"
    assert _norm_gear_char_key("  ") == ""
    assert _norm_gear_char_key("") == ""
    assert _norm_gear_char_key("client:") == ""
    assert _norm_gear_char_key("local:") == ""


def test_equipped_gear_store_per_character_isolation_and_replace_all(tmp_path: Path) -> None:
    path = tmp_path / "equipped_gear.json"
    store = EquippedGearStore(path=path)

    sword = parse_item_text(SAMPLE_LEVELING_SWORD)
    armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    spear = parse_item_text(
        "Item Class: Spears\nRarity: Rare\nCrimson Point\nHunting Spear\n--------\n"
        "Physical Damage: 30-55\nAttacks per Second: 1.55\n--------\n"
        "Requires:\nLevel: 22\n--------\nItem Level: 24\n+18 to maximum Life\n"
    )
    alt_spear = parse_item_text(
        "Item Class: Spears\nRarity: Rare\nViper Pike\nBarbed Spear\n--------\n"
        "Physical Damage: 35-62\nAttacks per Second: 1.60\n--------\n"
        "Requires:\nLevel: 24\n--------\nItem Level: 26\n+22 to maximum Life\n"
    )

    # Save items under ElektrikSoku
    assert store.set_active_character("ElektrikSoku") == "elektriksoku"
    assert store.active_character() == "elektriksoku"
    assert store.save_item(sword) == "Silah (Ana El)"
    assert store.save_item(armour) == "Zırh"
    assert len(store.load_all()) == 2

    # Switch to KizilYara -> empty gear, ElektrikSoku untouched
    assert store.set_active_character("KizilYara") == "kizilyara"
    assert store.load_all() == {}
    assert store.character_item_counts() == {"elektriksoku": 2, "kizilyara": 0}

    # Save spear under KizilYara -> isolated from ElektrikSoku
    assert store.save_item(spear) == "Silah (Ana El)"
    kz_loaded = store.load_all()
    assert list(kz_loaded.keys()) == ["Silah (Ana El)"]
    assert kz_loaded["Silah (Ana El)"].display_title == spear.display_title

    # Peek ElektrikSoku without switching active character
    es_peek = store.load_all("ElektrikSoku")
    assert set(es_peek.keys()) == {"Silah (Ana El)", "Zırh"}
    assert es_peek["Silah (Ana El)"].display_title == sword.display_title
    assert store.active_character() == "kizilyara"

    # replace_all on KizilYara must never wipe ElektrikSoku's gear
    store.replace_all({"Silah (Ana El)": alt_spear})
    assert store.load_all()["Silah (Ana El)"].display_title == alt_spear.display_title
    assert len(store.load_all("ElektrikSoku")) == 2

    # Even replace_all({}) on KizilYara keeps ElektrikSoku intact
    store.replace_all({})
    assert store.load_all() == {}
    assert store.character_item_counts() == {"elektriksoku": 2, "kizilyara": 0}

    # Re-save spear and test remove_slot isolation
    store.save_item(spear)
    store.remove_slot("Silah (Ana El)")
    assert store.load_all() == {}

    # Switching back to ElektrikSoku restores its exact items
    assert store.set_active_character("ElektrikSoku") == "elektriksoku"
    es_restored = store.load_all()
    assert list(es_restored.keys()) == ["Silah (Ana El)", "Zırh"]
    assert es_restored["Silah (Ana El)"].display_title == sword.display_title
    assert es_restored["Zırh"].display_title == armour.display_title

    # Prefix & Turkish variants all hit the same bucket "kizilyara"
    assert store.set_active_character("client:KizilYara") == "kizilyara"
    store.save_item(spear)
    assert store.load_all("ninja:conquerorsofwraeclast:KIZILYARA")["Silah (Ana El)"].display_title == spear.display_title
    assert store.load_all("KızılYara")["Silah (Ana El)"].display_title == spear.display_title
    assert store.set_active_character("KızılYara") == "kizilyara"
    assert store.load_all()["Silah (Ana El)"].display_title == spear.display_title

    # Reopening fresh store reads active_character from v2 file cleanly
    reopened = EquippedGearStore(path=path)
    assert reopened.is_legacy_unmigrated() is False
    assert reopened.legacy_max_req_level() == 0
    assert reopened.load_all()["Silah (Ana El)"].display_title == spear.display_title
    assert len(reopened.load_all("ElektrikSoku")) == 2


def test_equipped_gear_store_smart_legacy_v1_migration(tmp_path: Path) -> None:
    path = tmp_path / "equipped_gear.json"

    lv81_wand = parse_item_text(
        "Item Class: Wands\nRarity: Rare\nStorm Sceptre\nSiphoning Wand\n--------\n"
        "Requires:\nLevel: 81\nInt: 150\n--------\nItem Level: 82\n"
        "+4 to Level of all Lightning Spell Skills\n"
    )
    lv75_armour = parse_item_text(
        "Item Class: Body Armours\nRarity: Rare\nAegis Coat\nExpert Hexer's Robe\n--------\n"
        "Energy Shield: 520\n--------\nRequires:\nLevel: 75\nInt: 130\n--------\n"
        "Item Level: 79\n+95 to maximum Life\n"
    )
    no_req_charm = parse_item_text(
        "Item Class: Charms\nRarity: Magic\nThawing Charm\n"
    )

    # Create legacy v1 flat file using legacy API (no set_active_character)
    legacy_store = EquippedGearStore(path=path)
    legacy_store.save_item(lv81_wand)
    legacy_store.save_item(lv75_armour)
    legacy_store.save_item(no_req_charm)

    raw_on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert "_schema" not in raw_on_disk
    assert set(raw_on_disk.keys()) == {"Silah (Ana El)", "Zırh", "Tılsım 1"}

    # Detect unmigrated v1 and max required level
    store = EquippedGearStore(path=path)
    assert store.is_legacy_unmigrated() is True
    assert store.legacy_max_req_level() == 81
    assert store.character_item_counts() == {"_default": 3}
    assert len(store.load_all()) == 3

    # Migrate legacy gear to ElektrikSoku while switching active character to KizilYara
    assert store.set_active_character("KizilYara", legacy_owner="ElektrikSoku") == "kizilyara"
    assert store.active_character() == "kizilyara"
    assert store.is_legacy_unmigrated() is False
    assert store.legacy_max_req_level() == 0
    assert store.load_all() == {}
    assert store.character_item_counts() == {"elektriksoku": 3, "kizilyara": 0}
    assert not list(tmp_path.glob("*.tmp"))

    # Verify v2 file structure on disk
    migrated_doc = json.loads(path.read_text(encoding="utf-8"))
    assert migrated_doc["_schema"] == 2
    assert migrated_doc["active_character"] == "kizilyara"
    assert set(migrated_doc["characters"].keys()) == {"elektriksoku", "kizilyara"}
    assert migrated_doc["characters"]["kizilyara"] == {}
    assert len(migrated_doc["characters"]["elektriksoku"]) == 3

    # Switching to ElektrikSoku loads all migrated Lv 75-81 items
    assert store.set_active_character("ElektrikSoku") == "elektriksoku"
    es_items = store.load_all()
    assert set(es_items.keys()) == {"Silah (Ana El)", "Zırh", "Tılsım 1"}
    assert es_items["Silah (Ana El)"].req_level == 81
    assert es_items["Zırh"].req_level == 75

    # Default legacy migration without legacy_owner assigns legacy gear to the requested character
    path2 = tmp_path / "equipped_gear_default_owner.json"
    s2 = EquippedGearStore(path=path2)
    s2.save_item(lv81_wand)
    assert s2.is_legacy_unmigrated() is True
    assert s2.set_active_character("ElektrikSoku") == "elektriksoku"
    assert s2.is_legacy_unmigrated() is False
    assert list(s2.load_all().keys()) == ["Silah (Ana El)"]


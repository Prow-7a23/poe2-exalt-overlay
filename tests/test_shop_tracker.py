"""Merchant Shop / Dükkanım, Note fiyat ayrıştırma ve Trade2 API dönüşüm testleri."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.item_parser import parse_item_text, parse_trade_api_item
from poe2_exalt_overlay.models import CurrencyRates
from poe2_exalt_overlay.samples import SAMPLE_RARE_BOW
from poe2_exalt_overlay.shop_tracker import ShopTracker, evaluate_pricing_verdict
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.trade_client import Trade2Client


def _sample_rates() -> CurrencyRates:
    return CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=200.0,
        exalted_per_chaos=6.0,
        currency_to_exalted={
            "exalted": 1.0,
            "ex": 1.0,
            "divine": 200.0,
            "div": 200.0,
            "chaos": 6.0,
        },
    )


def test_parse_price_note_variants() -> None:
    bow_ex = SAMPLE_RARE_BOW + "\n--------\nNote: ~price 95 exalted\n"
    p1 = parse_item_text(bow_ex)
    assert p1.listed_price == 95.0
    assert p1.listed_currency == "exalted"
    assert p1.listed_note_type == "price"
    assert not any("price" in m.clean_text.lower() for m in p1.mods)

    bow_div = SAMPLE_RARE_BOW + "\n--------\nNote: ~b/o 1.5 divine\n"
    p2 = parse_item_text(bow_div)
    assert p2.listed_price == 1.5
    assert p2.listed_currency == "divine"
    assert p2.listed_note_type == "b/o"

    bow_frac = SAMPLE_RARE_BOW + "\n--------\nNote: ~price 10/4 ex\n"
    p3 = parse_item_text(bow_frac)
    assert p3.listed_price == pytest.approx(2.5)
    assert p3.listed_currency == "exalted"


def test_parse_trade_api_item_rare_weapon_and_ring(tmp_path: Path) -> None:
    matcher = StatMatcher(cache_dir=tmp_path)

    api_bow = {
        "frameType": 2,
        "name": "Storm Song",
        "baseType": "Gemini Bow",
        "ilvl": 82,
        "corrupted": False,
        "icon": "https://web.poecdn.com/gen/image/Weapons/TwoHandWeapons/Bows/Bow6.png",
        "properties": [
            {"name": "[Bow]", "values": []},
            {"name": "Quality", "values": [["+20%", 1]]},
            {"name": "Physical Damage", "values": [["90-170", 1]]},
            {"name": "Elemental Damage", "values": [["20-40", 4], ["15-75", 6]]},
            {"name": "Critical Hit Chance", "values": [["8.20%", 1]]},
            {"name": "Attacks per Second", "values": [["1.40", 1]]},
        ],
        "sockets": [{"group": 0, "type": "rune"}, {"group": 0, "type": "rune"}],
        "implicitMods": ["Bow Attacks fire an additional Arrow"],
        "explicitMods": [
            "145% increased Physical Damage",
            "+4 to Level of all [Projectile] Skills",
            "20% increased Attack Speed",
        ],
    }
    listing_bow = {
        "price": {"type": "~price", "amount": 120, "currency": "exalted"},
    }
    parsed_bow = parse_trade_api_item(api_bow, listing_bow)
    assert parsed_bow.rarity == "Rare"
    assert parsed_bow.item_class == "Bows"
    assert parsed_bow.quality == 20
    assert parsed_bow.rune_sockets == 2
    assert parsed_bow.listed_price == 120.0
    assert parsed_bow.listed_currency == "exalted"
    assert parsed_bow.weapon is not None
    assert parsed_bow.weapon.phys_dps == pytest.approx(182.0)
    assert parsed_bow.weapon.ele_dps == pytest.approx(105.0)
    assert parsed_bow.weapon.total_dps_q20 == pytest.approx(287.0)

    rows = matcher.build_filter_rows(parsed_bow)
    payload = matcher.build_trade_query(parsed_bow, rows)
    assert payload["query"]["filters"]["type_filters"]["filters"]["category"]["option"] == "weapon.bow"

    # Ring: sınıf property'si olmasa bile icon/baseType üzerinden yakalanmalı
    api_ring = {
        "frameType": 2,
        "name": "Blight Loop",
        "baseType": "Sapphire Ring",
        "ilvl": 79,
        "icon": "https://web.poecdn.com/gen/image/Jewellery/Rings/SapphireRing.png",
        "implicitMods": ["+28% to Cold Resistance"],
        "explicitMods": [
            "+85 to maximum Life",
            "+42% to Fire Resistance",
            "+39% to Lightning Resistance",
        ],
    }
    parsed_ring = parse_trade_api_item(api_ring)
    assert parsed_ring.item_class == "Rings"
    assert parsed_ring.pseudo_totals["total_life"] == pytest.approx(85.0)
    assert parsed_ring.pseudo_totals["total_ele_res"] == pytest.approx(109.0)


def test_fetch_account_listings_and_self_exclusion() -> None:
    seen_queries: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/search/poe2/" in url:
            body = httpx.Request("POST", url, content=request.content).read()
            import json
            payload = json.loads(body.decode("utf-8"))
            seen_queries.append(payload)
            # Dükkan sorgusu mu yoksa rakip arama sorgusu mu?
            if payload.get("query", {}).get("filters", {}).get("trade_filters"):
                return httpx.Response(200, json={"id": "SHOPQ1", "total": 2, "result": ["s1", "s2"]})
            return httpx.Response(200, json={"id": "COMPQ1", "total": 2, "result": ["c_self", "c_other"]})
        if "/fetch/" in url:
            if "SHOPQ1" in url:
                return httpx.Response(
                    200,
                    json={
                        "result": [
                            {
                                "id": "s1",
                                "listing": {
                                    "indexed": "2026-12-15T18:00:00Z",
                                    "account": {"name": "Akin#1234"},
                                    "stash": {"name": "thx", "x": 1, "y": 2},
                                    "price": {"type": "~price", "amount": 25, "currency": "exalted"},
                                    "fee": 1200,
                                },
                                "item": {"frameType": 2, "name": "Bramble Coat", "baseType": "Vaal Regalia", "ilvl": 80},
                            },
                            {
                                "id": "s2",
                                "listing": {
                                    "indexed": "2026-12-15T19:00:00Z",
                                    "account": {"name": "Akin#1234"},
                                    "stash": {"name": "6", "x": 0, "y": 0},
                                    "price": {"type": "~price", "amount": 1, "currency": "divine"},
                                    "fee": 4000,
                                },
                                "item": {"frameType": 2, "name": "Gale Bow", "baseType": "Gemini Bow", "ilvl": 82},
                            },
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "result": [
                        {
                            "id": "c_self",
                            "listing": {
                                "indexed": "2026-12-15T19:00:00Z",
                                "account": {"name": "Akin#1234"},
                                "price": {"amount": 20, "currency": "exalted"},
                                "fee": 1000,
                            },
                            "item": {"name": "SelfBow", "typeLine": "Gemini Bow", "ilvl": 82},
                        },
                        {
                            "id": "c_other",
                            "listing": {
                                "indexed": "2026-12-15T19:10:00Z",
                                "account": {"name": "OtherSeller#999"},
                                "price": {"amount": 80, "currency": "exalted"},
                                "fee": 2000,
                            },
                            "item": {"name": "OtherBow", "typeLine": "Gemini Bow", "ilvl": 82},
                        },
                    ]
                },
            )
        return httpx.Response(404)

    rates = _sample_rates()
    client = httpx.Client(transport=httpx.MockTransport(handler))
    trade = Trade2Client(http_client=client)

    shop_raw = trade.fetch_account_listings("Conquerors of Wraeclast", "Akin#1234", rates)
    assert shop_raw["error"] is None
    assert shop_raw["total"] == 2
    assert len(shop_raw["entries"]) == 2
    assert shop_raw["entries"][0]["listing"]["stash"]["name"] == "thx"
    assert shop_raw["entries"][1]["listing"]["stash"]["name"] == "6"

    # Kendi hesabını hariç tutarak rakip araması
    comp_res = trade.search_and_fetch(
        "Conquerors of Wraeclast",
        {"query": {}, "sort": {"price": "asc"}},
        rates,
        exclude_account="Akin#1234",
    )
    assert len(comp_res.listings) == 1
    assert comp_res.listings[0].seller == "OtherSeller#999"
    assert comp_res.median_exalted == pytest.approx(80.0)


def test_evaluate_pricing_verdict_thresholds() -> None:
    assert evaluate_pricing_verdict(50, 100)[0] == "very_low"
    assert evaluate_pricing_verdict(80, 100)[0] == "low"
    assert evaluate_pricing_verdict(95, 100)[0] == "fair"
    assert evaluate_pricing_verdict(110, 100)[0] == "fair"
    assert evaluate_pricing_verdict(125, 100)[0] == "high"
    assert evaluate_pricing_verdict(160, 100)[0] == "very_high"
    assert evaluate_pricing_verdict(50, None, age_hours=60.0)[0] == "stale"
    assert evaluate_pricing_verdict(50, None, age_hours=4.0)[0] == "pending"


def test_shop_tracker_scan_and_sold_snapshot_diff(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    t_5m = (now - timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
    t_55h = (now - timedelta(hours=55)).isoformat().replace("+00:00", "Z")

    scan_phase = {"step": 1}

    def ninja_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/leagues"):
            return httpx.Response(200, json=[{"id": "Conquerors of Wraeclast", "name": "Conquerors of Wraeclast"}])
        if "/exchange/current/overview" in url:
            if "type=Currency" in url:
                return httpx.Response(
                    200,
                    json={
                        "core": {
                            "items": [
                                {"id": "exalted", "name": "Exalted Orb"},
                                {"id": "divine", "name": "Divine Orb"},
                                {"id": "chaos", "name": "Chaos Orb"},
                            ],
                            "rates": {"divine": 0.005, "chaos": 0.16},
                            "primary": "exalted",
                        },
                        "lines": [],
                    },
                )
            return httpx.Response(200, json={"core": {"primary": "exalted", "rates": {}, "items": []}, "lines": []})
        if "/stash/current/item/overview" in url:
            if "type=UniqueArmours" in url:
                return httpx.Response(
                    200,
                    json={
                        "core": {"primary": "exalted", "rates": {}, "items": []},
                        "lines": [
                            {"name": "Goldrim", "baseType": "Felt Cap", "primaryValue": 40.0, "listingCount": 120},
                        ],
                    },
                )
            return httpx.Response(200, json={"core": {"primary": "exalted", "rates": {}, "items": []}, "lines": []})
        return httpx.Response(404)

    def trade_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/search/poe2/" in url:
            if scan_phase["step"] == 1:
                return httpx.Response(200, json={"id": "SH1", "total": 2, "result": ["u1", "r1"]})
            return httpx.Response(200, json={"id": "SH2", "total": 1, "result": ["r1"]})
        if "/fetch/" in url:
            item_u1 = {
                "id": "u1",
                "listing": {
                    "indexed": t_5m,
                    "account": {"name": "Akin#1234"},
                    "stash": {"name": "thx", "x": 0, "y": 0},
                    "price": {"type": "~price", "amount": 15, "currency": "exalted"},
                    "fee": 800,
                },
                "item": {
                    "frameType": 3,
                    "name": "Goldrim",
                    "baseType": "Felt Cap",
                    "ilvl": 65,
                    "icon": "https://web.poecdn.com/gen/image/Armours/Helmets/FeltCap.png",
                },
            }
            item_r1 = {
                "id": "r1",
                "listing": {
                    "indexed": t_55h,
                    "account": {"name": "Akin#1234"},
                    "stash": {"name": "6", "x": 2, "y": 4},
                    "price": {"type": "~price", "amount": 60, "currency": "exalted"},
                    "fee": 2500,
                },
                "item": {
                    "frameType": 2,
                    "name": "Doom Visor",
                    "baseType": "Vaal Regalia",
                    "ilvl": 81,
                    "icon": "https://web.poecdn.com/gen/image/Armours/BodyArmours/BodyStrInt.png",
                    "explicitMods": ["+105 to maximum Life", "+40% to Fire Resistance"],
                },
            }
            if scan_phase["step"] == 1:
                return httpx.Response(200, json={"result": [item_u1, item_r1]})
            return httpx.Response(200, json={"result": [item_r1]})
        return httpx.Response(404)

    cfg = AppConfig(account_name="Akin#1234")
    econ = EconomyClient(cache_dir=tmp_path / "cache", http_client=httpx.Client(transport=httpx.MockTransport(ninja_handler)))
    matcher = StatMatcher(cache_dir=tmp_path / "cache")
    trade = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(trade_handler)))
    tracker = ShopTracker(cfg, econ, matcher, trade, snapshot_path=tmp_path / "shop_snapshots.json")

    res1 = tracker.scan_shop("Akin#1234")
    assert res1.error is None
    assert res1.tabs == ["thx", "6"]
    assert len(res1.items) == 2

    # Goldrim 15 Ex vs 40 Ex poe.ninja => very_low
    goldrim = res1.items[0]
    assert goldrim.market_source == "poe.ninja"
    assert goldrim.market_exalted == pytest.approx(40.0)
    assert goldrim.verdict == "very_low"

    # Doom Visor henüz Trade2 ile kıyaslanmadı ama 55sa (>48sa) => stale
    visor = res1.items[1]
    assert visor.stale is True
    assert visor.verdict == "stale"

    # 2. taramada u1 dükkanından kalkmış => Satılmış olarak tespit edilmeli ve hız ipucu uyarısı vermeli!
    scan_phase["step"] = 2
    res2 = tracker.scan_shop("Akin#1234")
    assert len(res2.sold_events) == 1
    sold = res2.sold_events[0]
    assert sold.listing_id == "u1"
    assert "Goldrim" in sold.title
    assert "ucuza" in sold.speed_hint.lower()

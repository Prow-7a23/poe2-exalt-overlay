"""stat_matcher.py ve trade_client.py testleri."""

import json

import httpx
import pytest

from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.models import CurrencyRates, ItemMod, ModOrigin
from poe2_exalt_overlay.samples import SAMPLE_RARE_BODY_ARMOUR, SAMPLE_RARE_BOW
from poe2_exalt_overlay.stat_matcher import StatMatcher, build_trade_site_url
from poe2_exalt_overlay.trade_client import Trade2Client


def test_stat_matcher_bow_and_armour(tmp_path) -> None:
    matcher = StatMatcher(cache_dir=tmp_path)

    bow = parse_item_text(SAMPLE_RARE_BOW)
    rows = matcher.build_filter_rows(bow, min_roll_ratio=0.85)
    by_lbl = {r.label: r for r in rows}

    # Bow Attacks fire an additional Arrow (implicit)
    arrow = by_lbl["Bow Attacks fire an additional Arrow"]
    assert arrow.stat_id == "implicit.stat_3885405204"
    assert arrow.value == 1.0

    # +4 Projectile skills key mod olarak aktif olmali
    proj = by_lbl["+4 to Level of all Projectile Skills"]
    assert proj.stat_id == "explicit.stat_1202301673"
    assert proj.enabled is True
    assert proj.tier_tag == "S T1"

    # Fiziksel hasar DPS içinde olduğu için otomatik kapalı olmalı
    phys = by_lbl["142% increased Physical Damage"]
    assert phys.stat_id == "explicit.stat_1509134228"
    assert phys.note == "DPS içinde"
    assert phys.enabled is False

    # Attack speed silah üzerinde local ID almalı
    atk = by_lbl["19% increased Attack Speed"]
    assert atk.stat_id == "explicit.stat_210067635"

    payload = matcher.build_trade_query(bow, rows, use_base_type=False, match_all=False, instant_only=True)
    assert payload["query"]["status"]["option"] == "securable"
    assert payload["query"]["filters"]["type_filters"]["filters"]["category"]["option"] == "weapon.bow"
    assert "dps" in payload["query"]["filters"]["equipment_filters"]["filters"]
    url = build_trade_site_url("Conquerors of Wraeclast", payload)
    assert "pathofexile.com/trade2/search/poe2/" in url

    # Zırh: rune soketi kapalı, light radius low-value, pseudo toplam direnç açık
    armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    a_rows = matcher.build_filter_rows(armour, min_roll_ratio=0.85)
    rune_row = next(r for r in a_rows if r.origin_tag == "RUNE")
    assert rune_row.enabled is False
    light_row = next(r for r in a_rows if "Light Radius" in r.label)
    assert light_row.is_low_value is True
    assert light_row.enabled is False
    pseudo_res = next(r for r in a_rows if r.stat_id == "pseudo.pseudo_total_elemental_resistance")
    assert pseudo_res.enabled is True
    assert pseudo_res.value == 79.0


def test_stat_matcher_reduced_mod_inversion(tmp_path) -> None:
    matcher = StatMatcher(cache_dir=tmp_path)
    item = parse_item_text(SAMPLE_RARE_BOW)
    item.mods = [
        ItemMod(
            raw_text="20% reduced Physical Damage",
            clean_text="20% reduced Physical Damage",
            values=[20.0],
            origin=ModOrigin.EXPLICIT,
        )
    ]
    rows = matcher.build_filter_rows(item)
    assert rows[-1].invert is False or any(r.invert for r in rows)
    red_row = next(r for r in rows if "reduced Physical Damage" in r.label)
    assert red_row.invert is True
    red_row.enabled = True
    payload = matcher.build_trade_query(item, [red_row])
    assert payload["query"]["stats"][0]["filters"][0]["value"]["max"] == -17.0


def test_trade2_client_conversion_dedup_and_ratelimit() -> None:
    captured_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(dict(request.headers))
        url = str(request.url)
        if "/search/poe2/" in url:
            return httpx.Response(
                200,
                headers={
                    "X-Rate-Limit-Ip": "5:10:60",
                    "X-Rate-Limit-Ip-State": "1:10:0",
                },
                json={"id": "Q123", "total": 12, "result": ["id1", "id2", "id3", "id4"]},
            )
        if "/fetch/" in url:
            return httpx.Response(
                200,
                headers={
                    "X-Rate-Limit-Ip": "6:10:60",
                    "X-Rate-Limit-Ip-State": "1:10:0",
                },
                json={
                    "result": [
                        {
                            "id": "id1",
                            "listing": {
                                "indexed": "2026-12-15T20:00:00Z",
                                "account": {"name": "PriceFixer"},
                                "price": {"amount": 20, "currency": "exalted"},
                                "fee": 5000,
                            },
                            "item": {"name": "Bow A", "typeLine": "Gemini Bow", "ilvl": 82},
                        },
                        {
                            "id": "id2",
                            "listing": {
                                "indexed": "2026-12-15T20:01:00Z",
                                "account": {"name": "PriceFixer"},
                                "price": {"amount": 22, "currency": "exalted"},
                                "fee": 5000,
                            },
                            "item": {"name": "Bow B", "typeLine": "Gemini Bow", "ilvl": 82},
                        },
                        {
                            "id": "id3",
                            "listing": {
                                "indexed": "2026-12-15T20:02:00Z",
                                "account": {"name": "LegitSeller1"},
                                "price": {"amount": 1, "currency": "divine"},
                                "fee": 9000,
                            },
                            "item": {"name": "Bow C", "typeLine": "Gemini Bow", "ilvl": 83},
                        },
                        {
                            "id": "id4",
                            "listing": {
                                "indexed": "2026-12-15T20:03:00Z",
                                "account": {"name": "LegitSeller2"},
                                "price": {"amount": 10, "currency": "chaos"},
                            },
                            "item": {"name": "Bow D", "typeLine": "Gemini Bow", "ilvl": 81},
                        },
                    ]
                },
            )
        return httpx.Response(404)

    rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=190.0,
        exalted_per_chaos=6.0,
        currency_to_exalted={"exalted": 1.0, "divine": 190.0, "chaos": 6.0},
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    trade = Trade2Client(poesessid="", http_client=client)
    res = trade.search_and_fetch("Conquerors of Wraeclast", {"query": {}}, rates)

    # Boş POESESSID gönderilmemeli
    assert "cookie" not in captured_headers[0]
    assert res.error is None
    assert res.total == 12
    assert len(res.listings) == 4
    # Sıralama: 20 Ex, 22 Ex, 60 Ex (10 chaos), 190 Ex (1 div)
    assert [l.exalted_value for l in res.listings] == [20.0, 22.0, 60.0, 190.0]
    # PriceFixer tekilleştirildiği için tekil fiyatlar [20.0, 60.0, 190.0] -> medyan 60.0
    assert res.unique_seller_count == 3
    assert res.median_exalted == pytest.approx(60.0)


def test_trade2_client_handles_403_and_rate_limit() -> None:
    def handler403(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"code": 6, "message": "Forbidden"}})

    rates = CurrencyRates(league="Standard", currency_to_exalted={"exalted": 1.0})
    t403 = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(handler403)))
    res403 = t403.search_and_fetch("Standard", {"query": {}}, rates)
    assert res403.error is not None
    assert "403" in res403.error

    def handler_near_limit(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "X-Rate-Limit-Ip": "5:10:60",
                "X-Rate-Limit-Ip-State": "4:10:0",
            },
            json={"id": "Q1", "total": 0, "result": []},
        )

    tlim = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(handler_near_limit)))
    r1 = tlim.search_and_fetch("Standard", {"query": {}}, rates)
    assert r1.error is None
    # İkinci istek güvenlik payı nedeniyle engellenmeli
    r2 = tlim.search_and_fetch("Standard", {"query": {}}, rates)
    assert r2.error is not None
    assert "hız" in r2.error.lower()


def test_trade2_client_surfaces_http_400_error_message() -> None:
    def handler400(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 2, "message": "Unknown item type"}})

    rates = CurrencyRates(league="Standard", currency_to_exalted={"exalted": 1.0})
    t400 = Trade2Client(http_client=httpx.Client(transport=httpx.MockTransport(handler400)))
    res400 = t400.search_and_fetch("Standard", {"query": {}}, rates)
    assert res400.error is not None
    assert "400" in res400.error
    assert "Unknown item type" in res400.error


def test_magic_waystone_and_magic_gear_trade_queries() -> None:
    from poe2_exalt_overlay.item_parser import parse_item_text
    from poe2_exalt_overlay.samples import SAMPLE_MAGIC_WAYSTONE
    from poe2_exalt_overlay.stat_matcher import StatMatcher

    waystone = parse_item_text(SAMPLE_MAGIC_WAYSTONE)
    matcher = StatMatcher()
    rows = matcher.build_filter_rows(waystone)
    kinds = [r.filter_kind for r in rows]
    assert "map_tier" in kinds
    assert "map_bonus" in kinds
    assert "map_packsize" in kinds
    assert "map_revives" in kinds
    assert "ilvl" not in kinds

    corr_row = next(r for r in rows if r.filter_kind == "corrupted")
    assert corr_row.enabled is False

    tier_row = next(r for r in rows if r.filter_kind == "map_tier")
    assert tier_row.enabled is True
    assert tier_row.origin_tag == "TIER"
    assert tier_row.min_val == 1.0
    assert tier_row.max_val == 1.0

    q_cat = matcher.build_trade_query(waystone, rows, use_base_type=False)
    filters_cat = q_cat["query"]["filters"]
    assert "type" not in q_cat["query"]
    assert filters_cat["type_filters"]["filters"]["category"] == {"option": "map.waystone"}
    assert filters_cat["map_filters"]["filters"]["map_tier"] == {"min": 1, "max": 1}

    q_base = matcher.build_trade_query(waystone, rows, use_base_type=True)
    assert q_base["query"]["type"] == "Waystone (Tier 1)"

    magic_ring = parse_item_text(
        """Item Class: Rings
Rarity: Magic
Glowing Sapphire Ring of the Cloud
--------
Item Level: 45
--------
+24% to Cold Resistance (implicit)
"""
    )
    ring_rows = matcher.build_filter_rows(magic_ring)
    q_ring = matcher.build_trade_query(magic_ring, ring_rows, use_base_type=True)
    assert "type" not in q_ring["query"]
    assert q_ring["query"]["filters"]["type_filters"]["filters"]["category"] == {"option": "accessory.ring"}


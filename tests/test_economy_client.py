"""economy_client.py mock ve canlı poe.ninja testleri."""

import json
from pathlib import Path

import httpx
import pytest

from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.samples import SAMPLE_ADEPT_RUNE, SAMPLE_DIVINE_ORB


def _make_mock_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/leagues"):
            return httpx.Response(200, json=[
                {"id": "Test League", "name": "Test League"},
                {"id": "Standard", "name": "Standard"},
            ])
        if "type=Currency" in url:
            return httpx.Response(200, json={
                "core": {
                    "items": [
                        {"id": "divine", "name": "Divine Orb", "image": "", "category": "Currency", "detailsId": "divine-orb"},
                        {"id": "exalted", "name": "Exalted Orb", "image": "", "category": "Currency", "detailsId": "exalted-orb"},
                        {"id": "chaos", "name": "Chaos Orb", "image": "", "category": "Currency", "detailsId": "chaos-orb"},
                    ],
                    "rates": {"exalted": 200.0, "chaos": 25.0},
                    "primary": "divine",
                    "secondary": "chaos",
                },
                "lines": [
                    {"id": "vaal-orb", "primaryValue": 0.015, "volumePrimaryValue": 100.0, "sparkline": {"totalChange": 5.0, "data": [1, 2, 3]}},
                ],
                "items": [
                    {"id": "vaal-orb", "name": "Vaal Orb", "image": "", "category": "Currency", "detailsId": "vaal-orb"},
                ],
            })
        if "type=Runes" in url:
            return httpx.Response(200, json={
                "core": {
                    "items": [
                        {"id": "divine", "name": "Divine Orb"},
                        {"id": "exalted", "name": "Exalted Orb"},
                        {"id": "chaos", "name": "Chaos Orb"},
                    ],
                    "rates": {"exalted": 200.0, "chaos": 25.0},
                    "primary": "divine",
                },
                "lines": [
                    {"id": "adept-rune", "primaryValue": 0.03, "volumePrimaryValue": 12.0, "sparkline": {"totalChange": 42.5, "data": [1, 1.2, 1.5, 2.0]}},
                ],
                "items": [
                    {"id": "adept-rune", "name": "Adept Rune", "category": "Runes", "detailsId": "adept-rune"},
                ],
            })
        if "type=UniqueArmours" in url:
            return httpx.Response(200, json={
                "core": {"rates": {"exalted": 200.0, "chaos": 25.0}, "primary": "divine"},
                "lines": [
                    {"name": "Alpha's Howl", "baseType": "Expert Hexer's Robe", "primaryValue": 1.5, "listingCount": 14, "corrupted": False},
                    {"name": "Budget Robe", "baseType": "Expert Hexer's Robe", "primaryValue": 0.05, "listingCount": 80, "corrupted": False},
                ],
            })
        if "/exchange/current/overview" in url:
            return httpx.Response(200, json={"core": {"rates": {"exalted": 200.0}, "primary": "divine"}, "lines": [], "items": []})
        if "/stash/current/item/overview" in url:
            return httpx.Response(200, json={"core": {"rates": {"exalted": 200.0}, "primary": "divine"}, "lines": []})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_exalted_normalization_and_lookups(tmp_path: Path) -> None:
    client = httpx.Client(transport=_make_mock_transport())
    econ = EconomyClient(cache_dir=tmp_path, http_client=client)

    league = econ.resolve_league("auto")
    assert league == "Test League"

    rates = econ.get_rates(league)
    assert rates.exalted_per_divine == pytest.approx(200.0)
    assert rates.exalted_per_chaos == pytest.approx(8.0)
    assert rates.currency_to_exalted["divine"] == pytest.approx(200.0)
    assert rates.currency_to_exalted["exalted"] == pytest.approx(1.0)
    assert rates.currency_to_exalted["vaal"] == pytest.approx(3.0)

    rune_item = parse_item_text(SAMPLE_ADEPT_RUNE)
    rune_q = econ.lookup_item(league, rune_item)
    assert rune_q is not None
    assert rune_q.exalted_value == pytest.approx(6.0)
    assert rune_q.change_7d == pytest.approx(42.5)

    div_item = parse_item_text(SAMPLE_DIVINE_ORB)
    div_q = econ.lookup_item(league, div_item)
    assert div_q is not None
    assert div_q.exalted_value == pytest.approx(200.0)

    cands = econ.lookup_unidentified_unique(league, "Expert Hexer's Robe")
    assert [c.name for c in cands] == ["Alpha's Howl", "Budget Robe"]
    assert cands[0].exalted_value == pytest.approx(300.0)
    assert cands[1].exalted_value == pytest.approx(10.0)


def test_live_api_poe_ninja_smoke(tmp_path: Path) -> None:
    econ = EconomyClient(cache_dir=tmp_path)
    try:
        leagues = econ.get_leagues(force_refresh=True)
        assert len(leagues) >= 2
        active = leagues[0]["id"]
        rates = econ.get_rates(active)
        assert rates.exalted_per_divine > 0
        assert rates.currency_to_exalted["exalted"] == 1.0

        rune_q = econ.lookup_item(active, parse_item_text(SAMPLE_ADEPT_RUNE))
        assert rune_q is not None
        assert rune_q.exalted_value > 0

        div_q = econ.lookup_item(active, parse_item_text(SAMPLE_DIVINE_ORB))
        assert div_q is not None
        assert div_q.exalted_value == pytest.approx(rates.exalted_per_divine, rel=0.05)
    finally:
        econ.close()

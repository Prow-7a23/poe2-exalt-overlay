"""economy_client.py mock ve canlı poe.ninja testleri."""

import json
from pathlib import Path

import httpx
import pytest

from poe2_exalt_overlay.craft_advisor import CraftAdvisor
from poe2_exalt_overlay.economy_client import EconomyClient, POE2DB_CATEGORY_SLUGS
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.samples import (
    SAMPLE_ADEPT_RUNE,
    SAMPLE_DIVINE_ORB,
    SAMPLE_LEVELING_SWORD,
)


_SAMPLE_POE2DB_CURRENCY_HTML = """
<table><tbody>
  <tr>
    <td><div class="d-flex"><a href="Economy_mirror"><img class="size32" src="https://web.poecdn.com/mirror.png"/>Mirror of Kalandra</a><a href="Mirror_of_Kalandra">Wiki</a></div></td>
    <td>847 <a href="Economy_divine"><img/></a> <i class="fa-solid"></i> 1 <a href="Economy_mirror"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 30 11 L 60 1" stroke="green"/></svg> <span>+12%</span></td>
    <td><div class="text-end">168 <img/></div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_divine"><img src="https://web.poecdn.com/divine.png"/>Divine Orb</a></div></td>
    <td>31.3 <a href="Economy_chaos"><img/></a> <i class="fa-solid"></i> 1 <a href="Economy_divine"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 11 L 60 11"/></svg> <span>0%</span></td>
    <td><div class="text-end">12,345 <img/></div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_exalted"><img src="https://web.poecdn.com/exalt.png"/>Exalted Orb</a></div></td>
    <td>1 <a href="Economy_divine"><img/></a> <i class="fa-solid"></i> 211 <a href="Economy_exalted"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 1 L 60 21"/></svg> <span>-79%</span></td>
    <td><div class="text-end">74,762,729 <img/></div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_chaos"><img src="https://web.poecdn.com/chaos.png"/>Chaos Orb</a></div></td>
    <td>1 <a href="Economy_divine"><img/></a> <i class="fa-solid"></i> 31.3 <a href="Economy_chaos"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 10 L 60 12"/></svg> <span>-5%</span></td>
    <td><div class="text-end">56,439,319 <img/></div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_vaal"><img/>Vaal Orb</a></div></td>
    <td>1 <a href="Economy_chaos"><img/></a> <i class="fa-solid"></i> 3.86 <a href="Economy_vaal"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 60 5"/></svg> <span>+29%</span></td>
    <td><div class="text-end">579,518 <img/></div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_alch"><img/>Orb of Alchemy</a></div></td>
    <td>1 <a href="Economy_chaos"><img/></a> <i class="fa-solid"></i> 6.17 <a href="Economy_alch"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 14 L 60 21"/></svg> <span>-20%</span></td>
    <td><div class="text-end">933,655 <img/></div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_artificers"><img/>Artificer&#039;s Orb</a></div></td>
    <td>1.19 <a href="Economy_exalted"><img/></a> <i class="fa-solid"></i> 1 <a href="Economy_artificers"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 18 L 60 10"/></svg> <span>+15%</span></td>
    <td><div class="text-end">500,000 <img/></div></td>
  </tr>
  <tr>
    <td><div class="d-flex"><a href="Economy_whetstone"><img/>Blacksmith&#039;s Whetstone</a></div></td>
    <td>1.38 <a href="Economy_exalted"><img/></a> <i class="fa-solid"></i> 1 <a href="Economy_whetstone"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 60 1"/></svg> <span>+196%</span></td>
    <td><div class="text-end">714,367 <img/></div></td>
  </tr>
</tbody></table>
"""

_SAMPLE_POE2DB_RUNES_HTML = """
<table><tbody>
  <tr>
    <td><div class="d-flex"><a href="Economy_adept-rune"><img src="https://web.poecdn.com/adept.png"/>Adept Rune</a></div></td>
    <td>1.5 <a href="Economy_chaos"><img/></a> <i class="fa-solid"></i> 1 <a href="Economy_adept-rune"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 30 14 L 60 3"/></svg> <span>+48%</span></td>
    <td><div class="text-end">4,200 <img/></div></td>
  </tr>
</tbody></table>
"""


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
    assert rates.source == "poe.ninja"
    assert rates.exalted_per_divine == pytest.approx(200.0)
    assert rates.exalted_per_chaos == pytest.approx(8.0)
    assert rates.currency_to_exalted["divine"] == pytest.approx(200.0)
    assert rates.currency_to_exalted["exalted"] == pytest.approx(1.0)
    assert rates.currency_to_exalted["vaal"] == pytest.approx(3.0)

    rune_item = parse_item_text(SAMPLE_ADEPT_RUNE)
    rune_q = econ.lookup_item(league, rune_item)
    assert rune_q is not None
    assert rune_q.source == "poe.ninja"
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


def test_poe2db_html_parser_rates_conversions_and_sparkline(tmp_path: Path) -> None:
    econ = EconomyClient(cache_dir=tmp_path)
    try:
        rates_acc: dict[str, float] = {}
        cur_quotes, ex_per_div, ex_per_chaos = econ._parse_poe2db_economy_html(
            _SAMPLE_POE2DB_CURRENCY_HTML, "Currency", rates_acc
        )
        assert ex_per_div == pytest.approx(211.0)
        assert ex_per_chaos == pytest.approx(211.0 / 31.3, rel=1e-4)

        by_name = {q.name: q for q in cur_quotes}
        assert by_name["Mirror of Kalandra"].source == "poe2db.tw"
        assert by_name["Mirror of Kalandra"].exalted_value == pytest.approx(847.0 * 211.0)
        assert by_name["Mirror of Kalandra"].divine_value == pytest.approx(847.0)
        assert by_name["Mirror of Kalandra"].change_7d == pytest.approx(12.0)
        assert by_name["Mirror of Kalandra"].sparkline == [1.0, 11.0, 21.0]
        assert by_name["Mirror of Kalandra"].volume_exalted == pytest.approx(round(168 * 847.0 * 211.0, 2), rel=1e-4)

        assert by_name["Blacksmith's Whetstone"].exalted_value == pytest.approx(1.38)
        assert by_name["Vaal Orb"].exalted_value == pytest.approx((1.0 / 3.86) * ex_per_chaos, rel=1e-3)
        assert by_name["Exalted Orb"].exalted_value == pytest.approx(1.0)

        rune_quotes, _, _ = econ._parse_poe2db_economy_html(
            _SAMPLE_POE2DB_RUNES_HTML, "Runes", rates_acc, ex_per_div=ex_per_div, ex_per_chaos=ex_per_chaos
        )
        assert len(rune_quotes) == 1
        assert rune_quotes[0].name == "Adept Rune"
        assert rune_quotes[0].source == "poe2db.tw"
        assert rune_quotes[0].exalted_value == pytest.approx(1.5 * ex_per_chaos, rel=1e-3)
        assert rune_quotes[0].change_7d == pytest.approx(48.0)
        assert rune_quotes[0].sparkline == [1.0, 8.0, 19.0]
    finally:
        econ.close()


@pytest.mark.parametrize("block_mode", ["ssl_eof", "html_block"])
def test_poe2db_automatic_fallback_when_poe_ninja_blocked(tmp_path: Path, block_mode: str) -> None:
    blocked = True
    ninja_calls = 0
    base_ninja = _make_mock_transport()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal ninja_calls
        url = str(request.url)
        host = (request.url.host or "").lower()
        if "poe2db.tw" in host:
            if url.endswith("/Economy_Currency"):
                return httpx.Response(200, text=_SAMPLE_POE2DB_CURRENCY_HTML)
            if url.endswith("/Economy_Runes"):
                return httpx.Response(200, text=_SAMPLE_POE2DB_RUNES_HTML)
            # Diğer poe2db kategori sayfaları boş geçerli tablo döndürsün
            return httpx.Response(200, text="<table><tbody></tbody></table>")

        if blocked:
            if "poe.ninja" in host:
                ninja_calls += 1
            if block_mode == "ssl_eof":
                raise httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol")
            return httpx.Response(
                200,
                text="<html><head><title>Web Filter Violation</title></head><body>FortiGuard Intrusion Prevention - Access Blocked (Category: Games)</body></html>",
                headers={"Content-Type": "text/html"},
            )
        return base_ninja.handle_request(request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    econ = EconomyClient(cache_dir=tmp_path, http_client=client)

    league = econ.resolve_league("auto")
    rates = econ.get_rates(league)

    assert rates.source == "poe2db.tw"
    assert rates.exalted_per_divine == pytest.approx(211.0)
    assert rates.exalted_per_chaos == pytest.approx(211.0 / 31.3, rel=1e-2)
    assert rates.currency_to_exalted["divine"] == pytest.approx(211.0)
    assert rates.currency_to_exalted["div"] == pytest.approx(211.0)
    assert rates.currency_to_exalted["exalted"] == pytest.approx(1.0)
    assert rates.currency_to_exalted["whetstone"] == pytest.approx(1.38)
    assert rates.currency_to_exalted["artificer"] == pytest.approx(1.19)
    assert rates.currency_to_exalted["artificers"] == pytest.approx(1.19)
    assert rates.currency_to_exalted["vaal"] == pytest.approx((1.0 / 3.86) * (211.0 / 31.3), rel=1e-2)
    # Kısa devre sayesinde engelli poe.ninja uç noktalarına tekrar tekrar istek atılmamış olmalı
    assert ninja_calls <= 2

    rune_q = econ.lookup_item(league, parse_item_text(SAMPLE_ADEPT_RUNE))
    assert rune_q is not None
    assert rune_q.source == "poe2db.tw"
    assert rune_q.exalted_value == pytest.approx(1.5 * (211.0 / 31.3), rel=1e-2)

    # CraftAdvisor poe2db.tw canlı birim fiyatlarını otomatik kullanabilmeli
    plan = CraftAdvisor(economy=econ).build_craft_plan(parse_item_text(SAMPLE_LEVELING_SWORD), league=league)
    whet_steps = [r for r in plan.recommendations if "Whetstone" in r.currency_name]
    assert whet_steps and whet_steps[0].unit_price_ex == pytest.approx(1.38)

    # Ağ engeli kalktığında Yenile (force_refresh=True) tekrar poe.ninja'ya geçmeli
    blocked = False
    econ.ensure_loaded("Test League", force_refresh=True)
    live_rates = econ.get_rates("Test League")
    assert live_rates.source == "poe.ninja"
    assert live_rates.exalted_per_divine == pytest.approx(200.0)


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


class _BlockedNinjaRealPoe2dbTransport(httpx.BaseTransport):
    def __init__(self) -> None:
        self._real = httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = (request.url.host or "").lower()
        if "poe.ninja" in host or "poe2scout" in host:
            raise httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] blocked by test")
        return self._real.handle_request(request)

    def close(self) -> None:
        self._real.close()


def test_live_api_poe2db_fallback_smoke(tmp_path: Path) -> None:
    client = httpx.Client(
        transport=_BlockedNinjaRealPoe2dbTransport(),
        timeout=15.0,
        headers={"User-Agent": "PoE2-Exalt-Overlay/1.6.1 (desktop-price-checker)"},
        follow_redirects=True,
    )
    econ = EconomyClient(cache_dir=tmp_path, http_client=client)
    try:
        assert len(POE2DB_CATEGORY_SLUGS) >= 12
        league = econ.resolve_league("auto")
        rates = econ.get_rates(league)
        assert rates.source == "poe2db.tw"
        assert rates.exalted_per_divine > 0
        assert rates.exalted_per_chaos > 0
        assert rates.currency_to_exalted["exalted"] == pytest.approx(1.0)
        assert rates.currency_to_exalted["whetstone"] > 0

        rune_q = econ.lookup_item(league, parse_item_text(SAMPLE_ADEPT_RUNE))
        assert rune_q is not None
        assert rune_q.source == "poe2db.tw"
        assert rune_q.exalted_value > 0

        div_q = econ.lookup_item(league, parse_item_text(SAMPLE_DIVINE_ORB))
        assert div_q is not None
        assert div_q.source == "poe2db.tw"
        assert div_q.exalted_value == pytest.approx(rates.exalted_per_divine, rel=0.05)
    finally:
        econ.close()
        client.close()


def test_economy_client_429_transient_backoff_and_ua(tmp_path: Path) -> None:
    from poe2_exalt_overlay import __version__

    default_econ = EconomyClient(cache_dir=tmp_path)
    try:
        assert __version__ in default_econ.http.headers["User-Agent"]
    finally:
        default_econ.close()

    # Single 5xx/timeout must not trip the 300s global block
    econ = EconomyClient(cache_dir=tmp_path, http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503))))
    try:
        econ._fetch_json_cached("https://poe.ninja/poe2/api/economy/leagues", tmp_path / "l.json")
        econ._record_fetch_outcome(hard_block=False)
        assert econ._is_ninja_blocked() is False
        econ._record_fetch_outcome(hard_block=False)
        assert econ._is_ninja_blocked() is True
    finally:
        econ.close()

    # HTTP 429 respects Retry-After
    econ429 = EconomyClient(
        cache_dir=tmp_path,
        http_client=httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(429, headers={"Retry-After": "12"}))
        ),
    )
    try:
        econ429._fetch_json_cached("https://poe.ninja/poe2/api/economy/leagues", tmp_path / "l429.json")
        assert getattr(econ429._tls, "retry_after", 0.0) == pytest.approx(12.0)
        econ429._record_fetch_outcome(retry_after=12.0)
        assert econ429._is_ninja_blocked() is True
    finally:
        econ429.close()

    # Atomic write swallows OSError cleanly
    from poe2_exalt_overlay.economy_client import _atomic_write_text

    unwritable = tmp_path / "a_dir"
    unwritable.mkdir()
    _atomic_write_text(unwritable, "{}")


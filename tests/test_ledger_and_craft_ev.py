"""Tests for Faz 0+2 Profit Ledger, fingerprint diffing, Craft EV options, and Waystone/Tablet grading."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.craft_advisor import CraftAdvisor, load_craft_pools
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.i18n import get_language, set_language
from poe2_exalt_overlay.item_parser import parse_item_text
from poe2_exalt_overlay.models import (
    CurrencyRates,
    EconomyQuote,
    ItemMod,
    ModOrigin,
    ParsedItem,
    SoldShopEvent as BaseSoldShopEvent,
)
from poe2_exalt_overlay.samples import SAMPLE_DESECRATED_SWORD
from poe2_exalt_overlay.shop_tracker import (
    ShopTracker,
    SoldShopEvent,
    compute_profit_ledger,
    item_content_fingerprint,
)
from poe2_exalt_overlay.stat_matcher import StatMatcher
from poe2_exalt_overlay.trade_client import Trade2Client

PREVIEW_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "ca523889-718d-48fe-929e-f06a9b1f1e25/ledger_tab_preview.png"
)


def _rates(div_rate: float = 200.0) -> CurrencyRates:
    return CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=div_rate,
        exalted_per_chaos=7.0,
        currency_to_exalted={"exalted": 1.0, "divine": div_rate, "chaos": 7.0},
    )


def _mock_quotes() -> list[EconomyQuote]:
    specs = [
        ("Exalted Orb", "Currency", 1.0),
        ("Greater Exalted Orb", "Currency", 12.0),
        ("Perfect Exalted Orb", "Currency", 240.0),
        ("Chaos Orb", "Currency", 7.0),
        ("Orb of Annulment", "Currency", 45.0),
        ("Vaal Orb", "Currency", 2.0),
        ("Omen of Sinistral Exaltation", "Ritual", 8.0),
        ("Omen of Dextral Exaltation", "Ritual", 9.0),
        ("Omen of Greater Exaltation", "Ritual", 10.0),
        ("Omen of Catalysing Exaltation", "Ritual", 15.0),
        ("Omen of Whittling", "Ritual", 420.0),
        ("Omen of Light", "Ritual", 1500.0),
        ("Omen of Abyssal Echoes", "Ritual", 500.0),
        ("Omen of Putrefaction", "Ritual", 95.0),
    ]
    return [
        EconomyQuote(
            name=name,
            base_type=name,
            category=cat,
            exalted_value=ex,
            divine_value=round(ex / 200.0, 4),
            chaos_value=round(ex / 7.0, 4),
        )
        for name, cat, ex in specs
    ]


def _make_seeded_econ(tmp_path: Path) -> EconomyClient:
    econ = EconomyClient(cache_dir=tmp_path / "cache")
    econ._league_rates["Standard"] = _rates(200.0)
    econ._loaded_categories["Standard"] = {
        "Currency", "Runes", "SoulCores", "Fragments", "Essences",
        "Ritual", "Breach", "Delirium", "Abyss",
        "UniqueWeapons", "UniqueArmours", "UniqueAccessories",
        "UniqueFlasks", "UniqueCharms", "UniqueJewels",
    }
    econ._leagues_cache = [{"id": "Standard", "name": "Standard"}]
    econ._leagues_fetched_at = 9e12
    return econ


def test_item_content_fingerprint_ignores_listing_metadata() -> None:
    a = ParsedItem(
        raw_text="a",
        item_class="Rings",
        rarity="Rare",
        base_type="Sapphire Ring",
        listed_price=10.0,
        listed_currency="exalted",
        mods=[
            ItemMod("+40% to Fire Resistance", "+40% to Fire Resistance", [40.0], ModOrigin.EXPLICIT),
            ItemMod("+85 to maximum Life", "+85 to maximum Life", [85.0], ModOrigin.EXPLICIT),
        ],
    )
    b = ParsedItem(
        raw_text="b",
        item_class="Rings",
        rarity="Rare",
        base_type="Sapphire Ring",
        listed_price=25.0,
        listed_currency="divine",
        mods=[
            ItemMod("+85 to maximum Life", "+85 to maximum Life", [85.0], ModOrigin.EXPLICIT),
            ItemMod("+40% to Fire Resistance", "+40% to Fire Resistance", [40.0], ModOrigin.EXPLICIT),
        ],
    )
    c = ParsedItem(
        raw_text="c",
        item_class="Rings",
        rarity="Rare",
        base_type="Sapphire Ring",
        mods=[
            ItemMod("+41% to Fire Resistance", "+41% to Fire Resistance", [41.0], ModOrigin.EXPLICIT),
            ItemMod("+85 to maximum Life", "+85 to maximum Life", [85.0], ModOrigin.EXPLICIT),
        ],
    )
    assert item_content_fingerprint(a) == item_content_fingerprint(b)
    assert item_content_fingerprint(a) != item_content_fingerprint(c)


def test_shop_tracker_reprice_not_falsely_sold_and_500_cap(tmp_path: Path) -> None:
    snap_path = tmp_path / "shop_snapshots.json"
    now = datetime.now(timezone.utc)
    t_old = (now - timedelta(hours=12)).isoformat().replace("+00:00", "Z")
    t_new = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")

    phase = {"step": 1}

    def handler(req: httpx.Request) -> httpx.Response:
        if "/search/poe2/" in str(req.url):
            if phase["step"] == 1:
                return httpx.Response(200, json={"id": "S1", "total": 2, "result": ["id_old", "id_copy2"]})
            if phase["step"] == 2:
                # id_old repriced to id_repriced (same content fingerprint!)
                return httpx.Response(200, json={"id": "S2", "total": 2, "result": ["id_repriced", "id_copy2"]})
            # Step 3: one copy actually sold!
            return httpx.Response(200, json={"id": "S3", "total": 1, "result": ["id_copy2"]})

        ring_item = {
            "frameType": 2,
            "name": "Storm Band",
            "baseType": "Sapphire Ring",
            "ilvl": 80,
            "explicitMods": ["+85 to maximum Life", "+40% to Fire Resistance"],
        }
        if phase["step"] == 1:
            return httpx.Response(200, json={"result": [
                {"id": "id_old", "listing": {"indexed": t_old, "price": {"amount": 50, "currency": "exalted"}, "stash": {"name": "S1"}}, "item": ring_item},
                {"id": "id_copy2", "listing": {"indexed": t_old, "price": {"amount": 50, "currency": "exalted"}, "stash": {"name": "S1"}}, "item": ring_item},
            ]})
        if phase["step"] == 2:
            return httpx.Response(200, json={"result": [
                {"id": "id_repriced", "listing": {"indexed": t_new, "price": {"amount": 40, "currency": "exalted"}, "stash": {"name": "S2"}}, "item": ring_item},
                {"id": "id_copy2", "listing": {"indexed": t_old, "price": {"amount": 50, "currency": "exalted"}, "stash": {"name": "S1"}}, "item": ring_item},
            ]})
        return httpx.Response(200, json={"result": [
            {"id": "id_copy2", "listing": {"indexed": t_old, "price": {"amount": 50, "currency": "exalted"}, "stash": {"name": "S1"}}, "item": ring_item},
        ]})

    econ = _make_seeded_econ(tmp_path)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    trade = Trade2Client(http_client=client)
    matcher = StatMatcher(cache_dir=tmp_path / "cache")
    tracker = ShopTracker(AppConfig(league="Standard"), econ, matcher, trade, snapshot_path=snap_path)
    try:
        r1 = tracker.scan_shop("Akin", league_override="Standard")
        assert len(r1.sold_events) == 0

        phase["step"] = 2
        r2 = tracker.scan_shop("Akin", league_override="Standard")
        # Repriced/moved listing MUST NOT be logged as sold, and first_seen must be preserved
        assert len(r2.sold_events) == 0
        raw_snaps = json.loads(snap_path.read_text(encoding="utf-8"))
        assert raw_snaps["Standard::akin"]["active"]["id_repriced"]["first_seen"] == t_old

        phase["step"] = 3
        r3 = tracker.scan_shop("Akin", league_override="Standard")
        assert len(r3.sold_events) == 1
        assert r3.sold_events[0].listing_id == "id_repriced"
        assert r3.sold_events[0].divine_rate_at_sale == pytest.approx(200.0)
        assert r3.sold_events[0].item_class == "Rings"

        # Editable craft cost persistence
        assert tracker.update_sale_craft_cost("Standard", "Akin", "id_repriced", 12.5) is True
        reloaded = tracker.load_cached_sold_events("Akin", league_override="Standard")
        assert reloaded[0].craft_cost_exalted == pytest.approx(12.5)
        assert tracker.update_sale_craft_cost("Standard", "Akin", "missing_id", 5.0) is False

        # Verify 500 retention cap (default)
        assert tracker.max_sold_history == 500
        raw_snaps = json.loads(snap_path.read_text(encoding="utf-8"))
        raw_snaps["Standard::akin"]["sold"] = [
            {
                "listing_id": f"old_{i}",
                "title": f"Item {i}",
                "tab_name": "T",
                "listed_exalted": 1.0,
                "listed_raw": "1 ex",
                "first_seen": t_old,
                "sold_detected_at": t_old,
            }
            for i in range(510)
        ]
        snap_path.write_text(json.dumps(raw_snaps), encoding="utf-8")
        res_cap = tracker.scan_shop("Akin", league_override="Standard")
        assert len(res_cap.sold_events) == 500
    finally:
        trade.close()
        client.close()
        econ.close()


def test_compute_profit_ledger_metrics_and_legacy_compat() -> None:
    now = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
    events = [
        SoldShopEvent(
            listing_id="e1",
            title="Storm Band",
            tab_name="S1",
            listed_exalted=200.0,
            listed_raw="1 divine",
            first_seen=(now - timedelta(hours=2)).isoformat(),
            sold_detected_at=(now - timedelta(hours=1)).isoformat(),
            duration_hours=2.0,
            item_class="Rings",
            craft_cost_exalted=40.0,
            divine_rate_at_sale=100.0,  # 2.0 Div at sale
        ),
        SoldShopEvent(
            listing_id="e2",
            title="Gale Bow",
            tab_name="S2",
            listed_exalted=100.0,
            listed_raw="100 exalted",
            first_seen=(now - timedelta(days=3, hours=6)).isoformat(),
            sold_detected_at=(now - timedelta(days=3)).isoformat(),
            duration_hours=6.0,
            item_class="Bows",
            craft_cost_exalted=20.0,
            divine_rate_at_sale=200.0,  # 0.5 Div at sale
        ),
        BaseSoldShopEvent(
            listing_id="e3",
            title="Old Boots",
            tab_name="S3",
            listed_exalted=50.0,
            listed_raw="50 exalted",
            first_seen=(now - timedelta(days=12, hours=10)).isoformat(),
            sold_detected_at=(now - timedelta(days=12)).isoformat(),
            duration_hours=10.0,
        ),
    ]
    summary = compute_profit_ledger(events, _rates(200.0), now=now)
    assert summary.today_count == 1
    assert summary.today_exalted == pytest.approx(200.0)
    assert summary.today_divines_at_sale == pytest.approx(2.0)
    assert summary.today_divines_current == pytest.approx(1.0)
    assert summary.week_count == 2
    assert summary.week_exalted == pytest.approx(300.0)
    assert summary.league_exalted == pytest.approx(350.0)
    assert summary.total_craft_cost_exalted == pytest.approx(60.0)
    assert summary.net_profit_exalted == pytest.approx(290.0)
    assert summary.avg_sell_hours == pytest.approx(6.0)
    assert summary.by_category["Rings"] == (1, 200.0)
    assert summary.by_category["Bows"] == (1, 100.0)
    assert summary.by_category["Other"] == (1, 50.0)


def test_craft_pools_and_ev_options_and_warnings() -> None:
    pools = load_craft_pools()
    assert pools.get("estimated") is True
    raw_txt = json.dumps(pools).lower()
    assert "homogenis" not in raw_txt
    assert "omen of putrefaction" in raw_txt
    assert "omen of light" in raw_txt
    assert "omen of abyssal echoes" in raw_txt
    assert "omen of whittling" in raw_txt
    assert "omen of catalysing exaltation" in raw_txt
    for cat in ("Weapons", "Body Armour", "Boots", "Helmets", "Gloves", "Rings", "Amulets", "Belts", "Waystones", "Tablets"):
        assert cat in pools["item_pools"]

    advisor = CraftAdvisor()
    sword = parse_item_text(SAMPLE_DESECRATED_SWORD)
    plan = advisor.build_craft_plan(sword, quotes=_mock_quotes(), rates=_rates())
    assert len(plan.ev_options) >= 4
    assert all("homogenis" not in opt.label.lower() for opt in plan.ev_options)
    by_id = {opt.option_id: opt for opt in plan.ev_options}
    assert by_id["normal_exalt"].odds_marker == "Est."
    assert by_id["greater_exalt"].estimated is True
    assert by_id["perfect_exalt"].total_cost_ex == pytest.approx(240.0)
    assert by_id["abyssal_echoes"].est_hit_chance_pct is None
    assert by_id["abyssal_echoes"].odds_marker == "?"
    assert by_id["putrefaction_chaos"].est_hit_chance_pct is None
    assert by_id["putrefaction_chaos"].odds_marker == "?"
    assert by_id["putrefaction_chaos"].risk == "high"

    # Destructive warnings on Chaos / Annul / Vaal
    recs_by_name = {r.currency_name: r for r in plan.recommendations}
    assert "DESTRUCTIVE" in recs_by_name["Chaos Orb"].warning
    assert "DESTRUCTIVE" in recs_by_name["Orb of Annulment"].warning
    assert "DESTRUCTIVE" in recs_by_name["Vaal Orb"].warning

    # Forgemark low-ilvl <= 35 warning absent on iLv 50 sword, present on iLv 35 sword
    assert not any("forgemark" in w.lower() for w in plan.warnings)
    low_sword = parse_item_text(SAMPLE_DESECRATED_SWORD.replace("Item Level: 50", "Item Level: 35"))
    low_plan = advisor.build_craft_plan(low_sword, quotes=_mock_quotes(), rates=_rates())
    assert any("forgemark" in w.lower() for w in low_plan.warnings)
    high_sword = parse_item_text(SAMPLE_DESECRATED_SWORD.replace("Item Level: 50", "Item Level: 75"))
    high_plan = advisor.build_craft_plan(high_sword, quotes=_mock_quotes(), rates=_rates())
    assert not any("forgemark" in w.lower() for w in high_plan.warnings)


def test_waystone_and_tablet_grading() -> None:
    advisor = CraftAdvisor()

    ws_3mod = ParsedItem(
        raw_text="Waystone (Tier 10)",
        item_class="Waystones",
        rarity="Rare",
        base_type="Waystone (Tier 10)",
        waystone_tier=10,
        mods=[
            ItemMod("20% increased Pack Size", "20% increased Pack Size", [20.0], ModOrigin.EXPLICIT),
            ItemMod("40% increased Item Rarity", "40% increased Item Rarity", [40.0], ModOrigin.EXPLICIT),
            ItemMod("30% increased Rare Monsters", "30% increased Rare Monsters", [30.0], ModOrigin.EXPLICIT),
        ],
    )
    g1 = advisor.grade_waystone_or_tablet(ws_3mod)
    assert g1 is not None
    assert g1.bucket == "sustain_t1_14"
    assert g1.nexus_ready is False
    assert g1.action == "Exalt"
    plan_ws = advisor.build_craft_plan(ws_3mod, quotes=_mock_quotes(), rates=_rates())
    assert any("nexus" in w.lower() for w in plan_ws.warnings)

    ws_t15_juice = ParsedItem(
        raw_text="Waystone (Tier 15)",
        item_class="Waystones",
        rarity="Rare",
        base_type="Waystone (Tier 15)",
        waystone_tier=15,
        waystone_rarity=100,
        waystone_pack_size=30,
        waystone_rare_monsters=40,
        waystone_drop_chance=150,
        mods=[
            ItemMod(f"mod {i}", f"mod {i}", [10.0], ModOrigin.EXPLICIT) for i in range(6)
        ],
    )
    g2 = advisor.grade_waystone_or_tablet(ws_t15_juice)
    assert g2 is not None
    assert g2.bucket == "juice_t15_16"
    assert g2.nexus_ready is True
    assert g2.action == "Vaal"

    tab_1mod = ParsedItem(
        raw_text="Breach Precursor Tablet",
        item_class="Precursor Tablets",
        rarity="Magic",
        base_type="Breach Precursor Tablet",
        mods=[ItemMod("10% increased Quantity of Items", "10% increased Quantity of Items", [10.0], ModOrigin.EXPLICIT)],
    )
    gt = advisor.grade_waystone_or_tablet(tab_1mod)
    assert gt is not None
    assert gt.kind == "tablet"
    assert gt.action == "Exalt"


def test_ledger_tab_widget_offscreen_and_preview() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from poe2_exalt_overlay.ui.tabs.ledger_tab import LedgerTabWidget
    from poe2_exalt_overlay.ui.theme import DARK_QSS

    app = QApplication.instance() or QApplication([])
    prev_lang = get_language()
    try:
        set_language("tr")
        widget = LedgerTabWidget()
        widget.setStyleSheet(DARK_QSS)
        widget.resize(1120, 560)

        now = datetime(2026, 12, 19, 18, 0, 0, tzinfo=timezone.utc)
        events = [
            SoldShopEvent(
                listing_id="L1",
                title="Storm Band (Sapphire Ring)",
                tab_name="Sales 1",
                listed_exalted=240.0,
                listed_raw="1.2 divine",
                first_seen=(now - timedelta(hours=3)).isoformat(),
                sold_detected_at=(now - timedelta(minutes=25)).isoformat(),
                duration_hours=2.5,
                duration_text="2.5s",
                item_class="Rings",
                craft_cost_exalted=45.0,
                divine_rate_at_sale=200.0,
            ),
            SoldShopEvent(
                listing_id="L2",
                title="Foe Razor (Flourished Longsword)",
                tab_name="Weapons",
                listed_exalted=180.0,
                listed_raw="180 exalted",
                first_seen=(now - timedelta(days=2)).isoformat(),
                sold_detected_at=(now - timedelta(days=1)).isoformat(),
                duration_hours=18.0,
                duration_text="18s",
                item_class="Two Hand Swords",
                craft_cost_exalted=30.0,
                divine_rate_at_sale=200.0,
            ),
            SoldShopEvent(
                listing_id="L3",
                title="Goldrim (Felt Cap)",
                tab_name="Uniques",
                listed_exalted=35.0,
                listed_raw="35 exalted",
                first_seen=(now - timedelta(days=4)).isoformat(),
                sold_detected_at=(now - timedelta(days=4)).isoformat(),
                duration_hours=0.2,
                duration_text="12dk",
                item_class="Helmets",
                craft_cost_exalted=0.0,
                divine_rate_at_sale=190.0,
            ),
        ]
        summary = compute_profit_ledger(events, _rates(200.0), now=now)
        widget.set_ledger(events, summary)
        widget.retranslate_ui()
        widget.show()
        app.processEvents()

        # Verify craft cost edit emits signal and updates net profit cell immediately
        emitted: list[tuple[str, float]] = []
        widget.craft_cost_changed.connect(lambda lid, cost: emitted.append((lid, cost)))
        widget.table.item(0, 4).setText("60")
        assert emitted == [("L1", 60.0)]
        assert "+180" in widget.table.item(0, 5).text()

        # Render EN preview for clear readability
        set_language("en")
        widget.retranslate_ui()
        widget.set_ledger(events, summary)
        app.processEvents()
        PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        assert widget.grab().save(str(PREVIEW_PATH))
    finally:
        set_language(prev_lang)

"""GitHub README çok dilli sekme SVG'lerini ve TR / EN / ZH ekran görüntülerini üretir."""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.config import AppConfig
from poe2_exalt_overlay.craft_advisor import CraftAdvisor
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.i18n import format_duration_short, set_language, shop_verdict_label
from poe2_exalt_overlay.item_parser import parse_item_text, parse_trade_api_item
from poe2_exalt_overlay.models import (
    CurrencyRates,
    EconomyQuote,
    ItemMod,
    ModOrigin,
    ParsedItem,
    PriceCheckContext,
    ShopItemAudit,
    ShopScanResult,
    SoldShopEvent,
    TradeListing,
    TradeSearchResult,
    UpgradeSearchResult,
    WeaponStats,
)
from poe2_exalt_overlay.samples import (
    SAMPLE_ADEPT_RUNE,
    SAMPLE_DESECRATED_SWORD,
    SAMPLE_LEVELING_SWORD,
    SAMPLE_MAGIC_WAYSTONE,
    SAMPLE_RARE_BODY_ARMOUR,
    SAMPLE_RARE_BOW,
)
from poe2_exalt_overlay.shop_tracker import _sell_speed_hint
from poe2_exalt_overlay.stat_matcher import StatMatcher, build_trade_site_url
from poe2_exalt_overlay.trade_client import Trade2Client
from poe2_exalt_overlay.ui.dashboard_window import DashboardWindow
from poe2_exalt_overlay.ui.ingame_dock import IngameDockWidget
from poe2_exalt_overlay.ui.item_preview_popup import ItemPreviewPopup
from poe2_exalt_overlay.ui.overlay_window import OverlayWindow
from poe2_exalt_overlay.ui.theme import DARK_QSS
from poe2_exalt_overlay.upgrade_finder import UpgradeFinder

TABS_DIR = ROOT / "docs" / "images" / "tabs"
IMAGES_DIR = ROOT / "docs" / "images"


def _star_points(cx: float, cy: float, outer_r: float, inner_r: float, rot_deg: float = -90.0) -> str:
    pts: list[str] = []
    for i in range(10):
        ang = math.radians(rot_deg + i * 36.0)
        r = outer_r if i % 2 == 0 else inner_r
        pts.append(f"{cx + r * math.cos(ang):.2f},{cy + r * math.sin(ang):.2f}")
    return " ".join(pts)


def _flag_svg(lang: str, clip_id: str, opacity: str) -> str:
    # 22x15 bayrak kutusu: x=18, y=13.5
    if lang == "en":
        content = (
            '<rect x="18" y="13.5" width="22" height="15" fill="#012169"/>'
            '<path d="M18,13.5 L40,28.5 M40,13.5 L18,28.5" stroke="#FFFFFF" stroke-width="3.2"/>'
            '<path d="M18,13.5 L40,28.5 M40,13.5 L18,28.5" stroke="#C8102E" stroke-width="1.6"/>'
            '<path d="M29,13.5 L29,28.5 M18,21 L40,21" stroke="#FFFFFF" stroke-width="4.6"/>'
            '<path d="M29,13.5 L29,28.5 M18,21 L40,21" stroke="#C8102E" stroke-width="2.6"/>'
        )
    elif lang == "tr":
        star = _star_points(32.8, 21.0, 2.35, 0.92, rot_deg=-18.0)
        content = (
            '<rect x="18" y="13.5" width="22" height="15" fill="#E30A17"/>'
            '<circle cx="26.4" cy="21.0" r="4.3" fill="#FFFFFF"/>'
            '<circle cx="27.6" cy="21.0" r="3.45" fill="#E30A17"/>'
            f'<polygon points="{star}" fill="#FFFFFF"/>'
        )
    else:
        big = _star_points(22.6, 17.8, 2.55, 1.0, rot_deg=-90.0)
        smalls = [
            _star_points(26.8, 15.6, 0.95, 0.38, rot_deg=-65.0),
            _star_points(28.2, 17.4, 0.95, 0.38, rot_deg=-40.0),
            _star_points(28.2, 19.8, 0.95, 0.38, rot_deg=-85.0),
            _star_points(26.8, 21.5, 0.95, 0.38, rot_deg=-55.0),
        ]
        small_els = "".join(f'<polygon points="{p}" fill="#FFDE00"/>' for p in smalls)
        content = (
            '<rect x="18" y="13.5" width="22" height="15" fill="#DE2910"/>'
            f'<polygon points="{big}" fill="#FFDE00"/>'
            f"{small_els}"
        )

    return (
        f'<g clip-path="url(#{clip_id})" opacity="{opacity}">{content}</g>'
        f'<rect x="18" y="13.5" width="22" height="15" rx="3" fill="none" stroke="rgba(255,255,255,0.28)" stroke-width="0.9"/>'
    )


def generate_tab_svgs() -> list[Path]:
    TABS_DIR.mkdir(parents=True, exist_ok=True)
    tabs = [
        ("en", "English"),
        ("tr", "Türkçe"),
        ("zh", "简体中文"),
    ]
    written: list[Path] = []
    font_stack = (
        "Segoe UI, -apple-system, BlinkMacSystemFont, PingFang SC, Microsoft YaHei, "
        "Noto Sans CJK SC, Noto Sans, Arial, sans-serif"
    )
    for code, label in tabs:
        for state in ("active", "idle"):
            is_active = state == "active"
            grad_id = f"bg_{code}_{state}"
            clip_id = f"flag_clip_{code}_{state}"
            bg_fill = f"url(#{grad_id})" if is_active else "#151B27"
            border_col = "#E6B84C" if is_active else "#303B50"
            border_w = "1.6" if is_active else "1.2"
            text_col = "#F7D677" if is_active else "#C5CFE0"
            text_w = "700" if is_active else "600"
            flag_op = "1" if is_active else "0.9"
            indicator = (
                '<rect x="18" y="36.2" width="128" height="3.2" rx="1.6" fill="#F3CA63"/>'
                if is_active
                else ""
            )
            grad_def = (
                f'<linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">'
                '<stop offset="0%" stop-color="#312614"/>'
                '<stop offset="100%" stop-color="#19140B"/>'
                "</linearGradient>"
                if is_active
                else ""
            )
            svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" width="164" height="42" viewBox="0 0 164 42" role="img" '
                f'aria-label="{label}">'
                "<defs>"
                f"{grad_def}"
                f'<clipPath id="{clip_id}"><rect x="18" y="13.5" width="22" height="15" rx="3"/></clipPath>'
                "</defs>"
                f'<rect x="1" y="1" width="162" height="40" rx="10" fill="{bg_fill}" stroke="{border_col}" stroke-width="{border_w}"/>'
                f"{indicator}"
                f"{_flag_svg(code, clip_id, flag_op)}"
                f'<text x="99" y="26.2" text-anchor="middle" fill="{text_col}" font-family="{font_stack}" '
                f'font-size="14" font-weight="{text_w}">{label}</text>'
                "</svg>\n"
            )
            out_path = TABS_DIR / f"{code}_{state}.svg"
            out_path.write_text(svg, encoding="utf-8")
            written.append(out_path)
    return written


def _load_shared_market(cache_dir: Path) -> tuple[str, list[dict[str, str]], CurrencyRates, list[EconomyQuote]]:
    fallback_rates = CurrencyRates(
        league="Conquerors of Wraeclast",
        exalted_per_divine=211.0,
        exalted_per_chaos=6.74,
        currency_to_exalted={"exalted": 1.0, "divine": 211.0, "chaos": 6.74},
    )
    fallback_quotes = [
        EconomyQuote(
            name=n,
            base_type=n,
            category=c,
            exalted_value=v,
            divine_value=round(v / 211.0, 4),
            chaos_value=round(v / 6.74, 4),
            change_7d=chg,
            sparkline=[max(0.1, v * 0.8), max(0.1, v * 0.9), v],
            volume_exalted=vol,
        )
        for n, c, v, chg, vol in [
            ("Mirror of Kalandra", "Currency", 178717.0, 283.0, 30024456.0),
            ("Hinekora's Lock", "Currency", 49163.0, 599.0, 35397360.0),
            ("Azmeri Reliquary Key", "Fragments", 18336.0, 473.0, 348382.0),
            ("Aldur's Legacy", "Runes", 9073.0, 439.0, 27736161.0),
            ("Omen of Light", "Abyss", 1787.0, 255.0, 46057158.0),
            ("Omen of Abyssal Echoes", "Ritual", 550.8, 416.0, 34138060.0),
            ("Ancient Jawbone", "Abyss", 526.5, 138.0, 10744034.0),
            ("Omen of Whittling", "Ritual", 479.0, -25.0, 32175768.0),
            ("Divine Orb", "Currency", 211.0, 12.0, 12500000.0),
            ("Perfect Iron Rune", "Runes", 178.3, 18.0, 2400000.0),
            ("Omen of Greater Exaltation", "Ritual", 7.93, 6.2, 185000.0),
            ("Greater Iron Rune", "Runes", 8.75, 11.4, 920000.0),
            ("Adept Rune", "Runes", 6.34, 48.2, 415000.0),
            ("Chaos Orb", "Currency", 6.74, -5.0, 56439319.0),
            ("Perfect Essence of Haste", "Essences", 4.82, 9.1, 310000.0),
            ("Vaal Orb", "Currency", 1.92, 29.0, 1112000.0),
            ("Blacksmith's Whetstone", "Currency", 1.38, 196.0, 985000.0),
            ("Artificer's Orb", "Currency", 1.19, 15.0, 595000.0),
            ("Exalted Orb", "Currency", 1.0, 0.0, 74762729.0),
        ]
    ]
    econ = EconomyClient(cache_dir=cache_dir)
    try:
        active = econ.resolve_league("auto")
        live_rates = econ.get_rates(active)
        quotes = econ.search_market(active, "", "ALL")[:40]
        leagues = econ.get_leagues()
        if live_rates.exalted_per_divine > 0 and quotes:
            return active, leagues, live_rates, quotes
    except Exception:
        pass
    finally:
        econ.close()
    return "Conquerors of Wraeclast", [{"id": "Conquerors of Wraeclast", "name": "Conquerors of Wraeclast"}], fallback_rates, fallback_quotes


def capture_screenshots_for_language(
    app: QApplication,
    lang: str,
    tmp_cache: Path,
    active_league: str,
    leagues: list[dict[str, str]],
    rates: CurrencyRates,
    market_quotes: list[EconomyQuote],
) -> list[Path]:
    set_language(lang)
    out_dir = IMAGES_DIR / lang
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    matcher = StatMatcher(cache_dir=tmp_cache)
    div_rate = rates.exalted_per_divine if rates.exalted_per_divine > 0 else 211.0
    chaos_rate = rates.exalted_per_chaos if rates.exalted_per_chaos > 0 else 6.74

    # 1. Rare Bow Overlay
    bow = parse_item_text(SAMPLE_RARE_BOW)
    rows = matcher.build_filter_rows(bow, min_roll_ratio=0.85)
    payload = matcher.build_trade_query(bow, rows)
    ctx_rare = PriceCheckContext(
        item=bow,
        league=active_league,
        rates=rates,
        filter_rows=rows,
        trade_url=build_trade_site_url(active_league, payload),
        mode="trade_rare",
    )
    trade_res_bow = TradeSearchResult(
        query_id="TEST123",
        total=18,
        trade_url=ctx_rare.trade_url,
        listings=[
            TradeListing(
                listing_id="1",
                seller="ExileMerchant",
                indexed="",
                age_text=format_duration_short(4 / 60, lang=lang),
                original_amount=145,
                original_currency="exalted",
                exalted_value=145.0,
                divine_value=round(145.0 / div_rate, 2),
                sale_type="securable",
                gold_fee=210,
                item_name="Vortex Song (Gemini Bow)",
                item_level=81,
                seller_url=ctx_rare.trade_url,
                hideout_token="demo_ho_1",
                note="~b/o 145 exalted",
                parsed_item=ParsedItem(
                    raw_text="",
                    item_class="Bows",
                    rarity="Rare",
                    name="Fate Weaver",
                    base_type="Gemini Bow",
                    item_level=81,
                    rune_sockets=2,
                    req_level=72,
                    req_dex=168,
                    weapon=WeaponStats(phys_dps=218.4, ele_dps=142.6, total_dps=361.0, aps=1.42, crit_chance=7.2),
                    display_properties=[
                        ("Bow", []),
                        ("Physical Damage", [("128-194", 1)]),
                        ("Elemental Damage", [("18-52", 4), ("4-86", 6)]),
                        ("Critical Hit Chance", [("7.20%", 1)]),
                        ("Attacks per Second", [("1.42", 0)]),
                    ],
                    mods=[
                        ItemMod(raw_text="Adds 1 to 40 Lightning Damage", clean_text="Adds 1 to 40 Lightning Damage", origin=ModOrigin.RUNE),
                        ItemMod(raw_text="Bow Attacks fire an additional Arrow", clean_text="Bow Attacks fire an additional Arrow", origin=ModOrigin.IMPLICIT),
                        ItemMod(raw_text="142% increased Physical Damage", clean_text="142% increased Physical Damage", origin=ModOrigin.FRACTURED, tier=2, affix_type="prefix"),
                        ItemMod(raw_text="+24% to Attack Speed", clean_text="+24% to Attack Speed", origin=ModOrigin.EXPLICIT, tier=1, affix_type="suffix"),
                        ItemMod(raw_text="+36% to Critical Damage Bonus", clean_text="+36% to Critical Damage Bonus", origin=ModOrigin.DESECRATED, tier=2, affix_type="suffix"),
                    ],
                    note="~b/o 145 exalted",
                ),
            ),
            TradeListing(
                listing_id="2",
                seller="WraeclastBowCraft",
                indexed="",
                age_text=format_duration_short(18 / 60, lang=lang),
                original_amount=1,
                original_currency="divine",
                exalted_value=round(div_rate, 1),
                divine_value=1.0,
                sale_type="securable",
                gold_fee=340,
                hideout_token="demo_ho_2",
                seller_url=ctx_rare.trade_url,
            ),
            TradeListing(
                listing_id="3",
                seller="AtlasRunner",
                indexed="",
                age_text=format_duration_short(1.0, lang=lang),
                original_amount=245,
                original_currency="exalted",
                exalted_value=245.0,
                divine_value=round(245.0 / div_rate, 2),
                sale_type="whisper",
                whisper_text="@AtlasRunner Hi, would like to buy Vortex Song for 245 exalted",
                seller_url=ctx_rare.trade_url,
            ),
        ],
        unique_seller_count=3,
        min_exalted=145.0,
        median_exalted=round(div_rate, 1),
        max_exalted=245.0,
        suggested_exalted=round(div_rate, 0),
    )

    overlay = OverlayWindow()
    overlay.set_context(ctx_rare)
    overlay.set_trade_result(trade_res_bow)
    overlay.show()
    app.processEvents()
    app.processEvents()
    p = out_dir / "overlay_rare.png"
    overlay.grab().save(str(p))
    saved.append(p)

    # 1b. Hover Item Preview Popup screenshot
    preview_popup = ItemPreviewPopup()
    preview_popup.set_listing(trade_res_bow.listings[0])
    preview_popup.adjustSize()
    preview_popup.show()
    app.processEvents()
    app.processEvents()
    p_prev = out_dir / "item_preview_popup.png"
    preview_popup.grab().save(str(p_prev))
    saved.append(p_prev)
    preview_popup.close()

    # 2. Self-Listing Comparison Overlay
    bow_listed = parse_item_text(SAMPLE_RARE_BOW + "\n--------\nNote: ~price 95 exalted\n")
    ctx_listed = PriceCheckContext(
        item=bow_listed,
        league=active_league,
        rates=rates,
        filter_rows=matcher.build_filter_rows(bow_listed, min_roll_ratio=0.85),
        trade_url=ctx_rare.trade_url,
        mode="trade_rare",
    )
    overlay.set_context(ctx_listed)
    overlay.set_trade_result(trade_res_bow)
    overlay.show()
    app.processEvents()
    app.processEvents()
    p = out_dir / "overlay_shop_compare.png"
    overlay.grab().save(str(p))
    saved.append(p)

    # 3. Economy Rune Stack Overlay
    rune = parse_item_text(SAMPLE_ADEPT_RUNE)
    rune_quote = next((q for q in market_quotes if q.name == "Adept Rune"), None) or EconomyQuote(
        name="Adept Rune",
        base_type="Adept Rune",
        category="Runes",
        exalted_value=6.34,
        divine_value=round(6.34 / div_rate, 4),
        chaos_value=round(6.34 / chaos_rate, 2),
        change_7d=48.2,
        sparkline=[3.9, 4.1, 4.4, 4.8, 5.2, 5.9, 6.34],
        source=rates.source or "poe.ninja",
    )
    ctx_rune = PriceCheckContext(
        item=rune,
        league=active_league,
        rates=rates,
        economy_quote=rune_quote,
        trade_url=f"https://www.pathofexile.com/trade2/search/poe2/{active_league}",
        mode="economy",
    )
    overlay.set_context(ctx_rune)
    overlay.show()
    app.processEvents()
    app.processEvents()
    p = out_dir / "overlay_rune.png"
    overlay.grab().save(str(p))
    saved.append(p)

    # 4. Magic Waystone Overlay
    waystone = parse_item_text(SAMPLE_MAGIC_WAYSTONE)
    ctx_ws = PriceCheckContext(
        item=waystone,
        league=active_league,
        rates=rates,
        filter_rows=matcher.build_filter_rows(waystone),
        trade_url=f"https://www.pathofexile.com/trade2/search/poe2/{active_league}",
        mode="trade_rare",
    )
    trade_res_ws = TradeSearchResult(
        query_id="W123",
        total=84,
        trade_url=ctx_ws.trade_url,
        listings=[
            TradeListing(
                listing_id="w1",
                seller="MapperA",
                indexed="",
                age_text=format_duration_short(3 / 60, lang=lang),
                original_amount=1,
                original_currency="exalted",
                exalted_value=1.0,
                divine_value=round(1.0 / div_rate, 4),
                sale_type="securable",
            ),
            TradeListing(
                listing_id="w2",
                seller="MapperB",
                indexed="",
                age_text=format_duration_short(8 / 60, lang=lang),
                original_amount=2,
                original_currency="exalted",
                exalted_value=2.0,
                divine_value=round(2.0 / div_rate, 4),
                sale_type="securable",
            ),
        ],
        unique_seller_count=2,
        min_exalted=1.0,
        median_exalted=1.5,
        max_exalted=2.0,
        suggested_exalted=1.0,
    )
    overlay.set_context(ctx_ws)
    overlay.set_trade_result(trade_res_ws)
    overlay.show()
    app.processEvents()
    app.processEvents()
    p = out_dir / "overlay_waystone.png"
    overlay.grab().save(str(p))
    saved.append(p)
    overlay.close()

    # 5. Dashboard - Market Explorer
    cfg = AppConfig(language=lang, account_name="Akin#1234", dashboard_overlay_mode=True)
    dash = DashboardWindow(cfg)
    dash.resize(1120, 740)
    dash.set_leagues(leagues, active_league)
    dash.set_rates_header(rates)
    dash.set_market_rows(market_quotes)
    dash.tabs.setCurrentIndex(0)
    dash.show()
    app.processEvents()
    app.processEvents()
    p = out_dir / "dashboard_market.png"
    dash.grab().save(str(p))
    saved.append(p)

    # 6. Dashboard - My Shop (Localized verdicts + duration strings + sell speed hints)
    shop_res = ShopScanResult(
        account_name="Akin#1234",
        league=active_league,
        total_listed=6,
        tabs=["thx", "6"],
        items=[
            ShopItemAudit(
                listing_id="i1",
                tab_name="thx",
                item=bow_listed,
                listed_amount=95,
                listed_currency="exalted",
                listed_exalted=95.0,
                age_hours=2.0,
                age_text=format_duration_short(2.0, lang=lang),
                market_exalted=195.8,
                market_source="trade2",
                diff_pct=-51.5,
                verdict="very_low",
                verdict_label=shop_verdict_label("very_low", lang=lang),
                suggested_exalted=196.0,
            ),
            ShopItemAudit(
                listing_id="i2",
                tab_name="thx",
                item=parse_item_text("Item Class: Rings\nRarity: Rare\nEmpyrean Loop\nSapphire Ring\n--------\nItem Level: 79\n--------\n+92 to maximum Life\n"),
                listed_amount=35,
                listed_currency="exalted",
                listed_exalted=35.0,
                age_hours=6.0,
                age_text=format_duration_short(6.0, lang=lang),
                market_exalted=45.0,
                market_source="trade2",
                diff_pct=-22.2,
                verdict="low",
                verdict_label=shop_verdict_label("low", lang=lang),
                suggested_exalted=45.0,
            ),
            ShopItemAudit(
                listing_id="i3",
                tab_name="thx",
                item=parse_item_text("Item Class: Body Armours\nRarity: Unique\nTemporalis\nSilk Robe\n--------\nItem Level: 82\n"),
                listed_amount=1,
                listed_currency="divine",
                listed_exalted=195.8,
                age_hours=10.0,
                age_text=format_duration_short(10.0, lang=lang),
                market_exalted=190.0,
                market_source="poe.ninja",
                diff_pct=3.1,
                verdict="fair",
                verdict_label=shop_verdict_label("fair", lang=lang),
                suggested_exalted=190.0,
            ),
            ShopItemAudit(
                listing_id="i4",
                tab_name="6",
                item=parse_item_text("Item Class: Quarterstaves\nRarity: Rare\nTempest Pillar\nGothic Quarterstaff\n--------\nItem Level: 81\n"),
                listed_amount=80,
                listed_currency="exalted",
                listed_exalted=80.0,
                age_hours=14.0,
                age_text=format_duration_short(14.0, lang=lang),
                market_exalted=62.0,
                market_source="trade2",
                diff_pct=29.0,
                verdict="high",
                verdict_label=shop_verdict_label("high", lang=lang),
                suggested_exalted=62.0,
            ),
            ShopItemAudit(
                listing_id="i5",
                tab_name="6",
                item=parse_item_text("Item Class: Body Armours\nRarity: Rare\nKraken Shell\nVaal Regalia\n--------\nItem Level: 80\n"),
                listed_amount=120,
                listed_currency="exalted",
                listed_exalted=120.0,
                age_hours=72.0,
                age_text=format_duration_short(72.0, lang=lang),
                market_exalted=55.0,
                market_source="trade2",
                diff_pct=118.2,
                verdict="very_high",
                verdict_label=shop_verdict_label("very_high", lang=lang),
                suggested_exalted=55.0,
                stale=True,
            ),
            ShopItemAudit(
                listing_id="i6",
                tab_name="6",
                item=parse_item_text("Item Class: Spears\nRarity: Rare\nGale Lance\nSpiked Spear\n--------\nItem Level: 77\n"),
                listed_amount=25,
                listed_currency="exalted",
                listed_exalted=25.0,
                age_hours=3.0,
                age_text=format_duration_short(3.0, lang=lang),
                verdict="pending",
                verdict_label=shop_verdict_label("pending", lang=lang),
            ),
        ],
        sold_events=[
            SoldShopEvent(
                listing_id="sold1",
                title="Adept Rune",
                tab_name="thx",
                listed_exalted=4.0,
                listed_raw="4 exalted",
                first_seen="2026-12-15T18:00:00Z",
                sold_detected_at="2026-12-15T18:06:00Z",
                duration_hours=0.1,
                duration_text=format_duration_short(0.1, lang=lang),
                speed_hint=_sell_speed_hint(0.1),
            ),
            SoldShopEvent(
                listing_id="sold2",
                title="Gale Band (Sapphire Ring)",
                tab_name="thx",
                listed_exalted=65.0,
                listed_raw="65 exalted",
                first_seen="2026-12-15T10:00:00Z",
                sold_detected_at="2026-12-15T14:30:00Z",
                duration_hours=4.5,
                duration_text=format_duration_short(4.5, lang=lang),
                speed_hint=_sell_speed_hint(4.5),
            ),
        ],
    )
    dash.set_shop_result(shop_res)
    dash.open_shop_tab()
    app.processEvents()
    app.processEvents()
    p = out_dir / "dashboard_shop.png"
    dash.grab().save(str(p))
    saved.append(p)

    # 7. Dashboard - Upgrade Finder
    sword = parse_item_text(SAMPLE_LEVELING_SWORD)
    armour = parse_item_text(SAMPLE_RARE_BODY_ARMOUR)
    ring = parse_item_text(
        "Item Class: Rings\nRarity: Rare\nGale Band\nSapphire Ring\n--------\n"
        "Requirements:\nLevel: 30\n--------\nItem Level: 34\n"
        "+48 to maximum Life\n+26% to Fire Resistance\n+24% to Cold Resistance\n"
    )
    dash.set_equipped_gear(
        {"Silah (Ana El)": sword, "Zırh": armour, "Yüzük 1": ring},
        selected_slot="Silah (Ana El)",
    )
    dash.upg_max_lvl_spin.setValue(40)
    dash.upg_budget_spin.setValue(25.0)

    dummy_econ = EconomyClient(cache_dir=tmp_cache)
    dummy_trade = Trade2Client()
    try:
        finder = UpgradeFinder(cfg, dummy_econ, matcher, dummy_trade)
        dash.set_item_name_catalog(matcher.all_item_names())
        upg_rows = finder.build_upgrade_filter_rows(sword, min_gain_pct=10.0)
        suggestions = matcher.suggest_base_names_for_item(sword)
        dash.set_upgrade_item_context(sword, upg_rows, suggested_names=suggestions)
        dash.upg_name_combo.setCurrentText("Flourished Longsword")
        mock_listings = [
            TradeListing(
                listing_id="u1",
                seller="BladeMaster",
                indexed="",
                age_text=format_duration_short(9 / 60, lang=lang),
                original_amount=15,
                original_currency="exalted",
                exalted_value=15.0,
                divine_value=round(15.0 / div_rate, 3),
                sale_type="securable",
                item_name="Viper Edge (Broad Greatsword)",
                item_level=42,
                seller_url=f"https://www.pathofexile.com/trade2/search/poe2/{active_league}",
                parsed_item=parse_trade_api_item({
                    "name": "Viper Edge",
                    "typeLine": "Broad Greatsword",
                    "baseType": "Broad Greatsword",
                    "frameType": 2,
                    "ilvl": 42,
                    "properties": [
                        {"name": "Two Handed Sword"},
                        {"name": "Physical Damage", "values": [["152-206", 1]]},
                        {"name": "Elemental Damage", "values": [["24-38", 4]]},
                        {"name": "Critical Hit Chance", "values": [["6.10%", 1]]},
                        {"name": "Attacks per Second", "values": [["1.28", 1]]},
                    ],
                    "requirements": [{"name": "Level", "values": [["38", 0]]}],
                    "explicitMods": ["118% increased Physical Damage", "+55 to maximum Life", "+22% to Fire Resistance"],
                }),
            ),
            TradeListing(
                listing_id="u2",
                seller="ForgeMerchant",
                indexed="",
                age_text=format_duration_short(22 / 60, lang=lang),
                original_amount=8,
                original_currency="exalted",
                exalted_value=8.0,
                divine_value=round(8.0 / div_rate, 3),
                sale_type="securable",
                item_name="Storm Cleaver (Flourished Longsword)",
                item_level=39,
                seller_url=f"https://www.pathofexile.com/trade2/search/poe2/{active_league}",
                parsed_item=parse_trade_api_item({
                    "name": "Storm Cleaver",
                    "typeLine": "Flourished Longsword",
                    "baseType": "Flourished Longsword",
                    "frameType": 2,
                    "ilvl": 39,
                    "properties": [
                        {"name": "Two Handed Sword"},
                        {"name": "Physical Damage", "values": [["130-175", 1]]},
                        {"name": "Critical Hit Chance", "values": [["5.50%", 1]]},
                        {"name": "Attacks per Second", "values": [["1.46", 1]]},
                    ],
                    "requirements": [{"name": "Level", "values": [["35", 0]]}],
                    "explicitMods": ["94% increased Physical Damage", "+34 to maximum Life"],
                }),
            ),
            TradeListing(
                listing_id="u3",
                seller="AtlasLeveler",
                indexed="",
                age_text=format_duration_short(1.0, lang=lang),
                original_amount=4,
                original_currency="exalted",
                exalted_value=4.0,
                divine_value=round(4.0 / div_rate, 3),
                sale_type="whisper",
                item_name="Blight Blade (Flourished Longsword)",
                item_level=36,
                seller_url=f"https://www.pathofexile.com/trade2/search/poe2/{active_league}",
                parsed_item=parse_trade_api_item({
                    "name": "Blight Blade",
                    "typeLine": "Flourished Longsword",
                    "baseType": "Flourished Longsword",
                    "frameType": 2,
                    "ilvl": 36,
                    "properties": [
                        {"name": "Two Handed Sword"},
                        {"name": "Physical Damage", "values": [["120-162", 1]]},
                        {"name": "Critical Hit Chance", "values": [["5.00%", 1]]},
                        {"name": "Attacks per Second", "values": [["1.40", 1]]},
                    ],
                    "requirements": [{"name": "Level", "values": [["33", 0]]}],
                    "explicitMods": ["79% increased Physical Damage"],
                }),
            ),
        ]
        cands = [finder.compare_candidate(sword, lst, primary_metric="auto") for lst in mock_listings]
    finally:
        dummy_econ.close()
        dummy_trade.close()

    upg_res = UpgradeSearchResult(
        current_item=sword,
        league=active_league,
        query_id="UPGDEMO",
        total=27,
        trade_url=build_trade_site_url(active_league, {"query": {"status": {"option": "securable"}}}),
        candidates=cands,
    )
    dash.set_upgrade_result(upg_res)
    dash.open_upgrade_tab()
    app.processEvents()
    app.processEvents()
    p = out_dir / "dashboard_upgrade.png"
    dash.grab().save(str(p))
    saved.append(p)

    # 8. Dashboard - Craft Advisor
    craft_quotes = [
        EconomyQuote(
            name=n,
            base_type=n,
            category=c,
            exalted_value=v,
            divine_value=round(v / div_rate, 4),
            chaos_value=round(v / chaos_rate, 4),
        )
        for n, c, v in [
            ("Blacksmith's Whetstone", "Currency", 1.38),
            ("Artificer's Orb", "Currency", 1.29),
            ("Greater Iron Rune", "Runes", 8.75),
            ("Perfect Iron Rune", "Runes", 178.3),
            ("Exalted Orb", "Currency", 1.0),
            ("Greater Exalted Orb", "Currency", 12.73),
            ("Perfect Exalted Orb", "Currency", 273.4),
            ("Omen of Greater Exaltation", "Ritual", 7.93),
            ("Omen of Sinistral Exaltation", "Ritual", 6.87),
            ("Omen of Abyssal Echoes", "Ritual", 566.7),
            ("Omen of Light", "Ritual", 1940.4),
            ("Perfect Essence of Haste", "Essences", 4.82),
            ("Chaos Orb", "Currency", 7.21),
            ("Omen of Whittling", "Ritual", 507.2),
            ("Vaal Orb", "Currency", 1.92),
        ]
    ]
    desec_sword = parse_item_text(SAMPLE_DESECRATED_SWORD)
    craft_plan = CraftAdvisor().build_craft_plan(
        desec_sword,
        league=active_league,
        quotes=craft_quotes,
        rates=rates,
    )
    dash.set_craft_plan(craft_plan)
    dash.open_craft_tab()
    app.processEvents()
    app.processEvents()
    dash._on_craft_row_clicked(0, 0)
    app.processEvents()
    p = out_dir / "dashboard_craft.png"
    dash.grab().save(str(p))
    saved.append(p)

    # 9. Dashboard - Settings
    dash.tabs.setCurrentIndex(6)
    app.processEvents()
    app.processEvents()
    p = out_dir / "dashboard_settings.png"
    dash.grab().save(str(p))
    saved.append(p)
    dash.close()

    # 10. Floating Mini Bar (Ingame Dock)
    dock = IngameDockWidget(hotkey_label="F9")
    dock.retranslate_ui()
    dock.resize(dock.sizeHint())
    dock.show()
    app.processEvents()
    app.processEvents()
    p = out_dir / "ingame_dock.png"
    dock.grab().save(str(p))
    saved.append(p)
    dock.close()

    return saved


def render_tabs_verification_sheet(out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = QImage(540, 120, QImage.Format.Format_ARGB32)
    img.fill(QColor("#0D1117"))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    for row_idx, suffix in enumerate(("active", "idle")):
        for col_idx, code in enumerate(("en", "tr", "zh")):
            svg_path = TABS_DIR / f"{code}_{suffix}.svg"
            renderer = QSvgRenderer(str(svg_path))
            x = 16 + col_idx * 172
            y = 14 + row_idx * 50
            renderer.render(painter, QRectF(x, y, 164, 42))
    painter.end()
    img.save(str(out_path))


def main() -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_QSS)

    cache_dir = ROOT / ".pytest_cache" / "readme_assets_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    tabs = generate_tab_svgs()
    print(f"Generated {len(tabs)} SVG tabs in {TABS_DIR}")

    active_league, leagues, rates, quotes = _load_shared_market(cache_dir)
    print(f"Market source: {rates.source}, league={active_league}, 1 Div={rates.exalted_per_divine} Ex, rows={len(quotes)}")

    total_imgs = 0
    try:
        for lang in ("tr", "en", "zh"):
            imgs = capture_screenshots_for_language(app, lang, cache_dir, active_league, leagues, rates, quotes)
            total_imgs += len(imgs)
            print(f"[{lang}] Captured {len(imgs)} screenshots in {IMAGES_DIR / lang}")
    finally:
        set_language("tr")

    sheet_path = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ca523889-718d-48fe-929e-f06a9b1f1e25/scratch/tabs_preview.png")
    render_tabs_verification_sheet(sheet_path)
    print(f"Total screenshots generated: {total_imgs}. Tabs preview sheet: {sheet_path}")


if __name__ == "__main__":
    main()

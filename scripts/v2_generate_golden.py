#!/usr/bin/env python3
"""Generate deterministic golden oracle JSON fixtures from v1.47.0 Python modules for Rust/TS parity tests."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poe2_exalt_overlay.ascendancy import AscendancySearchOptions, assess_trial_item, build_ascendancy_trade_query
from poe2_exalt_overlay.build_profile import (
    BuildProfile,
    aggregate_equipped_profile,
    evaluate_item_against_build,
    import_pob2_code,
)
from poe2_exalt_overlay.client_log import ClientLogTailer, parse_log_line
from poe2_exalt_overlay.client_normalizer import detect_poe2_item_lang, normalize_poe2_clipboard_text
from poe2_exalt_overlay.dump_triage import triage_items
from poe2_exalt_overlay.economy_client import EconomyClient
from poe2_exalt_overlay.exchange_calc import (
    best_conversion_route,
    compute_flip_radar,
    compute_manual_ange_flip,
)
from poe2_exalt_overlay.filter_patcher import build_filter_patch_block, strip_patch_block
from poe2_exalt_overlay.i18n import set_language
from poe2_exalt_overlay.item_grader import grade_item
from poe2_exalt_overlay.item_parser import parse_item_text, parse_trade_api_item
from poe2_exalt_overlay.models import (
    CurrencyRates,
    EconomyQuote,
    ItemMod,
    ModOrigin,
    ParsedItem,
    SoldShopEvent,
    TradeListing,
)
from poe2_exalt_overlay.regex_builder import analyze_waystone_mods, build_stash_regex
from poe2_exalt_overlay.samples import (
    SAMPLE_ADEPT_RUNE,
    SAMPLE_DESECRATED_SWORD,
    SAMPLE_DIVINE_ORB,
    SAMPLE_LEVELING_SWORD,
    SAMPLE_MAGIC_WAYSTONE,
    SAMPLE_RARE_BODY_ARMOUR,
    SAMPLE_RARE_BOW,
    SAMPLE_UNIDENTIFIED_UNIQUE,
    SAMPLE_UNIQUE_WEAPON,
)
from poe2_exalt_overlay.shop_tracker import (
    ShopItemAudit,
    build_reprice_ladder,
    compute_profit_ledger,
    item_content_fingerprint,
)
from poe2_exalt_overlay.smart_search_presets import (
    apply_extra_filters_to_payload,
    extract_unique_stat_options,
    get_smart_presets,
    load_item_catalog_suggester,
    strip_suggestion_suffix,
)
from poe2_exalt_overlay.stat_matcher import (
    StatMatcher,
    build_seller_trade_url,
    build_trade_site_url,
    to_live_trade_url,
)
from poe2_exalt_overlay.tr_item_normalizer import is_poe2_item_text
from poe2_exalt_overlay.ui.live_search_window import (
    LiveSearchFilterSpec,
    LiveStatFilterSpec,
    build_live_search_payload,
    format_payload_conditions,
)
from poe2_exalt_overlay.ui.overlay_window import compute_comparison_bounds
from poe2_exalt_overlay.ui.sparkline import reconstruct_price_history

OUT_DIR = ROOT / "tests" / "golden"


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, ModOrigin):
        return obj.value
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _json_safe(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(x) for x in obj]
    if isinstance(obj, set):
        return sorted(_json_safe(x) for x in obj)
    return obj


def _write_json(name: str, data: Any) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    path.write_text(json.dumps(_json_safe(data), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {path} ({path.stat().st_size:,} bytes)")


USER_TR_MAGIC_ARMOUR = """Eşya Sınıfı: Gövde Zırhı
Nadirlik: Büyülü
Mors Kalınlaştırılmış Kolezyum Zırhı
--------
Zırh: 727 (augmented)
--------
Gerektirdiği: Seviye 54, 86 Kuv
--------
Eşya Seviyesi: 57
--------
{ Yerleşik Değiştirici }
Cannot be Light Stunned
--------
{ Ön Ek Değiştirici "Kalınlaştırılmış" (Kademe: 4) — Zırh }
%74(68-79) zırh artışı
{ Son Ek Değiştirici "Mors" (Kademe: 4) — Elemental, Soğuk, Direnç }
Soğuk Direncine %+26(26-30)"""

TR_PLAIN_CORRUPTED = """Eşya Sınıfı: Gövde Zırhı
Nadirlik: Normal
Kolezyum Zırhı
--------
Zırh: 418
--------
Gerektirdiği: Seviye 54, 86 Kuv
--------
Eşya Seviyesi: 60
--------
Bozulmuş"""

DE_ITEM = """Gegenstandsklasse: Körperrüstungen
Seltenheit: Selten
Sturmhaut
--------
Rüstung: 812 (erhöht)
--------
Erfordert: Stufe 60, 102 Stärke
--------
Gegenstandsstufe: 72
--------
Verderbt"""

RU_ITEM = """Класс предмета: Нательные доспехи
Редкость: Волшебный
--------
Броня: 450
--------
Требуется: Уровень 42, 70 Сила
--------
Уровень предмета: 50"""

JP_ITEM = """アイテムクラス：ボディアーマー
レアリティ：レア
--------
アーマー：620
--------
装備条件：レベル 55、筋力 90
--------
アイテムレベル：68"""

FR_ITEM = """Classe d'objet : Armures corporelles
Rareté : Rare
--------
Armure : 510
--------
Requiert : Niveau 48, 76 Force
--------
Niveau de l'objet : 55"""

ES_ITEM = """Clase de objeto: Armaduras corporales
Rareza: Raro
--------
Armadura: 490
--------
Requiere: Nivel 44, 70 Fuerza
--------
Nivel de objeto: 52"""

PT_ITEM = """Classe do Item: Armaduras Corporais
Raridade: Raro
--------
Armadura: 470
--------
Requer: Nível 40, 65 Força
--------
Nível do Item: 49"""

KR_ITEM = """아이템 종류: 갑옷
아이템 희귀도: 희귀
--------
방어도: 530
--------
요구사항: 레벨 50, 힘 80
--------
아이템 레벨: 58"""

TW_ITEM = """物品種類: 胸甲
稀有度: 稀有
--------
護甲: 560
--------
需求: 等級 52, 82 力量
--------
物品等級: 60"""

TH_ITEM = """ชนิดไอเทม: เสื้อเกราะ
ความหายาก: แรร์
--------
เกราะ: 500
--------
ต้องการ: เลเวล 46, Str 72
--------
เลเวลไอเทม: 54"""

SAMPLE_FRACTIONAL_NOTE = """Item Class: One Hand Swords
Rarity: Rare
Grim Edge
Broad Sword
--------
Quality: +10% (augmented)
Physical Damage: 40-70 (augmented)
Critical Hit Chance: 6.50%
Attacks per Second: 1.50
--------
Requirements:
Level: 30
--------
Item Level: 35
--------
+20 to maximum Life
--------
Note: ~price 10/4 exalted"""

SAMPLE_BARYA = """Item Class: Trial Coins
Rarity: Currency
Djinn Barya
--------
Area Level: 60
Number of Trials: 3
--------
Item Level: 60"""

SAMPLE_ULTIMATUM = """Item Class: Inscribed Ultimatum
Rarity: Currency
Inscribed Ultimatum
--------
Area Level: 75
Number of Trials: 10
--------
Reward: 2x Divine Orb
Sacrifice: 1x Divine Orb
--------
Item Level: 75"""

SAMPLE_POE2DB_CURRENCY_HTML = """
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
</tbody></table>
"""

SAMPLE_POE2DB_RUNES_HTML = """
<table><tbody>
  <tr>
    <td><div class="d-flex"><a href="Economy_adept-rune"><img src="https://web.poecdn.com/adept.png"/>Adept Rune</a></div></td>
    <td>1.5 <a href="Economy_chaos"><img/></a> <i class="fa-solid"></i> 1 <a href="Economy_adept-rune"><img/></a></td>
    <td><svg width="60" height="22"><path d="M 0 21 L 30 14 L 60 3"/></svg> <span>+48%</span></td>
    <td><div class="text-end">4,200 <img/></div></td>
  </tr>
</tbody></table>
"""


def generate_parser_golden() -> None:
    texts = {
        "rare_bow": SAMPLE_RARE_BOW,
        "rare_armour": SAMPLE_RARE_BODY_ARMOUR,
        "unique_sword": SAMPLE_UNIQUE_WEAPON,
        "unid_unique": SAMPLE_UNIDENTIFIED_UNIQUE,
        "adept_rune": SAMPLE_ADEPT_RUNE,
        "divine_orb": SAMPLE_DIVINE_ORB,
        "leveling_sword": SAMPLE_LEVELING_SWORD,
        "desecrated_sword": SAMPLE_DESECRATED_SWORD,
        "magic_waystone": SAMPLE_MAGIC_WAYSTONE,
        "fractional_note": SAMPLE_FRACTIONAL_NOTE,
        "djinn_barya": SAMPLE_BARYA,
        "inscribed_ultimatum": SAMPLE_ULTIMATUM,
        "tr_magic_armour": USER_TR_MAGIC_ARMOUR,
        "tr_plain_corrupted": TR_PLAIN_CORRUPTED,
        "de_armour": DE_ITEM,
        "ru_armour": RU_ITEM,
        "jp_armour": JP_ITEM,
        "fr_armour": FR_ITEM,
        "es_armour": ES_ITEM,
        "pt_armour": PT_ITEM,
        "kr_armour": KR_ITEM,
        "tw_armour": TW_ITEM,
        "th_armour": TH_ITEM,
    }
    cases = []
    for key, raw in texts.items():
        lang = detect_poe2_item_lang(raw)
        norm = normalize_poe2_clipboard_text(raw)
        parsed = parse_item_text(raw)
        cases.append({
            "id": key,
            "raw_text": raw,
            "is_poe2": is_poe2_item_text(raw),
            "detected_lang": lang,
            "normalized_text": norm,
            "parsed": parsed,
        })

    api_item_raw = {
        "id": "trade_api_1",
        "item": {
            "name": "Agnar",
            "typeLine": "Runemastered Vampiric Longsword",
            "baseType": "Runemastered Vampiric Longsword",
            "frameType": 3,
            "ilvl": 80,
            "corrupted": True,
            "identified": True,
            "icon": "https://web.poecdn.com/gen/image/TwoHandSwords/agnar.png",
            "properties": [
                {"name": "Two Hand Sword", "values": [], "displayMode": 0},
                {"name": "Quality", "values": [["+20%", 1]], "displayMode": 0},
                {"name": "Physical Damage", "values": [["34-56", 1]], "displayMode": 0},
                {"name": "Critical Hit Chance", "values": [["11.50%", 1]], "displayMode": 0},
                {"name": "Attacks per Second", "values": [["1.45", 0]], "displayMode": 0},
            ],
            "implicitMods": ["Leeches 9.58% of Physical Damage as Life"],
            "explicitMods": [
                "+6.5% to Critical Hit Chance",
                "+14% to Critical Damage Bonus",
                "Hits with this Weapon have 4 to 7 Added Cold Damage per Player Level",
            ],
        },
    }
    api_parsed = parse_trade_api_item(api_item_raw["item"])
    _write_json("parser_golden.json", {
        "cases": cases,
        "trade_api_cases": [
            {"id": "agnar_unique", "input": api_item_raw["item"], "parsed": api_parsed}
        ],
    })


def generate_matcher_golden() -> None:
    set_language("tr")
    matcher = StatMatcher()
    suggester = load_item_catalog_suggester()

    mod_tests = [
        ("Two Hand Swords", ItemMod("+6.5% to Critical Hit Chance", "+6.5% to Critical Hit Chance", [6.5], ModOrigin.EXPLICIT)),
        ("Two Hand Swords", ItemMod("+14% to Critical Damage Bonus", "+14% to Critical Damage Bonus", [14.0], ModOrigin.EXPLICIT)),
        ("Two Hand Swords", ItemMod("Leeches 9.58% of Physical Damage as Life", "Leeches 9.58% of Physical Damage as Life", [9.58], ModOrigin.IMPLICIT)),
        ("Two Hand Swords", ItemMod("Grants Skill: Level 18 Fangs of Agnar", "Grants Skill: Level 18 Fangs of Agnar", [18.0], ModOrigin.IMPLICIT)),
        ("Body Armours", ItemMod("74% increased Armour", "74% increased Armour", [74.0], ModOrigin.EXPLICIT)),
        ("Body Armours", ItemMod("+26% to Cold Resistance", "+26% to Cold Resistance", [26.0], ModOrigin.EXPLICIT)),
        ("Body Armours", ItemMod("Cannot be Light Stunned", "Cannot be Light Stunned", [], ModOrigin.IMPLICIT)),
        ("One Hand Swords", ItemMod("Grants Skill: Parry", "Grants Skill: Parry", [], ModOrigin.IMPLICIT)),
        ("Boots", ItemMod("10% reduced Movement Speed", "10% reduced Movement Speed", [10.0], ModOrigin.EXPLICIT)),
    ]
    match_cases = []
    for item_cls, mod in mod_tests:
        stat_id, is_inv, fixed_val = matcher.match_mod(mod, item_cls)
        match_cases.append({
            "item_class": item_cls,
            "mod": mod,
            "stat_id": stat_id,
            "is_inverted": is_inv,
            "fixed_val": fixed_val,
        })

    q_rm = EconomyQuote(
        name="Agnar",
        base_type="Runemastered Vampiric Longsword",
        category="UniqueWeapons",
        exalted_value=325.8,
        divine_value=1.09,
        chaos_value=30.0,
    )
    market_queries = {
        "agnar_runemastered": matcher.build_market_trade_query("agnar", q_rm),
        "agnar_free_text": matcher.build_market_trade_query("Agnar Runemastered Vampiric Longsword", None),
        "runemastered_base": matcher.build_market_trade_query("Runemastered Vampiric Longsword", None),
        "agnor_filtered": apply_extra_filters_to_payload(
            matcher.build_market_trade_query("agnar", q_rm),
            [{"stat_id": "explicit.stat_518292764", "min": 6.4, "max": 7.0}],
            corrupt_state="true",
            min_sockets=3,
        ),
    }

    live_spec = LiveSearchFilterSpec(
        query_text="Runemastered Vampiric Longsword [Base · Two Hand Swords]",
        min_price=2.0,
        max_price=5.0,
        price_currency="chaos",
        instant_only=True,
        min_ilvl=80,
        corrupt_state="true",
        stats=[LiveStatFilterSpec(stat_id="explicit.stat_518292764", min_val=6.2, max_val=7.0)],
    )
    live_payload = build_live_search_payload(live_spec, matcher)

    cmp_cases = []
    for is_float in (False, True):
        val = 12.5 if is_float else 10.0
        for lt, eq, gt in (
            (False, False, False),
            (True, False, False),
            (True, True, False),
            (False, True, False),
            (False, True, True),
            (False, False, True),
        ):
            lo, hi, prefix = compute_comparison_bounds(val, lt, eq, gt, is_float=is_float)
            cmp_cases.append({"val": val, "lt": lt, "eq": eq, "gt": gt, "is_float": is_float, "min": lo, "max": hi, "prefix": prefix})

    l1 = TradeListing(
        listing_id="ag1", seller="S1#1", indexed="2026-12-22T20:00:00Z", age_text="5dk",
        original_amount=10, original_currency="chaos", exalted_value=108.1, divine_value=0.35,
        parsed_item=ParsedItem(
            raw_text="", item_class="Two Hand Swords", rarity="Unique", name="Agnar",
            base_type="Runemastered Vampiric Longsword",
            mods=[
                ItemMod("Adds 15 to 25 Chaos damage", "Adds 15 to 25 Chaos damage", [15.0, 25.0], ModOrigin.RUNE),
                ItemMod("Leeches 9.58% of Physical Damage as Life", "Leeches 9.58% of Physical Damage as Life", [9.58], ModOrigin.IMPLICIT),
                ItemMod("+6.5% to Critical Hit Chance", "+6.5% to Critical Hit Chance", [6.5], ModOrigin.EXPLICIT),
                ItemMod("+14% to Critical Damage Bonus", "+14% to Critical Damage Bonus", [14.0], ModOrigin.EXPLICIT),
            ],
        ),
    )
    l2 = TradeListing(
        listing_id="ag2", seller="S2#2", indexed="2026-12-22T20:05:00Z", age_text="2dk",
        original_amount=1, original_currency="divine", exalted_value=306.4, divine_value=1.0,
        parsed_item=ParsedItem(
            raw_text="", item_class="Two Hand Swords", rarity="Unique", name="Agnar",
            base_type="Runemastered Vampiric Longsword",
            mods=[
                ItemMod("Leeches 8.90% of Physical Damage as Life", "Leeches 8.90% of Physical Damage as Life", [8.9], ModOrigin.IMPLICIT),
                ItemMod("+6.24% to Critical Hit Chance", "+6.24% to Critical Hit Chance", [6.24], ModOrigin.EXPLICIT),
                ItemMod("+12% to Critical Damage Bonus", "+12% to Critical Damage Bonus", [12.0], ModOrigin.EXPLICIT),
            ],
        ),
    )

    bow = parse_item_text(SAMPLE_RARE_BOW)
    bow_rows = matcher.build_filter_rows(bow)
    bow_query = matcher.build_trade_query(bow, bow_rows)

    _write_json("matcher_golden.json", {
        "match_cases": match_cases,
        "market_queries": market_queries,
        "live_search": {
            "spec": live_spec,
            "payload": live_payload,
            "conditions": format_payload_conditions(live_payload),
        },
        "comparison_bounds": cmp_cases,
        "strip_suffix_cases": [
            ["Runemastered Vampiric Longsword [Base · Two Hand Swords]", strip_suggestion_suffix("Runemastered Vampiric Longsword [Base · Two Hand Swords]")],
            ["Agnar (Vampiric Longsword) [Unique · Two Hand Swords]", strip_suggestion_suffix("Agnar (Vampiric Longsword) [Unique · Two Hand Swords]")],
        ],
        "typo_agnor": suggester.best_typo_match("agnor", rarity="unique"),
        "smart_presets": {
            "agnar": [c.key for c in get_smart_presets("Two Hand Swords", "unique", "Agnar")],
            "life_flask": [c.key for c in get_smart_presets("Life Flasks", "rare", "")],
            "charm": [c.key for c in get_smart_presets("Charms", "rare", "")],
            "magic_boots": [c.key for c in get_smart_presets("Boots", "magic", "")],
        },
        "unique_extract_agnar": extract_unique_stat_options("Agnar", [l1, l2], matcher, persist=False),
        "bow_filter_rows": bow_rows,
        "bow_trade_query": bow_query,
        "trade_urls": {
            "site": build_trade_site_url("Standard", bow_query),
            "seller": build_seller_trade_url("Standard", bow_query, "Exile#1"),
            "live": to_live_trade_url("https://www.pathofexile.com/trade2/search/poe2/Standard/Q123"),
        },
    })


def generate_economy_golden() -> None:
    econ = EconomyClient()
    rates_acc: dict[str, float] = {}
    curr_quotes = econ._parse_poe2db_economy_html(SAMPLE_POE2DB_CURRENCY_HTML, "Currency", rates_acc)
    ex_per_div = rates_acc.get("divine", 211.0)
    ex_per_chaos = rates_acc.get("chaos", 211.0 / 31.3)
    rune_quotes = econ._parse_poe2db_economy_html(
        SAMPLE_POE2DB_RUNES_HTML, "Runes", rates_acc, ex_per_div=ex_per_div, ex_per_chaos=ex_per_chaos
    )
    rates = CurrencyRates(
        league="Standard",
        exalted_per_divine=300.0,
        exalted_per_chaos=10.0,
        currency_to_exalted={"exalted": 1.0, "divine": 300.0, "chaos": 10.0},
    )
    quotes = [
        EconomyQuote("Divine Orb", "Divine Orb", "Currency", 300.0, 1.0, 30.0, 12.5, [0.0, 2.0, 5.0, 8.0, 12.5], 50000.0),
        EconomyQuote("Chaos Orb", "Chaos Orb", "Currency", 10.0, 1 / 30, 1.0, -4.0, [0.0, -1.0, -2.0, -3.0, -4.0], 80000.0),
        EconomyQuote("Adept Rune", "Adept Rune", "Runes", 15.0, 0.05, 1.5, 48.0, [0.0, 10.0, 25.0, 35.0, 48.0], 4200.0),
    ]
    _write_json("economy_golden.json", {
        "poe2db_currency_html": SAMPLE_POE2DB_CURRENCY_HTML,
        "poe2db_runes_html": SAMPLE_POE2DB_RUNES_HTML,
        "poe2db_currency_quotes": curr_quotes,
        "poe2db_rune_quotes": rune_quotes,
        "poe2db_rates": rates_acc,
        "sparkline_reconstruct": reconstruct_price_history([0.0, -6.2, 1.5, 5.8, 12.4, 15.1, 18.5], 145.0, 18.5),
        "exchange": {
            "route_div_to_chaos": best_conversion_route(2.0, "divine", "chaos", rates, quotes),
            "flip_radar": compute_flip_radar(quotes, rates, top_n=15),
            "manual_flip": compute_manual_ange_flip(buy_price_ex=100.0, sell_price_ex=120.0, quantity=5.0, gold_fee_per_trade=1000),
        },
    })


def generate_analysis_golden() -> None:
    set_language("tr")
    matcher = StatMatcher()
    rates = CurrencyRates(
        league="Standard",
        exalted_per_divine=300.0,
        exalted_per_chaos=10.0,
        currency_to_exalted={"exalted": 1.0, "divine": 300.0, "chaos": 10.0},
    )
    bow = parse_item_text(SAMPLE_RARE_BOW)
    armour = parse_item_text(USER_TR_MAGIC_ARMOUR)
    bow_rows = matcher.build_filter_rows(bow)
    grade_bow = grade_item(bow, bow_rows, rates=rates)
    fp_bow = item_content_fingerprint(bow)
    fp_armour = item_content_fingerprint(armour)

    from datetime import datetime, timezone
    fixed_now = datetime(2026, 12, 22, 21, 0, 0, tzinfo=timezone.utc)
    sold_ev = SoldShopEvent(
        listing_id="s1",
        title="Grim Edge (Broad Sword)",
        tab_name="Sell 1",
        listed_exalted=120.0,
        listed_raw="120 exalted",
        first_seen="2026-12-22T16:30:00Z",
        sold_detected_at="2026-12-22T20:00:00Z",
        duration_hours=3.5,
        duration_text="3.5h",
        speed_hint="normal",
    )
    ledger = compute_profit_ledger([sold_ev], rates, now=fixed_now)

    audit = ShopItemAudit(
        listing_id="a1",
        tab_name="Sell 1",
        item=bow,
        listed_amount=200.0,
        listed_currency="exalted",
        listed_exalted=200.0,
        stash_x=0,
        stash_y=0,
        indexed="2026-12-20T16:00:00Z",
        age_hours=52.0,
        age_text="52h",
        market_exalted=120.0,
        diff_pct=66.7,
        verdict="overpriced",
        verdict_label="Pahalı",
        suggested_exalted=120.0,
        stale=True,
    )
    reprice = build_reprice_ladder([audit])

    asc_opts = AscendancySearchOptions(
        kind="barya",
        min_area_level=60,
        max_area_level=75,
        min_trials=3,
        max_budget=20.0,
        budget_currency="exalted",
    )
    asc_query = build_ascendancy_trade_query(matcher, asc_opts)
    barya_item = parse_item_text(SAMPLE_BARYA)
    barya_assess = assess_trial_item(barya_item)

    bp = BuildProfile(
        name="Deadeye Test",
        char_class="Ranger",
        level=80,
        fire_res=55,
        cold_res=75,
        lightning_res=80,
        chaos_res=10,
    )
    bp_eval = evaluate_item_against_build(armour, bp)

    rx_en = build_stash_regex(["quant", "rarity"], lang="en")
    rx_tr = build_stash_regex(["quant", "rarity"], lang="tr")
    ws_mods = analyze_waystone_mods(parse_item_text(SAMPLE_MAGIC_WAYSTONE))

    sample_quotes = [
        EconomyQuote("Divine Orb", "Divine Orb", "Currency", 300.0, 1.0, 30.0),
        EconomyQuote("Adept Rune", "Adept Rune", "Runes", 15.0, 0.05, 1.5),
    ]
    block = build_filter_patch_block(sample_quotes, rates, preset_key="deadeye_lightning", high_div=1.0, mid_ex=20.0, include_build_bases=True)
    stripped = strip_patch_block("Show\n  BaseType \"Gold\"\n\n" + block + "\n")

    _write_json("analysis_golden.json", {
        "grade_bow": grade_bow,
        "fingerprints": {"bow": fp_bow, "tr_magic_armour": fp_armour},
        "profit_ledger": ledger,
        "reprice_ladder": reprice,
        "ascendancy": {"query": asc_query, "barya_assess": barya_assess},
        "build_profile_eval": bp_eval,
        "regex": {"en": rx_en, "tr": rx_tr, "waystone_badges": ws_mods},
        "filter_patch_block": block,
        "filter_stripped": stripped,
    })


def generate_telemetry_golden() -> None:
    lines = [
        '2026/12/22 18:00:00 123456 1234 [INFO Client 111] : You have entered The Ziggurat Refuge (G1_town).',
        '2026/12/22 18:01:00 123456 1234 [INFO Client 111] : You have entered Shrine Hideout.',
        '2026/12/22 18:02:00 123456 1234 [INFO Client 111] : Connecting to instance server at 127.0.0.1:6112',
        '2026/12/22 18:02:10 123456 1234 [INFO Client 111] : You have entered Crypt.',
        '2026/12/22 18:03:00 123456 1234 [INFO Client 111] : Player has been slain.',
        '2026/12/22 18:04:00 123456 1234 [INFO Client 111] : Sığınağa giriş yaptınız.',
    ]
    parsed_events = [parse_log_line(ln) for ln in lines]
    _write_json("telemetry_golden.json", {"lines": lines, "events": parsed_events})


def main() -> None:
    generate_parser_golden()
    generate_matcher_golden()
    generate_economy_golden()
    generate_analysis_golden()
    generate_telemetry_golden()


if __name__ == "__main__":
    main()

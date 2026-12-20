"""PoE 2 Ascendancy (Trial of the Sekhemas / Trial of Chaos) ve Sanctum Relic backend motoru."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from .item_parser import normalize_currency_alias
from .models import CurrencyRates, ParsedItem, TradeFilterRow, TradeListing
from .stat_matcher import StatMatcher

if TYPE_CHECKING:
    from .config import AppConfig
    from .economy_client import EconomyClient
    from .trade_client import Trade2Client

TrialKind = Literal["barya", "ultimatum", "relic"]
AssessmentVerdict = Literal["SAFE", "CAUTION", "DANGER"]


@dataclass(frozen=True)
class AscendancyPreset:
    key: str
    kind: TrialKind
    asc_points: int  # 0 if farm / relic preset
    min_area_level: int | None
    max_area_level: int | None
    min_trials: int | None
    max_trials: int | None
    name_query: str
    label_key: str
    desc_key: str
    default_relic_stats: tuple[str, ...] = ()


ASCENDANCY_PRESETS: tuple[AscendancyPreset, ...] = (
    AscendancyPreset(
        key="barya_asc2",
        kind="barya",
        asc_points=4,
        min_area_level=45,
        max_area_level=59,
        min_trials=2,
        max_trials=2,
        name_query="Djinn Barya",
        label_key="asc.preset.barya_asc2",
        desc_key="asc.preset.barya_asc2_desc",
    ),
    AscendancyPreset(
        key="barya_asc3",
        kind="barya",
        asc_points=6,
        min_area_level=60,
        max_area_level=74,
        min_trials=3,
        max_trials=3,
        name_query="Djinn Barya",
        label_key="asc.preset.barya_asc3",
        desc_key="asc.preset.barya_asc3_desc",
    ),
    AscendancyPreset(
        key="barya_asc4",
        kind="barya",
        asc_points=8,
        min_area_level=75,
        max_area_level=None,
        min_trials=4,
        max_trials=4,
        name_query="Djinn Barya",
        label_key="asc.preset.barya_asc4",
        desc_key="asc.preset.barya_asc4_desc",
    ),
    AscendancyPreset(
        key="ult_asc2",
        kind="ultimatum",
        asc_points=4,
        min_area_level=38,
        max_area_level=59,
        min_trials=4,
        max_trials=4,
        name_query="Inscribed Ultimatum",
        label_key="asc.preset.ult_asc2",
        desc_key="asc.preset.ult_asc2_desc",
    ),
    AscendancyPreset(
        key="ult_asc3",
        kind="ultimatum",
        asc_points=6,
        min_area_level=60,
        max_area_level=74,
        min_trials=7,
        max_trials=7,
        name_query="Inscribed Ultimatum",
        label_key="asc.preset.ult_asc3",
        desc_key="asc.preset.ult_asc3_desc",
    ),
    AscendancyPreset(
        key="ult_asc4",
        kind="ultimatum",
        asc_points=8,
        min_area_level=75,
        max_area_level=None,
        min_trials=10,
        max_trials=10,
        name_query="Inscribed Ultimatum",
        label_key="asc.preset.ult_asc4",
        desc_key="asc.preset.ult_asc4_desc",
    ),
    AscendancyPreset(
        key="ult_profit",
        kind="ultimatum",
        asc_points=0,
        min_area_level=75,
        max_area_level=None,
        min_trials=10,
        max_trials=10,
        name_query="Inscribed Ultimatum",
        label_key="asc.preset.ult_profit",
        desc_key="asc.preset.ult_profit_desc",
    ),
    AscendancyPreset(
        key="relic_honour_res",
        kind="relic",
        asc_points=0,
        min_area_level=None,
        max_area_level=None,
        min_trials=None,
        max_trials=None,
        name_query="",
        label_key="asc.preset.relic_honour_res",
        desc_key="asc.preset.relic_honour_res_desc",
        default_relic_stats=("Honour Resistance", "Maximum Honour"),
    ),
    AscendancyPreset(
        key="relic_max_honour",
        kind="relic",
        asc_points=0,
        min_area_level=None,
        max_area_level=None,
        min_trials=None,
        max_trials=None,
        name_query="",
        label_key="asc.preset.relic_max_honour",
        desc_key="asc.preset.relic_max_honour_desc",
        default_relic_stats=("Maximum Honour", "Bosses take increased Damage"),
    ),
    AscendancyPreset(
        key="relic_farmer",
        kind="relic",
        asc_points=0,
        min_area_level=None,
        max_area_level=None,
        min_trials=None,
        max_trials=None,
        name_query="",
        label_key="asc.preset.relic_farmer",
        desc_key="asc.preset.relic_farmer_desc",
        default_relic_stats=("Quantity of Relics", "Merchant has additional Choice"),
    ),
)


ASCENDANCY_STAGES: tuple[dict[str, Any], ...] = (
    {
        "stage": 1,
        "points_label": "1–2",
        "points_min": 1,
        "points_max": 2,
        "sekhema_area_level": 22,
        "sekhema_trials": 1,
        "sekhema_key": "Balbala's Barya",
        "sekhema_boss": "Rattlecage",
        "chaos_area_level": None,
        "chaos_trials": None,
        "chaos_key": "—",
        "chaos_boss": "—",
        "tip_key": "asc.stage.1_tip",
    },
    {
        "stage": 2,
        "points_label": "3–4",
        "points_min": 3,
        "points_max": 4,
        "sekhema_area_level": 45,
        "sekhema_trials": 2,
        "sekhema_key": "Djinn Barya (Lv 45+)",
        "sekhema_boss": "Terracotta Sentinels",
        "chaos_area_level": 38,
        "chaos_trials": 4,
        "chaos_key": "Chimeral Inscribed Ultimatum",
        "chaos_boss": "Uxmal / Bahlak / Chetza",
        "tip_key": "asc.stage.2_tip",
    },
    {
        "stage": 3,
        "points_label": "5–6",
        "points_min": 5,
        "points_max": 6,
        "sekhema_area_level": 60,
        "sekhema_trials": 3,
        "sekhema_key": "Djinn Barya (Lv 60+)",
        "sekhema_boss": "Ashar, the Sand Mother",
        "chaos_area_level": 60,
        "chaos_trials": 7,
        "chaos_key": "Inscribed Ultimatum (7T, Lv 60+)",
        "chaos_boss": "Uxmal / Bahlak / Chetza",
        "tip_key": "asc.stage.3_tip",
    },
    {
        "stage": 4,
        "points_label": "7–8",
        "points_min": 7,
        "points_max": 8,
        "sekhema_area_level": 75,
        "sekhema_trials": 4,
        "sekhema_key": "Djinn Barya (Lv 75+)",
        "sekhema_boss": "Zarokh, the Temporal",
        "chaos_area_level": 75,
        "chaos_trials": 10,
        "chaos_key": "Inscribed Ultimatum (10T, Lv 75+) + 3 Fates",
        "chaos_boss": "The Trialmaster",
        "tip_key": "asc.stage.4_tip",
    },
)


RELIC_TARGETS: tuple[dict[str, Any], ...] = (
    {
        "key": "honour_res",
        "name_key": "asc.relic.honour_res",
        "stat_hint": "Honour Resistance",
        "target_value": "75%",
        "cap": 75,
        "priority": 1,
        "tip_key": "asc.relic.honour_res_tip",
    },
    {
        "key": "max_honour",
        "name_key": "asc.relic.max_honour",
        "stat_hint": "Maximum Honour",
        "target_value": "+40%–80%",
        "cap": None,
        "priority": 2,
        "tip_key": "asc.relic.max_honour_tip",
    },
    {
        "key": "boss_damage",
        "name_key": "asc.relic.boss_damage",
        "stat_hint": "Bosses take increased Damage",
        "target_value": "+20%–40%",
        "cap": None,
        "priority": 3,
        "tip_key": "asc.relic.boss_damage_tip",
    },
    {
        "key": "movement_speed",
        "name_key": "asc.relic.movement_speed",
        "stat_hint": "Movement Speed",
        "target_value": "+10%–20%",
        "cap": None,
        "priority": 4,
        "tip_key": "asc.relic.movement_speed_tip",
    },
    {
        "key": "merchant_choices",
        "name_key": "asc.relic.merchant_choices",
        "stat_hint": "Merchant has additional Choice",
        "target_value": "+1–2",
        "cap": None,
        "priority": 5,
        "tip_key": "asc.relic.merchant_choices_tip",
    },
    {
        "key": "sacred_water",
        "name_key": "asc.relic.sacred_water",
        "stat_hint": "Sacred Water",
        "target_value": "+15%–35%",
        "cap": None,
        "priority": 6,
        "tip_key": "asc.relic.sacred_water_tip",
    },
    {
        "key": "relic_quantity",
        "name_key": "asc.relic.relic_quantity",
        "stat_hint": "Quantity of Relics",
        "target_value": "+15%–30%",
        "cap": None,
        "priority": 7,
        "tip_key": "asc.relic.relic_quantity_tip",
    },
)


@dataclass
class TrialAssessment:
    kind: str  # "barya" | "ultimatum" | "relic" | "unknown"
    asc_points_eligible: int
    area_level: int | None
    num_trials: int | None
    reward_text: str
    sacrifice_text: str
    verdict: AssessmentVerdict
    danger_tags: list[str] = field(default_factory=list)
    tips: list[str] = field(default_factory=list)
    estimated_profit_ex: float | None = None


@dataclass
class AscendancySearchOptions:
    kind: TrialKind = "barya"
    min_area_level: int | None = None
    max_area_level: int | None = None
    min_trials: int | None = None
    max_trials: int | None = None
    min_budget: float = 0.0
    max_budget: float = 0.0
    budget_currency: str = "exalted_eq"
    instant_only: bool = True
    sort_mode: str = "price_asc"
    name_query: str = ""
    reward_query: str = ""
    relic_filters: list[TradeFilterRow] = field(default_factory=list)


@dataclass
class AscendancySearchResult:
    options: AscendancySearchOptions
    league: str
    query_id: str
    total: int
    trade_url: str
    listings: list[TradeListing] = field(default_factory=list)
    assessments: dict[str, TrialAssessment] = field(default_factory=dict)
    error: str | None = None
    warning: str | None = None


_DANGER_PATTERNS: tuple[tuple[str, str], ...] = (
    ("cannot restore", "no_honour_restore"),
    ("no honour", "no_honour_restore"),
    ("less honour", "less_honour"),
    ("reduced honour", "less_honour"),
    ("cannot regenerate", "no_regen"),
    ("less recovery", "less_recovery"),
    ("reduced recovery", "less_recovery"),
    ("no flask", "no_flask"),
    ("reduced movement speed", "slow"),
    ("less movement speed", "slow"),
    ("reduced maximum resistance", "minus_max_res"),
    ("volatile", "volatile"),
    ("petrifying", "petrify"),
    ("impending doom", "doom"),
    ("blood altar", "blood_altar"),
    ("escalating", "escalating_dmg"),
    ("lightning storm", "storm"),
    ("more damage", "enemy_more_dmg"),
    ("deal extra", "enemy_extra_dmg"),
    ("cannot leech", "no_leech"),
    ("no boons", "no_boons"),
    ("minor affliction", "affliction"),
)

_HIGH_DANGER_TAGS: frozenset[str] = frozenset({
    "no_honour_restore",
    "no_regen",
    "no_flask",
    "minus_max_res",
    "petrify",
    "doom",
    "no_boons",
})

_QTY_ITEM_RE = re.compile(
    r"^\s*(?:(\d+(?:\.\d+)?)\s*(?:x\s*)?)?([A-Za-z][A-Za-z'\- ]+?)\s*$",
    re.IGNORECASE,
)


def _detect_trial_kind(item: ParsedItem) -> str:
    cls_low = (item.item_class or "").strip().lower()
    bt_low = (item.base_type or "").strip().lower()
    name_low = (item.name or "").strip().lower()
    combined = f"{cls_low} {bt_low} {name_low}"
    if "inscribed ultimatum" in combined:
        return "ultimatum"
    if "trial coin" in cls_low or "djinn barya" in combined or "barya" in bt_low:
        return "barya"
    if "relic" in cls_low or bt_low.endswith(" relic") or bt_low == "relic":
        return "relic"
    return "unknown"


def _eligible_asc_points(kind: str, area_level: int | None, num_trials: int | None) -> int:
    lvl = area_level or 0
    if kind == "barya":
        if lvl >= 75 and (num_trials is None or num_trials >= 4):
            return 8
        if lvl >= 60 and (num_trials is None or num_trials >= 3):
            return 6
        if lvl >= 45 and (num_trials is None or num_trials >= 2):
            return 4
        if lvl >= 22 and (num_trials is None or num_trials >= 1):
            return 2
        return 0
    if kind == "ultimatum":
        if lvl >= 75 and (num_trials is None or num_trials >= 10):
            return 8
        if lvl >= 60 and (num_trials is None or num_trials >= 7):
            return 6
        if lvl >= 38 and (num_trials is None or num_trials >= 4):
            return 4
        return 0
    return 0


def _value_text_in_exalted(
    text: str,
    economy: EconomyClient | None,
    league: str,
) -> float | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    m = _QTY_ITEM_RE.match(cleaned)
    if not m:
        return None
    qty_str = m.group(1)
    name = m.group(2).strip()
    qty = float(qty_str) if qty_str else 1.0
    if qty <= 0:
        return None

    # Strip trailing plural "s" only if needed for alias lookup
    alias = normalize_currency_alias(name)
    if alias == "exalted":
        return round(qty, 2)

    if economy is None:
        return None

    try:
        rates = economy.get_rates(league)
    except Exception:
        rates = None

    if rates is not None:
        mult = rates.currency_to_exalted.get(alias) or rates.currency_to_exalted.get(name.lower())
        if mult and mult > 0:
            return round(qty * mult, 2)
        if alias == "divine" and rates.exalted_per_divine > 0:
            return round(qty * rates.exalted_per_divine, 2)
        if alias == "chaos" and rates.exalted_per_chaos > 0:
            return round(qty * rates.exalted_per_chaos, 2)

    # Quote fallback for Fates, Soul Cores, Fragments, etc.
    try:
        quotes = economy.get_all_quotes(league, include_all=True)
    except Exception:
        quotes = []
    name_low = name.lower()
    singular_low = name_low[:-1] if name_low.endswith("s") and len(name_low) > 3 else name_low
    for q in quotes:
        qn = (q.name or "").strip().lower()
        qb = (q.base_type or "").strip().lower()
        if q.exalted_value > 0 and (
            qn == name_low or qn == singular_low or qb == name_low or qb == singular_low
        ):
            return round(qty * q.exalted_value, 2)
    return None


def _extract_reward_sacrifice_fallback(item: ParsedItem) -> tuple[str, str]:
    reward = (item.ultimatum_reward or "").strip()
    sacrifice = (item.ultimatum_sacrifice or "").strip()
    if not reward or not sacrifice:
        for mod in item.mods:
            txt = (mod.clean_text or mod.raw_text or "").strip()
            low = txt.lower()
            if not reward and low.startswith(("reward:", "rewards:", "ödül:", "ödüller:")):
                reward = txt.split(":", 1)[1].strip()
            elif not sacrifice and low.startswith(
                ("requires sacrifice:", "sacrifice:", "gereken fedakârlık:", "fedakârlık:")
            ):
                sacrifice = txt.split(":", 1)[1].strip()
    return reward, sacrifice


def assess_trial_item(
    item: ParsedItem,
    economy: EconomyClient | None = None,
    league: str = "",
) -> TrialAssessment:
    """Djinn Barya, Inscribed Ultimatum veya Sanctum Relic için uygunluk/risk/kâr değerlendirmesi yapar."""
    kind = _detect_trial_kind(item)
    area_level = item.area_level if item.area_level is not None else item.item_level
    num_trials = item.num_trials
    reward_text, sacrifice_text = _extract_reward_sacrifice_fallback(item)

    asc_points = _eligible_asc_points(kind, area_level, num_trials)
    danger_tags: list[str] = []
    tips: list[str] = []

    if item.corrupted:
        danger_tags.append("corrupted")

    mod_texts = [m.clean_text.lower() for m in item.mods if m.clean_text]
    joined_mods = "\n".join(mod_texts)
    for needle, tag in _DANGER_PATTERNS:
        if needle in joined_mods and tag not in danger_tags:
            danger_tags.append(tag)

    estimated_profit_ex: float | None = None
    if kind == "ultimatum":
        rew_ex = _value_text_in_exalted(reward_text, economy, league)
        sac_ex = _value_text_in_exalted(sacrifice_text, economy, league)
        if rew_ex is not None and sac_ex is not None:
            estimated_profit_ex = round(rew_ex - sac_ex, 1)
            if estimated_profit_ex < 0:
                danger_tags.append("negative_ev")
        elif rew_ex is not None and not sacrifice_text:
            estimated_profit_ex = round(rew_ex, 1)

        if asc_points == 8:
            tips.append("10T Lv75+: Trialmaster için 3 Fate (Cowardly/Deadly/Victorious) gerekir.")
        elif asc_points == 6:
            tips.append("7T Lv60+: 3. Ascendancy (5–6 puan) için uygundur.")
        elif asc_points == 4:
            tips.append("4T Lv38+: 2. Ascendancy (3–4 puan) için uygundur.")
        if item.corrupted and sacrifice_text:
            tips.append("Corrupted Ultimatum: başarısızlıkta kurban (sacrifice) kaybedilir!")
        if not item.corrupted and (num_trials or 0) >= 10 and (area_level or 0) >= 75:
            tips.append("Her 10 odadan sonra devam ederek ek Fate düşürülebilir (Patch 0.5.5+).")

    elif kind == "barya":
        if asc_points == 8:
            tips.append("4 Kat Lv75+: Zarokh boss — Honour Resistance %75 önerilir.")
        elif asc_points == 6:
            tips.append("3 Kat Lv60+: 3. Ascendancy (5–6 puan) için uygundur.")
        elif asc_points == 4:
            tips.append("2 Kat Lv45+: 2. Ascendancy (3–4 puan) için uygundur.")
        elif asc_points == 2:
            tips.append("1 Kat Lv22+: 1. Ascendancy (1–2 puan) için uygundur.")

    elif kind == "relic":
        if "honour resistance" in joined_mods:
            tips.append("Honour Resistance %75 cap hedefine katkı sağlar.")
        if "maximum honour" in joined_mods:
            tips.append("Maximum Honour havuzunu büyütür.")
        if "merchant" in joined_mods:
            tips.append("Merchant seçimleri daha fazla Boon sağlar.")
        if "quantity of relics" in joined_mods:
            tips.append("Farm verimi için idealdir (Relic Quantity).")

    # Verdict calculation
    has_high = any(tag in _HIGH_DANGER_TAGS for tag in danger_tags) or "negative_ev" in danger_tags
    non_corr_tags = [tag for tag in danger_tags if tag != "corrupted"]
    if has_high or (kind == "ultimatum" and item.corrupted and sacrifice_text and len(non_corr_tags) >= 1):
        verdict: AssessmentVerdict = "DANGER"
    elif (
        danger_tags
        or (kind == "barya" and asc_points == 8)
        or (kind == "ultimatum" and asc_points == 8)
    ):
        verdict = "CAUTION"
    else:
        verdict = "SAFE"

    return TrialAssessment(
        kind=kind,
        asc_points_eligible=asc_points,
        area_level=area_level,
        num_trials=num_trials,
        reward_text=reward_text,
        sacrifice_text=sacrifice_text,
        verdict=verdict,
        danger_tags=danger_tags,
        tips=tips,
        estimated_profit_ex=estimated_profit_ex,
    )


def build_ascendancy_trade_query(
    matcher: StatMatcher,
    options: AscendancySearchOptions,
) -> dict[str, Any]:
    """AscendancySearchOptions için yalnızca doğrulanmış Trade2 filtreleriyle sorgu üretir."""
    return matcher.build_trial_trade_query(
        options.kind,
        min_area_level=options.min_area_level,
        max_area_level=options.max_area_level,
        min_budget=options.min_budget,
        max_budget=options.max_budget,
        budget_currency=options.budget_currency,
        instant_only=options.instant_only,
        sort_mode=options.sort_mode,
        name_query=options.name_query,
        relic_filters=options.relic_filters,
    )


def _listing_matches_reward_query(
    listing: TradeListing,
    assessment: TrialAssessment,
    reward_query: str,
) -> bool:
    rq = reward_query.strip().lower()
    if not rq:
        return True
    haystacks = [
        assessment.reward_text,
        assessment.sacrifice_text,
        listing.item_name,
        listing.note,
    ]
    if listing.parsed_item is not None:
        haystacks.append(listing.parsed_item.name)
        haystacks.append(listing.parsed_item.base_type)
        haystacks.extend(m.clean_text for m in listing.parsed_item.mods)
    return any(rq in (h or "").lower() for h in haystacks)


class AscendancyFinder:
    """Trade2 üzerinden Djinn Barya, Inscribed Ultimatum ve Sanctum Relics arar ve değerlendirir."""

    def __init__(
        self,
        config: AppConfig,
        trade_client: Trade2Client,
        economy_client: EconomyClient | None,
        stat_matcher: StatMatcher,
    ) -> None:
        self.config = config
        self.trade = trade_client
        self.economy = economy_client
        self.matcher = stat_matcher

    def search(
        self,
        options: AscendancySearchOptions,
        league: str,
        rates: CurrencyRates,
    ) -> AscendancySearchResult:
        if hasattr(self.trade, "set_poesessid"):
            self.trade.set_poesessid(getattr(self.config, "poesessid", ""))

        payload = build_ascendancy_trade_query(self.matcher, options)
        res = self.trade.search_and_fetch(
            league=league,
            query_payload=payload,
            rates=rates,
            max_listings=20,
            exclude_account=getattr(self.config, "account_name", ""),
            sort_by_price=(options.sort_mode == "price_asc"),
        )
        if res.error:
            return AscendancySearchResult(
                options=options,
                league=league,
                query_id=res.query_id,
                total=res.total,
                trade_url=res.trade_url,
                error=res.error,
                warning=res.warning,
            )

        fetched_count = len(res.listings)
        kept_listings: list[TradeListing] = []
        assessments: dict[str, TrialAssessment] = {}
        key_by_idx: dict[int, str] = {}
        unknown_trials_skipped = 0

        for idx, lst in enumerate(res.listings):
            p_item = lst.parsed_item
            if p_item is None:
                default_cls = {
                    "barya": "Trial Coins",
                    "ultimatum": "Inscribed Ultimatum",
                    "relic": "Relics",
                }.get(options.kind, "")
                p_item = ParsedItem(
                    raw_text="",
                    item_class=default_cls,
                    base_type=lst.item_name,
                    name=lst.item_name,
                    item_level=lst.item_level,
                    corrupted=lst.corrupted,
                    note=lst.note,
                )
            assessment = assess_trial_item(p_item, economy=self.economy, league=league)

            # Client-side area level filter
            eff_area = assessment.area_level if assessment.area_level is not None else lst.item_level
            if options.min_area_level is not None and eff_area is not None and eff_area < options.min_area_level:
                continue
            if options.max_area_level is not None and eff_area is not None and eff_area > options.max_area_level:
                continue

            # Client-side trials filter (Trade2 doesn't expose a guaranteed num_trials filter)
            if options.min_trials is not None or options.max_trials is not None:
                if assessment.num_trials is not None:
                    if options.min_trials is not None and assessment.num_trials < options.min_trials:
                        continue
                    if options.max_trials is not None and assessment.num_trials > options.max_trials:
                        continue
                else:
                    unknown_trials_skipped += 1

            # Client-side reward / substring filter
            if options.reward_query.strip() and not _listing_matches_reward_query(lst, assessment, options.reward_query):
                continue

            key = lst.listing_id or f"row_{idx}"
            kept_listings.append(lst)
            assessments[key] = assessment
            key_by_idx[id(lst)] = key

        # Client-side sorting
        if options.sort_mode == "price_asc":
            kept_listings.sort(key=lambda x: x.exalted_value)
        elif options.sort_mode == "price_desc":
            kept_listings.sort(key=lambda x: -x.exalted_value)
        elif options.sort_mode == "ilvl_desc":
            kept_listings.sort(
                key=lambda x: (
                    -(
                        (
                            assessments[key_by_idx[id(x)]].area_level
                            if key_by_idx[id(x)] in assessments
                            else None
                        )
                        or x.item_level
                        or 0
                    ),
                    x.exalted_value,
                )
            )
        elif options.sort_mode == "profit_desc":
            kept_listings.sort(
                key=lambda x: (
                    -(
                        assessments[key_by_idx[id(x)]].estimated_profit_ex
                        if key_by_idx[id(x)] in assessments
                        and assessments[key_by_idx[id(x)]].estimated_profit_ex is not None
                        else -1e9
                    ),
                    x.exalted_value,
                )
            )
        elif options.sort_mode == "newest":
            kept_listings.sort(key=lambda x: x.indexed or "", reverse=True)

        # Re-key assessments by final post-filter/post-sort index when listing_id is empty
        final_assessments: dict[str, TrialAssessment] = {}
        for final_idx, lst in enumerate(kept_listings):
            orig_key = key_by_idx[id(lst)]
            final_key = lst.listing_id or f"row_{final_idx}"
            final_assessments[final_key] = assessments[orig_key]

        warnings: list[str] = []
        if res.warning:
            warnings.append(res.warning)
        if fetched_count > 0 and len(kept_listings) != fetched_count:
            warnings.append(f"Matched {len(kept_listings)}/{fetched_count}")
        if unknown_trials_skipped > 0 and (options.min_trials is not None or options.max_trials is not None):
            warnings.append(f"trials_unparsed:{unknown_trials_skipped}")

        return AscendancySearchResult(
            options=options,
            league=league,
            query_id=res.query_id,
            total=res.total,
            trade_url=res.trade_url,
            listings=kept_listings,
            assessments=final_assessments,
            warning=" · ".join(warnings) if warnings else None,
        )

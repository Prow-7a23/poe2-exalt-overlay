"""Pure currency conversion routing, Ange flip ROI, and momentum radar calculations.

Zero Qt imports so all math can be tested headlessly and reused anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from .models import CurrencyRates, EconomyQuote

_CORE_CURRENCIES: tuple[str, ...] = ("exalted", "divine", "chaos")

_CURRENCY_LABELS: dict[str, str] = {
    "exalted": "Ex",
    "divine": "Div",
    "chaos": "Chaos",
}

_CURRENCY_ALIASES: dict[str, str] = {
    "ex": "exalted",
    "exa": "exalted",
    "exalt": "exalted",
    "exalted": "exalted",
    "exalted orb": "exalted",
    "div": "divine",
    "divine": "divine",
    "divine orb": "divine",
    "c": "chaos",
    "chaos": "chaos",
    "chaos orb": "chaos",
}


@dataclass
class ConversionRoute:
    """A single direct or multi-hop currency conversion route."""

    path: str
    output_amount: float
    effective_rate: float
    hops: int
    note: str = ""


@dataclass
class FlipOpportunity:
    """Directional momentum candidate derived from poe.ninja mid-price data.

    Always marked ``estimated=True`` because poe.ninja publishes mid-prices
    rather than live Ange order-book bid/ask depth.
    """

    name: str
    category: str
    exalted_value: float
    change_7d: float
    volume_exalted: float
    score: float
    estimated: bool = True


@dataclass
class ManualFlipResult:
    """Exact result of a manual buy+sell Ange currency flip."""

    net_profit_ex: float
    roi_pct: float
    total_gold: int
    ex_per_10k_gold: float


def normalize_currency_key(name: str) -> str:
    """Normalize a currency name/alias into a canonical lowercase key."""
    cleaned = " ".join((name or "").strip().lower().split())
    if not cleaned:
        return ""
    if cleaned in _CURRENCY_ALIASES:
        return _CURRENCY_ALIASES[cleaned]
    if cleaned.endswith(" orb"):
        base = cleaned[:-4].strip()
        if base in _CURRENCY_ALIASES:
            return _CURRENCY_ALIASES[base]
    return cleaned


def currency_display_label(key: str) -> str:
    """Short human-readable label for a canonical currency key."""
    norm = normalize_currency_key(key)
    if norm in _CURRENCY_LABELS:
        return _CURRENCY_LABELS[norm]
    return key.strip().title() if key else "?"


def _is_positive_finite(val: float | int | None) -> bool:
    if val is None:
        return False
    try:
        f = float(val)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f) and f > 0.0


def _build_pair_rates(
    rates: CurrencyRates | None,
    quotes: list[EconomyQuote] | None,
    target_keys: set[str],
) -> dict[tuple[str, str], float]:
    """Build directed conversion rates ``(src, dst) -> dst_per_src``."""
    ex_value: dict[str, float] = {"exalted": 1.0}
    pair_rates: dict[tuple[str, str], float] = {}

    if rates is not None:
        for raw_k, raw_v in (rates.currency_to_exalted or {}).items():
            key = normalize_currency_key(raw_k)
            if key and _is_positive_finite(raw_v):
                ex_value[key] = float(raw_v)
        if _is_positive_finite(rates.exalted_per_divine):
            ex_value["divine"] = float(rates.exalted_per_divine)
        if _is_positive_finite(rates.exalted_per_chaos):
            ex_value["chaos"] = float(rates.exalted_per_chaos)

    # Quotes can expose direct cross-rates (e.g. Divine Orb -> chaos_value)
    # that differ slightly from implied exalted ratios.
    if quotes:
        for quote in quotes:
            q_key = normalize_currency_key(quote.name)
            if not q_key or (q_key not in _CORE_CURRENCIES and q_key not in target_keys):
                continue
            def _set_quote_pair(src_k: str, dst_k: str, q_val: float) -> None:
                if src_k in _CORE_CURRENCIES and dst_k in _CORE_CURRENCIES:
                    src_ex = ex_value.get(src_k)
                    dst_ex = ex_value.get(dst_k)
                    if _is_positive_finite(src_ex) and _is_positive_finite(dst_ex):
                        implied = float(src_ex) / float(dst_ex)
                        if implied > 0.0 and abs(q_val - implied) / implied < 0.01:
                            pair_rates.setdefault((src_k, dst_k), implied)
                            return
                pair_rates.setdefault((src_k, dst_k), q_val)

            if q_key != "exalted" and _is_positive_finite(quote.exalted_value):
                _set_quote_pair(q_key, "exalted", float(quote.exalted_value))
                ex_value.setdefault(q_key, float(quote.exalted_value))
            if q_key != "divine" and _is_positive_finite(quote.divine_value):
                _set_quote_pair(q_key, "divine", float(quote.divine_value))
            if q_key != "chaos" and _is_positive_finite(quote.chaos_value):
                _set_quote_pair(q_key, "chaos", float(quote.chaos_value))

    all_nodes = set(_CORE_CURRENCIES) | target_keys
    for src in all_nodes:
        for dst in all_nodes:
            if src == dst or (src, dst) in pair_rates:
                continue
            src_ex = ex_value.get(src)
            dst_ex = ex_value.get(dst)
            if _is_positive_finite(src_ex) and _is_positive_finite(dst_ex):
                pair_rates[(src, dst)] = float(src_ex) / float(dst_ex)

    # Reciprocal fallback only when neither quote nor implied exalted ratio exists.
    for (src, dst), rate in list(pair_rates.items()):
        if (dst, src) not in pair_rates and _is_positive_finite(rate):
            pair_rates[(dst, src)] = 1.0 / rate

    return pair_rates


def best_conversion_route(
    amount: float,
    from_currency: str,
    to_currency: str,
    rates: CurrencyRates,
    quotes: list[EconomyQuote] | None = None,
) -> list[ConversionRoute]:
    """Compare direct and 2-hop routes via chaos/divine/exalted, sorted best-first.

    Missing or zero rates are skipped safely without raising.
    """
    if not _is_positive_finite(amount):
        return []
    amt = float(amount)
    src = normalize_currency_key(from_currency)
    dst = normalize_currency_key(to_currency)
    if not src or not dst:
        return []

    if src == dst:
        label = currency_display_label(src)
        return [
            ConversionRoute(
                path=label,
                output_amount=amt,
                effective_rate=1.0,
                hops=0,
                note="direct",
            )
        ]

    pair_rates = _build_pair_rates(rates, quotes, {src, dst})
    routes: list[ConversionRoute] = []

    src_lbl = currency_display_label(src)
    dst_lbl = currency_display_label(dst)

    direct_rate = pair_rates.get((src, dst))
    if _is_positive_finite(direct_rate):
        out_amt = amt * float(direct_rate)
        routes.append(
            ConversionRoute(
                path=f"{src_lbl} → {dst_lbl}",
                output_amount=out_amt,
                effective_rate=float(direct_rate),
                hops=1,
                note="direct",
            )
        )

    for mid in _CORE_CURRENCIES:
        if mid == src or mid == dst:
            continue
        r1 = pair_rates.get((src, mid))
        r2 = pair_rates.get((mid, dst))
        if not (_is_positive_finite(r1) and _is_positive_finite(r2)):
            continue
        eff_rate = float(r1) * float(r2)
        out_amt = amt * eff_rate
        mid_lbl = currency_display_label(mid)
        routes.append(
            ConversionRoute(
                path=f"{src_lbl} → {mid_lbl} → {dst_lbl}",
                output_amount=out_amt,
                effective_rate=eff_rate,
                hops=2,
                note=f"via {mid_lbl}",
            )
        )

    # Best output first; tie-break on fewer hops (with tiny epsilon for float equality).
    routes.sort(key=lambda r: (-round(r.output_amount, 9), r.hops, r.path))

    if len(routes) >= 2:
        best_out = routes[0].output_amount
        for idx, route in enumerate(routes):
            if idx == 0:
                if routes[1].output_amount > 0:
                    gain_pct = (best_out - routes[1].output_amount) / routes[1].output_amount * 100.0
                    if gain_pct >= 0.05:
                        route.note = f"+{gain_pct:.2f}%"
            else:
                if best_out > 0:
                    diff_pct = (route.output_amount - best_out) / best_out * 100.0
                    if abs(diff_pct) >= 0.05:
                        route.note = f"{diff_pct:.2f}%"

    return routes


def _resolve_exalted_value(quote: EconomyQuote, rates: CurrencyRates | None) -> float:
    if _is_positive_finite(quote.exalted_value):
        return float(quote.exalted_value)
    if rates is not None:
        if _is_positive_finite(quote.divine_value) and _is_positive_finite(rates.exalted_per_divine):
            return float(quote.divine_value) * float(rates.exalted_per_divine)
        if _is_positive_finite(quote.chaos_value) and _is_positive_finite(rates.exalted_per_chaos):
            return float(quote.chaos_value) * float(rates.exalted_per_chaos)
    return 0.0


def compute_flip_radar(
    quotes: list[EconomyQuote],
    rates: CurrencyRates | None = None,
    *,
    top_n: int = 15,
) -> list[FlipOpportunity]:
    """Rank directional flip/momentum candidates from poe.ninja mid-prices.

    Score formula: ``abs(change_7d) * log1p(volume_exalted)``.
    Every returned item is marked ``estimated=True`` because poe.ninja does not
    expose live Ange order-book bid/ask spreads.
    """
    if not quotes or top_n <= 0:
        return []

    opportunities: list[FlipOpportunity] = []
    for quote in quotes:
        if quote.change_7d is None or quote.volume_exalted is None:
            continue
        try:
            change_7d = float(quote.change_7d)
            volume_ex = float(quote.volume_exalted)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(change_7d) and math.isfinite(volume_ex)):
            continue
        if volume_ex <= 0.0:
            continue

        ex_val = _resolve_exalted_value(quote, rates)
        if ex_val <= 0.0:
            continue

        score = abs(change_7d) * math.log1p(volume_ex)
        if not math.isfinite(score) or score <= 0.0:
            continue

        opportunities.append(
            FlipOpportunity(
                name=quote.name,
                category=quote.category,
                exalted_value=ex_val,
                change_7d=change_7d,
                volume_exalted=volume_ex,
                score=score,
                estimated=True,
            )
        )

    opportunities.sort(key=lambda o: (-o.score, -o.volume_exalted, o.name.lower()))
    return opportunities[:top_n]


def compute_manual_ange_flip(
    buy_price_ex: float,
    sell_price_ex: float,
    quantity: float,
    gold_fee_per_trade: int = 0,
) -> ManualFlipResult:
    """Compute exact net Ex profit, ROI %, total Gold, and Ex per 10k Gold.

    A round-trip flip consists of 2 exchange trades (buy + sell), so
    ``total_gold = max(0, int(gold_fee_per_trade)) * 2``.
    """
    try:
        buy = float(buy_price_ex)
        sell = float(sell_price_ex)
        qty = float(quantity)
        fee = max(0, int(gold_fee_per_trade))
    except (TypeError, ValueError):
        return ManualFlipResult(net_profit_ex=0.0, roi_pct=0.0, total_gold=0, ex_per_10k_gold=0.0)

    if not (math.isfinite(buy) and math.isfinite(sell) and math.isfinite(qty)):
        return ManualFlipResult(net_profit_ex=0.0, roi_pct=0.0, total_gold=0, ex_per_10k_gold=0.0)

    if qty <= 0.0 or buy < 0.0 or sell < 0.0:
        return ManualFlipResult(net_profit_ex=0.0, roi_pct=0.0, total_gold=0, ex_per_10k_gold=0.0)

    total_buy = buy * qty
    net_profit = (sell - buy) * qty
    if net_profit == 0.0:
        net_profit = 0.0

    roi_pct = (net_profit / total_buy * 100.0) if total_buy > 0.0 else 0.0
    if roi_pct == 0.0:
        roi_pct = 0.0

    total_gold = fee * 2
    ex_per_10k = (net_profit / total_gold * 10_000.0) if total_gold > 0 else 0.0
    if ex_per_10k == 0.0:
        ex_per_10k = 0.0

    return ManualFlipResult(
        net_profit_ex=net_profit,
        roi_pct=roi_pct,
        total_gold=total_gold,
        ex_per_10k_gold=ex_per_10k,
    )

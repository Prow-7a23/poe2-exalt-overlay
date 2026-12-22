//! Pure currency conversion routing, Ange flip ROI, and momentum radar calculations.
//!
//! Exact port of v1.47.0 `poe2_exalt_overlay/exchange_calc.py`.

use poe2_core::models::{CurrencyRates, EconomyQuote};
use poe2_core::text::round_py;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

const CORE_CURRENCIES: [&str; 3] = ["exalted", "divine", "chaos"];

/// A single direct or multi-hop currency conversion route.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ConversionRoute {
    pub path: String,
    pub output_amount: f64,
    pub effective_rate: f64,
    pub hops: usize,
    #[serde(default)]
    pub note: String,
}

/// Directional momentum candidate derived from poe.ninja mid-price data.
///
/// Always marked `estimated = true` because poe.ninja publishes mid-prices
/// rather than live Ange order-book bid/ask depth.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FlipOpportunity {
    pub name: String,
    pub category: String,
    pub exalted_value: f64,
    pub change_7d: f64,
    pub volume_exalted: f64,
    pub score: f64,
    #[serde(default = "default_true")]
    pub estimated: bool,
}

fn default_true() -> bool {
    true
}

/// Exact result of a manual buy+sell Ange currency flip.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ManualFlipResult {
    pub net_profit_ex: f64,
    pub roi_pct: f64,
    pub total_gold: i64,
    pub ex_per_10k_gold: f64,
}

fn alias_lookup(key: &str) -> Option<&'static str> {
    match key {
        "ex" | "exa" | "exalt" | "exalted" | "exalted orb" => Some("exalted"),
        "div" | "divine" | "divine orb" => Some("divine"),
        "c" | "chaos" | "chaos orb" => Some("chaos"),
        _ => None,
    }
}

fn currency_label_lookup(norm: &str) -> Option<&'static str> {
    match norm {
        "exalted" => Some("Ex"),
        "divine" => Some("Div"),
        "chaos" => Some("Chaos"),
        _ => None,
    }
}

/// Python-compatible `str.title()` casing for ASCII/Unicode words.
pub(crate) fn title_case(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut start_of_word = true;
    for ch in input.chars() {
        if ch.is_alphabetic() {
            if start_of_word {
                for up in ch.to_uppercase() {
                    out.push(up);
                }
                start_of_word = false;
            } else {
                for lo in ch.to_lowercase() {
                    out.push(lo);
                }
            }
        } else {
            out.push(ch);
            start_of_word = true;
        }
    }
    out
}

/// Normalize a currency name/alias into a canonical lowercase key.
pub fn normalize_currency_key(name: &str) -> String {
    let cleaned = name
        .trim()
        .to_lowercase()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ");
    if cleaned.is_empty() {
        return String::new();
    }
    if let Some(canon) = alias_lookup(&cleaned) {
        return canon.to_string();
    }
    if let Some(base) = cleaned.strip_suffix(" orb") {
        let base_trimmed = base.trim();
        if let Some(canon) = alias_lookup(base_trimmed) {
            return canon.to_string();
        }
    }
    cleaned
}

/// Short human-readable label for a canonical currency key.
pub fn currency_display_label(key: &str) -> String {
    let norm = normalize_currency_key(key);
    if let Some(label) = currency_label_lookup(&norm) {
        return label.to_string();
    }
    if key.is_empty() {
        "?".to_string()
    } else {
        title_case(key.trim())
    }
}

fn is_positive_finite(val: f64) -> bool {
    val.is_finite() && val > 0.0
}

fn is_core(key: &str) -> bool {
    CORE_CURRENCIES.contains(&key)
}

fn build_pair_rates(
    rates: &CurrencyRates,
    quotes: Option<&[EconomyQuote]>,
    target_keys: &BTreeSet<String>,
) -> BTreeMap<(String, String), f64> {
    let mut ex_value: BTreeMap<String, f64> = BTreeMap::new();
    ex_value.insert("exalted".to_string(), 1.0);
    let mut pair_rates: BTreeMap<(String, String), f64> = BTreeMap::new();

    for (raw_k, &raw_v) in &rates.currency_to_exalted {
        let key = normalize_currency_key(raw_k);
        if !key.is_empty() && is_positive_finite(raw_v) {
            ex_value.insert(key, raw_v);
        }
    }
    if is_positive_finite(rates.exalted_per_divine) {
        ex_value.insert("divine".to_string(), rates.exalted_per_divine);
    }
    if is_positive_finite(rates.exalted_per_chaos) {
        ex_value.insert("chaos".to_string(), rates.exalted_per_chaos);
    }

    // Quotes can expose direct cross-rates (e.g. Divine Orb -> chaos_value)
    // that differ slightly from implied exalted ratios.
    if let Some(quote_list) = quotes {
        let set_quote_pair = |pair_rates: &mut BTreeMap<(String, String), f64>,
                              ex_value: &BTreeMap<String, f64>,
                              src_k: &str,
                              dst_k: &str,
                              q_val: f64| {
            let key = (src_k.to_string(), dst_k.to_string());
            if is_core(src_k) && is_core(dst_k) {
                if let (Some(&src_ex), Some(&dst_ex)) = (ex_value.get(src_k), ex_value.get(dst_k)) {
                    if is_positive_finite(src_ex) && is_positive_finite(dst_ex) {
                        let implied = src_ex / dst_ex;
                        if implied > 0.0 && (q_val - implied).abs() / implied < 0.01 {
                            pair_rates.entry(key).or_insert(implied);
                            return;
                        }
                    }
                }
            }
            pair_rates.entry(key).or_insert(q_val);
        };

        for quote in quote_list {
            let q_key = normalize_currency_key(&quote.name);
            if q_key.is_empty() || (!is_core(&q_key) && !target_keys.contains(&q_key)) {
                continue;
            }
            if q_key != "exalted" && is_positive_finite(quote.exalted_value) {
                set_quote_pair(
                    &mut pair_rates,
                    &ex_value,
                    &q_key,
                    "exalted",
                    quote.exalted_value,
                );
                ex_value.entry(q_key.clone()).or_insert(quote.exalted_value);
            }
            if q_key != "divine" && is_positive_finite(quote.divine_value) {
                set_quote_pair(
                    &mut pair_rates,
                    &ex_value,
                    &q_key,
                    "divine",
                    quote.divine_value,
                );
            }
            if q_key != "chaos" && is_positive_finite(quote.chaos_value) {
                set_quote_pair(
                    &mut pair_rates,
                    &ex_value,
                    &q_key,
                    "chaos",
                    quote.chaos_value,
                );
            }
        }
    }

    let mut all_nodes: BTreeSet<String> =
        CORE_CURRENCIES.iter().map(|s| (*s).to_string()).collect();
    for k in target_keys {
        all_nodes.insert(k.clone());
    }

    for src in &all_nodes {
        for dst in &all_nodes {
            if src == dst {
                continue;
            }
            let pair_key = (src.clone(), dst.clone());
            if pair_rates.contains_key(&pair_key) {
                continue;
            }
            if let (Some(&src_ex), Some(&dst_ex)) = (ex_value.get(src), ex_value.get(dst)) {
                if is_positive_finite(src_ex) && is_positive_finite(dst_ex) {
                    pair_rates.insert(pair_key, src_ex / dst_ex);
                }
            }
        }
    }

    // Reciprocal fallback only when neither quote nor implied exalted ratio exists.
    let snapshot: Vec<((String, String), f64)> =
        pair_rates.iter().map(|(k, &v)| (k.clone(), v)).collect();
    for ((src, dst), rate) in snapshot {
        let rev = (dst, src);
        if !pair_rates.contains_key(&rev) && is_positive_finite(rate) {
            pair_rates.insert(rev, 1.0 / rate);
        }
    }

    pair_rates
}

/// Compare direct and 2-hop routes via exalted/divine/chaos, sorted best-first.
///
/// Missing or zero rates are skipped safely.
pub fn best_conversion_route(
    amount: f64,
    from_currency: &str,
    to_currency: &str,
    rates: &CurrencyRates,
    quotes: Option<&[EconomyQuote]>,
) -> Vec<ConversionRoute> {
    if !is_positive_finite(amount) {
        return Vec::new();
    }
    let src = normalize_currency_key(from_currency);
    let dst = normalize_currency_key(to_currency);
    if src.is_empty() || dst.is_empty() {
        return Vec::new();
    }

    if src == dst {
        let label = currency_display_label(&src);
        return vec![ConversionRoute {
            path: label,
            output_amount: amount,
            effective_rate: 1.0,
            hops: 0,
            note: "direct".to_string(),
        }];
    }

    let mut targets = BTreeSet::new();
    targets.insert(src.clone());
    targets.insert(dst.clone());
    let pair_rates = build_pair_rates(rates, quotes, &targets);
    let mut routes = Vec::new();

    let src_lbl = currency_display_label(&src);
    let dst_lbl = currency_display_label(&dst);

    if let Some(&direct_rate) = pair_rates.get(&(src.clone(), dst.clone())) {
        if is_positive_finite(direct_rate) {
            routes.push(ConversionRoute {
                path: format!("{src_lbl} → {dst_lbl}"),
                output_amount: amount * direct_rate,
                effective_rate: direct_rate,
                hops: 1,
                note: "direct".to_string(),
            });
        }
    }

    for mid in CORE_CURRENCIES {
        if mid == src || mid == dst {
            continue;
        }
        let r1 = pair_rates.get(&(src.clone(), mid.to_string())).copied();
        let r2 = pair_rates.get(&(mid.to_string(), dst.clone())).copied();
        if let (Some(r1), Some(r2)) = (r1, r2) {
            if is_positive_finite(r1) && is_positive_finite(r2) {
                let eff_rate = r1 * r2;
                let mid_lbl = currency_display_label(mid);
                routes.push(ConversionRoute {
                    path: format!("{src_lbl} → {mid_lbl} → {dst_lbl}"),
                    output_amount: amount * eff_rate,
                    effective_rate: eff_rate,
                    hops: 2,
                    note: format!("via {mid_lbl}"),
                });
            }
        }
    }

    // Best output first; tie-break on fewer hops (rounded to 9 decimals with banker's rounding).
    routes.sort_by(|a, b| {
        let ra = -round_py(a.output_amount, 9);
        let rb = -round_py(b.output_amount, 9);
        ra.total_cmp(&rb)
            .then_with(|| a.hops.cmp(&b.hops))
            .then_with(|| a.path.cmp(&b.path))
    });

    if routes.len() >= 2 {
        let best_out = routes[0].output_amount;
        let second_out = routes[1].output_amount;
        if second_out > 0.0 {
            let gain_pct = (best_out - second_out) / second_out * 100.0;
            if gain_pct >= 0.05 {
                routes[0].note = format!("+{gain_pct:.2}%");
            }
        }
        for route in routes.iter_mut().skip(1) {
            if best_out > 0.0 {
                let diff_pct = (route.output_amount - best_out) / best_out * 100.0;
                if diff_pct.abs() >= 0.05 {
                    route.note = format!("{diff_pct:.2}%");
                }
            }
        }
    }

    routes
}

fn resolve_exalted_value(quote: &EconomyQuote, rates: Option<&CurrencyRates>) -> f64 {
    if is_positive_finite(quote.exalted_value) {
        return quote.exalted_value;
    }
    if let Some(r) = rates {
        if is_positive_finite(quote.divine_value) && is_positive_finite(r.exalted_per_divine) {
            return quote.divine_value * r.exalted_per_divine;
        }
        if is_positive_finite(quote.chaos_value) && is_positive_finite(r.exalted_per_chaos) {
            return quote.chaos_value * r.exalted_per_chaos;
        }
    }
    0.0
}

/// Rank directional flip/momentum candidates from poe.ninja mid-prices.
///
/// Score formula: `abs(change_7d) * ln_1p(volume_exalted)`.
/// Every returned item has `estimated = true`.
pub fn compute_flip_radar(
    quotes: &[EconomyQuote],
    rates: Option<&CurrencyRates>,
    top_n: usize,
) -> Vec<FlipOpportunity> {
    if quotes.is_empty() || top_n == 0 {
        return Vec::new();
    }

    let mut opportunities = Vec::new();
    for quote in quotes {
        let (Some(change_7d), Some(volume_ex)) = (quote.change_7d, quote.volume_exalted) else {
            continue;
        };
        if !(change_7d.is_finite() && volume_ex.is_finite()) || volume_ex <= 0.0 {
            continue;
        }

        let ex_val = resolve_exalted_value(quote, rates);
        if ex_val <= 0.0 {
            continue;
        }

        let score = change_7d.abs() * volume_ex.ln_1p();
        if !score.is_finite() || score <= 0.0 {
            continue;
        }

        opportunities.push(FlipOpportunity {
            name: quote.name.clone(),
            category: quote.category.clone(),
            exalted_value: ex_val,
            change_7d,
            volume_exalted: volume_ex,
            score,
            estimated: true,
        });
    }

    opportunities.sort_by(|a, b| {
        (-a.score)
            .total_cmp(&(-b.score))
            .then_with(|| (-a.volume_exalted).total_cmp(&(-b.volume_exalted)))
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
    });
    opportunities.truncate(top_n);
    opportunities
}

fn normalize_zero(v: f64) -> f64 {
    if v == 0.0 {
        0.0
    } else {
        v
    }
}

/// Compute exact net Ex profit, ROI %, total Gold, and Ex per 10k Gold.
///
/// A round-trip flip consists of 2 exchange trades (buy + sell), so
/// `total_gold = max(0, gold_fee_per_trade) * 2`.
pub fn compute_manual_ange_flip(
    buy_price_ex: f64,
    sell_price_ex: f64,
    quantity: f64,
    gold_fee_per_trade: i64,
) -> ManualFlipResult {
    let zero = ManualFlipResult {
        net_profit_ex: 0.0,
        roi_pct: 0.0,
        total_gold: 0,
        ex_per_10k_gold: 0.0,
    };

    if !(buy_price_ex.is_finite() && sell_price_ex.is_finite() && quantity.is_finite()) {
        return zero;
    }
    if quantity <= 0.0 || buy_price_ex < 0.0 || sell_price_ex < 0.0 {
        return zero;
    }

    let fee = gold_fee_per_trade.max(0);
    let total_buy = buy_price_ex * quantity;
    let net_profit = normalize_zero((sell_price_ex - buy_price_ex) * quantity);
    let roi_pct = normalize_zero(if total_buy > 0.0 {
        net_profit / total_buy * 100.0
    } else {
        0.0
    });
    let total_gold = fee.saturating_mul(2);
    let ex_per_10k = normalize_zero(if total_gold > 0 {
        net_profit / (total_gold as f64) * 10_000.0
    } else {
        0.0
    });

    ManualFlipResult {
        net_profit_ex: net_profit,
        roi_pct,
        total_gold,
        ex_per_10k_gold: ex_per_10k,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn currency_normalization_and_labels() {
        assert_eq!(normalize_currency_key("Ex"), "exalted");
        assert_eq!(normalize_currency_key("  EXALTED   ORB "), "exalted");
        assert_eq!(normalize_currency_key("Div"), "divine");
        assert_eq!(normalize_currency_key("c"), "chaos");
        assert_eq!(normalize_currency_key("Vaal Orb"), "vaal orb");
        assert_eq!(normalize_currency_key(""), "");
        assert_eq!(currency_display_label("exalted"), "Ex");
        assert_eq!(currency_display_label("divine orb"), "Div");
        assert_eq!(currency_display_label("c"), "Chaos");
        assert_eq!(currency_display_label("vaal orb"), "Vaal Orb");
        assert_eq!(currency_display_label(""), "?");
    }

    #[test]
    fn two_hop_beats_direct_with_divergent_quote() {
        let rates = CurrencyRates {
            league: "Standard".into(),
            exalted_per_divine: 300.0,
            exalted_per_chaos: 12.0,
            currency_to_exalted: [
                ("exalted".into(), 1.0),
                ("divine".into(), 300.0),
                ("chaos".into(), 12.0),
            ]
            .into_iter()
            .collect(),
            ..Default::default()
        };
        let quotes = vec![EconomyQuote {
            name: "Divine Orb".into(),
            base_type: "Divine Orb".into(),
            category: "Currency".into(),
            exalted_value: 300.0,
            divine_value: 1.0,
            chaos_value: 20.0,
            ..Default::default()
        }];
        let routes = best_conversion_route(1.0, "Div", "Chaos Orb", &rates, Some(&quotes));
        assert_eq!(routes.len(), 2);
        assert_eq!(routes[0].hops, 2);
        assert!((routes[0].output_amount - 25.0).abs() < 1e-12);
        assert!(routes[0].note.starts_with('+'));
        assert_eq!(routes[1].hops, 1);
        assert!((routes[1].output_amount - 20.0).abs() < 1e-12);
        assert!(routes[1].note.starts_with('-'));
    }

    #[test]
    fn skips_invalid_and_handles_same_currency() {
        let empty = CurrencyRates::default();
        assert!(best_conversion_route(10.0, "divine", "chaos", &empty, None).is_empty());
        assert!(best_conversion_route(0.0, "divine", "exalted", &empty, None).is_empty());
        let same = best_conversion_route(3.0, "ex", "Exalted Orb", &empty, None);
        assert_eq!(same.len(), 1);
        assert_eq!(same[0].hops, 0);
        assert_eq!(same[0].output_amount, 3.0);
        assert_eq!(same[0].note, "direct");
    }

    #[test]
    fn manual_flip_handles_loss_zero_gold_and_invalid() {
        let loss = compute_manual_ange_flip(10.0, 8.0, 5.0, 2500);
        assert_eq!(loss.net_profit_ex, -10.0);
        assert_eq!(loss.roi_pct, -20.0);
        assert_eq!(loss.total_gold, 5000);
        assert_eq!(loss.ex_per_10k_gold, -20.0);

        let no_gold = compute_manual_ange_flip(4.0, 5.0, 2.0, 0);
        assert_eq!(no_gold.total_gold, 0);
        assert_eq!(no_gold.ex_per_10k_gold, 0.0);

        let bad = compute_manual_ange_flip(10.0, 15.0, 0.0, 1000);
        assert_eq!(bad.net_profit_ex, 0.0);
        assert_eq!(bad.total_gold, 0);
    }
}

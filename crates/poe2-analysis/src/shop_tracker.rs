//! PoE 2 Merchant Shop / Public Stash listing tracker, profit ledger, and reprice ladder.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/shop_tracker.py`.
//! `item_content_fingerprint` reproduces Python's exact canonical JSON format
//! (`separators=(",",":")`, `ensure_ascii=True`, whole floats rendered as `123.0`,
//! exact dict insertion order) so SHA-256 hex digests match bit-for-bit.

use chrono::{DateTime, NaiveDateTime, Utc};
use once_cell::sync::Lazy;
use poe2_core::config::{get_config_dir, AppConfig};
use poe2_core::data_loader::atomic_write_text;
use poe2_core::i18n::t;
use poe2_core::models::{
    CurrencyRates, ParsedItem, ShopItemAudit, ShopScanResult, SoldShopEvent as BaseSoldShopEvent,
};
use poe2_core::text::round_py;
use poe2_economy::EconomyClient;
use poe2_matcher::{build_trade_site_url, StatMatcher, TradeQueryOptions};
use poe2_parser::{normalize_currency_alias, parse_trade_api_item};
use poe2_trade::{
    build_account_shop_query, convert_to_exalted, format_duration_short, parse_age_hours,
    Trade2Client,
};
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashMap};
use std::fmt::Write as FmtWrite;
use std::path::PathBuf;

static FP_WS_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+").expect("valid FP_WS_RE"));
static FP_NUM_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"[-+]?\d+(?:\.\d+)?").expect("valid FP_NUM_RE"));

/// Extended `SoldShopEvent` with optional ledger metadata matching v1.47.0 `shop_tracker.py`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SoldShopEvent {
    #[serde(flatten)]
    pub base: BaseSoldShopEvent,
    #[serde(default)]
    pub craft_cost_exalted: Option<f64>,
    #[serde(default)]
    pub item_class: String,
    #[serde(default)]
    pub divine_rate_at_sale: f64,
}

impl From<BaseSoldShopEvent> for SoldShopEvent {
    fn from(base: BaseSoldShopEvent) -> Self {
        Self {
            base,
            craft_cost_exalted: None,
            item_class: String::new(),
            divine_rate_at_sale: 0.0,
        }
    }
}

fn normalize_mod_template_for_fp(text: &str) -> String {
    let low = FP_WS_RE.replace_all(text.trim(), " ").to_lowercase();
    FP_NUM_RE.replace_all(&low, "#").into_owned()
}

/// Format a JSON string with Python's `json.dumps(..., ensure_ascii=True)` rules.
fn push_py_json_str(out: &mut String, s: &str) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\x08' => out.push_str("\\b"),
            '\x0c' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c if c.is_ascii() => out.push(c),
            c if (c as u32) <= 0xffff => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => {
                let mut buf = [0u16; 2];
                for unit in c.encode_utf16(&mut buf) {
                    let _ = write!(out, "\\u{unit:04x}");
                }
            }
        }
    }
    out.push('"');
}

/// Format a finite float matching Python `json.dumps` (whole numbers emitted with `.0`).
fn push_py_json_float(out: &mut String, val: f64) {
    if !val.is_finite() {
        if val.is_nan() {
            out.push_str("NaN");
        } else if val.is_sign_negative() {
            out.push_str("-Infinity");
        } else {
            out.push_str("Infinity");
        }
        return;
    }
    if val.fract() == 0.0 && val.abs() < 1e16 {
        let _ = write!(out, "{val:.1}");
    } else {
        let _ = write!(out, "{val}");
    }
}

fn cmp_f64_slice(a: &[f64], b: &[f64]) -> std::cmp::Ordering {
    for (xa, xb) in a.iter().zip(b.iter()) {
        let ord = xa.total_cmp(xb);
        if ord != std::cmp::Ordering::Equal {
            return ord;
        }
    }
    a.len().cmp(&b.len())
}

/// Return a stable SHA-256 hex fingerprint of an item's identity and modifiers.
///
/// Exact v1.47.0 Python canonical JSON parity:
/// - Dict order: `base_type`, `item_class`, `rarity`, `mods`
/// - `separators=(",",":")`, `ensure_ascii=True`
/// - Whole floats serialized with `.0`
pub fn item_content_fingerprint(item: &ParsedItem) -> String {
    let mut mod_parts: Vec<(&str, String, Vec<f64>)> = item
        .mods
        .iter()
        .map(|m| {
            let origin = m.origin.as_str();
            let src_txt = if !m.clean_text.is_empty() {
                &m.clean_text
            } else {
                &m.raw_text
            };
            let tmpl = normalize_mod_template_for_fp(src_txt);
            let vals: Vec<f64> = m.values.iter().map(|&v| round_py(v, 4)).collect();
            (origin, tmpl, vals)
        })
        .collect();

    mod_parts.sort_by(|a, b| {
        a.0.cmp(b.0)
            .then_with(|| a.1.cmp(&b.1))
            .then_with(|| cmp_f64_slice(&a.2, &b.2))
    });

    let base_type = FP_WS_RE
        .replace_all(item.base_type.trim(), " ")
        .to_lowercase();
    let item_class = FP_WS_RE
        .replace_all(item.item_class.trim(), " ")
        .to_lowercase();
    let rarity = item.rarity.trim().to_lowercase();

    let mut canonical = String::with_capacity(256);
    canonical.push_str("{\"base_type\":");
    push_py_json_str(&mut canonical, &base_type);
    canonical.push_str(",\"item_class\":");
    push_py_json_str(&mut canonical, &item_class);
    canonical.push_str(",\"rarity\":");
    push_py_json_str(&mut canonical, &rarity);
    canonical.push_str(",\"mods\":[");
    for (i, (origin, tmpl, vals)) in mod_parts.iter().enumerate() {
        if i > 0 {
            canonical.push(',');
        }
        canonical.push('[');
        push_py_json_str(&mut canonical, origin);
        canonical.push(',');
        push_py_json_str(&mut canonical, tmpl);
        canonical.push_str(",[");
        for (j, &v) in vals.iter().enumerate() {
            if j > 0 {
                canonical.push(',');
            }
            push_py_json_float(&mut canonical, v);
        }
        canonical.push_str("]]");
    }
    canonical.push_str("]}");

    let digest = Sha256::digest(canonical.as_bytes());
    hex::encode(digest)
}

/// Aggregated profit & velocity metrics computed from sold shop events.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct ProfitLedger {
    pub today_exalted: f64,
    pub today_divines_at_sale: f64,
    pub today_divines_current: f64,
    pub week_exalted: f64,
    pub week_divines_at_sale: f64,
    pub week_divines_current: f64,
    pub league_exalted: f64,
    pub league_divines_at_sale: f64,
    pub league_divines_current: f64,
    pub total_craft_cost_exalted: f64,
    pub net_profit_exalted: f64,
    pub net_profit_divines_current: f64,
    pub sold_count: usize,
    pub today_count: usize,
    pub week_count: usize,
    pub avg_sell_hours: Option<f64>,
    pub by_category: BTreeMap<String, (usize, f64)>,
}

/// Backwards-compatible alias matching Python's `ProfitLedgerSummary`.
pub type ProfitLedgerSummary = ProfitLedger;

fn parse_iso_utc(raw: &str) -> Option<DateTime<Utc>> {
    let txt = raw.trim();
    if txt.is_empty() {
        return None;
    }
    if let Ok(dt) = DateTime::parse_from_rfc3339(txt) {
        return Some(dt.with_timezone(&Utc));
    }
    let norm = txt
        .strip_suffix('Z')
        .map(|s| format!("{s}+00:00"))
        .unwrap_or_else(|| txt.to_string());
    if let Ok(dt) = DateTime::parse_from_rfc3339(&norm) {
        return Some(dt.with_timezone(&Utc));
    }
    if let Ok(naive) = NaiveDateTime::parse_from_str(txt, "%Y-%m-%dT%H:%M:%S") {
        return Some(DateTime::<Utc>::from_naive_utc_and_offset(naive, Utc));
    }
    None
}

/// Compute Today / 7d / League revenue, net profit, sell duration, and category breakdown.
pub fn compute_profit_ledger(
    events: &[SoldShopEvent],
    rates: Option<&CurrencyRates>,
    now: Option<DateTime<Utc>>,
) -> ProfitLedger {
    let now_dt = now.unwrap_or_else(Utc::now);
    let week_cutoff = now_dt - chrono::Duration::days(7);
    let current_div_rate = rates
        .map(|r| r.exalted_per_divine)
        .filter(|&v| v > 0.0)
        .unwrap_or(0.0);

    let mut today_ex = 0.0;
    let mut today_div_sale = 0.0;
    let mut week_ex = 0.0;
    let mut week_div_sale = 0.0;
    let mut league_ex = 0.0;
    let mut league_div_sale = 0.0;
    let mut total_craft = 0.0;
    let mut today_cnt = 0usize;
    let mut week_cnt = 0usize;
    let mut durations: Vec<f64> = Vec::new();
    let mut cat_agg: HashMap<String, (usize, f64)> = HashMap::new();

    for ev in events {
        let ex_val = ev.base.listed_exalted;
        let eff_sale_rate = if ev.divine_rate_at_sale > 0.0 {
            ev.divine_rate_at_sale
        } else {
            current_div_rate
        };
        let div_at_sale = if eff_sale_rate > 0.0 {
            ex_val / eff_sale_rate
        } else {
            0.0
        };

        league_ex += ex_val;
        league_div_sale += div_at_sale;

        if let Some(cost) = ev.craft_cost_exalted {
            total_craft += cost.max(0.0);
        }
        if let Some(dur) = ev.base.duration_hours {
            if dur >= 0.0 {
                durations.push(dur);
            }
        }

        let cat = if !ev.item_class.trim().is_empty() {
            ev.item_class.trim().to_string()
        } else {
            "Other".to_string()
        };
        let bucket = cat_agg.entry(cat).or_insert((0, 0.0));
        bucket.0 += 1;
        bucket.1 += ex_val;

        if let Some(sold_dt) = parse_iso_utc(&ev.base.sold_detected_at) {
            if sold_dt.date_naive() == now_dt.date_naive() {
                today_ex += ex_val;
                today_div_sale += div_at_sale;
                today_cnt += 1;
            }
            if sold_dt >= week_cutoff {
                week_ex += ex_val;
                week_div_sale += div_at_sale;
                week_cnt += 1;
            }
        }
    }

    let net_ex = league_ex - total_craft;
    let div_cur = |v: f64| {
        if current_div_rate > 0.0 {
            round_py(v / current_div_rate, 3)
        } else {
            0.0
        }
    };
    let avg_h = if !durations.is_empty() {
        Some(round_py(
            durations.iter().sum::<f64>() / durations.len() as f64,
            2,
        ))
    } else {
        None
    };

    let by_category: BTreeMap<String, (usize, f64)> = cat_agg
        .into_iter()
        .map(|(k, (cnt, val))| (k, (cnt, round_py(val, 2))))
        .collect();

    ProfitLedger {
        today_exalted: round_py(today_ex, 2),
        today_divines_at_sale: round_py(today_div_sale, 3),
        today_divines_current: div_cur(today_ex),
        week_exalted: round_py(week_ex, 2),
        week_divines_at_sale: round_py(week_div_sale, 3),
        week_divines_current: div_cur(week_ex),
        league_exalted: round_py(league_ex, 2),
        league_divines_at_sale: round_py(league_div_sale, 3),
        league_divines_current: div_cur(league_ex),
        total_craft_cost_exalted: round_py(total_craft, 2),
        net_profit_exalted: round_py(net_ex, 2),
        net_profit_divines_current: div_cur(net_ex),
        sold_count: events.len(),
        today_count: today_cnt,
        week_count: week_cnt,
        avg_sell_hours: avg_h,
        by_category,
    }
}

pub fn shop_verdict_label(verdict: &str) -> String {
    let key = format!("shop.verdict.{verdict}");
    let res = t(&key);
    if res == key {
        verdict.to_string()
    } else {
        res
    }
}

/// Compare listed price vs market price -> `(verdict, label, diff_pct, suggested_ex, stale)`.
pub fn evaluate_pricing_verdict(
    listed_exalted: f64,
    market_exalted: Option<f64>,
    age_hours: Option<f64>,
) -> (String, String, Option<f64>, Option<f64>, bool) {
    let stale = age_hours.is_some_and(|h| h >= 48.0);
    let Some(market) = market_exalted.filter(|&m| m > 0.0) else {
        let v = if stale { "stale" } else { "pending" };
        return (v.to_string(), shop_verdict_label(v), None, None, stale);
    };
    if listed_exalted <= 0.0 {
        let v = if stale { "stale" } else { "pending" };
        return (v.to_string(), shop_verdict_label(v), None, None, stale);
    }

    let diff_pct = round_py(((listed_exalted - market) / market) * 100.0, 1);
    let suggested = round_exalted_price(market);

    let verdict = if diff_pct <= -35.0 {
        "very_low"
    } else if diff_pct <= -15.0 {
        "low"
    } else if diff_pct <= 15.0 {
        "fair"
    } else if diff_pct <= 40.0 {
        "high"
    } else {
        "very_high"
    };
    (
        verdict.to_string(),
        shop_verdict_label(verdict),
        Some(diff_pct),
        Some(suggested),
        stale,
    )
}

fn sell_speed_hint(duration_hours: Option<f64>) -> String {
    let Some(h) = duration_hours else {
        return t("shop.speed.unknown");
    };
    if h < 0.25 {
        t("shop.speed.very_fast")
    } else if h < 2.0 {
        t("shop.speed.fast")
    } else if h < 24.0 {
        t("shop.speed.normal")
    } else {
        t("shop.speed.slow")
    }
}

/// Automated reprice recommendation for a shop listing.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RepriceRecommendation {
    pub listing_id: String,
    pub current_exalted: f64,
    pub recommended_exalted: Option<f64>,
    pub cut_pct: i32,
    pub action: String,
    pub protected: bool,
    pub reason_key: String,
}

fn round_exalted_price(value: f64) -> f64 {
    if value >= 10.0 {
        round_py(value, 0)
    } else {
        round_py(value, 1)
    }
}

fn is_protected_chase_item(item: &ParsedItem) -> bool {
    use poe2_core::models::ModOrigin;
    if item.unrevealed_desecrated {
        return true;
    }

    let mut t1_explicit_count = 0usize;
    let mut unique_roll_ratios = Vec::new();
    for mod_entry in &item.mods {
        if matches!(
            mod_entry.origin,
            ModOrigin::Fractured | ModOrigin::Desecrated
        ) || mod_entry.affix_type.as_deref() == Some("desecrated")
        {
            return true;
        }
        if mod_entry.origin == ModOrigin::Explicit && mod_entry.tier == Some(1) {
            t1_explicit_count += 1;
        }
        if item.rarity == "Unique" {
            if let (Some(lo), Some(hi), Some(&val)) = (
                mod_entry.roll_min,
                mod_entry.roll_max,
                mod_entry.values.first(),
            ) {
                if hi > lo {
                    unique_roll_ratios.push(((val - lo) / (hi - lo)).clamp(0.0, 1.0));
                }
            }
        }
    }

    if t1_explicit_count >= 2 {
        return true;
    }
    if item.rarity == "Unique" && !unique_roll_ratios.is_empty() {
        let avg = unique_roll_ratios.iter().sum::<f64>() / unique_roll_ratios.len() as f64;
        if avg >= 0.75 {
            return true;
        }
    }
    false
}

/// Produce a reprice suggestion for a single `ShopItemAudit`.
/// `cut_pct` sign rule: reductions are negative (`-10`, `-20`, `-35`), raises are positive.
pub fn compute_reprice_suggestion(
    audit: &ShopItemAudit,
    median_exalted: Option<f64>,
) -> RepriceRecommendation {
    let current = audit.listed_exalted;
    let protected = is_protected_chase_item(&audit.item);
    let market_ex = median_exalted.filter(|&v| v > 0.0).or(audit.market_exalted);

    let (verdict, eval_stale) = if let Some(med) = median_exalted.filter(|&v| v > 0.0) {
        if current > 0.0 {
            let (v, _, _, _, s) = evaluate_pricing_verdict(current, Some(med), audit.age_hours);
            (v, s)
        } else {
            (audit.verdict.clone(), audit.stale)
        }
    } else {
        (audit.verdict.clone(), audit.stale)
    };

    if matches!(verdict.as_str(), "very_low" | "low") {
        if let Some(mx) = market_ex.filter(|&v| v > 0.0) {
            let rec = round_exalted_price(mx);
            let raise_pct = if current > 0.0 {
                round_py(((rec - current) / current) * 100.0, 0) as i32
            } else {
                0
            };
            return RepriceRecommendation {
                listing_id: audit.listing_id.clone(),
                current_exalted: current,
                recommended_exalted: Some(rec),
                cut_pct: raise_pct.max(0),
                action: "raise".to_string(),
                protected,
                reason_key: "dash.shop.reprice.raise".to_string(),
            };
        }
    }

    let age_hours = audit.age_hours.or_else(|| {
        if eval_stale || audit.stale || verdict == "stale" {
            Some(48.0)
        } else {
            None
        }
    });

    if let Some(age) = age_hours {
        if age >= 24.0 {
            if protected {
                return RepriceRecommendation {
                    listing_id: audit.listing_id.clone(),
                    current_exalted: current,
                    recommended_exalted: None,
                    cut_pct: 0,
                    action: "recheck".to_string(),
                    protected: true,
                    reason_key: "dash.shop.reprice.recheck".to_string(),
                };
            }
            let cut = if age >= 72.0 {
                -35
            } else if age >= 48.0 {
                -20
            } else {
                -10
            };
            if current <= 0.0 {
                return RepriceRecommendation {
                    listing_id: audit.listing_id.clone(),
                    current_exalted: current,
                    recommended_exalted: None,
                    cut_pct: 0,
                    action: "recheck".to_string(),
                    protected: false,
                    reason_key: "dash.shop.reprice.recheck".to_string(),
                };
            }
            let raw_rec = current * (1.0 + cut as f64 / 100.0);
            if raw_rec < 0.5 {
                return RepriceRecommendation {
                    listing_id: audit.listing_id.clone(),
                    current_exalted: current,
                    recommended_exalted: None,
                    cut_pct: cut,
                    action: "disenchant".to_string(),
                    protected: false,
                    reason_key: "dash.shop.reprice.disenchant".to_string(),
                };
            }
            return RepriceRecommendation {
                listing_id: audit.listing_id.clone(),
                current_exalted: current,
                recommended_exalted: Some(round_exalted_price(raw_rec)),
                cut_pct: cut,
                action: "lower".to_string(),
                protected: false,
                reason_key: "dash.shop.reprice.lower".to_string(),
            };
        }
    }

    RepriceRecommendation {
        listing_id: audit.listing_id.clone(),
        current_exalted: current,
        recommended_exalted: None,
        cut_pct: 0,
        action: "hold".to_string(),
        protected,
        reason_key: "dash.shop.reprice.hold".to_string(),
    }
}

/// Build a `listing_id -> RepriceRecommendation` map matching v1.47.0 `build_reprice_ladder`.
pub fn build_reprice_ladder(audits: &[ShopItemAudit]) -> BTreeMap<String, RepriceRecommendation> {
    let mut ladder = BTreeMap::new();
    for audit in audits {
        if audit.listing_id.is_empty() {
            continue;
        }
        ladder.insert(
            audit.listing_id.clone(),
            compute_reprice_suggestion(audit, None),
        );
    }
    ladder
}

/// Persistent atomic JSON store for shop active snapshots and sold event history.
#[derive(Debug, Clone)]
pub struct ShopHistoryStore {
    pub path: PathBuf,
    pub max_sold_history: usize,
}

impl ShopHistoryStore {
    pub fn new(snapshot_path: Option<PathBuf>, max_sold_history: usize) -> Self {
        Self {
            path: snapshot_path.unwrap_or_else(|| get_config_dir().join("shop_snapshots.json")),
            max_sold_history: max_sold_history.max(1),
        }
    }

    pub fn load_all(&self) -> Map<String, Value> {
        if !self.path.exists() {
            return Map::new();
        }
        let Ok(raw) = std::fs::read_to_string(&self.path) else {
            return Map::new();
        };
        match serde_json::from_str::<Value>(&raw) {
            Ok(Value::Object(map)) => map,
            _ => Map::new(),
        }
    }

    pub fn save_all(&self, data: &Map<String, Value>) -> std::io::Result<()> {
        let content = serde_json::to_string_pretty(&Value::Object(data.clone()))
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
        atomic_write_text(&self.path, &content)
    }

    pub fn event_from_json(val: &Value) -> SoldShopEvent {
        let obj = val.as_object();
        let get_str = |k: &str| {
            obj.and_then(|o| o.get(k))
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string()
        };
        let get_f64 = |k: &str| obj.and_then(|o| o.get(k)).and_then(Value::as_f64);
        let craft_cost = get_f64("craft_cost_exalted").map(|c| round_py(c.max(0.0), 2));
        let dur_text = {
            let s = get_str("duration_text");
            if s.is_empty() {
                "?".to_string()
            } else {
                s
            }
        };
        SoldShopEvent {
            base: BaseSoldShopEvent {
                listing_id: get_str("listing_id"),
                title: get_str("title"),
                tab_name: get_str("tab_name"),
                listed_exalted: get_f64("listed_exalted").unwrap_or(0.0),
                listed_raw: get_str("listed_raw"),
                first_seen: get_str("first_seen"),
                sold_detected_at: get_str("sold_detected_at"),
                duration_hours: get_f64("duration_hours"),
                duration_text: dur_text,
                speed_hint: get_str("speed_hint"),
            },
            craft_cost_exalted: craft_cost,
            item_class: get_str("item_class"),
            divine_rate_at_sale: get_f64("divine_rate_at_sale").unwrap_or(0.0),
        }
    }

    pub fn load_sold_events(&self, league: &str, account_name: &str) -> Vec<SoldShopEvent> {
        let all = self.load_all();
        let key = format!("{league}::{}", account_name.trim().to_lowercase());
        all.get(&key)
            .and_then(|b| b.get("sold"))
            .and_then(Value::as_array)
            .map(|arr| arr.iter().map(Self::event_from_json).collect())
            .unwrap_or_default()
    }

    pub fn update_snapshots(
        &self,
        league: &str,
        account_name: &str,
        audits: &[ShopItemAudit],
        total_listed: usize,
        divine_rate: f64,
    ) -> Vec<SoldShopEvent> {
        let mut all_snaps = self.load_all();
        let key = format!("{league}::{}", account_name.trim().to_lowercase());
        let prev_bucket = all_snaps.get(&key).and_then(Value::as_object);
        let prev_active: HashMap<String, Value> = prev_bucket
            .and_then(|b| b.get("active"))
            .and_then(Value::as_object)
            .map(|m| m.iter().map(|(k, v)| (k.clone(), v.clone())).collect())
            .unwrap_or_default();
        let prev_sold_raw: Vec<Value> = prev_bucket
            .and_then(|b| b.get("sold"))
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();

        let now_iso = Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Secs, true);

        let mut new_active: Map<String, Value> = Map::new();
        for a in audits {
            if a.listing_id.is_empty() {
                continue;
            }
            let prev_first = prev_active
                .get(&a.listing_id)
                .and_then(|r| r.get("first_seen"))
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty());
            let first_seen = prev_first
                .or_else(|| (!a.indexed.is_empty()).then_some(a.indexed.as_str()))
                .unwrap_or(&now_iso)
                .to_string();
            let amt_txt = if a.listed_amount.fract() == 0.0 {
                format!("{:.0}", a.listed_amount)
            } else {
                format!("{}", a.listed_amount)
            };
            let fp = item_content_fingerprint(&a.item);
            new_active.insert(
                a.listing_id.clone(),
                json!({
                    "title": a.item.display_title(),
                    "tab_name": a.tab_name,
                    "listed_exalted": a.listed_exalted,
                    "listed_raw": format!("{amt_txt} {}", a.listed_currency).trim().to_string(),
                    "indexed": a.indexed,
                    "first_seen": first_seen,
                    "fingerprint": fp,
                    "item_class": a.item.item_class,
                }),
            );
        }

        let mut new_sold: Vec<Value> = Vec::new();
        // Suppress false sold events when a listing is repriced or moved (same content fingerprint).
        if !prev_active.is_empty() && total_listed <= audits.len() {
            let mut new_ids_by_fp: HashMap<String, Vec<String>> = HashMap::new();
            for (lid, rec) in &new_active {
                if prev_active.contains_key(lid) {
                    continue;
                }
                if let Some(fp) = rec
                    .get("fingerprint")
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                {
                    new_ids_by_fp
                        .entry(fp.to_string())
                        .or_default()
                        .push(lid.clone());
                }
            }

            for (lid, old_rec) in &prev_active {
                if new_active.contains_key(lid) {
                    continue;
                }
                let old_fp = old_rec
                    .get("fingerprint")
                    .and_then(Value::as_str)
                    .unwrap_or("");
                if !old_fp.is_empty() {
                    if let Some(queue) = new_ids_by_fp.get_mut(old_fp) {
                        if !queue.is_empty() {
                            let matched_new_lid = queue.remove(0);
                            let old_first = old_rec
                                .get("first_seen")
                                .or_else(|| old_rec.get("indexed"))
                                .and_then(Value::as_str)
                                .unwrap_or("");
                            if !old_first.is_empty() {
                                if let Some(Value::Object(new_obj)) =
                                    new_active.get_mut(&matched_new_lid)
                                {
                                    new_obj.insert(
                                        "first_seen".to_string(),
                                        Value::String(old_first.to_string()),
                                    );
                                }
                            }
                            continue;
                        }
                    }
                }

                let first_seen = old_rec
                    .get("first_seen")
                    .or_else(|| old_rec.get("indexed"))
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                    .unwrap_or(&now_iso);
                let dur_h = parse_age_hours(first_seen);
                new_sold.push(json!({
                    "listing_id": lid,
                    "title": old_rec.get("title").and_then(Value::as_str).filter(|s| !s.is_empty()).unwrap_or(&t("shop.unknown_item")),
                    "tab_name": old_rec.get("tab_name").and_then(Value::as_str).filter(|s| !s.is_empty()).unwrap_or(&t("shop.default_tab")),
                    "listed_exalted": old_rec.get("listed_exalted").and_then(Value::as_f64).unwrap_or(0.0),
                    "listed_raw": old_rec.get("listed_raw").and_then(Value::as_str).unwrap_or(""),
                    "first_seen": first_seen,
                    "sold_detected_at": now_iso,
                    "duration_hours": dur_h.map(|h| round_py(h, 2)),
                    "duration_text": format_duration_short(dur_h),
                    "speed_hint": sell_speed_hint(dur_h),
                    "craft_cost_exalted": Value::Null,
                    "item_class": old_rec.get("item_class").and_then(Value::as_str).unwrap_or(""),
                    "divine_rate_at_sale": round_py(divine_rate, 4),
                }));
            }
        }

        let mut combined = new_sold;
        combined.extend(prev_sold_raw);
        combined.truncate(self.max_sold_history);

        all_snaps.insert(
            key,
            json!({
                "updated_at": now_iso,
                "active": Value::Object(new_active),
                "sold": Value::Array(combined.clone()),
            }),
        );
        let _ = self.save_all(&all_snaps);

        combined.iter().map(Self::event_from_json).collect()
    }

    pub fn update_sale_craft_cost(
        &self,
        league: &str,
        account: &str,
        listing_id: &str,
        cost_ex: Option<f64>,
    ) -> bool {
        if listing_id.is_empty() {
            return false;
        }
        let mut all_snaps = self.load_all();
        let key = format!("{league}::{}", account.trim().to_lowercase());
        let Some(Value::Object(bucket)) = all_snaps.get_mut(&key) else {
            return false;
        };
        let Some(Value::Array(sold_list)) = bucket.get_mut("sold") else {
            return false;
        };

        let new_val = match cost_ex {
            Some(c) => json!(round_py(c.max(0.0), 2)),
            None => Value::Null,
        };
        let mut updated = false;
        for rec in sold_list.iter_mut() {
            if let Some(obj) = rec.as_object_mut() {
                if obj.get("listing_id").and_then(Value::as_str) == Some(listing_id) {
                    obj.insert("craft_cost_exalted".to_string(), new_val);
                    updated = true;
                    break;
                }
            }
        }
        if updated {
            let _ = self.save_all(&all_snaps);
        }
        updated
    }
}

/// Merchant Shop / Public Stash tracker coordinating Trade2, Economy API, and `ShopHistoryStore`.
pub struct ShopTracker<'a> {
    pub config: &'a AppConfig,
    pub economy: &'a EconomyClient,
    pub matcher: &'a StatMatcher,
    pub trade: &'a Trade2Client,
    pub store: ShopHistoryStore,
}

impl<'a> ShopTracker<'a> {
    pub fn new(
        config: &'a AppConfig,
        economy: &'a EconomyClient,
        matcher: &'a StatMatcher,
        trade: &'a Trade2Client,
        snapshot_path: Option<PathBuf>,
        max_sold_history: usize,
    ) -> Self {
        Self {
            config,
            economy,
            matcher,
            trade,
            store: ShopHistoryStore::new(snapshot_path, max_sold_history),
        }
    }

    pub async fn load_cached_sold_events(
        &self,
        account_name: &str,
        league_override: Option<&str>,
    ) -> Vec<SoldShopEvent> {
        let target = league_override.unwrap_or(&self.config.league);
        let league = self.economy.resolve_league(target).await;
        self.store.load_sold_events(&league, account_name)
    }

    pub async fn update_sale_craft_cost(
        &self,
        league: &str,
        account: &str,
        listing_id: &str,
        cost_ex: Option<f64>,
    ) -> bool {
        if self
            .store
            .update_sale_craft_cost(league, account, listing_id, cost_ex)
        {
            return true;
        }
        let resolved = self
            .economy
            .resolve_league(if league.is_empty() {
                &self.config.league
            } else {
                league
            })
            .await;
        self.store
            .update_sale_craft_cost(&resolved, account, listing_id, cost_ex)
    }

    async fn instant_market_price(
        &self,
        league: &str,
        audit: &ShopItemAudit,
    ) -> (Option<f64>, String, String) {
        let item = &audit.item;
        if item.unidentified && item.rarity == "Unique" {
            let cands = self
                .economy
                .lookup_unidentified_unique(league, &item.base_type)
                .await;
            if cands.len() == 1 {
                let src = if cands[0].source.is_empty() {
                    "poe.ninja".to_string()
                } else {
                    cands[0].source.clone()
                };
                return (
                    Some(cands[0].exalted_value),
                    src,
                    poe2_core::i18n::t_args("shop.note.unid_single", &[("name", &cands[0].name)]),
                );
            }
            if cands.len() > 1 {
                let mut vals: Vec<f64> = cands
                    .iter()
                    .map(|c| c.exalted_value)
                    .filter(|&v| v > 0.0)
                    .collect();
                if !vals.is_empty() {
                    vals.sort_by(|a, b| a.total_cmp(b));
                    let mid = round_py(vals[vals.len() / 2], 1);
                    let src = if cands[0].source.is_empty() {
                        "poe.ninja".to_string()
                    } else {
                        cands[0].source.clone()
                    };
                    let cnt = cands.len().to_string();
                    let lo = vals[0].to_string();
                    let hi = vals[vals.len() - 1].to_string();
                    return (
                        Some(mid),
                        src,
                        poe2_core::i18n::t_args(
                            "shop.note.unid_multi",
                            &[("count", &cnt), ("lo", &lo), ("hi", &hi)],
                        ),
                    );
                }
            }
            return (None, "pending".to_string(), String::new());
        }

        let is_eligible = matches!(item.rarity.as_str(), "Unique" | "Currency")
            || matches!(
                item.item_class.as_str(),
                "Runes"
                    | "Soul Cores"
                    | "Socketable"
                    | "Stackable Currency"
                    | "Precursor Tablets"
                    | "Waystones"
                    | "Charms"
                    | "Life Flasks"
                    | "Mana Flasks"
                    | "Jewels"
            )
            || (item.rarity == "Normal"
                && (item.base_type.contains("Rune") || item.base_type.contains("Soul Core")));
        if !is_eligible {
            return (None, "pending".to_string(), String::new());
        }

        if let Some(q) = self.economy.lookup_item(league, item).await {
            if q.exalted_value > 0.0 {
                let note = if item.rarity == "Unique" {
                    t("shop.note.unique_avg")
                } else {
                    String::new()
                };
                let src = if q.source.is_empty() {
                    "poe.ninja".to_string()
                } else {
                    q.source
                };
                return (Some(round_py(q.exalted_value, 2)), src, note);
            }
        }
        (None, "pending".to_string(), String::new())
    }

    pub async fn scan_shop(
        &self,
        account_name: &str,
        league_override: Option<&str>,
        max_items: usize,
    ) -> ShopScanResult {
        let acct = account_name.trim();
        let target_league = league_override.unwrap_or(&self.config.league);
        let league = self.economy.resolve_league(target_league).await;
        self.economy.ensure_loaded(&league, false, false).await;
        let rates = self.economy.get_rates(&league).await;

        let shop_url = build_trade_site_url(&league, &build_account_shop_query(acct, "any"));
        if acct.is_empty() {
            return ShopScanResult {
                account_name: String::new(),
                league,
                shop_trade_url: shop_url,
                error: Some(t("trade.enter_account")),
                ..Default::default()
            };
        }

        self.trade.set_poesessid(&self.config.poesessid);
        let raw = self
            .trade
            .fetch_account_listings(&league, acct, max_items)
            .await;
        if let Some(err) = raw.error {
            let sold = self
                .store
                .load_sold_events(&league, acct)
                .into_iter()
                .map(|e| e.base)
                .collect();
            return ShopScanResult {
                account_name: acct.to_string(),
                league,
                shop_trade_url: if raw.shop_trade_url.is_empty() {
                    shop_url
                } else {
                    raw.shop_trade_url
                },
                sold_events: sold,
                error: Some(err),
                ..Default::default()
            };
        }

        let mut audits: Vec<ShopItemAudit> = Vec::new();
        let mut tabs_seen: Vec<String> = Vec::new();
        for entry in &raw.entries {
            let Some(entry_obj) = entry.as_object() else {
                continue;
            };
            let listing_obj = entry_obj.get("listing");
            let item_obj = entry_obj.get("item").unwrap_or(&Value::Null);
            let price_obj = listing_obj.and_then(|l| l.get("price"));
            let amount = price_obj
                .and_then(|p| p.get("amount"))
                .and_then(|v| v.as_f64().or_else(|| v.as_str()?.parse().ok()))
                .unwrap_or(0.0);
            let raw_cur = price_obj
                .and_then(|p| p.get("currency"))
                .and_then(Value::as_str)
                .unwrap_or("exalted");
            let currency = normalize_currency_alias(raw_cur);
            let listed_ex = if amount > 0.0 {
                convert_to_exalted(amount, &currency, &rates)
            } else {
                0.0
            };

            let stash = listing_obj.and_then(|l| l.get("stash"));
            let tab_name = stash
                .and_then(|s| s.get("name"))
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty())
                .map(str::to_string)
                .unwrap_or_else(|| t("shop.default_tab"));
            if !tabs_seen.contains(&tab_name) {
                tabs_seen.push(tab_name.clone());
            }

            let indexed = listing_obj
                .and_then(|l| l.get("indexed"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string();
            let age_hours = parse_age_hours(&indexed);
            let age_text = format_duration_short(age_hours);
            let fee = listing_obj
                .and_then(|l| l.get("fee"))
                .and_then(Value::as_i64);
            let method = listing_obj
                .and_then(|l| l.get("method"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let status = listing_obj
                .and_then(|l| l.get("status"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let sale_type = if fee.is_some() || method == "securable" || status == "securable" {
                "securable"
            } else {
                "whisper"
            };

            let parsed_item = parse_trade_api_item(item_obj, listing_obj);
            let filter_rows = self
                .matcher
                .build_filter_rows(&parsed_item, self.config.min_roll_ratio);
            let use_base = matches!(parsed_item.rarity.as_str(), "Unique" | "Normal")
                || parsed_item.item_class.is_empty();
            let q_opts = TradeQueryOptions {
                use_base_type: use_base,
                match_all: false,
                instant_only: self.config.instant_buyout_only,
                rarity_filter: (parsed_item.rarity == "Unique").then(|| "unique".to_string()),
                ..Default::default()
            };
            let q_payload = self
                .matcher
                .build_trade_query(&parsed_item, &filter_rows, &q_opts);
            let item_trade_url = build_trade_site_url(&league, &q_payload);

            let mut audit = ShopItemAudit {
                listing_id: entry_obj
                    .get("id")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string(),
                tab_name,
                item: parsed_item,
                listed_amount: amount,
                listed_currency: currency,
                listed_exalted: listed_ex,
                stash_x: stash
                    .and_then(|s| s.get("x"))
                    .and_then(Value::as_i64)
                    .map(|v| v as i32),
                stash_y: stash
                    .and_then(|s| s.get("y"))
                    .and_then(Value::as_i64)
                    .map(|v| v as i32),
                indexed,
                age_hours,
                age_text,
                sale_type: sale_type.to_string(),
                gold_fee: fee,
                market_exalted: None,
                market_source: "pending".to_string(),
                market_sample_size: 0,
                diff_pct: None,
                verdict: "pending".to_string(),
                verdict_label: String::new(),
                suggested_exalted: None,
                trade_url: item_trade_url,
                stale: age_hours.is_some_and(|h| h >= 48.0),
                note: String::new(),
            };

            let (market_ex, src, note) = self.instant_market_price(&league, &audit).await;
            let (verdict, verdict_lbl, diff_pct, suggested, is_stale) =
                evaluate_pricing_verdict(audit.listed_exalted, market_ex, audit.age_hours);
            audit.market_exalted = market_ex;
            audit.market_source = src;
            audit.verdict = verdict;
            audit.verdict_label = verdict_lbl;
            audit.diff_pct = diff_pct;
            audit.suggested_exalted = suggested;
            audit.stale = is_stale;
            audit.note = note;
            audits.push(audit);
        }

        let total_listed = if raw.total > 0 {
            raw.total
        } else {
            audits.len()
        };
        let sold_events = self
            .store
            .update_snapshots(
                &league,
                acct,
                &audits,
                total_listed,
                rates.exalted_per_divine,
            )
            .into_iter()
            .map(|e| e.base)
            .collect();

        ShopScanResult {
            account_name: acct.to_string(),
            league,
            total_listed,
            items: audits,
            sold_events,
            tabs: tabs_seen,
            shop_trade_url: if raw.shop_trade_url.is_empty() {
                shop_url
            } else {
                raw.shop_trade_url
            },
            error: None,
            warning: raw.warning,
        }
    }

    pub async fn audit_item_live(
        &self,
        audit: &mut ShopItemAudit,
        league: &str,
        rates: &CurrencyRates,
        account_name: &str,
    ) {
        self.trade.set_poesessid(&self.config.poesessid);
        let item = &audit.item;
        let filter_rows = self
            .matcher
            .build_filter_rows(item, self.config.min_roll_ratio);
        let use_base =
            matches!(item.rarity.as_str(), "Unique" | "Normal") || item.item_class.is_empty();
        let opts = TradeQueryOptions {
            use_base_type: use_base,
            match_all: false,
            instant_only: self.config.instant_buyout_only,
            rarity_filter: (item.rarity == "Unique").then(|| "unique".to_string()),
            ..Default::default()
        };
        let payload = self.matcher.build_trade_query(item, &filter_rows, &opts);
        let exclude = if account_name.is_empty() {
            &self.config.account_name
        } else {
            account_name
        };
        let res = self
            .trade
            .search_and_fetch(league, &payload, rates, 10, exclude, true)
            .await;

        audit.trade_url = res.trade_url;
        if let Some(err) = res.error {
            audit.note = err;
            return;
        }

        audit.market_sample_size = res.unique_seller_count;
        if let Some(med) = res.median_exalted.filter(|&m| m > 0.0) {
            audit.market_exalted = Some(med);
            audit.market_source = "trade2".to_string();
            let (verdict, lbl, diff_pct, suggested, is_stale) =
                evaluate_pricing_verdict(audit.listed_exalted, Some(med), audit.age_hours);
            audit.verdict = verdict;
            audit.verdict_label = lbl;
            audit.diff_pct = diff_pct;
            audit.suggested_exalted = suggested;
            audit.stale = is_stale;
            audit.note = res.warning.unwrap_or_else(|| {
                let cnt = res.unique_seller_count.to_string();
                poe2_core::i18n::t_args("shop.note.sellers_median", &[("count", &cnt)])
            });
        } else {
            audit.market_source = "none".to_string();
            audit.note = res.warning.unwrap_or_else(|| t("shop.note.no_similar"));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use poe2_core::models::{ItemMod, ModOrigin};

    #[test]
    fn canonical_json_escapes_unicode_and_whole_floats() {
        let mut s = String::new();
        push_py_json_str(&mut s, "Zırh ğüşöçİ");
        assert_eq!(
            s,
            "\"Z\\u0131rh \\u011f\\u00fc\\u015f\\u00f6\\u00e7\\u0130\""
        );
        let mut f = String::new();
        push_py_json_float(&mut f, 24.0);
        assert_eq!(f, "24.0");
        f.clear();
        push_py_json_float(&mut f, 2.4);
        assert_eq!(f, "2.4");
    }

    #[test]
    fn snapshot_store_detects_sold_and_suppresses_repriced() {
        let dir = tempfile::tempdir().unwrap();
        let store = ShopHistoryStore::new(Some(dir.path().join("snaps.json")), 10);
        let item1 = ParsedItem {
            item_class: "Bows".to_string(),
            rarity: "Rare".to_string(),
            base_type: "Gemini Bow".to_string(),
            mods: vec![ItemMod {
                clean_text: "100% increased Physical Damage".to_string(),
                values: vec![100.0],
                origin: ModOrigin::Explicit,
                ..Default::default()
            }],
            ..Default::default()
        };
        let item2 = ParsedItem {
            item_class: "Rings".to_string(),
            rarity: "Rare".to_string(),
            base_type: "Gold Ring".to_string(),
            mods: vec![ItemMod {
                clean_text: "+50 to maximum Life".to_string(),
                values: vec![50.0],
                origin: ModOrigin::Explicit,
                ..Default::default()
            }],
            ..Default::default()
        };
        let audit_fn = |id: &str, item: ParsedItem, ex: f64| ShopItemAudit {
            listing_id: id.to_string(),
            tab_name: "Sell 1".to_string(),
            item,
            listed_amount: ex,
            listed_currency: "exalted".to_string(),
            listed_exalted: ex,
            stash_x: Some(0),
            stash_y: Some(0),
            indexed: "2026-12-22T10:00:00Z".to_string(),
            age_hours: Some(1.0),
            age_text: "1h".to_string(),
            sale_type: "securable".to_string(),
            gold_fee: None,
            market_exalted: None,
            market_source: "pending".to_string(),
            market_sample_size: 0,
            diff_pct: None,
            verdict: "pending".to_string(),
            verdict_label: String::new(),
            suggested_exalted: None,
            trade_url: String::new(),
            stale: false,
            note: String::new(),
        };

        let first = vec![
            audit_fn("L1", item1.clone(), 50.0),
            audit_fn("L2", item2, 20.0),
        ];
        assert!(store
            .update_snapshots("Standard", "Exile#1", &first, 2, 300.0)
            .is_empty());

        // L1 was repriced under L1_NEW (same fingerprint) -> NOT sold! L2 disappeared -> SOLD!
        let second = vec![audit_fn("L1_NEW", item1, 45.0)];
        let sold = store.update_snapshots("Standard", "Exile#1", &second, 1, 300.0);
        assert_eq!(sold.len(), 1);
        assert_eq!(sold[0].base.listing_id, "L2");

        // Update craft cost for L2.
        assert!(store.update_sale_craft_cost("Standard", "Exile#1", "L2", Some(5.25)));
        let reloaded = store.load_sold_events("Standard", "Exile#1");
        assert_eq!(reloaded[0].craft_cost_exalted, Some(5.25));
    }
}

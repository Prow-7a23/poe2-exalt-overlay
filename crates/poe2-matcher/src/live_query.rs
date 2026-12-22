//! Live Search Trade2 payload builder, condition chip formatter, price bound helpers,
//! and overlay comparison bound calculator.
//! Ported 1:1 from `poe2_exalt_overlay/ui/live_search_window.py` and `overlay_window.py`.

use crate::catalog::{fmt_num_py, strip_suggestion_suffix};
use crate::matcher::{category_for, python_quote, StatMatcher, CATEGORIES};
use once_cell::sync::Lazy;
use poe2_core::i18n::t;
use poe2_core::models::CurrencyRates;
use poe2_core::text::round_py;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::HashMap;

pub const ALLOWED_PRICE_CURRENCIES: &[&str] = &[
    "exalted", "chaos", "divine", "chance", "alch", "regal", "vaal",
];

const LIVE_CATEGORY_KEYS: &[&str] = &[
    "All Weapons",
    "One Hand Weapons",
    "One Hand Melee",
    "Two Hand Melee",
    "Two Hand Swords",
    "One Hand Swords",
    "Two Hand Axes",
    "One Hand Axes",
    "Two Hand Maces",
    "One Hand Maces",
    "Bows",
    "Crossbows",
    "Quarterstaves",
    "Staves",
    "Wands",
    "Sceptres",
    "Spears",
    "Daggers",
    "Claws",
    "Flails",
    "Talismans",
    "Traps",
    "All Armour",
    "Helmets",
    "Body Armours",
    "Gloves",
    "Boots",
    "Shields",
    "Bucklers",
    "Foci",
    "Quivers",
    "All Accessories",
    "Rings",
    "Amulets",
    "Belts",
    "Jewels",
    "Flasks",
    "Life Flasks",
    "Mana Flasks",
    "Charms",
    "Maps",
    "Waystones",
    "Precursor Tablets",
    "Pinnacle Keys",
    "Sanctum Relics",
    "Skill Gems",
    "Support Gems",
    "Spirit Gems",
    "Uncut Skill Gems",
    "Uncut Support Gems",
    "Uncut Spirit Gems",
];

static TRADE_CATEGORY_TO_CLASS: Lazy<HashMap<&'static str, &'static str>> = Lazy::new(|| {
    let mut map: HashMap<&'static str, &'static str> = HashMap::new();
    for &(cls_k, cat_v) in CATEGORIES {
        match map.get(cat_v) {
            None => {
                map.insert(cat_v, cls_k);
            }
            Some(&existing)
                if LIVE_CATEGORY_KEYS.contains(&cls_k)
                    && !LIVE_CATEGORY_KEYS.contains(&existing) =>
            {
                map.insert(cat_v, cls_k);
            }
            _ => {}
        }
    }
    map
});

static TAG_PREFIX_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"^\[[A-Z]+\]\s*").unwrap());
static WS_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+").unwrap());
static SIGN_PREFIX_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"^[+%]\s*").unwrap());
static PREP_PREFIX_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?i)^(?:to|of)\s+").unwrap());

/// Single stat filter row inside a Live Search specification.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct LiveStatFilterSpec {
    pub stat_id: String,
    #[serde(default)]
    pub min_val: Option<f64>,
    #[serde(default)]
    pub max_val: Option<f64>,
    #[serde(default)]
    pub display: String,
}

/// Complete Live Search filter specification matching Python `LiveSearchFilterSpec`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct LiveSearchFilterSpec {
    #[serde(default)]
    pub query_text: String,
    #[serde(default)]
    pub item_class: String,
    #[serde(default = "default_any")]
    pub rarity: String,
    #[serde(default)]
    pub min_price: f64,
    #[serde(default)]
    pub max_price: f64,
    #[serde(default = "default_exalted")]
    pub price_currency: String,
    #[serde(default)]
    pub instant_only: bool,
    #[serde(default)]
    pub hide_above_cap: bool,
    #[serde(default)]
    pub min_ilvl: i32,
    #[serde(default)]
    pub max_req_level: i32,
    #[serde(default)]
    pub min_dps: f64,
    #[serde(default)]
    pub corrupt_state: String,
    #[serde(default)]
    pub stats: Vec<LiveStatFilterSpec>,
    #[serde(default)]
    pub preserved_filters: Map<String, Value>,
}

fn default_any() -> String {
    "any".to_string()
}

fn default_exalted() -> String {
    "exalted".to_string()
}

impl Default for LiveSearchFilterSpec {
    fn default() -> Self {
        Self {
            query_text: String::new(),
            item_class: String::new(),
            rarity: default_any(),
            min_price: 0.0,
            max_price: 0.0,
            price_currency: default_exalted(),
            instant_only: false,
            hide_above_cap: false,
            min_ilvl: 0,
            max_req_level: 0,
            min_dps: 0.0,
            corrupt_state: String::new(),
            stats: Vec::new(),
            preserved_filters: Map::new(),
        }
    }
}

/// Build the official PoE2 1.0 Live Search WebSocket endpoint URL.
pub fn build_live_ws_url(league: &str, query_id: &str) -> String {
    format!(
        "wss://pathofexile2.com/api/trade/live/poe2/{}/{}",
        python_quote(league.trim(), false),
        python_quote(query_id.trim(), false),
    )
}

/// Convert a price `(amount, currency)` into Exalted Orbs using `rates`.
pub fn convert_price_to_exalted(amount: f64, currency: &str, rates: Option<&CurrencyRates>) -> f64 {
    if amount <= 0.0 {
        return 0.0;
    }
    let trimmed = currency.trim().to_lowercase();
    let cur = if trimmed.is_empty() {
        "exalted"
    } else {
        trimmed.as_str()
    };
    if matches!(cur, "exalted" | "exalt" | "exa") {
        return amount;
    }
    let Some(r) = rates else {
        return amount;
    };
    let mut mult = r.currency_to_exalted.get(cur).copied().unwrap_or(0.0);
    if mult <= 0.0 && matches!(cur, "divine" | "div") {
        mult = r.exalted_per_divine;
    }
    if mult <= 0.0 && cur == "chaos" {
        mult = r.exalted_per_chaos;
    }
    if mult > 0.0 {
        amount * mult
    } else {
        amount
    }
}

/// Extract `(min_exalted, max_exalted)` from a Trade2 query payload's `trade_filters.filters.price`.
pub fn extract_price_bounds(payload: Option<&Value>, rates: Option<&CurrencyRates>) -> (f64, f64) {
    let Some(price) = payload
        .and_then(|p| p.get("query"))
        .and_then(|q| q.get("filters"))
        .and_then(|f| f.get("trade_filters"))
        .and_then(|t| t.get("filters"))
        .and_then(|f| f.get("price"))
        .and_then(Value::as_object)
    else {
        return (0.0, 0.0);
    };
    let cur = price
        .get("option")
        .and_then(Value::as_str)
        .unwrap_or("exalted");
    let min_ex = price
        .get("min")
        .and_then(value_to_f64)
        .filter(|&v| v > 0.0)
        .map(|v| convert_price_to_exalted(v, cur, rates))
        .unwrap_or(0.0);
    let max_ex = price
        .get("max")
        .and_then(value_to_f64)
        .filter(|&v| v > 0.0)
        .map(|v| convert_price_to_exalted(v, cur, rates))
        .unwrap_or(0.0);
    (min_ex, max_ex)
}

pub fn extract_price_cap(payload: Option<&Value>, rates: Option<&CurrencyRates>) -> f64 {
    extract_price_bounds(payload, rates).1
}

fn value_to_f64(v: &Value) -> Option<f64> {
    match v {
        Value::Number(n) => n.as_f64(),
        Value::String(s) => s.trim().parse::<f64>().ok(),
        _ => None,
    }
}

fn fmt_json_num(val: &Value) -> String {
    if let Some(f) = value_to_f64(val) {
        fmt_num_py(f)
    } else if let Some(s) = val.as_str() {
        s.to_string()
    } else {
        val.to_string()
    }
}

fn shorten_stat_label(stat_id: &str, stat_labels: Option<&HashMap<String, String>>) -> String {
    let sid = stat_id.trim();
    if let Some(labels) = stat_labels {
        if let Some(lbl) = labels.get(sid) {
            let s1 = TAG_PREFIX_RE.replace(lbl.trim(), "");
            let s2 = WS_RE.replace_all(&s1, " ").replace('#', "");
            let s3 = SIGN_PREFIX_RE.replace(s2.trim(), "");
            let s4 = PREP_PREFIX_RE.replace(&s3, "");
            let mut raw = s4.trim_matches(&[' ', ':', ',', '-'][..]).to_string();
            if raw.chars().count() > 20 {
                let prefix: String = raw.chars().take(18).collect();
                raw = format!("{}…", prefix.trim_end());
            }
            return raw;
        }
    }
    let tail = sid.rsplit('.').next().unwrap_or(sid);
    if let Some(rest) = tail.strip_prefix("stat_") {
        let short: String = rest.chars().take(6).collect();
        format!("stat {short}")
    } else {
        tail.chars().take(18).collect()
    }
}

fn rarity_label(rar: &str) -> String {
    match rar {
        "unique" => "Unique".to_string(),
        "rare" => "Rare".to_string(),
        "magic" => "Magic".to_string(),
        "normal" => "Normal".to_string(),
        "nonunique" => "Non-Unique".to_string(),
        other => {
            let mut chars = other.chars();
            match chars.next() {
                None => String::new(),
                Some(first) => first.to_uppercase().collect::<String>() + chars.as_str(),
            }
        }
    }
}

fn tr_fallback(key: &str, fallback: &str) -> String {
    let val = t(key);
    if val == key {
        fallback.to_string()
    } else {
        val
    }
}

/// Convert a Trade2 query payload into concise human-readable condition chip labels.
pub fn format_payload_conditions(
    payload: Option<&Value>,
    stat_labels: Option<&HashMap<String, String>>,
    max_stat_chips: usize,
) -> Vec<String> {
    let Some(q_obj) = payload
        .and_then(|p| p.get("query"))
        .and_then(Value::as_object)
    else {
        return Vec::new();
    };
    let mut chips = Vec::new();
    let q_filters = q_obj.get("filters").and_then(Value::as_object);

    // Rarity & category
    let tf = q_filters
        .and_then(|f| f.get("type_filters"))
        .and_then(|t| t.get("filters"))
        .and_then(Value::as_object);
    if let Some(rar_opt) = tf
        .and_then(|t| t.get("rarity"))
        .and_then(|r| r.get("option"))
        .and_then(Value::as_str)
    {
        let rar = rar_opt.trim().to_lowercase();
        if !rar.is_empty() && rar != "any" {
            chips.push(rarity_label(&rar));
        }
    }
    if let Some(cat_opt) = tf
        .and_then(|t| t.get("category"))
        .and_then(|c| c.get("option"))
        .and_then(Value::as_str)
    {
        let cat = cat_opt.trim();
        if !cat.is_empty() {
            let label = TRADE_CATEGORY_TO_CLASS
                .get(cat)
                .map(|s| (*s).to_string())
                .unwrap_or_else(|| {
                    let tail = cat.rsplit('.').next().unwrap_or(cat);
                    rarity_label(tail)
                });
            chips.push(label);
        }
    }

    // Price cap / range
    if let Some(price) = q_filters
        .and_then(|f| f.get("trade_filters"))
        .and_then(|t| t.get("filters"))
        .and_then(|f| f.get("price"))
        .and_then(Value::as_object)
    {
        let cur = price
            .get("option")
            .and_then(Value::as_str)
            .unwrap_or("exalted")
            .trim()
            .to_lowercase();
        let p_min = price.get("min").filter(|v| !v.is_null());
        let p_max = price.get("max").filter(|v| !v.is_null());
        match (p_min, p_max) {
            (Some(lo), Some(hi)) => {
                chips.push(format!("{}–{} {cur}", fmt_json_num(lo), fmt_json_num(hi)));
            }
            (None, Some(hi)) => chips.push(format!("≤ {} {cur}", fmt_json_num(hi))),
            (Some(lo), None) => chips.push(format!("≥ {} {cur}", fmt_json_num(lo))),
            (None, None) => {}
        }
    }

    // iLvl / Req Lvl / DPS
    let mf = q_filters
        .and_then(|f| f.get("misc_filters"))
        .and_then(|m| m.get("filters"))
        .and_then(Value::as_object);
    let ilvl = tf
        .and_then(|t| t.get("ilvl"))
        .and_then(Value::as_object)
        .or_else(|| mf.and_then(|m| m.get("ilvl")).and_then(Value::as_object));
    if let Some(i_obj) = ilvl {
        if let Some(lo) = i_obj.get("min").filter(|v| !v.is_null()) {
            chips.push(format!("iLvl ≥ {}", fmt_json_num(lo)));
        } else if let Some(hi) = i_obj.get("max").filter(|v| !v.is_null()) {
            chips.push(format!("iLvl ≤ {}", fmt_json_num(hi)));
        }
    }

    if let Some(lvl) = q_filters
        .and_then(|f| f.get("req_filters"))
        .and_then(|r| r.get("filters"))
        .and_then(|f| f.get("lvl"))
        .and_then(Value::as_object)
    {
        if let Some(hi) = lvl.get("max").filter(|v| !v.is_null()) {
            chips.push(format!("Lvl ≤ {}", fmt_json_num(hi)));
        } else if let Some(lo) = lvl.get("min").filter(|v| !v.is_null()) {
            chips.push(format!("Lvl ≥ {}", fmt_json_num(lo)));
        }
    }

    if let Some(dps) = q_filters
        .and_then(|f| f.get("equipment_filters"))
        .and_then(|e| e.get("filters"))
        .and_then(|f| f.get("dps"))
        .and_then(Value::as_object)
    {
        if let Some(lo) = dps.get("min").filter(|v| !v.is_null()) {
            chips.push(format!("DPS ≥ {}", fmt_json_num(lo)));
        }
    }

    // Instant buyout status
    let status_opt = q_obj
        .get("status")
        .and_then(|s| s.get("option"))
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_lowercase();
    if status_opt == "securable" {
        chips.push(tr_fallback("live.flt.instant_chip", "Instant"));
    }

    // Stats summary
    let mut stat_entries = Vec::new();
    if let Some(groups) = q_obj.get("stats").and_then(Value::as_array) {
        for grp in groups {
            let Some(filters) = grp.get("filters").and_then(Value::as_array) else {
                continue;
            };
            for flt in filters {
                let Some(sid) = flt
                    .get("id")
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                else {
                    continue;
                };
                let val_obj = flt.get("value").and_then(Value::as_object);
                let s_lbl = shorten_stat_label(sid, stat_labels);
                let v_min = val_obj.and_then(|m| m.get("min")).filter(|v| !v.is_null());
                let v_max = val_obj.and_then(|m| m.get("max")).filter(|v| !v.is_null());
                match (v_min, v_max) {
                    (Some(lo), Some(hi)) => {
                        stat_entries.push(format!(
                            "{s_lbl} {}–{}",
                            fmt_json_num(lo),
                            fmt_json_num(hi)
                        ));
                    }
                    (Some(lo), None) => {
                        stat_entries.push(format!("{s_lbl} ≥ {}", fmt_json_num(lo)))
                    }
                    (None, Some(hi)) => {
                        stat_entries.push(format!("{s_lbl} ≤ {}", fmt_json_num(hi)))
                    }
                    (None, None) => stat_entries.push(s_lbl),
                }
            }
        }
    }

    if !stat_entries.is_empty() {
        let take_n = max_stat_chips.min(stat_entries.len());
        chips.extend(stat_entries.iter().take(take_n).cloned());
        if stat_entries.len() > max_stat_chips {
            chips.push(format!("+{} stat", stat_entries.len() - max_stat_chips));
        }
    }

    chips
}

fn clone_preserved_map(preserved: &Map<String, Value>, key: &str) -> Map<String, Value> {
    preserved
        .get(key)
        .and_then(Value::as_object)
        .cloned()
        .unwrap_or_default()
}

/// Build an official PoE2 Trade2 JSON query payload from a `LiveSearchFilterSpec`.
pub fn build_live_search_payload(
    spec: &LiveSearchFilterSpec,
    matcher: Option<&StatMatcher>,
) -> Value {
    let status_opt = if spec.instant_only {
        "securable"
    } else {
        "available"
    };
    let mut q_obj = Map::new();
    q_obj.insert("status".to_string(), json!({ "option": status_opt }));

    let mut type_filters = clone_preserved_map(&spec.preserved_filters, "type_filters");
    let mut req_filters = clone_preserved_map(&spec.preserved_filters, "req_filters");
    let mut misc_filters = clone_preserved_map(&spec.preserved_filters, "misc_filters");
    let mut equip_filters = clone_preserved_map(&spec.preserved_filters, "equipment_filters");
    let map_filters = clone_preserved_map(&spec.preserved_filters, "map_filters");
    let mut trade_filters = Map::new();

    let raw_name = strip_suggestion_suffix(&spec.query_text);
    if !raw_name.is_empty() {
        if let Some(m) = matcher {
            let base_q = m.build_market_trade_query(&raw_name, None, spec.instant_only);
            if let Some(inner) = base_q.get("query").and_then(Value::as_object) {
                for k in ["name", "type", "term"] {
                    if let Some(v) = inner.get(k) {
                        if v.as_str().is_some_and(|s| !s.is_empty()) {
                            q_obj.insert(k.to_string(), v.clone());
                        }
                    }
                }
                if let Some(rar) = inner
                    .get("filters")
                    .and_then(|f| f.get("type_filters"))
                    .and_then(|t| t.get("filters"))
                    .and_then(|f| f.get("rarity"))
                {
                    type_filters.insert("rarity".to_string(), rar.clone());
                }
            }
        } else {
            q_obj.insert("term".to_string(), json!(raw_name));
        }
    }

    let cls = spec.item_class.trim();
    if !cls.is_empty() && cls != "ALL" {
        if let Some(cat_opt) = category_for(cls) {
            type_filters.insert("category".to_string(), json!({ "option": cat_opt }));
        }
    }

    let rarity = if spec.rarity.trim().is_empty() {
        "any".to_string()
    } else {
        spec.rarity.trim().to_lowercase()
    };
    if rarity != "any" && !(q_obj.contains_key("name") && rarity != "unique") {
        type_filters.insert("rarity".to_string(), json!({ "option": rarity }));
    }

    let mut price_obj = clone_preserved_map(&spec.preserved_filters, "trade_filters_price");
    let has_min = spec.min_price > 0.0;
    let has_max = spec.max_price > 0.0;
    if has_min || has_max {
        let cur_raw = spec.price_currency.trim().to_lowercase();
        let cur = if ALLOWED_PRICE_CURRENCIES.contains(&cur_raw.as_str()) {
            cur_raw
        } else {
            "exalted".to_string()
        };
        if has_min {
            price_obj.insert("min".to_string(), json!(spec.min_price));
        }
        if has_max {
            price_obj.insert("max".to_string(), json!(spec.max_price));
        }
        price_obj.insert("option".to_string(), json!(cur));
    }
    if !price_obj.is_empty() {
        trade_filters.insert("price".to_string(), Value::Object(price_obj));
    }

    if spec.min_ilvl > 0 {
        type_filters.insert("ilvl".to_string(), json!({ "min": spec.min_ilvl }));
    }
    if spec.max_req_level > 0 {
        req_filters.insert("lvl".to_string(), json!({ "max": spec.max_req_level }));
    }
    if spec.min_dps > 0.0 {
        equip_filters.insert("dps".to_string(), json!({ "min": spec.min_dps }));
    }
    let corr_opt = spec.corrupt_state.trim().to_lowercase();
    if matches!(corr_opt.as_str(), "true" | "false") {
        misc_filters.insert("corrupted".to_string(), json!({ "option": corr_opt }));
    } else if corr_opt == "any" {
        misc_filters.remove("corrupted");
    }

    let mut filters = Map::new();
    if !type_filters.is_empty() {
        filters.insert(
            "type_filters".to_string(),
            json!({ "filters": Value::Object(type_filters) }),
        );
    }
    if !req_filters.is_empty() {
        filters.insert(
            "req_filters".to_string(),
            json!({ "filters": Value::Object(req_filters) }),
        );
    }
    if !misc_filters.is_empty() {
        filters.insert(
            "misc_filters".to_string(),
            json!({ "filters": Value::Object(misc_filters) }),
        );
    }
    if !equip_filters.is_empty() {
        filters.insert(
            "equipment_filters".to_string(),
            json!({ "filters": Value::Object(equip_filters) }),
        );
    }
    if !map_filters.is_empty() {
        filters.insert(
            "map_filters".to_string(),
            json!({ "filters": Value::Object(map_filters) }),
        );
    }
    if !trade_filters.is_empty() {
        filters.insert(
            "trade_filters".to_string(),
            json!({ "filters": Value::Object(trade_filters) }),
        );
    }
    if !filters.is_empty() {
        q_obj.insert("filters".to_string(), Value::Object(filters));
    }

    let mut stat_filters = Vec::new();
    for st in &spec.stats {
        let sid = st.stat_id.trim();
        if sid.is_empty() {
            continue;
        }
        let mut val_obj = Map::new();
        if let Some(lo) = st.min_val {
            val_obj.insert("min".to_string(), json!(lo));
        }
        if let Some(hi) = st.max_val {
            val_obj.insert("max".to_string(), json!(hi));
        }
        let mut entry = Map::new();
        entry.insert("id".to_string(), json!(sid));
        if !val_obj.is_empty() {
            entry.insert("value".to_string(), Value::Object(val_obj));
        }
        stat_filters.push(Value::Object(entry));
    }

    let grp_type = spec
        .preserved_filters
        .get("stats_group_type")
        .and_then(Value::as_str)
        .unwrap_or("and")
        .trim()
        .to_lowercase();
    let grp_val = spec
        .preserved_filters
        .get("stats_group_value")
        .and_then(Value::as_object)
        .filter(|m| !m.is_empty());

    if !stat_filters.is_empty() && !grp_type.is_empty() && grp_type != "and" {
        let mut grp = Map::new();
        grp.insert("type".to_string(), json!(grp_type));
        grp.insert("filters".to_string(), Value::Array(stat_filters));
        if let Some(gv) = grp_val {
            grp.insert("value".to_string(), Value::Object(gv.clone()));
        }
        q_obj.insert("stats".to_string(), Value::Array(vec![Value::Object(grp)]));
    } else {
        q_obj.insert(
            "stats".to_string(),
            json!([{ "type": "and", "filters": stat_filters }]),
        );
    }

    json!({
        "query": Value::Object(q_obj),
        "sort": { "price": "asc" },
    })
}

/// Compute `(min_val, max_val, prefix)` for `(<, =, >)` comparison toggle buttons.
/// Matches `overlay_window.py::compute_comparison_bounds` identically using banker's rounding.
pub fn compute_comparison_bounds(
    val: f64,
    use_lt: bool,
    use_eq: bool,
    use_gt: bool,
    is_float: bool,
) -> (Option<f64>, Option<f64>, &'static str) {
    let step = if is_float { 0.1 } else { 1.0 };
    let digits = if is_float { 1 } else { 0 };
    let mut v = round_py(val, digits);
    if digits == 0 {
        v = (round_py(v, 0) as i64) as f64;
    }

    if use_lt && use_eq {
        return (None, Some(v), "≤");
    }
    if use_lt {
        let hi = round_py(v - step, digits);
        let hi = if digits == 0 {
            (round_py(hi, 0) as i64) as f64
        } else {
            hi
        };
        return (None, Some(hi), "<");
    }
    if use_gt && use_eq {
        return (Some(v), None, "≥");
    }
    if use_gt {
        let lo = round_py(v + step, digits);
        let lo = if digits == 0 {
            (round_py(lo, 0) as i64) as f64
        } else {
            lo
        };
        return (Some(lo), None, ">");
    }
    if use_eq {
        return (Some(v), Some(v), "=");
    }
    (None, None, "")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn convert_and_extract_price_bounds_work() {
        let mut rates = CurrencyRates {
            exalted_per_divine: 300.0,
            exalted_per_chaos: 10.0,
            ..Default::default()
        };
        rates.currency_to_exalted.insert("chaos".to_string(), 12.0);
        assert_eq!(convert_price_to_exalted(2.0, "divine", Some(&rates)), 600.0);
        assert_eq!(convert_price_to_exalted(2.0, "chaos", Some(&rates)), 24.0);
        assert_eq!(convert_price_to_exalted(5.0, "exalted", Some(&rates)), 5.0);
        assert_eq!(convert_price_to_exalted(-1.0, "chaos", Some(&rates)), 0.0);

        let payload = json!({
            "query": {
                "filters": {
                    "trade_filters": {
                        "filters": { "price": { "min": 2.0, "max": 5.0, "option": "chaos" } }
                    }
                }
            }
        });
        assert_eq!(
            extract_price_bounds(Some(&payload), Some(&rates)),
            (24.0, 60.0)
        );
        assert_eq!(extract_price_cap(Some(&payload), Some(&rates)), 60.0);
    }

    #[test]
    fn live_ws_url_encodes_league_and_query_id() {
        assert_eq!(
            build_live_ws_url("Rise of the Abyssal", "Q123/4"),
            "wss://pathofexile2.com/api/trade/live/poe2/Rise%20of%20the%20Abyssal/Q123%2F4"
        );
    }
}

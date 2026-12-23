//! Async Path of Exile 2 economy API client (`poe.ninja` + `poe2db.tw` fallback + optional `poe2scout`).
//!
//! Port of v1.47.0 `poe2_exalt_overlay/economy_client.py` with:
//! - Configurable `ninja_base_url` and `poe2db_base_url` for hermetic `wiremock` testing
//! - 10-minute atomic disk cache with `ETag` / `If-None-Match` (`304 Not Modified`)
//! - Automatic fallback to `poe2db.tw` on TLS/connect/timeout error, HTTP 403, or HTTP 200 non-JSON HTML block page
//! - 10-minute cooldown before re-probing `poe.ninja` after a hard block
//! - HTTP 429 transient retry respecting `Retry-After`
//! - `std::sync::Mutex` guards strictly dropped before any `.await`

use crate::exchange_calc::title_case;
use html_escape::decode_html_entities;
use once_cell::sync::Lazy;
use poe2_core::config::get_cache_dir;
use poe2_core::data_loader::atomic_write_text;
use poe2_core::i18n::{get_language, t_lang};
use poe2_core::icon_resolver::normalize_icon_url_with_base;
use poe2_core::models::{CurrencyRates, EconomyQuote, ParsedItem};
use poe2_core::text::round_py;
use poe2_core::APP_VERSION;
use regex::Regex;
use reqwest::header::{HeaderMap, HeaderValue, ACCEPT, ETAG, IF_NONE_MATCH, RETRY_AFTER};
use reqwest::redirect::Policy;
use reqwest::{Client, StatusCode};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::fmt;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use thiserror::Error;

pub const POE_NINJA_BASE: &str = "https://poe.ninja/poe2/api/economy";
pub const POE2DB_BASE: &str = "https://poe2db.tw/us";
pub const POE2SCOUT_BASE: &str = "https://api.poe2scout.com/poe2";

/// Default disk and in-memory cache TTL (10 minutes).
pub const DEFAULT_CACHE_TTL_SECS: f64 = 600.0;

/// Default cooldown before re-probing `poe.ninja` after a hard block / HTML filter / connect error (10 minutes).
pub const DEFAULT_NINJA_COOLDOWN_SECS: f64 = 600.0;

/// Cooldown after repeated transient 5xx failures.
const TRANSIENT_COOLDOWN_SECS: f64 = 30.0;

/// Default cooldown recorded when rate-limited (429) without a `Retry-After` header.
const DEFAULT_RETRY_AFTER_SECS: f64 = 5.0;

/// Max `Retry-After` value slept inline for transient 429 retries.
const MAX_INLINE_RETRY_SLEEP_SECS: f64 = 2.0;

/// Default sleep when retrying a 429 response with no `Retry-After` header.
const DEFAULT_INLINE_RETRY_SLEEP_SECS: f64 = 0.05;

pub const CORE_EXCHANGE_CATEGORIES: &[&str] = &[
    "Currency",
    "Runes",
    "SoulCores",
    "Fragments",
    "Essences",
    "Ritual",
    "Breach",
    "Delirium",
    "Abyss",
];

pub const ALL_EXCHANGE_CATEGORIES: &[&str] = &[
    "Currency",
    "Runes",
    "SoulCores",
    "Fragments",
    "Essences",
    "Ritual",
    "Breach",
    "Delirium",
    "Abyss",
    "Expedition",
    "UncutGems",
    "LineageSupportGems",
    "Idols",
    "Verisium",
    "Forgemarks",
];

pub const CORE_STASH_CATEGORIES: &[&str] = &[
    "UniqueWeapons",
    "UniqueArmours",
    "UniqueAccessories",
    "UniqueFlasks",
    "UniqueCharms",
    "UniqueJewels",
];

pub const ALL_STASH_CATEGORIES: &[&str] = &[
    "UniqueWeapons",
    "UniqueArmours",
    "UniqueAccessories",
    "UniqueFlasks",
    "UniqueCharms",
    "UniqueJewels",
    "UniqueSanctumRelics",
    "UniqueTablets",
    "PrecursorTablets",
];

pub const POE2DB_CATEGORY_SLUGS: &[(&str, &str)] = &[
    ("Currency", "Economy_Currency"),
    ("Runes", "Economy_Runes"),
    ("SoulCores", "Economy_Soul_Cores"),
    ("Fragments", "Economy_Fragments"),
    ("Essences", "Economy_Essences"),
    ("Ritual", "Economy_Ritual"),
    ("Breach", "Economy_Breach"),
    ("Delirium", "Economy_Delirium"),
    ("Abyss", "Economy_Abyss"),
    ("Expedition", "Economy_Expedition"),
    ("UncutGems", "Economy_Uncut_Gems"),
    ("Idols", "Economy_Idols"),
];

pub fn poe2db_category_slug(category: &str) -> Option<&'static str> {
    POE2DB_CATEGORY_SLUGS
        .iter()
        .find_map(|&(cat, slug)| (cat == category).then_some(slug))
}

const TRADE_CURRENCY_ALIASES: &[(&str, &[&str])] = &[
    ("exalted", &["exalted", "exalt", "exa", "exalted-orb"]),
    ("divine", &["divine", "div", "divine-orb"]),
    ("chaos", &["chaos", "chaos-orb"]),
    ("orb-of-alchemy", &["alch", "alchemy", "orb-of-alchemy"]),
    ("regal-orb", &["regal", "regal-orb"]),
    ("vaal-orb", &["vaal", "vaal-orb"]),
    ("orb-of-annulment", &["annul", "orb-of-annulment"]),
    ("orb-of-chance", &["chance", "orb-of-chance"]),
    ("mirror-of-kalandra", &["mirror", "mirror-of-kalandra"]),
    ("gemcutters-prism", &["gcp", "gemcutters-prism"]),
    (
        "artificers-orb",
        &["artificer", "artificers", "artificers-orb"],
    ),
    ("orb-of-augmentation", &["aug", "orb-of-augmentation"]),
    (
        "orb-of-transmutation",
        &["transmute", "orb-of-transmutation"],
    ),
    ("glassblowers-bauble", &["bauble", "glassblowers-bauble"]),
    ("armourers-scrap", &["scrap", "armourers-scrap"]),
    (
        "blacksmiths-whetstone",
        &["whetstone", "blacksmiths-whetstone"],
    ),
];

fn category_label_tr_fallback(category: &str) -> &'static str {
    match category {
        "Currency" => "Currency (Birimler)",
        "Runes" => "Runelar",
        "SoulCores" => "Soul Core'lar",
        "Fragments" => "Fragmentler",
        "Essences" => "Essence'ler",
        "Ritual" => "Omen'ler (Ritual)",
        "Breach" => "Catalyst'ler (Breach)",
        "Delirium" => "Liquid Emotion'lar",
        "Expedition" => "Expedition",
        "UncutGems" => "Uncut Gem'ler",
        "LineageSupportGems" => "Lineage Gem'ler",
        "Abyss" => "Abyssal Bone'lar",
        "Idols" => "Idol'lar",
        "Verisium" => "Verisium",
        "Forgemarks" => "Forgemark & Bloodmark",
        "UniqueWeapons" => "Unique Silahlar",
        "UniqueArmours" => "Unique Zırhlar",
        "UniqueAccessories" => "Unique Takılar",
        "UniqueFlasks" => "Unique Flask'lar",
        "UniqueCharms" => "Unique Charm'lar",
        "UniqueJewels" => "Unique Jewel'lar",
        "UniqueSanctumRelics" => "Unique Relic'ler",
        "UniqueTablets" => "Unique Tablet'ler",
        "PrecursorTablets" => "Precursor Tablet'ler",
        _ => "",
    }
}

/// Resolve localized category label via `poe2_core::i18n`, falling back to v1.47 TR labels.
pub fn get_category_label(category: &str, lang: Option<&str>) -> String {
    let key = format!("cat.{category}");
    let target_lang = match lang {
        Some(l) => l,
        None => get_language(),
    };
    let localized = t_lang(&key, target_lang, &[]);
    if localized != key {
        return localized;
    }
    let fallback = category_label_tr_fallback(category);
    if !fallback.is_empty() {
        fallback.to_string()
    } else {
        category.to_string()
    }
}

/// Errors produced when building or configuring `EconomyClient`.
#[derive(Debug, Error)]
pub enum EconomyError {
    #[error("HTTP client error: {0}")]
    Http(#[from] reqwest::Error),
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("JSON error: {0}")]
    Json(#[from] serde_json::Error),
}

/// Minimal league descriptor returned by `get_leagues`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct LeagueInfo {
    pub id: String,
    pub name: String,
}

static TBODY_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?is)<tbody[^>]*>(.*?)</tbody>").expect("tbody regex"));
static TR_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?is)<tr[^>]*>(.*?)</tr>").expect("tr regex"));
static TD_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?is)<td[^>]*>(.*?)</td>").expect("td regex"));
static ANCHOR_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r#"(?is)<a[^>]*href=["'](?:[^"']*?/)?Economy_([^"'#?]+)["'][^>]*>(.*?)</a>"#)
        .expect("anchor regex")
});
static TAG_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?s)<[^>]+>").expect("tag regex"));
static IMG_SRC_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r#"(?i)<img[^>]*\ssrc=["']([^"']+)["']"#).expect("img src regex"));
static PAIR_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(
        r#"(?is)([0-9][0-9,]*(?:\.[0-9]+)?)\s*<a[^>]*href=["'](?:[^"']*?/)?Economy_([^"'#?]+)["']"#,
    )
    .expect("pair regex")
});
static PCT_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"([+-]?[0-9]+(?:\.[0-9]+)?)%").expect("pct regex"));
static SVG_H_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r#"(?i)<svg[^>]*\sheight=["']([0-9]+(?:\.[0-9]+)?)["']"#).expect("svg height regex")
});
static PATH_D_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r#"(?is)<path[^>]*\sd=["']([^"']+)["']"#).expect("path d regex"));
static PTS_Y_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)[ML]\s*[-+]?[0-9]+(?:\.[0-9]+)?[\s,]+([-+]?[0-9]+(?:\.[0-9]+)?)")
        .expect("pts y regex")
});
static VOL_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"([0-9][0-9,]*)").expect("vol regex"));
static SLUG_NON_ALNUM_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"[^a-z0-9]+").expect("slug non alnum regex"));
static QUERY_SPLIT_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"[^a-z0-9']+").expect("query split regex"));

fn norm_key(text: &str) -> String {
    text.trim()
        .to_lowercase()
        .replace('’', "'")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

/// Percent-encode a query parameter matching Python `urllib.parse.quote(s, safe="")`.
pub fn percent_encode_query(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for byte in input.bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_' | b'.' | b'~') {
            out.push(byte as char);
        } else {
            out.push('%');
            out.push(hex_upper(byte >> 4));
            out.push(hex_upper(byte & 0x0F));
        }
    }
    out
}

fn hex_upper(n: u8) -> char {
    match n {
        0..=9 => (b'0' + n) as char,
        10..=15 => (b'A' + (n - 10)) as char,
        _ => '0',
    }
}

fn safe_slug(value: &str) -> String {
    value
        .chars()
        .map(|c| {
            if c.is_alphanumeric() || c == '-' || c == '_' {
                c
            } else {
                '_'
            }
        })
        .collect()
}

fn now_secs() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

fn value_as_f64(val: Option<&Value>) -> f64 {
    match val {
        Some(Value::Number(n)) => n.as_f64().unwrap_or(0.0),
        Some(Value::String(s)) => s.trim().parse::<f64>().unwrap_or(0.0),
        _ => 0.0,
    }
}

fn value_as_opt_f64(val: Option<&Value>) -> Option<f64> {
    match val {
        Some(Value::Number(n)) => n.as_f64(),
        Some(Value::String(s)) => s.trim().parse::<f64>().ok(),
        _ => None,
    }
}

fn value_as_opt_i64(val: Option<&Value>) -> Option<i64> {
    match val {
        Some(Value::Number(n)) => n.as_i64().or_else(|| n.as_f64().map(|f| f as i64)),
        Some(Value::String(s)) => s.trim().parse::<i64>().ok(),
        _ => None,
    }
}

fn value_as_str(val: Option<&Value>) -> &str {
    val.and_then(Value::as_str).unwrap_or("")
}

fn extract_sparkline(spark: Option<&Value>) -> (Option<f64>, Vec<Option<f64>>) {
    let Some(obj) = spark.and_then(Value::as_object) else {
        return (None, Vec::new());
    };
    let change_7d = value_as_opt_f64(obj.get("totalChange"));
    let data = obj
        .get("data")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|v| {
                    if v.is_null() {
                        None
                    } else {
                        value_as_opt_f64(Some(v))
                    }
                })
                .collect()
        })
        .unwrap_or_default();
    (change_7d, data)
}

fn compute_core_multipliers(
    core: Option<&serde_json::Map<String, Value>>,
    fallback_exalt_per_divine: f64,
) -> (f64, f64, f64) {
    let primary = core
        .and_then(|c| c.get("primary"))
        .and_then(Value::as_str)
        .unwrap_or("exalted")
        .to_lowercase();
    let rates = core.and_then(|c| c.get("rates")).and_then(Value::as_object);

    let mut exalt_per_primary = if primary == "exalted" {
        1.0
    } else {
        value_as_f64(rates.and_then(|r| r.get("exalted")))
    };
    let chaos_per_primary = if primary == "chaos" {
        1.0
    } else {
        value_as_f64(rates.and_then(|r| r.get("chaos")))
    };
    let divine_per_primary = if primary == "divine" {
        1.0
    } else {
        value_as_f64(rates.and_then(|r| r.get("divine")))
    };

    if exalt_per_primary <= 0.0 && primary == "divine" && fallback_exalt_per_divine > 0.0 {
        exalt_per_primary = fallback_exalt_per_divine;
    }

    (exalt_per_primary, divine_per_primary, chaos_per_primary)
}

fn round_quote_currency(item_id: &str, self_id: &str, raw: f64) -> f64 {
    if item_id == self_id {
        return 1.0;
    }
    if raw > 0.0 {
        let digits = if raw < 1.0 { 6 } else { 4 };
        round_py(raw, digits)
    } else {
        0.0
    }
}

/// Parse a `poe.ninja` exchange overview JSON payload into `EconomyQuote` entries.
pub fn parse_exchange_payload(
    data: &Value,
    category: &str,
    rates_acc: &mut HashMap<String, f64>,
    fallback_exalt_per_divine: f64,
) -> (Vec<EconomyQuote>, f64, f64) {
    let core = data.get("core").and_then(Value::as_object);
    let (exalt_per_primary, divine_per_primary, chaos_per_primary) =
        compute_core_multipliers(core, fallback_exalt_per_divine);

    let primary = core
        .and_then(|c| c.get("primary"))
        .and_then(Value::as_str)
        .unwrap_or("exalted")
        .to_lowercase();
    let core_rates = core.and_then(|c| c.get("rates")).and_then(Value::as_object);

    let mut items_meta: HashMap<String, &serde_json::Map<String, Value>> = HashMap::new();
    if let Some(arr) = core.and_then(|c| c.get("items")).and_then(Value::as_array) {
        for item_obj in arr {
            if let Some(map) = item_obj.as_object() {
                let id = value_as_str(map.get("id"));
                if !id.is_empty() {
                    items_meta.insert(id.to_string(), map);
                }
            }
        }
    }
    if let Some(arr) = data.get("items").and_then(Value::as_array) {
        for item_obj in arr {
            if let Some(map) = item_obj.as_object() {
                let id = value_as_str(map.get("id"));
                if !id.is_empty() {
                    items_meta.insert(id.to_string(), map);
                }
            }
        }
    }

    let mut quotes = Vec::new();
    let mut seen_ids = HashSet::new();

    if let Some(lines) = data.get("lines").and_then(Value::as_array) {
        for line in lines {
            let Some(line_obj) = line.as_object() else {
                continue;
            };
            let item_id = value_as_str(line_obj.get("id"));
            if item_id.is_empty() {
                continue;
            }
            let meta = items_meta.get(item_id).copied();
            let meta_name = meta.map(|m| value_as_str(m.get("name"))).unwrap_or("");
            let name = if !meta_name.is_empty() {
                meta_name.to_string()
            } else {
                title_case(&item_id.replace('-', " "))
            };
            let primary_val = value_as_f64(line_obj.get("primaryValue"));

            let (raw_ex, raw_div, raw_ch) = if category == "Currency"
                && matches!(item_id, "exalted" | "divine" | "chaos")
                && core_rates.is_some_and(|r| !r.is_empty())
            {
                let cr = core_rates.expect("checked is_some");
                let core_val = |target: &str| -> f64 {
                    if item_id == target {
                        return 1.0;
                    }
                    if item_id == primary {
                        let v = value_as_f64(cr.get(target));
                        return if v > 0.0 { v } else { 0.0 };
                    }
                    let r_item = value_as_f64(cr.get(item_id));
                    if r_item <= 0.0 {
                        return 0.0;
                    }
                    if target == primary {
                        return 1.0 / r_item;
                    }
                    let r_target = value_as_f64(cr.get(target));
                    if r_target > 0.0 {
                        r_target / r_item
                    } else {
                        0.0
                    }
                };

                let ex_c = core_val("exalted");
                let div_c = core_val("divine");
                let ch_c = core_val("chaos");
                (
                    if ex_c > 0.0 {
                        ex_c
                    } else if exalt_per_primary > 0.0 {
                        primary_val * exalt_per_primary
                    } else {
                        0.0
                    },
                    if div_c > 0.0 {
                        div_c
                    } else if divine_per_primary > 0.0 {
                        primary_val * divine_per_primary
                    } else {
                        0.0
                    },
                    if ch_c > 0.0 {
                        ch_c
                    } else if chaos_per_primary > 0.0 {
                        primary_val * chaos_per_primary
                    } else {
                        0.0
                    },
                )
            } else {
                (
                    if item_id == "exalted" {
                        1.0
                    } else if exalt_per_primary > 0.0 {
                        primary_val * exalt_per_primary
                    } else {
                        0.0
                    },
                    if item_id == "divine" {
                        1.0
                    } else if divine_per_primary > 0.0 {
                        primary_val * divine_per_primary
                    } else {
                        0.0
                    },
                    if item_id == "chaos" {
                        1.0
                    } else if chaos_per_primary > 0.0 {
                        primary_val * chaos_per_primary
                    } else {
                        0.0
                    },
                )
            };

            let exalted_val = round_quote_currency(item_id, "exalted", raw_ex);
            let divine_val = round_quote_currency(item_id, "divine", raw_div);
            let chaos_val = round_quote_currency(item_id, "chaos", raw_ch);

            let (change_7d, sparkline) = extract_sparkline(line_obj.get("sparkline"));
            let vol_ex = value_as_opt_f64(line_obj.get("volumePrimaryValue"))
                .filter(|_| exalt_per_primary > 0.0)
                .map(|v| round_py(v * exalt_per_primary, 2));
            let icon_url = meta
                .map(|m| {
                    normalize_icon_url_with_base(
                        value_as_str(m.get("image")),
                        "https://assets.poe.ninja",
                    )
                })
                .unwrap_or_default();

            quotes.push(EconomyQuote {
                name: name.clone(),
                base_type: name,
                category: category.to_string(),
                exalted_value: exalted_val,
                divine_value: divine_val,
                chaos_value: chaos_val,
                change_7d,
                sparkline,
                volume_exalted: vol_ex,
                listing_count: None,
                corrupted: false,
                icon_url,
                source: "poe.ninja".to_string(),
                variant: String::new(),
            });
            seen_ids.insert(item_id.to_string());

            if exalted_val > 0.0 {
                rates_acc.insert(item_id.to_string(), exalted_val);
                if let Some(details_id) = meta.map(|m| value_as_str(m.get("detailsId"))) {
                    if !details_id.is_empty() {
                        rates_acc.insert(details_id.to_string(), exalted_val);
                    }
                }
            }
        }
    }

    // Ensure core currency items (Divine Orb, Exalted Orb, Chaos Orb) are always indexed.
    if category == "Currency" {
        if let Some(core_items) = core.and_then(|c| c.get("items")).and_then(Value::as_array) {
            for core_item in core_items {
                let Some(ci) = core_item.as_object() else {
                    continue;
                };
                let cid = value_as_str(ci.get("id"));
                if cid.is_empty() {
                    continue;
                }
                let raw_name = value_as_str(ci.get("name"));
                let cname = if !raw_name.is_empty() {
                    raw_name.to_string()
                } else {
                    title_case(cid)
                };

                let pval = if cid == primary {
                    1.0
                } else {
                    let r = value_as_f64(core_rates.and_then(|cr| cr.get(cid)));
                    if r > 0.0 {
                        1.0 / r
                    } else {
                        0.0
                    }
                };

                let exalted_val = if cid == "exalted" {
                    1.0
                } else if exalt_per_primary > 0.0 {
                    round_py(pval * exalt_per_primary, 4)
                } else {
                    0.0
                };
                let divine_val = if cid == "divine" {
                    1.0
                } else if divine_per_primary > 0.0 {
                    round_py(pval * divine_per_primary, 4)
                } else {
                    0.0
                };
                let chaos_val = if cid == "chaos" {
                    1.0
                } else if chaos_per_primary > 0.0 {
                    round_py(pval * chaos_per_primary, 4)
                } else {
                    0.0
                };

                if exalted_val > 0.0 {
                    rates_acc.insert(cid.to_string(), exalted_val);
                    let details_id = value_as_str(ci.get("detailsId"));
                    if !details_id.is_empty() {
                        rates_acc.insert(details_id.to_string(), exalted_val);
                    }
                }

                if seen_ids.insert(cid.to_string()) {
                    quotes.push(EconomyQuote {
                        name: cname.clone(),
                        base_type: cname,
                        category: "Currency".to_string(),
                        exalted_value: exalted_val,
                        divine_value: divine_val,
                        chaos_value: chaos_val,
                        change_7d: None,
                        sparkline: Vec::new(),
                        volume_exalted: None,
                        listing_count: None,
                        corrupted: false,
                        icon_url: normalize_icon_url_with_base(
                            value_as_str(ci.get("image")),
                            "https://assets.poe.ninja",
                        ),
                        source: "poe.ninja".to_string(),
                        variant: String::new(),
                    });
                }
            }
        }
    }

    let ex_per_div = if primary == "divine" {
        exalt_per_primary
    } else if divine_per_primary > 0.0 {
        exalt_per_primary / divine_per_primary
    } else {
        0.0
    };
    let ex_per_chaos = if primary == "chaos" {
        exalt_per_primary
    } else if chaos_per_primary > 0.0 {
        exalt_per_primary / chaos_per_primary
    } else {
        0.0
    };

    (quotes, ex_per_div, ex_per_chaos)
}

/// Parse a `poe2db.tw/us/Economy_*` HTML table and normalize quotes to Exalted Orbs.
pub fn parse_poe2db_economy_html(
    html_text: &str,
    category: &str,
    rates_acc: &mut HashMap<String, f64>,
    mut ex_per_div: f64,
    mut ex_per_chaos: f64,
) -> (Vec<EconomyQuote>, f64, f64) {
    let Some(tbody_caps) = TBODY_RE.captures(html_text) else {
        return (Vec::new(), ex_per_div, ex_per_chaos);
    };
    let tbody = &tbody_caps[1];

    struct ParsedRow {
        item_slug: String,
        name: String,
        icon_url: String,
        pairs: Vec<(f64, String)>,
        change_7d: Option<f64>,
        sparkline: Vec<Option<f64>>,
        units_24h: Option<i64>,
    }

    let mut parsed_rows = Vec::new();
    for row_caps in TR_RE.captures_iter(tbody) {
        let row_html = &row_caps[1];
        let tds: Vec<&str> = TD_RE
            .captures_iter(row_html)
            .map(|c| c.get(1).map_or("", |m| m.as_str()))
            .collect();
        if tds.len() < 4 {
            continue;
        }

        let Some(anchor_caps) = ANCHOR_RE.captures(tds[0]) else {
            continue;
        };
        let item_slug = anchor_caps[1].trim().to_lowercase();
        let raw_name = TAG_RE.replace_all(&anchor_caps[2], "");
        let name = decode_html_entities(raw_name.trim()).into_owned();
        if item_slug.is_empty() || name.is_empty() {
            continue;
        }

        let icon_url = IMG_SRC_RE
            .captures(tds[0])
            .map(|c| normalize_icon_url_with_base(&c[1], "https://cdn.poe2db.tw"))
            .unwrap_or_default();

        let pairs: Vec<(f64, String)> = PAIR_RE
            .captures_iter(tds[1])
            .filter_map(|c| {
                let num = c[1].replace(',', "").parse::<f64>().ok()?;
                Some((num, c[2].to_lowercase()))
            })
            .collect();

        let change_7d = PCT_RE
            .captures(tds[2])
            .and_then(|c| c[1].parse::<f64>().ok());

        let svg_h = SVG_H_RE
            .captures(tds[2])
            .and_then(|c| c[1].parse::<f64>().ok())
            .unwrap_or(22.0);
        let mut sparkline = Vec::new();
        if let Some(path_caps) = PATH_D_RE.captures(tds[2]) {
            for pt_caps in PTS_Y_RE.captures_iter(&path_caps[1]) {
                if let Ok(y) = pt_caps[1].parse::<f64>() {
                    sparkline.push(Some(round_py(svg_h - y, 3)));
                }
            }
        }

        let td3_text = TAG_RE.replace_all(tds[3], " ");
        let units_24h = VOL_RE
            .captures(&td3_text)
            .and_then(|c| c[1].replace(',', "").parse::<i64>().ok());

        parsed_rows.push(ParsedRow {
            item_slug,
            name,
            icon_url,
            pairs,
            change_7d,
            sparkline,
            units_24h,
        });
    }

    if category == "Currency" {
        let mut found_ex_per_div = 0.0;
        let mut found_chaos_per_div = 0.0;
        let mut found_ex_per_chaos = 0.0;

        for row in &parsed_rows {
            if row.pairs.len() < 2 {
                continue;
            }
            let (n1, s1) = (row.pairs[0].0, row.pairs[0].1.as_str());
            let (n2, s2) = (row.pairs[1].0, row.pairs[1].1.as_str());
            if n1 <= 0.0 || n2 <= 0.0 {
                continue;
            }
            match (s1, s2) {
                ("divine", "exalted") => found_ex_per_div = n2 / n1,
                ("exalted", "divine") => found_ex_per_div = n1 / n2,
                ("divine", "chaos") => found_chaos_per_div = n2 / n1,
                ("chaos", "divine") => found_chaos_per_div = n1 / n2,
                ("chaos", "exalted") => found_ex_per_chaos = n2 / n1,
                ("exalted", "chaos") => found_ex_per_chaos = n1 / n2,
                _ => {}
            }
        }

        if found_ex_per_div > 0.0 {
            ex_per_div = found_ex_per_div;
        }
        if found_ex_per_chaos > 0.0 {
            ex_per_chaos = found_ex_per_chaos;
        } else if ex_per_div > 0.0 && found_chaos_per_div > 0.0 {
            ex_per_chaos = ex_per_div / found_chaos_per_div;
        }
    }

    let mut quotes = Vec::new();
    for row in parsed_rows {
        if row.pairs.len() < 2 {
            continue;
        }
        let (n1, s1) = (row.pairs[0].0, row.pairs[0].1.as_str());
        let (n2, s2) = (row.pairs[1].0, row.pairs[1].1.as_str());

        let (ref_slug, ratio) = if s2 == row.item_slug && n2 > 0.0 {
            (s1, n1 / n2)
        } else if s1 == row.item_slug && n1 > 0.0 {
            (s2, n2 / n1)
        } else {
            continue;
        };

        let exalted_val = if row.item_slug == "exalted" {
            1.0
        } else if ref_slug == "exalted" {
            ratio
        } else if ref_slug == "divine" {
            if ex_per_div > 0.0 {
                ratio * ex_per_div
            } else {
                0.0
            }
        } else if ref_slug == "chaos" {
            if ex_per_chaos > 0.0 {
                ratio * ex_per_chaos
            } else {
                0.0
            }
        } else {
            0.0
        };

        let divine_val = if row.item_slug == "divine" {
            1.0
        } else if ex_per_div > 0.0 {
            exalted_val / ex_per_div
        } else {
            0.0
        };
        let chaos_val = if row.item_slug == "chaos" {
            1.0
        } else if ex_per_chaos > 0.0 {
            exalted_val / ex_per_chaos
        } else {
            0.0
        };

        let exalted_rounded = if row.item_slug == "exalted" {
            1.0
        } else {
            round_py(exalted_val, 4)
        };
        let divine_rounded = if row.item_slug == "divine" {
            1.0
        } else {
            round_py(divine_val, 4)
        };
        let chaos_rounded = if row.item_slug == "chaos" {
            1.0
        } else {
            round_py(chaos_val, 4)
        };

        let vol_ex = row
            .units_24h
            .filter(|_| exalted_rounded > 0.0)
            .map(|u| round_py((u as f64) * exalted_rounded, 2));

        if exalted_rounded > 0.0 {
            rates_acc.insert(row.item_slug.clone(), exalted_rounded);
            let stripped = row.name.to_lowercase().replace('\'', "");
            let name_slug = SLUG_NON_ALNUM_RE
                .replace_all(&stripped, "-")
                .trim_matches('-')
                .to_string();
            if !name_slug.is_empty() {
                rates_acc.insert(name_slug, exalted_rounded);
            }
        }

        quotes.push(EconomyQuote {
            name: row.name.clone(),
            base_type: row.name,
            category: category.to_string(),
            exalted_value: exalted_rounded,
            divine_value: divine_rounded,
            chaos_value: chaos_rounded,
            change_7d: row.change_7d,
            sparkline: row.sparkline,
            volume_exalted: vol_ex,
            listing_count: None,
            corrupted: false,
            icon_url: row.icon_url,
            source: "poe2db.tw".to_string(),
            variant: String::new(),
        });
    }

    (quotes, ex_per_div, ex_per_chaos)
}

/// Parse a `poe.ninja` stash item overview JSON payload into `EconomyQuote` entries.
pub fn parse_stash_payload(
    data: &Value,
    category: &str,
    fallback_exalt_per_divine: f64,
) -> Vec<EconomyQuote> {
    let core = data.get("core").and_then(Value::as_object);
    let (exalt_per_primary, divine_per_primary, chaos_per_primary) =
        compute_core_multipliers(core, fallback_exalt_per_divine);

    let mut quotes = Vec::new();
    let Some(lines) = data.get("lines").and_then(Value::as_array) else {
        return quotes;
    };

    for line in lines {
        let Some(obj) = line.as_object() else {
            continue;
        };
        let name = value_as_str(obj.get("name"));
        if name.is_empty() {
            continue;
        }
        let raw_base = value_as_str(obj.get("baseType"));
        let base_type = if !raw_base.is_empty() { raw_base } else { name };
        let primary_val = value_as_f64(obj.get("primaryValue"));

        let exalted_val = if exalt_per_primary > 0.0 {
            round_py(primary_val * exalt_per_primary, 4)
        } else {
            0.0
        };
        let divine_val = if divine_per_primary > 0.0 {
            round_py(primary_val * divine_per_primary, 4)
        } else {
            0.0
        };
        let chaos_val = if chaos_per_primary > 0.0 {
            round_py(primary_val * chaos_per_primary, 4)
        } else {
            0.0
        };

        let spark = obj.get("sparkLine").or_else(|| obj.get("sparkline"));
        let (change_7d, sparkline) = extract_sparkline(spark);

        quotes.push(EconomyQuote {
            name: name.to_string(),
            base_type: base_type.to_string(),
            category: category.to_string(),
            exalted_value: exalted_val,
            divine_value: divine_val,
            chaos_value: chaos_val,
            change_7d,
            sparkline,
            volume_exalted: None,
            listing_count: value_as_opt_i64(obj.get("listingCount")),
            corrupted: obj
                .get("corrupted")
                .and_then(Value::as_bool)
                .unwrap_or(false),
            icon_url: normalize_icon_url_with_base(
                value_as_str(obj.get("icon")),
                "https://web.poecdn.com",
            ),
            source: "poe.ninja".to_string(),
            variant: value_as_str(obj.get("variant")).to_string(),
        });
    }

    quotes
}

fn query_tokens(norm_text: &str) -> Vec<String> {
    QUERY_SPLIT_RE
        .split(norm_text)
        .filter(|tok| !tok.is_empty())
        .map(ToOwned::to_owned)
        .collect()
}

fn score_quote_match(
    q_norm: &str,
    q_tokens: &[String],
    quote: &EconomyQuote,
) -> Option<(u8, usize)> {
    let name_norm = norm_key(&quote.name);
    let base_norm = norm_key(&quote.base_type);
    let combined = if !base_norm.is_empty() && base_norm != name_norm {
        format!("{name_norm} {base_norm}")
    } else {
        name_norm.clone()
    };

    if q_norm == name_norm || q_norm == base_norm || q_norm == combined {
        return Some((0, if q_norm == name_norm { 0 } else { 1 }));
    }
    if name_norm.contains(q_norm) {
        return Some((1, 0));
    }
    if base_norm.contains(q_norm) || combined.contains(q_norm) {
        return Some((1, 1));
    }
    if q_tokens.is_empty() {
        return None;
    }

    let comb_tokens: HashSet<String> = query_tokens(&combined).into_iter().collect();
    if q_tokens.iter().all(|tok| comb_tokens.contains(tok)) {
        return Some((2, comb_tokens.len().saturating_sub(q_tokens.len())));
    }

    let name_tokens = query_tokens(&name_norm);
    let q_token_set: HashSet<&str> = q_tokens.iter().map(String::as_str).collect();
    if name_tokens.len() >= 2
        && name_tokens
            .iter()
            .all(|tok| q_token_set.contains(tok.as_str()))
    {
        return Some((3, q_token_set.len().saturating_sub(name_tokens.len())));
    }
    if name_tokens.len() == 1
        && name_tokens[0].len() >= 5
        && q_tokens.len() >= 2
        && q_token_set.contains(name_tokens[0].as_str())
        && quote.category.starts_with("Unique")
    {
        return Some((3, q_token_set.len()));
    }

    None
}

enum FetchKind {
    Ok,
    HardBlock,
    RateLimited(f64),
    TransientError,
    OtherError,
}

struct JsonFetchResult {
    payload: Option<Value>,
    kind: FetchKind,
}

#[derive(Default)]
struct ClientState {
    leagues_cache: Vec<LeagueInfo>,
    leagues_fetched_at: f64,
    league_quotes: HashMap<String, Vec<EconomyQuote>>,
    league_rates: HashMap<String, CurrencyRates>,
    loaded_categories: HashMap<String, HashSet<String>>,
    ninja_blocked_until: f64,
    consecutive_transient: u32,
    last_retry_after_secs: Option<f64>,
}

/// Async PoE2 economy client with `poe.ninja` primary source and `poe2db.tw` HTML fallback.
#[derive(Clone)]
pub struct EconomyClient {
    http: Client,
    cache_dir: PathBuf,
    ninja_base_url: String,
    poe2db_base_url: String,
    poe2scout_base_url: Option<String>,
    cache_ttl_secs: f64,
    ninja_cooldown_secs: f64,
    max_429_retries: usize,
    state: Arc<Mutex<ClientState>>,
}

impl fmt::Debug for EconomyClient {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("EconomyClient")
            .field("cache_dir", &self.cache_dir)
            .field("ninja_base_url", &self.ninja_base_url)
            .field("poe2db_base_url", &self.poe2db_base_url)
            .field("poe2scout_base_url", &self.poe2scout_base_url)
            .field("cache_ttl_secs", &self.cache_ttl_secs)
            .field("ninja_cooldown_secs", &self.ninja_cooldown_secs)
            .field("ninja_blocked", &self.is_ninja_blocked())
            .finish()
    }
}

fn build_http_client(timeout: Duration) -> Result<Client, EconomyError> {
    let mut default_headers = HeaderMap::new();
    default_headers.insert(ACCEPT, HeaderValue::from_static("application/json"));
    let user_agent = format!("PoE2-Exalt-Overlay/{APP_VERSION} (desktop-price-checker)");
    Ok(Client::builder()
        .user_agent(user_agent)
        .default_headers(default_headers)
        .timeout(timeout)
        .redirect(Policy::limited(10))
        .build()?)
}

fn lock_state(state: &Mutex<ClientState>) -> std::sync::MutexGuard<'_, ClientState> {
    state.lock().unwrap_or_else(|e| e.into_inner())
}

fn trim_base(url: &str) -> String {
    url.trim_end_matches('/').to_string()
}

fn parse_retry_after(headers: &HeaderMap) -> Option<f64> {
    let raw = headers.get(RETRY_AFTER)?.to_str().ok()?.trim();
    let val = raw.parse::<f64>().ok()?;
    if val.is_finite() && val >= 0.0 {
        Some(val)
    } else {
        None
    }
}

impl EconomyClient {
    /// Create a production client using the platform cache dir and official upstream endpoints.
    pub fn new(cache_dir: Option<PathBuf>) -> Result<Self, EconomyError> {
        let base_cache = cache_dir.unwrap_or_else(get_cache_dir).join("economy");
        let _ = std::fs::create_dir_all(&base_cache);
        let http = build_http_client(Duration::from_secs(10))?;
        Ok(Self {
            http,
            cache_dir: base_cache,
            ninja_base_url: POE_NINJA_BASE.to_string(),
            poe2db_base_url: POE2DB_BASE.to_string(),
            poe2scout_base_url: Some(POE2SCOUT_BASE.to_string()),
            cache_ttl_secs: DEFAULT_CACHE_TTL_SECS,
            ninja_cooldown_secs: DEFAULT_NINJA_COOLDOWN_SECS,
            max_429_retries: 1,
            state: Arc::new(Mutex::new(ClientState::default())),
        })
    }

    /// Create a client pointing at custom `poe.ninja` and `poe2db.tw` base URLs (e.g. `wiremock`).
    ///
    /// Disables live `poe2scout` calls by default so tests remain completely hermetic.
    pub fn with_base_urls(
        cache_dir: PathBuf,
        ninja_base_url: impl Into<String>,
        poe2db_base_url: impl Into<String>,
    ) -> Result<Self, EconomyError> {
        let econ_cache = cache_dir.join("economy");
        let _ = std::fs::create_dir_all(&econ_cache);
        let http = build_http_client(Duration::from_secs(10))?;
        Ok(Self {
            http,
            cache_dir: econ_cache,
            ninja_base_url: trim_base(&ninja_base_url.into()),
            poe2db_base_url: trim_base(&poe2db_base_url.into()),
            poe2scout_base_url: None,
            cache_ttl_secs: DEFAULT_CACHE_TTL_SECS,
            ninja_cooldown_secs: DEFAULT_NINJA_COOLDOWN_SECS,
            max_429_retries: 1,
            state: Arc::new(Mutex::new(ClientState::default())),
        })
    }

    pub fn with_poe2scout_base_url(mut self, url: Option<String>) -> Self {
        self.poe2scout_base_url = url.map(|u| trim_base(&u));
        self
    }

    pub fn with_cache_ttl(mut self, ttl: Duration) -> Self {
        self.cache_ttl_secs = ttl.as_secs_f64();
        self
    }

    pub fn with_ninja_cooldown(mut self, cooldown: Duration) -> Self {
        self.ninja_cooldown_secs = cooldown.as_secs_f64();
        self
    }

    pub fn with_timeout(mut self, timeout: Duration) -> Result<Self, EconomyError> {
        self.http = build_http_client(timeout)?;
        Ok(self)
    }

    pub fn with_max_429_retries(mut self, retries: usize) -> Self {
        self.max_429_retries = retries;
        self
    }

    pub fn ninja_base_url(&self) -> &str {
        &self.ninja_base_url
    }

    pub fn poe2db_base_url(&self) -> &str {
        &self.poe2db_base_url
    }

    pub fn cache_dir(&self) -> &Path {
        &self.cache_dir
    }

    /// Returns `true` if `poe.ninja` is currently in a cooldown window.
    pub fn is_ninja_blocked(&self) -> bool {
        let now = now_secs();
        let guard = lock_state(&self.state);
        now < guard.ninja_blocked_until
    }

    /// Remaining cooldown seconds before `poe.ninja` will be probed again.
    pub fn ninja_blocked_remaining_secs(&self) -> f64 {
        let now = now_secs();
        let guard = lock_state(&self.state);
        (guard.ninja_blocked_until - now).max(0.0)
    }

    /// Last parsed `Retry-After` backoff duration observed on HTTP 429, if any.
    pub fn last_retry_after_secs(&self) -> Option<f64> {
        let guard = lock_state(&self.state);
        guard.last_retry_after_secs
    }

    fn record_fetch_outcome(&self, kind: &FetchKind) {
        let now = now_secs();
        let mut guard = lock_state(&self.state);
        match *kind {
            FetchKind::Ok => {
                guard.consecutive_transient = 0;
            }
            FetchKind::RateLimited(retry_after) => {
                let capped = retry_after.clamp(1.0, 60.0);
                guard.last_retry_after_secs = Some(capped);
                guard.ninja_blocked_until = guard.ninja_blocked_until.max(now + capped);
            }
            FetchKind::HardBlock => {
                guard.ninja_blocked_until = guard
                    .ninja_blocked_until
                    .max(now + self.ninja_cooldown_secs);
            }
            FetchKind::TransientError => {
                guard.consecutive_transient = guard.consecutive_transient.saturating_add(1);
                if guard.consecutive_transient >= 2 {
                    let transient_cd = self.ninja_cooldown_secs.min(TRANSIENT_COOLDOWN_SECS);
                    guard.ninja_blocked_until = guard.ninja_blocked_until.max(now + transient_cd);
                }
            }
            FetchKind::OtherError => {}
        }
    }

    fn cache_file(&self, league: &str, kind: &str, category: &str) -> PathBuf {
        self.cache_dir.join(format!(
            "{}__{}__{}.json",
            safe_slug(league),
            kind,
            category
        ))
    }

    fn read_disk_cache_wrapper(&self, cache_file: &Path) -> Option<Value> {
        let raw = std::fs::read_to_string(cache_file).ok()?;
        let parsed: Value = serde_json::from_str(&raw).ok()?;
        parsed.is_object().then_some(parsed)
    }

    fn read_disk_cache_payload(&self, cache_file: &Path) -> Option<Value> {
        self.read_disk_cache_wrapper(cache_file)
            .and_then(|mut w| w.as_object_mut()?.remove("payload"))
    }

    async fn fetch_json_cached(
        &self,
        url: &str,
        cache_file: &Path,
        force_refresh: bool,
        allow_stale: bool,
    ) -> JsonFetchResult {
        let now = now_secs();
        let cached_obj = self.read_disk_cache_wrapper(cache_file);
        if let Some(ref wrapper) = cached_obj {
            let fetched_at = value_as_f64(wrapper.get("fetched_at"));
            if !force_refresh && (now - fetched_at) < self.cache_ttl_secs {
                if let Some(payload) = wrapper.get("payload").cloned() {
                    return JsonFetchResult {
                        payload: Some(payload),
                        kind: FetchKind::Ok,
                    };
                }
            }
        }

        let etag = cached_obj
            .as_ref()
            .and_then(|w| w.get("etag"))
            .and_then(Value::as_str)
            .filter(|s| !s.is_empty())
            .map(ToOwned::to_owned);

        let mut kind = FetchKind::OtherError;
        for attempt in 0..=self.max_429_retries {
            let mut req = self.http.get(url);
            if let Some(ref tag) = etag {
                req = req.header(IF_NONE_MATCH, tag);
            }

            let resp = match req.send().await {
                Ok(r) => r,
                Err(_) => {
                    // TLS, connect, timeout, or DNS failure -> hard fallback to poe2db.tw.
                    kind = FetchKind::HardBlock;
                    break;
                }
            };

            let status = resp.status();
            if status == StatusCode::NOT_MODIFIED {
                if let Some(mut wrapper) = cached_obj.clone() {
                    if let Some(payload) = wrapper.get("payload").cloned() {
                        if let Some(map) = wrapper.as_object_mut() {
                            map.insert("fetched_at".to_string(), json!(now));
                        }
                        if let Ok(serialized) = serde_json::to_string(&wrapper) {
                            let _ = atomic_write_text(cache_file, &serialized);
                        }
                        return JsonFetchResult {
                            payload: Some(payload),
                            kind: FetchKind::Ok,
                        };
                    }
                }
                kind = FetchKind::OtherError;
                break;
            }

            if status == StatusCode::OK {
                let new_etag = resp
                    .headers()
                    .get(ETAG)
                    .and_then(|h| h.to_str().ok())
                    .unwrap_or("")
                    .to_string();
                let body = match resp.text().await {
                    Ok(t) => t,
                    Err(_) => {
                        kind = FetchKind::HardBlock;
                        break;
                    }
                };
                match serde_json::from_str::<Value>(&body) {
                    Ok(payload) => {
                        let wrapper = json!({
                            "fetched_at": now,
                            "etag": new_etag,
                            "payload": payload,
                        });
                        if let Ok(serialized) = serde_json::to_string(&wrapper) {
                            let _ = atomic_write_text(cache_file, &serialized);
                        }
                        return JsonFetchResult {
                            payload: Some(payload),
                            kind: FetchKind::Ok,
                        };
                    }
                    Err(_) => {
                        // E.g. FortiGuard / ISP HTTP 200 HTML block page.
                        kind = FetchKind::HardBlock;
                        break;
                    }
                }
            }

            if status == StatusCode::TOO_MANY_REQUESTS {
                let ra_opt = parse_retry_after(resp.headers());
                let can_inline_retry = attempt < self.max_429_retries
                    && match ra_opt {
                        Some(v) => v <= MAX_INLINE_RETRY_SLEEP_SECS,
                        None => true,
                    };
                if can_inline_retry {
                    let sleep_secs = ra_opt
                        .map(|v| v.clamp(0.0, MAX_INLINE_RETRY_SLEEP_SECS))
                        .unwrap_or(DEFAULT_INLINE_RETRY_SLEEP_SECS);
                    if sleep_secs > 0.0 {
                        tokio::time::sleep(Duration::from_secs_f64(sleep_secs)).await;
                    }
                    continue;
                }
                let cooldown = ra_opt.unwrap_or(DEFAULT_RETRY_AFTER_SECS).clamp(1.0, 60.0);
                kind = FetchKind::RateLimited(cooldown);
                break;
            }

            if status == StatusCode::FORBIDDEN {
                kind = FetchKind::HardBlock;
                break;
            }
            if status.is_server_error() {
                kind = FetchKind::TransientError;
                break;
            }
            kind = FetchKind::OtherError;
            break;
        }

        let stale = if allow_stale {
            cached_obj.and_then(|mut w| w.as_object_mut()?.remove("payload"))
        } else {
            None
        };
        JsonFetchResult {
            payload: stale,
            kind,
        }
    }

    async fn fetch_text_cached(
        &self,
        url: &str,
        cache_file: &Path,
        force_refresh: bool,
    ) -> Option<String> {
        let now = now_secs();
        let cached_obj = self.read_disk_cache_wrapper(cache_file);
        if let Some(ref wrapper) = cached_obj {
            let fetched_at = value_as_f64(wrapper.get("fetched_at"));
            if !force_refresh && (now - fetched_at) < self.cache_ttl_secs {
                if let Some(text) = wrapper.get("text").and_then(Value::as_str) {
                    return Some(text.to_string());
                }
            }
        }

        let mut req = self.http.get(url).header(
            ACCEPT,
            "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        );
        if let Some(tag) = cached_obj
            .as_ref()
            .and_then(|w| w.get("etag"))
            .and_then(Value::as_str)
            .filter(|s| !s.is_empty())
        {
            req = req.header(IF_NONE_MATCH, tag);
        }

        if let Ok(resp) = req.send().await {
            let status = resp.status();
            if status == StatusCode::NOT_MODIFIED {
                if let Some(mut wrapper) = cached_obj.clone() {
                    if let Some(text) = wrapper
                        .get("text")
                        .and_then(Value::as_str)
                        .map(ToOwned::to_owned)
                    {
                        if let Some(map) = wrapper.as_object_mut() {
                            map.insert("fetched_at".to_string(), json!(now));
                        }
                        if let Ok(serialized) = serde_json::to_string(&wrapper) {
                            let _ = atomic_write_text(cache_file, &serialized);
                        }
                        return Some(text);
                    }
                }
            } else if status == StatusCode::OK {
                let new_etag = resp
                    .headers()
                    .get(ETAG)
                    .and_then(|h| h.to_str().ok())
                    .unwrap_or("")
                    .to_string();
                if let Ok(text) = resp.text().await {
                    if text.to_ascii_lowercase().contains("<tbody") {
                        let wrapper = json!({
                            "fetched_at": now,
                            "etag": new_etag,
                            "text": text,
                        });
                        if let Ok(serialized) = serde_json::to_string(&wrapper) {
                            let _ = atomic_write_text(cache_file, &serialized);
                        }
                        return Some(text);
                    }
                }
            }
        }

        cached_obj.and_then(|w| w.get("text").and_then(Value::as_str).map(ToOwned::to_owned))
    }

    /// Fetch the active PoE2 league list (index 0 is the current challenge league).
    pub async fn get_leagues(&self, force_refresh: bool) -> Vec<LeagueInfo> {
        let now = now_secs();
        {
            let mut guard = lock_state(&self.state);
            if !force_refresh
                && !guard.leagues_cache.is_empty()
                && (now - guard.leagues_fetched_at) < self.cache_ttl_secs
            {
                return guard.leagues_cache.clone();
            }
            if force_refresh {
                guard.ninja_blocked_until = 0.0;
                guard.consecutive_transient = 0;
                guard.last_retry_after_secs = None;
            }
        }

        let mut leagues = Vec::new();
        if force_refresh || !self.is_ninja_blocked() {
            let cache_file = self.cache_dir.join("leagues.json");
            let url = format!("{}/leagues", self.ninja_base_url);
            let res = self
                .fetch_json_cached(&url, &cache_file, force_refresh, true)
                .await;
            self.record_fetch_outcome(&res.kind);

            if let Some(Value::Array(entries)) = res.payload {
                for entry in entries {
                    if let Some(obj) = entry.as_object() {
                        let id = value_as_str(obj.get("id"));
                        if !id.is_empty() {
                            let raw_name = value_as_str(obj.get("name"));
                            let name = if !raw_name.is_empty() { raw_name } else { id };
                            leagues.push(LeagueInfo {
                                id: id.to_string(),
                                name: name.to_string(),
                            });
                        }
                    }
                }
            }
        }

        if leagues.is_empty() {
            let scout_file = self.cache_dir.join("leagues_scout.json");
            let scout_payload = if let Some(ref scout_base) = self.poe2scout_base_url {
                if force_refresh || !self.is_ninja_blocked() {
                    let url = format!("{scout_base}/leagues");
                    self.fetch_json_cached(&url, &scout_file, force_refresh, true)
                        .await
                        .payload
                } else {
                    self.read_disk_cache_payload(&scout_file)
                }
            } else {
                self.read_disk_cache_payload(&scout_file)
            };

            if let Some(Value::Array(entries)) = scout_payload {
                let mut current = Vec::new();
                let mut others = Vec::new();
                for entry in entries {
                    if let Some(obj) = entry.as_object() {
                        let val = value_as_str(obj.get("Value"));
                        if val.is_empty() {
                            continue;
                        }
                        let info = LeagueInfo {
                            id: val.to_string(),
                            name: val.to_string(),
                        };
                        if obj
                            .get("IsCurrent")
                            .and_then(Value::as_bool)
                            .unwrap_or(false)
                        {
                            current.push(info);
                        } else {
                            others.push(info);
                        }
                    }
                }
                leagues.extend(current);
                leagues.extend(others);
            }
        }

        if leagues.is_empty() {
            leagues = vec![
                LeagueInfo {
                    id: "Conquerors of Wraeclast".to_string(),
                    name: "Conquerors of Wraeclast".to_string(),
                },
                LeagueInfo {
                    id: "Standard".to_string(),
                    name: "Standard".to_string(),
                },
                LeagueInfo {
                    id: "Hardcore".to_string(),
                    name: "Hardcore".to_string(),
                },
            ];
        }

        {
            let mut guard = lock_state(&self.state);
            guard.leagues_cache = leagues.clone();
            guard.leagues_fetched_at = now;
        }
        leagues
    }

    /// Resolve `"auto"` (or empty string) to the current challenge league ID.
    pub async fn resolve_league(&self, configured_league: &str) -> String {
        let leagues = self.get_leagues(false).await;
        let trimmed = configured_league.trim();
        if trimmed.is_empty() || trimmed.eq_ignore_ascii_case("auto") {
            return leagues
                .first()
                .map(|l| l.id.clone())
                .unwrap_or_else(|| "Standard".to_string());
        }
        for lg in &leagues {
            if lg.id.eq_ignore_ascii_case(trimmed) {
                return lg.id.clone();
            }
        }
        trimmed.to_string()
    }

    async fn fetch_poe2db_category(
        &self,
        league: &str,
        category: &str,
        rates_acc: &mut HashMap<String, f64>,
        ex_per_div: f64,
        ex_per_chaos: f64,
        force_refresh: bool,
    ) -> (Vec<EconomyQuote>, f64, f64) {
        let Some(slug) = poe2db_category_slug(category) else {
            return (Vec::new(), ex_per_div, ex_per_chaos);
        };
        let url = format!("{}/{slug}", self.poe2db_base_url);
        let cache_file = self.cache_file(league, "poe2db", category);
        let Some(html_text) = self
            .fetch_text_cached(&url, &cache_file, force_refresh)
            .await
        else {
            return (Vec::new(), ex_per_div, ex_per_chaos);
        };
        parse_poe2db_economy_html(&html_text, category, rates_acc, ex_per_div, ex_per_chaos)
    }

    /// Ensure economy rates and quotes are loaded for `league` (with caching & `poe2db.tw` fallback).
    pub async fn ensure_loaded(
        &self,
        league: &str,
        include_all_categories: bool,
        force_refresh: bool,
    ) {
        let resolved = self.resolve_league(league).await;
        let ex_cats = if include_all_categories {
            ALL_EXCHANGE_CATEGORIES
        } else {
            CORE_EXCHANGE_CATEGORIES
        };
        let st_cats = if include_all_categories {
            ALL_STASH_CATEGORIES
        } else {
            CORE_STASH_CATEGORIES
        };

        let (mut loaded_set, mut ninja_unavailable, existing, mut rates_obj) = {
            let mut guard = lock_state(&self.state);
            let loaded_set = if force_refresh {
                guard
                    .loaded_categories
                    .entry(resolved.clone())
                    .or_default()
                    .clear();
                guard.ninja_blocked_until = 0.0;
                guard.consecutive_transient = 0;
                guard.last_retry_after_secs = None;
                HashSet::new()
            } else {
                guard
                    .loaded_categories
                    .entry(resolved.clone())
                    .or_default()
                    .clone()
            };
            let ninja_unavailable = !force_refresh && (now_secs() < guard.ninja_blocked_until);

            if !force_refresh {
                if ninja_unavailable
                    && ex_cats
                        .iter()
                        .filter(|c| poe2db_category_slug(c).is_some())
                        .all(|c| loaded_set.contains(*c))
                {
                    return;
                }
                if !ninja_unavailable
                    && ex_cats
                        .iter()
                        .chain(st_cats.iter())
                        .all(|c| loaded_set.contains(*c))
                {
                    return;
                }
            }

            let target_cats: HashSet<&str> =
                ex_cats.iter().chain(st_cats.iter()).copied().collect();
            let existing: Vec<EconomyQuote> = if force_refresh {
                Vec::new()
            } else {
                guard
                    .league_quotes
                    .get(&resolved)
                    .map(|qs| {
                        qs.iter()
                            .filter(|q| {
                                !target_cats.contains(q.category.as_str())
                                    || loaded_set.contains(q.category.as_str())
                            })
                            .cloned()
                            .collect()
                    })
                    .unwrap_or_default()
            };

            let rates_obj = match guard.league_rates.get(&resolved) {
                Some(prev) => prev.clone(),
                None => CurrencyRates {
                    league: resolved.clone(),
                    source: "poe.ninja".to_string(),
                    ..Default::default()
                },
            };

            (loaded_set, ninja_unavailable, existing, rates_obj)
        };

        let mut rates_acc = rates_obj.currency_to_exalted.clone();
        rates_acc.insert("exalted".to_string(), 1.0);
        let mut new_quotes = existing;
        let encoded_league = percent_encode_query(&resolved);

        // Fetch Currency first so Divine/Chaos -> Exalt multipliers are established.
        for &cat in ex_cats {
            if !force_refresh && loaded_set.contains(cat) {
                continue;
            }
            let cache_file = self.cache_file(&resolved, "exchange", cat);
            let mut payload: Option<Value> = None;

            if !ninja_unavailable {
                let url = format!(
                    "{}/exchange/current/overview?league={encoded_league}&type={cat}",
                    self.ninja_base_url
                );
                let allow_stale = poe2db_category_slug(cat).is_none();
                let res = self
                    .fetch_json_cached(&url, &cache_file, force_refresh, allow_stale)
                    .await;
                self.record_fetch_outcome(&res.kind);
                match res.kind {
                    FetchKind::HardBlock | FetchKind::RateLimited(_) => {
                        ninja_unavailable = true;
                    }
                    FetchKind::TransientError => {
                        ninja_unavailable = self.is_ninja_blocked();
                    }
                    FetchKind::Ok | FetchKind::OtherError => {}
                }
                payload = res.payload;
            }

            if let Some(ref data) = payload {
                if data.is_object() {
                    let (qs, ex_div, ex_chaos) = parse_exchange_payload(
                        data,
                        cat,
                        &mut rates_acc,
                        rates_obj.exalted_per_divine,
                    );
                    new_quotes.extend(qs);
                    if cat == "Currency" || rates_obj.exalted_per_divine <= 0.0 {
                        if ex_div > 0.0 {
                            rates_obj.exalted_per_divine = round_py(ex_div, 2);
                        }
                        if ex_chaos > 0.0 {
                            rates_obj.exalted_per_chaos = round_py(ex_chaos, 2);
                        }
                    }
                    loaded_set.insert(cat.to_string());
                    continue;
                }
            }

            // Fallback to poe2db.tw if poe.ninja failed or is cooling down.
            if poe2db_category_slug(cat).is_some() {
                let ex_div_cur = rates_obj.exalted_per_divine;
                let ex_chaos_cur = rates_acc
                    .get("chaos")
                    .copied()
                    .filter(|&v| v > 0.0)
                    .unwrap_or(rates_obj.exalted_per_chaos);
                let (qs, ex_div, ex_chaos) = self
                    .fetch_poe2db_category(
                        &resolved,
                        cat,
                        &mut rates_acc,
                        ex_div_cur,
                        ex_chaos_cur,
                        force_refresh,
                    )
                    .await;
                if !qs.is_empty() {
                    new_quotes.extend(qs);
                    if cat == "Currency" || rates_obj.exalted_per_divine <= 0.0 {
                        if ex_div > 0.0 {
                            rates_obj.exalted_per_divine = round_py(ex_div, 2);
                        }
                        if ex_chaos > 0.0 {
                            rates_obj.exalted_per_chaos = round_py(ex_chaos, 2);
                        }
                    }
                    loaded_set.insert(cat.to_string());
                    continue;
                }
            }

            if let Some(stale) = self.read_disk_cache_payload(&cache_file) {
                if stale.is_object() {
                    let (qs, ex_div, ex_chaos) = parse_exchange_payload(
                        &stale,
                        cat,
                        &mut rates_acc,
                        rates_obj.exalted_per_divine,
                    );
                    new_quotes.extend(qs);
                    if cat == "Currency" || rates_obj.exalted_per_divine <= 0.0 {
                        if ex_div > 0.0 {
                            rates_obj.exalted_per_divine = round_py(ex_div, 2);
                        }
                        if ex_chaos > 0.0 {
                            rates_obj.exalted_per_chaos = round_py(ex_chaos, 2);
                        }
                    }
                    loaded_set.insert(cat.to_string());
                }
            }
        }

        for &cat in st_cats {
            if !force_refresh && loaded_set.contains(cat) {
                continue;
            }
            let cache_file = self.cache_file(&resolved, "stash", cat);
            let payload = if !ninja_unavailable {
                let url = format!(
                    "{}/stash/current/item/overview?league={encoded_league}&type={cat}",
                    self.ninja_base_url
                );
                let res = self
                    .fetch_json_cached(&url, &cache_file, force_refresh, true)
                    .await;
                self.record_fetch_outcome(&res.kind);
                match res.kind {
                    FetchKind::HardBlock | FetchKind::RateLimited(_) => {
                        ninja_unavailable = true;
                    }
                    FetchKind::TransientError => {
                        ninja_unavailable = self.is_ninja_blocked();
                    }
                    FetchKind::Ok | FetchKind::OtherError => {}
                }
                res.payload
            } else {
                self.read_disk_cache_payload(&cache_file)
            };

            if let Some(ref data) = payload {
                if data.is_object() {
                    let qs = parse_stash_payload(data, cat, rates_obj.exalted_per_divine);
                    new_quotes.extend(qs);
                    loaded_set.insert(cat.to_string());
                }
            }
        }

        // Populate Trade2 short currency aliases.
        if rates_obj.exalted_per_divine > 0.0 {
            rates_acc.insert("divine".to_string(), rates_obj.exalted_per_divine);
            rates_acc.insert("div".to_string(), rates_obj.exalted_per_divine);
        }
        if rates_obj.exalted_per_chaos > 0.0 {
            rates_acc.insert("chaos".to_string(), rates_obj.exalted_per_chaos);
        }
        rates_acc.insert("exalted".to_string(), 1.0);
        rates_acc.insert("exalt".to_string(), 1.0);
        rates_acc.insert("exa".to_string(), 1.0);

        for &(ninja_key, aliases) in TRADE_CURRENCY_ALIASES {
            let mut found_val = None;
            for cand in std::iter::once(&ninja_key).chain(aliases.iter()) {
                if let Some(&v) = rates_acc.get(*cand) {
                    if v > 0.0 {
                        found_val = Some(v);
                        break;
                    }
                }
            }
            if let Some(val) = found_val {
                rates_acc.insert(ninja_key.to_string(), val);
                for &alias in aliases {
                    rates_acc.insert(alias.to_string(), val);
                }
            }
        }

        let has_poe2db = new_quotes.iter().any(|q| q.source == "poe2db.tw");
        let has_ninja = new_quotes.iter().any(|q| q.source == "poe.ninja");
        rates_obj.source = if has_poe2db && !has_ninja {
            "poe2db.tw".to_string()
        } else if has_ninja && has_poe2db {
            "poe.ninja + poe2db.tw".to_string()
        } else {
            "poe.ninja".to_string()
        };

        rates_obj.currency_to_exalted = rates_acc;
        rates_obj.fetched_at = now_secs();

        let mut guard = lock_state(&self.state);
        guard.loaded_categories.insert(resolved.clone(), loaded_set);
        guard.league_rates.insert(resolved.clone(), rates_obj);
        guard.league_quotes.insert(resolved, new_quotes);
    }

    pub async fn get_rates(&self, league: &str) -> CurrencyRates {
        let resolved = self.resolve_league(league).await;
        self.ensure_loaded(&resolved, false, false).await;
        let guard = lock_state(&self.state);
        guard
            .league_rates
            .get(&resolved)
            .cloned()
            .unwrap_or_else(|| CurrencyRates {
                league: resolved,
                currency_to_exalted: [("exalted".to_string(), 1.0)].into_iter().collect(),
                source: "poe.ninja".to_string(),
                ..Default::default()
            })
    }

    pub async fn get_all_quotes(&self, league: &str, include_all: bool) -> Vec<EconomyQuote> {
        let resolved = self.resolve_league(league).await;
        self.ensure_loaded(&resolved, include_all, false).await;
        let guard = lock_state(&self.state);
        guard
            .league_quotes
            .get(&resolved)
            .cloned()
            .unwrap_or_default()
    }

    pub async fn lookup_item(&self, league: &str, item: &ParsedItem) -> Option<EconomyQuote> {
        let resolved = self.resolve_league(league).await;
        self.ensure_loaded(&resolved, false, false).await;
        let quotes = {
            let guard = lock_state(&self.state);
            guard
                .league_quotes
                .get(&resolved)
                .cloned()
                .unwrap_or_default()
        };

        let target_name = norm_key(if !item.name.is_empty() {
            &item.name
        } else {
            &item.base_type
        });
        let target_base = norm_key(&item.base_type);
        if target_name.is_empty() && target_base.is_empty() {
            return None;
        }

        let find_match = |qlist: &[EconomyQuote]| -> Option<EconomyQuote> {
            if item.rarity.eq_ignore_ascii_case("Unique") {
                let mut exact: Vec<&EconomyQuote> = qlist
                    .iter()
                    .filter(|q| {
                        q.category.starts_with("Unique")
                            && norm_key(&q.name) == target_name
                            && (target_base.is_empty() || norm_key(&q.base_type) == target_base)
                    })
                    .collect();
                if exact.is_empty() {
                    exact = qlist
                        .iter()
                        .filter(|q| {
                            q.category.starts_with("Unique") && norm_key(&q.name) == target_name
                        })
                        .collect();
                }
                if exact.is_empty() {
                    return None;
                }
                let corr_match: Vec<&EconomyQuote> = exact
                    .iter()
                    .copied()
                    .filter(|q| q.corrupted == item.corrupted)
                    .collect();
                let mut pool = if !corr_match.is_empty() {
                    corr_match
                } else {
                    let uncorr: Vec<&EconomyQuote> =
                        exact.iter().copied().filter(|q| !q.corrupted).collect();
                    if !uncorr.is_empty() {
                        uncorr
                    } else {
                        exact
                    }
                };
                pool.sort_by(|a, b| {
                    b.listing_count
                        .unwrap_or(0)
                        .cmp(&a.listing_count.unwrap_or(0))
                        .then_with(|| b.exalted_value.total_cmp(&a.exalted_value))
                });
                return pool.first().copied().cloned();
            }

            let found = qlist.iter().find(|q| {
                !q.category.starts_with("Unique")
                    && (norm_key(&q.name) == target_name || norm_key(&q.name) == target_base)
            });
            if found.is_some() {
                return found.cloned();
            }
            if let Some(singular) = target_name.strip_suffix('s') {
                return qlist
                    .iter()
                    .find(|q| !q.category.starts_with("Unique") && norm_key(&q.name) == singular)
                    .cloned();
            }
            None
        };

        if let Some(hit) = find_match(&quotes) {
            return Some(hit);
        }

        // Retry after loading secondary categories (UncutGems, Idols, etc.).
        self.ensure_loaded(&resolved, true, false).await;
        let all_quotes = {
            let guard = lock_state(&self.state);
            guard
                .league_quotes
                .get(&resolved)
                .cloned()
                .unwrap_or_default()
        };
        find_match(&all_quotes)
    }

    /// Return all candidate unique quotes sharing `base_type` (for unidentified uniques).
    pub async fn lookup_unidentified_unique(
        &self,
        league: &str,
        base_type: &str,
    ) -> Vec<EconomyQuote> {
        let resolved = self.resolve_league(league).await;
        self.ensure_loaded(&resolved, false, false).await;
        let target = norm_key(base_type);
        let quotes = {
            let guard = lock_state(&self.state);
            guard
                .league_quotes
                .get(&resolved)
                .cloned()
                .unwrap_or_default()
        };

        let mut matches: HashMap<String, EconomyQuote> = HashMap::new();
        for q in quotes {
            if !q.category.starts_with("Unique") {
                continue;
            }
            if norm_key(&q.base_type) == target {
                let replace = match matches.get(&q.name) {
                    None => true,
                    Some(existing) => existing.corrupted && !q.corrupted,
                };
                if replace {
                    matches.insert(q.name.clone(), q);
                }
            }
        }
        let mut out: Vec<EconomyQuote> = matches.into_values().collect();
        out.sort_by(|a, b| b.exalted_value.total_cmp(&a.exalted_value));
        out
    }

    /// Search market quotes using the v1.47 4-tier matcher and optional category filter.
    pub async fn search_market(
        &self,
        league: &str,
        query: &str,
        category: Option<&str>,
        include_all: bool,
    ) -> Vec<EconomyQuote> {
        let resolved = self.resolve_league(league).await;
        let is_non_core = category.is_some_and(|cat| {
            cat != "ALL"
                && !CORE_EXCHANGE_CATEGORIES.contains(&cat)
                && !CORE_STASH_CATEGORIES.contains(&cat)
        });
        self.ensure_loaded(&resolved, include_all || is_non_core, false)
            .await;

        let quotes = {
            let guard = lock_state(&self.state);
            guard
                .league_quotes
                .get(&resolved)
                .cloned()
                .unwrap_or_default()
        };
        let q_norm = norm_key(query);
        let q_tokens = query_tokens(&q_norm);

        let mut scored: Vec<(u8, usize, f64, EconomyQuote)> = Vec::new();
        for q in quotes {
            if let Some(cat) = category {
                if cat != "ALL" && q.category != cat {
                    continue;
                }
            }
            if q_norm.is_empty() {
                scored.push((0, 0, q.exalted_value, q));
                continue;
            }
            if let Some((tier, sub_rank)) = score_quote_match(&q_norm, &q_tokens, &q) {
                scored.push((tier, sub_rank, q.exalted_value, q));
            }
        }

        scored.sort_by(|a, b| {
            a.0.cmp(&b.0)
                .then_with(|| a.1.cmp(&b.1))
                .then_with(|| b.2.total_cmp(&a.2))
        });
        scored.into_iter().map(|entry| entry.3).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn percent_encodes_league_names() {
        assert_eq!(
            percent_encode_query("Dawn of the Hunt"),
            "Dawn%20of%20the%20Hunt"
        );
        assert_eq!(percent_encode_query("Standard-HC_1.0~"), "Standard-HC_1.0~");
    }

    #[test]
    fn decodes_html_entities_in_poe2db_parser() {
        let html = r#"
        <table><tbody>
          <tr>
            <td><div class="d-flex"><a href="Economy_artificers"><img/>Artificer&#039;s Orb</a></div></td>
            <td>1.19 <a href="Economy_exalted"><img/></a> 1 <a href="Economy_artificers"><img/></a></td>
            <td><svg width="60" height="22"><path d="M 0 18 L 60 10"/></svg> <span>+15%</span></td>
            <td><div class="text-end">500,000</div></td>
          </tr>
          <tr>
            <td><div class="d-flex"><a href="Economy_whetstone"><img/>Blacksmith&apos;s Whetstone</a></div></td>
            <td>1.38 <a href="Economy_exalted"><img/></a> 1 <a href="Economy_whetstone"><img/></a></td>
            <td><svg width="60" height="22"><path d="M 0 21 L 60 1"/></svg> <span>+196%</span></td>
            <td><div class="text-end">714,367</div></td>
          </tr>
        </tbody></table>
        "#;
        let mut rates = HashMap::new();
        let (quotes, _, _) = parse_poe2db_economy_html(html, "Currency", &mut rates, 211.0, 6.7412);
        assert_eq!(quotes.len(), 2);
        assert_eq!(quotes[0].name, "Artificer's Orb");
        assert_eq!(quotes[0].exalted_value, 1.19);
        assert_eq!(quotes[0].sparkline, vec![Some(4.0), Some(12.0)]);
        assert_eq!(rates.get("artificers-orb"), Some(&1.19));
        assert_eq!(quotes[1].name, "Blacksmith's Whetstone");
        assert_eq!(quotes[1].exalted_value, 1.38);
    }

    #[test]
    fn score_quote_match_tiers() {
        let q = EconomyQuote {
            name: "Painter's Servant".into(),
            base_type: "Torn Gloves".into(),
            category: "UniqueArmours".into(),
            exalted_value: 50.0,
            ..Default::default()
        };
        assert_eq!(
            score_quote_match("painter's servant", &query_tokens("painter's servant"), &q),
            Some((0, 0))
        );
        assert_eq!(
            score_quote_match("torn gloves", &query_tokens("torn gloves"), &q),
            Some((0, 1))
        );
        assert_eq!(
            score_quote_match("painter", &query_tokens("painter"), &q),
            Some((1, 0))
        );
        assert_eq!(
            score_quote_match("gloves painter's", &query_tokens("gloves painter's"), &q),
            Some((2, 2))
        );
        let long = "painter's servant runemastered torn gloves";
        assert_eq!(
            score_quote_match(long, &query_tokens(long), &q),
            Some((3, 3))
        );
    }

    #[test]
    fn normalizes_icon_urls_across_exchange_poe2db_and_stash() {
        let mut rates = HashMap::new();
        let ex_payload = json!({
            "core": {
                "primary": "exalted",
                "rates": { "divine": 0.005 },
                "items": [
                    { "id": "exalted", "name": "Exalted Orb", "image": "/poe2/items/stackablecurrency/exalted.webp" }
                ]
            },
            "items": [
                { "id": "alch", "name": "Orb of Alchemy", "image": "https://assets.poe.ninja/poe2/items/stackablecurrency/alch.webp" }
            ],
            "lines": [
                { "id": "alch", "primaryValue": 1.2 }
            ]
        });
        let (ex_quotes, _, _) = parse_exchange_payload(&ex_payload, "Currency", &mut rates, 200.0);
        assert_eq!(
            ex_quotes
                .iter()
                .find(|q| q.name == "Orb of Alchemy")
                .unwrap()
                .icon_url,
            "https://assets.poe.ninja/poe2/items/stackablecurrency/alch.webp"
        );
        assert_eq!(
            ex_quotes
                .iter()
                .find(|q| q.name == "Exalted Orb")
                .unwrap()
                .icon_url,
            "https://assets.poe.ninja/poe2/items/stackablecurrency/exalted.webp"
        );

        let html = r#"
        <table><tbody>
          <tr>
            <td><div class="d-flex"><a href="Economy_divine"><img src="/image/Art/2DItems/Currency/Divine.webp"/>Divine Orb</a></div></td>
            <td>200 <a href="Economy_exalted"><img/></a> 1 <a href="Economy_divine"><img/></a></td>
            <td><svg width="60" height="22"><path d="M 0 18 L 60 10"/></svg> <span>+2%</span></td>
            <td><div class="text-end">1,234</div></td>
          </tr>
        </tbody></table>"#;
        let (db_quotes, _, _) =
            parse_poe2db_economy_html(html, "Currency", &mut rates, 200.0, 10.0);
        assert_eq!(
            db_quotes[0].icon_url,
            "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Divine.webp"
        );

        let stash_payload = json!({
            "lines": [
                { "name": "Starforge", "baseType": "Infernal Sword", "icon": "/gen/image/xyz/Item.png", "primaryValue": 5.0 }
            ]
        });
        let stash_quotes = parse_stash_payload(&stash_payload, "UniqueWeapon", 200.0);
        assert_eq!(
            stash_quotes[0].icon_url,
            "https://web.poecdn.com/gen/image/xyz/Item.png"
        );
    }
}

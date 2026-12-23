//! PoE 2 Ascendancy (Trial of the Sekhemas / Trial of Chaos) & Sanctum Relic backend.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/ascendancy.py` (10 presets, 4 stages, 7 relics).

use once_cell::sync::Lazy;
use poe2_core::config::AppConfig;
use poe2_core::models::{CurrencyRates, EconomyQuote, ParsedItem, TradeFilterRow, TradeListing};
use poe2_core::text::round_py;
use poe2_economy::EconomyClient;
use poe2_matcher::{StatMatcher, TrialTradeQueryOptions};
use poe2_parser::normalize_currency_alias;
use poe2_trade::Trade2Client;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

/// Assessment safety verdict.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum AssessmentVerdict {
    #[serde(rename = "SAFE")]
    Safe,
    #[serde(rename = "CAUTION")]
    Caution,
    #[serde(rename = "DANGER")]
    Danger,
}

/// Predefined Ascendancy search preset (10 total).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AscendancyPreset {
    pub key: &'static str,
    pub kind: &'static str,
    pub asc_points: i32,
    pub min_area_level: Option<i32>,
    pub max_area_level: Option<i32>,
    pub min_trials: Option<i32>,
    pub max_trials: Option<i32>,
    pub name_query: &'static str,
    pub label_key: &'static str,
    pub desc_key: &'static str,
    pub default_relic_stats: &'static [&'static str],
}

pub const ASCENDANCY_PRESETS: &[AscendancyPreset] = &[
    AscendancyPreset {
        key: "barya_asc2",
        kind: "barya",
        asc_points: 4,
        min_area_level: Some(45),
        max_area_level: Some(59),
        min_trials: Some(2),
        max_trials: Some(2),
        name_query: "Djinn Barya",
        label_key: "asc.preset.barya_asc2",
        desc_key: "asc.preset.barya_asc2_desc",
        default_relic_stats: &[],
    },
    AscendancyPreset {
        key: "barya_asc3",
        kind: "barya",
        asc_points: 6,
        min_area_level: Some(60),
        max_area_level: Some(74),
        min_trials: Some(3),
        max_trials: Some(3),
        name_query: "Djinn Barya",
        label_key: "asc.preset.barya_asc3",
        desc_key: "asc.preset.barya_asc3_desc",
        default_relic_stats: &[],
    },
    AscendancyPreset {
        key: "barya_asc4",
        kind: "barya",
        asc_points: 8,
        min_area_level: Some(75),
        max_area_level: None,
        min_trials: Some(4),
        max_trials: Some(4),
        name_query: "Djinn Barya",
        label_key: "asc.preset.barya_asc4",
        desc_key: "asc.preset.barya_asc4_desc",
        default_relic_stats: &[],
    },
    AscendancyPreset {
        key: "ult_asc2",
        kind: "ultimatum",
        asc_points: 4,
        min_area_level: Some(38),
        max_area_level: Some(59),
        min_trials: Some(4),
        max_trials: Some(4),
        name_query: "Inscribed Ultimatum",
        label_key: "asc.preset.ult_asc2",
        desc_key: "asc.preset.ult_asc2_desc",
        default_relic_stats: &[],
    },
    AscendancyPreset {
        key: "ult_asc3",
        kind: "ultimatum",
        asc_points: 6,
        min_area_level: Some(60),
        max_area_level: Some(74),
        min_trials: Some(7),
        max_trials: Some(7),
        name_query: "Inscribed Ultimatum",
        label_key: "asc.preset.ult_asc3",
        desc_key: "asc.preset.ult_asc3_desc",
        default_relic_stats: &[],
    },
    AscendancyPreset {
        key: "ult_asc4",
        kind: "ultimatum",
        asc_points: 8,
        min_area_level: Some(75),
        max_area_level: None,
        min_trials: Some(10),
        max_trials: Some(10),
        name_query: "Inscribed Ultimatum",
        label_key: "asc.preset.ult_asc4",
        desc_key: "asc.preset.ult_asc4_desc",
        default_relic_stats: &[],
    },
    AscendancyPreset {
        key: "ult_profit",
        kind: "ultimatum",
        asc_points: 0,
        min_area_level: Some(75),
        max_area_level: None,
        min_trials: Some(10),
        max_trials: Some(10),
        name_query: "Inscribed Ultimatum",
        label_key: "asc.preset.ult_profit",
        desc_key: "asc.preset.ult_profit_desc",
        default_relic_stats: &[],
    },
    AscendancyPreset {
        key: "relic_honour_res",
        kind: "relic",
        asc_points: 0,
        min_area_level: None,
        max_area_level: None,
        min_trials: None,
        max_trials: None,
        name_query: "",
        label_key: "asc.preset.relic_honour_res",
        desc_key: "asc.preset.relic_honour_res_desc",
        default_relic_stats: &["Honour Resistance", "Maximum Honour"],
    },
    AscendancyPreset {
        key: "relic_max_honour",
        kind: "relic",
        asc_points: 0,
        min_area_level: None,
        max_area_level: None,
        min_trials: None,
        max_trials: None,
        name_query: "",
        label_key: "asc.preset.relic_max_honour",
        desc_key: "asc.preset.relic_max_honour_desc",
        default_relic_stats: &["Maximum Honour", "Bosses take increased Damage"],
    },
    AscendancyPreset {
        key: "relic_farmer",
        kind: "relic",
        asc_points: 0,
        min_area_level: None,
        max_area_level: None,
        min_trials: None,
        max_trials: None,
        name_query: "",
        label_key: "asc.preset.relic_farmer",
        desc_key: "asc.preset.relic_farmer_desc",
        default_relic_stats: &["Quantity of Relics", "Merchant has additional Choice"],
    },
];

/// Ascendancy progression stage reference entry (4 total).
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct AscendancyStage {
    pub stage: i32,
    pub points_label: &'static str,
    pub points_min: i32,
    pub points_max: i32,
    pub sekhema_area_level: Option<i32>,
    pub sekhema_trials: Option<i32>,
    pub sekhema_key: &'static str,
    pub sekhema_boss: &'static str,
    pub chaos_area_level: Option<i32>,
    pub chaos_trials: Option<i32>,
    pub chaos_key: &'static str,
    pub chaos_boss: &'static str,
    pub tip_key: &'static str,
}

pub const ASCENDANCY_STAGES: &[AscendancyStage] = &[
    AscendancyStage {
        stage: 1,
        points_label: "1–2",
        points_min: 1,
        points_max: 2,
        sekhema_area_level: Some(22),
        sekhema_trials: Some(1),
        sekhema_key: "Balbala's Barya",
        sekhema_boss: "Rattlecage",
        chaos_area_level: None,
        chaos_trials: None,
        chaos_key: "—",
        chaos_boss: "—",
        tip_key: "asc.stage.1_tip",
    },
    AscendancyStage {
        stage: 2,
        points_label: "3–4",
        points_min: 3,
        points_max: 4,
        sekhema_area_level: Some(45),
        sekhema_trials: Some(2),
        sekhema_key: "Djinn Barya (Lv 45+)",
        sekhema_boss: "Terracotta Sentinels",
        chaos_area_level: Some(38),
        chaos_trials: Some(4),
        chaos_key: "Chimeral Inscribed Ultimatum",
        chaos_boss: "Uxmal / Bahlak / Chetza",
        tip_key: "asc.stage.2_tip",
    },
    AscendancyStage {
        stage: 3,
        points_label: "5–6",
        points_min: 5,
        points_max: 6,
        sekhema_area_level: Some(60),
        sekhema_trials: Some(3),
        sekhema_key: "Djinn Barya (Lv 60+)",
        sekhema_boss: "Ashar, the Sand Mother",
        chaos_area_level: Some(60),
        chaos_trials: Some(7),
        chaos_key: "Inscribed Ultimatum (7T, Lv 60+)",
        chaos_boss: "Uxmal / Bahlak / Chetza",
        tip_key: "asc.stage.3_tip",
    },
    AscendancyStage {
        stage: 4,
        points_label: "7–8",
        points_min: 7,
        points_max: 8,
        sekhema_area_level: Some(75),
        sekhema_trials: Some(4),
        sekhema_key: "Djinn Barya (Lv 75+)",
        sekhema_boss: "Zarokh, the Temporal",
        chaos_area_level: Some(75),
        chaos_trials: Some(10),
        chaos_key: "Inscribed Ultimatum (10T, Lv 75+) + 3 Fates",
        chaos_boss: "The Trialmaster",
        tip_key: "asc.stage.4_tip",
    },
];

/// Sanctum Relic target stat entry (7 total).
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct RelicTarget {
    pub key: &'static str,
    pub name_key: &'static str,
    pub stat_hint: &'static str,
    pub target_value: &'static str,
    pub cap: Option<i32>,
    pub priority: i32,
    pub tip_key: &'static str,
}

pub const RELIC_TARGETS: &[RelicTarget] = &[
    RelicTarget {
        key: "honour_res",
        name_key: "dash.asc.relic.honour_res",
        stat_hint: "Honour Resistance",
        target_value: "75%",
        cap: Some(75),
        priority: 1,
        tip_key: "dash.asc.relic.honour_res_note",
    },
    RelicTarget {
        key: "max_honour",
        name_key: "dash.asc.relic.max_honour",
        stat_hint: "Maximum Honour",
        target_value: "+40%–80%",
        cap: None,
        priority: 2,
        tip_key: "dash.asc.relic.max_honour_note",
    },
    RelicTarget {
        key: "boss_damage",
        name_key: "dash.asc.relic.boss_dmg",
        stat_hint: "Bosses take increased Damage",
        target_value: "+20%–40%",
        cap: None,
        priority: 3,
        tip_key: "dash.asc.relic.boss_dmg_note",
    },
    RelicTarget {
        key: "movement_speed",
        name_key: "dash.asc.relic.move_spd",
        stat_hint: "Movement Speed",
        target_value: "+10%–20%",
        cap: None,
        priority: 4,
        tip_key: "dash.asc.relic.move_spd_note",
    },
    RelicTarget {
        key: "merchant_choices",
        name_key: "dash.asc.relic.merchant",
        stat_hint: "Merchant has additional Choice",
        target_value: "+1–2",
        cap: None,
        priority: 5,
        tip_key: "dash.asc.relic.merchant_note",
    },
    RelicTarget {
        key: "sacred_water",
        name_key: "dash.asc.relic.water",
        stat_hint: "Sacred Water",
        target_value: "+15%–35%",
        cap: None,
        priority: 6,
        tip_key: "dash.asc.relic.water_note",
    },
    RelicTarget {
        key: "relic_quantity",
        name_key: "dash.asc.relic.relic_qty",
        stat_hint: "Quantity of Relics",
        target_value: "+15%–30%",
        cap: None,
        priority: 7,
        tip_key: "dash.asc.relic.relic_qty_note",
    },
];

/// Eligibility/risk/profit evaluation for a Djinn Barya, Inscribed Ultimatum, or Sanctum Relic.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct TrialAssessment {
    pub kind: String,
    pub asc_points_eligible: i32,
    pub area_level: Option<i32>,
    pub num_trials: Option<i32>,
    pub reward_text: String,
    pub sacrifice_text: String,
    pub verdict: AssessmentVerdict,
    pub danger_tags: Vec<String>,
    pub tips: Vec<String>,
    pub estimated_profit_ex: Option<f64>,
}

/// Options for Ascendancy Trade2 searches.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AscendancySearchOptions {
    #[serde(default = "default_barya")]
    pub kind: String,
    #[serde(default)]
    pub min_area_level: Option<i32>,
    #[serde(default)]
    pub max_area_level: Option<i32>,
    #[serde(default)]
    pub min_trials: Option<i32>,
    #[serde(default)]
    pub max_trials: Option<i32>,
    #[serde(default)]
    pub min_budget: f64,
    #[serde(default)]
    pub max_budget: f64,
    #[serde(default = "default_ex_eq")]
    pub budget_currency: String,
    #[serde(default = "default_true")]
    pub instant_only: bool,
    #[serde(default = "default_price_asc")]
    pub sort_mode: String,
    #[serde(default)]
    pub name_query: String,
    #[serde(default)]
    pub reward_query: String,
    #[serde(default)]
    pub relic_filters: Vec<TradeFilterRow>,
}

fn default_barya() -> String {
    "barya".to_string()
}
fn default_ex_eq() -> String {
    "exalted_eq".to_string()
}
fn default_true() -> bool {
    true
}
fn default_price_asc() -> String {
    "price_asc".to_string()
}

impl Default for AscendancySearchOptions {
    fn default() -> Self {
        Self {
            kind: default_barya(),
            min_area_level: None,
            max_area_level: None,
            min_trials: None,
            max_trials: None,
            min_budget: 0.0,
            max_budget: 0.0,
            budget_currency: default_ex_eq(),
            instant_only: true,
            sort_mode: default_price_asc(),
            name_query: String::new(),
            reward_query: String::new(),
            relic_filters: Vec::new(),
        }
    }
}

/// Output of `AscendancyFinder::search`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AscendancySearchResult {
    pub options: AscendancySearchOptions,
    pub league: String,
    pub query_id: String,
    pub total: usize,
    pub trade_url: String,
    pub listings: Vec<TradeListing>,
    pub assessments: HashMap<String, TrialAssessment>,
    pub error: Option<String>,
    pub warning: Option<String>,
}

const DANGER_PATTERNS: &[(&str, &str)] = &[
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
];

static HIGH_DANGER_TAGS: Lazy<HashSet<&'static str>> = Lazy::new(|| {
    [
        "no_honour_restore",
        "no_regen",
        "no_flask",
        "minus_max_res",
        "petrify",
        "doom",
        "no_boons",
    ]
    .into_iter()
    .collect()
});

static QTY_ITEM_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)^\s*(?:(\d+(?:\.\d+)?)\s*(?:x\s*)?)?([A-Za-z][A-Za-z'\- ]+?)\s*$")
        .expect("valid QTY_ITEM_RE")
});

fn detect_trial_kind(item: &ParsedItem) -> &'static str {
    let cls_low = item.item_class.trim().to_lowercase();
    let bt_low = item.base_type.trim().to_lowercase();
    let name_low = item.name.trim().to_lowercase();
    let combined = format!("{cls_low} {bt_low} {name_low}");
    if combined.contains("inscribed ultimatum") {
        "ultimatum"
    } else if cls_low.contains("trial coin")
        || combined.contains("djinn barya")
        || bt_low.contains("barya")
    {
        "barya"
    } else if cls_low.contains("relic") || bt_low.ends_with(" relic") || bt_low == "relic" {
        "relic"
    } else {
        "unknown"
    }
}

fn eligible_asc_points(kind: &str, area_level: Option<i32>, num_trials: Option<i32>) -> i32 {
    let lvl = area_level.unwrap_or(0);
    match kind {
        "barya" => {
            if lvl >= 75 && num_trials.is_none_or(|t| t >= 4) {
                8
            } else if lvl >= 60 && num_trials.is_none_or(|t| t >= 3) {
                6
            } else if lvl >= 45 && num_trials.is_none_or(|t| t >= 2) {
                4
            } else if lvl >= 22 && num_trials.is_none_or(|t| t >= 1) {
                2
            } else {
                0
            }
        }
        "ultimatum" => {
            if lvl >= 75 && num_trials.is_none_or(|t| t >= 10) {
                8
            } else if lvl >= 60 && num_trials.is_none_or(|t| t >= 7) {
                6
            } else if lvl >= 38 && num_trials.is_none_or(|t| t >= 4) {
                4
            } else {
                0
            }
        }
        _ => 0,
    }
}

fn value_text_in_exalted(
    text: &str,
    rates: Option<&CurrencyRates>,
    quotes: &[EconomyQuote],
) -> Option<f64> {
    let cleaned = text.trim();
    if cleaned.is_empty() {
        return None;
    }
    let caps = QTY_ITEM_RE.captures(cleaned)?;
    let qty = match caps.get(1) {
        Some(m) => m.as_str().parse::<f64>().ok()?,
        None => 1.0,
    };
    if qty <= 0.0 || !qty.is_finite() {
        return None;
    }
    let name = caps[2].trim();
    let alias = normalize_currency_alias(name);
    if alias == "exalted" {
        return Some(round_py(qty, 2));
    }

    if let Some(r) = rates {
        let name_low = name.to_lowercase();
        let mult = r
            .currency_to_exalted
            .get(&alias)
            .or_else(|| r.currency_to_exalted.get(&name_low))
            .copied()
            .filter(|&v| v > 0.0);
        if let Some(m) = mult {
            return Some(round_py(qty * m, 2));
        }
        if alias == "divine" && r.exalted_per_divine > 0.0 {
            return Some(round_py(qty * r.exalted_per_divine, 2));
        }
        if alias == "chaos" && r.exalted_per_chaos > 0.0 {
            return Some(round_py(qty * r.exalted_per_chaos, 2));
        }
    }

    let name_low = name.to_lowercase();
    let singular_low = if name_low.ends_with('s') && name_low.len() > 3 {
        &name_low[..name_low.len() - 1]
    } else {
        &name_low
    };
    for q in quotes {
        let qn = q.name.trim().to_lowercase();
        let qb = q.base_type.trim().to_lowercase();
        if q.exalted_value > 0.0
            && (qn == name_low || qn == singular_low || qb == name_low || qb == singular_low)
        {
            return Some(round_py(qty * q.exalted_value, 2));
        }
    }
    None
}

fn extract_reward_sacrifice_fallback(item: &ParsedItem) -> (String, String) {
    let mut reward = item.ultimatum_reward.trim().to_string();
    let mut sacrifice = item.ultimatum_sacrifice.trim().to_string();
    if reward.is_empty() || sacrifice.is_empty() {
        for mod_entry in &item.mods {
            let txt = if !mod_entry.clean_text.trim().is_empty() {
                mod_entry.clean_text.trim()
            } else {
                mod_entry.raw_text.trim()
            };
            let low = txt.to_lowercase();
            if reward.is_empty()
                && (low.starts_with("reward:")
                    || low.starts_with("rewards:")
                    || low.starts_with("ödül:")
                    || low.starts_with("ödüller:"))
            {
                if let Some((_, rhs)) = txt.split_once(':') {
                    reward = rhs.trim().to_string();
                }
            } else if sacrifice.is_empty()
                && (low.starts_with("requires sacrifice:")
                    || low.starts_with("sacrifice:")
                    || low.starts_with("gereken fedakârlık:")
                    || low.starts_with("fedakârlık:"))
            {
                if let Some((_, rhs)) = txt.split_once(':') {
                    sacrifice = rhs.trim().to_string();
                }
            }
        }
    }
    (reward, sacrifice)
}

/// Evaluate a Djinn Barya, Inscribed Ultimatum, or Sanctum Relic offline using optional rates/quotes.
pub fn assess_trial_item(
    item: &ParsedItem,
    rates: Option<&CurrencyRates>,
    quotes: &[EconomyQuote],
) -> TrialAssessment {
    let kind = detect_trial_kind(item);
    let area_level = item.area_level.or(item.item_level);
    let num_trials = item.num_trials;
    let (reward_text, sacrifice_text) = extract_reward_sacrifice_fallback(item);

    let asc_points = eligible_asc_points(kind, area_level, num_trials);
    let mut danger_tags: Vec<String> = Vec::new();
    let mut tips: Vec<String> = Vec::new();

    if item.corrupted {
        danger_tags.push("corrupted".to_string());
    }

    let joined_mods = item
        .mods
        .iter()
        .filter(|m| !m.clean_text.is_empty())
        .map(|m| m.clean_text.to_lowercase())
        .collect::<Vec<_>>()
        .join("\n");

    for &(needle, tag) in DANGER_PATTERNS {
        if joined_mods.contains(needle) && !danger_tags.iter().any(|t| t == tag) {
            danger_tags.push(tag.to_string());
        }
    }

    let mut estimated_profit_ex = None;
    match kind {
        "ultimatum" => {
            let rew_ex = value_text_in_exalted(&reward_text, rates, quotes);
            let sac_ex = value_text_in_exalted(&sacrifice_text, rates, quotes);
            if let (Some(r), Some(s)) = (rew_ex, sac_ex) {
                let profit = round_py(r - s, 1);
                estimated_profit_ex = Some(profit);
                if profit < 0.0 {
                    danger_tags.push("negative_ev".to_string());
                }
            } else if let Some(r) = rew_ex {
                if sacrifice_text.is_empty() {
                    estimated_profit_ex = Some(round_py(r, 1));
                }
            }

            if asc_points == 8 {
                tips.push(
                    "10T Lv75+: Trialmaster için 3 Fate (Cowardly/Deadly/Victorious) gerekir."
                        .to_string(),
                );
            } else if asc_points == 6 {
                tips.push("7T Lv60+: 3. Ascendancy (5–6 puan) için uygundur.".to_string());
            } else if asc_points == 4 {
                tips.push("4T Lv38+: 2. Ascendancy (3–4 puan) için uygundur.".to_string());
            }
            if item.corrupted && !sacrifice_text.is_empty() {
                tips.push(
                    "Corrupted Ultimatum: başarısızlıkta kurban (sacrifice) kaybedilir!"
                        .to_string(),
                );
            }
            if !item.corrupted && num_trials.unwrap_or(0) >= 10 && area_level.unwrap_or(0) >= 75 {
                tips.push(
                    "Her 10 odadan sonra devam ederek ek Fate düşürülebilir (Patch 0.5.5+)."
                        .to_string(),
                );
            }
        }
        "barya" => {
            if asc_points == 8 {
                tips.push("4 Kat Lv75+: Zarokh boss — Honour Resistance %75 önerilir.".to_string());
            } else if asc_points == 6 {
                tips.push("3 Kat Lv60+: 3. Ascendancy (5–6 puan) için uygundur.".to_string());
            } else if asc_points == 4 {
                tips.push("2 Kat Lv45+: 2. Ascendancy (3–4 puan) için uygundur.".to_string());
            } else if asc_points == 2 {
                tips.push("1 Kat Lv22+: 1. Ascendancy (1–2 puan) için uygundur.".to_string());
            }
        }
        "relic" => {
            if joined_mods.contains("honour resistance") {
                tips.push("Honour Resistance %75 cap hedefine katkı sağlar.".to_string());
            }
            if joined_mods.contains("maximum honour") {
                tips.push("Maximum Honour havuzunu büyütür.".to_string());
            }
            if joined_mods.contains("merchant") {
                tips.push("Merchant seçimleri daha fazla Boon sağlar.".to_string());
            }
            if joined_mods.contains("quantity of relics") {
                tips.push("Farm verimi için idealdir (Relic Quantity).".to_string());
            }
        }
        _ => {}
    }

    let has_high = danger_tags
        .iter()
        .any(|t| HIGH_DANGER_TAGS.contains(t.as_str()))
        || danger_tags.iter().any(|t| t == "negative_ev");
    let non_corr_count = danger_tags
        .iter()
        .filter(|t| t.as_str() != "corrupted")
        .count();
    let verdict = if has_high
        || (kind == "ultimatum"
            && item.corrupted
            && !sacrifice_text.is_empty()
            && non_corr_count >= 1)
    {
        AssessmentVerdict::Danger
    } else if !danger_tags.is_empty()
        || (kind == "barya" && asc_points == 8)
        || (kind == "ultimatum" && asc_points == 8)
    {
        AssessmentVerdict::Caution
    } else {
        AssessmentVerdict::Safe
    };

    TrialAssessment {
        kind: kind.to_string(),
        asc_points_eligible: asc_points,
        area_level,
        num_trials,
        reward_text,
        sacrifice_text,
        verdict,
        danger_tags,
        tips,
        estimated_profit_ex,
    }
}

/// Build a verified Trade2 query JSON payload for `AscendancySearchOptions`.
pub fn build_ascendancy_trade_query(
    matcher: &StatMatcher,
    options: &AscendancySearchOptions,
) -> Value {
    let trial_opts = TrialTradeQueryOptions {
        min_area_level: options.min_area_level,
        max_area_level: options.max_area_level,
        min_budget: options.min_budget,
        max_budget: options.max_budget,
        budget_currency: options.budget_currency.clone(),
        instant_only: options.instant_only,
        sort_mode: options.sort_mode.clone(),
        name_query: options.name_query.clone(),
        relic_filters: options.relic_filters.clone(),
    };
    matcher.build_trial_trade_query(&options.kind, &trial_opts)
}

fn listing_matches_reward_query(
    listing: &TradeListing,
    assessment: &TrialAssessment,
    reward_query: &str,
) -> bool {
    let rq = reward_query.trim().to_lowercase();
    if rq.is_empty() {
        return true;
    }
    if assessment.reward_text.to_lowercase().contains(&rq)
        || assessment.sacrifice_text.to_lowercase().contains(&rq)
        || listing.item_name.to_lowercase().contains(&rq)
        || listing.note.to_lowercase().contains(&rq)
    {
        return true;
    }
    if let Some(p) = &listing.parsed_item {
        if p.name.to_lowercase().contains(&rq) || p.base_type.to_lowercase().contains(&rq) {
            return true;
        }
        if p.mods
            .iter()
            .any(|m| m.clean_text.to_lowercase().contains(&rq))
        {
            return true;
        }
    }
    false
}

/// Trade2 search and assessment coordinator for Djinn Barya, Ultimatum, and Sanctum Relics.
pub struct AscendancyFinder<'a> {
    pub config: &'a AppConfig,
    pub trade: &'a Trade2Client,
    pub economy: Option<&'a EconomyClient>,
    pub matcher: &'a StatMatcher,
}

impl<'a> AscendancyFinder<'a> {
    pub fn new(
        config: &'a AppConfig,
        trade: &'a Trade2Client,
        economy: Option<&'a EconomyClient>,
        matcher: &'a StatMatcher,
    ) -> Self {
        Self {
            config,
            trade,
            economy,
            matcher,
        }
    }

    pub async fn search(
        &self,
        options: AscendancySearchOptions,
        league: &str,
        rates: &CurrencyRates,
    ) -> AscendancySearchResult {
        self.trade.set_poesessid(&self.config.poesessid);

        let payload = build_ascendancy_trade_query(self.matcher, &options);
        let res = self
            .trade
            .search_and_fetch(
                league,
                &payload,
                rates,
                20,
                &self.config.account_name,
                options.sort_mode == "price_asc",
            )
            .await;

        if let Some(err) = res.error {
            return AscendancySearchResult {
                options,
                league: league.to_string(),
                query_id: res.query_id,
                total: res.total,
                trade_url: res.trade_url,
                listings: Vec::new(),
                assessments: HashMap::new(),
                error: Some(err),
                warning: res.warning,
            };
        }

        let quotes = if let Some(econ) = self.economy {
            econ.get_all_quotes(league, true).await
        } else {
            Vec::new()
        };

        let fetched_count = res.listings.len();
        let mut kept: Vec<(TradeListing, TrialAssessment)> = Vec::new();
        let mut unknown_trials_skipped = 0usize;

        for lst in res.listings {
            let fallback_cls = match options.kind.as_str() {
                "barya" => "Trial Coins",
                "ultimatum" => "Inscribed Ultimatum",
                "relic" => "Relics",
                _ => "",
            };
            let fallback_item;
            let p_item = match &lst.parsed_item {
                Some(p) => p,
                None => {
                    fallback_item = ParsedItem {
                        item_class: fallback_cls.to_string(),
                        base_type: lst.item_name.clone(),
                        name: lst.item_name.clone(),
                        item_level: lst.item_level,
                        corrupted: lst.corrupted,
                        note: lst.note.clone(),
                        ..Default::default()
                    };
                    &fallback_item
                }
            };

            let assessment = assess_trial_item(p_item, Some(rates), &quotes);

            let eff_area = assessment.area_level.or(lst.item_level);
            if let (Some(min_a), Some(area)) = (options.min_area_level, eff_area) {
                if area < min_a {
                    continue;
                }
            }
            if let (Some(max_a), Some(area)) = (options.max_area_level, eff_area) {
                if area > max_a {
                    continue;
                }
            }

            if options.min_trials.is_some() || options.max_trials.is_some() {
                if let Some(nt) = assessment.num_trials {
                    if let Some(min_t) = options.min_trials {
                        if nt < min_t {
                            continue;
                        }
                    }
                    if let Some(max_t) = options.max_trials {
                        if nt > max_t {
                            continue;
                        }
                    }
                } else {
                    unknown_trials_skipped += 1;
                }
            }

            if !options.reward_query.trim().is_empty()
                && !listing_matches_reward_query(&lst, &assessment, &options.reward_query)
            {
                continue;
            }

            kept.push((lst, assessment));
        }

        match options.sort_mode.as_str() {
            "price_asc" => kept.sort_by(|a, b| a.0.exalted_value.total_cmp(&b.0.exalted_value)),
            "price_desc" => kept.sort_by(|a, b| b.0.exalted_value.total_cmp(&a.0.exalted_value)),
            "ilvl_desc" => kept.sort_by(|a, b| {
                let la = a.1.area_level.or(a.0.item_level).unwrap_or(0);
                let lb = b.1.area_level.or(b.0.item_level).unwrap_or(0);
                lb.cmp(&la)
                    .then_with(|| a.0.exalted_value.total_cmp(&b.0.exalted_value))
            }),
            "profit_desc" => kept.sort_by(|a, b| {
                let pa = a.1.estimated_profit_ex.unwrap_or(-1e9);
                let pb = b.1.estimated_profit_ex.unwrap_or(-1e9);
                pb.total_cmp(&pa)
                    .then_with(|| a.0.exalted_value.total_cmp(&b.0.exalted_value))
            }),
            "newest" => kept.sort_by(|a, b| b.0.indexed.cmp(&a.0.indexed)),
            _ => {}
        }

        let mut listings = Vec::with_capacity(kept.len());
        let mut assessments = HashMap::with_capacity(kept.len());
        for (idx, (lst, assess)) in kept.into_iter().enumerate() {
            let key = if !lst.listing_id.is_empty() {
                lst.listing_id.clone()
            } else {
                format!("row_{idx}")
            };
            assessments.insert(key, assess);
            listings.push(lst);
        }

        let mut warnings = Vec::new();
        if let Some(w) = res.warning {
            warnings.push(w);
        }
        if fetched_count > 0 && listings.len() != fetched_count {
            warnings.push(format!("Matched {}/{}", listings.len(), fetched_count));
        }
        if unknown_trials_skipped > 0
            && (options.min_trials.is_some() || options.max_trials.is_some())
        {
            warnings.push(format!("trials_unparsed:{unknown_trials_skipped}"));
        }

        AscendancySearchResult {
            options,
            league: league.to_string(),
            query_id: res.query_id,
            total: res.total,
            trade_url: res.trade_url,
            listings,
            assessments,
            error: None,
            warning: if warnings.is_empty() {
                None
            } else {
                Some(warnings.join(" · "))
            },
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exposes_exact_preset_stage_and_relic_counts() {
        assert_eq!(ASCENDANCY_PRESETS.len(), 10);
        assert_eq!(ASCENDANCY_STAGES.len(), 4);
        assert_eq!(RELIC_TARGETS.len(), 7);
    }

    #[test]
    fn calculates_ultimatum_profit_and_negative_ev_danger() {
        let rates = CurrencyRates {
            league: "Standard".to_string(),
            exalted_per_divine: 300.0,
            exalted_per_chaos: 10.0,
            ..Default::default()
        };
        let mut ult = ParsedItem {
            item_class: "Inscribed Ultimatum".to_string(),
            base_type: "Inscribed Ultimatum".to_string(),
            area_level: Some(75),
            num_trials: Some(10),
            ultimatum_reward: "2x Divine Orb".to_string(),
            ultimatum_sacrifice: "1x Divine Orb".to_string(),
            ..Default::default()
        };
        let a = assess_trial_item(&ult, Some(&rates), &[]);
        assert_eq!(a.kind, "ultimatum");
        assert_eq!(a.asc_points_eligible, 8);
        assert_eq!(a.estimated_profit_ex, Some(300.0));
        assert_eq!(a.verdict, AssessmentVerdict::Caution);

        ult.ultimatum_reward = "10x Chaos Orb".to_string();
        let bad = assess_trial_item(&ult, Some(&rates), &[]);
        assert_eq!(bad.estimated_profit_ex, Some(-200.0));
        assert!(bad.danger_tags.contains(&"negative_ev".to_string()));
        assert_eq!(bad.verdict, AssessmentVerdict::Danger);
    }
}

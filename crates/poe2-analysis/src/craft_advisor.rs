//! Path of Exile 2 (1.0) item craft analysis, Waystone 4-mod Nexus grading,
//! Forgemark `iLv <= 35` warnings, and honest `Est./?` EV planner.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/craft_advisor.py`.
//! Reuses `CraftItemAnalysis`, `CraftRecommendation`, and `CraftPlanResult` from `poe2_core::models`.

use once_cell::sync::Lazy;
use poe2_core::data_loader::load_data_json_string;
use poe2_core::i18n::{t, t_args};
pub use poe2_core::models::{
    CraftItemAnalysis, CraftPlanResult as CoreCraftPlanResult, CraftRecommendation,
};
use poe2_core::models::{CurrencyRates, EconomyQuote, ItemMod, ModOrigin, ParsedItem};
use poe2_core::text::round_py;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, HashSet};
use std::path::Path;

static BUNDLED_CRAFT_POOLS: Lazy<Value> = Lazy::new(|| {
    load_data_json_string("craft_pools.json", None)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or(Value::Null)
});

/// Load versioned `craft_pools.json` preferring `hot_data_dir` when provided.
pub fn load_craft_pools(hot_data_dir: Option<&Path>) -> Value {
    if hot_data_dir.is_none() {
        return BUNDLED_CRAFT_POOLS.clone();
    }
    load_data_json_string("craft_pools.json", hot_data_dir)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_else(|| BUNDLED_CRAFT_POOLS.clone())
}

/// Honest EV comparison entry for an exalt/omen/reroll crafting action.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CraftEVOption {
    pub option_id: String,
    pub label: String,
    pub currencies: Vec<String>,
    pub total_cost_ex: Option<f64>,
    pub est_hit_chance_pct: Option<f64>,
    pub estimated: bool,
    pub odds_marker: String,
    pub expected_cost_per_hit_ex: Option<f64>,
    pub risk: String,
    pub note: String,
}

/// Juice-vs-Safety craft grade for Waystones and Precursor Tablets.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct WaystoneGradeResult {
    pub kind: String,
    pub tier: Option<i32>,
    pub bucket: String,
    pub mod_count: usize,
    pub nexus_ready: bool,
    pub juice_score: i32,
    pub danger_count: usize,
    pub action: String,
    pub reason: String,
}

/// Enriched craft plan pairing `poe2_core::models::CraftPlanResult` with EV options and Waystone grade.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CraftPlanResult {
    #[serde(flatten)]
    pub plan: CoreCraftPlanResult,
    #[serde(default)]
    pub ev_options: Vec<CraftEVOption>,
    #[serde(default)]
    pub waystone_grade: Option<WaystoneGradeResult>,
}

const DANGER_WAYSTONE_PATTERNS: &[&str] = &[
    "cannot regenerate",
    "no regen",
    "minus maximum",
    "-max",
    "elemental weakness",
    "temporal chains",
    "penetrate",
    "penetration",
    "critical hit chance",
    "critical damage",
    "less recovery",
    "reduced recovery",
    "reflect",
];

const MARTIAL_WEAPON_CLASSES: &[&str] = &[
    "Two Hand Swords",
    "One Hand Swords",
    "Two Hand Axes",
    "One Hand Axes",
    "Two Hand Maces",
    "One Hand Maces",
    "Bows",
    "Crossbows",
    "Quarterstaves",
    "Spears",
    "Claws",
    "Daggers",
    "Flails",
    "Talismans",
];

const CASTER_WEAPON_CLASSES: &[&str] = &["Wands", "Staves", "Sceptres"];
const ARMOUR_CLASSES: &[&str] = &["Body Armours", "Helmets", "Gloves", "Boots"];
const SHIELD_CLASSES: &[&str] = &[
    "Shields",
    "Tower Shields",
    "Crest Shields",
    "Targes",
    "Bucklers",
    "Foci",
];
const JEWELLERY_CLASSES: &[&str] = &["Rings", "Amulets", "Belts"];
const FLASK_CHARM_CLASSES: &[&str] = &["Life Flasks", "Mana Flasks", "Charms"];

const TWO_SOCKET_CLASSES: &[&str] = &[
    "Two Hand Swords",
    "Two Hand Axes",
    "Two Hand Maces",
    "Bows",
    "Crossbows",
    "Quarterstaves",
    "Staves",
    "Talismans",
    "Body Armours",
];

const ONE_SOCKET_CLASSES: &[&str] = &[
    "One Hand Swords",
    "One Hand Axes",
    "One Hand Maces",
    "Spears",
    "Claws",
    "Daggers",
    "Flails",
    "Wands",
    "Sceptres",
    "Helmets",
    "Gloves",
    "Boots",
    "Shields",
    "Tower Shields",
    "Crest Shields",
    "Targes",
    "Bucklers",
    "Foci",
];

static PHYS_PCT_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)^\+?(\d+(?:\.\d+)?)%\s+increased\s+physical\s+damage$")
        .expect("valid PHYS_PCT_RE")
});
static ACC_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)^\+?\d+(?:\.\d+)?\s+to\s+accuracy\s+rating$").expect("valid ACC_RE")
});
static DEF_PCT_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)^\+?(\d+(?:\.\d+)?)%\s+increased\s+",
        r"(?:armour|evasion|energy\s+shield|armour\s+and\s+evasion|armour\s+and\s+energy\s+shield|evasion\s+and\s+energy\s+shield)"
    ))
    .expect("valid DEF_PCT_RE")
});
static STUN_RECOV_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)stun\s+and\s+ailment\s+threshold|block\s+and\s+stun\s+recovery")
        .expect("valid STUN_RECOV_RE")
});
static TIER_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?i)tier\s*(\d+)").expect("valid TIER_RE"));

fn norm_key(text: &str) -> String {
    text.trim()
        .to_lowercase()
        .replace('’', "'")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

fn is_affix_origin(origin: ModOrigin) -> bool {
    matches!(
        origin,
        ModOrigin::Explicit | ModOrigin::Fractured | ModOrigin::Desecrated | ModOrigin::Crafted
    )
}

pub fn craft_risk_label(risk: &str) -> String {
    let key = format!("craft.risk.{risk}");
    let res = t(&key);
    if res == key {
        risk.to_string()
    } else {
        res
    }
}

pub fn craft_budget_label(tier: &str) -> String {
    let key = format!("craft.budget.{tier}");
    let res = t(&key);
    if res == key {
        tier.to_string()
    } else {
        res
    }
}

/// Format an estimated price with honest `Est.` / `?` markers matching v1.47.0 UI rules.
pub fn format_est_price(cost_ex: Option<f64>, estimated: bool, odds_marker: &str) -> String {
    match cost_ex {
        Some(v) if v.is_finite() => {
            let num = poe2_core::models::format_exalted(v);
            if estimated {
                let marker = if odds_marker.trim().is_empty() {
                    "Est."
                } else {
                    odds_marker.trim()
                };
                format!("{marker} {num}")
            } else {
                num
            }
        }
        _ => "?".to_string(),
    }
}

/// Classify an item into its craft advisor category (`martial_weapon`, `waystone`, etc.).
pub fn classify_item_category(item: &ParsedItem) -> &'static str {
    let cls = item.item_class.trim();
    if MARTIAL_WEAPON_CLASSES.contains(&cls) {
        return "martial_weapon";
    }
    if CASTER_WEAPON_CLASSES.contains(&cls) {
        return "caster_weapon";
    }
    if ARMOUR_CLASSES.contains(&cls) {
        return "armour";
    }
    if SHIELD_CLASSES.contains(&cls) {
        return "shield";
    }
    if JEWELLERY_CLASSES.contains(&cls) {
        return "jewellery";
    }
    if cls == "Quivers" {
        return "quiver";
    }
    if cls == "Jewels" {
        return "jewel";
    }
    if cls == "Waystones" || item.waystone_tier.is_some() {
        return "waystone";
    }
    if cls == "Precursor Tablets" || cls.to_lowercase().contains("precursor tablet") {
        return "tablet";
    }
    if FLASK_CHARM_CLASSES.contains(&cls) {
        return "flask";
    }

    let bt = item.base_type.to_lowercase();
    if [
        "sword",
        "axe",
        "mace",
        "bow",
        "crossbow",
        "quarterstaff",
        "spear",
        "claw",
        "dagger",
        "flail",
    ]
    .iter()
    .any(|k| bt.contains(k))
    {
        return "martial_weapon";
    }
    if ["wand", "sceptre", " staff"].iter().any(|k| bt.contains(k)) {
        return "caster_weapon";
    }
    if [
        "greaves",
        "boots",
        "gloves",
        "gauntlets",
        "helm",
        "hood",
        "crown",
        "coat",
        "robe",
        "plate",
        "armour",
        "cuirass",
        "brigandine",
    ]
    .iter()
    .any(|k| bt.contains(k))
    {
        return "armour";
    }
    if ["shield", "buckler", "targe", "focus"]
        .iter()
        .any(|k| bt.contains(k))
    {
        return "shield";
    }
    if ["ring", "amulet", "belt", "sash"]
        .iter()
        .any(|k| bt.contains(k))
    {
        return "jewellery";
    }
    if bt.contains("quiver") {
        return "quiver";
    }
    if bt.contains("jewel") {
        return "jewel";
    }
    if bt.contains("waystone") {
        return "waystone";
    }
    if bt.contains("tablet") {
        return "tablet";
    }
    if bt.contains("flask") {
        return "flask";
    }
    "other"
}

fn max_sockets_for_item(item: &ParsedItem, category: &str) -> i32 {
    let cls = item.item_class.trim();
    if TWO_SOCKET_CLASSES.contains(&cls) {
        return 2;
    }
    if ONE_SOCKET_CLASSES.contains(&cls) {
        return 1;
    }
    let bt = item.base_type.to_lowercase();
    match category {
        "martial_weapon" => {
            if [
                "longsword",
                "greatsword",
                "greataxe",
                "maul",
                "bow",
                "crossbow",
                "quarterstaff",
                "two hand",
            ]
            .iter()
            .any(|k| bt.contains(k))
            {
                2
            } else {
                1
            }
        }
        "caster_weapon" => {
            if bt.contains("staff") {
                2
            } else {
                1
            }
        }
        "shield" => 1,
        "armour" => {
            if cls.to_lowercase().contains("body") || bt.contains("robe") || bt.contains("plate") {
                2
            } else {
                1
            }
        }
        _ => 0,
    }
}

fn max_quality_for_item(item: &ParsedItem, category: &str) -> i32 {
    let cls = item.item_class.trim();
    if matches!(
        category,
        "martial_weapon" | "caster_weapon" | "armour" | "shield"
    ) || matches!(cls, "Rings" | "Amulets" | "Life Flasks" | "Mana Flasks")
        || item.base_type.to_lowercase().contains("flask")
    {
        20
    } else {
        0
    }
}

/// Heuristically infer whether an English modifier line is `"prefix"`, `"suffix"`, or `"unknown"`.
pub fn infer_affix_side(clean_text: &str, category: &str) -> &'static str {
    let low = clean_text.trim().to_lowercase();
    if low.is_empty() {
        return "unknown";
    }

    const SUFFIX_HINTS: &[&str] = &[
        "attack speed",
        "cast speed",
        "critical hit",
        "critical strike",
        "critical damage",
        "level of all",
        "to strength",
        "to dexterity",
        "to intelligence",
        "to all attributes",
        "resistance",
        "to accuracy rating",
        "life per enemy killed",
        "mana per enemy killed",
        "leeches ",
        "life regeneration",
        "mana regeneration",
        "rarity of items found",
        "reduced attribute requirements",
        "light radius",
        "stun threshold",
        "elemental ailment threshold",
        "charge recovery",
        "charges gained",
        "projectile speed",
        "arrow speed",
        "skill effect duration",
        "cooldown recovery",
        "minion damage",
    ];
    if SUFFIX_HINTS.iter().any(|k| low.contains(k)) && !low.contains("minion") {
        return "suffix";
    }

    if low.contains("causes bleeding")
        || low.contains("chance to poison")
        || low.contains("chance to blind")
        || low.contains("chance to maim")
    {
        return "suffix";
    }

    const PREFIX_HINTS: &[&str] = &[
        "increased physical damage",
        "increased elemental damage with attacks",
        "increased spell damage",
        "increased fire damage",
        "increased cold damage",
        "increased lightning damage",
        "increased chaos damage",
        "adds ",
        "to maximum life",
        "to maximum mana",
        "to maximum energy shield",
        "increased energy shield",
        "to armour",
        "increased armour",
        "to evasion rating",
        "increased evasion",
        "movement speed",
        "to spirit",
        "increased elemental damage",
        "gain ",
        "minion",
    ];
    if PREFIX_HINTS.iter().any(|k| low.contains(k)) {
        return "prefix";
    }

    if category == "waystone" {
        if [
            "pack size",
            "rare monsters",
            "magic monsters",
            "item rarity",
            "waystones found",
        ]
        .iter()
        .any(|k| low.contains(k))
        {
            return "prefix";
        }
        return "suffix";
    }

    "unknown"
}

fn count_affix_slots(item: &ParsedItem, category: &str) -> (i32, i32, i32, i32, bool) {
    let relevant: Vec<&ItemMod> = item
        .mods
        .iter()
        .filter(|m| {
            is_affix_origin(m.origin)
                && !m
                    .clean_text
                    .trim()
                    .to_lowercase()
                    .starts_with("grants skill:")
        })
        .collect();

    if !relevant.is_empty()
        && relevant
            .iter()
            .all(|m| matches!(m.affix_type.as_deref(), Some("prefix" | "suffix")))
    {
        let mut seen_keys: HashSet<(String, String, Option<i32>)> = HashSet::new();
        let mut prefixes = 0;
        let mut suffixes = 0;
        for m in &relevant {
            let side = m.affix_type.as_deref().unwrap_or("").to_lowercase();
            if let Some(name) = m.mod_name.as_deref().filter(|s| !s.is_empty()) {
                let key = (side.clone(), name.to_lowercase(), m.tier);
                if !seen_keys.insert(key) {
                    continue;
                }
            }
            if side == "prefix" {
                prefixes += 1;
            } else if side == "suffix" {
                suffixes += 1;
            }
        }
        let has_desec_mod = relevant.iter().any(|m| m.origin == ModOrigin::Desecrated);
        let unk = i32::from(item.unrevealed_desecrated && !has_desec_mod);
        return (prefixes + suffixes + unk, prefixes, suffixes, unk, unk == 0);
    }

    let mut entries: Vec<(&str, String)> = relevant
        .iter()
        .map(|m| {
            (
                infer_affix_side(&m.clean_text, category),
                m.clean_text.trim().to_string(),
            )
        })
        .collect();

    if matches!(category, "martial_weapon" | "quiver") {
        let phys_pct_count = entries
            .iter()
            .filter(|(_, t)| PHYS_PCT_RE.is_match(t))
            .count();
        if phys_pct_count >= 2 {
            if let Some(idx) = entries.iter().position(|(_, t)| ACC_RE.is_match(t)) {
                entries.remove(idx);
            }
        }
    }

    if matches!(category, "armour" | "shield") {
        let def_pct_count = entries
            .iter()
            .filter(|(_, t)| DEF_PCT_RE.is_match(t))
            .count();
        if def_pct_count >= 2 {
            if let Some(idx) = entries.iter().position(|(_, t)| STUN_RECOV_RE.is_match(t)) {
                entries.remove(idx);
            }
        }
    }

    let prefixes = entries.iter().filter(|(s, _)| *s == "prefix").count() as i32;
    let suffixes = entries.iter().filter(|(s, _)| *s == "suffix").count() as i32;
    let mut unk = entries.iter().filter(|(s, _)| *s == "unknown").count() as i32;
    let has_desec_mod = relevant.iter().any(|m| m.origin == ModOrigin::Desecrated);
    if item.unrevealed_desecrated && !has_desec_mod {
        unk += 1;
    }
    (prefixes + suffixes + unk, prefixes, suffixes, unk, false)
}

fn detect_damage_profile(item: &ParsedItem, category: &str) -> &'static str {
    match category {
        "caster_weapon" => "caster",
        "martial_weapon" => {
            if let Some(w) = &item.weapon {
                if w.phys_dps >= w.ele_dps * 1.15 && w.phys_dps > 0.0 {
                    return "physical";
                }
                if w.ele_dps > w.phys_dps * 1.25 {
                    return "elemental";
                }
                return if w.phys_dps > 0.0 {
                    "physical"
                } else {
                    "elemental"
                };
            }
            let low_mods = item
                .mods
                .iter()
                .map(|m| m.clean_text.to_lowercase())
                .collect::<Vec<_>>()
                .join(" ");
            if low_mods.contains("physical damage") {
                "physical"
            } else if [
                "fire damage",
                "cold damage",
                "lightning damage",
                "elemental damage",
            ]
            .iter()
            .any(|k| low_mods.contains(k))
            {
                "elemental"
            } else {
                "physical"
            }
        }
        "armour" | "shield" => "defence",
        "jewellery" | "quiver" | "jewel" => {
            let low_mods = item
                .mods
                .iter()
                .map(|m| m.clean_text.to_lowercase())
                .collect::<Vec<_>>()
                .join(" ");
            if low_mods.contains("spell") || low_mods.contains("cast speed") {
                "caster"
            } else if low_mods.contains("adds ") || low_mods.contains("attack") {
                "physical"
            } else {
                "defence"
            }
        }
        "waystone" => "utility",
        _ => "unknown",
    }
}

fn effective_item_level(item: &ParsedItem) -> i32 {
    if let Some(ilvl) = item.item_level {
        if ilvl > 0 {
            return ilvl;
        }
    }
    if let Some(rlvl) = item.req_level {
        if rlvl > 0 {
            return rlvl;
        }
    }
    0
}

/// Analyze a `ParsedItem` for crafting eligibility, affix counts, sockets, quality, and flags.
pub fn analyze_item_for_craft(item: &ParsedItem) -> CraftItemAnalysis {
    let cat = classify_item_category(item);
    let max_q = max_quality_for_item(item, cat);
    let max_sock = max_sockets_for_item(item, cat);
    let cur_q = item.quality.max(0);
    let cur_sock = item.rune_sockets.max(0);
    let missing_q = (max_q - cur_q).max(0);
    let missing_sock = (max_sock - cur_sock).max(0);

    let filled_rune_mods = item
        .mods
        .iter()
        .filter(|m| m.origin == ModOrigin::Rune)
        .count() as i32;
    let has_fractured = item.mods.iter().any(|m| m.origin == ModOrigin::Fractured);
    let has_crafted = item.mods.iter().any(|m| m.origin == ModOrigin::Crafted);
    let has_desecrated =
        item.unrevealed_desecrated || item.mods.iter().any(|m| m.origin == ModOrigin::Desecrated);

    let mut is_locked = false;
    let mut lock_reason = String::new();
    let mut can_modify_affixes = false;
    let mut can_quality_socket = false;

    if item.mirrored {
        is_locked = true;
        lock_reason = t("craft.lock.mirrored");
    } else if item.corrupted {
        is_locked = true;
        lock_reason = t("craft.lock.corrupted");
    } else if item.sanctified {
        is_locked = true;
        lock_reason = t("craft.lock.sanctified");
    } else if item.unidentified {
        lock_reason = t("craft.lock.unid");
    } else if matches!(item.rarity.as_str(), "Currency" | "Gem") || cat == "other" {
        is_locked = true;
        lock_reason = t("craft.lock.other");
    } else {
        can_quality_socket = true;
        can_modify_affixes = matches!(item.rarity.as_str(), "Normal" | "Magic" | "Rare");
    }

    let max_affixes = match item.rarity.as_str() {
        "Rare" => {
            if cat == "jewel" {
                4
            } else {
                6
            }
        }
        "Magic" => 2,
        _ => 0,
    };

    let (occ, pre, suf, unk, exact, open_aff) =
        if matches!(item.rarity.as_str(), "Magic" | "Rare") && !item.unidentified {
            let (mut o, p, s, u, ex) = count_affix_slots(item, cat);
            if max_affixes > 0 {
                o = o.min(max_affixes);
            }
            (o, p, s, u, ex, (max_affixes - o).max(0))
        } else {
            (0, 0, 0, 0, false, 0)
        };

    let eff_lvl = effective_item_level(item);
    let tier_hint = if eff_lvl > 0 && eff_lvl < 65 {
        "leveling"
    } else if eff_lvl >= 78 {
        "endgame"
    } else {
        "mid"
    };

    let profile = detect_damage_profile(item, cat);
    let mut highlights = Vec::new();
    if let Some(w) = &item.weapon {
        if missing_q > 0 && w.pdps_q20 > w.phys_dps {
            let (d, p, d20, p20) = (
                w.total_dps.to_string(),
                w.phys_dps.to_string(),
                w.total_dps_q20.to_string(),
                w.pdps_q20.to_string(),
            );
            highlights.push(t_args(
                "craft.hl.dps_q20",
                &[("dps", &d), ("pdps", &p), ("dps20", &d20), ("pdps20", &p20)],
            ));
        } else {
            let (d, p, e, a) = (
                w.total_dps.to_string(),
                w.phys_dps.to_string(),
                w.ele_dps.to_string(),
                w.aps.to_string(),
            );
            highlights.push(t_args(
                "craft.hl.dps",
                &[("dps", &d), ("pdps", &p), ("edps", &e), ("aps", &a)],
            ));
        }
    } else if let Some(a) = &item.armour {
        let mut parts = Vec::new();
        if a.armour > 0.0 {
            parts.push(format!("Armour {}", a.armour as i64));
        }
        if a.evasion > 0.0 {
            parts.push(format!("Evasion {}", a.evasion as i64));
        }
        if a.energy_shield > 0.0 {
            parts.push(format!("ES {}", a.energy_shield as i64));
        }
        if a.spirit > 0.0 {
            parts.push(format!("Spirit {}", a.spirit as i64));
        }
        if !parts.is_empty() {
            let joined = parts.join(" · ");
            highlights.push(t_args("craft.hl.defence", &[("parts", &joined)]));
        }
    }

    if item.unrevealed_desecrated {
        highlights.push(t("craft.hl.unrevealed_desec"));
    } else if has_desecrated {
        highlights.push(t("craft.hl.has_desec"));
    }
    if has_fractured {
        highlights.push(t("craft.hl.fractured"));
    }
    if has_crafted {
        highlights.push(t("craft.hl.crafted"));
    }
    for m in &item.mods {
        let low = m.clean_text.to_lowercase();
        if low.contains("level of all") || low.contains("grants skill:") {
            highlights.push(t_args("craft.hl.featured_stat", &[("text", &m.clean_text)]));
        }
    }

    CraftItemAnalysis {
        item: item.clone(),
        item_category: cat.to_string(),
        can_modify_affixes,
        can_quality_socket,
        is_locked,
        lock_reason,
        max_affixes,
        occupied_affixes: occ,
        open_affixes: open_aff,
        prefix_count: pre,
        suffix_count: suf,
        unknown_side_count: unk,
        affix_counts_exact: exact,
        max_quality: max_q,
        current_quality: cur_q,
        missing_quality: missing_q,
        max_sockets: max_sock,
        current_sockets: cur_sock,
        missing_sockets: missing_sock,
        filled_rune_mods,
        has_desecrated,
        unrevealed_desecrated: item.unrevealed_desecrated,
        has_fractured,
        has_crafted,
        item_tier_hint: tier_hint.to_string(),
        damage_profile: profile.to_string(),
        highlights,
    }
}

/// Grade Waystones (T1-14 sustain vs T15-16 juice & 4-mod Corrupted Nexus rule) and Tablets.
pub fn grade_waystone_or_tablet(item: &ParsedItem) -> Option<WaystoneGradeResult> {
    let cat = classify_item_category(item);
    if !matches!(cat, "waystone" | "tablet") {
        return None;
    }

    let affix_mods: Vec<&ItemMod> = item
        .mods
        .iter()
        .filter(|m| {
            is_affix_origin(m.origin)
                && !m
                    .clean_text
                    .trim()
                    .to_lowercase()
                    .starts_with("grants skill:")
        })
        .collect();
    let mod_count = affix_mods.len();
    let low_text = affix_mods
        .iter()
        .map(|m| {
            if !m.clean_text.is_empty() {
                m.clean_text.to_lowercase()
            } else {
                m.raw_text.to_lowercase()
            }
        })
        .collect::<Vec<_>>()
        .join(" ");
    let danger_count = DANGER_WAYSTONE_PATTERNS
        .iter()
        .filter(|&&pat| low_text.contains(pat))
        .count();
    let has_desec =
        item.unrevealed_desecrated || item.mods.iter().any(|m| m.origin == ModOrigin::Desecrated);

    if cat == "tablet" {
        let mut juice = 0i32;
        if low_text.contains("quantity") {
            juice += 28;
        }
        if low_text.contains("rarity") {
            juice += 22;
        }
        if low_text.contains("pack size") {
            juice += 20;
        }
        if low_text.contains("rare monster") {
            juice += 18;
        }
        if low_text.contains("additional") {
            juice += 15;
        }
        if low_text.contains("waystone") {
            juice += 12;
        }
        juice = (juice + (mod_count as i32 * 8).min(20)).min(100);

        let (action, reason) = if item.corrupted {
            (
                "Run As-Is",
                "Corrupted tablet — cannot modify further; run as-is.".to_string(),
            )
        } else if mod_count < 2 && matches!(item.rarity.as_str(), "Magic" | "Rare") {
            (
                "Exalt",
                format!("Tablet has only {mod_count} mod(s); add mods before running."),
            )
        } else if juice >= 55 {
            (
                "Run As-Is",
                format!("Strong juice score ({juice}/100) — slot into high-tier tower setup."),
            )
        } else if juice < 25 {
            (
                "Bulk-Sell",
                format!(
                    "Low juice score ({juice}/100) — sell in bulk rather than investing currency."
                ),
            )
        } else {
            (
                "Run As-Is",
                format!("Solid utility tablet ({juice}/100) — ready to run."),
            )
        };

        return Some(WaystoneGradeResult {
            kind: "tablet".to_string(),
            tier: None,
            bucket: "tablet".to_string(),
            mod_count,
            nexus_ready: false,
            juice_score: juice,
            danger_count,
            action: action.to_string(),
            reason,
        });
    }

    let tier = item.waystone_tier.or_else(|| {
        let combined = format!("{} {}", item.base_type, item.raw_text).to_lowercase();
        TIER_RE
            .captures(&combined)
            .and_then(|c| c[1].parse::<i32>().ok())
    });
    let bucket = if tier.is_some_and(|t| t >= 15) {
        "juice_t15_16"
    } else {
        "sustain_t1_14"
    };
    let nexus_ready = mod_count >= 4;

    let mut juice = (item.waystone_rarity.unwrap_or(0) / 3).min(30)
        + item.waystone_pack_size.unwrap_or(0).min(25)
        + (item.waystone_rare_monsters.unwrap_or(0) / 2).min(25)
        + (item.waystone_drop_chance.unwrap_or(0) / 8).min(20);
    if juice == 0 {
        if low_text.contains("rarity") {
            juice += 18;
        }
        if low_text.contains("pack size") {
            juice += 18;
        }
        if low_text.contains("rare monster") {
            juice += 18;
        }
        if low_text.contains("waystone") {
            juice += 12;
        }
    }
    juice = (juice + (mod_count as i32 * 4).min(24)).min(100);

    let tier_lbl = tier
        .map(|t| t.to_string())
        .unwrap_or_else(|| "?".to_string());
    let (action, reason) = if item.corrupted {
        let act = if danger_count < 3 {
            "Run As-Is"
        } else {
            "Bulk-Sell"
        };
        let suffix = if nexus_ready {
            "4+ mods: Nexus ready.".to_string()
        } else {
            format!("Only {mod_count}/4 mods (NOT Nexus ready).")
        };
        (
            act,
            format!("Corrupted Waystone — cannot craft further. {suffix}"),
        )
    } else if bucket == "sustain_t1_14" {
        if !nexus_ready {
            (
                "Exalt",
                format!(
                    "Sustain T{tier_lbl} has {mod_count}/4 mods — NOT Corrupted Nexus ready; Exalt/Regal up to 4 mods before entering a Nexus."
                ),
            )
        } else if danger_count >= 2 {
            (
                "Bulk-Sell",
                format!(
                    "Sustain T{tier_lbl} has {danger_count} dangerous mods — bulk-sell or skip."
                ),
            )
        } else {
            (
                "Run As-Is",
                format!("Sustain T{tier_lbl} ({mod_count} mods, Nexus ready, safe) — run as-is."),
            )
        }
    } else if !nexus_ready {
        (
            "Exalt",
            format!(
                "Juice T{tier_lbl} has {mod_count}/4 mods — NOT Nexus ready; Exalt to reach 4+ mods before juicing or running Nexus."
            ),
        )
    } else if item.unrevealed_desecrated {
        (
            "Desecrate",
            format!(
                "Juice T{tier_lbl} has an unrevealed Desecrated mod — reveal at Well of Souls first."
            ),
        )
    } else if danger_count >= 3 {
        (
            "Bulk-Sell",
            format!("Juice T{tier_lbl} has {danger_count} rippy mods — high rip risk, bulk-sell."),
        )
    } else if mod_count < 6 && !has_desec && juice >= 45 {
        (
            "Desecrate",
            format!(
                "Juice T{tier_lbl} ({mod_count} mods, juice {juice}/100) — Desecrate for extra upside."
            ),
        )
    } else if mod_count >= 6 && juice >= 60 && danger_count <= 1 {
        (
            "Vaal",
            format!(
                "High-juice safe T{tier_lbl} ({mod_count} mods, juice {juice}/100) — Vaal Orb candidate for T16!"
            ),
        )
    } else {
        (
            "Run As-Is",
            format!(
                "Juice T{tier_lbl} ({mod_count} mods, Nexus ready, juice {juice}/100) — run as-is."
            ),
        )
    };

    Some(WaystoneGradeResult {
        kind: "waystone".to_string(),
        tier,
        bucket: bucket.to_string(),
        mod_count,
        nexus_ready,
        juice_score: juice,
        danger_count,
        action: action.to_string(),
        reason,
    })
}

fn build_price_index(
    league: &str,
    quotes: Option<&[EconomyQuote]>,
    rates: Option<&CurrencyRates>,
) -> (String, CurrencyRates, HashMap<String, f64>) {
    let resolved_league = if !league.is_empty() {
        league.to_string()
    } else {
        rates.map(|r| r.league.clone()).unwrap_or_default()
    };
    let resolved_rates = rates.cloned().unwrap_or_else(|| CurrencyRates {
        league: resolved_league.clone(),
        ..Default::default()
    });
    let mut price_map = HashMap::new();
    if let Some(qs) = quotes {
        for q in qs {
            if q.category.starts_with("Unique") {
                continue;
            }
            if q.exalted_value > 0.0 {
                price_map.insert(norm_key(&q.name), q.exalted_value);
            }
        }
    }
    price_map.entry("exalted orb".to_string()).or_insert(1.0);
    if resolved_rates.exalted_per_divine > 0.0 {
        price_map
            .entry("divine orb".to_string())
            .or_insert(resolved_rates.exalted_per_divine);
    }
    if resolved_rates.exalted_per_chaos > 0.0 {
        price_map
            .entry("chaos orb".to_string())
            .or_insert(resolved_rates.exalted_per_chaos);
    }
    price_map.entry("well of souls".to_string()).or_insert(0.0);
    (resolved_league, resolved_rates, price_map)
}

fn lookup_price(currency_name: &str, price_map: &HashMap<String, f64>) -> Option<f64> {
    price_map
        .get(&norm_key(currency_name))
        .map(|&v| round_py(v, 2))
}

fn pool_key_for_item(item: &ParsedItem, category: &str, pools: &Value) -> String {
    let cls = item.item_class.trim();
    if let Some(item_pools) = pools.get("item_pools").and_then(Value::as_object) {
        for (pool_name, pool_data) in item_pools {
            let matches_cls = pool_data
                .get("classes")
                .and_then(Value::as_array)
                .is_some_and(|arr| {
                    arr.iter()
                        .any(|c| c.as_str() == Some(cls) && !cls.is_empty())
                });
            if matches_cls {
                return pool_name.clone();
            }
        }
    }
    match category {
        "martial_weapon" | "caster_weapon" => "Weapons".to_string(),
        "armour" | "shield" => "Body Armour".to_string(),
        "waystone" => "Waystones".to_string(),
        "tablet" => "Tablets".to_string(),
        "jewellery" => {
            let bt = item.base_type.to_lowercase();
            if bt.contains("ring") {
                "Rings".to_string()
            } else if bt.contains("amulet") {
                "Amulets".to_string()
            } else {
                "Belts".to_string()
            }
        }
        _ => "Weapons".to_string(),
    }
}

fn estimate_hit_chance_pct(
    pools: &Value,
    pool_key: &str,
    goal: &str,
    side: &str,
    min_mod_level: i32,
    item_level: i32,
) -> Option<f64> {
    let mods = pools
        .get("item_pools")
        .and_then(|ip| ip.get(pool_key))
        .and_then(|pe| pe.get("mods"))
        .and_then(Value::as_array)?;
    if mods.is_empty() {
        return None;
    }

    let mut total_w = 0.0;
    let mut desired_w = 0.0;
    let eff_floor = min_mod_level.max(0);
    let eff_cap = if item_level > 0 { item_level } else { 100 };

    for m in mods {
        let m_side = m.get("side").and_then(Value::as_str).unwrap_or("");
        if matches!(side, "prefix" | "suffix") && m_side != side {
            continue;
        }
        let tiers: Vec<i32> = m
            .get("min_ilvl_tiers")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(|v| v.as_i64().map(|x| x as i32))
                    .collect()
            })
            .unwrap_or_else(|| vec![1]);
        let eligible_count = tiers
            .iter()
            .filter(|&&lv| lv >= eff_floor && lv <= eff_cap)
            .count();
        if eligible_count == 0 {
            continue;
        }
        let tier_ratio = (eligible_count as f64 / tiers.len().max(1) as f64).max(0.35);
        let w = m.get("est_weight").and_then(Value::as_f64).unwrap_or(0.0) * tier_ratio;
        total_w += w;
        let is_desired = m
            .get("desired_for")
            .and_then(Value::as_array)
            .is_some_and(|arr| arr.iter().any(|v| v.as_str() == Some(goal)));
        if is_desired {
            desired_w += w;
        }
    }

    if total_w <= 0.0 {
        return None;
    }
    Some(round_py(
        ((desired_w / total_w) * 100.0).clamp(1.0, 95.0),
        1,
    ))
}

#[allow(clippy::too_many_arguments)]
fn make_rec(
    step_order: i32,
    phase: &str,
    phase_label: String,
    currency_name: &str,
    price_map: &HashMap<String, f64>,
    quantity: i32,
    risk: &str,
    budget_tier: &str,
    category_tag: String,
    action_title: String,
    why: String,
    warning: String,
    synergy_with: String,
) -> CraftRecommendation {
    let unit_p = if norm_key(currency_name) == "well of souls" {
        Some(0.0)
    } else {
        lookup_price(currency_name, price_map)
    };
    let total_p = unit_p.map(|p| round_py(p * quantity as f64, 2));
    CraftRecommendation {
        step_order,
        phase: phase.to_string(),
        phase_label,
        currency_name: currency_name.to_string(),
        quantity,
        unit_price_ex: unit_p,
        total_cost_ex: total_p,
        risk: risk.to_string(),
        risk_label: craft_risk_label(risk),
        budget_tier: budget_tier.to_string(),
        budget_label: craft_budget_label(budget_tier),
        category_tag,
        action_title,
        why,
        warning,
        synergy_with,
    }
}

fn pick_quality_currency(
    analysis: &CraftItemAnalysis,
    effective_goal: &str,
) -> (&'static str, String) {
    let cat = analysis.item_category.as_str();
    let cls = analysis.item.item_class.trim();
    match cat {
        "martial_weapon" => ("Blacksmith's Whetstone", t("craft.qual.martial")),
        "caster_weapon" => ("Arcanist's Etcher", t("craft.qual.caster")),
        "armour" | "shield" => ("Armourer's Scrap", t("craft.qual.armour")),
        "flask" => ("Glassblower's Bauble", t("craft.qual.flask")),
        _ if matches!(cls, "Rings" | "Amulets") => match effective_goal {
            "phys_dps" => ("Reaver Catalyst", t("craft.qual.cat_phys")),
            "ele_dps" => ("Xoph's Catalyst", t("craft.qual.cat_ele")),
            "caster" => ("Sibilant Catalyst", t("craft.qual.cat_caster")),
            "defence" => ("Carapace Catalyst", t("craft.qual.cat_def")),
            "life_res" => ("Flesh Catalyst", t("craft.qual.cat_life")),
            _ => ("Flesh Catalyst", t("craft.qual.cat_default")),
        },
        _ => ("Armourer's Scrap", t("craft.qual.fallback")),
    }
}

fn pick_runes_for_item(
    analysis: &CraftItemAnalysis,
    effective_goal: &str,
    price_map: &HashMap<String, f64>,
) -> Vec<(&'static str, &'static str, String, String, String)> {
    match analysis.item_category.as_str() {
        "martial_weapon" => {
            if effective_goal == "ele_dps" {
                vec![
                    (
                        "Greater Storm Rune",
                        "budget",
                        t("craft.rune.ele_title"),
                        t("craft.rune.ele_why"),
                        t("craft.rune.ele_syn"),
                    ),
                    (
                        "Soul Core of Quipolatl",
                        "endgame",
                        t("craft.rune.aspd_title"),
                        t("craft.rune.aspd_why"),
                        String::new(),
                    ),
                ]
            } else {
                let iron_price = lookup_price("Iron Rune", price_map);
                let g_iron_price = lookup_price("Greater Iron Rune", price_map);
                let prefer_name = match (iron_price, g_iron_price) {
                    (Some(ip), Some(gip)) if ip < gip * 0.85 => "Iron Rune",
                    _ => "Greater Iron Rune",
                };
                let tier_budget = if g_iron_price.is_none_or(|p| p <= 20.0) {
                    "budget"
                } else {
                    "mid"
                };
                vec![
                    (
                        prefer_name,
                        tier_budget,
                        t("craft.rune.phys_title"),
                        t("craft.rune.phys_why"),
                        t("craft.rune.phys_alt"),
                    ),
                    (
                        "Perfect Iron Rune",
                        "endgame",
                        t("craft.rune.perf_phys_title"),
                        t("craft.rune.perf_phys_why"),
                        t("craft.rune.perf_phys_syn"),
                    ),
                ]
            }
        }
        "caster_weapon" => vec![(
            "Greater Iron Rune",
            "budget",
            t("craft.rune.caster_title"),
            t("craft.rune.caster_why"),
            t("craft.rune.caster_syn"),
        )],
        "armour" | "shield" => vec![(
            "Iron Rune",
            "budget",
            t("craft.rune.def_title"),
            t("craft.rune.def_why"),
            t("craft.rune.def_syn"),
        )],
        _ => Vec::new(),
    }
}

fn pick_abyss_bone(analysis: &CraftItemAnalysis) -> (String, String) {
    let cat = analysis.item_category.as_str();
    let eff_lvl = effective_item_level(&analysis.item);
    let family = match cat {
        "martial_weapon" | "caster_weapon" | "quiver" => "Jawbone",
        "armour" | "shield" => "Rib",
        "jewellery" => "Collarbone",
        "jewel" => return ("Preserved Cranium".to_string(), t("craft.bone.jewel")),
        "waystone" | "tablet" => {
            return ("Preserved Vertebrae".to_string(), t("craft.bone.waystone"))
        }
        _ => return (String::new(), String::new()),
    };
    let name = format!("Preserved {family}");
    if eff_lvl > 0 && eff_lvl <= 64 {
        let lvl_s = eff_lvl.to_string();
        (
            name,
            t_args("craft.bone.low_lvl", &[("lvl", &lvl_s), ("family", family)]),
        )
    } else {
        (name, t_args("craft.bone.high_lvl", &[("family", family)]))
    }
}

fn pick_perfect_essence(
    analysis: &CraftItemAnalysis,
    effective_goal: &str,
) -> Vec<(&'static str, String, String)> {
    let low_mods = analysis
        .item
        .mods
        .iter()
        .map(|m| m.clean_text.to_lowercase())
        .collect::<Vec<_>>()
        .join(" ");
    let mut out = Vec::new();
    match analysis.item_category.as_str() {
        "martial_weapon" => {
            if !low_mods.contains("attack speed") {
                out.push((
                    "Perfect Essence of Haste",
                    t("craft.ess.haste_title"),
                    t("craft.ess.haste_why"),
                ));
            }
            if effective_goal == "phys_dps" && !low_mods.contains("level of all") {
                out.push((
                    "Perfect Essence of Battle",
                    t("craft.ess.battle_title"),
                    t("craft.ess.battle_why"),
                ));
            }
            if effective_goal == "phys_dps" && !low_mods.contains("adds ") {
                out.push((
                    "Perfect Essence of Abrasion",
                    t("craft.ess.abra_title"),
                    t("craft.ess.abra_why"),
                ));
            }
        }
        "caster_weapon" => out.push((
            "Perfect Essence of Sorcery",
            t("craft.ess.sorc_title"),
            t("craft.ess.sorc_why"),
        )),
        "armour" | "shield" => out.push((
            "Perfect Essence of Enhancement",
            t("craft.ess.enh_title"),
            t("craft.ess.enh_why"),
        )),
        "jewellery" => out.push((
            "Perfect Essence of the Mind",
            t("craft.ess.mind_title"),
            t("craft.ess.mind_why"),
        )),
        _ => {}
    }
    out
}

/// Compare Normal/Greater/Perfect Exalt + Omens using live prices and honest `Est./?` markers.
/// Removed PoE 2 mechanics (such as Homogenising Exaltation) are intentionally excluded.
pub fn compute_craft_ev_options(
    item: &ParsedItem,
    quotes: Option<&[EconomyQuote]>,
    rates: Option<&CurrencyRates>,
    league: &str,
    goal: &str,
    hot_data_dir: Option<&Path>,
) -> Vec<CraftEVOption> {
    let analysis = analyze_item_for_craft(item);
    if analysis.is_locked || item.unidentified {
        return Vec::new();
    }
    let pools = load_craft_pools(hot_data_dir);
    let (_res_league, _res_rates, price_map) = build_price_index(league, quotes, rates);
    let eff_lvl = effective_item_level(item);
    let pool_key = pool_key_for_item(item, &analysis.item_category, &pools);
    let eff_goal = resolve_goal(&analysis, goal);

    let sum_cost = |currencies: &[&str]| -> Option<f64> {
        let mut total = 0.0;
        for &c in currencies {
            if norm_key(c) == "well of souls" {
                continue;
            }
            total += lookup_price(c, &price_map)?;
        }
        Some(round_py(total, 2))
    };

    let make_opt = |option_id: &str,
                    label: &str,
                    currencies: &[&str],
                    hit_pct: Option<f64>,
                    odds_marker: &str,
                    risk: &str,
                    note: &str| {
        let cost = sum_cost(currencies);
        let ev_hit = match (cost, hit_pct) {
            (Some(c), Some(hp)) if hp > 0.0 => Some(round_py(c / (hp / 100.0), 2)),
            _ => None,
        };
        CraftEVOption {
            option_id: option_id.to_string(),
            label: label.to_string(),
            currencies: currencies.iter().map(|s| s.to_string()).collect(),
            total_cost_ex: cost,
            est_hit_chance_pct: hit_pct,
            estimated: true,
            odds_marker: odds_marker.to_string(),
            expected_cost_per_hit_ex: ev_hit,
            risk: risk.to_string(),
            note: note.to_string(),
        }
    };

    let mut opts = Vec::new();
    if item.rarity == "Rare" && analysis.open_affixes > 0 {
        let any_0 = estimate_hit_chance_pct(&pools, &pool_key, eff_goal, "any", 0, eff_lvl);
        let any_35 = estimate_hit_chance_pct(&pools, &pool_key, eff_goal, "any", 35, eff_lvl);
        let any_50 = estimate_hit_chance_pct(&pools, &pool_key, eff_goal, "any", 50, eff_lvl);
        opts.push(make_opt(
            "normal_exalt",
            "Normal Exalt (any tier)",
            &["Exalted Orb"],
            any_0,
            "Est.",
            "safe",
            "Est. pool weight (no minimum modifier level floor).",
        ));
        opts.push(make_opt(
            "greater_exalt",
            "Greater Exalt (iLv 35+ floor)",
            &["Greater Exalted Orb"],
            any_35,
            "Est.",
            "safe",
            "Minimum modifier level 35; Est. hit %.",
        ));
        opts.push(make_opt(
            "perfect_exalt",
            "Perfect Exalt (iLv 50+ floor)",
            &["Perfect Exalted Orb"],
            any_50,
            "Est.",
            "safe",
            "Minimum modifier level 50; Est. hit %.",
        ));

        if analysis.prefix_count < 3 {
            let p_hit = estimate_hit_chance_pct(&pools, &pool_key, eff_goal, "prefix", 0, eff_lvl);
            opts.push(make_opt(
                "sinistral_exalt",
                "Omen of Sinistral Exaltation + Exalt (Prefix)",
                &["Omen of Sinistral Exaltation", "Exalted Orb"],
                p_hit,
                "Est.",
                "safe",
                "Forces a Prefix slot; Est. hit %.",
            ));
        }
        if analysis.suffix_count < 3 {
            let s_hit = estimate_hit_chance_pct(&pools, &pool_key, eff_goal, "suffix", 0, eff_lvl);
            opts.push(make_opt(
                "dextral_exalt",
                "Omen of Dextral Exaltation + Exalt (Suffix)",
                &["Omen of Dextral Exaltation", "Exalted Orb"],
                s_hit,
                "Est.",
                "safe",
                "Forces a Suffix slot; Est. hit %.",
            ));
        }
        if analysis.open_affixes >= 2 {
            let two_pct =
                any_0.map(|sp| round_py((1.0 - (1.0 - sp / 100.0).powi(2)) * 100.0, 1).min(99.0));
            opts.push(make_opt(
                "greater_exaltation_omen",
                "Omen of Greater Exaltation + Exalt (2 mods)",
                &["Omen of Greater Exaltation", "Exalted Orb"],
                two_pct,
                "Est.",
                "safe",
                "Adds 2 modifiers on next Exalt; Est. ≥1 desired hit %.",
            ));
        }
        if matches!(item.item_class.as_str(), "Rings" | "Amulets") {
            let boosted = any_0.map(|bp| round_py((bp * 1.35).min(95.0), 1));
            opts.push(make_opt(
                "catalysing_exaltation",
                "Omen of Catalysing Exaltation + Exalt",
                &["Omen of Catalysing Exaltation", "Exalted Orb"],
                boosted,
                "Est.",
                "safe",
                "Consumes Catalyst quality on Ring/Amulet to bias matching tag; Est. only.",
            ));
        }
    }

    if item.rarity == "Rare" {
        let any_0 = estimate_hit_chance_pct(&pools, &pool_key, eff_goal, "any", 0, eff_lvl);
        opts.push(make_opt(
            "whittling_chaos",
            "Omen of Whittling + Chaos Orb",
            &["Omen of Whittling", "Chaos Orb"],
            any_0,
            "Est.",
            "medium",
            "Removes lowest iLv mod before Chaos reroll; verify target mod first!",
        ));
        opts.push(make_opt(
            "putrefaction_chaos",
            "Omen of Putrefaction + Chaos Orb (Desecrated)",
            &["Omen of Putrefaction", "Chaos Orb"],
            None,
            "?",
            "high",
            "DESTRUCTIVE RISK — Desecrated odds are unpublished by GGG (? / Est.).",
        ));
    }

    if analysis.has_desecrated {
        opts.push(make_opt(
            "omen_of_light",
            "Omen of Light + Annul (Remove Desecrated)",
            &["Omen of Light", "Orb of Annulment"],
            Some(100.0),
            "Est.",
            "safe",
            "Targeted removal of Desecrated modifier only (preserves other mods).",
        ));
    }
    if analysis.unrevealed_desecrated {
        opts.push(make_opt(
            "abyssal_echoes",
            "Omen of Abyssal Echoes + Well of Souls",
            &["Omen of Abyssal Echoes", "Well of Souls"],
            None,
            "?",
            "safe",
            "Reroll Well choices once — Desecrated reveal odds are unpublished (? / Est.).",
        ));
    }

    opts
}

fn resolve_goal<'a>(analysis: &CraftItemAnalysis, goal: &'a str) -> &'a str {
    if goal != "auto" {
        return goal;
    }
    match analysis.damage_profile.as_str() {
        "physical" => "phys_dps",
        "elemental" => "ele_dps",
        "caster" => "caster",
        "defence" => "defence",
        "utility" => "juice",
        _ => {
            if matches!(
                analysis.item_category.as_str(),
                "armour" | "shield" | "jewellery"
            ) {
                "life_res"
            } else {
                "phys_dps"
            }
        }
    }
}

/// Build a full step-by-step crafting plan with Waystone 4-mod Nexus check and Forgemark `iLv <= 35` warning.
pub fn build_craft_plan(
    item: &ParsedItem,
    league: &str,
    budget_mode: &str,
    goal: &str,
    quotes: Option<&[EconomyQuote]>,
    rates: Option<&CurrencyRates>,
    hot_data_dir: Option<&Path>,
) -> CraftPlanResult {
    let analysis = analyze_item_for_craft(item);
    let (resolved_league, resolved_rates, price_map) = build_price_index(league, quotes, rates);

    let eff_budget = if budget_mode == "auto" {
        match analysis.item_tier_hint.as_str() {
            "leveling" => "budget",
            "endgame" => "endgame",
            _ => "mid",
        }
    } else {
        budget_mode
    };
    let eff_goal = resolve_goal(&analysis, goal);

    let mut warnings: Vec<String> = Vec::new();
    let mut recs: Vec<CraftRecommendation> = Vec::new();
    let mut step = 1i32;

    if analysis.is_locked {
        warnings.push(analysis.lock_reason.clone());
        return CraftPlanResult {
            plan: CoreCraftPlanResult {
                analysis,
                budget_mode: budget_mode.to_string(),
                goal: eff_goal.to_string(),
                league: resolved_league,
                rates: resolved_rates,
                verdict_headline: t("craft.verdict.locked"),
                safe_total_ex: 0.0,
                warnings,
                recommendations: Vec::new(),
            },
            ev_options: Vec::new(),
            waystone_grade: grade_waystone_or_tablet(item),
        };
    }

    if item.unidentified {
        warnings.push(analysis.lock_reason.clone());
        let rec = make_rec(
            1,
            "immediate",
            t("craft.phase.first"),
            "Scroll of Wisdom",
            &price_map,
            1,
            "safe",
            "budget",
            t("craft.tag.base"),
            t("craft.unid.title"),
            t("craft.unid.why"),
            String::new(),
            String::new(),
        );
        let safe_total = rec.total_cost_ex.unwrap_or(0.0);
        return CraftPlanResult {
            plan: CoreCraftPlanResult {
                analysis,
                budget_mode: budget_mode.to_string(),
                goal: eff_goal.to_string(),
                league: resolved_league,
                rates: resolved_rates,
                verdict_headline: t("craft.verdict.unid"),
                safe_total_ex: safe_total,
                warnings,
                recommendations: vec![rec],
            },
            ev_options: Vec::new(),
            waystone_grade: None,
        };
    }

    let eff_lvl = effective_item_level(item);
    if analysis.item_tier_hint == "leveling" {
        let lvl_txt = format!("Lv {} / iLv {eff_lvl}", item.req_level.unwrap_or(eff_lvl));
        warnings.push(t_args("craft.warn.leveling", &[("lvl_txt", &lvl_txt)]));
    }

    if eff_lvl > 0 && eff_lvl <= 35 && matches!(item.rarity.as_str(), "Magic" | "Rare") {
        warnings.push(
            "Forgemark warning (iLv ≤ 35): Upgrading Forgemarks only work up to item level 35 \
             (Acts 1–2 leveling tool); Basic/Greater/Perfect Forgemarks REPLACE the modifier instead of upgrading it."
                .to_string(),
        );
    }

    let waystone_grade = grade_waystone_or_tablet(item);
    if let Some(wg) = &waystone_grade {
        if wg.kind == "waystone" && !wg.nexus_ready {
            warnings.push(format!(
                "Corrupted Nexus check: {}/4 modifiers — NOT ready for a Corrupted Nexus (requires 4+).",
                wg.mod_count
            ));
        } else if wg.action == "Bulk-Sell" {
            warnings.push(format!("Waystone/Tablet grade: Bulk-Sell — {}", wg.reason));
        }
    }

    // Step A: Unrevealed Desecrated -> Well of Souls first.
    if analysis.unrevealed_desecrated {
        let goal_hint = match eff_goal {
            "phys_dps" => t("craft.goal.phys_dps"),
            "ele_dps" => t("craft.goal.ele_dps"),
            "caster" => t("craft.goal.caster"),
            "defence" => t("craft.goal.defence"),
            "life_res" => t("craft.goal.life_res"),
            _ => t("craft.goal.default"),
        };
        recs.push(make_rec(
            step,
            "immediate",
            t("craft.phase.priority1"),
            "Well of Souls",
            &price_map,
            1,
            "safe",
            "budget",
            t("craft.tag.abyss"),
            t("craft.well.title"),
            t_args("craft.well.why", &[("goal_hint", &goal_hint)]),
            String::new(),
            t("craft.well.syn"),
        ));
        step += 1;

        let echo_price = lookup_price("Omen of Abyssal Echoes", &price_map);
        let echo_warn = match echo_price {
            Some(p) if p >= 50.0 => {
                let ps = p.to_string();
                t_args("craft.echo.warn_price", &[("price", &ps)])
            }
            _ => t("craft.echo.warn_default"),
        };
        recs.push(make_rec(
            step,
            "abyss",
            t("craft.phase.abyss_opt"),
            "Omen of Abyssal Echoes",
            &price_map,
            1,
            "safe",
            "endgame",
            t("craft.tag.abyss_omen"),
            t("craft.echo.title"),
            t("craft.echo.why"),
            echo_warn,
            String::new(),
        ));
        step += 1;
    }

    // Step B: Guaranteed Quality + Socket + Runes.
    if analysis.can_quality_socket && analysis.missing_quality > 0 {
        let (q_curr, mut q_why) = pick_quality_currency(&analysis, eff_goal);
        let qty = if matches!(item.item_class.as_str(), "Rings" | "Amulets") {
            analysis.missing_quality
        } else {
            (analysis.missing_quality as f64 / 4.0).ceil() as i32
        };
        if let Some(w) = &item.weapon {
            if analysis.item_category == "martial_weapon" {
                let (pdps, pdps20, dps20) = (
                    w.phys_dps.to_string(),
                    w.pdps_q20.to_string(),
                    w.total_dps_q20.to_string(),
                );
                q_why.push_str(&t_args(
                    "craft.qual.wpn_dps",
                    &[("pdps", &pdps), ("pdps20", &pdps20), ("dps20", &dps20)],
                ));
            }
        }
        let (cur_s, max_s, qty_s) = (
            analysis.current_quality.to_string(),
            analysis.max_quality.to_string(),
            qty.to_string(),
        );
        recs.push(make_rec(
            step,
            "immediate",
            t("craft.phase.guaranteed"),
            q_curr,
            &price_map,
            qty,
            "safe",
            "budget",
            t("craft.tag.quality"),
            t_args(
                "craft.qual.title",
                &[
                    ("cur", &cur_s),
                    ("maxq", &max_s),
                    ("qty", &qty_s),
                    ("curr", q_curr),
                ],
            ),
            q_why,
            String::new(),
            String::new(),
        ));
        step += 1;
    }

    if analysis.can_quality_socket && analysis.missing_sockets > 0 {
        let (miss_s, cur_s, max_s) = (
            analysis.missing_sockets.to_string(),
            analysis.current_sockets.to_string(),
            analysis.max_sockets.to_string(),
        );
        recs.push(make_rec(
            step,
            "immediate",
            t("craft.phase.guaranteed"),
            "Artificer's Orb",
            &price_map,
            analysis.missing_sockets,
            "safe",
            "budget",
            t("craft.tag.socket"),
            t_args(
                "craft.sock.title",
                &[("missing", &miss_s), ("cur", &cur_s), ("maxs", &max_s)],
            ),
            t_args("craft.sock.why", &[("maxs", &max_s)]),
            String::new(),
            String::new(),
        ));
        step += 1;
    }

    let empty_or_missing = (analysis.max_sockets - analysis.filled_rune_mods).max(0);
    if analysis.can_quality_socket
        && analysis.max_sockets > 0
        && (analysis.missing_sockets > 0 || empty_or_missing > 0)
    {
        let rune_qty = empty_or_missing.max(1);
        for (r_name, r_tier, r_title, r_why, r_syn) in
            pick_runes_for_item(&analysis, eff_goal, &price_map)
        {
            recs.push(make_rec(
                step,
                "immediate",
                if r_tier == "endgame" {
                    t("craft.phase.endgame_sock")
                } else {
                    t("craft.phase.guaranteed")
                },
                r_name,
                &price_map,
                rune_qty,
                "safe",
                r_tier,
                t("craft.tag.rune_core"),
                format!("{rune_qty}x {r_name} — {r_title}"),
                r_why,
                if r_tier == "endgame" {
                    t("craft.rune.endgame_warn")
                } else {
                    String::new()
                },
                r_syn,
            ));
            step += 1;
        }
    }

    // Step C: Unique items.
    if item.rarity == "Unique" {
        if eff_budget == "endgame" {
            recs.push(make_rec(
                step,
                "reroll",
                t("craft.phase.reroll_roll"),
                "Divine Orb",
                &price_map,
                1,
                "medium",
                "endgame",
                t("craft.tag.currency"),
                t("craft.divine.title"),
                t("craft.divine.why"),
                t("craft.divine.warn"),
                String::new(),
            ));
            step += 1;
        }
        if analysis.can_quality_socket {
            recs.push(make_rec(
                step,
                "finish",
                t("craft.phase.final_risky"),
                "Vaal Orb",
                &price_map,
                1,
                "high",
                "budget",
                t("craft.tag.corrupt"),
                t("craft.vaal.title_unique"),
                t("craft.vaal.why_unique"),
                format!("⚠ DESTRUCTIVE: {}", t("craft.vaal.warn_unique")),
                String::new(),
            ));
        }
        let safe_total = round_py(
            recs.iter()
                .filter(|r| r.risk == "safe" && r.budget_tier != "endgame")
                .map(|r| r.total_cost_ex.unwrap_or(0.0))
                .sum(),
            2,
        );
        let ev_options = compute_craft_ev_options(
            item,
            quotes,
            Some(&resolved_rates),
            &resolved_league,
            eff_goal,
            hot_data_dir,
        );
        return CraftPlanResult {
            plan: CoreCraftPlanResult {
                analysis,
                budget_mode: budget_mode.to_string(),
                goal: eff_goal.to_string(),
                league: resolved_league,
                rates: resolved_rates,
                verdict_headline: t("craft.verdict.unique"),
                safe_total_ex: safe_total,
                warnings,
                recommendations: recs,
            },
            ev_options,
            waystone_grade,
        };
    }

    // Step D: Normal items.
    if item.rarity == "Normal" {
        recs.push(make_rec(
            step,
            "expand",
            t("craft.phase.to_rare"),
            "Orb of Alchemy",
            &price_map,
            1,
            "safe",
            "budget",
            t("craft.tag.currency"),
            t("craft.alch.title"),
            t("craft.alch.why"),
            String::new(),
            String::new(),
        ));
        step += 1;
        recs.push(make_rec(
            step,
            "expand",
            t("craft.phase.alt_start"),
            "Orb of Transmutation",
            &price_map,
            1,
            "safe",
            "budget",
            t("craft.tag.currency"),
            t("craft.trans.title"),
            t("craft.trans.why"),
            String::new(),
            t("craft.trans.syn"),
        ));
        step += 1;
    }

    // Step E: Magic items.
    if item.rarity == "Magic" {
        if analysis.open_affixes > 0 {
            let aug_curr = if eff_lvl >= 44 && eff_budget != "budget" {
                "Greater Orb of Augmentation"
            } else {
                "Orb of Augmentation"
            };
            let mut why = t("craft.aug.why");
            if aug_curr.contains("Greater") {
                why.push_str(&t("craft.aug.why_greater"));
            }
            recs.push(make_rec(
                step,
                "expand",
                t("craft.phase.add_magic2"),
                aug_curr,
                &price_map,
                1,
                "safe",
                "budget",
                t("craft.tag.currency"),
                t_args("craft.aug.title", &[("curr", aug_curr)]),
                why,
                String::new(),
                String::new(),
            ));
            step += 1;
        }
        let regal_curr = if eff_lvl >= 35 && eff_budget != "budget" {
            "Greater Regal Orb"
        } else {
            "Regal Orb"
        };
        recs.push(make_rec(
            step,
            "expand",
            t("craft.phase.up_rare"),
            regal_curr,
            &price_map,
            1,
            "safe",
            "budget",
            t("craft.tag.currency"),
            t_args("craft.regal.title", &[("curr", regal_curr)]),
            t("craft.regal.why"),
            String::new(),
            t("craft.regal.syn"),
        ));
        step += 1;
        recs.push(make_rec(
            step,
            "reroll",
            t("craft.phase.reroll_bad"),
            "Orb of Alchemy",
            &price_map,
            1,
            "high",
            "budget",
            t("craft.tag.currency"),
            t("craft.alch_magic.title"),
            t("craft.alch_magic.why"),
            t("craft.alch_magic.warn"),
            String::new(),
        ));
        step += 1;
    }

    // Step F: Rare items with open affixes.
    if item.rarity == "Rare" && analysis.open_affixes > 0 {
        let open_cnt = analysis.open_affixes;
        let (occ_s, max_s, open_s, pre_s, suf_s) = (
            analysis.occupied_affixes.to_string(),
            analysis.max_affixes.to_string(),
            open_cnt.to_string(),
            analysis.prefix_count.to_string(),
            analysis.suffix_count.to_string(),
        );
        let mut why = t_args(
            "craft.exalt.why",
            &[("occ", &occ_s), ("maxa", &max_s), ("open", &open_s)],
        );
        if analysis.unrevealed_desecrated {
            why.push_str(&t("craft.exalt.why_well"));
        }
        let mut syn = t_args("craft.exalt.syn", &[("pre", &pre_s), ("suf", &suf_s)]);
        if analysis.unknown_side_count > 0 {
            let unk_s = analysis.unknown_side_count.to_string();
            syn.push_str(&t_args("craft.exalt.syn_unk", &[("unk", &unk_s)]));
        }
        recs.push(make_rec(
            step,
            "expand",
            t("craft.phase.fill_slots"),
            "Exalted Orb",
            &price_map,
            open_cnt,
            "safe",
            "budget",
            t("craft.tag.currency"),
            t_args("craft.exalt.title", &[("open", &open_s)]),
            why,
            String::new(),
            syn,
        ));
        step += 1;

        let g_qty = open_cnt.min(2);
        let mut g_note = t("craft.g_exalt.why");
        if eff_lvl > 0 && eff_lvl < 35 {
            let ls = eff_lvl.to_string();
            g_note.push_str(&t_args("craft.g_exalt.why_low", &[("lvl", &ls)]));
        }
        let gq_s = g_qty.to_string();
        recs.push(make_rec(
            step,
            "expand",
            t("craft.phase.mid_exalt"),
            "Greater Exalted Orb",
            &price_map,
            g_qty,
            "safe",
            "mid",
            t("craft.tag.tiered_orb"),
            t_args("craft.g_exalt.title", &[("qty", &gq_s)]),
            g_note,
            String::new(),
            t("craft.g_exalt.syn"),
        ));
        step += 1;

        recs.push(make_rec(
            step,
            "expand",
            t("craft.phase.endgame_exalt"),
            "Perfect Exalted Orb",
            &price_map,
            1,
            "safe",
            "endgame",
            t("craft.tag.tiered_orb"),
            t("craft.p_exalt.title"),
            t("craft.p_exalt.why"),
            t("craft.p_exalt.warn"),
            String::new(),
        ));
        step += 1;

        if open_cnt >= 2 {
            recs.push(make_rec(
                step,
                "expand",
                t("craft.phase.omen_synergy"),
                "Omen of Greater Exaltation",
                &price_map,
                1,
                "safe",
                "mid",
                t("craft.tag.ritual_omen"),
                t("craft.omen_g.title"),
                t("craft.omen_g.why"),
                String::new(),
                String::new(),
            ));
            step += 1;
        }

        if analysis.prefix_count < 3 && matches!(eff_goal, "phys_dps" | "ele_dps" | "caster") {
            recs.push(make_rec(
                step,
                "expand",
                t("craft.phase.omen_target"),
                "Omen of Sinistral Exaltation",
                &price_map,
                1,
                "safe",
                "mid",
                t("craft.tag.ritual_omen"),
                t("craft.omen_sin.title"),
                t("craft.omen_sin.why"),
                String::new(),
                String::new(),
            ));
            step += 1;
        } else if analysis.suffix_count < 3 {
            recs.push(make_rec(
                step,
                "expand",
                t("craft.phase.omen_target"),
                "Omen of Dextral Exaltation",
                &price_map,
                1,
                "safe",
                "mid",
                t("craft.tag.ritual_omen"),
                t("craft.omen_dex.title"),
                t("craft.omen_dex.why"),
                String::new(),
                String::new(),
            ));
            step += 1;
        }

        if matches!(item.item_class.as_str(), "Rings" | "Amulets") {
            recs.push(make_rec(
                step,
                "expand",
                t("craft.phase.cat_omen"),
                "Omen of Catalysing Exaltation",
                &price_map,
                1,
                "safe",
                "mid",
                t("craft.tag.ritual_omen"),
                t("craft.omen_cat.title"),
                t("craft.omen_cat.why"),
                String::new(),
                String::new(),
            ));
            step += 1;
        }
    }

    // Step G: Abyss / Desecration.
    if item.rarity == "Rare" && !analysis.has_desecrated {
        let (bone_name, mut bone_why) = pick_abyss_bone(&analysis);
        if !bone_name.is_empty() {
            if analysis.open_affixes == 0 {
                bone_why.push_str(&t("craft.bone.full_warn"));
            }
            recs.push(make_rec(
                step,
                "abyss",
                t("craft.phase.abyss_craft"),
                &bone_name,
                &price_map,
                1,
                if analysis.open_affixes > 0 {
                    "safe"
                } else {
                    "medium"
                },
                "budget",
                t("craft.tag.abyss_bone"),
                t_args("craft.bone.title", &[("bone", &bone_name)]),
                bone_why,
                if analysis.open_affixes == 0 {
                    t("craft.bone.warn")
                } else {
                    String::new()
                },
                t("craft.bone.syn"),
            ));
            step += 1;

            if matches!(
                analysis.item_category.as_str(),
                "martial_weapon" | "caster_weapon" | "jewellery"
            ) && matches!(eff_goal, "phys_dps" | "ele_dps")
            {
                recs.push(make_rec(
                    step,
                    "abyss",
                    t("craft.phase.abyss_faction"),
                    "Omen of the Liege",
                    &price_map,
                    1,
                    "safe",
                    "budget",
                    t("craft.tag.abyss_omen"),
                    t("craft.liege.title"),
                    t("craft.liege.why"),
                    String::new(),
                    String::new(),
                ));
                step += 1;
            }

            recs.push(make_rec(
                step,
                "abyss",
                t("craft.phase.abyss_dir"),
                "Omen of Sinistral Necromancy",
                &price_map,
                1,
                "safe",
                "endgame",
                t("craft.tag.abyss_omen"),
                t("craft.necro.title"),
                t("craft.necro.why"),
                t("craft.necro.warn"),
                String::new(),
            ));
            step += 1;
        }
    } else if item.rarity == "Rare" && analysis.has_desecrated {
        recs.push(make_rec(
            step,
            "abyss",
            t("craft.phase.desec_rescue"),
            "Omen of Light",
            &price_map,
            1,
            "safe",
            "endgame",
            t("craft.tag.abyss_omen"),
            t("craft.light.title"),
            if analysis.unrevealed_desecrated {
                t("craft.light.why_unrev")
            } else {
                t("craft.light.why_rev")
            },
            t("craft.light.warn"),
            String::new(),
        ));
        step += 1;
    }

    // Step H: Perfect Essence targets.
    if item.rarity == "Rare" && !analysis.has_crafted {
        for (e_name, e_title, e_why) in pick_perfect_essence(&analysis, eff_goal)
            .into_iter()
            .take(2)
        {
            recs.push(make_rec(
                step,
                "target",
                t("craft.phase.target_ess"),
                e_name,
                &price_map,
                1,
                "high",
                if e_name.contains("Battle") {
                    "endgame"
                } else {
                    "mid"
                },
                t("craft.tag.perf_ess"),
                format!("{e_name} — {e_title}"),
                e_why,
                t("craft.ess.warn"),
                t("craft.ess.syn"),
            ));
            step += 1;
        }
    }

    // Step I: Reroll / Rescue options.
    if item.rarity == "Rare" {
        recs.push(make_rec(
            step,
            "reroll",
            t("craft.phase.risky_swap"),
            "Chaos Orb",
            &price_map,
            1,
            "high",
            "mid",
            t("craft.tag.currency"),
            t("craft.chaos.title"),
            t("craft.chaos.why"),
            format!("⚠ DESTRUCTIVE: {}", t("craft.chaos.warn")),
            t("craft.chaos.syn"),
        ));
        step += 1;

        recs.push(make_rec(
            step,
            "reroll",
            t("craft.phase.target_annul"),
            "Orb of Annulment",
            &price_map,
            1,
            "high",
            "mid",
            t("craft.tag.currency"),
            "Orb of Annulment (raw — high risk)".to_string(),
            "Opens a modifier slot by removing 1 modifier.".to_string(),
            "⚠ DESTRUCTIVE: Removes a random modifier — may delete a T1/key mod! Pair with an Annulment Omen (e.g. Omen of Light for Desecrated) when possible.".to_string(),
            String::new(),
        ));
        step += 1;

        recs.push(make_rec(
            step,
            "reroll",
            t("craft.phase.target_annul"),
            "Omen of Whittling",
            &price_map,
            1,
            "medium",
            "endgame",
            t("craft.tag.ritual_omen"),
            t("craft.whit.title"),
            t("craft.whit.why"),
            t("craft.whit.warn"),
            String::new(),
        ));
        step += 1;

        let fracturable_cnt = item
            .mods
            .iter()
            .filter(|m| matches!(m.origin, ModOrigin::Explicit | ModOrigin::Crafted))
            .count();
        if !analysis.has_fractured && fracturable_cnt >= 4 {
            recs.push(make_rec(
                step,
                "reroll",
                t("craft.phase.fracture"),
                "Fracturing Orb",
                &price_map,
                1,
                "high",
                "endgame",
                t("craft.tag.currency"),
                t("craft.frac.title"),
                t("craft.frac.why"),
                t("craft.frac.warn"),
                String::new(),
            ));
            step += 1;
        }
    }

    // Step J: Finishers (Vaal Infusers / Vaal Orb).
    if analysis.can_quality_socket && item.rarity == "Rare" {
        if eff_budget == "endgame" {
            let infuser = match analysis.item_category.as_str() {
                "martial_weapon" => Some("Vaal Blacksmith's Infuser"),
                "caster_weapon" => Some("Vaal Arcanist's Infuser"),
                "armour" | "shield" => Some("Vaal Armourer's Infuser"),
                "jewellery" => Some("Vaal Catalysing Infuser"),
                _ => None,
            };
            if let Some(inf) = infuser {
                recs.push(make_rec(
                    step,
                    "finish",
                    t("craft.phase.overcap"),
                    inf,
                    &price_map,
                    1,
                    "high",
                    "endgame",
                    t("craft.tag.vaal_qual"),
                    t_args("craft.inf.title", &[("infuser", inf)]),
                    t("craft.inf.why"),
                    t("craft.inf.warn"),
                    String::new(),
                ));
                step += 1;
            }
        }
        recs.push(make_rec(
            step,
            "finish",
            t("craft.phase.final_risky"),
            "Vaal Orb",
            &price_map,
            1,
            "high",
            "budget",
            t("craft.tag.corrupt"),
            t("craft.vaal.title_rare"),
            t("craft.vaal.why_rare"),
            format!("⚠ DESTRUCTIVE: {}", t("craft.vaal.warn_rare")),
            String::new(),
        ));
    }

    let safe_total = if eff_budget == "endgame" {
        recs.iter()
            .filter(|r| {
                r.risk == "safe"
                    && (r.budget_tier != "endgame"
                        || matches!(
                            r.currency_name.as_str(),
                            "Perfect Exalted Orb" | "Perfect Iron Rune"
                        ))
            })
            .map(|r| r.total_cost_ex.unwrap_or(0.0))
            .sum()
    } else {
        recs.iter()
            .filter(|r| r.risk == "safe" && r.budget_tier == "budget")
            .map(|r| r.total_cost_ex.unwrap_or(0.0))
            .sum()
    };

    let verdict = if analysis.unrevealed_desecrated {
        if analysis.open_affixes > 0 {
            let os = analysis.open_affixes.to_string();
            t_args("craft.verdict.desec_open", &[("open", &os)])
        } else {
            t("craft.verdict.desec_full")
        }
    } else if item.rarity == "Rare" && analysis.open_affixes > 0 {
        let os = analysis.open_affixes.to_string();
        let mut v = t_args("craft.verdict.rare_open", &[("open", &os)]);
        if !analysis.has_desecrated {
            v.push_str(&t("craft.verdict.rare_open_bone"));
        }
        v
    } else if item.rarity == "Rare" {
        t("craft.verdict.rare_full")
    } else if item.rarity == "Magic" {
        t("craft.verdict.magic")
    } else if item.rarity == "Normal" {
        t("craft.verdict.normal")
    } else {
        t("craft.verdict.default")
    };

    let ev_options = compute_craft_ev_options(
        item,
        quotes,
        Some(&resolved_rates),
        &resolved_league,
        eff_goal,
        hot_data_dir,
    );

    CraftPlanResult {
        plan: CoreCraftPlanResult {
            analysis,
            budget_mode: budget_mode.to_string(),
            goal: eff_goal.to_string(),
            league: resolved_league,
            rates: resolved_rates,
            verdict_headline: verdict,
            safe_total_ex: round_py(safe_total, 2),
            warnings,
            recommendations: recs,
        },
        ev_options,
        waystone_grade,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loads_craft_pools_json_and_excludes_homogenising_exaltation() {
        let pools = load_craft_pools(None);
        assert!(pools.get("item_pools").is_some());
        assert_eq!(pools.get("estimated").and_then(Value::as_bool), Some(true));
        let item = ParsedItem {
            item_class: "Bows".to_string(),
            rarity: "Rare".to_string(),
            base_type: "Gemini Bow".to_string(),
            item_level: Some(80),
            mods: vec![ItemMod {
                clean_text: "100% increased Physical Damage".to_string(),
                origin: ModOrigin::Explicit,
                ..Default::default()
            }],
            ..Default::default()
        };
        let plan = build_craft_plan(&item, "Standard", "auto", "auto", None, None, None);
        assert!(!plan
            .ev_options
            .iter()
            .any(|o| o.label.to_lowercase().contains("homogenis")));
        assert!(plan.ev_options.iter().all(|o| o.estimated));
    }

    #[test]
    fn enforces_waystone_4mod_nexus_rule_and_forgemark_ilvl35_warning() {
        let ws_3 = ParsedItem {
            item_class: "Waystones".to_string(),
            rarity: "Rare".to_string(),
            base_type: "Waystone (Tier 15)".to_string(),
            waystone_tier: Some(15),
            mods: vec![
                ItemMod {
                    clean_text: "20% increased Monster Pack Size".to_string(),
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                },
                ItemMod {
                    clean_text: "40% increased Item Rarity".to_string(),
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                },
                ItemMod {
                    clean_text: "15% increased Rare Monsters".to_string(),
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                },
            ],
            ..Default::default()
        };
        let plan_3 = build_craft_plan(&ws_3, "Standard", "auto", "auto", None, None, None);
        let wg3 = plan_3.waystone_grade.as_ref().unwrap();
        assert!(!wg3.nexus_ready);
        assert_eq!(wg3.action, "Exalt");
        assert!(plan_3
            .plan
            .warnings
            .iter()
            .any(|w| w.contains("NOT ready for a Corrupted Nexus")));

        let mut ws_4 = ws_3;
        ws_4.mods.push(ItemMod {
            clean_text: "Monsters deal 20% extra Fire Damage".to_string(),
            origin: ModOrigin::Explicit,
            ..Default::default()
        });
        let wg4 = grade_waystone_or_tablet(&ws_4).unwrap();
        assert!(wg4.nexus_ready);

        let low_sword = ParsedItem {
            item_class: "One Hand Swords".to_string(),
            rarity: "Rare".to_string(),
            base_type: "Broad Sword".to_string(),
            item_level: Some(35),
            req_level: Some(30),
            ..Default::default()
        };
        let low_plan = build_craft_plan(&low_sword, "Standard", "auto", "auto", None, None, None);
        assert!(low_plan
            .plan
            .warnings
            .iter()
            .any(|w| w.contains("Forgemark warning (iLv ≤ 35)")));

        assert_eq!(format_est_price(Some(12.5), true, "Est."), "Est. 12.5 Ex");
        assert_eq!(format_est_price(None, true, "?"), "?");
    }
}

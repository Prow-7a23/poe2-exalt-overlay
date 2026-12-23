//! Equipped gear upgrade finder with 21 slots (3 weapon sets), 29 sort modes,
//! 2H Parry dual-base merge, and custom affix/suffix search mode.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/upgrade_finder.py`.

use crate::build_profile::{evaluate_item_against_build, BuildProfile};
use chrono::Utc;
use once_cell::sync::Lazy;
use poe2_core::config::{get_config_dir, AppConfig};
use poe2_core::data_loader::atomic_write_text;
use poe2_core::i18n::{t, t_args};
use poe2_core::models::{
    CurrencyRates, ModOrigin, ParsedItem, TradeFilterRow, TradeListing, UpgradeCandidate,
    UpgradeSearchOptions, UpgradeSearchResult, UpgradeStatDelta,
};
use poe2_core::text::round_py;
use poe2_matcher::{
    is_armour_class, is_attack_weapon_class, is_weapon_class, normalize_mod_template, StatMatcher,
    TradeQueryOptions,
};
use poe2_parser::parse_item_text;
use poe2_trade::Trade2Client;
use regex::Regex;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::PathBuf;

/// All 21 equipment slots matching v1.47.0 `SLOT_ORDER` (including 3 weapon sets).
pub const SLOT_ORDER: &[&str] = &[
    "Silah (Ana El)",
    "İkinci El",
    "Kask",
    "Zırh",
    "Eldiven",
    "Çizme",
    "Kolye",
    "Kemer",
    "Yüzük 1",
    "Yüzük 2",
    "Mücevher",
    "Diğer Ekipman",
    "Silah II (Ana El)",
    "İkinci El II",
    "Silah III (Ana El)",
    "İkinci El III",
    "Can Şişesi",
    "Mana Şişesi",
    "Tılsım 1",
    "Tılsım 2",
    "Tılsım 3",
];

/// Supported sort modes (29 total).
pub const SORT_MODES: &[&str] = &[
    "best_in_budget",
    "power_desc",
    "price_asc",
    "price_desc",
    "cheapest_upgrade",
    "value_ratio",
    "ilvl_desc",
    "newest",
    "dps_desc",
    "pdps_desc",
    "edps_desc",
    "aps_desc",
    "crit_desc",
    "spell_desc",
    "cast_desc",
    "skill_desc",
    "def_desc",
    "ar_desc",
    "ev_desc",
    "es_desc",
    "block_desc",
    "life_desc",
    "res_desc",
    "chaos_res_desc",
    "spirit_desc",
    "attr_desc",
    "move_desc",
    "sockets_desc",
    "req_lvl_asc",
];

const OFFHAND_CLASSES: &[&str] = &[
    "Shields",
    "Targes",
    "Tower Shields",
    "Crest Shields",
    "Foci",
    "Bucklers",
    "Quivers",
];

const CASTER_WEAPON_CLASSES: &[&str] = &["Wands", "Sceptres", "Staves"];

const OFFHAND_EXCLUDED_WEAPONS: &[&str] = &[
    "Bows",
    "Crossbows",
    "Staves",
    "Quarterstaves",
    "Two Hand Swords",
    "Two Hand Axes",
    "Two Hand Maces",
    "Talismans",
    "Traps",
    "All Weapons",
    "Two Hand Melee",
];

const PARRY_2H_BASES: &[&str] = &["Balanced Longsword", "Flourished Longsword"];

static MOVEMENT_SPEED_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)(\d+(?:\.\d+)?)%\s+increased\s+Movement\s+Speed")
        .expect("valid MOVEMENT_SPEED_RE")
});
static SKILL_LEVEL_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\+?(\d+)\s+to\s+Level\s+of\s+all.*Skills").expect("valid SKILL_LEVEL_RE")
});
static SPELL_DMG_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)(\d+(?:\.\d+)?)%\s+increased\s+Spell\s+Damage").expect("valid SPELL_DMG_RE")
});
static CAST_SPD_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)(\d+(?:\.\d+)?)%\s+increased\s+Cast\s+Speed").expect("valid CAST_SPD_RE")
});
static CHAOS_RES_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)([+-]?\d+(?:\.\d+)?)%\s+to\s+Chaos\s+Resistance").expect("valid CHAOS_RES_RE")
});
static RES_OR_LIFE_MOD_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)to (Fire|Cold|Lightning) Resistance|to maximum Life")
        .expect("valid RES_OR_LIFE_MOD_RE")
});

/// Normalize English shorthand weapon-set slot aliases (`weapon1..3`, `offhand1..3`)
/// onto canonical v1.47.0 slot names.
pub fn normalize_slot_alias(slot: &str) -> &str {
    match slot.trim() {
        "weapon1" => "Silah (Ana El)",
        "offhand1" => "İkinci El",
        "weapon2" => "Silah II (Ana El)",
        "offhand2" => "İkinci El II",
        "weapon3" => "Silah III (Ana El)",
        "offhand3" => "İkinci El III",
        other => other,
    }
}

/// Map a slot name to its allowed PoE 2 item classes.
pub fn slot_item_classes(slot: &str) -> &'static [&'static str] {
    match normalize_slot_alias(slot) {
        "Silah (Ana El)" | "Silah II (Ana El)" | "Silah III (Ana El)" => &[
            "All Weapons",
            "Two Hand Melee",
            "One Hand Weapons",
            "One Hand Melee",
            "Two Hand Swords",
            "One Hand Swords",
            "Bows",
            "Crossbows",
            "Spears",
            "Quarterstaves",
            "Two Hand Maces",
            "One Hand Maces",
            "Two Hand Axes",
            "One Hand Axes",
            "Wands",
            "Sceptres",
            "Staves",
            "Claws",
            "Daggers",
            "Flails",
            "Talismans",
            "Traps",
        ],
        "İkinci El" | "İkinci El II" | "İkinci El III" => &[
            "Shields",
            "Bucklers",
            "Targes",
            "Tower Shields",
            "Crest Shields",
            "Foci",
            "Quivers",
            "One Hand Weapons",
            "One Hand Swords",
            "One Hand Axes",
            "One Hand Maces",
            "Daggers",
            "Claws",
            "Wands",
            "Sceptres",
        ],
        "Kask" => &["Helmets"],
        "Zırh" => &["Body Armours"],
        "Eldiven" => &["Gloves"],
        "Çizme" => &["Boots"],
        "Kolye" => &["Amulets"],
        "Yüzük 1" | "Yüzük 2" => &["Rings"],
        "Kemer" => &["Belts"],
        "Can Şişesi" => &["Life Flasks"],
        "Mana Şişesi" => &["Mana Flasks"],
        "Tılsım 1" | "Tılsım 2" | "Tılsım 3" => &["Charms"],
        "Mücevher" => &["Jewels"],
        "Diğer Ekipman" => &[
            "All Weapons",
            "All Armour",
            "All Accessories",
            "Jewels",
            "Flasks",
        ],
        _ => &[],
    }
}

fn class_to_default_slot(item_class: &str) -> &'static str {
    match item_class {
        "Helmets" => "Kask",
        "Body Armours" => "Zırh",
        "Gloves" => "Eldiven",
        "Boots" => "Çizme",
        "Amulets" => "Kolye",
        "Belts" => "Kemer",
        "Shields" | "Targes" | "Tower Shields" | "Crest Shields" | "Foci" | "Bucklers"
        | "Quivers" => "İkinci El",
        "Life Flasks" => "Can Şişesi",
        "Mana Flasks" => "Mana Şişesi",
        "Jewels" => "Mücevher",
        _ => "Diğer Ekipman",
    }
}

pub fn upgrade_verdict_label(verdict: &str) -> String {
    let key = format!("upg.verdict.{verdict}");
    let res = t(&key);
    if res == key {
        verdict.to_string()
    } else {
        res
    }
}

/// Check whether `item` is compatible with equipment `slot`.
pub fn is_slot_compatible(item: &ParsedItem, slot: &str) -> bool {
    let norm = normalize_slot_alias(slot);
    if norm.is_empty() {
        return false;
    }
    let cls = item.item_class.as_str();
    match norm {
        "Silah (Ana El)" | "Silah II (Ana El)" | "Silah III (Ana El)" => is_weapon_class(cls),
        "İkinci El" | "İkinci El II" | "İkinci El III" => {
            OFFHAND_CLASSES.contains(&cls)
                || (is_weapon_class(cls) && !OFFHAND_EXCLUDED_WEAPONS.contains(&cls))
        }
        "Yüzük 1" | "Yüzük 2" => cls == "Rings",
        "Tılsım 1" | "Tılsım 2" | "Tılsım 3" => cls == "Charms",
        "Diğer Ekipman" => true,
        other => slot_item_classes(other).contains(&cls),
    }
}

fn pick_ordered_slot<'a>(
    item_title: &str,
    existing_titles: Option<&HashMap<String, String>>,
    candidates: &[&'a str],
) -> &'a str {
    let Some(existing) = existing_titles else {
        return candidates[0];
    };
    for &slot in candidates {
        match existing.get(slot) {
            None => return slot,
            Some(t) if t.is_empty() || t == item_title => return slot,
            _ => {}
        }
    }
    candidates[0]
}

/// Infer the best equipment slot for `item` respecting `preferred_weapon_set` (`1 | 2 | 3`).
pub fn infer_gear_slot(
    item: &ParsedItem,
    existing_titles: Option<&HashMap<String, String>>,
    preferred_weapon_set: i32,
) -> String {
    let cls = item.item_class.as_str();
    let title = item.display_title();
    if is_weapon_class(cls) {
        let candidates: [&str; 3] = match preferred_weapon_set {
            2 => ["Silah II (Ana El)", "Silah (Ana El)", "Silah III (Ana El)"],
            3 => ["Silah III (Ana El)", "Silah (Ana El)", "Silah II (Ana El)"],
            _ => ["Silah (Ana El)", "Silah II (Ana El)", "Silah III (Ana El)"],
        };
        return pick_ordered_slot(&title, existing_titles, &candidates).to_string();
    }
    if OFFHAND_CLASSES.contains(&cls) {
        let candidates: [&str; 3] = match preferred_weapon_set {
            2 => ["İkinci El II", "İkinci El", "İkinci El III"],
            3 => ["İkinci El III", "İkinci El", "İkinci El II"],
            _ => ["İkinci El", "İkinci El II", "İkinci El III"],
        };
        return pick_ordered_slot(&title, existing_titles, &candidates).to_string();
    }
    if cls == "Rings" {
        return pick_ordered_slot(&title, existing_titles, &["Yüzük 1", "Yüzük 2"]).to_string();
    }
    if cls == "Charms" {
        return pick_ordered_slot(
            &title,
            existing_titles,
            &["Tılsım 1", "Tılsım 2", "Tılsım 3"],
        )
        .to_string();
    }
    class_to_default_slot(cls).to_string()
}

/// Short summary string for the equipped gear slot list.
pub fn summarize_equipped_item(item: &ParsedItem) -> String {
    let mut parts: Vec<String> = Vec::new();
    if let Some(w) = &item.weapon {
        if w.total_dps > 0.0 {
            parts.push(format!("{:.0} DPS", w.total_dps));
        }
    } else if let Some(a) = &item.armour {
        if a.energy_shield > 0.0 {
            parts.push(format!("ES {}", a.energy_shield as i64));
        }
        if a.armour > 0.0 {
            parts.push(format!("AR {}", a.armour as i64));
        }
        if a.evasion > 0.0 {
            parts.push(format!("EV {}", a.evasion as i64));
        }
        if a.spirit > 0.0 {
            parts.push(format!("Spr {}", a.spirit as i64));
        }
    }
    let life = item.pseudo_totals.get("total_life").copied().unwrap_or(0.0);
    let res = item
        .pseudo_totals
        .get("total_ele_res")
        .copied()
        .unwrap_or(0.0);
    if life > 0.0 {
        let val = (life as i64).to_string();
        parts.push(t_args("upg.summary.life", &[("val", &val)]));
    }
    if res > 0.0 {
        let val = (res as i64).to_string();
        parts.push(t_args("upg.summary.res", &[("val", &val)]));
    }
    if let Some(lvl) = item.req_level {
        if lvl > 0 {
            parts.push(format!("Lv{lvl}"));
        }
    }
    if !parts.is_empty() {
        parts.into_iter().take(3).collect::<Vec<_>>().join(" · ")
    } else if !item.rarity.is_empty() {
        item.rarity.clone()
    } else {
        item.item_class.clone()
    }
}

/// Persistent atomic JSON store for the player's equipped gear (21 slots, 3 weapon sets).
#[derive(Debug, Clone)]
pub struct EquippedGearStore {
    pub path: PathBuf,
}

impl EquippedGearStore {
    pub fn new(path: Option<PathBuf>) -> Self {
        Self {
            path: path.unwrap_or_else(|| get_config_dir().join("equipped_gear.json")),
        }
    }

    fn read_raw(&self) -> Map<String, Value> {
        if !self.path.exists() {
            return Map::new();
        }
        let Ok(raw) = std::fs::read_to_string(&self.path) else {
            return Map::new();
        };
        match serde_json::from_str::<Value>(&raw) {
            Ok(Value::Object(m)) => m,
            _ => Map::new(),
        }
    }

    fn write_raw(&self, payload: &Map<String, Value>) -> std::io::Result<()> {
        let content = serde_json::to_string_pretty(&Value::Object(payload.clone()))
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
        atomic_write_text(&self.path, &content)
    }

    /// Load all persisted slots ordered by `SLOT_ORDER`.
    pub fn load_all(&self) -> BTreeMap<String, ParsedItem> {
        let raw = self.read_raw();
        let mut out = BTreeMap::new();
        for (slot, rec) in raw {
            let Some(raw_text) = rec
                .as_object()
                .and_then(|o| o.get("raw_text"))
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty())
            else {
                continue;
            };
            if let Ok(parsed) = parse_item_text(raw_text) {
                out.insert(slot, parsed);
            }
        }
        out
    }

    /// Load all persisted slots preserving `SLOT_ORDER` first, then any custom keys.
    pub fn load_all_ordered(&self) -> Vec<(String, ParsedItem)> {
        let map = self.load_all();
        let mut ordered = Vec::with_capacity(map.len());
        let mut seen = HashSet::new();
        for &slot in SLOT_ORDER {
            if let Some(item) = map.get(slot) {
                ordered.push((slot.to_string(), item.clone()));
                seen.insert(slot.to_string());
            }
        }
        for (k, v) in map {
            if !seen.contains(&k) {
                ordered.push((k, v));
            }
        }
        ordered
    }

    /// Save `item` into `slot` (supporting `weapon1..3`/`offhand1..3` aliases) atomically.
    pub fn save_item(
        &self,
        item: &ParsedItem,
        slot: Option<&str>,
        preferred_weapon_set: i32,
    ) -> std::io::Result<String> {
        let mut raw = self.read_raw();
        let existing_titles: HashMap<String, String> = raw
            .iter()
            .map(|(k, v)| {
                let t = v
                    .as_object()
                    .and_then(|o| o.get("title"))
                    .and_then(Value::as_str)
                    .unwrap_or("");
                (k.clone(), t.to_string())
            })
            .collect();

        let target_slot = match slot.map(normalize_slot_alias) {
            Some(s) if is_slot_compatible(item, s) => s.to_string(),
            _ => infer_gear_slot(item, Some(&existing_titles), preferred_weapon_set),
        };

        raw.insert(
            target_slot.clone(),
            json!({
                "title": item.display_title(),
                "item_class": item.item_class,
                "raw_text": item.raw_text,
                "updated_at": Utc::now().to_rfc3339_opts(chrono::SecondsFormat::Secs, true),
            }),
        );
        self.write_raw(&raw)?;
        Ok(target_slot)
    }

    /// Remove an equipped slot atomically (accepting `weapon1..3`/`offhand1..3` aliases).
    pub fn remove_slot(&self, slot: &str) -> std::io::Result<()> {
        let mut raw = self.read_raw();
        let norm = normalize_slot_alias(slot);
        if raw.remove(norm).is_some() || raw.remove(slot).is_some() {
            self.write_raw(&raw)?;
        }
        Ok(())
    }
}

/// Extract numeric comparison metrics for an item.
pub fn extract_item_metrics(item: &ParsedItem) -> HashMap<&'static str, f64> {
    let armour = item.armour.as_ref().map(|a| a.armour).unwrap_or(0.0);
    let evasion = item.armour.as_ref().map(|a| a.evasion).unwrap_or(0.0);
    let es = item.armour.as_ref().map(|a| a.energy_shield).unwrap_or(0.0);

    let mut move_spd = 0.0;
    let mut skill_lv = 0.0;
    let mut spell_dmg = 0.0;
    let mut cast_spd = 0.0;
    let mut chaos_res = 0.0;

    for mod_entry in &item.mods {
        let txt = &mod_entry.clean_text;
        if let Some(c) = MOVEMENT_SPEED_RE.captures(txt) {
            move_spd += c[1].parse::<f64>().unwrap_or(0.0);
        }
        if let Some(c) = SKILL_LEVEL_RE.captures(txt) {
            skill_lv += c[1].parse::<f64>().unwrap_or(0.0);
        }
        if let Some(c) = SPELL_DMG_RE.captures(txt) {
            spell_dmg += c[1].parse::<f64>().unwrap_or(0.0);
        }
        if let Some(c) = CAST_SPD_RE.captures(txt) {
            cast_spd += c[1].parse::<f64>().unwrap_or(0.0);
        }
        if let Some(c) = CHAOS_RES_RE.captures(txt) {
            chaos_res += c[1].parse::<f64>().unwrap_or(0.0);
        }
    }

    if let Some(&tot_ch) = item.pseudo_totals.get("total_chaos_res") {
        chaos_res = tot_ch;
    }

    let mut m = HashMap::with_capacity(25);
    m.insert(
        "dps",
        item.weapon.as_ref().map(|w| w.total_dps).unwrap_or(0.0),
    );
    m.insert(
        "pdps",
        item.weapon.as_ref().map(|w| w.phys_dps).unwrap_or(0.0),
    );
    m.insert(
        "edps",
        item.weapon.as_ref().map(|w| w.ele_dps).unwrap_or(0.0),
    );
    m.insert("aps", item.weapon.as_ref().map(|w| w.aps).unwrap_or(0.0));
    m.insert(
        "crit",
        item.weapon.as_ref().map(|w| w.crit_chance).unwrap_or(0.0),
    );
    m.insert("armour", armour);
    m.insert("evasion", evasion);
    m.insert("energy_shield", es);
    m.insert("total_def", round_py(armour + evasion + (es * 2.5), 1));
    m.insert(
        "block",
        item.armour.as_ref().map(|a| a.block_chance).unwrap_or(0.0),
    );
    m.insert(
        "spirit",
        item.armour.as_ref().map(|a| a.spirit).unwrap_or(0.0),
    );
    m.insert(
        "life",
        item.pseudo_totals.get("total_life").copied().unwrap_or(0.0),
    );
    m.insert(
        "ele_res",
        item.pseudo_totals
            .get("total_ele_res")
            .copied()
            .unwrap_or(0.0),
    );
    m.insert(
        "all_res",
        item.pseudo_totals
            .get("total_all_res")
            .copied()
            .unwrap_or(0.0),
    );
    m.insert("chaos_res", round_py(chaos_res, 1));
    m.insert(
        "attributes",
        item.pseudo_totals
            .get("total_attributes")
            .copied()
            .unwrap_or(0.0),
    );
    m.insert("move_speed", round_py(move_spd, 1));
    m.insert("skill_levels", round_py(skill_lv, 1));
    m.insert("spell_damage", round_py(spell_dmg, 1));
    m.insert("cast_speed", round_py(cast_spd, 1));
    m.insert("sockets", item.rune_sockets as f64);
    m.insert("req_level", item.req_level.unwrap_or(0) as f64);
    m.insert("req_str", item.req_str.unwrap_or(0) as f64);
    m.insert("req_dex", item.req_dex.unwrap_or(0) as f64);
    m.insert("req_int", item.req_int.unwrap_or(0) as f64);
    m
}

/// Composite power heuristic shared with `item_grader`.
pub fn composite_power_score(m: &HashMap<&'static str, f64>) -> f64 {
    let g = |k: &'static str| m.get(k).copied().unwrap_or(0.0);
    round_py(
        (g("skill_levels") * 45.0)
            + (g("spirit") * 1.6)
            + (g("spell_damage") * 1.2)
            + (g("cast_speed") * 3.0)
            + (g("move_speed") * 2.5)
            + (g("life") * 0.8)
            + (g("ele_res") * 1.0)
            + (g("attributes") * 0.5)
            + (g("dps") * 0.6)
            + (g("total_def") * 0.15),
        1,
    )
}

fn metric_sort_key(sort_mode: &str) -> Option<(&'static str, bool)> {
    Some(match sort_mode {
        "dps_desc" => ("dps", true),
        "pdps_desc" => ("pdps", true),
        "edps_desc" => ("edps", true),
        "aps_desc" => ("aps", true),
        "crit_desc" => ("crit", true),
        "spell_desc" => ("spell_damage", true),
        "cast_desc" => ("cast_speed", true),
        "skill_desc" => ("skill_levels", true),
        "def_desc" => ("total_def", true),
        "ar_desc" => ("armour", true),
        "ev_desc" => ("evasion", true),
        "es_desc" => ("energy_shield", true),
        "block_desc" => ("block", true),
        "life_desc" => ("life", true),
        "res_desc" => ("ele_res", true),
        "chaos_res_desc" => ("chaos_res", true),
        "spirit_desc" => ("spirit", true),
        "attr_desc" => ("attributes", true),
        "move_desc" => ("move_speed", true),
        "sockets_desc" => ("sockets", true),
        "req_lvl_asc" => ("req_level", false),
        _ => return None,
    })
}

/// Map UI `sort_mode` to a guaranteed-valid PoE 2 Trade2 API sort map.
pub fn resolve_sort_order(sort_mode: &str, target_class: &str) -> BTreeMap<String, String> {
    let mut map = BTreeMap::new();
    match sort_mode {
        "dps_desc" if is_attack_weapon_class(target_class) => {
            map.insert("dps".to_string(), "desc".to_string());
        }
        "pdps_desc" if is_attack_weapon_class(target_class) => {
            map.insert("pdps".to_string(), "desc".to_string());
        }
        "edps_desc" if is_attack_weapon_class(target_class) => {
            map.insert("edps".to_string(), "desc".to_string());
        }
        "dps_desc" | "pdps_desc" | "edps_desc" => {
            map.insert("price".to_string(), "asc".to_string());
        }
        "price_asc" | "cheapest_upgrade" | "value_ratio" | "ilvl_desc" | "req_lvl_asc" => {
            map.insert("price".to_string(), "asc".to_string());
        }
        "newest" => {
            map.insert("indexed".to_string(), "desc".to_string());
        }
        _ => {
            map.insert("price".to_string(), "desc".to_string());
        }
    }
    map
}

/// Sort `UpgradeCandidate` entries deterministically across all 29 sort modes.
pub fn sort_candidates(candidates: &mut [UpgradeCandidate], sort_mode: &str, is_custom: bool) {
    match sort_mode {
        "price_asc" => candidates.sort_by(|a, b| {
            a.listing
                .exalted_value
                .total_cmp(&b.listing.exalted_value)
                .then_with(|| b.score.total_cmp(&a.score))
        }),
        "price_desc" => candidates.sort_by(|a, b| {
            b.listing
                .exalted_value
                .total_cmp(&a.listing.exalted_value)
                .then_with(|| b.score.total_cmp(&a.score))
        }),
        "cheapest_upgrade" => {
            if is_custom {
                candidates.sort_by(|a, b| {
                    a.listing
                        .exalted_value
                        .total_cmp(&b.listing.exalted_value)
                        .then_with(|| b.candidate_primary.total_cmp(&a.candidate_primary))
                });
            } else {
                candidates.sort_by(|a, b| {
                    let ga = if a.primary_gain_pct.unwrap_or(0.0) >= 0.0 {
                        0
                    } else {
                        1
                    };
                    let gb = if b.primary_gain_pct.unwrap_or(0.0) >= 0.0 {
                        0
                    } else {
                        1
                    };
                    ga.cmp(&gb)
                        .then_with(|| a.listing.exalted_value.total_cmp(&b.listing.exalted_value))
                        .then_with(|| b.score.total_cmp(&a.score))
                });
            }
        }
        "newest" => candidates.sort_by(|a, b| b.listing.indexed.cmp(&a.listing.indexed)),
        "ilvl_desc" => candidates.sort_by(|a, b| {
            let la = a.item.item_level.or(a.listing.item_level).unwrap_or(0);
            let lb = b.item.item_level.or(b.listing.item_level).unwrap_or(0);
            lb.cmp(&la)
                .then_with(|| b.score.total_cmp(&a.score))
                .then_with(|| a.listing.exalted_value.total_cmp(&b.listing.exalted_value))
        }),
        "value_ratio" => candidates.sort_by(|a, b| {
            let key = |c: &UpgradeCandidate| {
                let price = c.listing.exalted_value.max(0.05);
                let base = if is_custom && c.candidate_primary > 0.0 {
                    c.candidate_primary
                } else {
                    c.score.max(0.0)
                };
                (base / price, base, price)
            };
            let ka = key(a);
            let kb = key(b);
            kb.0.total_cmp(&ka.0)
                .then_with(|| kb.1.total_cmp(&ka.1))
                .then_with(|| ka.2.total_cmp(&kb.2))
        }),
        other => {
            if let Some((m_key, descending)) = metric_sort_key(other) {
                candidates.sort_by(|a, b| {
                    let va = extract_item_metrics(&a.item)
                        .get(m_key)
                        .copied()
                        .unwrap_or(0.0);
                    let vb = extract_item_metrics(&b.item)
                        .get(m_key)
                        .copied()
                        .unwrap_or(0.0);
                    if descending {
                        vb.total_cmp(&va)
                            .then_with(|| b.score.total_cmp(&a.score))
                            .then_with(|| {
                                a.listing.exalted_value.total_cmp(&b.listing.exalted_value)
                            })
                    } else {
                        let za = if va <= 0.0 { 1 } else { 0 };
                        let zb = if vb <= 0.0 { 1 } else { 0 };
                        za.cmp(&zb)
                            .then_with(|| va.total_cmp(&vb))
                            .then_with(|| b.score.total_cmp(&a.score))
                            .then_with(|| {
                                a.listing.exalted_value.total_cmp(&b.listing.exalted_value)
                            })
                    }
                });
            } else if is_custom && matches!(other, "power_desc" | "best_in_budget") {
                candidates.sort_by(|a, b| {
                    b.candidate_primary
                        .total_cmp(&a.candidate_primary)
                        .then_with(|| b.score.total_cmp(&a.score))
                        .then_with(|| a.listing.exalted_value.total_cmp(&b.listing.exalted_value))
                });
            } else {
                candidates.sort_by(|a, b| {
                    b.score
                        .total_cmp(&a.score)
                        .then_with(|| a.listing.exalted_value.total_cmp(&b.listing.exalted_value))
                });
            }
        }
    }
}

/// Detect whether a 2H Sword Parry search should fan out across both `Balanced Longsword`
/// and `Flourished Longsword` bases and merge results.
pub fn should_use_2h_parry_multi(
    target_class: &str,
    filter_rows: &[TradeFilterRow],
    options: &UpgradeSearchOptions,
) -> bool {
    target_class == "Two Hand Swords"
        && options.name_query.trim().is_empty()
        && !options.same_base_only
        && filter_rows.iter().any(|r| {
            r.enabled
                && r.filter_kind.as_deref() == Some("intrinsic_skill")
                && r.label.trim().to_lowercase() == "grants skill: parry"
        })
        && options.max_level.is_none_or(|lv| lv >= 79)
}

/// Deduplicate listings merged from the two 2H Parry bases preserving order.
pub fn merge_2h_parry_listings(batches: &[Vec<TradeListing>]) -> Vec<TradeListing> {
    let mut merged = Vec::new();
    let mut seen = HashSet::new();
    for batch in batches {
        for lst in batch {
            if seen.insert(lst.listing_id.clone()) {
                merged.push(lst.clone());
            }
        }
    }
    merged
}

/// Compare a single candidate listing against the currently equipped item.
pub fn compare_candidate(
    current: &ParsedItem,
    listing: TradeListing,
    primary_metric: &str,
    build_profile: Option<&BuildProfile>,
    keep_caps_and_reqs: bool,
) -> UpgradeCandidate {
    let cand = listing.parsed_item.clone().unwrap_or_else(|| ParsedItem {
        raw_text: listing.item_name.clone(),
        name: listing.item_name.clone(),
        ..Default::default()
    });
    let m_cur = extract_item_metrics(current);
    let m_cand = extract_item_metrics(&cand);
    let g = |m: &HashMap<&'static str, f64>, k: &str| m.get(k).copied().unwrap_or(0.0);

    let is_caster = CASTER_WEAPON_CLASSES.contains(&current.item_class.as_str());
    let is_atk = !is_caster
        && (is_attack_weapon_class(&current.item_class)
            || (g(&m_cur, "dps") > 0.0 && g(&m_cur, "total_def") <= 0.0));

    let (p_label, cur_p, cand_p) = if matches!(primary_metric, "dps" | "pdps" | "edps") {
        (
            t(&format!("upg.metric.{primary_metric}")),
            g(&m_cur, primary_metric),
            g(&m_cand, primary_metric),
        )
    } else if is_atk && primary_metric == "auto" && g(&m_cur, "dps") > 0.0 {
        (t("upg.metric.dps"), g(&m_cur, "dps"), g(&m_cand, "dps"))
    } else if primary_metric == "defence"
        || (g(&m_cur, "total_def") > 0.0 && primary_metric == "auto")
    {
        let (key, lbl) = if g(&m_cur, "energy_shield") > 0.0
            && g(&m_cur, "armour") == 0.0
            && g(&m_cur, "evasion") == 0.0
        {
            ("energy_shield", "Energy Shield".to_string())
        } else if g(&m_cur, "armour") > 0.0
            && g(&m_cur, "evasion") == 0.0
            && g(&m_cur, "energy_shield") == 0.0
        {
            ("armour", "Armour".to_string())
        } else if g(&m_cur, "evasion") > 0.0
            && g(&m_cur, "armour") == 0.0
            && g(&m_cur, "energy_shield") == 0.0
        {
            ("evasion", "Evasion".to_string())
        } else {
            ("total_def", t("upg.metric.total_def"))
        };
        (lbl, g(&m_cur, key), g(&m_cand, key))
    } else {
        (
            t("upg.metric.power_score"),
            composite_power_score(&m_cur),
            composite_power_score(&m_cand),
        )
    };

    let gain_pct = if cur_p > 0.0 {
        Some(round_py(((cand_p - cur_p) / cur_p) * 100.0, 1))
    } else {
        None
    };

    let tracked: &[(&str, String, &str, usize)] = &[
        ("dps", t("upg.metric.dps"), "", 1),
        ("pdps", t("upg.metric.pdps"), "", 1),
        ("edps", t("upg.metric.edps"), "", 1),
        ("aps", t("upg.stat.aps"), "", 2),
        ("crit", t("upg.stat.crit"), "%", 2),
        ("armour", "Armour".to_string(), "", 0),
        ("evasion", "Evasion".to_string(), "", 0),
        ("energy_shield", "Energy Shield".to_string(), "", 0),
        ("spirit", "Spirit".to_string(), "", 0),
        ("life", t("upg.stat.life"), "", 0),
        ("ele_res", t("upg.stat.ele_res"), "%", 0),
        ("chaos_res", "Chaos Res".to_string(), "%", 0),
        ("all_res", t("upg.stat.all_res"), "%", 0),
        ("move_speed", t("upg.stat.move_speed"), "%", 0),
        ("skill_levels", t("upg.stat.skill_levels"), "", 0),
        ("spell_damage", t("upg.stat.spell_damage"), "%", 0),
        ("cast_speed", t("upg.stat.cast_speed"), "%", 0),
        ("attributes", t("upg.stat.attributes"), "", 0),
        ("sockets", "Sockets".to_string(), "", 0),
        ("req_level", "Req Lv".to_string(), "", 0),
        ("req_str", "Req Str".to_string(), "", 0),
        ("req_dex", "Req Dex".to_string(), "", 0),
        ("req_int", "Req Int".to_string(), "", 0),
    ];

    let mut deltas = Vec::new();
    let mut pros = Vec::new();
    let mut cons = Vec::new();

    for (key, lbl, unit, dec) in tracked {
        let c0 = g(&m_cur, key);
        let c1 = g(&m_cand, key);
        if c0 == 0.0 && c1 == 0.0 {
            continue;
        }
        let d = round_py(c1 - c0, if *dec > 0 { *dec as i32 } else { 1 });
        deltas.push(UpgradeStatDelta {
            label: lbl.clone(),
            current_val: c0,
            candidate_val: c1,
            delta: d,
            unit: unit.to_string(),
        });
        let thresh = if *dec == 2 { 0.04 } else { 0.5 };
        if d.abs() < thresh {
            continue;
        }
        let val_str = if *dec > 0 {
            format!("{:.prec$}", d.abs(), prec = *dec)
        } else {
            format!("{}", round_py(d.abs(), 0) as i64)
        };
        if matches!(*key, "req_level" | "req_str" | "req_dex" | "req_int") {
            if d > 0.0 {
                cons.push(format!("+{val_str}{unit} {lbl}"));
            }
            continue;
        }
        if d > 0.0 {
            pros.push(format!("+{val_str}{unit} {lbl}"));
        } else {
            cons.push(format!("-{val_str}{unit} {lbl}"));
        }
    }

    let loss_penalty = (g(&m_cur, "ele_res") - g(&m_cand, "ele_res")).max(0.0) * 0.25
        + (g(&m_cur, "chaos_res") - g(&m_cand, "chaos_res")).max(0.0) * 0.25
        + (g(&m_cur, "life") - g(&m_cand, "life")).max(0.0) * 0.15
        + (g(&m_cur, "skill_levels") - g(&m_cand, "skill_levels")).max(0.0) * 20.0
        + (g(&m_cur, "move_speed") - g(&m_cand, "move_speed")).max(0.0) * 1.0
        + (g(&m_cur, "spirit") - g(&m_cand, "spirit")).max(0.0) * 0.5
        + (g(&m_cur, "spell_damage") - g(&m_cand, "spell_damage")).max(0.0) * 0.3
        + (g(&m_cur, "cast_speed") - g(&m_cand, "cast_speed")).max(0.0) * 0.8
        + (g(&m_cur, "sockets") - g(&m_cand, "sockets")).max(0.0) * 5.0;

    let bonus_pts = (g(&m_cand, "life") - g(&m_cur, "life")).max(0.0) * 0.15
        + (g(&m_cand, "ele_res") - g(&m_cur, "ele_res")).max(0.0) * 0.25
        + (g(&m_cand, "chaos_res") - g(&m_cur, "chaos_res")).max(0.0) * 0.25
        + (g(&m_cand, "skill_levels") - g(&m_cur, "skill_levels")).max(0.0) * 20.0;

    let mut build_issues = Vec::new();
    let mut build_penalty = 0.0;
    if let Some(bp) = build_profile {
        let cap_res = evaluate_item_against_build(&cand, bp, Some(current));
        if !cap_res.ok {
            build_issues.extend(cap_res.cap_breaks);
            build_issues.extend(cap_res.req_fails);
            let per_issue = if keep_caps_and_reqs { 50.0 } else { 15.0 };
            build_penalty = per_issue * build_issues.len() as f64;
            let mut merged_cons = build_issues.clone();
            merged_cons.extend(cons);
            cons = merged_cons;
        }
    }

    let score = round_py(
        gain_pct.unwrap_or(0.0) + bonus_pts - loss_penalty - build_penalty,
        1,
    );
    let eff_gain = gain_pct.unwrap_or(score);
    let mut verdict = if eff_gain >= 25.0 {
        "big_upgrade"
    } else if eff_gain >= 5.0 {
        "upgrade"
    } else if eff_gain > -5.0 {
        "sidegrade"
    } else {
        "uncertain"
    };
    if !build_issues.is_empty()
        && keep_caps_and_reqs
        && matches!(verdict, "big_upgrade" | "upgrade")
    {
        verdict = "uncertain";
    }

    pros.truncate(4);
    cons.truncate(3);

    UpgradeCandidate {
        listing,
        item: cand,
        primary_label: p_label,
        current_primary: round_py(cur_p, 1),
        candidate_primary: round_py(cand_p, 1),
        primary_gain_pct: gain_pct,
        score,
        deltas,
        pros,
        cons,
        verdict: verdict.to_string(),
        verdict_label: upgrade_verdict_label(verdict),
    }
}

/// Pure candidate scoring & sorting helper for unit tests and host callers.
pub fn score_upgrade_candidates(
    current_item: &ParsedItem,
    listings: Vec<TradeListing>,
    options: &UpgradeSearchOptions,
    build_profile: Option<&BuildProfile>,
    keep_caps_and_reqs: bool,
) -> Vec<UpgradeCandidate> {
    let mut candidates: Vec<UpgradeCandidate> = listings
        .into_iter()
        .map(|lst| {
            compare_candidate(
                current_item,
                lst,
                &options.primary_metric,
                build_profile,
                keep_caps_and_reqs,
            )
        })
        .collect();
    sort_candidates(&mut candidates, &options.sort_mode, false);
    candidates
}

/// Build a custom affix/suffix candidate from a `TradeListing` (no equipped baseline item).
pub fn custom_candidate_from_listing(
    item_class: &str,
    listing: TradeListing,
    options: &UpgradeSearchOptions,
) -> UpgradeCandidate {
    let cand = listing.parsed_item.clone().unwrap_or_else(|| ParsedItem {
        raw_text: listing.item_name.clone(),
        name: listing.item_name.clone(),
        item_class: item_class.to_string(),
        ..Default::default()
    });
    let m = extract_item_metrics(&cand);
    let g = |k: &'static str| m.get(k).copied().unwrap_or(0.0);

    let chosen_metric: Option<(&'static str, String)> = match options.sort_mode.as_str() {
        "pdps_desc" => Some(("pdps", t("upg.metric.pdps"))),
        "dps_desc" => Some(("dps", t("upg.metric.dps"))),
        "edps_desc" => Some(("edps", "Elemental DPS".to_string())),
        "aps_desc" => Some(("aps", "APS".to_string())),
        "crit_desc" => Some(("crit", "Crit %".to_string())),
        "spell_desc" => Some(("spell_damage", "Spell %".to_string())),
        "cast_desc" => Some(("cast_speed", "Cast %".to_string())),
        "skill_desc" => Some(("skill_levels", "+Skill".to_string())),
        "def_desc" => Some(("total_def", t("upg.metric.total_def"))),
        "ar_desc" => Some(("armour", "Armour".to_string())),
        "ev_desc" => Some(("evasion", "Evasion".to_string())),
        "es_desc" => Some(("energy_shield", "ES".to_string())),
        "block_desc" => Some(("block", "Block %".to_string())),
        "life_desc" => Some(("life", t("upg.stat.life"))),
        "res_desc" => Some(("ele_res", t("upg.stat.ele_res"))),
        "chaos_res_desc" => Some(("chaos_res", "Chaos Res %".to_string())),
        "spirit_desc" => Some(("spirit", "Spirit".to_string())),
        "attr_desc" => Some(("attributes", "Attr".to_string())),
        "move_desc" => Some(("move_speed", "Move %".to_string())),
        "sockets_desc" => Some(("sockets", "Sockets".to_string())),
        _ => None,
    };

    let (p_label, cand_p) = if let Some((mk, lbl)) = chosen_metric {
        if g(mk) > 0.0 {
            (lbl, g(mk))
        } else {
            fallback_custom_primary(&cand, &listing, options, &m)
        }
    } else {
        fallback_custom_primary(&cand, &listing, options, &m)
    };

    let mut stat_deltas = Vec::new();
    let push_if_pos = |deltas: &mut Vec<UpgradeStatDelta>, lbl: String, val: f64, unit: &str| {
        if val > 0.0 {
            deltas.push(UpgradeStatDelta {
                label: lbl,
                current_val: 0.0,
                candidate_val: val,
                delta: val,
                unit: unit.to_string(),
            });
        }
    };
    push_if_pos(&mut stat_deltas, t("upg.metric.dps"), g("dps"), "");
    push_if_pos(&mut stat_deltas, t("upg.metric.pdps"), g("pdps"), "");
    push_if_pos(&mut stat_deltas, "APS".to_string(), g("aps"), "");
    push_if_pos(&mut stat_deltas, "Armour".to_string(), g("armour"), "");
    push_if_pos(&mut stat_deltas, "Evasion".to_string(), g("evasion"), "");
    push_if_pos(&mut stat_deltas, "ES".to_string(), g("energy_shield"), "");
    push_if_pos(&mut stat_deltas, t("upg.stat.life"), g("life"), "");
    push_if_pos(&mut stat_deltas, t("upg.stat.ele_res"), g("ele_res"), "%");
    push_if_pos(
        &mut stat_deltas,
        "Chaos Res".to_string(),
        g("chaos_res"),
        "%",
    );
    push_if_pos(&mut stat_deltas, "Move".to_string(), g("move_speed"), "%");
    stat_deltas.truncate(6);

    let key_mods: Vec<String> = cand
        .mods
        .iter()
        .filter(|mod_entry| mod_entry.origin != ModOrigin::Rune)
        .map(|mod_entry| mod_entry.clean_text.clone())
        .take(4)
        .collect();

    let score = round_py(composite_power_score(&m) + cand_p, 1);
    let verdict_label = if cand.rarity.is_empty() {
        "Rare".to_string()
    } else {
        cand.rarity.clone()
    };

    UpgradeCandidate {
        listing,
        item: cand,
        primary_label: p_label,
        current_primary: 0.0,
        candidate_primary: round_py(cand_p, 1),
        primary_gain_pct: None,
        score,
        deltas: stat_deltas,
        pros: key_mods,
        cons: Vec::new(),
        verdict: "upgrade".to_string(),
        verdict_label,
    }
}

fn fallback_custom_primary(
    cand: &ParsedItem,
    listing: &TradeListing,
    options: &UpgradeSearchOptions,
    m: &HashMap<&'static str, f64>,
) -> (String, f64) {
    let g = |k: &'static str| m.get(k).copied().unwrap_or(0.0);
    if options.sort_mode == "ilvl_desc" {
        if let Some(ilvl) = cand.item_level.or(listing.item_level) {
            return ("iLvl".to_string(), ilvl as f64);
        }
    }
    if options.sort_mode == "req_lvl_asc" && g("req_level") > 0.0 {
        return ("Req Lv".to_string(), g("req_level"));
    }
    if (options.sort_mode == "pdps_desc" || options.primary_metric == "pdps") && g("pdps") > 0.0 {
        return (t("upg.metric.pdps"), g("pdps"));
    }
    if g("dps") > 0.0 {
        return (t("upg.metric.dps"), g("dps"));
    }
    if g("total_def") > 0.0 {
        if g("energy_shield") > 0.0 && g("armour") == 0.0 && g("evasion") == 0.0 {
            return ("Energy Shield".to_string(), g("energy_shield"));
        }
        if g("armour") > 0.0 && g("evasion") == 0.0 && g("energy_shield") == 0.0 {
            return ("Armour".to_string(), g("armour"));
        }
        if g("evasion") > 0.0 && g("armour") == 0.0 && g("energy_shield") == 0.0 {
            return ("Evasion".to_string(), g("evasion"));
        }
        return (t("upg.metric.total_def"), g("total_def"));
    }
    (t("upg.metric.power_score"), composite_power_score(m))
}

/// Upgrade search coordinator wrapping `AppConfig`, `StatMatcher`, and `Trade2Client`.
pub struct UpgradeFinder<'a> {
    pub config: &'a AppConfig,
    pub matcher: &'a StatMatcher,
    pub trade: &'a Trade2Client,
}

impl<'a> UpgradeFinder<'a> {
    pub fn new(config: &'a AppConfig, matcher: &'a StatMatcher, trade: &'a Trade2Client) -> Self {
        Self {
            config,
            matcher,
            trade,
        }
    }

    pub fn build_upgrade_filter_rows(
        &self,
        item: &ParsedItem,
        min_gain_pct: f64,
        primary_metric: &str,
    ) -> Vec<TradeFilterRow> {
        let gain_mult = 1.0 + (min_gain_pct.max(0.0) / 100.0);
        let is_atk = item.weapon.is_some() && is_attack_weapon_class(&item.item_class);
        let is_armour = (item.armour.is_some()
            || is_armour_class(&item.item_class)
            || OFFHAND_CLASSES.contains(&item.item_class.as_str()))
            && !is_atk;
        let mut rows: Vec<TradeFilterRow> = Vec::new();

        if let Some(w) = &item.weapon {
            if is_atk {
                if primary_metric == "pdps" && w.phys_dps > 0.0 {
                    let val = format!("{}", w.phys_dps);
                    rows.push(TradeFilterRow {
                        label: t_args("upg.flt.pdps", &[("val", &val)]),
                        stat_id: None,
                        filter_kind: Some("pdps".to_string()),
                        value: Some(w.phys_dps),
                        min_val: Some(round_py(w.phys_dps * gain_mult, 1)),
                        max_val: None,
                        invert: false,
                        enabled: true,
                        origin_tag: "pDPS".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: true,
                        is_low_value: false,
                    });
                } else if primary_metric == "edps" && w.ele_dps > 0.0 {
                    let val = format!("{}", w.ele_dps);
                    rows.push(TradeFilterRow {
                        label: t_args("upg.flt.edps", &[("val", &val)]),
                        stat_id: None,
                        filter_kind: Some("edps".to_string()),
                        value: Some(w.ele_dps),
                        min_val: Some(round_py(w.ele_dps * gain_mult, 1)),
                        max_val: None,
                        invert: false,
                        enabled: true,
                        origin_tag: "eDPS".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: true,
                        is_low_value: false,
                    });
                } else if w.total_dps > 0.0 {
                    let val = format!("{}", w.total_dps);
                    rows.push(TradeFilterRow {
                        label: t_args("upg.flt.dps", &[("val", &val)]),
                        stat_id: None,
                        filter_kind: Some("dps".to_string()),
                        value: Some(w.total_dps),
                        min_val: Some(round_py(w.total_dps * gain_mult, 1)),
                        max_val: None,
                        invert: false,
                        enabled: true,
                        origin_tag: "DPS".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: true,
                        is_low_value: false,
                    });
                }
                if w.crit_chance >= 7.0 {
                    let val = format!("{}", w.crit_chance);
                    rows.push(TradeFilterRow {
                        label: t_args("upg.flt.crit", &[("val", &val)]),
                        stat_id: None,
                        filter_kind: Some("crit".to_string()),
                        value: Some(w.crit_chance),
                        min_val: Some(round_py(w.crit_chance * 0.95, 1)),
                        max_val: None,
                        invert: false,
                        enabled: false,
                        origin_tag: "CRIT".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: false,
                        is_low_value: false,
                    });
                }
            }
        }

        if let Some(a) = &item.armour {
            if is_armour {
                let def_mult = if matches!(primary_metric, "auto" | "defence") {
                    gain_mult
                } else {
                    0.90
                };
                let best_def = a.armour.max(a.evasion).max(a.energy_shield * 2.0);
                let mut add_def = |kind: &str, key: &str, val: f64, is_dom: bool| {
                    if val > 0.0 {
                        let vs = (val as i64).to_string();
                        let mult = if is_dom { def_mult } else { 0.9 };
                        rows.push(TradeFilterRow {
                            label: t_args(key, &[("val", &vs)]),
                            stat_id: None,
                            filter_kind: Some(kind.to_string()),
                            value: Some(val),
                            min_val: Some(round_py(val * mult, 0)),
                            max_val: None,
                            invert: false,
                            enabled: is_dom && primary_metric != "life_res",
                            origin_tag: "DEF".to_string(),
                            tier_tag: String::new(),
                            note: String::new(),
                            is_key_mod: is_dom,
                            is_low_value: false,
                        });
                    }
                };
                add_def(
                    "ar",
                    "upg.flt.ar",
                    a.armour,
                    a.armour == best_def && a.armour >= 30.0,
                );
                add_def(
                    "ev",
                    "upg.flt.ev",
                    a.evasion,
                    a.evasion == best_def && a.evasion >= 30.0,
                );
                add_def(
                    "es",
                    "upg.flt.es",
                    a.energy_shield,
                    (a.energy_shield * 2.0) == best_def && a.energy_shield >= 15.0,
                );
                if a.spirit > 0.0 {
                    let vs = (a.spirit as i64).to_string();
                    rows.push(TradeFilterRow {
                        label: t_args("upg.flt.spirit", &[("val", &vs)]),
                        stat_id: None,
                        filter_kind: Some("spirit".to_string()),
                        value: Some(a.spirit),
                        min_val: Some((a.spirit as i64) as f64),
                        max_val: None,
                        invert: false,
                        enabled: true,
                        origin_tag: "SPR".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: true,
                        is_low_value: false,
                    });
                }
            }
        }

        let base_rows = self.matcher.build_filter_rows(item, 1.0);
        for mut row in base_rows {
            if matches!(
                row.filter_kind.as_deref(),
                Some(
                    "dps"
                        | "pdps"
                        | "edps"
                        | "crit"
                        | "ar"
                        | "ev"
                        | "es"
                        | "spirit"
                        | "ilvl"
                        | "quality"
                        | "sockets"
                        | "corrupted"
                )
            ) {
                continue;
            }
            if row.stat_id.as_deref() == Some("pseudo.pseudo_total_life") {
                let life = row.value.unwrap_or(0.0);
                if life >= 25.0 {
                    let mult = if primary_metric == "life_res" {
                        gain_mult
                    } else {
                        0.85
                    };
                    row.enabled = !is_atk;
                    row.min_val = Some(round_py(life * mult, 0));
                    rows.push(row);
                }
                continue;
            }
            if row.stat_id.as_deref() == Some("pseudo.pseudo_total_elemental_resistance") {
                let res = row.value.unwrap_or(0.0);
                if res >= 20.0 {
                    let mult = if primary_metric == "life_res" {
                        gain_mult
                    } else {
                        0.85
                    };
                    row.enabled = !is_atk;
                    row.min_val = Some(round_py(res * mult, 0));
                    rows.push(row);
                }
                continue;
            }
            if row.origin_tag == "SKILL"
                || row.label.trim().to_lowercase().starts_with("grants skill:")
            {
                row.origin_tag = "SKILL".to_string();
                row.is_key_mod = true;
                row.enabled =
                    row.stat_id.is_some() || row.filter_kind.as_deref() == Some("intrinsic_skill");
                rows.push(row);
                continue;
            }
            if is_atk {
                row.enabled = false;
                rows.push(row);
                continue;
            }
            let tmpl_low = normalize_mod_template(&row.label).to_lowercase();
            if item.item_class == "Boots"
                && tmpl_low.contains("movement speed")
                && row.stat_id.is_some()
            {
                row.enabled = true;
                row.min_val = Some((row.value.unwrap_or(10.0) as i64) as f64);
                rows.push(row);
                continue;
            }
            if !is_armour
                && row.is_key_mod
                && row.stat_id.is_some()
                && !RES_OR_LIFE_MOD_RE.is_match(&row.label)
            {
                if let Some(val) = row.value {
                    if val > 0.0 && (tmpl_low.contains("skill") || tmpl_low.contains("spirit")) {
                        row.enabled = true;
                        row.min_val = Some(val);
                    } else if row.enabled && val > 0.0 {
                        row.min_val = Some(if val >= 10.0 {
                            round_py(val * 0.90, 0)
                        } else {
                            val
                        });
                    }
                }
            } else {
                row.enabled = false;
            }
            rows.push(row);
        }

        if !is_atk
            && !rows
                .iter()
                .any(|r| r.stat_id.as_deref() == Some("pseudo.pseudo_total_elemental_resistance"))
        {
            let ele_res = item
                .pseudo_totals
                .get("total_ele_res")
                .copied()
                .unwrap_or(0.0);
            if ele_res >= 20.0 {
                let mult = if primary_metric == "life_res" {
                    gain_mult
                } else {
                    0.85
                };
                let vs = (ele_res as i64).to_string();
                rows.push(TradeFilterRow {
                    label: t_args("stat.pseudo.ele_label", &[("val", &vs)]),
                    stat_id: Some("pseudo.pseudo_total_elemental_resistance".to_string()),
                    filter_kind: None,
                    value: Some(ele_res),
                    min_val: Some(round_py(ele_res * mult, 0)),
                    max_val: None,
                    invert: false,
                    enabled: true,
                    origin_tag: "PSD".to_string(),
                    tier_tag: String::new(),
                    note: t("upg.flt.ele_res_note"),
                    is_key_mod: true,
                    is_low_value: false,
                });
            }
        }

        rows.sort_by_key(|r| {
            if matches!(
                r.filter_kind.as_deref(),
                Some("dps" | "pdps" | "edps" | "ar" | "ev" | "es" | "spirit" | "crit")
            ) {
                0
            } else if r.origin_tag == "SKILL" {
                1
            } else if r.enabled {
                2
            } else if (r.stat_id.is_some() || r.filter_kind.is_some())
                && r.origin_tag != "RUNE"
                && r.note.is_empty()
            {
                3
            } else {
                4
            }
        });
        rows
    }

    pub fn build_upgrade_query(
        &self,
        item: &ParsedItem,
        filter_rows: &[TradeFilterRow],
        options: &UpgradeSearchOptions,
    ) -> Value {
        let price_cur = if options.budget_currency == "exalted_eq" {
            None
        } else {
            Some(options.budget_currency.clone())
        };
        let target_cls = if options.item_class_override.is_empty() {
            item.item_class.as_str()
        } else {
            options.item_class_override.as_str()
        };
        let sort_order = resolve_sort_order(&options.sort_mode, target_cls);
        let mut target_item = item.clone();
        if !options.item_class_override.is_empty() && options.item_class_override != item.item_class
        {
            target_item.item_class = options.item_class_override.clone();
        }
        let opts = TradeQueryOptions {
            use_base_type: options.same_base_only,
            match_all: options.match_all_mods,
            instant_only: options.instant_only,
            max_price: (options.max_budget > 0.0).then_some(options.max_budget),
            price_currency: price_cur,
            max_req_level: options.max_level.filter(|&lv| lv > 0),
            sort_order: Some(sort_order),
            include_uniques: options.include_uniques,
            upgrade_search: true,
            name_query: options.name_query.clone(),
            rarity_filter: None,
        };
        self.matcher
            .build_trade_query(&target_item, filter_rows, &opts)
    }

    /// Build a custom affix/suffix Trade2 search query with no equipped baseline item.
    pub fn build_custom_query(
        &self,
        item_class: &str,
        filter_rows: &[TradeFilterRow],
        options: &UpgradeSearchOptions,
    ) -> Value {
        let price_cur = if options.budget_currency == "exalted_eq" {
            None
        } else {
            Some(options.budget_currency.clone())
        };
        let target_cls = if !options.item_class_override.is_empty() {
            options.item_class_override.as_str()
        } else if !item_class.is_empty() {
            item_class
        } else {
            "All Weapons"
        };
        let sort_order = resolve_sort_order(&options.sort_mode, target_cls);
        let placeholder = ParsedItem {
            item_class: target_cls.to_string(),
            rarity: "Rare".to_string(),
            ..Default::default()
        };
        let opts = TradeQueryOptions {
            use_base_type: false,
            match_all: options.match_all_mods,
            instant_only: options.instant_only,
            max_price: (options.max_budget > 0.0).then_some(options.max_budget),
            price_currency: price_cur,
            max_req_level: options.max_level.filter(|&lv| lv > 0),
            sort_order: Some(sort_order),
            include_uniques: matches!(options.rarity_filter.as_str(), "any" | "unique"),
            upgrade_search: true,
            name_query: options.name_query.clone(),
            rarity_filter: Some(options.rarity_filter.clone()),
        };
        self.matcher
            .build_trade_query(&placeholder, filter_rows, &opts)
    }

    pub async fn search_custom(
        &self,
        item_class: &str,
        filter_rows: &[TradeFilterRow],
        options: &UpgradeSearchOptions,
        league: &str,
        rates: &CurrencyRates,
    ) -> UpgradeSearchResult {
        self.trade.set_poesessid(&self.config.poesessid);
        let payload = self.build_custom_query(item_class, filter_rows, options);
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

        let target_cls = if !options.item_class_override.is_empty() {
            options.item_class_override.as_str()
        } else if !item_class.is_empty() {
            item_class
        } else {
            "All Weapons"
        };
        let placeholder = ParsedItem {
            item_class: target_cls.to_string(),
            rarity: "Rare".to_string(),
            ..Default::default()
        };
        if let Some(err) = res.error {
            return UpgradeSearchResult {
                current_item: placeholder,
                league: league.to_string(),
                query_id: res.query_id,
                total: res.total,
                trade_url: res.trade_url,
                candidates: Vec::new(),
                warning: None,
                error: Some(err),
            };
        }

        let mut candidates: Vec<UpgradeCandidate> = res
            .listings
            .into_iter()
            .map(|lst| custom_candidate_from_listing(target_cls, lst, options))
            .collect();
        sort_candidates(&mut candidates, &options.sort_mode, true);

        UpgradeSearchResult {
            current_item: placeholder,
            league: league.to_string(),
            query_id: res.query_id,
            total: res.total,
            trade_url: res.trade_url,
            candidates,
            warning: res.warning,
            error: None,
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub async fn search_upgrades(
        &self,
        current_item: &ParsedItem,
        filter_rows: &[TradeFilterRow],
        options: &UpgradeSearchOptions,
        league: &str,
        rates: &CurrencyRates,
        build_profile: Option<&BuildProfile>,
        keep_caps_and_reqs: bool,
    ) -> UpgradeSearchResult {
        self.trade.set_poesessid(&self.config.poesessid);

        let target_cls = if options.item_class_override.is_empty() {
            current_item.item_class.as_str()
        } else {
            options.item_class_override.as_str()
        };

        if should_use_2h_parry_multi(target_cls, filter_rows, options) {
            let mut batches: Vec<Vec<TradeListing>> = Vec::new();
            let mut total_sum = 0usize;
            let mut first_qid = String::new();
            let mut first_url = String::new();
            let mut warnings = Vec::new();
            let mut last_error: Option<String> = None;

            for base_name in PARRY_2H_BASES {
                let mut sub_opts = options.clone();
                sub_opts.name_query = (*base_name).to_string();
                let sub_payload = self.build_upgrade_query(current_item, filter_rows, &sub_opts);
                let sub_res = self
                    .trade
                    .search_and_fetch(
                        league,
                        &sub_payload,
                        rates,
                        12,
                        &self.config.account_name,
                        options.sort_mode == "price_asc",
                    )
                    .await;
                if first_url.is_empty() && !sub_res.trade_url.is_empty() {
                    first_url = sub_res.trade_url.clone();
                }
                if let Some(err) = sub_res.error {
                    last_error = Some(format!("{base_name}: {err}"));
                    continue;
                }
                if first_qid.is_empty() && !sub_res.query_id.is_empty() {
                    first_qid = sub_res.query_id;
                    first_url = sub_res.trade_url;
                }
                total_sum += sub_res.total;
                if let Some(w) = sub_res.warning {
                    warnings.push(w);
                }
                batches.push(sub_res.listings);
            }

            let merged = merge_2h_parry_listings(&batches);
            if merged.is_empty() && total_sum == 0 {
                if let Some(err) = last_error {
                    return UpgradeSearchResult {
                        current_item: current_item.clone(),
                        league: league.to_string(),
                        query_id: first_qid,
                        total: 0,
                        trade_url: first_url,
                        candidates: Vec::new(),
                        warning: None,
                        error: Some(err),
                    };
                }
            }
            if let Some(err) = last_error {
                warnings.push(err);
            }

            let candidates = score_upgrade_candidates(
                current_item,
                merged,
                options,
                build_profile,
                keep_caps_and_reqs,
            );
            return UpgradeSearchResult {
                current_item: current_item.clone(),
                league: league.to_string(),
                query_id: first_qid,
                total: total_sum,
                trade_url: first_url,
                candidates,
                warning: if warnings.is_empty() {
                    None
                } else {
                    Some(warnings.join(" · "))
                },
                error: None,
            };
        }

        let payload = self.build_upgrade_query(current_item, filter_rows, options);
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
            return UpgradeSearchResult {
                current_item: current_item.clone(),
                league: league.to_string(),
                query_id: res.query_id,
                total: res.total,
                trade_url: res.trade_url,
                candidates: Vec::new(),
                warning: None,
                error: Some(err),
            };
        }

        let candidates = score_upgrade_candidates(
            current_item,
            res.listings,
            options,
            build_profile,
            keep_caps_and_reqs,
        );
        UpgradeSearchResult {
            current_item: current_item.clone(),
            league: league.to_string(),
            query_id: res.query_id,
            total: res.total,
            trade_url: res.trade_url,
            candidates,
            warning: res.warning,
            error: None,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use poe2_core::models::{ItemMod, WeaponStats};

    #[test]
    fn supports_21_slots_3_weapon_sets_and_29_sort_modes() {
        assert_eq!(SLOT_ORDER.len(), 21);
        assert_eq!(SORT_MODES.len(), 29);
        assert_eq!(normalize_slot_alias("weapon1"), "Silah (Ana El)");
        assert_eq!(normalize_slot_alias("weapon2"), "Silah II (Ana El)");
        assert_eq!(normalize_slot_alias("weapon3"), "Silah III (Ana El)");
        assert_eq!(normalize_slot_alias("offhand1"), "İkinci El");
        assert_eq!(normalize_slot_alias("offhand2"), "İkinci El II");
        assert_eq!(normalize_slot_alias("offhand3"), "İkinci El III");
    }

    #[test]
    fn equipped_store_roundtrips_atomically() {
        let dir = tempfile::tempdir().unwrap();
        let store = EquippedGearStore::new(Some(dir.path().join("gear.json")));
        let raw_sword = "Item Class: Two Hand Swords\nRarity: Rare\nDoom Blade\nBalanced Longsword\n--------\nPhysical Damage: 50-90\nAttacks per Second: 1.40\n--------\nItem Level: 80";
        let item = parse_item_text(raw_sword).unwrap();
        let saved_slot = store.save_item(&item, Some("weapon3"), 3).unwrap();
        assert_eq!(saved_slot, "Silah III (Ana El)");
        let loaded = store.load_all();
        assert!(loaded.contains_key("Silah III (Ana El)"));
        store.remove_slot("weapon3").unwrap();
        assert!(store.load_all().is_empty());
    }

    #[test]
    fn parry_2h_dual_base_merge_and_custom_candidate() {
        let rows = vec![TradeFilterRow {
            label: "Grants Skill: Parry".to_string(),
            stat_id: None,
            filter_kind: Some("intrinsic_skill".to_string()),
            value: None,
            min_val: None,
            max_val: None,
            invert: false,
            enabled: true,
            origin_tag: "SKILL".to_string(),
            tier_tag: String::new(),
            note: String::new(),
            is_key_mod: true,
            is_low_value: false,
        }];
        let opts = UpgradeSearchOptions {
            max_budget: 50.0,
            budget_currency: "exalted_eq".to_string(),
            max_level: Some(85),
            min_gain_pct: 10.0,
            primary_metric: "auto".to_string(),
            sort_mode: "dps_desc".to_string(),
            instant_only: true,
            include_uniques: false,
            same_base_only: false,
            name_query: String::new(),
            search_mode: "upgrade".to_string(),
            item_class_override: String::new(),
            rarity_filter: "rare".to_string(),
            match_all_mods: false,
        };
        assert!(should_use_2h_parry_multi("Two Hand Swords", &rows, &opts));

        let l1 = TradeListing {
            listing_id: "p1".to_string(),
            exalted_value: 20.0,
            parsed_item: Some(ParsedItem {
                item_class: "Two Hand Swords".to_string(),
                base_type: "Balanced Longsword".to_string(),
                rarity: "Rare".to_string(),
                weapon: Some(WeaponStats {
                    total_dps: 450.0,
                    ..Default::default()
                }),
                ..Default::default()
            }),
            ..new_blank_listing()
        };
        let l2 = TradeListing {
            listing_id: "p2".to_string(),
            exalted_value: 30.0,
            parsed_item: Some(ParsedItem {
                item_class: "Two Hand Swords".to_string(),
                base_type: "Flourished Longsword".to_string(),
                rarity: "Rare".to_string(),
                weapon: Some(WeaponStats {
                    total_dps: 520.0,
                    ..Default::default()
                }),
                mods: vec![ItemMod {
                    clean_text: "+50 to maximum Life".to_string(),
                    origin: ModOrigin::Explicit,
                    ..Default::default()
                }],
                ..Default::default()
            }),
            ..new_blank_listing()
        };
        let merged = merge_2h_parry_listings(&[vec![l1.clone()], vec![l1, l2]]);
        assert_eq!(merged.len(), 2);

        let custom = custom_candidate_from_listing("Two Hand Swords", merged[1].clone(), &opts);
        assert_eq!(custom.candidate_primary, 520.0);
        assert_eq!(custom.current_primary, 0.0);
        assert_eq!(custom.pros, vec!["+50 to maximum Life"]);
    }

    fn new_blank_listing() -> TradeListing {
        TradeListing {
            listing_id: String::new(),
            seller: String::new(),
            indexed: String::new(),
            age_text: String::new(),
            original_amount: 0.0,
            original_currency: "exalted".to_string(),
            exalted_value: 0.0,
            divine_value: 0.0,
            sale_type: "securable".to_string(),
            gold_fee: None,
            item_name: String::new(),
            item_level: None,
            corrupted: false,
            seller_url: String::new(),
            parsed_item: None,
            hideout_token: String::new(),
            whisper_token: String::new(),
            whisper_text: String::new(),
            continue_token: String::new(),
            note: String::new(),
            icon_url: String::new(),
        }
    }
}

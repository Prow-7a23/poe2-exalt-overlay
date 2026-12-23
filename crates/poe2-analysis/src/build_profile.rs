//! Pure PoE 2 1.0 Build Profile, Cap Check, 6 Presets & PoB2/.build importer.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/build_profile.py`.
//! PoE 2 1.0 rules:
//! - Endgame maps apply `-60%` Elemental Resistance penalty (Fire, Cold, Lightning).
//! - Chaos Resistance has NO campaign/map penalty in PoE 2 (`0%`).
//! - PoE 2 supports 3 weapon sets (`1 | 2 | 3`).
//! - PoB2 zlib decompression is strictly bounded to `5 * 1024 * 1024` bytes via `.take(MAX + 1)`.

use base64::engine::general_purpose::STANDARD as BASE64_STANDARD;
use base64::Engine;
use flate2::read::ZlibDecoder;
use once_cell::sync::Lazy;
use poe2_core::config::get_config_dir;
use poe2_core::data_loader::atomic_write_text;
use poe2_core::models::ParsedItem;
use poe2_core::text::round_py;
use quick_xml::events::{BytesStart, Event};
use quick_xml::Reader;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, HashSet};
use std::io::Read;
use std::path::{Path, PathBuf};

pub const DEFAULT_PROFILE_FILENAME: &str = "build_profile.json";
pub const MAX_POB_XML_BYTES: usize = 5 * 1024 * 1024; // 5 MiB decompression guard
pub const POE2_DEFAULT_ELE_PENALTY: i32 = -60;
pub const POE2_DEFAULT_CHAOS_TARGET: i32 = 0;

pub const PRESET_ORDER: &[&str] = &[
    "deadeye_lightning",
    "titan_slam",
    "witch_minions",
    "stormweaver_es",
    "invoker_crit",
    "custom",
];

static NON_GEAR_CLASSES: Lazy<HashSet<&'static str>> = Lazy::new(|| {
    [
        "Stackable Currency",
        "Currency",
        "Skill Gems",
        "Support Gems",
        "Spirit Gems",
        "Waystones",
        "Precursor Tablets",
        "Tablets",
        "Divination Cards",
        "Map Fragments",
        "Omen",
        "Omens",
        "Essences",
        "Runes",
        "Soul Cores",
        "Breachstones",
        "Expedition Logbooks",
        "Quest Items",
        "Relics",
        "Trial Coins",
    ]
    .into_iter()
    .collect()
});

static POE1_ONLY_CLASSES: Lazy<HashSet<&'static str>> = Lazy::new(|| {
    [
        "marauder",
        "duelist",
        "shadow",
        "templar",
        "scion",
        "juggernaut",
        "berserker",
        "chieftain",
        "slayer",
        "gladiator",
        "champion",
        "assassin",
        "saboteur",
        "trickster",
        "inquisitor",
        "hierophant",
        "guardian",
        "ascendant",
    ]
    .into_iter()
    .collect()
});

const SLOT_SET_1: &[&str] = &["Silah (Ana El)", "İkinci El"];
const SLOT_SET_2: &[&str] = &["Silah II (Ana El)", "İkinci El II"];
const SLOT_SET_3: &[&str] = &["Silah III (Ana El)", "İkinci El III"];

static RES_SINGLE_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)^([+-]?\d+(?:\.\d+)?)%\s+to\s+(Fire|Cold|Lightning|Chaos)\s+Resistance$")
        .expect("valid RES_SINGLE_RE")
});
static RES_DUAL_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(
        r"(?i)^([+-]?\d+(?:\.\d+)?)%\s+to\s+(Fire|Cold|Lightning|Chaos)\s+and\s+(Fire|Cold|Lightning|Chaos)\s+Resistances?$",
    )
    .expect("valid RES_DUAL_RE")
});
static RES_ALL_ELE_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)^([+-]?\d+(?:\.\d+)?)%\s+to\s+all\s+Elemental\s+Resistances$")
        .expect("valid RES_ALL_ELE_RE")
});
static ATTR_SINGLE_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(
        r"(?i)^([+-]?\d+(?:\.\d+)?)\s+to\s+(Strength|Dexterity|Intelligence|all Attributes)$",
    )
    .expect("valid ATTR_SINGLE_RE")
});
static ATTR_DUAL_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(
        r"(?i)^([+-]?\d+(?:\.\d+)?)\s+to\s+(Strength|Dexterity|Intelligence)\s+and\s+(Strength|Dexterity|Intelligence)$",
    )
    .expect("valid ATTR_DUAL_RE")
});
static SPIRIT_MOD_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)([+-]?\d+(?:\.\d+)?)\s+to\s+Spirit\b").expect("valid SPIRIT_MOD_RE")
});

/// Predefined PoE 2 build archetype preset metadata.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BuildPreset {
    pub key: String,
    pub danger_chips: Vec<String>,
    pub regex_chips: Vec<String>,
    pub stat_weights: HashMap<String, f64>,
    pub hero_hints: Vec<String>,
}

/// All 6 PoE 2 build presets matching v1.47.0 `BUILD_PRESETS`.
pub static BUILD_PRESETS: Lazy<HashMap<&'static str, BuildPreset>> = Lazy::new(|| {
    let mut m = HashMap::new();
    m.insert(
        "deadeye_lightning",
        BuildPreset {
            key: "deadeye_lightning".to_string(),
            danger_chips: vec!["no_ele_pen".into(), "no_max_res".into(), "no_crit".into()],
            regex_chips: vec![
                "no_ele_pen".into(),
                "no_max_res".into(),
                "ms_25".into(),
                "dual_res".into(),
                "breach".into(),
                "t15_16".into(),
            ],
            stat_weights: [
                ("dps", 1.0),
                ("edps", 1.1),
                ("move_speed", 2.8),
                ("ele_res", 1.1),
                ("life", 0.8),
                ("evasion", 0.25),
                ("skill_levels", 50.0),
            ]
            .into_iter()
            .map(|(k, v)| (k.to_string(), v))
            .collect(),
            hero_hints: vec![
                "+Projectiles / Bow DPS".into(),
                "30%+ Movement Speed".into(),
                "Cap Ele Res after -60%".into(),
            ],
        },
    );
    m.insert(
        "titan_slam",
        BuildPreset {
            key: "titan_slam".to_string(),
            danger_chips: vec![
                "no_less_recovery".into(),
                "no_max_res".into(),
                "no_ground_dmg".into(),
            ],
            regex_chips: vec![
                "no_less_recovery".into(),
                "no_max_res".into(),
                "life_70".into(),
                "dual_res".into(),
                "overseer".into(),
                "t15_16".into(),
            ],
            stat_weights: [
                ("pdps", 1.2),
                ("dps", 0.9),
                ("life", 1.2),
                ("armour", 0.25),
                ("ele_res", 1.1),
                ("chaos_res", 0.9),
                ("attributes", 0.7),
            ]
            .into_iter()
            .map(|(k, v)| (k.to_string(), v))
            .collect(),
            hero_hints: vec![
                "High pDPS 2H Mace".into(),
                "+Life & Armour".into(),
                "Strength & Chaos Res".into(),
            ],
        },
    );
    m.insert(
        "witch_minions",
        BuildPreset {
            key: "witch_minions".to_string(),
            danger_chips: vec![
                "no_ele_weak".into(),
                "no_max_res".into(),
                "no_temp_chains".into(),
            ],
            regex_chips: vec![
                "no_max_res".into(),
                "spirit".into(),
                "plus_skill".into(),
                "life_70".into(),
                "ritual".into(),
                "abyss".into(),
            ],
            stat_weights: [
                ("spirit", 2.5),
                ("skill_levels", 60.0),
                ("life", 1.0),
                ("energy_shield", 0.45),
                ("ele_res", 1.1),
                ("chaos_res", 0.9),
            ]
            .into_iter()
            .map(|(k, v)| (k.to_string(), v))
            .collect(),
            hero_hints: vec![
                "+Spirit on Sceptre/Amulet/Body".into(),
                "+Level of Minion/All Skills".into(),
                "Res & EHP".into(),
            ],
        },
    );
    m.insert(
        "stormweaver_es",
        BuildPreset {
            key: "stormweaver_es".to_string(),
            danger_chips: vec![
                "no_less_recovery".into(),
                "no_ele_pen".into(),
                "no_max_res".into(),
            ],
            regex_chips: vec![
                "no_less_recovery".into(),
                "no_ele_pen".into(),
                "plus_skill".into(),
                "dual_res".into(),
                "delirium".into(),
                "irradiated".into(),
            ],
            stat_weights: [
                ("skill_levels", 55.0),
                ("spell_damage", 1.5),
                ("cast_speed", 3.5),
                ("energy_shield", 0.6),
                ("ele_res", 1.1),
                ("attributes", 0.7),
            ]
            .into_iter()
            .map(|(k, v)| (k.to_string(), v))
            .collect(),
            hero_hints: vec![
                "High ES & Int".into(),
                "+Spell Skill Levels & Cast Speed".into(),
                "Avoid Less Recovery maps".into(),
            ],
        },
    );
    m.insert(
        "invoker_crit",
        BuildPreset {
            key: "invoker_crit".to_string(),
            danger_chips: vec!["no_crit".into(), "no_ele_pen".into(), "no_max_res".into()],
            regex_chips: vec![
                "no_crit".into(),
                "no_ele_pen".into(),
                "ms_25".into(),
                "spirit".into(),
                "breach".into(),
                "expedition".into(),
            ],
            stat_weights: [
                ("dps", 1.1),
                ("crit", 8.0),
                ("aps", 12.0),
                ("spirit", 1.8),
                ("evasion", 0.25),
                ("energy_shield", 0.35),
                ("ele_res", 1.0),
            ]
            .into_iter()
            .map(|(k, v)| (k.to_string(), v))
            .collect(),
            hero_hints: vec![
                "Quarterstaff DPS + Crit%".into(),
                "Spirit for Heralds/Buffs".into(),
                "EV/ES Hybrid & Dex/Int".into(),
            ],
        },
    );
    m.insert(
        "custom",
        BuildPreset {
            key: "custom".to_string(),
            danger_chips: Vec::new(),
            regex_chips: Vec::new(),
            stat_weights: HashMap::new(),
            hero_hints: Vec::new(),
        },
    );
    m
});

/// Character build resistance, attribute, and spirit profile.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct BuildProfile {
    #[serde(default)]
    pub name: String,
    #[serde(default = "default_custom")]
    pub preset_key: String,
    #[serde(default)]
    pub char_class: String,
    #[serde(default = "default_one")]
    pub level: i32,
    #[serde(default = "default_one")]
    pub weapon_set: i32,
    #[serde(default = "default_ele_penalty")]
    pub map_ele_penalty: i32,
    #[serde(default = "default_ele_target")]
    pub target_fire_res: i32,
    #[serde(default = "default_ele_target")]
    pub target_cold_res: i32,
    #[serde(default = "default_ele_target")]
    pub target_lightning_res: i32,
    #[serde(default)]
    pub target_chaos_res: i32,
    #[serde(default)]
    pub fire_res: i32,
    #[serde(default)]
    pub cold_res: i32,
    #[serde(default)]
    pub lightning_res: i32,
    #[serde(default)]
    pub chaos_res: i32,
    #[serde(default)]
    pub req_str: i32,
    #[serde(default)]
    pub req_dex: i32,
    #[serde(default)]
    pub req_int: i32,
    #[serde(default)]
    pub spirit_total: i32,
    #[serde(default)]
    pub spirit_reserved: i32,
    #[serde(default = "default_manual")]
    pub source: String,
}

fn default_custom() -> String {
    "custom".to_string()
}
fn default_manual() -> String {
    "manual".to_string()
}
fn default_one() -> i32 {
    1
}
fn default_ele_penalty() -> i32 {
    POE2_DEFAULT_ELE_PENALTY
}
fn default_ele_target() -> i32 {
    75
}

impl Default for BuildProfile {
    fn default() -> Self {
        Self {
            name: String::new(),
            preset_key: default_custom(),
            char_class: String::new(),
            level: 1,
            weapon_set: 1,
            map_ele_penalty: POE2_DEFAULT_ELE_PENALTY,
            target_fire_res: 75,
            target_cold_res: 75,
            target_lightning_res: 75,
            target_chaos_res: POE2_DEFAULT_CHAOS_TARGET,
            fire_res: 0,
            cold_res: 0,
            lightning_res: 0,
            chaos_res: 0,
            req_str: 0,
            req_dex: 0,
            req_int: 0,
            spirit_total: 0,
            spirit_reserved: 0,
            source: default_manual(),
        }
    }
}

impl BuildProfile {
    /// Parse and clamp a `BuildProfile` from an arbitrary JSON object, matching Python `from_dict`.
    pub fn from_json_object(data: &serde_json::Map<String, Value>) -> Self {
        let get_int = |key: &str, default: i32, lo: i32, hi: i32| -> i32 {
            let val = data
                .get(key)
                .and_then(|v| match v {
                    Value::Number(n) => n.as_f64(),
                    Value::String(s) => s.trim().parse::<f64>().ok(),
                    _ => None,
                })
                .map(|f| round_py(f, 0) as i32)
                .unwrap_or(default);
            val.clamp(lo, hi)
        };
        let get_str = |key: &str| -> String {
            data.get(key)
                .and_then(|v| match v {
                    Value::String(s) => Some(s.trim().to_string()),
                    Value::Null => None,
                    other => Some(other.to_string()),
                })
                .unwrap_or_default()
        };

        let raw_preset = get_str("preset_key");
        let preset_key = if BUILD_PRESETS.contains_key(raw_preset.as_str()) {
            raw_preset
        } else {
            "custom".to_string()
        };

        let raw_source = get_str("source").to_lowercase();
        let source = match raw_source.as_str() {
            "manual" | "pob2" | "dotbuild" => raw_source,
            _ => "manual".to_string(),
        };

        Self {
            name: get_str("name"),
            preset_key,
            char_class: get_str("char_class"),
            level: get_int("level", 1, 1, 100),
            weapon_set: get_int("weapon_set", 1, 1, 3),
            map_ele_penalty: get_int("map_ele_penalty", POE2_DEFAULT_ELE_PENALTY, -120, 0),
            target_fire_res: get_int("target_fire_res", 75, -60, 90),
            target_cold_res: get_int("target_cold_res", 75, -60, 90),
            target_lightning_res: get_int("target_lightning_res", 75, -60, 90),
            target_chaos_res: get_int("target_chaos_res", POE2_DEFAULT_CHAOS_TARGET, -60, 90),
            fire_res: get_int("fire_res", 0, -200, 500),
            cold_res: get_int("cold_res", 0, -200, 500),
            lightning_res: get_int("lightning_res", 0, -200, 500),
            chaos_res: get_int("chaos_res", 0, -200, 500),
            req_str: get_int("req_str", 0, 0, 5000),
            req_dex: get_int("req_dex", 0, 0, 5000),
            req_int: get_int("req_int", 0, 0, 5000),
            spirit_total: get_int("spirit_total", 0, 0, 5000),
            spirit_reserved: get_int("spirit_reserved", 0, 0, 5000),
            source,
        }
    }
}

/// Evaluation chip tuple `(symbol, label, color_hex)`.
pub type EvalChip = (String, String, String);

/// Cap-check and requirement evaluation result for an item against a `BuildProfile`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct BuildEvalResult {
    pub ok: bool,
    pub chips: Vec<EvalChip>,
    pub cap_breaks: Vec<String>,
    pub req_fails: Vec<String>,
}

/// Backwards-compatible alias matching Python's `CapCheckResult`.
pub type CapCheckResult = BuildEvalResult;

/// Stat contributions extracted from a single gear piece.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct ItemContributions {
    pub fire_res: i32,
    pub cold_res: i32,
    pub lightning_res: i32,
    pub chaos_res: i32,
    pub str_val: i32,
    pub dex_val: i32,
    pub int_val: i32,
    pub spirit: i32,
}

pub fn get_build_profile_path(path: Option<&Path>) -> PathBuf {
    match path {
        Some(p) => p.to_path_buf(),
        None => get_config_dir().join(DEFAULT_PROFILE_FILENAME),
    }
}

/// Extract per-element resistances, attributes, and spirit granted by an item.
pub fn extract_item_contributions(item: &ParsedItem) -> ItemContributions {
    let mut fire = 0.0;
    let mut cold = 0.0;
    let mut light = 0.0;
    let mut chaos = 0.0;
    let mut str_val = 0.0;
    let mut dex_val = 0.0;
    let mut int_val = 0.0;
    let mut spirit = item.armour.as_ref().map(|a| a.spirit).unwrap_or(0.0);

    let add_res =
        |kind: &str, val: f64, f: &mut f64, c: &mut f64, l: &mut f64, ch: &mut f64| match kind {
            "fire" => *f += val,
            "cold" => *c += val,
            "lightning" => *l += val,
            "chaos" => *ch += val,
            _ => {}
        };
    let add_attr = |kind: &str, val: f64, s: &mut f64, d: &mut f64, i: &mut f64| match kind {
        "strength" => *s += val,
        "dexterity" => *d += val,
        "intelligence" => *i += val,
        _ => {
            *s += val;
            *d += val;
            *i += val;
        }
    };

    for mod_entry in &item.mods {
        let txt = mod_entry.clean_text.trim();
        if txt.is_empty() {
            continue;
        }

        if let Some(caps) = RES_SINGLE_RE.captures(txt) {
            if let Ok(val) = caps[1].parse::<f64>() {
                add_res(
                    &caps[2].to_lowercase(),
                    val,
                    &mut fire,
                    &mut cold,
                    &mut light,
                    &mut chaos,
                );
            }
            continue;
        }

        if let Some(caps) = RES_DUAL_RE.captures(txt) {
            if let Ok(val) = caps[1].parse::<f64>() {
                add_res(
                    &caps[2].to_lowercase(),
                    val,
                    &mut fire,
                    &mut cold,
                    &mut light,
                    &mut chaos,
                );
                add_res(
                    &caps[3].to_lowercase(),
                    val,
                    &mut fire,
                    &mut cold,
                    &mut light,
                    &mut chaos,
                );
            }
            continue;
        }

        if let Some(caps) = RES_ALL_ELE_RE.captures(txt) {
            if let Ok(val) = caps[1].parse::<f64>() {
                fire += val;
                cold += val;
                light += val;
            }
            continue;
        }

        if let Some(caps) = ATTR_SINGLE_RE.captures(txt) {
            if let Ok(val) = caps[1].parse::<f64>() {
                add_attr(
                    &caps[2].to_lowercase(),
                    val,
                    &mut str_val,
                    &mut dex_val,
                    &mut int_val,
                );
            }
            continue;
        }

        if let Some(caps) = ATTR_DUAL_RE.captures(txt) {
            if let Ok(val) = caps[1].parse::<f64>() {
                add_attr(
                    &caps[2].to_lowercase(),
                    val,
                    &mut str_val,
                    &mut dex_val,
                    &mut int_val,
                );
                add_attr(
                    &caps[3].to_lowercase(),
                    val,
                    &mut str_val,
                    &mut dex_val,
                    &mut int_val,
                );
            }
            continue;
        }

        if let Some(caps) = SPIRIT_MOD_RE.captures(txt) {
            if let Ok(val) = caps[1].parse::<f64>() {
                spirit += val;
            }
        }
    }

    ItemContributions {
        fire_res: round_py(fire, 0) as i32,
        cold_res: round_py(cold, 0) as i32,
        lightning_res: round_py(light, 0) as i32,
        chaos_res: round_py(chaos, 0) as i32,
        str_val: round_py(str_val, 0) as i32,
        dex_val: round_py(dex_val, 0) as i32,
        int_val: round_py(int_val, 0) as i32,
        spirit: round_py(spirit, 0) as i32,
    }
}

fn is_gear_item(item: &ParsedItem) -> bool {
    let cls = item.item_class.trim();
    if NON_GEAR_CLASSES.contains(cls) {
        return false;
    }
    if item.waystone_tier.is_some() || item.gem_level.is_some() {
        return false;
    }
    if item.weapon.is_some() || item.armour.is_some() {
        return true;
    }
    if item.req_str.is_some()
        || item.req_dex.is_some()
        || item.req_int.is_some()
        || item.req_level.is_some()
    {
        return true;
    }
    !cls.is_empty()
}

/// Aggregate gear resistances, attributes & spirit into a `BuildProfile`.
///
/// PoE 2 1.0 rule: Elemental resistances receive `map_ele_penalty` (default `-60%`).
/// Chaos resistance receives NO campaign/map penalty (`0%`).
pub fn aggregate_equipped_profile(
    equipped: &HashMap<String, ParsedItem>,
    base: Option<&BuildProfile>,
) -> BuildProfile {
    let src = base.cloned().unwrap_or_default();
    let wset = if (1..=3).contains(&src.weapon_set) {
        src.weapon_set
    } else {
        1
    };
    let ele_pen = src.map_ele_penalty;

    let has_set_2 = equipped.keys().any(|s| SLOT_SET_2.contains(&s.as_str()));
    let has_set_3 = equipped.keys().any(|s| SLOT_SET_3.contains(&s.as_str()));

    let mut fire = 0;
    let mut cold = 0;
    let mut light = 0;
    let mut chaos = 0;
    let mut str_sum = 0;
    let mut dex_sum = 0;
    let mut int_sum = 0;
    let mut spirit_sum = 0;

    for (slot, item) in equipped {
        if !is_gear_item(item) {
            continue;
        }
        let s = slot.as_str();
        if wset == 1 && (SLOT_SET_2.contains(&s) || SLOT_SET_3.contains(&s)) {
            continue;
        }
        if wset == 2 && (SLOT_SET_1.contains(&s) || SLOT_SET_3.contains(&s)) {
            continue;
        }
        if wset == 3 {
            if has_set_3 && (SLOT_SET_1.contains(&s) || SLOT_SET_2.contains(&s)) {
                continue;
            }
            if !has_set_3 {
                if has_set_2 && SLOT_SET_1.contains(&s) {
                    continue;
                }
                if !has_set_2 && SLOT_SET_2.contains(&s) {
                    continue;
                }
            }
        }

        let c = extract_item_contributions(item);
        fire += c.fire_res;
        cold += c.cold_res;
        light += c.lightning_res;
        chaos += c.chaos_res;
        str_sum += c.str_val;
        dex_sum += c.dex_val;
        int_sum += c.int_val;
        spirit_sum += c.spirit;
    }

    BuildProfile {
        name: src.name,
        preset_key: if BUILD_PRESETS.contains_key(src.preset_key.as_str()) {
            src.preset_key
        } else {
            "custom".to_string()
        },
        char_class: src.char_class,
        level: src.level,
        weapon_set: wset,
        map_ele_penalty: ele_pen,
        target_fire_res: src.target_fire_res,
        target_cold_res: src.target_cold_res,
        target_lightning_res: src.target_lightning_res,
        target_chaos_res: src.target_chaos_res,
        fire_res: fire + ele_pen,
        cold_res: cold + ele_pen,
        lightning_res: light + ele_pen,
        chaos_res: chaos,
        req_str: str_sum,
        req_dex: dex_sum,
        req_int: int_sum,
        spirit_total: spirit_sum,
        spirit_reserved: src.spirit_reserved,
        source: src.source,
    }
}

/// Evaluate a gear item against a `BuildProfile` for resistance caps, attribute reqs, and spirit.
pub fn evaluate_item_against_build(
    item: &ParsedItem,
    profile: &BuildProfile,
    replaced_item: Option<&ParsedItem>,
) -> BuildEvalResult {
    if !is_gear_item(item) {
        return BuildEvalResult {
            ok: true,
            chips: Vec::new(),
            cap_breaks: Vec::new(),
            req_fails: Vec::new(),
        };
    }

    let gain = extract_item_contributions(item);
    let loss = replaced_item
        .map(extract_item_contributions)
        .unwrap_or_default();

    let mut cap_breaks: Vec<String> = Vec::new();
    let mut req_fails: Vec<String> = Vec::new();
    let mut chips: Vec<EvalChip> = Vec::new();
    let mut ok_res_chips: Vec<EvalChip> = Vec::new();

    let res_checks = [
        (
            "Fire",
            profile.fire_res + gain.fire_res - loss.fire_res,
            profile.target_fire_res,
        ),
        (
            "Cold",
            profile.cold_res + gain.cold_res - loss.cold_res,
            profile.target_cold_res,
        ),
        (
            "Light",
            profile.lightning_res + gain.lightning_res - loss.lightning_res,
            profile.target_lightning_res,
        ),
        (
            "Chaos",
            profile.chaos_res + gain.chaos_res - loss.chaos_res,
            profile.target_chaos_res,
        ),
    ];

    for (label, projected, target) in res_checks {
        let diff = projected - target;
        if diff < 0 {
            let msg = format!("{label} {diff}% (CAP BREAK!)");
            cap_breaks.push(msg.clone());
            chips.push(("✖".to_string(), msg, "#F46060".to_string()));
        } else if target > 0 || projected != 0 {
            let lbl = if diff > 0 {
                format!("{label} +{diff}%")
            } else {
                format!("{label} {projected}%")
            };
            ok_res_chips.push(("✔".to_string(), lbl, "#3DDC84".to_string()));
        }
    }

    let attr_checks = [
        (
            "Str",
            item.req_str.unwrap_or(0),
            profile.req_str,
            gain.str_val,
            loss.str_val,
        ),
        (
            "Dex",
            item.req_dex.unwrap_or(0),
            profile.req_dex,
            gain.dex_val,
            loss.dex_val,
        ),
        (
            "Int",
            item.req_int.unwrap_or(0),
            profile.req_int,
            gain.int_val,
            loss.int_val,
        ),
    ];
    for (label, required, cur_cap, g_val, l_val) in attr_checks {
        if required <= 0 || cur_cap <= 0 {
            continue;
        }
        let avail = cur_cap + g_val - l_val;
        let diff = avail - required;
        if diff < 0 {
            let msg = format!("{label} {diff} (REQ FAIL)");
            req_fails.push(msg.clone());
            chips.push(("✖".to_string(), msg, "#F46060".to_string()));
        }
    }

    if profile.spirit_reserved > 0 {
        let proj_spirit = profile.spirit_total + gain.spirit - loss.spirit;
        let spirit_diff = proj_spirit - profile.spirit_reserved;
        if spirit_diff < 0 {
            let msg = format!("Spirit {spirit_diff} (SHORT)");
            req_fails.push(msg.clone());
            chips.push(("✖".to_string(), msg, "#F46060".to_string()));
        }
    }

    let ok = cap_breaks.is_empty() && req_fails.is_empty();
    if ok {
        let min_over = [
            (profile.fire_res + gain.fire_res - loss.fire_res) - profile.target_fire_res,
            (profile.cold_res + gain.cold_res - loss.cold_res) - profile.target_cold_res,
            (profile.lightning_res + gain.lightning_res - loss.lightning_res)
                - profile.target_lightning_res,
        ]
        .into_iter()
        .min()
        .unwrap_or(0);
        let summary = if min_over > 0 {
            format!("All Caps OK (+{min_over}%)")
        } else {
            "All Caps OK".to_string()
        };
        let mut final_chips = vec![("✔".to_string(), summary, "#3DDC84".to_string())];
        final_chips.extend(ok_res_chips);
        chips = final_chips;
    }

    BuildEvalResult {
        ok,
        chips,
        cap_breaks,
        req_fails,
    }
}

fn to_int_py(val: Option<&str>, default: i32) -> i32 {
    val.and_then(|s| s.trim().parse::<f64>().ok())
        .map(|f| round_py(f, 0) as i32)
        .unwrap_or(default)
}

fn collect_attrs(e: &BytesStart<'_>) -> HashMap<String, String> {
    let mut map = HashMap::new();
    for attr in e.attributes().flatten() {
        let key = String::from_utf8_lossy(attr.key.as_ref()).into_owned();
        let val = attr
            .unescape_value()
            .map(|c| c.into_owned())
            .unwrap_or_else(|_| String::from_utf8_lossy(&attr.value).into_owned());
        map.insert(key, val);
    }
    map
}

fn parse_pob2_xml(xml_text: &str, source: &str) -> Result<BuildProfile, String> {
    let cleaned = xml_text.strip_prefix('\u{feff}').unwrap_or(xml_text).trim();
    if cleaned.is_empty() {
        return Err("Empty PoB2 XML payload.".to_string());
    }

    let mut reader = Reader::from_str(cleaned);
    reader.config_mut().trim_text(true);

    let mut depth: usize = 0;
    let mut root_tag: Option<String> = None;
    let mut root_attrs: HashMap<String, String> = HashMap::new();
    let mut build_attrs: Option<HashMap<String, String>> = None;
    let mut items_attrs: Option<HashMap<String, String>> = None;
    let mut stats: HashMap<String, f64> = HashMap::new();
    let mut in_build = false;
    let mut build_depth: usize = 0;

    loop {
        match reader.read_event() {
            Ok(Event::Start(e)) => {
                let tag = String::from_utf8_lossy(e.name().as_ref()).into_owned();
                let attrs = collect_attrs(&e);
                depth += 1;
                if depth == 1 {
                    root_tag = Some(tag);
                    root_attrs = attrs;
                } else if depth == 2 && tag == "Build" {
                    build_attrs = Some(attrs);
                    in_build = true;
                    build_depth = depth;
                } else if depth == 2 && tag == "Items" {
                    items_attrs = Some(attrs);
                } else if in_build && depth == build_depth + 1 && tag == "PlayerStat" {
                    record_player_stat(&attrs, &mut stats);
                }
            }
            Ok(Event::Empty(e)) => {
                let tag = String::from_utf8_lossy(e.name().as_ref()).into_owned();
                let attrs = collect_attrs(&e);
                if depth == 0 {
                    root_tag = Some(tag);
                    root_attrs = attrs;
                } else if depth == 1 && tag == "Build" {
                    build_attrs = Some(attrs);
                } else if depth == 1 && tag == "Items" {
                    items_attrs = Some(attrs);
                } else if in_build && depth == build_depth && tag == "PlayerStat" {
                    record_player_stat(&attrs, &mut stats);
                }
            }
            Ok(Event::End(_)) => {
                if in_build && depth == build_depth {
                    in_build = false;
                }
                depth = depth.saturating_sub(1);
            }
            Ok(Event::Eof) => break,
            Err(err) => return Err(format!("Invalid XML format: {err}")),
            _ => {}
        }
    }

    let root = root_tag.ok_or_else(|| "Empty PoB2 XML payload.".to_string())?;
    if root != "PathOfBuilding2" && root != "PathOfBuilding" {
        return Err(format!("Unsupported build XML root tag: <{root}>"));
    }

    let b_attrs = build_attrs.ok_or_else(|| "Missing <Build> element in PoB XML.".to_string())?;

    // Explicitly reject PoE 1 builds.
    let target_ver = b_attrs
        .get("targetVersion")
        .or_else(|| root_attrs.get("targetVersion"))
        .map(|s| s.trim())
        .unwrap_or("");
    let game_attr = b_attrs
        .get("game")
        .or_else(|| root_attrs.get("game"))
        .map(|s| s.trim().to_lowercase())
        .unwrap_or_default();
    let char_class = b_attrs
        .get("className")
        .map(|s| s.trim().to_string())
        .unwrap_or_default();
    let asc_class = b_attrs
        .get("ascendClassName")
        .map(|s| s.trim().to_string())
        .unwrap_or_default();

    if matches!(game_attr.as_str(), "poe1" | "poe" | "path of exile 1") {
        return Err(
            "PoE 1 Path of Building code detected; please import a PoE 2 (PoB2) code.".to_string(),
        );
    }
    if target_ver.starts_with("3_") {
        return Err(format!(
            "PoE 1 Path of Building code detected (targetVersion={target_ver}); please use PoE 2 (PoB2)."
        ));
    }
    if POE1_ONLY_CLASSES.contains(char_class.to_lowercase().as_str())
        || POE1_ONLY_CLASSES.contains(asc_class.to_lowercase().as_str())
    {
        let shown = if !char_class.is_empty() {
            &char_class
        } else {
            &asc_class
        };
        return Err(format!(
            "PoE 1 class detected ({shown}); please import a PoE 2 (PoB2) code."
        ));
    }

    let level = to_int_py(b_attrs.get("level").map(String::as_str), 1).clamp(1, 100);
    let raw_name = b_attrs.get("name").map(|s| s.trim()).unwrap_or("");
    let name = if !raw_name.is_empty() {
        raw_name.to_string()
    } else if !asc_class.is_empty() {
        asc_class.clone()
    } else if !char_class.is_empty() {
        char_class.clone()
    } else {
        "PoB2 Build".to_string()
    };

    let mut wset = 1;
    let mut found_wset = false;
    for attr in ["activeWeaponSet", "weaponSet", "activeItemSet"] {
        if let Some(raw) = b_attrs.get(attr) {
            let parsed_ws = to_int_py(Some(raw.as_str()), 1);
            if (1..=3).contains(&parsed_ws) {
                wset = parsed_ws;
                found_wset = true;
                break;
            }
        }
    }
    if !found_wset {
        if let Some(i_attrs) = &items_attrs {
            for attr in ["activeWeaponSet", "weaponSet"] {
                if let Some(raw) = i_attrs.get(attr) {
                    let parsed_ws = to_int_py(Some(raw.as_str()), 1);
                    if (1..=3).contains(&parsed_ws) {
                        wset = parsed_ws;
                        break;
                    }
                }
            }
        }
    }

    let get_stat = |keys: &[&str], default: i32| -> i32 {
        for k in keys {
            if let Some(&v) = stats.get(*k) {
                return round_py(v, 0) as i32;
            }
        }
        default
    };

    let fire_res =
        get_stat(&["FireResist", "FireRes"], 0) + get_stat(&["FireResistOverCap"], 0).max(0);
    let cold_res =
        get_stat(&["ColdResist", "ColdRes"], 0) + get_stat(&["ColdResistOverCap"], 0).max(0);
    let light_res = get_stat(&["LightningResist", "LightningRes"], 0)
        + get_stat(&["LightningResistOverCap"], 0).max(0);
    let chaos_res = get_stat(&["ChaosResist", "ChaosRes"], 0);

    let target_fire = get_stat(&["FireResistCap", "FireResistMax"], 75).clamp(-60, 90);
    let target_cold = get_stat(&["ColdResistCap", "ColdResistMax"], 75).clamp(-60, 90);
    let target_light = get_stat(&["LightningResistCap", "LightningResistMax"], 75).clamp(-60, 90);
    let target_chaos = get_stat(&["ChaosResistTarget"], 0).clamp(-60, 90);

    let spirit_total = get_stat(&["Spirit", "SpiritTotal"], 0).max(0);
    let spirit_reserved = if let Some(&v) = stats.get("SpiritReserved") {
        (round_py(v, 0) as i32).max(0)
    } else if let Some(&unres) = stats.get("SpiritUnreserved") {
        if spirit_total > 0 {
            (spirit_total - round_py(unres, 0) as i32).max(0)
        } else {
            0
        }
    } else {
        0
    };

    let raw_preset = b_attrs
        .get("preset")
        .map(|s| s.trim().to_string())
        .unwrap_or_else(|| "custom".to_string());
    let preset_key = if BUILD_PRESETS.contains_key(raw_preset.as_str()) {
        raw_preset
    } else {
        "custom".to_string()
    };

    let final_class = if !asc_class.is_empty() && asc_class.to_lowercase() != "none" {
        asc_class
    } else {
        char_class
    };

    Ok(BuildProfile {
        name,
        preset_key,
        char_class: final_class,
        level,
        weapon_set: wset,
        map_ele_penalty: POE2_DEFAULT_ELE_PENALTY,
        target_fire_res: target_fire,
        target_cold_res: target_cold,
        target_lightning_res: target_light,
        target_chaos_res: target_chaos,
        fire_res,
        cold_res,
        lightning_res: light_res,
        chaos_res,
        req_str: get_stat(&["Str", "Strength"], 0).max(0),
        req_dex: get_stat(&["Dex", "Dexterity"], 0).max(0),
        req_int: get_stat(&["Int", "Intelligence"], 0).max(0),
        spirit_total,
        spirit_reserved,
        source: source.to_string(),
    })
}

fn record_player_stat(attrs: &HashMap<String, String>, stats: &mut HashMap<String, f64>) {
    let Some(stat_key) = attrs
        .get("stat")
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
    else {
        return;
    };
    let raw_val = attrs.get("value").map(|s| s.trim()).unwrap_or("0");
    if let Ok(parsed) = raw_val.parse::<f64>() {
        if parsed.is_finite() {
            stats.insert(stat_key.to_string(), parsed);
        }
    }
}

/// Decode a base64url + zlib compressed PoB2 build code into a `BuildProfile`.
///
/// Decompression is strictly bounded to `5 * 1024 * 1024 + 1` bytes via `.take(...)`
/// to prevent zip-bomb memory exhaustion.
pub fn import_pob2_code(code: &str) -> Result<BuildProfile, String> {
    let mut raw = code.trim();
    if raw.is_empty() {
        return Err("Empty PoB2 code.".to_string());
    }
    if raw.len() >= 5 && raw[..5].eq_ignore_ascii_case("pob2:") {
        raw = raw[5..].trim();
    }
    let compact: String = raw.chars().filter(|c| !c.is_whitespace()).collect();
    if compact.is_empty() {
        return Err("Empty PoB2 code.".to_string());
    }

    let mut normalized = compact.replace('-', "+").replace('_', "/");
    let pad_len = (4 - (normalized.len() % 4)) % 4;
    if pad_len > 0 {
        normalized.extend(std::iter::repeat_n('=', pad_len));
    }

    let compressed = BASE64_STANDARD
        .decode(normalized.as_bytes())
        .map_err(|_| "Invalid base64 encoding in PoB2 code.".to_string())?;

    let decoder = ZlibDecoder::new(compressed.as_slice());
    let mut xml_bytes = Vec::new();
    decoder
        .take((MAX_POB_XML_BYTES + 1) as u64)
        .read_to_end(&mut xml_bytes)
        .map_err(|_| "Failed to decompress zlib PoB2 payload.".to_string())?;

    if xml_bytes.len() > MAX_POB_XML_BYTES {
        return Err("PoB2 payload exceeds maximum allowed size.".to_string());
    }

    let xml_text =
        String::from_utf8(xml_bytes).map_err(|_| "PoB2 XML is not valid UTF-8.".to_string())?;

    parse_pob2_xml(&xml_text, "pob2")
}

/// Import a PoE 2 `.build` JSON file, XML file, or raw PoB2 code string.
pub fn import_build_file(content: &str) -> Result<BuildProfile, String> {
    let cleaned = content.strip_prefix('\u{feff}').unwrap_or(content).trim();
    if cleaned.is_empty() {
        return Err("Empty build file content.".to_string());
    }

    if cleaned.starts_with('{') {
        let parsed: Value = serde_json::from_str(cleaned)
            .map_err(|err| format!("Invalid JSON in .build file: {err}"))?;
        let obj = parsed
            .as_object()
            .ok_or_else(|| "Invalid .build JSON root: expected an object.".to_string())?;

        let game = obj
            .get("game")
            .and_then(Value::as_str)
            .map(|s| s.trim().to_lowercase())
            .unwrap_or_default();
        if matches!(game.as_str(), "poe1" | "poe" | "path of exile 1") {
            return Err("PoE 1 .build file detected; please import a PoE 2 build.".to_string());
        }

        let mut merged = obj.clone();
        for sec_key in [
            "build",
            "character",
            "stats",
            "resistances",
            "attributes",
            "spirit",
        ] {
            if let Some(sec_obj) = obj.get(sec_key).and_then(Value::as_object) {
                for (k, v) in sec_obj {
                    merged.entry(k.clone()).or_insert_with(|| v.clone());
                }
            }
        }

        for (src_key, dst_key) in [
            ("str", "req_str"),
            ("dex", "req_dex"),
            ("int", "req_int"),
            ("class", "char_class"),
            ("className", "char_class"),
            ("fire", "fire_res"),
            ("cold", "cold_res"),
            ("lightning", "lightning_res"),
            ("chaos", "chaos_res"),
        ] {
            if let Some(val) = merged.get(src_key).cloned() {
                merged.entry(dst_key.to_string()).or_insert(val);
            }
        }
        if let Some(spirit_obj) = obj.get("spirit").and_then(Value::as_object) {
            if let Some(total) = spirit_obj.get("total") {
                merged
                    .entry("spirit_total".to_string())
                    .or_insert_with(|| total.clone());
            }
            if let Some(reserved) = spirit_obj.get("reserved") {
                merged
                    .entry("spirit_reserved".to_string())
                    .or_insert_with(|| reserved.clone());
            }
        }

        merged.insert("source".to_string(), Value::String("dotbuild".to_string()));
        return Ok(BuildProfile::from_json_object(&merged));
    }

    if cleaned.starts_with('<') {
        return parse_pob2_xml(cleaned, "dotbuild");
    }

    import_pob2_code(cleaned)
}

/// Persistent atomic JSON store for `BuildProfile`.
#[derive(Debug, Clone)]
pub struct BuildProfileStore {
    path: PathBuf,
}

impl BuildProfileStore {
    pub fn new(path: Option<PathBuf>) -> Self {
        Self {
            path: get_build_profile_path(path.as_deref()),
        }
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn load(&self) -> BuildProfile {
        if !self.path.exists() {
            return BuildProfile::default();
        }
        let Ok(raw) = std::fs::read_to_string(&self.path) else {
            return BuildProfile::default();
        };
        let Ok(Value::Object(map)) = serde_json::from_str::<Value>(&raw) else {
            return BuildProfile::default();
        };
        BuildProfile::from_json_object(&map)
    }

    pub fn save(&self, profile: &BuildProfile) -> std::io::Result<PathBuf> {
        let json = serde_json::to_string_pretty(profile)
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
        atomic_write_text(&self.path, &json)?;
        Ok(self.path.clone())
    }
}

pub fn save_build_profile(profile: &BuildProfile, path: Option<&Path>) -> std::io::Result<PathBuf> {
    BuildProfileStore::new(path.map(Path::to_path_buf)).save(profile)
}

pub fn load_build_profile(path: Option<&Path>) -> BuildProfile {
    BuildProfileStore::new(path.map(Path::to_path_buf)).load()
}

#[cfg(test)]
mod tests {
    use super::*;
    use base64::engine::general_purpose::URL_SAFE_NO_PAD;
    use flate2::write::ZlibEncoder;
    use flate2::Compression;
    use std::io::Write;

    fn encode_pob2(xml: &str) -> String {
        let mut enc = ZlibEncoder::new(Vec::new(), Compression::default());
        enc.write_all(xml.as_bytes()).unwrap();
        let bytes = enc.finish().unwrap();
        URL_SAFE_NO_PAD.encode(bytes)
    }

    #[test]
    fn has_six_presets_and_poe2_penalties() {
        assert_eq!(BUILD_PRESETS.len(), 6);
        assert_eq!(PRESET_ORDER.len(), 6);
        let bp = BuildProfile::default();
        assert_eq!(bp.map_ele_penalty, -60);
        assert_eq!(bp.target_chaos_res, 0);
    }

    #[test]
    fn imports_valid_pob2_code() {
        let xml = r#"
        <PathOfBuilding2>
          <Build className="Ranger" ascendClassName="Deadeye" level="92" activeWeaponSet="2" preset="deadeye_lightning">
            <PlayerStat stat="FireResist" value="75"/>
            <PlayerStat stat="FireResistOverCap" value="20"/>
            <PlayerStat stat="ColdResist" value="75"/>
            <PlayerStat stat="LightningResist" value="75"/>
            <PlayerStat stat="ChaosResist" value="32"/>
            <PlayerStat stat="Str" value="110"/>
            <PlayerStat stat="Dex" value="240"/>
            <PlayerStat stat="Int" value="95"/>
            <PlayerStat stat="Spirit" value="180"/>
            <PlayerStat stat="SpiritReserved" value="120"/>
          </Build>
        </PathOfBuilding2>"#;
        let code = encode_pob2(xml);
        let profile = import_pob2_code(&format!("pob2:{code}")).unwrap();
        assert_eq!(profile.char_class, "Deadeye");
        assert_eq!(profile.level, 92);
        assert_eq!(profile.weapon_set, 2);
        assert_eq!(profile.fire_res, 95);
        assert_eq!(profile.chaos_res, 32);
        assert_eq!(profile.spirit_total, 180);
        assert_eq!(profile.spirit_reserved, 120);
        assert_eq!(profile.source, "pob2");
    }

    #[test]
    fn rejects_poe1_xml_variants() {
        let by_ver = r#"<PathOfBuilding targetVersion="3_14"><Build className="Ranger" level="90"/></PathOfBuilding>"#;
        assert!(import_pob2_code(&encode_pob2(by_ver))
            .unwrap_err()
            .contains("targetVersion=3_14"));

        let by_game =
            r#"<PathOfBuilding game="poe1"><Build className="Witch" level="85"/></PathOfBuilding>"#;
        assert!(import_pob2_code(&encode_pob2(by_game))
            .unwrap_err()
            .contains("PoE 1"));

        let by_class = r#"<PathOfBuilding2><Build className="Marauder" ascendClassName="Juggernaut" level="95"/></PathOfBuilding2>"#;
        assert!(import_pob2_code(&encode_pob2(by_class))
            .unwrap_err()
            .contains("PoE 1 class detected"));
    }

    #[test]
    fn rejects_pob2_zip_bomb_over_5mb() {
        // 5 MiB + 1024 bytes compresses to only a few kilobytes of zlib data.
        let mut enc = ZlibEncoder::new(Vec::new(), Compression::best());
        let chunk = vec![b'A'; 64 * 1024];
        for _ in 0..81 {
            enc.write_all(&chunk).unwrap();
        }
        let compressed = enc.finish().unwrap();
        assert!(compressed.len() < 32 * 1024);
        let code = URL_SAFE_NO_PAD.encode(compressed);
        let err = import_pob2_code(&code).unwrap_err();
        assert!(
            err.contains("exceeds maximum allowed size"),
            "unexpected error: {err}"
        );
    }

    #[test]
    fn store_roundtrips_atomically() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("bp.json");
        let store = BuildProfileStore::new(Some(path));
        let bp = BuildProfile {
            name: "Spark Weaver".to_string(),
            preset_key: "stormweaver_es".to_string(),
            level: 88,
            weapon_set: 3,
            ..Default::default()
        };
        store.save(&bp).unwrap();
        let loaded = store.load();
        assert_eq!(loaded, bp);
    }
}

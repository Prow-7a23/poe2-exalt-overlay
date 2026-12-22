//! Smart search preset chips, known Unique mod templates, live Unique mod extraction,
//! atomic cache persistence, extra payload filters, and human query summaries.
//! Ported 1:1 from `poe2_exalt_overlay/smart_search_presets.py`.

use crate::matcher::StatMatcher;
use once_cell::sync::Lazy;
use poe2_core::config::get_cache_dir;
use poe2_core::data_loader::atomic_write_text;
use poe2_core::i18n::t;
use poe2_core::models::{ModOrigin, TradeListing, UniqueStatOption};
use poe2_core::text::round_py;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};

const PRESET_WEAPON_CLASSES: &[&str] = &[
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
];

const CASTER_WEAPONS: &[&str] = &["Wands", "Sceptres", "Staves", "Foci"];

static UNSIGNED_NUM_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\d+(?:\.\d+)?").unwrap());

/// Verified one-click stat / Vaal / craft preset chip.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SmartPresetChip {
    pub key: &'static str,
    pub label_key: &'static str,
    pub fallback_label: &'static str,
    pub tip_key: &'static str,
    pub fallback_tip: &'static str,
    /// `"VAAL"` | `"UNIQUE"` | `"MAGIC"` | `"RARE"` | `"META"`
    pub group_tag: &'static str,
    /// `"stat"` | `"equipment"` | `"corrupt"` | `"ilvl"` | `"quality"` | `"sockets"`
    pub kind: &'static str,
    pub stat_id: &'static str,
    pub filter_kind: &'static str,
    pub min_val: Option<f64>,
    pub max_val: Option<f64>,
    /// `""` | `"true"` | `"false"`
    pub corrupt_opt: &'static str,
}

impl SmartPresetChip {
    pub fn label(&self) -> String {
        let val = t(self.label_key);
        if val == self.label_key {
            self.fallback_label.to_string()
        } else {
            val
        }
    }

    pub fn tooltip(&self) -> String {
        if self.tip_key.is_empty() {
            return self.fallback_tip.to_string();
        }
        let val = t(self.tip_key);
        if val == self.tip_key {
            self.fallback_tip.to_string()
        } else {
            val
        }
    }
}

#[allow(clippy::too_many_arguments)]
const fn chip(
    key: &'static str,
    label_key: &'static str,
    fallback_label: &'static str,
    tip_key: &'static str,
    fallback_tip: &'static str,
    group_tag: &'static str,
    kind: &'static str,
    stat_id: &'static str,
    filter_kind: &'static str,
    min_val: Option<f64>,
    max_val: Option<f64>,
    corrupt_opt: &'static str,
) -> SmartPresetChip {
    SmartPresetChip {
        key,
        label_key,
        fallback_label,
        tip_key,
        fallback_tip,
        group_tag,
        kind,
        stat_id,
        filter_kind,
        min_val,
        max_val,
        corrupt_opt,
    }
}

/// All `core_stats.json`-verified PoE2 smart preset chips (including real Agnar flat crit/leech IDs).
pub const VERIFIED_CHIPS: &[SmartPresetChip] = &[
    chip(
        "corrupt_yes",
        "studio.chip.corrupt_yes",
        "Vaal / Corrupted",
        "studio.chip.corrupt_yes_tip",
        "Sadece Vaal Orb atılmış (Corrupted) eşyaları ara",
        "VAAL",
        "corrupt",
        "",
        "",
        None,
        None,
        "true",
    ),
    chip(
        "corrupt_no",
        "studio.chip.corrupt_no",
        "Temiz (Vaal Adayı)",
        "studio.chip.corrupt_no_tip",
        "Henüz Vaal atılmamış temiz eşyaları ara (craft / Vaal denemesi için)",
        "VAAL",
        "corrupt",
        "",
        "",
        None,
        None,
        "false",
    ),
    chip(
        "quality_20",
        "studio.chip.quality_20",
        "Kalite ≥20%",
        "studio.chip.quality_20_tip",
        "Yüksek kaliteli (veya Vaal ile +% kalite almış) eşyalar",
        "VAAL",
        "quality",
        "",
        "",
        Some(20.0),
        None,
        "",
    ),
    chip(
        "sockets_2",
        "studio.chip.sockets_2",
        "2+ Soket",
        "studio.chip.sockets_2_tip",
        "Ekstra soketli (Vaal / yüksek değer) eşyalar",
        "VAAL",
        "sockets",
        "",
        "sockets",
        Some(2.0),
        None,
        "",
    ),
    chip(
        "enchant_hit",
        "studio.chip.enchant_hit",
        "Vaal Enchant",
        "studio.chip.enchant_hit_tip",
        "Üzerinde ekstra Enchant / Vaal değiştiricisi olan eşyalar",
        "VAAL",
        "stat",
        "pseudo.pseudo_number_of_enchant_mods",
        "",
        Some(1.0),
        None,
        "",
    ),
    chip(
        "open_prefix",
        "studio.chip.open_prefix",
        "Açık Prefix",
        "studio.chip.open_prefix_tip",
        "Craft yapmaya uygun en az 1 boş ön eki olan eşyalar",
        "MAGIC",
        "stat",
        "pseudo.pseudo_number_of_empty_prefix_mods",
        "",
        Some(1.0),
        None,
        "",
    ),
    chip(
        "open_suffix",
        "studio.chip.open_suffix",
        "Açık Suffix",
        "studio.chip.open_suffix_tip",
        "Craft yapmaya uygun en az 1 boş son eki olan eşyalar",
        "MAGIC",
        "stat",
        "pseudo.pseudo_number_of_empty_suffix_mods",
        "",
        Some(1.0),
        None,
        "",
    ),
    chip(
        "ilvl_81",
        "studio.chip.ilvl_81",
        "iLvl ≥81",
        "studio.chip.ilvl_81_tip",
        "Üst kademe (T1) mod gelebilen yüksek seviye craft tabanı",
        "MAGIC",
        "ilvl",
        "",
        "ilvl",
        Some(81.0),
        None,
        "",
    ),
    chip(
        "pdps",
        "studio.chip.pdps",
        "pDPS ≥",
        "",
        "",
        "RARE",
        "equipment",
        "",
        "pdps",
        Some(300.0),
        None,
        "",
    ),
    chip(
        "dps",
        "studio.chip.dps",
        "DPS ≥",
        "",
        "",
        "RARE",
        "equipment",
        "",
        "dps",
        Some(350.0),
        None,
        "",
    ),
    chip(
        "phys_pct",
        "studio.chip.phys_pct",
        "% Fiziksel",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_1509134228",
        "",
        Some(100.0),
        None,
        "",
    ),
    chip(
        "flat_phys",
        "studio.chip.flat_phys",
        "+Fiziksel",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_1940865751",
        "",
        None,
        None,
        "",
    ),
    chip(
        "aps",
        "studio.chip.aps",
        "Saldırı Hızı",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_210067635",
        "",
        Some(15.0),
        None,
        "",
    ),
    chip(
        "crit_chance",
        "studio.chip.crit_chance",
        "Krit Şans",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_587431675",
        "",
        Some(15.0),
        None,
        "",
    ),
    chip(
        "crit_dmg",
        "studio.chip.crit_dmg",
        "Krit Hasar",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_3556824919",
        "",
        Some(20.0),
        None,
        "",
    ),
    chip(
        "plus_melee",
        "studio.chip.plus_melee",
        "+Melee Skill",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_9187492",
        "",
        Some(2.0),
        None,
        "",
    ),
    chip(
        "plus_proj",
        "studio.chip.plus_proj",
        "+Proj Skill",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_1202301673",
        "",
        Some(2.0),
        None,
        "",
    ),
    chip(
        "plus_spell",
        "studio.chip.plus_spell",
        "+Spell Skill",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_124131830",
        "",
        Some(2.0),
        None,
        "",
    ),
    chip(
        "plus_minion",
        "studio.chip.plus_minion",
        "+Minion Skill",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_2162097452",
        "",
        Some(2.0),
        None,
        "",
    ),
    chip(
        "spell_dmg",
        "studio.chip.spell_dmg",
        "% Büyü Hasar",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_2974417149",
        "",
        Some(60.0),
        None,
        "",
    ),
    chip(
        "cast_speed",
        "studio.chip.cast_speed",
        "Büyü Hızı",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_2891184298",
        "",
        Some(15.0),
        None,
        "",
    ),
    chip(
        "life",
        "studio.chip.life",
        "Toplam Can",
        "",
        "",
        "RARE",
        "stat",
        "pseudo.pseudo_total_life",
        "",
        Some(60.0),
        None,
        "",
    ),
    chip(
        "ele_res",
        "studio.chip.ele_res",
        "Toplam Ele Res",
        "",
        "",
        "RARE",
        "stat",
        "pseudo.pseudo_total_elemental_resistance",
        "",
        Some(50.0),
        None,
        "",
    ),
    chip(
        "all_res",
        "studio.chip.all_res",
        "All Ele Res",
        "",
        "",
        "UNIQUE",
        "stat",
        "explicit.stat_2901986750",
        "",
        Some(10.0),
        None,
        "",
    ),
    chip(
        "chaos_res",
        "studio.chip.chaos_res",
        "Chaos Res",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_2923486259",
        "",
        Some(15.0),
        None,
        "",
    ),
    chip(
        "move_speed",
        "studio.chip.move_speed",
        "Hareket Hızı",
        "",
        "",
        "RARE",
        "stat",
        "pseudo.pseudo_increased_movement_speed",
        "",
        Some(25.0),
        None,
        "",
    ),
    chip(
        "spirit",
        "studio.chip.spirit",
        "+Spirit",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_2704225257",
        "",
        Some(30.0),
        None,
        "",
    ),
    chip(
        "total_es",
        "studio.chip.total_es",
        "Toplam ES",
        "",
        "",
        "RARE",
        "stat",
        "pseudo.pseudo_total_energy_shield",
        "",
        Some(150.0),
        None,
        "",
    ),
    chip(
        "rarity_mf",
        "studio.chip.rarity_mf",
        "Eşya Nadirliği",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_3917489142",
        "",
        Some(15.0),
        None,
        "",
    ),
    chip(
        "all_attr",
        "studio.chip.all_attr",
        "All Attributes",
        "",
        "",
        "UNIQUE",
        "stat",
        "explicit.stat_2897413282",
        "",
        None,
        None,
        "",
    ),
    chip(
        "strength",
        "studio.chip.strength",
        "+Güç (Str)",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_4080418644",
        "",
        Some(20.0),
        None,
        "",
    ),
    chip(
        "dexterity",
        "studio.chip.dexterity",
        "+Çeviklik (Dex)",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_3261801346",
        "",
        Some(20.0),
        None,
        "",
    ),
    chip(
        "intelligence",
        "studio.chip.intelligence",
        "+Zeka (Int)",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_328541901",
        "",
        Some(20.0),
        None,
        "",
    ),
    chip(
        "charm_slot",
        "studio.chip.charm_slot",
        "+Charm Slot",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_554899692",
        "",
        Some(2.0),
        None,
        "",
    ),
    chip(
        "flat_crit",
        "studio.chip.flat_crit",
        "+Krit Şans",
        "studio.chip.flat_crit_tip",
        "Unique/yerel +#% to Critical Hit Chance",
        "UNIQUE",
        "stat",
        "explicit.stat_518292764",
        "",
        Some(6.0),
        None,
        "",
    ),
    chip(
        "flat_crit_dmg",
        "studio.chip.flat_crit_dmg",
        "+Krit Hasar",
        "studio.chip.flat_crit_dmg_tip",
        "Unique/yerel +#% to Critical Damage Bonus",
        "UNIQUE",
        "stat",
        "explicit.stat_2694482655",
        "",
        Some(13.0),
        None,
        "",
    ),
    chip(
        "life_leech",
        "studio.chip.life_leech",
        "Can Çalma %",
        "studio.chip.life_leech_tip",
        "Leeches #% of Physical Damage as Life",
        "UNIQUE",
        "stat",
        "implicit.stat_55876295",
        "",
        Some(8.0),
        None,
        "",
    ),
    chip(
        "ele_dmg_atk",
        "studio.chip.ele_dmg_atk",
        "% Ele Atak",
        "",
        "",
        "RARE",
        "stat",
        "explicit.stat_387439868",
        "",
        Some(25.0),
        None,
        "",
    ),
];

pub fn find_verified_chip(key: &str) -> Option<SmartPresetChip> {
    VERIFIED_CHIPS.iter().find(|c| c.key == key).cloned()
}

const UNIQUE_ROLL_KEYS: &[(&str, &[&str])] = &[
    (
        "agnar",
        &[
            "flat_crit",
            "flat_crit_dmg",
            "life_leech",
            "sockets_2",
            "corrupt_yes",
        ],
    ),
    (
        "painter's servant",
        &["ele_res", "sockets_2", "enchant_hit", "corrupt_yes"],
    ),
    (
        "headhunter",
        &["life", "strength", "dexterity", "corrupt_yes"],
    ),
    ("astramentis", &["all_attr", "enchant_hit", "corrupt_yes"]),
    (
        "morior invictus",
        &["all_res", "all_attr", "sockets_2", "corrupt_yes"],
    ),
    ("ingenuity", &["charm_slot", "corrupt_yes"]),
    (
        "hand of wisdom and action",
        &["intelligence", "dexterity", "sockets_2", "corrupt_yes"],
    ),
    (
        "pillar of the caged god",
        &["all_attr", "strength", "sockets_2", "corrupt_yes"],
    ),
    ("widowhail", &["sockets_2", "quality_20", "corrupt_yes"]),
    ("temporalis", &["all_res", "sockets_2", "corrupt_yes"]),
];

/// Verified built-in signature mods for popular Uniques (shown immediately before live scan).
pub fn known_unique_mods_table() -> HashMap<String, Vec<UniqueStatOption>> {
    let mut map = HashMap::new();
    map.insert(
        "agnar".to_string(),
        vec![
            UniqueStatOption {
                stat_id: "explicit.stat_518292764".to_string(),
                label: "+#% to Critical Hit Chance".to_string(),
                origin: "explicit".to_string(),
                obs_min: None,
                obs_max: None,
                variable: true,
            },
            UniqueStatOption {
                stat_id: "explicit.stat_2694482655".to_string(),
                label: "+#% to Critical Damage Bonus".to_string(),
                origin: "explicit".to_string(),
                obs_min: None,
                obs_max: None,
                variable: true,
            },
            UniqueStatOption {
                stat_id: "implicit.stat_55876295".to_string(),
                label: "Leeches #% of Physical Damage as Life".to_string(),
                origin: "implicit".to_string(),
                obs_min: None,
                obs_max: None,
                variable: true,
            },
            UniqueStatOption {
                stat_id: "explicit.stat_1893592604".to_string(),
                label: "Hits with this Weapon have # to # Added Cold Damage per Player Level"
                    .to_string(),
                origin: "explicit".to_string(),
                obs_min: None,
                obs_max: None,
                variable: true,
            },
            UniqueStatOption {
                stat_id: "explicit.stat_4154621190".to_string(),
                label: "Hits with this Weapon Penetrate #% Cold Resistance against Frozen Enemies"
                    .to_string(),
                origin: "explicit".to_string(),
                obs_min: None,
                obs_max: None,
                variable: false,
            },
        ],
    );
    map
}

fn push_unique_keys(dst: &mut Vec<&'static str>, keys: &[&'static str]) {
    for &k in keys {
        if !dst.contains(&k) {
            dst.push(k);
        }
    }
}

fn keys_to_chips(keys: &[&'static str]) -> Vec<SmartPresetChip> {
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for &k in keys {
        if seen.insert(k) {
            if let Some(c) = find_verified_chip(k) {
                out.push(c);
                if out.len() >= 8 {
                    break;
                }
            }
        }
    }
    out
}

/// Return up to 8 context-aware smart preset chips for `(item_class, rarity, unique_name)`.
pub fn get_smart_presets(
    item_class: &str,
    rarity: &str,
    unique_name: &str,
) -> Vec<SmartPresetChip> {
    let cls = item_class.trim();
    let rar = rarity.trim().to_lowercase();
    let u_low = unique_name.trim().to_lowercase();

    let mut keys: Vec<&'static str> = Vec::new();

    // 1. Known Unique signature roll shortcuts
    if !u_low.is_empty() {
        for &(known_name, r_keys) in UNIQUE_ROLL_KEYS {
            if u_low == known_name
                || u_low.starts_with(&format!("{known_name} "))
                || u_low.starts_with(&format!("{known_name}("))
            {
                keys.extend_from_slice(r_keys);
                break;
            }
        }
    }

    // 2. General Unique mode
    if rar == "unique" {
        push_unique_keys(
            &mut keys,
            &[
                "corrupt_yes",
                "corrupt_no",
                "enchant_hit",
                "sockets_2",
                "quality_20",
            ],
        );
        return keys_to_chips(&keys);
    }

    // 3. Magic / Normal crafting bases
    if matches!(rar.as_str(), "magic" | "normal") {
        keys.extend_from_slice(&["ilvl_81", "open_prefix", "open_suffix", "corrupt_no"]);
        if CASTER_WEAPONS.contains(&cls) {
            keys.extend_from_slice(&["plus_spell", "spell_dmg", "cast_speed", "spirit"]);
        } else if PRESET_WEAPON_CLASSES.contains(&cls) {
            let plus_key = if cls.contains("Bow") || cls.contains("Crossbow") {
                "plus_proj"
            } else {
                "plus_melee"
            };
            keys.extend_from_slice(&["phys_pct", "flat_phys", "aps", plus_key]);
        } else if cls == "Boots" {
            keys.extend_from_slice(&["move_speed", "life", "ele_res"]);
        } else if cls == "Amulets" {
            keys.extend_from_slice(&["spirit", "plus_spell", "all_attr", "rarity_mf"]);
        } else if cls == "Belts" {
            keys.extend_from_slice(&["charm_slot", "life", "ele_res"]);
        } else {
            keys.extend_from_slice(&["life", "ele_res", "rarity_mf"]);
        }
        return keys_to_chips(&keys);
    }

    // 4. Flasks & Charms (strictly exclude irrelevant sockets/armour/move speed chips)
    if matches!(cls, "Life Flasks" | "Mana Flasks" | "Flasks") {
        return keys_to_chips(&["quality_20", "corrupt_yes", "corrupt_no"]);
    }
    if cls == "Charms" {
        return keys_to_chips(&["corrupt_yes", "corrupt_no"]);
    }

    // 5. Rare / Any endgame meta shortcuts
    if CASTER_WEAPONS.contains(&cls) {
        keys.extend_from_slice(&[
            "plus_spell",
            "spell_dmg",
            "cast_speed",
            "crit_dmg",
            "spirit",
            "plus_minion",
            "corrupt_yes",
            "open_suffix",
        ]);
    } else if PRESET_WEAPON_CLASSES.contains(&cls) {
        let proj_or_melee = if matches!(cls, "Bows" | "Crossbows") {
            "plus_proj"
        } else {
            "plus_melee"
        };
        keys.extend_from_slice(&[
            "pdps",
            "dps",
            "phys_pct",
            "aps",
            "crit_chance",
            proj_or_melee,
            "sockets_2",
            "corrupt_yes",
        ]);
    } else {
        match cls {
            "Boots" => keys.extend_from_slice(&[
                "move_speed",
                "life",
                "ele_res",
                "chaos_res",
                "total_es",
                "rarity_mf",
                "corrupt_yes",
                "open_suffix",
            ]),
            "Gloves" => keys.extend_from_slice(&[
                "aps",
                "life",
                "ele_res",
                "plus_melee",
                "rarity_mf",
                "crit_dmg",
                "sockets_2",
                "corrupt_yes",
            ]),
            "Helmets" => keys.extend_from_slice(&[
                "life",
                "ele_res",
                "total_es",
                "rarity_mf",
                "plus_minion",
                "crit_chance",
                "sockets_2",
                "corrupt_yes",
            ]),
            "Body Armours" => keys.extend_from_slice(&[
                "life",
                "ele_res",
                "spirit",
                "total_es",
                "chaos_res",
                "sockets_2",
                "corrupt_yes",
                "open_prefix",
            ]),
            "Amulets" => keys.extend_from_slice(&[
                "spirit",
                "life",
                "ele_res",
                "plus_spell",
                "plus_melee",
                "rarity_mf",
                "all_attr",
                "corrupt_yes",
            ]),
            "Rings" => keys.extend_from_slice(&[
                "life",
                "ele_res",
                "chaos_res",
                "ele_dmg_atk",
                "rarity_mf",
                "all_attr",
                "open_suffix",
                "corrupt_yes",
            ]),
            "Belts" => keys.extend_from_slice(&[
                "life",
                "ele_res",
                "charm_slot",
                "strength",
                "chaos_res",
                "corrupt_yes",
                "corrupt_no",
            ]),
            "Jewels" => keys.extend_from_slice(&[
                "crit_chance",
                "crit_dmg",
                "aps",
                "spell_dmg",
                "corrupt_yes",
                "corrupt_no",
            ]),
            _ => keys.extend_from_slice(&[
                "life",
                "ele_res",
                "move_speed",
                "spirit",
                "rarity_mf",
                "sockets_2",
                "corrupt_yes",
                "corrupt_no",
            ]),
        }
    }

    keys_to_chips(&keys)
}

/// Format a single-line human-readable query summary for the Search Studio pill.
pub fn format_human_query_summary(
    payload: Option<&Value>,
    conditions: Option<&[String]>,
    corrupt_state: &str,
) -> String {
    let Some(q_obj) = payload
        .and_then(|p| p.get("query"))
        .and_then(Value::as_object)
    else {
        return String::new();
    };
    let mut parts = Vec::new();
    let name = q_obj
        .get("name")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim();
    let q_type = q_obj
        .get("type")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim();
    let term = q_obj
        .get("term")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim();

    if !name.is_empty() && !q_type.is_empty() && q_type.to_lowercase() != name.to_lowercase() {
        parts.push(format!("{name} ({q_type})"));
    } else if !name.is_empty() {
        parts.push(name.to_string());
    } else if !q_type.is_empty() {
        parts.push(q_type.to_string());
    } else if !term.is_empty() {
        parts.push(format!("\"{term}\""));
    }

    if let Some(conds) = conditions {
        parts.extend(conds.iter().cloned());
    }

    let corr_opt = q_obj
        .get("filters")
        .and_then(|f| f.get("misc_filters"))
        .and_then(|m| m.get("filters"))
        .and_then(|f| f.get("corrupted"))
        .and_then(|c| c.get("option"))
        .and_then(Value::as_str)
        .map(str::to_lowercase)
        .unwrap_or_else(|| corrupt_state.to_string());

    if corr_opt == "true" {
        let c_txt = "Corrupted (Vaal)".to_string();
        if !parts.contains(&c_txt) {
            parts.push(c_txt);
        }
    } else if corr_opt == "false" {
        let c_txt = "Uncorrupted".to_string();
        if !parts.contains(&c_txt) {
            parts.push(c_txt);
        }
    }

    parts.join("  ·  ")
}

fn normalize_unique_key(unique_name: &str) -> String {
    unique_name
        .trim()
        .to_lowercase()
        .replace('’', "'")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

fn default_unique_cache_path() -> PathBuf {
    get_cache_dir().join("unique_mod_cache.json")
}

/// Load persisted Unique mod options from JSON cache.
pub fn load_unique_mod_cache(path: Option<&Path>) -> HashMap<String, Vec<UniqueStatOption>> {
    let target = path
        .map(Path::to_path_buf)
        .unwrap_or_else(default_unique_cache_path);
    let Ok(raw) = std::fs::read_to_string(target) else {
        return HashMap::new();
    };
    let Ok(parsed) = serde_json::from_str::<HashMap<String, Vec<Value>>>(&raw) else {
        return HashMap::new();
    };
    let mut out = HashMap::new();
    for (k, items) in parsed {
        let opts: Vec<UniqueStatOption> = items
            .into_iter()
            .filter_map(|v| serde_json::from_value::<UniqueStatOption>(v).ok())
            .filter(|o| !o.stat_id.trim().is_empty() && !o.label.trim().is_empty())
            .collect();
        if !opts.is_empty() {
            out.insert(normalize_unique_key(&k), opts);
        }
    }
    out
}

/// Atomically persist Unique mod options via `poe2_core::data_loader::atomic_write_text`.
pub fn save_unique_mod_cache(cache: &HashMap<String, Vec<UniqueStatOption>>, path: Option<&Path>) {
    let target = path
        .map(Path::to_path_buf)
        .unwrap_or_else(default_unique_cache_path);
    let payload: HashMap<&String, &Vec<UniqueStatOption>> =
        cache.iter().filter(|(_, opts)| !opts.is_empty()).collect();
    if let Ok(json_str) = serde_json::to_string_pretty(&payload) {
        let _ = atomic_write_text(&target, &json_str);
    }
}

fn sort_unique_options(opts: &mut [UniqueStatOption]) {
    opts.sort_by(|a, b| {
        (!a.variable, a.origin != "explicit", a.label.to_lowercase()).cmp(&(
            !b.variable,
            b.origin != "explicit",
            b.label.to_lowercase(),
        ))
    });
}

/// Merge built-in verified Unique mods with cached observed roll bounds.
pub fn get_known_unique_mods(
    unique_name: &str,
    cache_path: Option<&Path>,
) -> Vec<UniqueStatOption> {
    let key = normalize_unique_key(unique_name);
    if key.is_empty() {
        return Vec::new();
    }
    let mut merged: HashMap<String, UniqueStatOption> = HashMap::new();
    for (known_k, opts) in known_unique_mods_table() {
        if key == known_k
            || key.starts_with(&format!("{known_k} "))
            || key.starts_with(&format!("{known_k}("))
        {
            for opt in opts {
                merged.insert(opt.stat_id.clone(), opt);
            }
            break;
        }
    }
    let cache = load_unique_mod_cache(cache_path);
    let cached_opts = cache.get(&key).or_else(|| {
        cache
            .iter()
            .find(|(ck, _)| {
                key.starts_with(&format!("{ck} ")) || key.starts_with(&format!("{ck}("))
            })
            .map(|(_, v)| v)
    });
    if let Some(opts) = cached_opts {
        for opt in opts {
            if let Some(prev) = merged.get(&opt.stat_id).cloned() {
                merged.insert(
                    prev.stat_id.clone(),
                    UniqueStatOption {
                        stat_id: prev.stat_id,
                        label: if prev.label.is_empty() {
                            opt.label.clone()
                        } else {
                            prev.label
                        },
                        origin: if prev.origin.is_empty() {
                            opt.origin.clone()
                        } else {
                            prev.origin
                        },
                        obs_min: opt.obs_min.or(prev.obs_min),
                        obs_max: opt.obs_max.or(prev.obs_max),
                        variable: prev.variable || opt.variable,
                    },
                );
            } else {
                merged.insert(opt.stat_id.clone(), opt.clone());
            }
        }
    }
    let mut out: Vec<UniqueStatOption> = merged.into_values().collect();
    sort_unique_options(&mut out);
    out
}

fn mod_template_label(text: &str) -> String {
    let clean = text.split_whitespace().collect::<Vec<_>>().join(" ");
    if clean.is_empty() {
        return String::new();
    }
    UNSIGNED_NUM_RE.replace_all(&clean, "#").into_owned()
}

fn mod_numeric_value(values: &[f64]) -> Option<f64> {
    match values.len() {
        0 => None,
        1 => Some(values[0]),
        2 => Some(round_py((values[0] + values[1]) / 2.0, 2)),
        _ => Some(values[0]),
    }
}

/// Extract variable/fixed mods and observed roll ranges from live Trade2 listings for a Unique.
pub fn extract_unique_stat_options(
    unique_name: &str,
    listings: &[TradeListing],
    matcher: &StatMatcher,
    cache_path: Option<&Path>,
    persist: bool,
) -> Vec<UniqueStatOption> {
    let key = normalize_unique_key(unique_name);
    if key.is_empty() {
        return Vec::new();
    }
    let known: HashMap<String, UniqueStatOption> = get_known_unique_mods(&key, cache_path)
        .into_iter()
        .map(|o| (o.stat_id.clone(), o))
        .collect();
    let mut obs_values: HashMap<String, Vec<f64>> = HashMap::new();
    let mut obs_order: Vec<String> = Vec::new();
    let mut meta: HashMap<String, (String, String)> = known
        .iter()
        .map(|(sid, opt)| (sid.clone(), (opt.label.clone(), opt.origin.clone())))
        .collect();

    for lst in listings {
        let Some(parsed) = &lst.parsed_item else {
            continue;
        };
        for item_mod in &parsed.mods {
            if !matches!(item_mod.origin, ModOrigin::Implicit | ModOrigin::Explicit) {
                continue;
            }
            let Some(num) = mod_numeric_value(&item_mod.values) else {
                continue;
            };
            let (Some(stat_id), is_inv, _) = matcher.match_mod(item_mod, &parsed.item_class) else {
                continue;
            };
            if is_inv || stat_id.starts_with("skill.") {
                continue;
            }
            if !obs_values.contains_key(&stat_id) {
                obs_order.push(stat_id.clone());
            }
            obs_values.entry(stat_id.clone()).or_default().push(num);
            meta.entry(stat_id.clone()).or_insert_with(|| {
                let src = if item_mod.clean_text.is_empty() {
                    &item_mod.raw_text
                } else {
                    &item_mod.clean_text
                };
                let lbl = mod_template_label(src);
                let final_lbl = if lbl.is_empty() { stat_id.clone() } else { lbl };
                (final_lbl, item_mod.origin.as_str().to_string())
            });
        }
    }

    let mut all_ids = obs_order;
    for sid in known.keys() {
        if !all_ids.contains(sid) {
            all_ids.push(sid.clone());
        }
    }

    let mut results = Vec::new();
    for sid in all_ids {
        let (lbl, orig) = meta
            .get(&sid)
            .cloned()
            .unwrap_or_else(|| (sid.clone(), "explicit".to_string()));
        let prev = known.get(&sid);
        let (cur_min, cur_max, is_var) = if let Some(vals) = obs_values.get(&sid) {
            let mut min_v = vals.iter().copied().fold(f64::INFINITY, f64::min);
            let mut max_v = vals.iter().copied().fold(f64::NEG_INFINITY, f64::max);
            min_v = round_py(min_v, 2);
            max_v = round_py(max_v, 2);
            if let Some(p) = prev {
                if let Some(pm) = p.obs_min {
                    min_v = min_v.min(pm);
                }
                if let Some(px) = p.obs_max {
                    max_v = max_v.max(px);
                }
            }
            let variable = (min_v != max_v) || prev.is_some_and(|p| p.variable);
            (Some(min_v), Some(max_v), variable)
        } else if let Some(p) = prev {
            (p.obs_min, p.obs_max, p.variable)
        } else {
            continue;
        };
        results.push(UniqueStatOption {
            stat_id: sid,
            label: lbl,
            origin: orig,
            obs_min: cur_min,
            obs_max: cur_max,
            variable: is_var,
        });
    }

    sort_unique_options(&mut results);
    if persist && !results.is_empty() {
        let mut cache = load_unique_mod_cache(cache_path);
        cache.insert(key, results.clone());
        save_unique_mod_cache(&cache, cache_path);
    }
    results
}

/// Stat filter entry passed to `apply_extra_filters_to_payload`.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct ExtraStatFilter {
    #[serde(alias = "id")]
    pub stat_id: String,
    #[serde(default)]
    pub min: Option<f64>,
    #[serde(default)]
    pub max: Option<f64>,
}

/// Apply extra stat min/max filters, Corrupted state, and minimum rune sockets to a Trade2 payload.
pub fn apply_extra_filters_to_payload(
    payload: &Value,
    stat_filters: &[ExtraStatFilter],
    corrupt_state: &str,
    min_sockets: i32,
) -> Value {
    let mut out = payload.clone();
    let Some(root) = out.as_object_mut() else {
        return out;
    };
    let q_val = root
        .entry("query")
        .or_insert_with(|| Value::Object(Map::new()));
    let Some(q_obj) = q_val.as_object_mut() else {
        return out;
    };

    let stats_val = q_obj
        .entry("stats")
        .or_insert_with(|| json!([{ "type": "and", "filters": [] }]));
    if !matches!(
        stats_val.as_array().and_then(|a| a.first()),
        Some(Value::Object(_))
    ) {
        *stats_val = json!([{ "type": "and", "filters": [] }]);
    }
    if let Some(grp0) = stats_val
        .as_array_mut()
        .and_then(|a| a.first_mut())
        .and_then(Value::as_object_mut)
    {
        let grp_filters_val = grp0
            .entry("filters")
            .or_insert_with(|| Value::Array(Vec::new()));
        if let Some(grp_filters) = grp_filters_val.as_array_mut() {
            let mut existing_ids: HashSet<String> = grp_filters
                .iter()
                .filter_map(|f| f.get("id").and_then(Value::as_str).map(str::to_string))
                .collect();
            for flt in stat_filters {
                let sid = flt.stat_id.trim();
                if sid.is_empty() {
                    continue;
                }
                let mut val_obj = Map::new();
                if let Some(min_v) = flt.min {
                    val_obj.insert("min".to_string(), json!(min_v));
                }
                if let Some(max_v) = flt.max {
                    val_obj.insert("max".to_string(), json!(max_v));
                }
                if val_obj.is_empty() {
                    continue;
                }
                let entry = json!({
                    "id": sid,
                    "value": Value::Object(val_obj),
                });
                if existing_ids.contains(sid) {
                    if let Some(slot) = grp_filters
                        .iter_mut()
                        .find(|cur| cur.get("id").and_then(Value::as_str) == Some(sid))
                    {
                        *slot = entry;
                    }
                } else {
                    grp_filters.push(entry);
                    existing_ids.insert(sid.to_string());
                }
            }
        }
    }

    let c_state = corrupt_state.trim().to_lowercase();
    if matches!(c_state.as_str(), "true" | "false") {
        let filters = q_obj
            .entry("filters")
            .or_insert_with(|| Value::Object(Map::new()));
        if let Some(f_obj) = filters.as_object_mut() {
            let misc = f_obj
                .entry("misc_filters")
                .or_insert_with(|| Value::Object(Map::new()));
            if let Some(m_obj) = misc.as_object_mut() {
                let inner = m_obj
                    .entry("filters")
                    .or_insert_with(|| Value::Object(Map::new()));
                if let Some(i_obj) = inner.as_object_mut() {
                    i_obj.insert("corrupted".to_string(), json!({ "option": c_state }));
                }
            }
        }
    }

    if min_sockets > 0 {
        let filters = q_obj
            .entry("filters")
            .or_insert_with(|| Value::Object(Map::new()));
        if let Some(f_obj) = filters.as_object_mut() {
            let equip = f_obj
                .entry("equipment_filters")
                .or_insert_with(|| Value::Object(Map::new()));
            if let Some(e_obj) = equip.as_object_mut() {
                let inner = e_obj
                    .entry("filters")
                    .or_insert_with(|| Value::Object(Map::new()));
                if let Some(i_obj) = inner.as_object_mut() {
                    i_obj.insert("rune_sockets".to_string(), json!({ "min": min_sockets }));
                }
            }
        }
    }

    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unique_mod_cache_round_trips_atomically() {
        let dir = std::env::temp_dir().join(format!("poe2_matcher_test_{}", std::process::id()));
        let path = dir.join("unique_mod_cache.json");
        let mut cache = HashMap::new();
        cache.insert(
            "agnar".to_string(),
            get_known_unique_mods("Agnar", Some(&path)),
        );
        save_unique_mod_cache(&cache, Some(&path));
        let loaded = load_unique_mod_cache(Some(&path));
        assert_eq!(loaded["agnar"].len(), 5);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn human_summary_formats_name_type_and_corrupted() {
        let payload = json!({
            "query": {
                "name": "Agnar",
                "type": "Runemastered Vampiric Longsword",
                "filters": { "misc_filters": { "filters": { "corrupted": { "option": "true" } } } }
            }
        });
        let conds = vec!["iLvl ≥ 80".to_string()];
        assert_eq!(
            format_human_query_summary(Some(&payload), Some(&conds), ""),
            "Agnar (Runemastered Vampiric Longsword)  ·  iLvl ≥ 80  ·  Corrupted (Vaal)"
        );
    }
}

//! PoE2 mod matcher, Trade2 query builder, trial query builder, and URL helpers.
//! Ported 1:1 from `poe2_exalt_overlay/stat_matcher.py` using pure `regex` (no lookarounds).

use crate::catalog::{fmt_num_py, load_core_stats, load_item_names, RawStatEntry};
use once_cell::sync::Lazy;
use percent_encoding::{utf8_percent_encode, AsciiSet, NON_ALPHANUMERIC};
use poe2_core::config::get_cache_dir;
use poe2_core::i18n::t_args;
use poe2_core::models::{EconomyQuote, ItemMod, ModOrigin, ParsedItem, TradeFilterRow};
use poe2_core::text::round_py;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::PathBuf;
use std::sync::RwLock;

/// Python `urllib.parse.quote(s)` default safe set: `A-Za-z0-9_.-~/`.
pub(crate) const PYTHON_QUOTE_SAFE_SLASH: &AsciiSet = &NON_ALPHANUMERIC
    .remove(b'-')
    .remove(b'_')
    .remove(b'.')
    .remove(b'~')
    .remove(b'/');

/// Python `urllib.parse.quote(s, safe='')` safe set: `A-Za-z0-9_.-~`.
pub(crate) const PYTHON_QUOTE_SAFE_NONE: &AsciiSet = &NON_ALPHANUMERIC
    .remove(b'-')
    .remove(b'_')
    .remove(b'.')
    .remove(b'~');

pub fn python_quote(input: &str, safe_slash: bool) -> String {
    let set = if safe_slash {
        PYTHON_QUOTE_SAFE_SLASH
    } else {
        PYTHON_QUOTE_SAFE_NONE
    };
    utf8_percent_encode(input, set).to_string()
}

pub const CATEGORIES: &[(&str, &str)] = &[
    ("Gloves", "armour.gloves"),
    ("Boots", "armour.boots"),
    ("Helmets", "armour.helmet"),
    ("Body Armours", "armour.chest"),
    ("Shields", "armour.shield"),
    ("Foci", "armour.focus"),
    ("Bucklers", "armour.buckler"),
    ("Quivers", "armour.quiver"),
    ("Rings", "accessory.ring"),
    ("Amulets", "accessory.amulet"),
    ("Belts", "accessory.belt"),
    ("Jewel", "jewel"),
    ("Jewels", "jewel"),
    ("Bows", "weapon.bow"),
    ("Crossbows", "weapon.crossbow"),
    ("Wands", "weapon.wand"),
    ("Sceptres", "weapon.sceptre"),
    ("Staves", "weapon.staff"),
    ("Quarterstaves", "weapon.warstaff"),
    ("Claws", "weapon.claw"),
    ("Daggers", "weapon.dagger"),
    ("One Hand Swords", "weapon.onesword"),
    ("One Hand Axes", "weapon.oneaxe"),
    ("One Hand Maces", "weapon.onemace"),
    ("Spears", "weapon.spear"),
    ("Flails", "weapon.flail"),
    ("Two Hand Swords", "weapon.twosword"),
    ("Two Hand Axes", "weapon.twoaxe"),
    ("Two Hand Maces", "weapon.twomace"),
    ("Talismans", "weapon.talisman"),
    ("Traps", "weapon.trap"),
    ("Targes", "armour.shield"),
    ("Tower Shields", "armour.shield"),
    ("Crest Shields", "armour.shield"),
    ("Life Flasks", "flask.life"),
    ("Mana Flasks", "flask.mana"),
    ("Flasks", "flask"),
    ("Charms", "flask.charm"),
    ("Waystones", "map.waystone"),
    ("Maps", "map"),
    ("Precursor Tablets", "map.tablet"),
    ("Tablets", "map.tablet"),
    ("Tablet", "map.tablet"),
    ("Map Fragments", "map.fragment"),
    ("Pinnacle Keys", "map.fragment"),
    ("Relics", "sanctum.relic"),
    ("Sanctum Relics", "sanctum.relic"),
    ("Skill Gems", "gem.activegem"),
    ("Support Gems", "gem.supportgem"),
    ("Spirit Gems", "gem.spiritgem"),
    ("Uncut Skill Gems", "gem"),
    ("Uncut Support Gems", "gem"),
    ("Uncut Spirit Gems", "gem"),
    ("All Weapons", "weapon"),
    ("One Hand Weapons", "weapon.one"),
    ("One Hand Melee", "weapon.onemelee"),
    ("Two Hand Melee", "weapon.twomelee"),
    ("All Armour", "armour"),
    ("All Accessories", "accessory"),
];

pub const WEAPON_CLASSES: &[&str] = &[
    "All Weapons",
    "One Hand Weapons",
    "One Hand Melee",
    "Two Hand Melee",
    "Bows",
    "Crossbows",
    "Wands",
    "Sceptres",
    "Staves",
    "Quarterstaves",
    "Claws",
    "Daggers",
    "One Hand Swords",
    "One Hand Axes",
    "One Hand Maces",
    "Spears",
    "Flails",
    "Two Hand Swords",
    "Two Hand Axes",
    "Two Hand Maces",
    "Talismans",
    "Traps",
];

pub const ARMOUR_CLASSES: &[&str] = &[
    "Gloves",
    "Boots",
    "Helmets",
    "Body Armours",
    "Shields",
    "Targes",
    "Tower Shields",
    "Crest Shields",
    "Foci",
    "Bucklers",
];

const VALID_EQUIPMENT_FILTERS: &[&str] = &[
    "dps",
    "pdps",
    "edps",
    "crit",
    "aps",
    "damage",
    "ar",
    "ev",
    "es",
    "ward",
    "block",
    "spirit",
    "rune_sockets",
];

const INT_FILTER_KEYS: &[&str] = &[
    "ar",
    "ev",
    "es",
    "ward",
    "ilvl",
    "quality",
    "gem_level",
    "rune_sockets",
];

const MAP_FILTER_KINDS: &[&str] = &[
    "map_tier",
    "map_revives",
    "map_packsize",
    "map_bonus",
    "map_iir",
    "map_magic_monsters",
    "map_rare_monsters",
];

const WEAPON_ONLY_LOCAL_KEYWORDS: &[&str] = &[
    "increased physical damage",
    "adds # to # physical damage",
    "adds # to # fire damage",
    "adds # to # cold damage",
    "adds # to # lightning damage",
    "adds # to # chaos damage",
    "increased attack speed",
    "to critical hit chance",
    "to critical strike chance",
    "increased critical hit chance",
    "increased critical strike chance",
];

const LOW_VALUE_PATTERNS: &[&str] = &[
    "light radius",
    "thorns",
    "stun threshold",
    "stun recovery",
    "attribute requirements",
    "reduced attribute",
    "life on kill",
    "mana on kill",
];

const LOCAL_WEAPON_MODS: &[&str] = &[
    "increased physical damage",
    "adds # to # physical damage",
    "adds # to # fire damage",
    "adds # to # cold damage",
    "adds # to # lightning damage",
    "adds # to # chaos damage",
    "increased attack speed",
    "to critical hit chance",
    "to critical strike chance",
];

const LOCAL_ARMOUR_MODS: &[&str] = &[
    "increased armour",
    "increased evasion",
    "increased energy shield",
    "to armour",
    "to evasion rating",
    "to maximum energy shield",
    "increased armour and evasion",
    "increased armour and energy shield",
    "increased evasion and energy shield",
    "increased armour, evasion and energy shield",
    "to chance to block",
];

const INTRINSIC_NO_TRADE_SKILLS: &[&str] = &[
    "grants skill: parry",
    "grants skill: raise shield",
    "grants skill: spear throw",
];

const SUPPORTED_TRADE2_GROUPS: &[&str] = &[
    "explicit",
    "pseudo",
    "implicit",
    "skill",
    "fractured",
    "desecrated",
    "rune",
    "enchant",
    "crafted",
    "sanctum",
];

const NON_LOCAL_SCOPE_MARKERS: &[&str] = &[
    "from equipped",
    "while ",
    " on enemies",
    " to allies",
    " for minions",
    "minions have",
    "minions deal",
    " with ",
    " for ",
    " if ",
    " per ",
    " when ",
    " during ",
    " against ",
    " in map",
    " in your presence",
];

const ARMOUR_LOCAL_KEYWORDS: &[&str] = &[
    "increased armour",
    "to armour",
    "increased evasion",
    "to evasion rating",
    "increased energy shield",
    "to maximum energy shield",
    "increased block chance",
    "to chance to block",
    "to block chance",
];

const POLARITY_SWAP_PAIRS: &[(&str, &str)] = &[
    (" increased ", " reduced "),
    (" more ", " less "),
    (" faster ", " slower "),
];

const HIGH_PRI_KEYWORDS: &[&str] = &[
    "#% increased physical damage",
    "adds # to # physical damage",
    "#% increased attack speed",
    "# to maximum life",
    "#% total elemental resistance",
    "#% increased movement speed",
    "# to spirit",
    "# to level of all",
    "#% to critical",
    "#% increased spell damage",
    "#% increased cast speed",
    "#% increased rarity",
    "# to all attributes",
    "#% to chaos resistance",
    "# to maximum energy shield",
    "# to armour",
    "# to evasion",
];

const STAT_SEARCH_ALIASES: &[(&str, &str)] = &[
    ("attack speed", "saldırı hızı atış hızı attack speed 攻速"),
    (
        "physical damage",
        "fiziksel hasar fizik hasar physical damage 物理伤害",
    ),
    (
        "elemental damage",
        "elemental hasar ateş buz yıldırım hasarı elemental damage 元素伤害",
    ),
    ("fire damage", "ateş hasarı fire damage 火焰伤害"),
    ("cold damage", "soğuk buz hasarı cold damage 冰霜伤害"),
    (
        "lightning damage",
        "yıldırım şimşek hasarı lightning damage 闪电伤害",
    ),
    ("chaos damage", "kaos hasarı chaos damage 混沌伤害"),
    (
        "maximum life",
        "maksimum can hayat yaşam max life maximum life 生命 最大生命",
    ),
    (
        "elemental resistance",
        "elemental direnç toplam direnç ele res resistance 抗性 元素抗性",
    ),
    (
        "fire resistance",
        "ateş direnci fire res fire resistance 火抗",
    ),
    (
        "cold resistance",
        "soğuk buz direnci cold res cold resistance 冰抗",
    ),
    (
        "lightning resistance",
        "yıldırım direnci lightning res lightning resistance 闪抗",
    ),
    (
        "chaos resistance",
        "kaos direnci chaos res chaos resistance 混沌抗性",
    ),
    (
        "movement speed",
        "hareket hızı koşma hızı movement speed move speed 移速",
    ),
    ("critical", "kritik şansı kritik hasar crit critical 暴击"),
    ("spell damage", "büyü hasarı spell damage 法术伤害"),
    ("cast speed", "büyü hızı cast speed 施法速度"),
    (
        "level of all",
        "beceri seviyesi skill level level of all 技能等级",
    ),
    ("spirit", "ruh spirit 精魂"),
    ("rarity", "nadirlik düşürme rarity magic find 稀有度"),
    ("charm", "tılsım charm 护符"),
    ("maximum mana", "maksimum mana mana 魔力"),
    ("energy shield", "enerji kalkanı energy shield 能量护盾"),
    ("armour", "zırh armour 护甲"),
    ("evasion", "kaçınma evasion 闪避"),
    ("attributes", "tüm özellikler nitelik attributes 属性"),
    ("strength", "güç str strength 力量"),
    ("dexterity", "çeviklik dex dexterity 敏捷"),
    ("intelligence", "zeka int intelligence 智慧"),
    ("accuracy", "isabet accuracy 命中"),
    ("leech", "can çalma emme leech 偷取"),
    ("block", "blok engelleme block 格挡"),
    ("flask", "şişe iksir flask 药剂"),
    ("socket", "soket yuva socket 插槽"),
    ("grants skill", "beceri verir yetenek skill 赋予技能"),
    (
        "requirement",
        "gereksinim gereksinimi azaltılmış requirement requirements reduced 需求 属性需求 降低需求",
    ),
];

const ITEM_CLASS_TO_CATALOG_CATEGORY: &[(&str, &str)] = &[
    ("Two Hand Swords", "Two Hand Sword"),
    ("One Hand Swords", "One Hand Sword"),
    ("Two Hand Axes", "Two Hand Axe"),
    ("One Hand Axes", "One Hand Axe"),
    ("Two Hand Maces", "Two Hand Mace"),
    ("One Hand Maces", "One Hand Mace"),
    ("Body Armours", "Body Armour"),
    ("Bows", "Bow"),
    ("Crossbows", "Crossbow"),
    ("Wands", "Wand"),
    ("Sceptres", "Sceptre"),
    ("Staves", "Staff"),
    ("Quarterstaves", "Warstaff"),
    ("Spears", "Spear"),
    ("Flails", "Flail"),
    ("Claws", "Claw"),
    ("Daggers", "Dagger"),
    ("Talismans", "Talisman"),
    ("Traps", "TrapTool"),
    ("Rings", "Ring"),
    ("Amulets", "Amulet"),
    ("Belts", "Belt"),
    ("Boots", "Boots"),
    ("Gloves", "Gloves"),
    ("Helmets", "Helmet"),
    ("Bucklers", "Buckler"),
    ("Targes", "Targe"),
    ("Shields", "Shield"),
    ("Tower Shields", "Shield"),
    ("Crest Shields", "Shield"),
    ("Foci", "Focus"),
    ("Quivers", "Quiver"),
    ("Life Flasks", "Flask"),
    ("Mana Flasks", "Flask"),
    ("Flasks", "Flask"),
    ("Charms", "Charm"),
    ("Jewels", "Jewel"),
];

static NUM_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"[-+]?\d+(?:\.\d+)?").unwrap());
static UNSIGNED_NUM_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\d+(?:\.\d+)?").unwrap());
static WS_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+").unwrap());
static INCREASED_WORD_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(?i)\bincreased\b").unwrap());
static SINGLE_ELE_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)to (Fire|Cold|Lightning) Resistance\b").unwrap());
static DUAL_ELE_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)to (Fire|Cold|Lightning) and (Fire|Cold|Lightning) Resistances?\b").unwrap()
});
static ALL_ELE_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)to all Elemental Resistances?\b").unwrap());
static LEGACY_TRADE2_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)^https?://(?:www\.)?pathofexile\.com/trade2/search/").unwrap());
static LIVE_QUERY_ID_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)/trade/search/poe2/[^/]+/[^/]+$").unwrap());

pub fn category_for(item_class: &str) -> Option<&'static str> {
    CATEGORIES
        .iter()
        .find(|(k, _)| *k == item_class)
        .map(|(_, v)| *v)
}

pub fn is_weapon_class(item_class: &str) -> bool {
    WEAPON_CLASSES.contains(&item_class)
}

pub fn is_attack_weapon_class(item_class: &str) -> bool {
    is_weapon_class(item_class) && !matches!(item_class, "Wands" | "Sceptres" | "Staves")
}

pub fn is_armour_class(item_class: &str) -> bool {
    ARMOUR_CLASSES.contains(&item_class)
}

pub fn default_match_count(enabled_stat_count: usize) -> usize {
    if enabled_stat_count <= 2 {
        enabled_stat_count
    } else if enabled_stat_count == 3 {
        2
    } else {
        (enabled_stat_count - 1).max(2)
    }
}

/// Replace numeric tokens with `#` and collapse whitespace.
pub fn normalize_mod_template(text: &str) -> String {
    let replaced = NUM_RE.replace_all(text.trim(), "#");
    WS_RE.replace_all(&replaced, " ").into_owned()
}

pub(crate) fn round_min_val(val: f64, ratio: f64) -> f64 {
    if val <= 0.0 {
        return val;
    }
    let scaled = val * ratio;
    if val >= 10.0 {
        return scaled.trunc();
    }
    if val <= 5.0 && val.trunc() == val {
        return (scaled.trunc() as i64).max(1) as f64;
    }
    round_py(scaled, 1)
}

/// Rewrite of Python `re.sub(r"(?<!\S)#", "+#", base)` without lookbehind.
fn prefix_hash_with_plus(base: &str) -> String {
    let mut out = String::with_capacity(base.len() + 4);
    let mut prev: Option<char> = None;
    for ch in base.chars() {
        if ch == '#' && prev.is_none_or(char::is_whitespace) {
            out.push_str("+#");
        } else {
            out.push(ch);
        }
        prev = Some(ch);
    }
    out
}

fn is_ascii_token_char(ch: char) -> bool {
    ch.is_ascii_alphanumeric() || ch == '\''
}

/// Pure char-boundary equivalent of `(?<![a-z0-9'])needle(?![a-z0-9'])` (no lookarounds).
fn find_bounded_token(haystack: &str, needle: &str) -> Option<(usize, usize)> {
    if needle.is_empty() {
        return None;
    }
    let mut search_from = 0;
    while let Some(rel) = haystack[search_from..].find(needle) {
        let start = search_from + rel;
        let end = start + needle.len();
        let left_ok = haystack[..start]
            .chars()
            .next_back()
            .is_none_or(|c| !is_ascii_token_char(c));
        let right_ok = haystack[end..]
            .chars()
            .next()
            .is_none_or(|c| !is_ascii_token_char(c));
        if left_ok && right_ok {
            return Some((start, end));
        }
        let step = haystack[start..].chars().next().map_or(1, char::len_utf8);
        search_from = start + step;
    }
    None
}

fn lookup_variants(template: &str) -> Vec<String> {
    let base = template.trim().to_lowercase();
    if INTRINSIC_NO_TRADE_SKILLS.contains(&base.as_str()) {
        return vec![base];
    }
    let mut variants = vec![base.clone()];
    if let Some(rest) = base.strip_prefix("+#") {
        variants.push(format!("#{rest}"));
    } else if base.starts_with('#') {
        variants.push(format!("+{base}"));
    }
    if base.contains("+#") {
        let stripped_plus = base.replace("+#", "#");
        if !variants.contains(&stripped_plus) {
            variants.push(stripped_plus);
        }
    } else if base.contains('#') {
        let with_plus = prefix_hash_with_plus(&base);
        if !variants.contains(&with_plus) {
            variants.push(with_plus);
        }
    }
    if let Some(rest) = base.strip_prefix("grants skill: level # ") {
        let skill_name = rest.trim();
        if !skill_name.is_empty() {
            variants.push(format!("grants skill: {skill_name}"));
        }
    } else if let Some(rest) = base.strip_prefix("grants skill:") {
        let skill_name = rest.trim();
        if !skill_name.is_empty() && !skill_name.starts_with("level # ") {
            variants.push(format!("grants skill: level # {skill_name}"));
        }
    }
    variants
}

fn key_mod_hints(category: &str) -> &'static [&'static str] {
    match category {
        "armour.boots" => &[
            "movement speed",
            "maximum life",
            "energy shield",
            "resistance",
        ],
        "armour.gloves" => &[
            "attack speed",
            "level of all",
            "critical",
            "maximum life",
            "adds ",
            "resistance",
        ],
        "armour.helmet" => &[
            "level of all",
            "spirit",
            "critical",
            "rarity of items",
            "maximum life",
            "resistance",
        ],
        "armour.chest" => &[
            "spirit",
            "maximum life",
            "resistance",
            "additional physical damage reduction",
        ],
        "armour.shield" => &[
            "chance to block",
            "level of all",
            "maximum life",
            "resistance",
        ],
        "armour.focus" => &[
            "level of all",
            "spell damage",
            "cast speed",
            "critical",
            "energy shield",
            "resistance",
        ],
        "armour.quiver" => &[
            "level of all projectile",
            "attack speed",
            "bow skills",
            "damage with bow",
            "adds ",
            "critical",
            "projectile speed",
        ],
        "accessory.amulet" => &[
            "level of all",
            "spirit",
            "maximum life",
            "maximum energy shield",
            "rarity",
            "attributes",
            "resistance",
        ],
        "accessory.ring" => &[
            "adds ",
            "rarity",
            "maximum life",
            "maximum mana",
            "resistance",
            "cast speed",
            "attack speed",
            "attributes",
        ],
        "accessory.belt" => &["charm", "maximum life", "resistance", "flask"],
        "weapon" => &[
            "level of all",
            "additional arrow",
            "spell damage",
            "cast speed",
            "extra ",
            "spirit",
            "critical damage",
        ],
        _ => &[],
    }
}

fn macro_class_catalog_categories(cls: &str) -> &'static [&'static str] {
    match cls {
        "All Weapons" => &[
            "Two Hand Sword",
            "One Hand Sword",
            "Two Hand Axe",
            "One Hand Axe",
            "Two Hand Mace",
            "One Hand Mace",
            "Bow",
            "Crossbow",
            "Spear",
            "Warstaff",
            "Staff",
            "Wand",
            "Sceptre",
            "Claw",
            "Dagger",
            "Flail",
            "Talisman",
            "TrapTool",
        ],
        "Two Hand Melee" => &[
            "Two Hand Sword",
            "Two Hand Axe",
            "Two Hand Mace",
            "Warstaff",
            "Talisman",
        ],
        "One Hand Weapons" => &[
            "One Hand Sword",
            "One Hand Axe",
            "One Hand Mace",
            "Spear",
            "Wand",
            "Sceptre",
            "Dagger",
            "Claw",
            "Flail",
            "TrapTool",
        ],
        "One Hand Melee" => &[
            "One Hand Sword",
            "One Hand Axe",
            "One Hand Mace",
            "Spear",
            "Dagger",
            "Claw",
            "Flail",
        ],
        "All Armour" => &[
            "Helmet",
            "Body Armour",
            "Gloves",
            "Boots",
            "Shield",
            "Targe",
            "Buckler",
            "Focus",
        ],
        "All Accessories" => &["Amulet", "Ring", "Belt"],
        _ => &[],
    }
}

fn negate_counterpart_template(tmpl: &str) -> Option<String> {
    let low = tmpl.to_lowercase();
    for (pos, neg) in POLARITY_SWAP_PAIRS {
        if let Some(idx) = low.find(pos) {
            // Preserve ASCII byte indices safely via lowercased slice only when lengths align.
            if low.len() == tmpl.len() {
                return Some(format!("{}{neg}{}", &tmpl[..idx], &tmpl[idx + pos.len()..]));
            }
            return Some(format!("{}{neg}{}", &low[..idx], &low[idx + pos.len()..]));
        }
    }
    None
}

fn infer_scope_from_text(text: &str) -> &'static str {
    let low = normalize_mod_template(text).trim().to_lowercase();
    if low.contains("(local)") {
        return "local";
    }
    if low.contains("(global)") {
        return "global";
    }
    if NON_LOCAL_SCOPE_MARKERS.iter().any(|m| low.contains(m)) {
        return "any";
    }
    if ARMOUR_LOCAL_KEYWORDS.iter().any(|kw| low.contains(kw)) {
        return "armour";
    }
    let stripped = low.trim_start_matches('+');
    let bare = stripped
        .strip_prefix("#% ")
        .unwrap_or(stripped)
        .strip_prefix("# ")
        .unwrap_or(stripped.strip_prefix("#% ").unwrap_or(stripped))
        .trim();
    if WEAPON_ONLY_LOCAL_KEYWORDS.contains(&bare) {
        return "weapon";
    }
    "any"
}

fn cast_filter_range(key: &str, min_v: Option<f64>, max_v: Option<f64>) -> Map<String, Value> {
    let mut out = Map::new();
    let is_int = INT_FILTER_KEYS.contains(&key);
    if let Some(lo) = min_v {
        if is_int {
            out.insert("min".to_string(), json!(round_py(lo, 0) as i64));
        } else {
            out.insert("min".to_string(), json!(lo));
        }
    }
    if let Some(hi) = max_v {
        if is_int {
            out.insert("max".to_string(), json!(round_py(hi, 0) as i64));
        } else {
            out.insert("max".to_string(), json!(hi));
        }
    }
    out
}

fn ids_get<'a>(ids: &'a [(String, String)], key: &str) -> Option<&'a str> {
    ids.iter().find(|(k, _)| k == key).map(|(_, v)| v.as_str())
}

fn ids_contains(ids: &[(String, String)], key: &str) -> bool {
    ids.iter().any(|(k, _)| k == key)
}

#[derive(Debug, Clone)]
struct IndexEntry {
    id: String,
    ids: Vec<(String, String)>,
    scope: String,
    negate: bool,
    fixed_value: Option<f64>,
    ref_text: String,
}

#[derive(Debug, Clone)]
struct CatalogEntry {
    id: String,
    ref_text: String,
    ids: Vec<(String, String)>,
    scope: String,
    negate: bool,
    fixed_value: Option<f64>,
}

/// Public searchable stat catalog entry returned by `StatMatcher::catalog_entries_for_class`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct StatCatalogEntry {
    #[serde(rename = "ref")]
    pub ref_text: String,
    pub stat_id: String,
    pub tag: String,
    pub scope: String,
    pub display: String,
    pub search_text: String,
    pub invert: bool,
    pub fixed_value: Option<f64>,
    pub has_value: bool,
}

/// Options for `StatMatcher::build_trade_query`, mirroring Python defaults.
#[derive(Debug, Clone, PartialEq)]
pub struct TradeQueryOptions {
    pub use_base_type: bool,
    pub match_all: bool,
    pub instant_only: bool,
    pub max_price: Option<f64>,
    pub price_currency: Option<String>,
    pub max_req_level: Option<i32>,
    pub sort_order: Option<BTreeMap<String, String>>,
    pub include_uniques: bool,
    pub upgrade_search: bool,
    pub name_query: String,
    pub rarity_filter: Option<String>,
}

impl Default for TradeQueryOptions {
    fn default() -> Self {
        Self {
            use_base_type: false,
            match_all: false,
            instant_only: true,
            max_price: None,
            price_currency: None,
            max_req_level: None,
            sort_order: None,
            include_uniques: false,
            upgrade_search: false,
            name_query: String::new(),
            rarity_filter: None,
        }
    }
}

/// Options for `StatMatcher::build_trial_trade_query`.
#[derive(Debug, Clone, PartialEq)]
pub struct TrialTradeQueryOptions {
    pub min_area_level: Option<i32>,
    pub max_area_level: Option<i32>,
    pub min_budget: f64,
    pub max_budget: f64,
    pub budget_currency: String,
    pub instant_only: bool,
    pub sort_mode: String,
    pub name_query: String,
    pub relic_filters: Vec<TradeFilterRow>,
}

impl Default for TrialTradeQueryOptions {
    fn default() -> Self {
        Self {
            min_area_level: None,
            max_area_level: None,
            min_budget: 0.0,
            max_budget: 0.0,
            budget_currency: "exalted_eq".to_string(),
            instant_only: true,
            sort_mode: "price_asc".to_string(),
            name_query: String::new(),
            relic_filters: Vec::new(),
        }
    }
}

struct MatcherState {
    index: HashMap<String, Vec<IndexEntry>>,
    catalog_entries: Vec<CatalogEntry>,
    catalog_class_cache: HashMap<String, Vec<StatCatalogEntry>>,
    base_items: BTreeMap<String, String>,
    unique_items: BTreeMap<String, String>,
    base_lower: BTreeMap<String, String>,
    unique_lower: BTreeMap<String, String>,
}

impl MatcherState {
    fn empty() -> Self {
        Self {
            index: HashMap::new(),
            catalog_entries: Vec::new(),
            catalog_class_cache: HashMap::new(),
            base_items: BTreeMap::new(),
            unique_items: BTreeMap::new(),
            base_lower: BTreeMap::new(),
            unique_lower: BTreeMap::new(),
        }
    }

    fn register_entry(&mut self, matcher_str: &str, entry: IndexEntry) {
        for key in lookup_variants(matcher_str) {
            self.index.entry(key).or_default().push(entry.clone());
        }
    }

    fn load_bundled(&mut self, hot_data_dir: Option<&std::path::Path>) {
        let entries: Vec<RawStatEntry> = match load_core_stats(hot_data_dir) {
            Ok(v) => v,
            Err(_) => return,
        };
        self.catalog_entries.clear();
        self.catalog_class_cache.clear();
        for entry in entries {
            let scope = if entry.scope.is_empty() {
                "any".to_string()
            } else {
                entry.scope
            };
            if !entry.ids.is_empty() && !entry.ref_text.is_empty() {
                let (first_neg, first_val) = match entry.matchers.first() {
                    Some(m) => (m.negate, m.value),
                    None => (false, None),
                };
                self.catalog_entries.push(CatalogEntry {
                    id: entry.id.clone(),
                    ref_text: entry.ref_text.clone(),
                    ids: entry.ids.clone(),
                    scope: scope.clone(),
                    negate: first_neg,
                    fixed_value: first_val,
                });
            }
            for m in entry.matchers {
                if let Some(m_str) = m.string.filter(|s| !s.is_empty()) {
                    let ref_text = if entry.ref_text.is_empty() {
                        m_str.clone()
                    } else {
                        entry.ref_text.clone()
                    };
                    self.register_entry(
                        &m_str,
                        IndexEntry {
                            id: entry.id.clone(),
                            ids: entry.ids.clone(),
                            scope: scope.clone(),
                            negate: m.negate,
                            fixed_value: m.value,
                            ref_text,
                        },
                    );
                }
            }
        }
    }

    fn load_item_names(&mut self, hot_data_dir: Option<&std::path::Path>) {
        let Ok(cat) = load_item_names(hot_data_dir) else {
            return;
        };
        self.base_lower = cat
            .bases
            .keys()
            .filter(|k| !k.is_empty())
            .map(|k| (k.to_lowercase(), k.clone()))
            .collect();
        self.base_items = cat
            .bases
            .into_iter()
            .filter(|(k, _)| !k.is_empty())
            .collect();
        self.unique_lower = cat
            .uniques
            .keys()
            .filter(|k| !k.is_empty())
            .map(|k| (k.to_lowercase(), k.clone()))
            .collect();
        self.unique_items = cat
            .uniques
            .into_iter()
            .filter(|(k, _)| !k.is_empty())
            .collect();
    }
}

/// Thread-safe PoE2 mod matcher & official Trade2 query builder.
pub struct StatMatcher {
    cache_dir: PathBuf,
    hot_data_dir: Option<PathBuf>,
    state: RwLock<MatcherState>,
}

impl Default for StatMatcher {
    fn default() -> Self {
        Self::new()
    }
}

impl StatMatcher {
    pub fn new() -> Self {
        Self::with_dirs(None, None)
    }

    pub fn with_dirs(cache_dir: Option<PathBuf>, hot_data_dir: Option<PathBuf>) -> Self {
        let cache_dir = cache_dir.unwrap_or_else(get_cache_dir);
        let mut st = MatcherState::empty();
        st.load_bundled(hot_data_dir.as_deref());
        st.load_item_names(hot_data_dir.as_deref());
        Self {
            cache_dir,
            hot_data_dir,
            state: RwLock::new(st),
        }
    }

    pub fn cache_dir(&self) -> &std::path::Path {
        &self.cache_dir
    }

    /// Clear and reload bundled/hot-data catalogs.
    pub fn reload_data_catalogs(&self) {
        let mut st = self.state.write().unwrap_or_else(|e| e.into_inner());
        *st = MatcherState::empty();
        st.load_bundled(self.hot_data_dir.as_deref());
        st.load_item_names(self.hot_data_dir.as_deref());
    }

    pub fn all_item_names(&self) -> Vec<String> {
        let st = self.state.read().unwrap_or_else(|e| e.into_inner());
        let mut set: HashSet<String> = st.base_items.keys().cloned().collect();
        set.extend(st.unique_items.keys().cloned());
        let mut out: Vec<String> = set.into_iter().collect();
        out.sort();
        out
    }

    pub fn resolve_item_name_query(
        &self,
        raw_query: &str,
        fallback_base_type: &str,
    ) -> (String, String) {
        let q = raw_query.trim();
        if q.is_empty() {
            return (String::new(), String::new());
        }
        let ql = q.to_lowercase();
        let st = self.state.read().unwrap_or_else(|e| e.into_inner());
        if let Some(canon) = st.unique_lower.get(&ql) {
            return ("unique".to_string(), canon.clone());
        }
        if let Some(canon) = st.base_lower.get(&ql) {
            return ("base".to_string(), canon.clone());
        }
        for prefix in ["superior ", "exceptional "] {
            if let Some(rest) = ql.strip_prefix(prefix) {
                let stripped = rest.trim();
                if let Some(canon) = st.base_lower.get(stripped) {
                    return ("base".to_string(), canon.clone());
                }
            }
        }
        let fb = fallback_base_type.trim();
        if !fb.is_empty() && fb.to_lowercase() == ql {
            return ("base".to_string(), fb.to_string());
        }
        ("term".to_string(), q.to_string())
    }

    pub fn find_unique_in_text(&self, raw_query: &str) -> String {
        self.extract_unique_and_base(raw_query).0
    }

    /// Extract both Unique name and optional Base name from a compound title such as
    /// `"Agnar Runemastered Vampiric Longsword"`, using char-boundary matching (no lookarounds).
    pub fn extract_unique_and_base(&self, raw_query: &str) -> (String, String) {
        let replaced = raw_query.trim().to_lowercase().replace('’', "'");
        let q_clean = replaced.split_whitespace().collect::<Vec<_>>().join(" ");
        if q_clean.is_empty() {
            return (String::new(), String::new());
        }
        let st = self.state.read().unwrap_or_else(|e| e.into_inner());
        if let Some(canon) = st.unique_lower.get(&q_clean) {
            return (canon.clone(), String::new());
        }

        let mut best_u: Option<&str> = None;
        let mut best_span: Option<(usize, usize)> = None;
        for u_low in st.unique_lower.keys() {
            if u_low.chars().count() < 4 {
                continue;
            }
            if let Some(span) = find_bounded_token(&q_clean, u_low) {
                if best_u.is_none_or(|cur| u_low.len() > cur.len()) {
                    best_u = Some(u_low.as_str());
                    best_span = Some(span);
                }
            }
        }
        let (Some(u_low), Some((s_start, s_end))) = (best_u, best_span) else {
            return (String::new(), String::new());
        };
        let unique_name = st.unique_lower[u_low].clone();
        let combined = format!("{} {}", &q_clean[..s_start], &q_clean[s_end..]);
        let trimmed_chars: &[char] = &[' ', '(', ')', '-', '–', '—', '·', ','];
        let rem = combined
            .trim_matches(trimmed_chars)
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ");
        if rem.is_empty() {
            return (unique_name, String::new());
        }
        if let Some(canon_base) = st.base_lower.get(&rem) {
            return (unique_name, canon_base.clone());
        }
        let mut best_b: Option<&str> = None;
        for b_low in st.base_lower.keys() {
            if b_low.chars().count() < 4 {
                continue;
            }
            if find_bounded_token(&rem, b_low).is_some()
                && best_b.is_none_or(|cur| b_low.len() > cur.len())
            {
                best_b = Some(b_low.as_str());
            }
        }
        let base_name = best_b
            .and_then(|b| st.base_lower.get(b))
            .cloned()
            .unwrap_or_default();
        (unique_name, base_name)
    }

    pub fn build_market_trade_query(
        &self,
        raw_query: &str,
        quote: Option<&EconomyQuote>,
        instant_only: bool,
    ) -> Value {
        let status_opt = if instant_only {
            "securable"
        } else {
            "available"
        };
        let mut q_obj = Map::new();
        q_obj.insert("status".to_string(), json!({ "option": status_opt }));
        q_obj.insert(
            "stats".to_string(),
            json!([{ "type": "and", "filters": [] }]),
        );

        let q_clean = raw_query.trim();
        if let Some(q) = quote {
            let q_name = q.name.trim();
            let q_base = q.base_type.trim();
            let q_cat = q.category.trim();
            let q_var = q.variant.trim().to_lowercase();
            if q_cat.starts_with("Unique") && !q_name.is_empty() {
                q_obj.insert("name".to_string(), json!(q_name));
                if !q_base.is_empty() && q_base.to_lowercase() != q_name.to_lowercase() {
                    q_obj.insert("type".to_string(), json!(q_base));
                }
                q_obj.insert(
                    "filters".to_string(),
                    json!({ "type_filters": { "filters": { "rarity": { "option": "unique" } } } }),
                );
            } else if !q_name.is_empty() {
                q_obj.insert("type".to_string(), json!(q_name));
                if q_cat == "PrecursorTablets"
                    && matches!(q_var.as_str(), "normal" | "magic" | "rare")
                {
                    q_obj.insert(
                        "filters".to_string(),
                        json!({ "type_filters": { "filters": { "rarity": { "option": q_var } } } }),
                    );
                }
            }
        } else if !q_clean.is_empty() {
            let (kind, canonical) = self.resolve_item_name_query(q_clean, "");
            match kind.as_str() {
                "unique" => {
                    q_obj.insert("name".to_string(), json!(canonical));
                    q_obj.insert(
                        "filters".to_string(),
                        json!({ "type_filters": { "filters": { "rarity": { "option": "unique" } } } }),
                    );
                }
                "base" => {
                    q_obj.insert("type".to_string(), json!(canonical));
                }
                _ => {
                    let (emb_u, emb_b) = self.extract_unique_and_base(q_clean);
                    if !emb_u.is_empty() {
                        q_obj.insert("name".to_string(), json!(emb_u));
                        if !emb_b.is_empty() && emb_b.to_lowercase() != emb_u.to_lowercase() {
                            q_obj.insert("type".to_string(), json!(emb_b));
                        }
                        q_obj.insert(
                            "filters".to_string(),
                            json!({ "type_filters": { "filters": { "rarity": { "option": "unique" } } } }),
                        );
                    } else {
                        q_obj.insert("term".to_string(), json!(q_clean));
                    }
                }
            }
        }

        json!({
            "query": Value::Object(q_obj),
            "sort": { "price": "asc" },
        })
    }

    pub fn suggest_base_names_for_item(&self, item: &ParsedItem) -> Vec<String> {
        let mut suggestions = Vec::new();
        let mut seen = HashSet::new();
        let mut add = |name: &str| {
            let clean = name.trim();
            if !clean.is_empty() && seen.insert(clean.to_lowercase()) {
                suggestions.push(clean.to_string());
            }
        };

        if !item.base_type.is_empty() {
            add(&item.base_type);
        }
        let has_parry = item
            .mods
            .iter()
            .any(|m| m.clean_text.trim().to_lowercase() == "grants skill: parry");
        if item.item_class == "Two Hand Swords" && has_parry {
            add("Flourished Longsword");
            add("Balanced Longsword");
        }
        for base_name in self.suggest_base_names_for_class(&item.item_class) {
            add(&base_name);
        }
        suggestions
    }

    pub fn suggest_base_names_for_class(&self, item_class: &str) -> Vec<String> {
        let cls = item_class.trim();
        if cls.is_empty() {
            return Vec::new();
        }
        let mut cats = HashSet::new();
        if let Some((_, c)) = ITEM_CLASS_TO_CATALOG_CATEGORY
            .iter()
            .find(|(k, _)| *k == cls)
        {
            cats.insert(*c);
        }
        for mc in macro_class_catalog_categories(cls) {
            cats.insert(*mc);
        }
        if cats.is_empty() {
            return Vec::new();
        }
        let st = self.state.read().unwrap_or_else(|e| e.into_inner());
        let mut out: Vec<String> = st
            .base_items
            .iter()
            .filter(|(b, c)| {
                if !cats.contains(c.as_str()) {
                    return false;
                }
                if cls == "Life Flasks" {
                    !b.to_lowercase().contains("mana")
                } else if cls == "Mana Flasks" {
                    b.to_lowercase().contains("mana")
                } else {
                    true
                }
            })
            .map(|(b, _)| b.clone())
            .collect();
        out.sort();
        out
    }

    pub fn suggest_unique_names_for_class(&self, item_class: &str) -> Vec<String> {
        let cls = item_class.trim();
        let st = self.state.read().unwrap_or_else(|e| e.into_inner());
        if cls.is_empty() {
            return st.unique_items.keys().cloned().collect();
        }
        let mut cats = HashSet::new();
        if let Some((_, c)) = ITEM_CLASS_TO_CATALOG_CATEGORY
            .iter()
            .find(|(k, _)| *k == cls)
        {
            cats.insert(*c);
        }
        for mc in macro_class_catalog_categories(cls) {
            cats.insert(*mc);
        }
        if cats.is_empty() {
            return Vec::new();
        }
        let base_cat_lower: HashMap<String, &str> = st
            .base_items
            .iter()
            .map(|(k, v)| (k.to_lowercase(), v.as_str()))
            .collect();
        let mut out = Vec::new();
        for (u_name, base_name) in &st.unique_items {
            let b_cat = st
                .base_items
                .get(base_name)
                .map(String::as_str)
                .or_else(|| base_cat_lower.get(&base_name.to_lowercase()).copied())
                .unwrap_or("");
            if cats.contains(b_cat) {
                out.push(u_name.clone());
            }
        }
        out.sort();
        out
    }

    /// Merge stats returned from `/api/trade/data/stats` into the in-memory index.
    pub fn ingest_trade2_stats_payload(&self, payload: &Value) -> bool {
        let Some(groups) = payload.get("result").and_then(Value::as_array) else {
            return false;
        };
        let mut st = self.state.write().unwrap_or_else(|e| e.into_inner());
        let mut existing_by_sid_idx: HashMap<String, usize> = HashMap::new();
        let mut suffix_candidates: HashMap<String, Vec<usize>> = HashMap::new();
        let mut existing_refs: HashSet<String> = HashSet::new();

        for (idx, entry) in st.catalog_entries.iter().enumerate() {
            let ref_low = entry.ref_text.to_lowercase();
            if !ref_low.is_empty() {
                existing_refs.insert(ref_low);
            }
            for (_, val_sid) in &entry.ids {
                if !val_sid.is_empty() {
                    existing_by_sid_idx.insert(val_sid.clone(), idx);
                    if let Some((_, sfx)) = val_sid.split_once('.') {
                        suffix_candidates
                            .entry(sfx.to_string())
                            .or_default()
                            .push(idx);
                    }
                }
            }
        }
        let existing_by_unique_suffix: HashMap<String, usize> = suffix_candidates
            .into_iter()
            .filter_map(|(sfx, idxs)| {
                let unique: HashSet<usize> = idxs.into_iter().collect();
                if unique.len() == 1 {
                    unique.into_iter().next().map(|i| (sfx, i))
                } else {
                    None
                }
            })
            .collect();

        let mut existing_index_sids: HashSet<(String, String, String)> = HashSet::new();
        for (idx_key, bucket) in &st.index {
            for cand in bucket {
                for (cg, csid) in &cand.ids {
                    existing_index_sids.insert((idx_key.clone(), cg.clone(), csid.clone()));
                }
            }
        }

        let mut api_templates_lower: HashSet<String> = HashSet::new();
        let mut parsed_entries: Vec<(String, String, String, String)> = Vec::new();
        for group in groups {
            let Some(g_obj) = group.as_object() else {
                continue;
            };
            let g_id = g_obj
                .get("id")
                .and_then(Value::as_str)
                .unwrap_or("explicit");
            if !SUPPORTED_TRADE2_GROUPS.contains(&g_id) {
                continue;
            }
            let Some(entries) = g_obj.get("entries").and_then(Value::as_array) else {
                continue;
            };
            for raw_st in entries {
                let Some(text) = raw_st.get("text").and_then(Value::as_str) else {
                    continue;
                };
                let Some(sid) = raw_st.get("id").and_then(Value::as_str) else {
                    continue;
                };
                if text.is_empty() || sid.is_empty() {
                    continue;
                }
                let tmpl = normalize_mod_template(text);
                api_templates_lower.insert(tmpl.to_lowercase());
                parsed_entries.push((g_id.to_string(), sid.to_string(), text.to_string(), tmpl));
            }
        }

        for (g_id, sid, text, tmpl) in parsed_entries {
            let matched_idx = existing_by_sid_idx.get(&sid).copied().or_else(|| {
                sid.split_once('.')
                    .and_then(|(_, sfx)| existing_by_unique_suffix.get(sfx).copied())
            });

            let (entry_id, scope) = if let Some(idx) = matched_idx {
                let entry = &mut st.catalog_entries[idx];
                let e_id = if entry.id.is_empty() {
                    sid.clone()
                } else {
                    entry.id.clone()
                };
                let sc = if entry.scope.is_empty() {
                    infer_scope_from_text(&text).to_string()
                } else {
                    entry.scope.clone()
                };
                if !ids_contains(&entry.ids, &g_id) {
                    entry.ids.push((g_id.clone(), sid.clone()));
                    existing_by_sid_idx.insert(sid.clone(), idx);
                }
                (e_id, sc)
            } else {
                (sid.clone(), infer_scope_from_text(&text).to_string())
            };

            let primary_variants = lookup_variants(&tmpl);
            if !primary_variants
                .iter()
                .any(|vk| existing_index_sids.contains(&(vk.clone(), g_id.clone(), sid.clone())))
            {
                st.register_entry(
                    &tmpl,
                    IndexEntry {
                        id: entry_id.clone(),
                        ids: vec![(g_id.clone(), sid.clone())],
                        scope: scope.clone(),
                        negate: false,
                        fixed_value: None,
                        ref_text: text.clone(),
                    },
                );
                for vk in primary_variants {
                    existing_index_sids.insert((vk, g_id.clone(), sid.clone()));
                }
            }

            if let Some(neg_tmpl) = negate_counterpart_template(&tmpl) {
                if !api_templates_lower.contains(&neg_tmpl.to_lowercase()) {
                    let neg_variants = lookup_variants(&neg_tmpl);
                    if !neg_variants.iter().any(|vk| {
                        existing_index_sids.contains(&(vk.clone(), g_id.clone(), sid.clone()))
                    }) {
                        st.register_entry(
                            &neg_tmpl,
                            IndexEntry {
                                id: entry_id.clone(),
                                ids: vec![(g_id.clone(), sid.clone())],
                                scope: scope.clone(),
                                negate: true,
                                fixed_value: None,
                                ref_text: text.clone(),
                            },
                        );
                        for vk in neg_variants {
                            existing_index_sids.insert((vk, g_id.clone(), sid.clone()));
                        }
                    }
                }
            }

            let text_low = text.to_lowercase();
            if !existing_by_sid_idx.contains_key(&sid) && !existing_refs.contains(&text_low) {
                let idx = st.catalog_entries.len();
                st.catalog_entries.push(CatalogEntry {
                    id: entry_id,
                    ref_text: text,
                    ids: vec![(g_id, sid.clone())],
                    scope,
                    negate: false,
                    fixed_value: None,
                });
                existing_by_sid_idx.insert(sid, idx);
                existing_refs.insert(text_low);
            }
        }
        st.catalog_class_cache.clear();
        true
    }

    /// Build a scope-filtered, TR/EN/ZH searchable stat list for the affix picker UI.
    pub fn catalog_entries_for_class(&self, item_class: &str) -> Vec<StatCatalogEntry> {
        let cls = item_class.trim();
        {
            let st = self.state.read().unwrap_or_else(|e| e.into_inner());
            if let Some(cached) = st.catalog_class_cache.get(cls) {
                return cached.clone();
            }
        }
        let snapshot = {
            let st = self.state.read().unwrap_or_else(|e| e.into_inner());
            st.catalog_entries.clone()
        };

        let is_weapon = is_weapon_class(cls);
        let is_armour = is_armour_class(cls) || cls == "All Armour";
        let mut best_by_ref: HashMap<String, (i32, i32, i32, StatCatalogEntry)> = HashMap::new();

        for entry in snapshot {
            let ref_clean = entry.ref_text.trim().replace('\n', " ");
            if ref_clean.is_empty() || entry.ids.is_empty() {
                continue;
            }
            let ref_low = ref_clean.to_lowercase();
            if entry.id.starts_with("dummy_") || ref_low.contains("dnt-unused") {
                continue;
            }

            let scope = entry.scope.as_str();
            if !cls.is_empty() {
                if is_weapon && scope == "armour" {
                    continue;
                }
                if !is_weapon && scope == "weapon" {
                    continue;
                }
                if (!is_weapon && !is_armour) && scope == "local" {
                    continue;
                }
                if is_armour && !is_weapon && scope == "local" {
                    let norm_low = normalize_mod_template(&ref_low);
                    let norm_ref = norm_low.trim_start_matches('+');
                    if WEAPON_ONLY_LOCAL_KEYWORDS
                        .iter()
                        .any(|kw| norm_ref.contains(kw))
                    {
                        continue;
                    }
                }
            }

            let (stat_id, tag, id_score) =
                if ids_contains(&entry.ids, "pseudo") && entry.ids.len() == 1 {
                    (ids_get(&entry.ids, "pseudo").unwrap().to_string(), "PSD", 4)
                } else if let Some(sid) = ids_get(&entry.ids, "explicit") {
                    let tag = if matches!(scope, "local" | "weapon" | "armour") {
                        "LCL"
                    } else {
                        "MOD"
                    };
                    (sid.to_string(), tag, 5)
                } else if let Some(sid) = ids_get(&entry.ids, "pseudo") {
                    (sid.to_string(), "PSD", 4)
                } else if let Some(sid) = ids_get(&entry.ids, "implicit") {
                    (sid.to_string(), "IMP", 3)
                } else if let Some(sid) = ids_get(&entry.ids, "skill") {
                    (sid.to_string(), "SKILL", 2)
                } else {
                    let (first_k, first_v) = &entry.ids[0];
                    let tag = match first_k.as_str() {
                        "fractured" => "FRAC",
                        "desecrated" => "DES",
                        "rune" => "RUNE",
                        "enchant" => "ENC",
                        "crafted" => "CRFT",
                        "sanctum" => "SANCT",
                        _ => "MOD",
                    };
                    (first_v.clone(), tag, 1)
                };

            let scope_score = match scope {
                "weapon" => {
                    if is_weapon {
                        10
                    } else {
                        -5
                    }
                }
                "armour" => {
                    if is_armour {
                        10
                    } else {
                        -5
                    }
                }
                "local" => {
                    if is_weapon || is_armour {
                        8
                    } else {
                        -4
                    }
                }
                "global" => {
                    if !is_weapon && !is_armour {
                        7
                    } else {
                        2
                    }
                }
                _ => 4,
            };
            let total_score = scope_score * 10 + id_score;
            let ref_key = ref_low.trim_start_matches('+').to_string();
            if let Some((prev_score, _, _, _)) = best_by_ref.get(&ref_key) {
                if *prev_score >= total_score {
                    continue;
                }
            }

            let mut aliases = Vec::new();
            for (kw, alias_txt) in STAT_SEARCH_ALIASES {
                if ref_key.contains(kw) {
                    aliases.push(*alias_txt);
                }
            }
            if tag == "PSD" {
                aliases.push("pseudo toplam");
            } else if tag == "LCL" {
                aliases.push("local yerel");
            }
            let display = format!("[{tag}] {ref_clean}");
            let search_blob = format!("{display} {} {stat_id}", aliases.join(" ")).to_lowercase();
            let pri = if HIGH_PRI_KEYWORDS.iter().any(|hp| ref_key.contains(hp)) {
                0
            } else if matches!(tag, "PSD" | "LCL" | "MOD") {
                1
            } else {
                2
            };

            let rec = StatCatalogEntry {
                ref_text: ref_clean.clone(),
                stat_id: stat_id.clone(),
                tag: tag.to_string(),
                scope: scope.to_string(),
                display,
                search_text: search_blob,
                invert: entry.negate,
                fixed_value: entry.fixed_value,
                has_value: ref_clean.contains('#') && entry.fixed_value.is_none(),
            };
            best_by_ref.insert(ref_key.clone(), (total_score, pri, 1, rec));

            if !entry.negate
                && ref_key.contains(" increased ")
                && (ref_key.contains("attribute requirements")
                    || ref_key.contains("strength requirement")
                    || ref_key.contains("dexterity requirement")
                    || ref_key.contains("intelligence requirement")
                    || ref_key.contains("duration on you"))
            {
                let inv_ref = INCREASED_WORD_RE
                    .replace(&ref_clean, "reduced")
                    .into_owned();
                let inv_key = inv_ref.to_lowercase().trim_start_matches('+').to_string();
                if let std::collections::hash_map::Entry::Vacant(e) = best_by_ref.entry(inv_key) {
                    let inv_display = format!("[{tag}] {inv_ref}");
                    let inv_blob = format!(
                        "{inv_display} {ref_key} {} {stat_id} reduced azaltılmış düşürülmüş 降低",
                        aliases.join(" ")
                    )
                    .to_lowercase();
                    let has_value = inv_ref.contains('#') && entry.fixed_value.is_none();
                    e.insert((
                        total_score + 1,
                        pri,
                        0,
                        StatCatalogEntry {
                            ref_text: inv_ref,
                            stat_id,
                            tag: tag.to_string(),
                            scope: scope.to_string(),
                            display: inv_display,
                            search_text: inv_blob,
                            invert: true,
                            fixed_value: entry.fixed_value,
                            has_value,
                        },
                    ));
                }
            }
        }

        let mut items: Vec<(i32, i32, StatCatalogEntry)> = best_by_ref
            .into_values()
            .map(|(_, pri, sub, rec)| (pri, sub, rec))
            .collect();
        items.sort_by(|a, b| {
            a.0.cmp(&b.0).then_with(|| a.1.cmp(&b.1)).then_with(|| {
                a.2.ref_text
                    .to_lowercase()
                    .cmp(&b.2.ref_text.to_lowercase())
            })
        });
        let out: Vec<StatCatalogEntry> = items.into_iter().map(|(_, _, r)| r).collect();
        let mut st = self.state.write().unwrap_or_else(|e| e.into_inner());
        st.catalog_class_cache.insert(cls.to_string(), out.clone());
        out
    }

    /// Match a parsed item mod line to `(stat_id, is_inverted, fixed_value)`.
    pub fn match_mod(
        &self,
        item_mod: &ItemMod,
        item_class: &str,
    ) -> (Option<String>, bool, Option<f64>) {
        let tmpl = normalize_mod_template(&item_mod.clean_text);
        if INTRINSIC_NO_TRADE_SKILLS.contains(&tmpl.trim().to_lowercase().as_str()) {
            return (None, false, None);
        }
        let candidates: Vec<IndexEntry> = {
            let st = self.state.read().unwrap_or_else(|e| e.into_inner());
            let mut acc = Vec::new();
            for key in lookup_variants(&tmpl) {
                if let Some(bucket) = st.index.get(&key) {
                    acc.extend(bucket.iter().cloned());
                }
            }
            acc
        };
        if candidates.is_empty() {
            return (None, false, None);
        }

        let is_weapon = is_weapon_class(item_class);
        let is_armour = is_armour_class(item_class);
        let cls_lower = item_class.trim().to_lowercase();
        let is_map_like = matches!(
            item_class,
            "Waystones" | "Precursor Tablets" | "Tablets" | "Maps" | "Map"
        ) || cls_lower.contains("waystone")
            || cls_lower.contains("tablet")
            || matches!(cls_lower.as_str(), "map" | "maps");
        let origin_key = item_mod.origin.as_str();
        let is_granted_skill = item_mod
            .clean_text
            .trim()
            .to_lowercase()
            .starts_with("grants skill:");

        let score = |cand: &IndexEntry| -> (i32, i32, i32, usize) {
            let scope = cand.scope.as_str();
            let cand_id = cand.id.trim().to_lowercase();
            let ref_lower = cand.ref_text.trim().to_lowercase();

            let context_score = if cand_id.starts_with("dummy_") {
                -2
            } else if cand_id.starts_with("map_")
                || cand_id.starts_with("maps_")
                || ref_lower.contains(" in map")
                || ref_lower.starts_with("map contains ")
            {
                if is_map_like {
                    2
                } else {
                    -2
                }
            } else if cand_id.starts_with("foci_mod_") {
                if item_class == "Foci" {
                    2
                } else {
                    -1
                }
            } else if cand_id.starts_with("wand_mod_") {
                if item_class == "Wands" {
                    2
                } else {
                    -1
                }
            } else if cand_id.starts_with("staff_mod_") {
                if item_class == "Staves" {
                    2
                } else {
                    -1
                }
            } else {
                0
            };

            let scope_score = if is_weapon {
                match scope {
                    "weapon" | "local" => 3,
                    "any" => 2,
                    "global" => 1,
                    _ => 0,
                }
            } else if is_armour {
                match scope {
                    "armour" | "local" => 3,
                    "any" => 2,
                    "global" => 1,
                    _ => 0,
                }
            } else if matches!(scope, "global" | "any") {
                3
            } else {
                0
            };

            let origin_score = if is_granted_skill && ids_contains(&cand.ids, "skill") {
                3
            } else if ids_contains(&cand.ids, origin_key) {
                2
            } else if ids_contains(&cand.ids, "explicit") {
                1
            } else {
                0
            };

            (context_score, scope_score, origin_score, cand.ids.len())
        };

        // Match Python `max(candidates, key=_score)` which keeps the FIRST candidate on ties.
        let mut best = &candidates[0];
        let mut best_score = score(best);
        for cand in &candidates[1..] {
            let s = score(cand);
            if s > best_score {
                best = cand;
                best_score = s;
            }
        }

        let stat_id = if is_granted_skill && ids_contains(&best.ids, "skill") {
            ids_get(&best.ids, "skill").map(str::to_string)
        } else {
            ids_get(&best.ids, origin_key)
                .or_else(|| ids_get(&best.ids, "explicit"))
                .or_else(|| best.ids.first().map(|(_, v)| v.as_str()))
                .map(str::to_string)
        };
        (stat_id, best.negate, best.fixed_value)
    }

    /// Generate interactive Trade2 filter rows for a parsed item (`min_roll_ratio = 0.85`).
    pub fn build_filter_rows(&self, item: &ParsedItem, min_roll_ratio: f64) -> Vec<TradeFilterRow> {
        let mut rows = Vec::new();
        let category = category_for(&item.item_class);
        let is_unique = item.rarity == "Unique" && !item.name.is_empty() && !item.unidentified;
        let is_normal = item.rarity == "Normal";
        let is_gem = item.rarity == "Gem"
            || item.item_class.contains("Gem")
            || item.base_type.to_lowercase().contains("uncut");

        // 1. Weapon DPS / Attack filters
        if let Some(w) = &item.weapon {
            if w.total_dps_q20 > 0.0 && is_attack_weapon_class(&item.item_class) {
                if w.phys_dps > 0.0 && w.ele_dps > 0.0 {
                    let mut label =
                        t_args("stat.dps_q20", &[("val", &w.total_dps_q20.to_string())]);
                    if item.quality < 20 {
                        label.push_str(&t_args(
                            "stat.raw_dps",
                            &[("val", &w.total_dps.to_string())],
                        ));
                    }
                    rows.push(TradeFilterRow {
                        label,
                        stat_id: None,
                        filter_kind: Some("dps".to_string()),
                        value: Some(w.total_dps_q20),
                        min_val: Some(round_min_val(w.total_dps_q20, 0.90)),
                        max_val: None,
                        invert: false,
                        enabled: !is_unique,
                        origin_tag: "DPS".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: true,
                        is_low_value: false,
                    });
                } else if w.phys_dps >= w.ele_dps && w.phys_dps > 0.0 {
                    rows.push(TradeFilterRow {
                        label: t_args("stat.pdps_q20", &[("val", &w.pdps_q20.to_string())]),
                        stat_id: None,
                        filter_kind: Some("pdps".to_string()),
                        value: Some(w.pdps_q20),
                        min_val: Some(round_min_val(w.pdps_q20, 0.90)),
                        max_val: None,
                        invert: false,
                        enabled: !is_unique,
                        origin_tag: "pDPS".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: true,
                        is_low_value: false,
                    });
                } else if w.ele_dps > 0.0 {
                    rows.push(TradeFilterRow {
                        label: t_args("stat.edps", &[("val", &w.ele_dps.to_string())]),
                        stat_id: None,
                        filter_kind: Some("edps".to_string()),
                        value: Some(w.ele_dps),
                        min_val: Some(round_min_val(w.ele_dps, 0.90)),
                        max_val: None,
                        invert: false,
                        enabled: !is_unique,
                        origin_tag: "eDPS".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: true,
                        is_low_value: false,
                    });
                }
                if w.crit_chance >= 7.5 {
                    rows.push(TradeFilterRow {
                        label: t_args("stat.crit", &[("val", &w.crit_chance.to_string())]),
                        stat_id: None,
                        filter_kind: Some("crit".to_string()),
                        value: Some(w.crit_chance),
                        min_val: Some(round_py(w.crit_chance * 0.92, 1)),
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

        // 2. Armour / Defence filters
        if let Some(a) = &item.armour {
            if !is_unique && !is_normal {
                if a.armour > 0.0 {
                    rows.push(TradeFilterRow {
                        label: format!("Armour: {}", a.armour as i64),
                        stat_id: None,
                        filter_kind: Some("ar".to_string()),
                        value: Some(a.armour),
                        min_val: Some(round_min_val(a.armour, 0.85)),
                        max_val: None,
                        invert: false,
                        enabled: a.armour >= 350.0,
                        origin_tag: "DEF".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: false,
                        is_low_value: false,
                    });
                }
                if a.evasion > 0.0 {
                    rows.push(TradeFilterRow {
                        label: format!("Evasion Rating: {}", a.evasion as i64),
                        stat_id: None,
                        filter_kind: Some("ev".to_string()),
                        value: Some(a.evasion),
                        min_val: Some(round_min_val(a.evasion, 0.85)),
                        max_val: None,
                        invert: false,
                        enabled: a.evasion >= 350.0,
                        origin_tag: "DEF".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: false,
                        is_low_value: false,
                    });
                }
                if a.energy_shield > 0.0 {
                    rows.push(TradeFilterRow {
                        label: format!("Energy Shield: {}", a.energy_shield as i64),
                        stat_id: None,
                        filter_kind: Some("es".to_string()),
                        value: Some(a.energy_shield),
                        min_val: Some(round_min_val(a.energy_shield, 0.85)),
                        max_val: None,
                        invert: false,
                        enabled: a.energy_shield >= 120.0,
                        origin_tag: "DEF".to_string(),
                        tier_tag: String::new(),
                        note: String::new(),
                        is_key_mod: false,
                        is_low_value: false,
                    });
                }
                if a.spirit > 0.0 {
                    rows.push(TradeFilterRow {
                        label: format!("Spirit: {}", a.spirit as i64),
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

        // 2b. Waystone / Map properties
        if let Some(tier) = item.waystone_tier {
            rows.push(TradeFilterRow {
                label: format!("Waystone Tier: T{tier}"),
                stat_id: None,
                filter_kind: Some("map_tier".to_string()),
                value: Some(tier as f64),
                min_val: Some(tier as f64),
                max_val: Some(tier as f64),
                invert: false,
                enabled: true,
                origin_tag: "TIER".to_string(),
                tier_tag: String::new(),
                note: String::new(),
                is_key_mod: true,
                is_low_value: false,
            });
        }
        if let Some(v) = item.waystone_drop_chance.filter(|&v| v > 0) {
            rows.push(meta_map_row(
                format!("Waystone Drop Chance: +{v}%"),
                "map_bonus",
                v,
            ));
        }
        if let Some(v) = item.waystone_pack_size.filter(|&v| v > 0) {
            rows.push(meta_map_row(format!("Pack Size: +{v}%"), "map_packsize", v));
        }
        if let Some(v) = item.waystone_revives {
            rows.push(meta_map_row(
                format!("Revives Available: {v}"),
                "map_revives",
                v,
            ));
        }
        if let Some(v) = item.waystone_rarity.filter(|&v| v > 0) {
            rows.push(meta_map_row(format!("Item Rarity: +{v}%"), "map_iir", v));
        }
        if let Some(v) = item.waystone_magic_monsters.filter(|&v| v > 0) {
            rows.push(meta_map_row(
                format!("Magic Monsters: +{v}%"),
                "map_magic_monsters",
                v,
            ));
        }
        if let Some(v) = item.waystone_rare_monsters.filter(|&v| v > 0) {
            rows.push(meta_map_row(
                format!("Rare Monsters: +{v}%"),
                "map_rare_monsters",
                v,
            ));
        }

        // 3. Item mods
        let mut hints: Vec<&'static str> = key_mod_hints(category.unwrap_or("")).to_vec();
        if is_weapon_class(&item.item_class) {
            hints.extend_from_slice(key_mod_hints("weapon"));
        }

        let mut ele_res_count = 0usize;
        for m in &item.mods {
            if DUAL_ELE_RE.is_match(&m.clean_text) {
                ele_res_count += 2;
            } else if SINGLE_ELE_RE.is_match(&m.clean_text) || ALL_ELE_RE.is_match(&m.clean_text) {
                ele_res_count += 1;
            }
        }

        let mut merge_idx_by_stat: HashMap<String, usize> = HashMap::new();
        let mut merge_parts_by_idx: HashMap<usize, Vec<String>> = HashMap::new();

        for item_mod in &item.mods {
            let (mut stat_id, invert, fixed_val) = self.match_mod(item_mod, &item.item_class);
            let tmpl_norm = normalize_mod_template(&item_mod.clean_text).to_lowercase();
            let tmpl_lower = tmpl_norm.trim_start_matches('+');
            let mod_low = item_mod.clean_text.trim().to_lowercase();
            let is_granted_skill = mod_low.starts_with("grants skill:");
            let is_low =
                !is_granted_skill && LOW_VALUE_PATTERNS.iter().any(|p| tmpl_lower.contains(p));

            let is_in_dps = !is_granted_skill
                && item.weapon.is_some()
                && is_attack_weapon_class(&item.item_class)
                && LOCAL_WEAPON_MODS.iter().any(|p| tmpl_lower.contains(p));
            let is_in_def = !is_granted_skill
                && item.armour.is_some()
                && LOCAL_ARMOUR_MODS.iter().any(|p| tmpl_lower.contains(p));

            let val: Option<f64> = if let Some(fv) = fixed_val {
                Some(fv)
            } else if item_mod.values.len() == 1 {
                Some(item_mod.values[0])
            } else if item_mod.values.len() >= 2 {
                let sum: f64 = item_mod.values.iter().sum();
                Some(round_py(sum / item_mod.values.len() as f64, 1))
            } else {
                None
            };

            let min_val: Option<f64> = if is_granted_skill {
                val.map(|v| (v as i64) as f64)
            } else if let Some(v) = val {
                if is_unique {
                    Some(v)
                } else if let Some(fv) = fixed_val {
                    Some(fv)
                } else {
                    Some(round_min_val(v, min_roll_ratio))
                }
            } else {
                None
            };

            let mut is_key = is_granted_skill
                || (!is_low
                    && !is_in_dps
                    && !is_in_def
                    && hints.iter().any(|h| tmpl_lower.contains(h)));
            if item_mod.origin == ModOrigin::Rune && !is_granted_skill {
                is_key = false;
            }

            let origin_tag = if is_granted_skill {
                "SKILL"
            } else {
                match item_mod.origin {
                    ModOrigin::Explicit => "EXP",
                    ModOrigin::Implicit => "IMP",
                    ModOrigin::Rune => "RUNE",
                    ModOrigin::Enchant => "ENC",
                    ModOrigin::Fractured => "FRAC",
                    ModOrigin::Desecrated => "DES",
                    ModOrigin::Crafted => "CRFT",
                }
            };

            let tier_tag = match (
                item_mod.affix_type.as_deref().filter(|s| !s.is_empty()),
                item_mod.tier.filter(|&t| t != 0),
            ) {
                (Some(at), Some(tier)) => {
                    let letter = at
                        .chars()
                        .next()
                        .map(|c| c.to_ascii_uppercase())
                        .unwrap_or('?');
                    format!("{letter} T{tier}")
                }
                (_, Some(tier)) => format!("T{tier}"),
                _ => String::new(),
            };

            let is_intrinsic_skill = INTRINSIC_NO_TRADE_SKILLS.contains(&mod_low.as_str())
                || (is_granted_skill && stat_id.is_none());
            let row_filter_kind = if is_intrinsic_skill {
                "intrinsic_skill"
            } else {
                ""
            };
            if is_intrinsic_skill {
                is_key = true;
                stat_id = None;
            }

            let note = if is_in_dps {
                t_args("stat.note.in_dps", &[])
            } else if is_in_def {
                t_args("stat.note.in_defence", &[])
            } else if item_mod.origin == ModOrigin::Rune && !is_granted_skill {
                t_args("stat.note.rune_socket", &[])
            } else if is_intrinsic_skill {
                if mod_low == "grants skill: parry" && item.item_class == "Two Hand Swords" {
                    t_args("stat.note.parry_swords", &[])
                } else if mod_low == "grants skill: parry" && item.item_class == "Targes" {
                    t_args("stat.note.parry_targes", &[])
                } else {
                    t_args("stat.note.intrinsic_skill", &[])
                }
            } else if stat_id.is_none() {
                t_args("stat.note.unmatched", &[])
            } else {
                String::new()
            };

            let is_single_ele_res = SINGLE_ELE_RE.is_match(&item_mod.clean_text);
            let enabled = !is_unique
                && !is_normal
                && (stat_id.is_some() || is_intrinsic_skill)
                && (is_granted_skill
                    || (!is_in_dps
                        && !is_in_def
                        && item_mod.origin != ModOrigin::Rune
                        && is_key
                        && !(ele_res_count >= 2 && is_single_ele_res)
                        && !val.is_some_and(|v| v < 0.0)));

            let can_merge_explicit = item_mod.origin == ModOrigin::Explicit
                && !is_granted_skill
                && !is_intrinsic_skill
                && !is_in_dps
                && !is_in_def
                && !invert
                && stat_id.is_some()
                && fixed_val.is_none()
                && item_mod.values.len() == 1
                && val.is_some_and(|v| v > 0.0);

            if can_merge_explicit {
                if let (Some(sid), Some(cur_val)) = (stat_id.as_deref(), val) {
                    if let Some(&prev_idx) = merge_idx_by_stat.get(sid) {
                        let prev = &mut rows[prev_idx];
                        if let Some(prev_val) = prev.value {
                            let fmt_prev = fmt_num_py(prev_val);
                            let fmt_cur = fmt_num_py(cur_val);
                            let new_val = prev_val + cur_val;
                            let fmt_new = fmt_num_py(new_val);
                            let parts = merge_parts_by_idx
                                .entry(prev_idx)
                                .or_insert_with(|| vec![fmt_prev]);
                            parts.push(fmt_cur);
                            prev.value = Some(new_val);
                            prev.min_val = Some(if is_unique {
                                new_val
                            } else {
                                round_min_val(new_val, min_roll_ratio)
                            });
                            prev.label = UNSIGNED_NUM_RE
                                .replace(&prev.label, regex::NoExpand(fmt_new.as_str()))
                                .into_owned();
                            prev.note = parts.join(" + ");
                            if !prev.tier_tag.is_empty() && !tier_tag.is_empty() {
                                let prev_l =
                                    prev.tier_tag.chars().next().map(|c| c.to_ascii_uppercase());
                                let cur_l = tier_tag.chars().next().map(|c| c.to_ascii_uppercase());
                                if matches!(
                                    (prev_l, cur_l),
                                    (Some('P'), Some('S')) | (Some('S'), Some('P'))
                                ) {
                                    prev.tier_tag = "P+S".to_string();
                                } else if !prev.tier_tag.contains(&tier_tag) {
                                    prev.tier_tag = format!("{}+{tier_tag}", prev.tier_tag);
                                }
                            }
                            prev.enabled = prev.enabled || enabled;
                            prev.is_key_mod = prev.is_key_mod || is_key;
                            continue;
                        }
                    }
                }
            }

            let new_idx = rows.len();
            rows.push(TradeFilterRow {
                label: item_mod.clean_text.clone(),
                stat_id: stat_id.clone(),
                filter_kind: Some(row_filter_kind.to_string()),
                value: val,
                min_val,
                max_val: None,
                invert,
                enabled,
                origin_tag: origin_tag.to_string(),
                tier_tag,
                note,
                is_key_mod: is_key,
                is_low_value: is_low,
            });
            if can_merge_explicit {
                if let Some(sid) = stat_id {
                    merge_idx_by_stat.insert(sid, new_idx);
                }
            }
        }

        // 4. Pseudo totals (Life and Elemental Resistance)
        if !is_unique && !is_normal {
            let total_life = item.pseudo_totals.get("total_life").copied().unwrap_or(0.0);
            if total_life > 0.0 {
                rows.push(TradeFilterRow {
                    label: t_args(
                        "stat.pseudo.life_label",
                        &[("val", &(total_life as i64).to_string())],
                    ),
                    stat_id: Some("pseudo.pseudo_total_life".to_string()),
                    filter_kind: Some(String::new()),
                    value: Some(total_life),
                    min_val: Some(round_min_val(total_life, min_roll_ratio)),
                    max_val: None,
                    invert: false,
                    enabled: false,
                    origin_tag: "PSD".to_string(),
                    tier_tag: String::new(),
                    note: t_args("stat.pseudo.life_note", &[]),
                    is_key_mod: false,
                    is_low_value: false,
                });
            }
            let total_ele = item
                .pseudo_totals
                .get("total_ele_res")
                .copied()
                .unwrap_or(0.0);
            if total_ele > 0.0 && ele_res_count >= 2 {
                rows.push(TradeFilterRow {
                    label: t_args(
                        "stat.pseudo.ele_label",
                        &[("val", &(total_ele as i64).to_string())],
                    ),
                    stat_id: Some("pseudo.pseudo_total_elemental_resistance".to_string()),
                    filter_kind: Some(String::new()),
                    value: Some(total_ele),
                    min_val: Some(round_min_val(total_ele, min_roll_ratio)),
                    max_val: None,
                    invert: false,
                    enabled: true,
                    origin_tag: "PSD".to_string(),
                    tier_tag: String::new(),
                    note: t_args("stat.pseudo.ele_note", &[]),
                    is_key_mod: true,
                    is_low_value: false,
                });
            }
        }

        // 5. Meta filters (iLvl, Sockets, Gem Level, Quality, Corrupted)
        if let Some(ilvl) = item.item_level {
            if !is_unique && item.waystone_tier.is_none() {
                rows.push(TradeFilterRow {
                    label: format!("Item Level: {ilvl}"),
                    stat_id: None,
                    filter_kind: Some("ilvl".to_string()),
                    value: Some(ilvl as f64),
                    min_val: Some(ilvl as f64),
                    max_val: None,
                    invert: false,
                    enabled: is_normal || ilvl >= 81,
                    origin_tag: "META".to_string(),
                    tier_tag: String::new(),
                    note: String::new(),
                    is_key_mod: false,
                    is_low_value: false,
                });
            }
        }
        if item.rune_sockets > 0 {
            rows.push(TradeFilterRow {
                label: t_args(
                    "stat.sockets_label",
                    &[("val", &item.rune_sockets.to_string())],
                ),
                stat_id: None,
                filter_kind: Some("sockets".to_string()),
                value: Some(item.rune_sockets as f64),
                min_val: Some(item.rune_sockets as f64),
                max_val: None,
                invert: false,
                enabled: item.corrupted,
                origin_tag: "SOCK".to_string(),
                tier_tag: String::new(),
                note: String::new(),
                is_key_mod: false,
                is_low_value: false,
            });
        }
        if is_gem {
            if let Some(glvl) = item.gem_level {
                rows.push(TradeFilterRow {
                    label: t_args("stat.gem_level_label", &[("val", &glvl.to_string())]),
                    stat_id: None,
                    filter_kind: Some("gem_level".to_string()),
                    value: Some(glvl as f64),
                    min_val: Some(glvl as f64),
                    max_val: None,
                    invert: false,
                    enabled: true,
                    origin_tag: "GEM".to_string(),
                    tier_tag: String::new(),
                    note: String::new(),
                    is_key_mod: false,
                    is_low_value: false,
                });
            }
        }
        if item.quality > 0 && is_gem {
            rows.push(TradeFilterRow {
                label: format!("Quality: +{}%", item.quality),
                stat_id: None,
                filter_kind: Some("quality".to_string()),
                value: Some(item.quality as f64),
                min_val: Some(item.quality as f64),
                max_val: None,
                invert: false,
                enabled: item.quality >= 15,
                origin_tag: "QUAL".to_string(),
                tier_tag: String::new(),
                note: String::new(),
                is_key_mod: false,
                is_low_value: false,
            });
        }
        if !is_gem && item.rarity != "Currency" {
            rows.push(TradeFilterRow {
                label: if item.corrupted {
                    t_args("stat.corrupted_yes", &[])
                } else {
                    t_args("stat.corrupted_no", &[])
                },
                stat_id: None,
                filter_kind: Some("corrupted".to_string()),
                value: Some(if item.corrupted { 1.0 } else { 0.0 }),
                min_val: None,
                max_val: None,
                invert: false,
                enabled: (!is_normal && item.waystone_tier.is_none()) || item.corrupted,
                origin_tag: "CORR".to_string(),
                tier_tag: String::new(),
                note: String::new(),
                is_key_mod: false,
                is_low_value: false,
            });
        }

        rows
    }

    /// Build a GGG `/api/trade2/search/poe2/{league}` JSON payload.
    pub fn build_trade_query(
        &self,
        item: &ParsedItem,
        filter_rows: &[TradeFilterRow],
        opts: &TradeQueryOptions,
    ) -> Value {
        let is_unique = !opts.upgrade_search
            && opts.rarity_filter.is_none()
            && item.rarity == "Unique"
            && !item.name.is_empty()
            && !item.unidentified;
        let is_gem = item.rarity == "Gem" || item.item_class.contains("Gem");
        let category = category_for(&item.item_class);

        let mut stat_filters: Vec<Value> = Vec::new();
        let mut type_filters: Map<String, Value> = Map::new();
        let mut equipment_filters: Map<String, Value> = Map::new();
        let mut misc_filters: Map<String, Value> = Map::new();
        let mut map_filters: Map<String, Value> = Map::new();

        if !is_gem && item.rarity != "Currency" {
            if let Some(rf_raw) = opts.rarity_filter.as_deref() {
                let rf = rf_raw.trim().to_lowercase();
                if !rf.is_empty() && rf != "any" {
                    type_filters.insert("rarity".to_string(), json!({ "option": rf }));
                }
            } else if opts.upgrade_search {
                if !opts.include_uniques {
                    type_filters.insert("rarity".to_string(), json!({ "option": "nonunique" }));
                }
            } else if is_unique {
                type_filters.insert("rarity".to_string(), json!({ "option": "unique" }));
            } else if item.rarity == "Normal" {
                type_filters.insert("rarity".to_string(), json!({ "option": "normal" }));
            } else {
                type_filters.insert("rarity".to_string(), json!({ "option": "nonunique" }));
            }
        }

        let safe_base_for_query = !item.base_type.is_empty()
            && (item.rarity != "Magic" || item.base_type.starts_with("Waystone (Tier "));
        let by_base = (is_unique
            || opts.use_base_type
            || category.is_none()
            || is_gem
            || item.rarity == "Currency")
            && safe_base_for_query;
        if !by_base {
            if let Some(cat) = category {
                type_filters.insert("category".to_string(), json!({ "option": cat }));
            }
        }

        let (mut resolved_kind, mut resolved_val) =
            self.resolve_item_name_query(&opts.name_query, &item.base_type);
        let mut resolved_embedded_base = String::new();
        if resolved_kind == "term" {
            let (emb_u, emb_b) = self.extract_unique_and_base(&resolved_val);
            if !emb_u.is_empty() {
                resolved_kind = "unique".to_string();
                resolved_val = emb_u.clone();
                if !emb_b.is_empty() && emb_b.to_lowercase() != emb_u.to_lowercase() {
                    resolved_embedded_base = emb_b;
                }
            }
        }

        match resolved_kind.as_str() {
            "unique" => {
                let rar_opt = type_filters
                    .get("rarity")
                    .and_then(|v| v.get("option"))
                    .and_then(Value::as_str);
                if rar_opt.is_some_and(|r| r != "unique") {
                    type_filters.remove("rarity");
                }
                type_filters.remove("category");
            }
            "base" => {
                type_filters.remove("category");
            }
            "term" => {
                if let Some(cat) = category {
                    type_filters.insert("category".to_string(), json!({ "option": cat }));
                }
            }
            _ => {}
        }

        let want_intrinsic_parry = filter_rows.iter().any(|r| {
            r.enabled
                && r.filter_kind.as_deref() == Some("intrinsic_skill")
                && r.label.trim().to_lowercase() == "grants skill: parry"
        });
        if resolved_kind.is_empty() && want_intrinsic_parry {
            if item.item_class == "Two Hand Swords" {
                let target_parry_base = if opts.max_req_level.is_some_and(|lvl| lvl < 79) {
                    "Flourished Longsword"
                } else if matches!(
                    item.base_type.as_str(),
                    "Flourished Longsword" | "Balanced Longsword"
                ) {
                    item.base_type.as_str()
                } else {
                    "Flourished Longsword"
                };
                resolved_kind = "base".to_string();
                resolved_val = target_parry_base.to_string();
                type_filters.remove("category");
            } else if item.item_class == "Targes" {
                resolved_kind = "term".to_string();
                resolved_val = "Targe".to_string();
            }
        } else if resolved_kind.is_empty()
            && safe_base_for_query
            && filter_rows
                .iter()
                .any(|r| r.enabled && r.filter_kind.as_deref() == Some("intrinsic_skill"))
        {
            resolved_kind = "base".to_string();
            resolved_val = item.base_type.clone();
            type_filters.remove("category");
        }

        for row in filter_rows {
            if !row.enabled {
                continue;
            }
            if let Some(raw_fk) = row.filter_kind.as_deref().filter(|s| !s.is_empty()) {
                let fk = match raw_fk {
                    "armour" => "ar",
                    "evasion" => "ev",
                    other => other,
                };
                if fk == "intrinsic_skill" {
                    continue;
                }
                if fk == "corrupted" {
                    let is_corr = if let Some(v) = row.value {
                        v != 0.0
                    } else if let Some(m) = row.min_val {
                        m != 0.0
                    } else {
                        item.corrupted
                    };
                    misc_filters.insert(
                        "corrupted".to_string(),
                        json!({ "option": if is_corr { "true" } else { "false" } }),
                    );
                    continue;
                }
                if row.min_val.is_none() && row.max_val.is_none() {
                    continue;
                }
                if MAP_FILTER_KINDS.contains(&fk) {
                    let mut map_rng = Map::new();
                    if let Some(lo) = row.min_val {
                        map_rng.insert("min".to_string(), json!(round_py(lo, 0) as i64));
                    }
                    if let Some(hi) = row.max_val {
                        map_rng.insert("max".to_string(), json!(round_py(hi, 0) as i64));
                    }
                    map_filters.insert(fk.to_string(), Value::Object(map_rng));
                } else if fk == "ilvl" {
                    type_filters.insert(
                        "ilvl".to_string(),
                        Value::Object(cast_filter_range("ilvl", row.min_val, row.max_val)),
                    );
                } else if fk == "quality" {
                    type_filters.insert(
                        "quality".to_string(),
                        Value::Object(cast_filter_range("quality", row.min_val, row.max_val)),
                    );
                } else if fk == "gem_level" {
                    misc_filters.insert(
                        "gem_level".to_string(),
                        Value::Object(cast_filter_range("gem_level", row.min_val, row.max_val)),
                    );
                } else if fk == "sockets" {
                    equipment_filters.insert(
                        "rune_sockets".to_string(),
                        Value::Object(cast_filter_range("rune_sockets", row.min_val, row.max_val)),
                    );
                } else if VALID_EQUIPMENT_FILTERS.contains(&fk) {
                    equipment_filters.insert(
                        fk.to_string(),
                        Value::Object(cast_filter_range(fk, row.min_val, row.max_val)),
                    );
                }
            } else if let Some(sid) = row.stat_id.as_deref().filter(|s| !s.is_empty()) {
                let (lo, hi) = if row.invert {
                    (row.max_val.map(|v| -v), row.min_val.map(|v| -v))
                } else {
                    (row.min_val, row.max_val)
                };
                let mut val_obj = Map::new();
                if let Some(min_v) = lo {
                    val_obj.insert("min".to_string(), json!(min_v));
                }
                if let Some(max_v) = hi {
                    val_obj.insert("max".to_string(), json!(max_v));
                }
                let mut entry = Map::new();
                entry.insert("id".to_string(), json!(sid));
                if !val_obj.is_empty() {
                    entry.insert("value".to_string(), Value::Object(val_obj));
                }
                stat_filters.push(Value::Object(entry));
            }
        }

        let mut filters = Map::new();
        filters.insert(
            "type_filters".to_string(),
            json!({ "filters": Value::Object(type_filters) }),
        );
        if !equipment_filters.is_empty() {
            filters.insert(
                "equipment_filters".to_string(),
                json!({ "filters": Value::Object(equipment_filters) }),
            );
        }
        if !misc_filters.is_empty() {
            filters.insert(
                "misc_filters".to_string(),
                json!({ "filters": Value::Object(misc_filters) }),
            );
        }
        if !map_filters.is_empty() {
            filters.insert(
                "map_filters".to_string(),
                json!({ "filters": Value::Object(map_filters) }),
            );
        }
        if let Some(max_lvl) = opts.max_req_level.filter(|&l| l > 0) {
            filters.insert(
                "req_filters".to_string(),
                json!({ "filters": { "lvl": { "max": max_lvl } } }),
            );
        }
        if let Some(max_p) = opts.max_price.filter(|&p| p > 0.0) {
            let mut price_filter = Map::new();
            price_filter.insert("max".to_string(), json!(round_py(max_p, 2)));
            if let Some(cur) = opts
                .price_currency
                .as_deref()
                .filter(|c| !c.is_empty() && *c != "exalted_eq")
            {
                price_filter.insert("option".to_string(), json!(cur));
            }
            filters.insert(
                "trade_filters".to_string(),
                json!({ "filters": { "price": Value::Object(price_filter) } }),
            );
        }

        let mut query_obj = Map::new();
        query_obj.insert(
            "status".to_string(),
            json!({ "option": if opts.instant_only { "securable" } else { "available" } }),
        );
        query_obj.insert("filters".to_string(), Value::Object(filters));

        if !stat_filters.is_empty() {
            if opts.match_all || stat_filters.len() <= 2 {
                query_obj.insert(
                    "stats".to_string(),
                    json!([{ "type": "and", "filters": stat_filters }]),
                );
            } else {
                let min_count = default_match_count(stat_filters.len());
                query_obj.insert(
                    "stats".to_string(),
                    json!([{
                        "type": "count",
                        "filters": stat_filters,
                        "value": { "min": min_count },
                    }]),
                );
            }
        }

        match resolved_kind.as_str() {
            "unique" => {
                query_obj.insert("name".to_string(), json!(resolved_val));
                if !resolved_embedded_base.is_empty() {
                    query_obj.insert("type".to_string(), json!(resolved_embedded_base));
                }
            }
            "base" => {
                query_obj.insert("type".to_string(), json!(resolved_val));
            }
            "term" => {
                query_obj.insert("term".to_string(), json!(resolved_val));
            }
            _ => {
                if is_unique {
                    query_obj.insert("name".to_string(), json!(item.name));
                }
                if by_base && !item.base_type.is_empty() && safe_base_for_query {
                    query_obj.insert("type".to_string(), json!(item.base_type));
                }
            }
        }

        let sort_val = match &opts.sort_order {
            Some(map) if !map.is_empty() => json!(map),
            _ => json!({ "price": "asc" }),
        };

        json!({
            "query": Value::Object(query_obj),
            "sort": sort_val,
        })
    }

    /// Return a verified Sanctum/Relic stat ID (preferring `sanctum.*` group).
    pub fn find_sanctum_stat_id(&self, keyword: &str) -> Option<String> {
        let kw = keyword.trim().to_lowercase();
        if kw.is_empty() {
            return None;
        }
        let st = self.state.read().unwrap_or_else(|e| e.into_inner());
        let mut fallback_sid: Option<String> = None;
        for entry in &st.catalog_entries {
            let ref_low = entry.ref_text.to_lowercase();
            if !ref_low.contains(&kw) {
                continue;
            }
            if let Some(sid) = ids_get(&entry.ids, "sanctum").filter(|s| !s.is_empty()) {
                return Some(sid.to_string());
            }
            if fallback_sid.is_none() {
                if let Some(sid) = ids_get(&entry.ids, "explicit").filter(|s| !s.is_empty()) {
                    if [
                        "honour",
                        "merchant",
                        "sacred water",
                        "fountain",
                        "relic",
                        "zarokh",
                    ]
                    .iter()
                    .any(|tok| ref_low.contains(tok))
                    {
                        fallback_sid = Some(sid.to_string());
                    }
                }
            }
        }
        fallback_sid
    }

    /// Build a verified Trade2 query for Djinn Barya, Inscribed Ultimatum, or Sanctum Relics.
    /// Never emits forbidden `area_level` or `num_trials` filters (maps area level -> `ilvl`).
    pub fn build_trial_trade_query(&self, kind: &str, opts: &TrialTradeQueryOptions) -> Value {
        let norm_kind = if kind.trim().is_empty() {
            "barya".to_string()
        } else {
            kind.trim().to_lowercase()
        };
        let mut type_filters = Map::new();
        let mut ilvl_rng = Map::new();
        if let Some(min_lvl) = opts.min_area_level.filter(|&l| l > 0) {
            ilvl_rng.insert("min".to_string(), json!(min_lvl));
        }
        if let Some(max_lvl) = opts.max_area_level.filter(|&l| l > 0) {
            ilvl_rng.insert("max".to_string(), json!(max_lvl));
        }
        if !ilvl_rng.is_empty() {
            type_filters.insert("ilvl".to_string(), Value::Object(ilvl_rng));
        }

        let mut query_obj = Map::new();
        query_obj.insert(
            "status".to_string(),
            json!({ "option": if opts.instant_only { "securable" } else { "available" } }),
        );

        let cleaned_name = opts.name_query.trim();
        match norm_kind.as_str() {
            "barya" => {
                query_obj.insert(
                    "type".to_string(),
                    json!(if cleaned_name.is_empty() {
                        "Djinn Barya"
                    } else {
                        cleaned_name
                    }),
                );
            }
            "ultimatum" => {
                query_obj.insert(
                    "type".to_string(),
                    json!(if cleaned_name.is_empty() {
                        "Inscribed Ultimatum"
                    } else {
                        cleaned_name
                    }),
                );
            }
            "relic" => {
                if !cleaned_name.is_empty() {
                    let (rk, rv) = self.resolve_item_name_query(cleaned_name, "");
                    if rk == "unique" {
                        query_obj.insert("name".to_string(), json!(rv));
                    } else if rk == "base" {
                        query_obj.insert("type".to_string(), json!(rv));
                    } else {
                        type_filters
                            .insert("category".to_string(), json!({ "option": "sanctum.relic" }));
                        query_obj.insert("term".to_string(), json!(rv));
                    }
                } else {
                    type_filters
                        .insert("category".to_string(), json!({ "option": "sanctum.relic" }));
                }
            }
            _ => {
                query_obj.insert(
                    "type".to_string(),
                    json!(if cleaned_name.is_empty() {
                        "Djinn Barya"
                    } else {
                        cleaned_name
                    }),
                );
            }
        }

        let mut filters = Map::new();
        filters.insert(
            "type_filters".to_string(),
            json!({ "filters": Value::Object(type_filters) }),
        );

        let mut stat_filters = Vec::new();
        for row in &opts.relic_filters {
            if !row.enabled {
                continue;
            }
            let Some(sid) = row
                .stat_id
                .as_deref()
                .map(str::trim)
                .filter(|s| !s.is_empty())
            else {
                continue;
            };
            let (lo, hi) = if row.invert {
                (row.max_val.map(|v| -v), row.min_val.map(|v| -v))
            } else {
                (row.min_val, row.max_val)
            };
            let mut val_obj = Map::new();
            if let Some(min_v) = lo {
                val_obj.insert("min".to_string(), json!(min_v));
            }
            if let Some(max_v) = hi {
                val_obj.insert("max".to_string(), json!(max_v));
            }
            let mut entry = Map::new();
            entry.insert("id".to_string(), json!(sid));
            if !val_obj.is_empty() {
                entry.insert("value".to_string(), Value::Object(val_obj));
            }
            stat_filters.push(Value::Object(entry));
        }
        if !stat_filters.is_empty() {
            query_obj.insert(
                "stats".to_string(),
                json!([{ "type": "and", "filters": stat_filters }]),
            );
        }

        let mut price_filter = Map::new();
        if opts.min_budget > 0.0 {
            price_filter.insert("min".to_string(), json!(round_py(opts.min_budget, 2)));
        }
        if opts.max_budget > 0.0 {
            price_filter.insert("max".to_string(), json!(round_py(opts.max_budget, 2)));
        }
        if !opts.budget_currency.is_empty() && opts.budget_currency != "exalted_eq" {
            price_filter.insert("option".to_string(), json!(opts.budget_currency));
        }
        if !price_filter.is_empty() {
            filters.insert(
                "trade_filters".to_string(),
                json!({ "filters": { "price": Value::Object(price_filter) } }),
            );
        }
        query_obj.insert("filters".to_string(), Value::Object(filters));

        let sort_val = match opts.sort_mode.as_str() {
            "price_desc" => json!({ "price": "desc" }),
            "newest" => json!({ "indexed": "desc" }),
            // `ilvl_desc` and `profit_desc` are client-side re-sorted (never send unverified Trade2 sort keys).
            _ => json!({ "price": "asc" }),
        };

        json!({
            "query": Value::Object(query_obj),
            "sort": sort_val,
        })
    }
}

fn meta_map_row(label: String, kind: &str, val: i32) -> TradeFilterRow {
    TradeFilterRow {
        label,
        stat_id: None,
        filter_kind: Some(kind.to_string()),
        value: Some(val as f64),
        min_val: Some(val as f64),
        max_val: None,
        invert: false,
        enabled: false,
        origin_tag: "MAP".to_string(),
        tier_tag: String::new(),
        note: String::new(),
        is_key_mod: false,
        is_low_value: false,
    }
}

/// Build an official non-expiring PoE2 Trade browser search URL (`?q=...`).
pub fn build_trade_site_url(league: &str, query_payload: &Value) -> String {
    let q_json = serde_json::to_string(query_payload).unwrap_or_else(|_| "{}".to_string());
    format!(
        "https://pathofexile2.com/trade/search/poe2/{}?q={}",
        python_quote(league, true),
        python_quote(&q_json, true),
    )
}

/// Build a Trade2 URL filtered to a specific seller account.
pub fn build_seller_trade_url(league: &str, query_payload: &Value, seller: &str) -> String {
    let mut cloned = query_payload.clone();
    if let Some(root) = cloned.as_object_mut() {
        let query = root
            .entry("query")
            .or_insert_with(|| Value::Object(Map::new()));
        if let Some(q_obj) = query.as_object_mut() {
            let filters = q_obj
                .entry("filters")
                .or_insert_with(|| Value::Object(Map::new()));
            if let Some(f_obj) = filters.as_object_mut() {
                let trade_filters = f_obj
                    .entry("trade_filters")
                    .or_insert_with(|| Value::Object(Map::new()));
                if let Some(tf_obj) = trade_filters.as_object_mut() {
                    let inner = tf_obj
                        .entry("filters")
                        .or_insert_with(|| Value::Object(Map::new()));
                    if let Some(inner_obj) = inner.as_object_mut() {
                        inner_obj.insert("account".to_string(), json!({ "input": seller }));
                    }
                }
            }
        }
    }
    build_trade_site_url(league, &cloned)
}

/// Convert any PoE2 Trade search URL into the official 1.0 Live Search (`/live`) URL.
pub fn to_live_trade_url(url: &str) -> String {
    let raw = url.trim();
    if raw.is_empty() {
        return String::new();
    }
    let (base, suffix) = if let Some((b, q)) = raw.split_once('?') {
        (b, format!("?{q}"))
    } else if let Some((b, f)) = raw.split_once('#') {
        (b, format!("#{f}"))
    } else {
        (raw, String::new())
    };

    let normalized = LEGACY_TRADE2_RE
        .replace(base, "https://pathofexile2.com/trade/search/")
        .into_owned();
    let mut normalized = normalized.trim_end_matches('/').to_string();
    if LIVE_QUERY_ID_RE.is_match(&normalized) && !normalized.to_lowercase().ends_with("/live") {
        normalized.push_str("/live");
    }
    format!("{normalized}{suffix}")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn prefix_hash_with_plus_matches_python_lookbehind() {
        assert_eq!(
            prefix_hash_with_plus("# to life and # mana"),
            "+# to life and +# mana"
        );
        assert_eq!(prefix_hash_with_plus("+#% foo (#%)"), "+#% foo (#%)");
        assert_eq!(prefix_hash_with_plus("foo#bar #baz"), "foo#bar +#baz");
    }

    #[test]
    fn find_bounded_token_matches_ascii_boundaries() {
        assert_eq!(
            find_bounded_token("agnar runemastered vampiric longsword", "agnar"),
            Some((0, 5))
        );
        assert_eq!(find_bounded_token("ragnarok", "agnar"), None);
        assert_eq!(
            find_bounded_token("painter's servant (torn gloves)", "painter's servant"),
            Some((0, 17))
        );
        assert_eq!(find_bounded_token("x'agnar", "agnar"), None);
    }

    #[test]
    fn trial_trade_query_never_emits_forbidden_filters() {
        let matcher = StatMatcher::new();
        for kind in ["barya", "ultimatum", "relic"] {
            let q = matcher.build_trial_trade_query(
                kind,
                &TrialTradeQueryOptions {
                    min_area_level: Some(75),
                    max_area_level: Some(80),
                    min_budget: 1.0,
                    max_budget: 10.0,
                    budget_currency: "chaos".to_string(),
                    ..Default::default()
                },
            );
            let s = serde_json::to_string(&q).unwrap();
            assert!(!s.contains("area_level"), "forbidden area_level in {s}");
            assert!(!s.contains("num_trials"), "forbidden num_trials in {s}");
            assert_eq!(
                q["query"]["filters"]["type_filters"]["filters"]["ilvl"]["min"],
                75
            );
            assert_eq!(
                q["query"]["filters"]["type_filters"]["filters"]["ilvl"]["max"],
                80
            );
        }
    }

    #[test]
    fn negate_bound_inversion_and_duplicate_ps_merge() {
        let matcher = StatMatcher::new();
        let neg_row = TradeFilterRow {
            label: "10% reduced Movement Speed".to_string(),
            stat_id: Some("explicit.stat_2250533757".to_string()),
            filter_kind: Some(String::new()),
            value: Some(10.0),
            min_val: Some(8.0),
            max_val: Some(12.0),
            invert: true,
            enabled: true,
            origin_tag: "EXP".to_string(),
            tier_tag: String::new(),
            note: String::new(),
            is_key_mod: false,
            is_low_value: false,
        };
        let item = ParsedItem {
            item_class: "Boots".to_string(),
            rarity: "Rare".to_string(),
            ..Default::default()
        };
        let q = matcher.build_trade_query(&item, &[neg_row], &TradeQueryOptions::default());
        assert_eq!(q["query"]["stats"][0]["filters"][0]["value"]["min"], -12.0);
        assert_eq!(q["query"]["stats"][0]["filters"][0]["value"]["max"], -8.0);

        let item_ps = ParsedItem {
            item_class: "Body Armours".to_string(),
            rarity: "Rare".to_string(),
            mods: vec![
                ItemMod {
                    raw_text: "+40 to maximum Life".to_string(),
                    clean_text: "+40 to maximum Life".to_string(),
                    values: vec![40.0],
                    origin: ModOrigin::Explicit,
                    affix_type: Some("prefix".to_string()),
                    tier: Some(3),
                    ..Default::default()
                },
                ItemMod {
                    raw_text: "+25 to maximum Life".to_string(),
                    clean_text: "+25 to maximum Life".to_string(),
                    values: vec![25.0],
                    origin: ModOrigin::Explicit,
                    affix_type: Some("suffix".to_string()),
                    tier: Some(4),
                    ..Default::default()
                },
            ],
            ..Default::default()
        };
        let rows = matcher.build_filter_rows(&item_ps, 0.85);
        let merged = rows
            .iter()
            .find(|r| r.label.contains("maximum Life"))
            .unwrap();
        assert_eq!(merged.value, Some(65.0));
        assert_eq!(merged.tier_tag, "P+S");
        assert_eq!(merged.note, "40 + 25");
        assert_eq!(merged.label, "+65 to maximum Life");
    }
}

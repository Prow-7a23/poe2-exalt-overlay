//! Path of Exile 2 clipboard item text and official `/api/trade2/fetch` JSON parser.

use crate::client_normalizer::normalize_poe2_clipboard_text;
use once_cell::sync::Lazy;
use poe2_core::data_loader::load_data_json_string;
use poe2_core::i18n::t;
use poe2_core::models::{
    ArmourStats, DisplayProperty, ItemMod, ModOrigin, ParsedItem, WeaponStats,
};
use poe2_core::text::{collapse_ws, round_py, tr_lower};
use regex::{Captures, Regex, RegexBuilder};
use serde_json::Value;
use std::cmp::Reverse;
use std::collections::{HashMap, HashSet};
use std::sync::{Arc, RwLock};
use thiserror::Error;

/// Errors returned by [`parse_item_text`].
#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum ParseError {
    #[error("{0}")]
    EmptyText(String),
    #[error("{0}")]
    NoValidBlock(String),
}

static PROP_NUM_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(-?\d+(?:\.\d+)?)").unwrap());
static RANGE_PAIR_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)").unwrap());
static ELE_PART_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(
        r"(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)(?:\s*\((fire|cold|lightning|augmented)\))?",
    )
    .case_insensitive(true)
    .build()
    .unwrap()
});
static INLINE_ROLL_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(-?\d+(?:\.\d+)?)\s*\((-?\d+(?:\.\d+)?)(?:-(-?\d+(?:\.\d+)?))?\)").unwrap()
});
static ADV_HEADER_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(
        r#"^\{\s*((?:(?:Fractured|Desecrated|Crafted|Implicit|Enchant|Rune|Unique|Mastercrafted|Prefix|Suffix)\s+)*)Modifier(?:\s+"([^"]*)")?(?:\s+\(Tier:\s*(\d+)\))?.*\}$"#,
    )
    .case_insensitive(true)
    .build()
    .unwrap()
});
static ORIGIN_TAG_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"\s*\((implicit|rune|augment|enchant|fractured|desecrated|crafted)\)\s*$")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static PRICE_NOTE_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(
        r"^(?:Note:\s*)?~(price|b/o|exact)\s+(\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?)\s+(.+?)\s*$",
    )
    .case_insensitive(true)
    .build()
    .unwrap()
});
static TRADE_MARKUP_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"\[(?:[^|\]]+\|)?([^\]]+)\]").unwrap());
static TEMPLATE_ARG_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\{(\d+)\}").unwrap());
static WAYSTONE_TIER_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"\(Tier\s+(\d+)\)")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static MAGIC_SUFFIX_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+of\s+.+$").unwrap());
static REQ_LVL_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"\bLevel:?\s*(\d+)")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static REQ_STR_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"(?:\bStr(?:ength)?:\s*(\d+)|(\d+)\s+Str\b)")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static REQ_DEX_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"(?:\bDex(?:terity)?:\s*(\d+)|(\d+)\s+Dex\b)")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static REQ_INT_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"(?:\bInt(?:elligence)?:\s*(\d+)|(\d+)\s+Int\b)")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static STACK_SIZE_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"(\d+)\s*/\s*(\d+)").unwrap());
static SOCKET_S_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\bS\b").unwrap());
static POECDN_GEN_IMG_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"/gen/image/([A-Za-z0-9_+=-]+)/").unwrap());

static PSEUDO_LIFE_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"^([+-]?\d+(?:\.\d+)?)\s+to maximum Life$")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static PSEUDO_RES_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"^([+-]?\d+(?:\.\d+)?)%\s+to\s+(Fire|Cold|Lightning|Chaos)\s+Resistance$")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static PSEUDO_DUAL_RES_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(
        r"^([+-]?\d+(?:\.\d+)?)%\s+to\s+(Fire|Cold|Lightning|Chaos)\s+and\s+(Fire|Cold|Lightning|Chaos)\s+Resistances?$",
    )
    .case_insensitive(true)
    .build()
    .unwrap()
});
static PSEUDO_ALL_ELE_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(r"^([+-]?\d+(?:\.\d+)?)%\s+to\s+all\s+Elemental\s+Resistances$")
        .case_insensitive(true)
        .build()
        .unwrap()
});
static PSEUDO_ATTR_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(
        r"^([+-]?\d+(?:\.\d+)?)\s+to\s+(Strength|Dexterity|Intelligence|all Attributes)$",
    )
    .case_insensitive(true)
    .build()
    .unwrap()
});
static PSEUDO_DUAL_ATTR_RE: Lazy<Regex> = Lazy::new(|| {
    RegexBuilder::new(
        r"^([+-]?\d+(?:\.\d+)?)\s+to\s+(Strength|Dexterity|Intelligence)\s+and\s+(Strength|Dexterity|Intelligence)$",
    )
    .case_insensitive(true)
    .build()
    .unwrap()
});

const CURRENCY_ALIASES: &[(&str, &str)] = &[
    ("ex", "exalted"),
    ("exa", "exalted"),
    ("exalt", "exalted"),
    ("exalted", "exalted"),
    ("exalted orb", "exalted"),
    ("exalted orbs", "exalted"),
    ("exalted-orb", "exalted"),
    ("div", "divine"),
    ("divine", "divine"),
    ("divine orb", "divine"),
    ("divine orbs", "divine"),
    ("divine-orb", "divine"),
    ("c", "chaos"),
    ("chaos", "chaos"),
    ("chaos orb", "chaos"),
    ("chaos orbs", "chaos"),
    ("chaos-orb", "chaos"),
    ("alch", "alch"),
    ("alchemy", "alch"),
    ("orb of alchemy", "alch"),
    ("orb-of-alchemy", "alch"),
    ("annul", "annul"),
    ("annulment", "annul"),
    ("orb of annulment", "annul"),
    ("orb-of-annulment", "annul"),
    ("vaal", "vaal"),
    ("vaal orb", "vaal"),
    ("vaal-orb", "vaal"),
    ("regal", "regal"),
    ("regal orb", "regal"),
    ("regal-orb", "regal"),
    ("chance", "chance"),
    ("orb of chance", "chance"),
    ("orb-of-chance", "chance"),
    ("mirror", "mirror"),
    ("mirror of kalandra", "mirror"),
    ("mirror-of-kalandra", "mirror"),
    ("gcp", "gcp"),
    ("gemcutters-prism", "gcp"),
    ("gemcutter's prism", "gcp"),
    ("artificer", "artificer"),
    ("artificers-orb", "artificer"),
    ("artificer's orb", "artificer"),
    ("aug", "aug"),
    ("orb-of-augmentation", "aug"),
    ("transmute", "transmute"),
    ("orb-of-transmutation", "transmute"),
    ("bauble", "bauble"),
    ("scrap", "scrap"),
    ("whetstone", "whetstone"),
];

const API_CLASS_MAP: &[(&str, &str)] = &[
    ("bow", "Bows"),
    ("bows", "Bows"),
    ("crossbow", "Crossbows"),
    ("crossbows", "Crossbows"),
    ("wand", "Wands"),
    ("wands", "Wands"),
    ("sceptre", "Sceptres"),
    ("sceptres", "Sceptres"),
    ("staff", "Staves"),
    ("staves", "Staves"),
    ("quarterstaff", "Quarterstaves"),
    ("quarterstaves", "Quarterstaves"),
    ("warstaff", "Quarterstaves"),
    ("warstaves", "Quarterstaves"),
    ("claw", "Claws"),
    ("claws", "Claws"),
    ("dagger", "Daggers"),
    ("daggers", "Daggers"),
    ("one hand sword", "One Hand Swords"),
    ("one hand swords", "One Hand Swords"),
    ("one handed sword", "One Hand Swords"),
    ("one-handed sword", "One Hand Swords"),
    ("one handed swords", "One Hand Swords"),
    ("one-handed swords", "One Hand Swords"),
    ("one hand axe", "One Hand Axes"),
    ("one hand axes", "One Hand Axes"),
    ("one handed axe", "One Hand Axes"),
    ("one-handed axe", "One Hand Axes"),
    ("one handed axes", "One Hand Axes"),
    ("one-handed axes", "One Hand Axes"),
    ("one hand mace", "One Hand Maces"),
    ("one hand maces", "One Hand Maces"),
    ("one handed mace", "One Hand Maces"),
    ("one-handed mace", "One Hand Maces"),
    ("one handed maces", "One Hand Maces"),
    ("one-handed maces", "One Hand Maces"),
    ("spear", "Spears"),
    ("spears", "Spears"),
    ("flail", "Flails"),
    ("flails", "Flails"),
    ("two hand sword", "Two Hand Swords"),
    ("two hand swords", "Two Hand Swords"),
    ("two handed sword", "Two Hand Swords"),
    ("two-handed sword", "Two Hand Swords"),
    ("two handed swords", "Two Hand Swords"),
    ("two-handed swords", "Two Hand Swords"),
    ("two hand axe", "Two Hand Axes"),
    ("two hand axes", "Two Hand Axes"),
    ("two handed axe", "Two Hand Axes"),
    ("two-handed axe", "Two Hand Axes"),
    ("two handed axes", "Two Hand Axes"),
    ("two-handed axes", "Two Hand Axes"),
    ("two hand mace", "Two Hand Maces"),
    ("two hand maces", "Two Hand Maces"),
    ("two handed mace", "Two Hand Maces"),
    ("two-handed mace", "Two Hand Maces"),
    ("two handed maces", "Two Hand Maces"),
    ("two-handed maces", "Two Hand Maces"),
    ("talisman", "Talismans"),
    ("talismans", "Talismans"),
    ("trap", "Traps"),
    ("traps", "Traps"),
    ("traptool", "Traps"),
    ("gloves", "Gloves"),
    ("boots", "Boots"),
    ("helmet", "Helmets"),
    ("helmets", "Helmets"),
    ("body armour", "Body Armours"),
    ("body armours", "Body Armours"),
    ("shield", "Shields"),
    ("shields", "Shields"),
    ("tower shield", "Shields"),
    ("tower shields", "Shields"),
    ("crest shield", "Shields"),
    ("crest shields", "Shields"),
    ("targe", "Targes"),
    ("targes", "Targes"),
    ("focus", "Foci"),
    ("foci", "Foci"),
    ("buckler", "Bucklers"),
    ("bucklers", "Bucklers"),
    ("quiver", "Quivers"),
    ("quivers", "Quivers"),
    ("ring", "Rings"),
    ("rings", "Rings"),
    ("amulet", "Amulets"),
    ("amulets", "Amulets"),
    ("belt", "Belts"),
    ("belts", "Belts"),
    ("jewel", "Jewels"),
    ("jewels", "Jewels"),
    ("life flask", "Life Flasks"),
    ("life flasks", "Life Flasks"),
    ("mana flask", "Mana Flasks"),
    ("mana flasks", "Mana Flasks"),
    ("charm", "Charms"),
    ("charms", "Charms"),
    ("waystone", "Waystones"),
    ("waystones", "Waystones"),
    ("trial coin", "Trial Coins"),
    ("trial coins", "Trial Coins"),
    ("inscribed ultimatum", "Inscribed Ultimatum"),
    ("relic", "Relics"),
    ("relics", "Relics"),
    ("sanctum relic", "Relics"),
    ("sanctum relics", "Relics"),
    ("tablet", "Precursor Tablets"),
    ("precursor tablet", "Precursor Tablets"),
    ("precursor tablets", "Precursor Tablets"),
    ("rune", "Runes"),
    ("runes", "Runes"),
    ("soul core", "Soul Cores"),
    ("soul cores", "Soul Cores"),
    ("socketable", "Socketable"),
    ("stackable currency", "Stackable Currency"),
    ("currency", "Stackable Currency"),
];

const ICON_SEGMENT_CLASS_MAP: &[(&str, &str)] = &[
    ("/armours/bodyarmours/", "Body Armours"),
    ("/armours/boots/", "Boots"),
    ("/armours/gloves/", "Gloves"),
    ("/armours/helmets/", "Helmets"),
    ("/armours/shields/", "Shields"),
    ("/armours/targes/", "Targes"),
    ("/armours/bucklers/", "Bucklers"),
    ("/armours/foci/", "Foci"),
    ("/quivers/", "Quivers"),
    ("/rings/", "Rings"),
    ("/amulets/", "Amulets"),
    ("/belts/", "Belts"),
    ("/weapons/twohandweapons/bows/", "Bows"),
    ("/weapons/twohandweapons/crossbows/", "Crossbows"),
    ("/weapons/twohandweapons/quarterstaves/", "Quarterstaves"),
    ("/weapons/twohandweapons/warstaves/", "Quarterstaves"),
    ("/weapons/twohandweapons/twohandswords/", "Two Hand Swords"),
    ("/weapons/twohandweapons/twohandaxes/", "Two Hand Axes"),
    ("/weapons/twohandweapons/twohandmaces/", "Two Hand Maces"),
    ("/weapons/twohandweapons/staves/", "Staves"),
    ("/weapons/onehandweapons/onehandswords/", "One Hand Swords"),
    ("/weapons/onehandweapons/onehandaxes/", "One Hand Axes"),
    ("/weapons/onehandweapons/onehandmaces/", "One Hand Maces"),
    ("/weapons/onehandweapons/spears/", "Spears"),
    ("/weapons/onehandweapons/wands/", "Wands"),
    ("/weapons/onehandweapons/sceptres/", "Sceptres"),
    ("/weapons/onehandweapons/daggers/", "Daggers"),
    ("/weapons/onehandweapons/claws/", "Claws"),
    ("/weapons/onehandweapons/flails/", "Flails"),
    ("/weapons/twohandweapons/talismans/", "Talismans"),
    ("/bodyarmours/", "Body Armours"),
    ("/helmets/", "Helmets"),
    ("/gloves/", "Gloves"),
    ("/boots/", "Boots"),
    ("/shields/", "Shields"),
    ("/targes/", "Targes"),
    ("/bucklers/", "Bucklers"),
    ("/foci/", "Foci"),
    ("/twohandswords/", "Two Hand Swords"),
    ("/onehandswords/", "One Hand Swords"),
    ("/twohandaxes/", "Two Hand Axes"),
    ("/onehandaxes/", "One Hand Axes"),
    ("/twohandmaces/", "Two Hand Maces"),
    ("/onehandmaces/", "One Hand Maces"),
    ("/bows/", "Bows"),
    ("/crossbows/", "Crossbows"),
    ("/quarterstaves/", "Quarterstaves"),
    ("/warstaves/", "Quarterstaves"),
    ("/spears/", "Spears"),
    ("/wands/", "Wands"),
    ("/sceptres/", "Sceptres"),
    ("/staves/", "Staves"),
    ("/daggers/", "Daggers"),
    ("/claws/", "Claws"),
    ("/flails/", "Flails"),
    ("/talismans/", "Talismans"),
    ("/traps/", "Traps"),
    ("/jewels/", "Jewels"),
    ("/charms/", "Charms"),
    ("/relics/", "Relics"),
    ("/sanctum/", "Trial Coins"),
    ("/ultimatum/", "Inscribed Ultimatum"),
    ("/runes/", "Runes"),
    ("/soulcores/", "Soul Cores"),
    ("/tablets/", "Precursor Tablets"),
    ("/waystones/", "Waystones"),
    ("/maps/", "Waystones"),
    ("/currency/", "Stackable Currency"),
];

const CATALOG_CATEGORY_TO_ITEM_CLASS: &[(&str, &str)] = &[
    ("Amulet", "Amulets"),
    ("Belt", "Belts"),
    ("Body Armour", "Body Armours"),
    ("Boots", "Boots"),
    ("Bow", "Bows"),
    ("Breachstone", "Map Fragments"),
    ("Buckler", "Bucklers"),
    ("Charm", "Charms"),
    ("Claw", "Claws"),
    ("Crossbow", "Crossbows"),
    ("Currency", "Stackable Currency"),
    ("Dagger", "Daggers"),
    ("Flail", "Flails"),
    ("Focus", "Foci"),
    ("Gloves", "Gloves"),
    ("Helmet", "Helmets"),
    ("Jewel", "Jewels"),
    ("MapFragment", "Map Fragments"),
    ("Omen", "Omen"),
    ("One Hand Axe", "One Hand Axes"),
    ("One Hand Mace", "One Hand Maces"),
    ("One Hand Sword", "One Hand Swords"),
    ("PinnacleKey", "Map Fragments"),
    ("Quiver", "Quivers"),
    ("Relic", "Relics"),
    ("Ring", "Rings"),
    ("Sceptre", "Sceptres"),
    ("Shield", "Shields"),
    ("Spear", "Spears"),
    ("Staff", "Staves"),
    ("Talisman", "Talismans"),
    ("Targe", "Targes"),
    ("TowerAugment", "Precursor Tablets"),
    ("TrapTool", "Traps"),
    ("Two Hand Axe", "Two Hand Axes"),
    ("Two Hand Mace", "Two Hand Maces"),
    ("Two Hand Sword", "Two Hand Swords"),
    ("Wand", "Wands"),
    ("Warstaff", "Quarterstaves"),
];

const SKIP_BLOCK_PREFIXES: &[&str] = &[
    "Requirements:",
    "Requires:",
    "Note:",
    "Place into ",
    "Right click ",
    "Shift click ",
    "Ctrl click ",
    "Can only be socketed",
    "Sockets into ",
    "Hold ",
    "Can be used in a Map Device",
    "Take this item to the Well of Souls",
];

const CURRENCY_ITEM_CLASSES: &[&str] = &[
    "Stackable Currency",
    "Socketable",
    "Augment",
    "Runes",
    "Soul Cores",
    "Omen",
    "Omens",
    "Essence",
    "Essences",
    "Catalyst",
    "Catalysts",
    "Delirium Instillation",
    "Delirium Instillations",
    "Map Fragments",
    "Pinnacle Keys",
    "Expedition Currency",
    "Uncut Skill Gems",
    "Uncut Support Gems",
    "Uncut Spirit Gems",
    "Skill Gems",
    "Support Gems",
];

const MOD_KEYWORD_PREFIXES: &[&str] = &[
    "+",
    "-",
    "Grants ",
    "Allocates ",
    "Cannot ",
    "Can ",
    "Always ",
    "Never ",
    "Gain ",
    "Skills ",
    "Attacks ",
    "Spells ",
    "Your ",
    "Enemies ",
    "All ",
    "Has ",
    "Deal ",
    "Take ",
    "Adds ",
    "Trigger ",
    "Unaffected ",
    "Socketed ",
    "Modifiers ",
    "Projectiles ",
    "Minions ",
    "Hits ",
    "Critical ",
    "Recover ",
    "Regenerate ",
    "Leech ",
];

const PROPERTY_PREFIXES: &[&str] = &[
    "Quality:",
    "Item Level:",
    "Level:",
    "Stack Size:",
    "Sockets:",
    "Physical Damage:",
    "Elemental Damage:",
    "Fire Damage:",
    "Cold Damage:",
    "Lightning Damage:",
    "Chaos Damage:",
    "Critical Hit Chance:",
    "Critical Strike Chance:",
    "Attacks per Second:",
    "Weapon Range:",
    "Armour:",
    "Evasion Rating:",
    "Energy Shield:",
    "Chance to Block:",
    "Block chance:",
    "Spirit:",
    "Reload Time:",
    "Ward:",
    "Runic Ward:",
    "Charges:",
    "Limited to:",
    "Radius:",
    "Area Level:",
    "Bölge Seviyesi:",
    "Number of Trials:",
    "Trials:",
    "Sınav Sayısı:",
    "İmtihan Sayısı:",
    "Kat Sayısı:",
    "Requires Sacrifice:",
    "Sacrifice:",
    "Gereken Fedakârlık:",
    "Fedakârlık:",
    "Reward:",
    "Rewards:",
    "Ödül:",
    "Ödüller:",
    "Waystone Tier:",
    "Monster Level:",
    "Revives Available:",
    "Pack Size:",
    "Monster Pack Size:",
    "Waystone Drop Chance:",
    "Magic Monsters:",
    "Rare Monsters:",
    "Item Rarity:",
    "Item Quantity:",
    "Number of Uses:",
    "Uses Remaining:",
];

struct BaseItemCaches {
    class_map: HashMap<String, String>,
    canonical: HashMap<String, String>,
    sorted_bases: Vec<(String, String)>,
}

static BASE_ITEM_CACHE: Lazy<RwLock<Option<Arc<BaseItemCaches>>>> = Lazy::new(|| RwLock::new(None));

/// Clears the cached `item_names.json` base-type -> Item Class lookup table.
pub fn reset_base_item_class_cache() {
    let mut guard = BASE_ITEM_CACHE.write().unwrap_or_else(|e| e.into_inner());
    *guard = None;
}

fn load_base_item_caches() -> Arc<BaseItemCaches> {
    {
        let guard = BASE_ITEM_CACHE.read().unwrap_or_else(|e| e.into_inner());
        if let Some(cached) = guard.as_ref() {
            return Arc::clone(cached);
        }
    }

    let mut class_map = HashMap::new();
    let mut canonical = HashMap::new();
    if let Ok(text) = load_data_json_string("item_names.json", None) {
        if let Ok(data) = serde_json::from_str::<Value>(&text) {
            if let Some(bases) = data.get("bases").and_then(Value::as_object) {
                for (raw_base, raw_cat) in bases {
                    let bname = raw_base.trim();
                    let cat = raw_cat.as_str().map(str::trim).unwrap_or("");
                    if bname.is_empty() || cat.is_empty() {
                        continue;
                    }
                    let bl = bname.to_lowercase();
                    canonical.insert(bl.clone(), bname.to_string());
                    let cls_name = match cat {
                        "SoulCore" => {
                            if bl.contains("rune") {
                                "Runes"
                            } else {
                                "Soul Cores"
                            }
                        }
                        "Flask" => {
                            if bl.contains("mana") {
                                "Mana Flasks"
                            } else {
                                "Life Flasks"
                            }
                        }
                        "Map" => {
                            if bl.contains("waystone") {
                                "Waystones"
                            } else {
                                "Maps"
                            }
                        }
                        "UncutSkillGem" => {
                            if bl.contains("support") {
                                "Uncut Support Gems"
                            } else if bl.contains("spirit") {
                                "Uncut Spirit Gems"
                            } else {
                                "Uncut Skill Gems"
                            }
                        }
                        other => CATALOG_CATEGORY_TO_ITEM_CLASS
                            .iter()
                            .find(|(k, _)| *k == other)
                            .map(|(_, v)| *v)
                            .unwrap_or(""),
                    };
                    if !cls_name.is_empty() {
                        class_map.insert(bl, cls_name.to_string());
                    }
                }
            }
        }
    }

    let mut sorted_bases: Vec<(String, String)> = canonical
        .iter()
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect();
    sorted_bases.sort_by(|a, b| {
        Reverse(a.0.chars().count())
            .cmp(&Reverse(b.0.chars().count()))
            .then_with(|| a.0.cmp(&b.0))
    });

    let built = Arc::new(BaseItemCaches {
        class_map,
        canonical,
        sorted_bases,
    });
    let mut guard = BASE_ITEM_CACHE.write().unwrap_or_else(|e| e.into_inner());
    Arc::clone(guard.get_or_insert_with(|| built))
}

fn resolve_magic_base_type(raw_title: &str) -> String {
    let clean = raw_title.trim();
    if clean.is_empty() {
        return String::new();
    }
    let low = clean.to_lowercase();
    let caches = load_base_item_caches();
    if let Some(canon) = caches.canonical.get(&low) {
        return canon.clone();
    }
    for (base_low, base_canon) in &caches.sorted_bases {
        if base_low.chars().count() < 4 {
            continue;
        }
        if low.ends_with(&format!(" {base_low}")) {
            return base_canon.clone();
        }
    }
    clean.to_string()
}

/// Normalizes currency aliases (e.g. `"exa"` -> `"exalted"`, `"div"` -> `"divine"`).
pub fn normalize_currency_alias(raw: &str) -> String {
    let lowered = raw.trim().to_lowercase().replace('_', " ");
    let cleaned = collapse_ws(&lowered);
    if let Some((_, canon)) = CURRENCY_ALIASES.iter().find(|(k, _)| *k == cleaned) {
        return (*canon).to_string();
    }
    let hyphened = cleaned.replace(' ', "-");
    CURRENCY_ALIASES
        .iter()
        .find(|(k, _)| *k == hyphened)
        .map(|(_, v)| (*v).to_string())
        .unwrap_or(cleaned)
}

/// Strips Trade2 API `[Key|Visible Text]` markup tags.
pub fn clean_trade_markup(text: &str) -> String {
    TRADE_MARKUP_RE.replace_all(text, "$1").trim().to_string()
}

/// Parses `'Note: ~price 25 exalted'` / `'Note: ~b/o 10/4 exalted'` lines.
fn parse_price_note(line: &str) -> Option<(f64, String, String)> {
    let caps = PRICE_NOTE_RE.captures(line.trim())?;
    let note_kind = caps[1].to_lowercase();
    let note_type = if note_kind == "b/o" { "b/o" } else { "price" };
    let amt_str = caps[2].trim();
    let amount = if let Some((num_s, den_s)) = amt_str.split_once('/') {
        let num: f64 = num_s.parse().ok()?;
        let den: f64 = den_s.parse().ok()?;
        if !num.is_finite() || !den.is_finite() || den <= 0.0 {
            return None;
        }
        round_py(num / den, 4)
    } else {
        amt_str.parse().ok()?
    };
    if !amount.is_finite() || amount <= 0.0 {
        return None;
    }
    let cur = normalize_currency_alias(&caps[3]);
    if cur.is_empty() {
        return None;
    }
    Some((amount, cur, note_type.to_string()))
}

/// Extracts scalar numbers matching `(?:(?<!\d)-|\+)?\d+(?:\.\d+)?` without lookbehind.
pub(crate) fn extract_scalar_values(input: &str) -> Vec<f64> {
    let bytes = input.as_bytes();
    let len = bytes.len();
    let mut out = Vec::new();
    let mut i = 0;

    while i < len {
        let start = i;
        let b = bytes[i];
        if b == b'+' {
            if i + 1 < len && bytes[i + 1].is_ascii_digit() {
                i += 1;
            }
        } else if b == b'-' {
            let prev_is_digit = i > 0 && bytes[i - 1].is_ascii_digit();
            if !prev_is_digit && i + 1 < len && bytes[i + 1].is_ascii_digit() {
                i += 1;
            }
        }

        if i < len && bytes[i].is_ascii_digit() {
            while i < len && bytes[i].is_ascii_digit() {
                i += 1;
            }
            if i + 1 < len && bytes[i] == b'.' && bytes[i + 1].is_ascii_digit() {
                i += 1;
                while i < len && bytes[i].is_ascii_digit() {
                    i += 1;
                }
            }
            if let Ok(val) = input[start..i].parse::<f64>() {
                out.push(val);
            }
        } else {
            // Advance safely over single byte (sign/punctuation) or UTF-8 scalar.
            let step = input[start..]
                .chars()
                .next()
                .map(char::len_utf8)
                .unwrap_or(1);
            i = start + step;
        }
    }

    out
}

fn strip_roll_ranges(line: &str) -> (String, Option<f64>, Option<f64>) {
    let mut mins = Vec::new();
    let mut maxs = Vec::new();
    let cleaned = INLINE_ROLL_RE
        .replace_all(line, |caps: &Captures<'_>| {
            let val_str = &caps[1];
            let lo_str = &caps[2];
            let hi_str = caps.get(3).map(|m| m.as_str()).unwrap_or(lo_str);
            if let (Ok(lo), Ok(hi)) = (lo_str.parse::<f64>(), hi_str.parse::<f64>()) {
                mins.push(lo);
                maxs.push(hi);
            }
            val_str.to_string()
        })
        .into_owned();
    if mins.len() == 1 {
        (cleaned, Some(mins[0]), Some(maxs[0]))
    } else {
        (cleaned, None, None)
    }
}

fn detect_origin(line: &str, header_affix: Option<&str>) -> (String, ModOrigin) {
    if let Some(caps) = ORIGIN_TAG_RE.captures(line) {
        let m = caps.get(0).unwrap();
        let tag = caps[1].to_lowercase();
        let stripped = line[..m.start()].trim().to_string();
        let origin = match tag.as_str() {
            "implicit" => Some(ModOrigin::Implicit),
            "rune" | "augment" => Some(ModOrigin::Rune),
            "enchant" => Some(ModOrigin::Enchant),
            "fractured" => Some(ModOrigin::Fractured),
            "desecrated" => Some(ModOrigin::Desecrated),
            "crafted" => Some(ModOrigin::Crafted),
            _ => None,
        };
        if let Some(o) = origin {
            return (stripped, o);
        }
    }
    if let Some(ha) = header_affix {
        let origin = match ha.to_lowercase().as_str() {
            "implicit" => Some(ModOrigin::Implicit),
            "enchant" => Some(ModOrigin::Enchant),
            "fractured" => Some(ModOrigin::Fractured),
            "desecrated" => Some(ModOrigin::Desecrated),
            "crafted" => Some(ModOrigin::Crafted),
            _ => None,
        };
        if let Some(o) = origin {
            return (line.to_string(), o);
        }
    }
    (line.to_string(), ModOrigin::Explicit)
}

fn looks_like_mod(line: &str) -> bool {
    let s = line.trim();
    if s.is_empty() {
        return false;
    }
    if s.chars().any(|c| c.is_ascii_digit()) || s.contains('%') {
        return true;
    }
    MOD_KEYWORD_PREFIXES.iter().any(|p| s.starts_with(p))
}

fn should_skip_block(lines: &[&str]) -> bool {
    let Some(first_raw) = lines.first() else {
        return true;
    };
    let first = first_raw.trim();
    if SKIP_BLOCK_PREFIXES.iter().any(|p| first.starts_with(p)) {
        return true;
    }
    if matches!(
        first,
        "Corrupted" | "Unidentified" | "Mirrored" | "Sanctified"
    ) {
        return true;
    }
    let joined = lines.join(" ");
    joined.contains("Socket into")
        || joined.contains("Place into an empty")
        || joined.contains("Right click this item")
        || joined.contains("Ctrl+Alt+Click")
        || joined.contains("Can be used in a Map Device")
}

fn is_property_line(line: &str) -> bool {
    PROPERTY_PREFIXES.iter().any(|p| line.starts_with(p))
}

fn avg_range(line: &str) -> f64 {
    let Some(caps) = RANGE_PAIR_RE.captures(line) else {
        return 0.0;
    };
    let lo: f64 = caps[1].parse().unwrap_or(0.0);
    let hi: f64 = caps[2].parse().unwrap_or(0.0);
    (lo + hi) / 2.0
}

fn first_float(line: &str) -> f64 {
    PROP_NUM_RE
        .captures(line)
        .and_then(|c| c[1].parse::<f64>().ok())
        .unwrap_or(0.0)
}

fn compute_pseudo_totals(mods: &[ItemMod]) -> HashMap<String, f64> {
    let mut total_life = 0.0_f64;
    let mut fire_res = 0.0_f64;
    let mut cold_res = 0.0_f64;
    let mut light_res = 0.0_f64;
    let mut chaos_res = 0.0_f64;
    let mut all_ele_res = 0.0_f64;
    let mut str_val = 0.0_f64;
    let mut dex_val = 0.0_f64;
    let mut int_val = 0.0_f64;
    let mut all_attr = 0.0_f64;

    for m in mods {
        let txt = m.clean_text.trim();
        if let Some(caps) = PSEUDO_LIFE_RE.captures(txt) {
            total_life += caps[1].parse::<f64>().unwrap_or(0.0);
            continue;
        }
        if let Some(caps) = PSEUDO_RES_RE.captures(txt) {
            let val = caps[1].parse::<f64>().unwrap_or(0.0);
            match caps[2].to_lowercase().as_str() {
                "fire" => fire_res += val,
                "cold" => cold_res += val,
                "lightning" => light_res += val,
                "chaos" => chaos_res += val,
                _ => {}
            }
            continue;
        }
        if let Some(caps) = PSEUDO_DUAL_RES_RE.captures(txt) {
            let val = caps[1].parse::<f64>().unwrap_or(0.0);
            for grp in [2, 3] {
                match caps[grp].to_lowercase().as_str() {
                    "fire" => fire_res += val,
                    "cold" => cold_res += val,
                    "lightning" => light_res += val,
                    "chaos" => chaos_res += val,
                    _ => {}
                }
            }
            continue;
        }
        if let Some(caps) = PSEUDO_ALL_ELE_RE.captures(txt) {
            all_ele_res += caps[1].parse::<f64>().unwrap_or(0.0);
            continue;
        }
        if let Some(caps) = PSEUDO_ATTR_RE.captures(txt) {
            let val = caps[1].parse::<f64>().unwrap_or(0.0);
            match caps[2].to_lowercase().as_str() {
                "strength" => str_val += val,
                "dexterity" => dex_val += val,
                "intelligence" => int_val += val,
                _ => all_attr += val,
            }
            continue;
        }
        if let Some(caps) = PSEUDO_DUAL_ATTR_RE.captures(txt) {
            let val = caps[1].parse::<f64>().unwrap_or(0.0);
            for grp in [2, 3] {
                match caps[grp].to_lowercase().as_str() {
                    "strength" => str_val += val,
                    "dexterity" => dex_val += val,
                    "intelligence" => int_val += val,
                    _ => {}
                }
            }
        }
    }

    let ele_sum = fire_res + cold_res + light_res + (all_ele_res * 3.0);
    let all_res_sum = ele_sum + chaos_res;
    let attr_sum = str_val + dex_val + int_val + (all_attr * 3.0);

    let mut totals = HashMap::new();
    if total_life > 0.0 {
        totals.insert("total_life".to_string(), round_py(total_life, 1));
    }
    if ele_sum > 0.0 {
        totals.insert("total_ele_res".to_string(), round_py(ele_sum, 1));
    }
    if all_res_sum > 0.0 {
        totals.insert("total_all_res".to_string(), round_py(all_res_sum, 1));
    }
    if attr_sum > 0.0 {
        totals.insert("total_attributes".to_string(), round_py(attr_sum, 1));
    }
    totals
}

fn is_sacrifice_header(s: &str) -> bool {
    let low = s.to_lowercase();
    let tr = tr_lower(s);
    matches!(
        low.as_str(),
        "requires sacrifice:" | "sacrifice:" | "gereken fedakârlık:" | "fedakârlık:"
    ) || matches!(tr.as_str(), "gereken fedakârlık:" | "fedakârlık:")
}

fn is_reward_header(s: &str) -> bool {
    let low = s.to_lowercase();
    let tr = tr_lower(s);
    matches!(low.as_str(), "reward:" | "rewards:" | "ödül:" | "ödüller:")
        || matches!(tr.as_str(), "ödül:" | "ödüller:")
}

fn is_num_trials_header(line: &str) -> bool {
    line.starts_with("Number of Trials:")
        || line.starts_with("Trials:")
        || line.starts_with("Sınav Sayısı:")
        || line.starts_with("İmtihan Sayısı:")
        || line.starts_with("Kat Sayısı:")
}

fn is_area_level_header(line: &str) -> bool {
    line.starts_with("Area Level:") || line.starts_with("Bölge Seviyesi:")
}

fn is_sacrifice_line(line: &str) -> bool {
    line.starts_with("Requires Sacrifice:")
        || line.starts_with("Sacrifice:")
        || line.starts_with("Gereken Fedakârlık:")
        || line.starts_with("Fedakârlık:")
}

fn is_reward_line(line: &str) -> bool {
    line.starts_with("Reward:")
        || line.starts_with("Rewards:")
        || line.starts_with("Ödül:")
        || line.starts_with("Ödüller:")
}

/// Parses a PoE 2 clipboard item text (in any supported client language) into a [`ParsedItem`].
pub fn parse_item_text(raw_text: &str) -> Result<ParsedItem, ParseError> {
    let normalized = normalize_poe2_clipboard_text(raw_text)
        .replace("\r\n", "\n")
        .replace('\r', "\n")
        .trim()
        .to_string();
    if normalized.is_empty() {
        return Err(ParseError::EmptyText(t("parser.empty_text")));
    }

    let blocks: Vec<Vec<&str>> = normalized
        .split("--------")
        .map(|b| {
            b.split('\n')
                .map(str::trim)
                .filter(|ln| !ln.is_empty())
                .collect::<Vec<_>>()
        })
        .filter(|b| !b.is_empty())
        .collect();
    if blocks.is_empty() {
        return Err(ParseError::NoValidBlock(t("parser.no_valid_block")));
    }

    let mut item = ParsedItem {
        raw_text: normalized.clone(),
        ..ParsedItem::default()
    };

    // 1. Header block
    let mut header_lines: Vec<&str> = Vec::new();
    for &line in &blocks[0] {
        if let Some(rest) = line.strip_prefix("Item Class:") {
            item.item_class = rest.trim().to_string();
        } else if let Some(rest) = line.strip_prefix("Rarity:") {
            item.rarity = rest.trim().to_string();
        } else {
            header_lines.push(line);
        }
    }

    // Pre-scan flags, requirements, and price note across remaining blocks
    for block in &blocks[1..] {
        if block[0].starts_with("Requirements:") || block[0].starts_with("Requires:") {
            for &line in block {
                if let Some(caps) = REQ_LVL_RE.captures(line) {
                    item.req_level = caps[1].parse().ok();
                }
                if let Some(caps) = REQ_STR_RE.captures(line) {
                    item.req_str = caps
                        .get(1)
                        .or_else(|| caps.get(2))
                        .and_then(|m| m.as_str().parse().ok());
                }
                if let Some(caps) = REQ_DEX_RE.captures(line) {
                    item.req_dex = caps
                        .get(1)
                        .or_else(|| caps.get(2))
                        .and_then(|m| m.as_str().parse().ok());
                }
                if let Some(caps) = REQ_INT_RE.captures(line) {
                    item.req_int = caps
                        .get(1)
                        .or_else(|| caps.get(2))
                        .and_then(|m| m.as_str().parse().ok());
                }
            }
            continue;
        }

        for &line in block {
            let low = line.to_lowercase();
            match line {
                "Corrupted" => item.corrupted = true,
                "Unidentified" => item.unidentified = true,
                "Mirrored" => item.mirrored = true,
                "Sanctified" => item.sanctified = true,
                _ if low.contains("well of souls")
                    || low.contains("reveal the desecrated")
                    || matches!(
                        low.as_str(),
                        "desecrated modifier"
                            | "unrevealed desecrated modifier"
                            | "desecrated prefix"
                            | "desecrated suffix"
                    ) =>
                {
                    item.unrevealed_desecrated = true;
                }
                _ if line.starts_with("Note:") => {
                    if let Some((price, cur, ntype)) = parse_price_note(line) {
                        item.listed_price = Some(price);
                        item.listed_currency = cur;
                        item.listed_note_type = ntype;
                    }
                }
                _ => {}
            }
        }
    }

    if item.rarity == "Rare" || item.rarity == "Unique" {
        if header_lines.len() >= 2 && !item.unidentified {
            item.name = header_lines[0].to_string();
            item.base_type = header_lines[1].to_string();
        } else if let Some(&first) = header_lines.first() {
            item.base_type = first.to_string();
            item.name = if item.unidentified {
                String::new()
            } else {
                first.to_string()
            };
        }
        if item.item_class.contains("Waystone")
            || item.base_type.to_lowercase().contains("waystone")
        {
            if let Some(caps) = WAYSTONE_TIER_RE.captures(&item.base_type) {
                item.waystone_tier = caps[1].parse().ok();
            }
        }
    } else if item.rarity == "Magic" {
        if let Some(&raw_title) = header_lines.first() {
            item.name = if item.unidentified {
                String::new()
            } else {
                raw_title.to_string()
            };
            if item.item_class.contains("Waystone") || raw_title.to_lowercase().contains("waystone")
            {
                if let Some(caps) = WAYSTONE_TIER_RE.captures(raw_title) {
                    if let Ok(tier) = caps[1].parse::<i32>() {
                        item.waystone_tier = Some(tier);
                        item.base_type = format!("Waystone (Tier {tier})");
                    }
                } else {
                    let stripped = MAGIC_SUFFIX_RE.replace(raw_title, "").trim().to_string();
                    item.base_type = if stripped.is_empty() {
                        raw_title.to_string()
                    } else {
                        stripped
                    };
                }
            } else {
                let stripped = MAGIC_SUFFIX_RE.replace(raw_title, "").trim().to_string();
                let seed = if stripped.is_empty() {
                    raw_title
                } else {
                    stripped.as_str()
                };
                item.base_type = resolve_magic_base_type(seed);
            }
        }
    } else if let Some(&first) = header_lines.first() {
        item.base_type = first.to_string();
        if matches!(item.rarity.as_str(), "Currency" | "Gem")
            || CURRENCY_ITEM_CLASSES.contains(&item.item_class.as_str())
            || item.base_type.contains("Rune")
            || item.base_type.contains("Soul Core")
        {
            item.name = first.to_string();
        }
        if item.item_class.contains("Waystone")
            || item.base_type.to_lowercase().contains("waystone")
        {
            if let Some(caps) = WAYSTONE_TIER_RE.captures(&item.base_type) {
                item.waystone_tier = caps[1].parse().ok();
            }
        }
    }

    // 2. Properties & mod blocks
    let mut phys_avg = 0.0_f64;
    let mut fire_avg = 0.0_f64;
    let mut cold_avg = 0.0_f64;
    let mut light_avg = 0.0_f64;
    let mut ele_avg = 0.0_f64;
    let mut chaos_avg = 0.0_f64;
    let mut aps = 0.0_f64;
    let mut crit = 0.0_f64;

    let mut armour_val = 0.0_f64;
    let mut evasion_val = 0.0_f64;
    let mut es_val = 0.0_f64;
    let mut block_val = 0.0_f64;
    let mut spirit_val = 0.0_f64;
    let mut has_armour_stats = false;

    let mut mod_blocks_seen = 0usize;

    for block in &blocks[1..] {
        if should_skip_block(block) {
            continue;
        }

        let mut non_prop_lines: Vec<&str> = Vec::new();
        for &line in block {
            if line.starts_with("Note:") {
                continue;
            } else if line.starts_with("Quality:") {
                item.quality = round_py(first_float(line), 0) as i32;
            } else if line.starts_with("Item Level:") {
                item.item_level = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Level:")
                && (item.rarity == "Gem"
                    || item.item_class.contains("Gem")
                    || item.base_type.to_lowercase().contains("uncut"))
            {
                item.gem_level = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Stack Size:") {
                if let Some(caps) = STACK_SIZE_RE.captures(line) {
                    if let (Ok(s), Ok(m)) = (caps[1].parse(), caps[2].parse()) {
                        item.stack_size = s;
                        item.max_stack = m;
                    }
                }
            } else if line.starts_with("Sockets:") {
                let tokens = line.split_once(':').map(|x| x.1).unwrap_or("").trim();
                let word_count = SOCKET_S_RE.find_iter(tokens).count();
                item.rune_sockets = if word_count > 0 {
                    word_count as i32
                } else {
                    tokens.matches('S').count() as i32
                };
            } else if line.starts_with("Physical Damage:") {
                phys_avg = avg_range(line);
            } else if line.starts_with("Elemental Damage:") {
                let part_body = line.split_once(':').map(|x| x.1).unwrap_or("");
                for part in part_body.split(',') {
                    if let Some(caps) = ELE_PART_RE.captures(part) {
                        let lo: f64 = caps[1].parse().unwrap_or(0.0);
                        let hi: f64 = caps[2].parse().unwrap_or(0.0);
                        let avg = (lo + hi) / 2.0;
                        ele_avg += avg;
                        if let Some(tag_m) = caps.get(3) {
                            match tag_m.as_str().to_lowercase().as_str() {
                                "fire" => fire_avg += avg,
                                "cold" => cold_avg += avg,
                                "lightning" => light_avg += avg,
                                _ => {}
                            }
                        }
                    }
                }
            } else if line.starts_with("Fire Damage:") {
                let avg = avg_range(line);
                fire_avg += avg;
                ele_avg += avg;
            } else if line.starts_with("Cold Damage:") {
                let avg = avg_range(line);
                cold_avg += avg;
                ele_avg += avg;
            } else if line.starts_with("Lightning Damage:") {
                let avg = avg_range(line);
                light_avg += avg;
                ele_avg += avg;
            } else if line.starts_with("Chaos Damage:") {
                chaos_avg += avg_range(line);
            } else if line.starts_with("Critical Hit Chance:")
                || line.starts_with("Critical Strike Chance:")
            {
                crit = first_float(line);
            } else if line.starts_with("Attacks per Second:") {
                aps = first_float(line);
            } else if line.starts_with("Armour:") {
                armour_val = first_float(line);
                has_armour_stats = true;
            } else if line.starts_with("Evasion Rating:") {
                evasion_val = first_float(line);
                has_armour_stats = true;
            } else if line.starts_with("Energy Shield:") {
                es_val = first_float(line);
                has_armour_stats = true;
            } else if line.starts_with("Block chance:") || line.starts_with("Chance to Block:") {
                block_val = first_float(line);
                has_armour_stats = true;
            } else if line.starts_with("Spirit:") {
                spirit_val = first_float(line);
                has_armour_stats = true;
            } else if line.starts_with("Waystone Tier:") {
                item.waystone_tier = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Monster Level:") {
                item.monster_level = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Revives Available:") {
                item.waystone_revives = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Pack Size:") || line.starts_with("Monster Pack Size:") {
                item.waystone_pack_size = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Waystone Drop Chance:") {
                item.waystone_drop_chance = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Magic Monsters:") {
                item.waystone_magic_monsters = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Rare Monsters:") {
                item.waystone_rare_monsters = Some(round_py(first_float(line), 0) as i32);
            } else if line.starts_with("Item Rarity:") {
                item.waystone_rarity = Some(round_py(first_float(line), 0) as i32);
            } else if is_area_level_header(line) {
                let val = round_py(first_float(line), 0) as i32;
                if val > 0 {
                    item.area_level = Some(val);
                }
            } else if is_num_trials_header(line) {
                let val = round_py(first_float(line), 0) as i32;
                if val > 0 {
                    item.num_trials = Some(val);
                }
            } else if is_sacrifice_line(line) {
                if let Some((_, after)) = line.split_once(':') {
                    let after = after.trim();
                    if !after.is_empty() {
                        item.ultimatum_sacrifice = after.to_string();
                    }
                }
            } else if is_reward_line(line) {
                if let Some((_, after)) = line.split_once(':') {
                    let after = after.trim();
                    if !after.is_empty() {
                        item.ultimatum_reward = after.to_string();
                    }
                }
            } else if !is_property_line(line) {
                non_prop_lines.push(line);
            }
        }

        // Support multi-line Inscribed Ultimatum Sacrifice/Reward blocks
        if block.len() >= 2 {
            let mut b_idx = 0;
            while b_idx + 1 < block.len() {
                let cur = block[b_idx].trim();
                let nxt = block[b_idx + 1].trim();
                if is_sacrifice_header(cur) && !nxt.is_empty() && !is_property_line(nxt) {
                    if item.ultimatum_sacrifice.is_empty() {
                        item.ultimatum_sacrifice = nxt.to_string();
                    }
                    if let Some(pos) = non_prop_lines.iter().position(|&ln| ln == nxt) {
                        non_prop_lines.remove(pos);
                    }
                    b_idx += 2;
                    continue;
                }
                if is_reward_header(cur) && !nxt.is_empty() && !is_property_line(nxt) {
                    if item.ultimatum_reward.is_empty() {
                        item.ultimatum_reward = nxt.to_string();
                    }
                    if let Some(pos) = non_prop_lines.iter().position(|&ln| ln == nxt) {
                        non_prop_lines.remove(pos);
                    }
                    b_idx += 2;
                    continue;
                }
                b_idx += 1;
            }
        }

        if non_prop_lines.is_empty() {
            continue;
        }

        let has_header_or_tag = non_prop_lines
            .iter()
            .any(|ln| ADV_HEADER_RE.is_match(ln) || ORIGIN_TAG_RE.is_match(ln));

        if item.rarity == "Unique"
            && !has_header_or_tag
            && mod_blocks_seen > 0
            && !non_prop_lines.iter().any(|ln| looks_like_mod(ln))
        {
            continue;
        }

        if matches!(item.rarity.as_str(), "Currency" | "Normal")
            && CURRENCY_ITEM_CLASSES.contains(&item.item_class.as_str())
            && !has_header_or_tag
            && !non_prop_lines.iter().any(|ln| looks_like_mod(ln))
        {
            continue;
        }

        let mut active_affix: Option<String> = None;
        let mut active_origin_hint: Option<String> = None;
        let mut active_tier: Option<i32> = None;
        let mut active_mod_name: Option<String> = None;
        let mut block_added_mod = false;

        for line in non_prop_lines {
            if let Some(caps) = ADV_HEADER_RE.captures(line) {
                let tokens: Vec<String> = caps
                    .get(1)
                    .map(|m| {
                        m.as_str()
                            .split_whitespace()
                            .map(str::to_lowercase)
                            .collect()
                    })
                    .unwrap_or_default();
                active_affix = if tokens.iter().any(|t| t == "prefix") {
                    Some("prefix".to_string())
                } else if tokens.iter().any(|t| t == "suffix") {
                    Some("suffix".to_string())
                } else {
                    tokens.first().cloned()
                };
                active_origin_hint = None;
                for tok in &tokens {
                    if matches!(
                        tok.as_str(),
                        "fractured" | "desecrated" | "crafted" | "implicit" | "enchant" | "rune"
                    ) {
                        active_origin_hint = Some(tok.clone());
                        break;
                    }
                    if tok == "mastercrafted" {
                        active_origin_hint = Some("crafted".to_string());
                        break;
                    }
                }
                active_mod_name = caps
                    .get(2)
                    .map(|m| m.as_str().to_string())
                    .filter(|s| !s.is_empty());
                active_tier = caps.get(3).and_then(|m| m.as_str().parse().ok());
                continue;
            }

            let low_line = line.trim().to_lowercase();
            if low_line.contains("well of souls")
                || low_line.contains("reveal the desecrated")
                || low_line.contains("unrevealed desecrated")
                || matches!(
                    low_line.as_str(),
                    "desecrated modifier" | "desecrated prefix" | "desecrated suffix"
                )
            {
                item.unrevealed_desecrated = true;
                continue;
            }

            if item.rarity == "Unique"
                && active_affix.is_none()
                && !ORIGIN_TAG_RE.is_match(line)
                && !looks_like_mod(line)
            {
                continue;
            }

            let header_hint = active_origin_hint.as_deref().or(active_affix.as_deref());
            let (stripped_tag_line, origin) = detect_origin(line, header_hint);
            let (clean_text, roll_min, roll_max) = strip_roll_ranges(&stripped_tag_line);

            if !clean_text.chars().any(char::is_alphanumeric) {
                if origin == ModOrigin::Desecrated
                    || active_origin_hint.as_deref() == Some("desecrated")
                {
                    item.unrevealed_desecrated = true;
                }
                continue;
            }

            if !looks_like_mod(&clean_text) && origin == ModOrigin::Explicit {
                continue;
            }

            let values = extract_scalar_values(&clean_text);
            item.mods.push(ItemMod {
                raw_text: line.to_string(),
                clean_text,
                values,
                origin,
                affix_type: active_affix.clone(),
                tier: active_tier,
                mod_name: active_mod_name.clone(),
                roll_min,
                roll_max,
            });
            block_added_mod = true;
        }

        if block_added_mod {
            mod_blocks_seen += 1;
        }
    }

    // 3. Weapon DPS (multiplicative Q20 quality in PoE 2)
    if aps > 0.0 && (phys_avg > 0.0 || ele_avg > 0.0 || chaos_avg > 0.0) {
        let phys_dps = round_py(phys_avg * aps, 1);
        let ele_dps = round_py(ele_avg * aps, 1);
        let fire_dps = round_py(fire_avg * aps, 1);
        let cold_dps = round_py(cold_avg * aps, 1);
        let light_dps = round_py(light_avg * aps, 1);
        let chaos_dps = round_py(chaos_avg * aps, 1);
        let total_dps = round_py(phys_dps + ele_dps + chaos_dps, 1);

        let pdps_q20 = if item.quality < 20 {
            let q_scale = 1.20 / (1.0 + (item.quality as f64 / 100.0));
            round_py(phys_dps * q_scale, 1)
        } else {
            phys_dps
        };
        let total_dps_q20 = round_py(pdps_q20 + ele_dps + chaos_dps, 1);

        item.weapon = Some(WeaponStats {
            phys_dps,
            ele_dps,
            fire_dps,
            cold_dps,
            lightning_dps: light_dps,
            chaos_dps,
            total_dps,
            pdps_q20,
            total_dps_q20,
            aps: round_py(aps, 2),
            crit_chance: round_py(crit, 2),
        });
    }

    // 4. Armour / defence stats
    if has_armour_stats {
        item.armour = Some(ArmourStats {
            armour: round_py(armour_val, 1),
            evasion: round_py(evasion_val, 1),
            energy_shield: round_py(es_val, 1),
            block_chance: round_py(block_val, 1),
            spirit: round_py(spirit_val, 1),
        });
    }

    // 5. Pseudo totals
    item.pseudo_totals = compute_pseudo_totals(&item.mods);

    // 6. Djinn Barya / Inscribed Ultimatum / Relic class fallback
    if item.item_class.is_empty() || item.item_class == "MiscMapItem" {
        let bt_low = if !item.base_type.is_empty() {
            item.base_type.to_lowercase()
        } else {
            item.name.to_lowercase()
        };
        if bt_low.contains("inscribed ultimatum") {
            item.item_class = "Inscribed Ultimatum".to_string();
        } else if bt_low.contains("djinn barya") || bt_low.ends_with(" barya") || bt_low == "barya"
        {
            item.item_class = "Trial Coins".to_string();
        } else if bt_low.contains(" relic") || bt_low == "relic" {
            item.item_class = "Relics".to_string();
        }
    }

    Ok(item)
}

/// Minimal RFC 4648 URL-safe base64 decoder (zero external crate dependency).
fn decode_base64_urlsafe(token: &str) -> Option<Vec<u8>> {
    fn sextet(b: u8) -> Option<u8> {
        match b {
            b'A'..=b'Z' => Some(b - b'A'),
            b'a'..=b'z' => Some(b - b'a' + 26),
            b'0'..=b'9' => Some(b - b'0' + 52),
            b'-' | b'+' => Some(62),
            b'_' | b'/' => Some(63),
            _ => None,
        }
    }

    let trimmed = token.trim_end_matches('=');
    let mut out = Vec::with_capacity(trimmed.len() * 3 / 4);
    let mut buf = 0u32;
    let mut bits = 0u32;

    for b in trimmed.bytes() {
        let val = sextet(b)?;
        buf = (buf << 6) | u32::from(val);
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((buf >> bits) as u8);
            buf &= (1u32 << bits) - 1;
        }
    }
    Some(out)
}

fn decode_poecdn_icon_path(icon_url: &str) -> String {
    let Some(caps) = POECDN_GEN_IMG_RE.captures(icon_url) else {
        return String::new();
    };
    let token = &caps[1];
    if token.is_empty() {
        return String::new();
    }
    let Some(raw) = decode_base64_urlsafe(token) else {
        return String::new();
    };
    let Ok(payload) = serde_json::from_slice::<Value>(&raw) else {
        return String::new();
    };
    if let Some(arr) = payload.as_array() {
        for elem in arr {
            if let Some(fpath) = elem.get("f").and_then(Value::as_str) {
                let trimmed = fpath.trim();
                if !trimmed.is_empty() {
                    return format!("/{}", trimmed.trim_start_matches('/'));
                }
            }
        }
    }
    String::new()
}

fn infer_api_item_class(item_obj: &Value, base_type: &str, rarity: &str) -> String {
    // 1. Property header with empty values (e.g. `Bow`, `Two Hand Sword`, `Body Armour`)
    if let Some(props) = item_obj.get("properties").and_then(Value::as_array) {
        for prop in props {
            if !prop.is_object() {
                continue;
            }
            if py_truthy(prop.get("values")) {
                continue;
            }
            let raw_name = prop.get("name").and_then(Value::as_str).unwrap_or("");
            let pname = clean_trade_markup(raw_name)
                .to_lowercase()
                .trim_end_matches(':')
                .to_string();
            if let Some((_, cls)) = API_CLASS_MAP.iter().find(|(k, _)| *k == pname) {
                return (*cls).to_string();
            }
        }
    }

    // 2. Bundled `item_names.json` exact base lookup
    let bt = base_type.trim().to_lowercase();
    if !bt.is_empty() {
        let caches = load_base_item_caches();
        if let Some(cls) = caches.class_map.get(&bt) {
            return cls.clone();
        }
        for prefix in ["superior ", "exceptional "] {
            if let Some(rest) = bt.strip_prefix(prefix) {
                let stripped = rest.trim();
                if let Some(cls) = caches.class_map.get(stripped) {
                    return cls.clone();
                }
            }
        }
    }

    // 3. Icon URL segment (raw URL + base64 `/gen/image/<b64>/` virtual path)
    let icon_raw = json_str_or_empty(item_obj.get("icon"));
    if !icon_raw.is_empty() {
        let decoded = decode_poecdn_icon_path(&icon_raw);
        for icon_cand in [icon_raw.to_lowercase(), decoded.to_lowercase()] {
            if icon_cand.is_empty() {
                continue;
            }
            for &(seg, cls_name) in ICON_SEGMENT_CLASS_MAP {
                if icon_cand.contains(seg) {
                    return cls_name.to_string();
                }
            }
            if icon_cand.contains("/flasks/") {
                return if bt.contains("mana") {
                    "Mana Flasks"
                } else {
                    "Life Flasks"
                }
                .to_string();
            }
        }
    }

    // 4. Base name heuristics
    if bt.contains("soul core") {
        return "Soul Cores".to_string();
    }
    if bt.contains("rune") {
        return "Runes".to_string();
    }
    if bt.contains("waystone") {
        return "Waystones".to_string();
    }
    if bt.contains("inscribed ultimatum") {
        return "Inscribed Ultimatum".to_string();
    }
    if bt.contains("djinn barya") || bt.ends_with(" barya") || bt == "barya" {
        return "Trial Coins".to_string();
    }
    if bt.contains(" relic") || bt == "relic" {
        return "Relics".to_string();
    }
    if bt.contains("tablet") {
        return "Precursor Tablets".to_string();
    }
    if bt.contains("quiver") {
        return "Quivers".to_string();
    }
    if bt.ends_with(" ring") || bt == "ring" {
        return "Rings".to_string();
    }
    if bt.ends_with(" amulet") || bt == "amulet" {
        return "Amulets".to_string();
    }
    if bt.ends_with(" belt") || bt.ends_with(" sash") || bt == "belt" {
        return "Belts".to_string();
    }
    if bt.contains("charm") {
        return "Charms".to_string();
    }
    if bt.contains("life flask") {
        return "Life Flasks".to_string();
    }
    if bt.contains("mana flask") {
        return "Mana Flasks".to_string();
    }
    if bt.contains("jewel") || matches!(bt.as_str(), "emerald" | "ruby" | "sapphire" | "diamond") {
        return "Jewels".to_string();
    }
    if bt.contains("buckler") {
        return "Bucklers".to_string();
    }
    if bt.contains("targe") {
        return "Targes".to_string();
    }
    if bt.ends_with(" focus") || bt == "focus" {
        return "Foci".to_string();
    }
    if bt.ends_with(" shield") {
        return "Shields".to_string();
    }
    if bt.contains("longsword") || bt.contains("greatsword") {
        return "Two Hand Swords".to_string();
    }
    if bt.contains("greataxe") {
        return "Two Hand Axes".to_string();
    }
    if bt.contains("crossbow") {
        return "Crossbows".to_string();
    }
    if bt.ends_with(" bow") {
        return "Bows".to_string();
    }
    if bt.contains("quarterstaff") {
        return "Quarterstaves".to_string();
    }
    if bt.contains("spear") {
        return "Spears".to_string();
    }
    if bt.contains("wand") {
        return "Wands".to_string();
    }
    if bt.contains("sceptre") {
        return "Sceptres".to_string();
    }
    if bt.ends_with(" staff") || bt == "staff" {
        return "Staves".to_string();
    }
    if rarity == "Currency" {
        return "Stackable Currency".to_string();
    }
    if rarity == "Gem" {
        return "Skill Gems".to_string();
    }
    String::new()
}

fn py_truthy(val: Option<&Value>) -> bool {
    match val {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64().map(|f| f != 0.0).unwrap_or(false),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

fn json_str_or_empty(val: Option<&Value>) -> String {
    match val {
        None | Some(Value::Null) => String::new(),
        Some(Value::String(s)) => s.clone(),
        Some(other) => other.to_string(),
    }
}

fn json_as_f64(val: Option<&Value>) -> f64 {
    match val {
        Some(Value::Number(n)) => n.as_f64().unwrap_or(0.0),
        Some(Value::String(s)) => s.trim().parse::<f64>().unwrap_or(0.0),
        Some(Value::Bool(true)) => 1.0,
        _ => 0.0,
    }
}

fn json_safe_dim(val: Option<&Value>) -> i32 {
    let parsed = match val {
        Some(Value::Number(n)) => n.as_i64().or_else(|| n.as_f64().map(|f| f as i64)),
        Some(Value::String(s)) => s.trim().parse::<i64>().ok(),
        Some(Value::Bool(b)) => Some(i64::from(*b)),
        _ => None,
    };
    parsed.unwrap_or(1).clamp(1, 4) as i32
}

fn title_case(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut new_word = true;
    for ch in s.chars() {
        if ch.is_alphabetic() {
            if new_word {
                for uc in ch.to_uppercase() {
                    out.push(uc);
                }
                new_word = false;
            } else {
                for lc in ch.to_lowercase() {
                    out.push(lc);
                }
            }
        } else {
            out.push(ch);
            new_word = true;
        }
    }
    out
}

fn normalize_cdn_url(raw: Option<&Value>) -> String {
    let u = json_str_or_empty(raw).trim().to_string();
    if u.is_empty() {
        return String::new();
    }
    if u.starts_with("//") {
        return format!("https:{u}");
    }
    if u.starts_with('/') {
        return format!("https://web.poecdn.com{u}");
    }
    u
}

fn frame_type_rarity(frame_type: i64) -> &'static str {
    match frame_type {
        0 => "Normal",
        1 => "Magic",
        2 => "Rare",
        3 => "Unique",
        4 => "Gem",
        5 => "Currency",
        _ => "Rare",
    }
}

fn category_origin(cat: &str) -> Option<ModOrigin> {
    match cat {
        "enchant" => Some(ModOrigin::Enchant),
        "rune" => Some(ModOrigin::Rune),
        "implicit" => Some(ModOrigin::Implicit),
        "fractured" => Some(ModOrigin::Fractured),
        "explicit" => Some(ModOrigin::Explicit),
        "desecrated" => Some(ModOrigin::Desecrated),
        "crafted" => Some(ModOrigin::Crafted),
        _ => None,
    }
}

fn extract_tier_info(
    ext_mods_map: Option<&serde_json::Map<String, Value>>,
    ext_hashes_map: Option<&serde_json::Map<String, Value>>,
    bucket: &str,
    raw_idx: usize,
    entry_dict: Option<&serde_json::Map<String, Value>>,
    alt_bucket: Option<&str>,
    alt_idx: Option<usize>,
) -> (Option<i32>, Option<String>, Option<String>) {
    let mut meta: Option<&serde_json::Map<String, Value>> = None;
    let mut candidates: Vec<(&str, usize)> = Vec::new();
    if let (Some(ab), Some(ai)) = (alt_bucket, alt_idx) {
        if ab != bucket {
            candidates.push((ab, ai));
        }
    }
    candidates.push((bucket, raw_idx));

    for (b_name, b_idx) in candidates {
        let h_list = ext_hashes_map
            .and_then(|m| m.get(b_name))
            .and_then(Value::as_array);
        let m_list = ext_mods_map
            .and_then(|m| m.get(b_name))
            .and_then(Value::as_array);
        if let (Some(hl), Some(ml)) = (h_list, m_list) {
            if let Some(pair) = hl.get(b_idx).and_then(Value::as_array) {
                if let Some(idx_arr) = pair.get(1).and_then(Value::as_array) {
                    if let Some(m_idx) = idx_arr.first().and_then(Value::as_i64) {
                        if m_idx >= 0 {
                            if let Some(obj) = ml.get(m_idx as usize).and_then(Value::as_object) {
                                meta = Some(obj);
                                break;
                            }
                        }
                    }
                }
            }
        }
        if meta.is_none() && h_list.map(|l| l.is_empty()).unwrap_or(true) {
            if let Some(obj) = m_list
                .and_then(|ml| ml.get(b_idx))
                .and_then(Value::as_object)
            {
                meta = Some(obj);
                break;
            }
        }
    }

    let src = if let Some(m) = meta {
        Some(m)
    } else if let Some(ed) = entry_dict {
        ed.get("mods")
            .and_then(Value::as_array)
            .and_then(|a| a.first())
            .and_then(Value::as_object)
            .or(Some(ed))
    } else {
        None
    };

    let Some(src) = src else {
        return (None, None, None);
    };

    let raw_tier = json_str_or_empty(src.get("tier")).trim().to_uppercase();
    let mut affix_type = None;
    let mut tier_num = None;
    if !raw_tier.is_empty() {
        if raw_tier.starts_with('P') {
            affix_type = Some("prefix".to_string());
        } else if raw_tier.starts_with('S') {
            affix_type = Some("suffix".to_string());
        }
        let digits: String = raw_tier.chars().filter(char::is_ascii_digit).collect();
        if !digits.is_empty() {
            tier_num = digits.parse().ok();
        }
    }
    if affix_type.is_none() {
        if let Some(aff) = src.get("affix").and_then(Value::as_str) {
            let low = aff.trim().to_lowercase();
            if matches!(low.as_str(), "prefix" | "suffix") {
                affix_type = Some(low);
            }
        }
    }
    let mod_name = {
        let s = json_str_or_empty(src.get("name")).trim().to_string();
        if s.is_empty() {
            None
        } else {
            Some(s)
        }
    };
    (tier_num, affix_type, mod_name)
}

fn format_template_args(tmpl: &str, args: &[String]) -> String {
    TEMPLATE_ARG_RE
        .replace_all(tmpl, |caps: &Captures<'_>| {
            caps[1]
                .parse::<usize>()
                .ok()
                .and_then(|idx| args.get(idx))
                .map(String::as_str)
                .unwrap_or("")
                .to_string()
        })
        .into_owned()
}

fn is_all_ascii_digits(s: &str) -> bool {
    !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit())
}

/// Converts an official GGG `/api/trade2/fetch` `item` (+ optional `listing`) JSON object
/// into a [`ParsedItem`].
pub fn parse_trade_api_item(item_obj: &Value, listing_obj: Option<&Value>) -> ParsedItem {
    let rarity = match item_obj.get("rarity").and_then(Value::as_str) {
        Some(s) if !s.trim().is_empty() => title_case(s.trim()),
        _ => {
            let ft = item_obj
                .get("frameType")
                .and_then(Value::as_i64)
                .unwrap_or(0);
            frame_type_rarity(ft).to_string()
        }
    };

    let mut name = clean_trade_markup(&json_str_or_empty(item_obj.get("name")));
    let base_raw = if py_truthy(item_obj.get("baseType")) {
        item_obj.get("baseType")
    } else {
        item_obj.get("typeLine")
    };
    let base_type = clean_trade_markup(&json_str_or_empty(base_raw));
    if name.is_empty() && matches!(rarity.as_str(), "Currency" | "Gem") {
        name = base_type.clone();
    }

    let item_class = infer_api_item_class(item_obj, &base_type, &rarity);

    let socket_icons: Vec<String> = item_obj
        .get("socketedItems")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|s| {
                    if s.is_object() && py_truthy(s.get("icon")) {
                        Some(normalize_cdn_url(s.get("icon")))
                    } else {
                        None
                    }
                })
                .collect()
        })
        .unwrap_or_default();

    let note_str = if py_truthy(item_obj.get("note")) {
        json_str_or_empty(item_obj.get("note"))
    } else {
        listing_obj
            .and_then(|l| l.get("note"))
            .map(|v| json_str_or_empty(Some(v)))
            .unwrap_or_default()
    }
    .trim()
    .to_string();

    let item_level = item_obj
        .get("ilvl")
        .filter(|v| !v.is_null())
        .and_then(Value::as_i64)
        .map(|v| v as i32);

    let stack_size = item_obj
        .get("stackSize")
        .and_then(Value::as_i64)
        .filter(|&v| v != 0)
        .unwrap_or(1) as i32;
    let max_stack = item_obj
        .get("maxStackSize")
        .and_then(Value::as_i64)
        .filter(|&v| v != 0)
        .unwrap_or(1) as i32;

    let rune_sockets = item_obj
        .get("sockets")
        .and_then(Value::as_array)
        .map(|a| a.len() as i32)
        .unwrap_or(0);

    let mut item = ParsedItem {
        raw_text: String::new(),
        item_class,
        rarity: rarity.clone(),
        name,
        base_type,
        item_level,
        corrupted: py_truthy(item_obj.get("corrupted")),
        unidentified: item_obj.get("identified").and_then(Value::as_bool) == Some(false),
        mirrored: py_truthy(item_obj.get("duplicated")),
        sanctified: py_truthy(item_obj.get("sanctified")),
        unrevealed_desecrated: py_truthy(item_obj.get("desecrated"))
            && !py_truthy(item_obj.get("desecratedMods")),
        stack_size,
        max_stack,
        rune_sockets,
        icon_url: normalize_cdn_url(item_obj.get("icon")),
        socket_icons,
        note: note_str,
        grid_w: json_safe_dim(item_obj.get("w")),
        grid_h: json_safe_dim(item_obj.get("h")),
        ..ParsedItem::default()
    };

    if let Some(p_obj) = listing_obj
        .and_then(|l| l.get("price"))
        .and_then(Value::as_object)
    {
        let amt = json_as_f64(p_obj.get("amount"));
        if amt > 0.0 && amt.is_finite() {
            item.listed_price = Some(amt);
            let cur_raw = if py_truthy(p_obj.get("currency")) {
                json_str_or_empty(p_obj.get("currency"))
            } else {
                "exalted".to_string()
            };
            item.listed_currency = normalize_currency_alias(&cur_raw);
            item.listed_note_type = if p_obj.get("type").and_then(Value::as_str) == Some("~price") {
                "price".to_string()
            } else {
                "b/o".to_string()
            };
        }
    }

    // Requirements
    if let Some(reqs) = item_obj.get("requirements").and_then(Value::as_array) {
        for req in reqs {
            if !req.is_object() {
                continue;
            }
            let rname = clean_trade_markup(&json_str_or_empty(req.get("name")))
                .trim_end_matches(':')
                .trim()
                .to_lowercase();
            let Some(rvals) = req.get("values").and_then(Value::as_array) else {
                continue;
            };
            let Some(first_pair) = rvals.first().and_then(Value::as_array) else {
                continue;
            };
            let Some(first_val) = first_pair.first().filter(|v| !v.is_null()) else {
                continue;
            };
            let val_num = round_py(
                first_float(&clean_trade_markup(&json_str_or_empty(Some(first_val)))),
                0,
            ) as i32;
            match rname.as_str() {
                "level" | "lvl" => item.req_level = Some(val_num),
                "str" | "strength" => item.req_str = Some(val_num),
                "dex" | "dexterity" => item.req_dex = Some(val_num),
                "int" | "intelligence" => item.req_int = Some(val_num),
                _ => {}
            }
        }
    }

    // Properties
    let mut phys_avg = 0.0_f64;
    let mut fire_avg = 0.0_f64;
    let mut cold_avg = 0.0_f64;
    let mut light_avg = 0.0_f64;
    let mut ele_avg = 0.0_f64;
    let mut chaos_avg = 0.0_f64;
    let mut aps = 0.0_f64;
    let mut crit = 0.0_f64;

    let mut armour_val = 0.0_f64;
    let mut evasion_val = 0.0_f64;
    let mut es_val = 0.0_f64;
    let mut block_val = 0.0_f64;
    let mut spirit_val = 0.0_f64;
    let mut has_armour_stats = false;
    let mut prop_lines: Vec<String> = Vec::new();

    if let Some(props) = item_obj.get("properties").and_then(Value::as_array) {
        for prop in props {
            if !prop.is_object() {
                continue;
            }
            let pname = clean_trade_markup(&json_str_or_empty(prop.get("name")))
                .trim_end_matches(':')
                .trim()
                .to_string();
            let raw_vals = prop.get("values").and_then(Value::as_array);
            let mut val_pairs: Vec<(String, i32)> = Vec::new();
            let mut val_strs: Vec<String> = Vec::new();
            if let Some(rv) = raw_vals {
                for v in rv {
                    if let Some(pair) = v.as_array() {
                        if let Some(v0) = pair.first().filter(|x| !x.is_null()) {
                            let v_str = clean_trade_markup(&json_str_or_empty(Some(v0)));
                            let v_type = pair
                                .get(1)
                                .and_then(|x| x.as_i64().or_else(|| x.as_f64().map(|f| f as i64)))
                                .unwrap_or(0) as i32;
                            val_pairs.push((v_str.clone(), v_type));
                            val_strs.push(v_str);
                        }
                    }
                }
            }
            if !pname.is_empty() {
                let dp: DisplayProperty = (pname.clone(), val_pairs);
                item.display_properties.push(dp);
            }
            if pname.is_empty() || val_strs.is_empty() {
                continue;
            }

            let has_tmpl = TEMPLATE_ARG_RE.is_match(&pname);
            let formatted = if has_tmpl {
                format_template_args(&pname, &val_strs)
            } else {
                format!("{pname}: {}", val_strs.join(", "))
            };
            prop_lines.push(formatted.clone());

            let nl = pname.to_lowercase();
            let tr_nl = tr_lower(&pname);
            let ptype = prop.get("type").and_then(Value::as_i64);
            let first_val = &val_strs[0];

            if nl == "quality" || ptype == Some(6) {
                item.quality = round_py(first_float(first_val), 0) as i32;
            } else if (nl == "level" || ptype == Some(5))
                && (rarity == "Gem" || item.item_class.contains("Gem"))
            {
                item.gem_level = Some(round_py(first_float(first_val), 0) as i32);
            } else if nl == "physical damage" || ptype == Some(9) {
                phys_avg = avg_range(first_val);
            } else if nl == "fire damage" {
                let avg = avg_range(first_val);
                fire_avg += avg;
                ele_avg += avg;
            } else if nl == "cold damage" {
                let avg = avg_range(first_val);
                cold_avg += avg;
                ele_avg += avg;
            } else if nl == "lightning damage" {
                let avg = avg_range(first_val);
                light_avg += avg;
                ele_avg += avg;
            } else if nl == "elemental damage" || ptype == Some(10) {
                if let Some(rv) = raw_vals {
                    for v_entry in rv {
                        let Some(pair) = v_entry.as_array() else {
                            continue;
                        };
                        let Some(v0) = pair.first() else {
                            continue;
                        };
                        let s = clean_trade_markup(&json_str_or_empty(Some(v0)));
                        let avg = avg_range(&s);
                        if avg <= 0.0 {
                            continue;
                        }
                        ele_avg += avg;
                        let vtype = pair
                            .get(1)
                            .and_then(|x| x.as_i64().or_else(|| x.as_f64().map(|f| f as i64)))
                            .unwrap_or(0);
                        match vtype {
                            4 => fire_avg += avg,
                            5 => cold_avg += avg,
                            6 => light_avg += avg,
                            _ => {}
                        }
                    }
                }
            } else if nl == "chaos damage" || ptype == Some(11) {
                chaos_avg += avg_range(first_val);
            } else if matches!(
                nl.as_str(),
                "critical hit chance" | "critical strike chance"
            ) || ptype == Some(12)
            {
                crit = first_float(first_val);
            } else if nl == "attacks per second" || ptype == Some(13) {
                aps = first_float(first_val);
            } else if nl == "armour" || ptype == Some(16) {
                armour_val = first_float(first_val);
                has_armour_stats = true;
            } else if matches!(nl.as_str(), "evasion rating" | "evasion") || ptype == Some(17) {
                evasion_val = first_float(first_val);
                has_armour_stats = true;
            } else if nl == "energy shield" || ptype == Some(18) {
                es_val = first_float(first_val);
                has_armour_stats = true;
            } else if matches!(nl.as_str(), "chance to block" | "block chance") || ptype == Some(15)
            {
                block_val = first_float(first_val);
                has_armour_stats = true;
            } else if nl == "spirit" || ptype == Some(25) {
                spirit_val = first_float(first_val);
                has_armour_stats = true;
            } else if nl == "waystone tier" || ptype == Some(1) {
                item.waystone_tier = Some(round_py(first_float(first_val), 0) as i32);
            } else if nl == "monster level" || ptype == Some(30) {
                item.monster_level = Some(round_py(first_float(first_val), 0) as i32);
            } else if nl == "revives available" {
                item.waystone_revives = Some(round_py(first_float(first_val), 0) as i32);
            } else if matches!(nl.as_str(), "pack size" | "monster pack size") || ptype == Some(4) {
                item.waystone_pack_size = Some(round_py(first_float(first_val), 0) as i32);
            } else if nl == "waystone drop chance" {
                item.waystone_drop_chance = Some(round_py(first_float(first_val), 0) as i32);
            } else if nl == "magic monsters" {
                item.waystone_magic_monsters = Some(round_py(first_float(first_val), 0) as i32);
            } else if nl == "rare monsters" {
                item.waystone_rare_monsters = Some(round_py(first_float(first_val), 0) as i32);
            } else if nl == "item rarity" || ptype == Some(3) {
                item.waystone_rarity = Some(round_py(first_float(first_val), 0) as i32);
            } else if matches!(nl.as_str(), "area level" | "bölge seviyesi")
                || tr_nl == "bölge seviyesi"
            {
                let val = round_py(first_float(first_val), 0) as i32;
                if val > 0 {
                    item.area_level = Some(val);
                }
            } else if matches!(
                nl.as_str(),
                "number of trials"
                    | "trials"
                    | "sınav sayısı"
                    | "i\u{0307}mtihan sayısı"
                    | "imtihan sayısı"
                    | "kat sayısı"
            ) || matches!(
                tr_nl.as_str(),
                "sınav sayısı" | "imtihan sayısı" | "kat sayısı"
            ) {
                let val = round_py(first_float(first_val), 0) as i32;
                if val > 0 {
                    item.num_trials = Some(val);
                }
            } else if matches!(
                nl.as_str(),
                "requires sacrifice" | "sacrifice" | "gereken fedakârlık" | "fedakârlık"
            ) || matches!(tr_nl.as_str(), "gereken fedakârlık" | "fedakârlık")
            {
                let sac = val_strs.join(", ").trim().to_string();
                if !sac.is_empty() {
                    item.ultimatum_sacrifice = sac;
                }
            } else if matches!(nl.as_str(), "reward" | "rewards" | "ödül" | "ödüller")
                || matches!(tr_nl.as_str(), "ödül" | "ödüller")
            {
                let rew = val_strs.join(", ").trim().to_string();
                if !rew.is_empty() {
                    item.ultimatum_reward = rew;
                }
            } else if has_tmpl {
                let fmt_low = formatted.to_lowercase();
                if fmt_low.starts_with("requires sacrifice:") || fmt_low.starts_with("sacrifice:") {
                    if let Some((_, after)) = formatted.split_once(':') {
                        item.ultimatum_sacrifice = after.trim().to_string();
                    }
                } else if fmt_low.starts_with("reward:") || fmt_low.starts_with("rewards:") {
                    if let Some((_, after)) = formatted.split_once(':') {
                        item.ultimatum_reward = after.trim().to_string();
                    }
                } else if fmt_low.starts_with("number of trials:") {
                    let val = round_py(first_float(&formatted), 0) as i32;
                    if val > 0 {
                        item.num_trials = Some(val);
                    }
                } else if fmt_low.starts_with("area level:") {
                    let val = round_py(first_float(&formatted), 0) as i32;
                    if val > 0 {
                        item.area_level = Some(val);
                    }
                }
            }
        }
    }

    if item.waystone_tier.is_none()
        && (item.item_class.contains("Waystone")
            || item.base_type.to_lowercase().contains("waystone"))
    {
        if let Some(caps) = WAYSTONE_TIER_RE.captures(&item.base_type) {
            item.waystone_tier = caps[1].parse().ok();
        }
    }

    let extended = item_obj.get("extended").and_then(Value::as_object);

    // Weapon DPS
    let mut used_extended_dps = false;
    let (phys_dps, ele_dps, fire_dps, cold_dps, light_dps, chaos_dps, total_dps) =
        if aps > 0.0 && (phys_avg > 0.0 || ele_avg > 0.0 || chaos_avg > 0.0) {
            let p = round_py(phys_avg * aps, 1);
            let e = round_py(ele_avg * aps, 1);
            let f = round_py(fire_avg * aps, 1);
            let c = round_py(cold_avg * aps, 1);
            let l = round_py(light_avg * aps, 1);
            let ch = round_py(chaos_avg * aps, 1);
            let tot = round_py(p + e + ch, 1);
            (p, e, f, c, l, ch, tot)
        } else if let Some(ext) = extended {
            let ext_dps = json_as_f64(ext.get("dps"));
            if ext_dps > 0.0 {
                used_extended_dps = true;
                let p = round_py(json_as_f64(ext.get("pdps")), 1);
                let e = round_py(json_as_f64(ext.get("edps")), 1);
                let tot = round_py(if ext_dps > 0.0 { ext_dps } else { p + e }, 1);
                (p, e, 0.0, 0.0, 0.0, 0.0, tot)
            } else {
                (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
            }
        } else {
            (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        };

    if total_dps > 0.0 {
        let (pdps_q20, total_dps_q20) = if !used_extended_dps && item.quality < 20 && phys_dps > 0.0
        {
            let q_scale = 1.20 / (1.0 + (item.quality as f64 / 100.0));
            let pq = round_py(phys_dps * q_scale, 1);
            (pq, round_py(pq + ele_dps + chaos_dps, 1))
        } else {
            let tq = if used_extended_dps {
                total_dps
            } else {
                round_py(phys_dps + ele_dps + chaos_dps, 1)
            };
            (phys_dps, tq)
        };
        item.weapon = Some(WeaponStats {
            phys_dps,
            ele_dps,
            fire_dps,
            cold_dps,
            lightning_dps: light_dps,
            chaos_dps,
            total_dps,
            pdps_q20,
            total_dps_q20,
            aps: round_py(aps, 2),
            crit_chance: round_py(crit, 2),
        });
    }

    // Armour / defence stats (extended fallback)
    if let Some(ext) = extended {
        let ext_ar = json_as_f64(ext.get("ar"));
        if armour_val <= 0.0 && ext_ar > 0.0 {
            armour_val = ext_ar;
            has_armour_stats = true;
        }
        let ext_ev = json_as_f64(ext.get("ev"));
        if evasion_val <= 0.0 && ext_ev > 0.0 {
            evasion_val = ext_ev;
            has_armour_stats = true;
        }
        let ext_es = json_as_f64(ext.get("es"));
        if es_val <= 0.0 && ext_es > 0.0 {
            es_val = ext_es;
            has_armour_stats = true;
        }
    }

    if has_armour_stats {
        item.armour = Some(ArmourStats {
            armour: round_py(armour_val, 1),
            evasion: round_py(evasion_val, 1),
            energy_shield: round_py(es_val, 1),
            block_chance: round_py(block_val, 1),
            spirit: round_py(spirit_val, 1),
        });
    }

    let ext_mods_map = extended
        .and_then(|e| e.get("mods"))
        .and_then(Value::as_object);
    let ext_hashes_map = extended
        .and_then(|e| e.get("hashes"))
        .and_then(Value::as_object);

    let mod_fields: &[(&str, &str, ModOrigin)] = &[
        ("enchantMods", "enchant", ModOrigin::Enchant),
        ("runeMods", "rune", ModOrigin::Rune),
        ("implicitMods", "implicit", ModOrigin::Implicit),
        ("fracturedMods", "fractured", ModOrigin::Fractured),
        ("explicitMods", "explicit", ModOrigin::Explicit),
        ("desecratedMods", "desecrated", ModOrigin::Desecrated),
        ("craftedMods", "crafted", ModOrigin::Crafted),
    ];

    let mut raw_mod_lines: Vec<String> = Vec::new();
    let mut alt_counters: HashMap<String, usize> = HashMap::new();

    for &(field_name, bucket_key, origin) in mod_fields {
        let Some(entries) = item_obj.get(field_name).and_then(Value::as_array) else {
            continue;
        };
        for (raw_idx, entry) in entries.iter().enumerate() {
            let mut entry_dict: Option<&serde_json::Map<String, Value>> = None;
            let mut cat_bucket: Option<String> = None;
            let mut alt_idx: Option<usize> = None;

            let txt = if let Some(s) = entry.as_str() {
                clean_trade_markup(s)
            } else if let Some(obj) = entry.as_object() {
                entry_dict = Some(obj);
                let raw_desc = if py_truthy(obj.get("description")) {
                    json_str_or_empty(obj.get("description"))
                } else {
                    json_str_or_empty(obj.get("text"))
                };
                let raw_cat = json_str_or_empty(obj.get("category")).trim().to_lowercase();
                if category_origin(&raw_cat).is_some() {
                    let count = alt_counters.entry(raw_cat.clone()).or_insert(0);
                    alt_idx = Some(*count);
                    *count += 1;
                    cat_bucket = Some(raw_cat);
                }
                clean_trade_markup(&raw_desc)
            } else {
                continue;
            };

            if txt.is_empty() {
                continue;
            }
            let txt_low = txt.to_lowercase();
            if txt_low.contains("unrevealed")
                || txt_low.contains("well of souls")
                || txt_low.contains("reveal the desecrated")
            {
                item.unrevealed_desecrated = true;
                continue;
            }

            let (stripped, detected_origin) = detect_origin(&txt, None);
            let final_origin = if let Some(ref cb) = cat_bucket {
                category_origin(cb).unwrap_or(origin)
            } else if detected_origin != ModOrigin::Explicit {
                detected_origin
            } else {
                origin
            };

            let (clean_text, r_min, r_max) = strip_roll_ranges(&stripped);
            if !clean_text.chars().any(char::is_alphanumeric) {
                if final_origin == ModOrigin::Desecrated {
                    item.unrevealed_desecrated = true;
                }
                continue;
            }

            let values = extract_scalar_values(&clean_text);
            let (tier_num, affix_type, mod_name) = extract_tier_info(
                ext_mods_map,
                ext_hashes_map,
                bucket_key,
                raw_idx,
                entry_dict,
                cat_bucket.as_deref(),
                alt_idx,
            );
            raw_mod_lines.push(clean_text.clone());
            item.mods.push(ItemMod {
                raw_text: txt,
                clean_text,
                values,
                origin: final_origin,
                affix_type,
                tier: tier_num,
                mod_name,
                roll_min: r_min,
                roll_max: r_max,
            });
        }
    }

    let mut existing_clean: HashSet<String> = item
        .mods
        .iter()
        .map(|m| m.clean_text.to_lowercase())
        .collect();

    if let Some(granted) = item_obj.get("grantedSkills").and_then(Value::as_array) {
        for g_entry in granted {
            let g_txt = if let Some(obj) = g_entry.as_object() {
                let gname = clean_trade_markup(&json_str_or_empty(obj.get("name")));
                let gname_base = gname.trim_end_matches(':').trim().to_lowercase();
                let gvals: Vec<String> = obj
                    .get("values")
                    .and_then(Value::as_array)
                    .map(|arr| {
                        arr.iter()
                            .filter_map(|v| {
                                let pair = v.as_array()?;
                                let v0 = pair.first().filter(|x| !x.is_null())?;
                                let s = clean_trade_markup(&json_str_or_empty(Some(v0)));
                                (!s.is_empty()).then_some(s)
                            })
                            .collect()
                    })
                    .unwrap_or_default();
                if TEMPLATE_ARG_RE.is_match(&gname) {
                    let formatted = format_template_args(&gname, &gvals).trim().to_string();
                    if formatted.is_empty() {
                        continue;
                    }
                    if formatted.to_lowercase().starts_with("grants skill") {
                        formatted
                    } else {
                        format!("Grants Skill: {formatted}")
                    }
                } else if gname_base == "grants skill" {
                    if gvals.is_empty() {
                        continue;
                    }
                    if gvals.len() == 1 {
                        let v0 = gvals[0].trim();
                        if v0.to_lowercase().starts_with("grants skill:") {
                            v0.to_string()
                        } else {
                            format!("Grants Skill: {v0}")
                        }
                    } else if is_all_ascii_digits(&gvals[0]) {
                        format!("Grants Skill: Level {} {}", gvals[0], gvals[1])
                    } else if is_all_ascii_digits(&gvals[1]) {
                        format!("Grants Skill: Level {} {}", gvals[1], gvals[0])
                    } else {
                        format!("Grants Skill: {}", gvals.join(" "))
                    }
                } else if gname.to_lowercase().starts_with("grants skill:") {
                    let remainder = gname["grants skill:".len()..].trim();
                    if !remainder.is_empty() {
                        format!("Grants Skill: {remainder}")
                    } else if !gvals.is_empty() {
                        format!("Grants Skill: {}", gvals.join(" "))
                    } else {
                        continue;
                    }
                } else if !gvals.is_empty() && is_all_ascii_digits(&gvals[0]) {
                    if gname.is_empty() {
                        continue;
                    }
                    format!("Grants Skill: Level {} {gname}", gvals[0])
                } else if !gname.is_empty() {
                    format!("Grants Skill: {gname}")
                } else {
                    continue;
                }
            } else if let Some(s) = g_entry.as_str() {
                let cleaned = clean_trade_markup(s);
                if !cleaned.is_empty() && !cleaned.to_lowercase().starts_with("grants skill") {
                    format!("Grants Skill: {cleaned}")
                } else {
                    cleaned
                }
            } else {
                continue;
            };

            if g_txt.is_empty() || existing_clean.contains(&g_txt.to_lowercase()) {
                continue;
            }
            let values = extract_scalar_values(&g_txt);
            existing_clean.insert(g_txt.to_lowercase());
            raw_mod_lines.push(g_txt.clone());
            item.mods.push(ItemMod {
                raw_text: g_txt.clone(),
                clean_text: g_txt,
                values,
                origin: ModOrigin::Implicit,
                ..ItemMod::default()
            });
        }
    }

    item.pseudo_totals = compute_pseudo_totals(&item.mods);

    // Synthesize clipboard-compatible raw_text
    let mut synth: Vec<String> = vec![
        format!(
            "Item Class: {}",
            if item.item_class.is_empty() {
                "Unknown"
            } else {
                item.item_class.as_str()
            }
        ),
        format!("Rarity: {}", item.rarity),
    ];
    if !item.name.is_empty() && item.name != item.base_type {
        synth.push(item.name.clone());
    }
    if !item.base_type.is_empty() {
        synth.push(item.base_type.clone());
    }
    if !prop_lines.is_empty() {
        synth.push("--------".to_string());
        synth.extend(prop_lines);
    }
    if item.req_level.is_some()
        || item.req_str.is_some()
        || item.req_dex.is_some()
        || item.req_int.is_some()
    {
        synth.push("--------".to_string());
        synth.push("Requirements:".to_string());
        if let Some(v) = item.req_level {
            synth.push(format!("Level: {v}"));
        }
        if let Some(v) = item.req_str {
            synth.push(format!("Str: {v}"));
        }
        if let Some(v) = item.req_dex {
            synth.push(format!("Dex: {v}"));
        }
        if let Some(v) = item.req_int {
            synth.push(format!("Int: {v}"));
        }
    }
    if item.rune_sockets > 0 {
        synth.push("--------".to_string());
        let sockets = std::iter::repeat_n("S", item.rune_sockets as usize)
            .collect::<Vec<_>>()
            .join(" ");
        synth.push(format!("Sockets: {sockets}"));
    }
    if let Some(ilvl) = item.item_level {
        synth.push("--------".to_string());
        synth.push(format!("Item Level: {ilvl}"));
    }
    if !raw_mod_lines.is_empty() {
        synth.push("--------".to_string());
        synth.extend(raw_mod_lines);
    }
    if item.corrupted {
        synth.push("--------".to_string());
        synth.push("Corrupted".to_string());
    }
    if let Some(price) = item.listed_price {
        if !item.listed_currency.is_empty() {
            synth.push("--------".to_string());
            let amt_fmt = if price == price.trunc() && price.abs() < i64::MAX as f64 {
                format!("{}", price as i64)
            } else {
                format!("{price}")
            };
            let ntype = if item.listed_note_type.is_empty() {
                "price"
            } else {
                item.listed_note_type.as_str()
            };
            synth.push(format!("Note: ~{ntype} {amt_fmt} {}", item.listed_currency));
        }
    }

    item.raw_text = synth.join("\n");
    item
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scalar_values_without_lookbehind_match_python_semantics() {
        assert_eq!(extract_scalar_values("10-20"), vec![10.0, 20.0]);
        assert_eq!(extract_scalar_values("10--20"), vec![10.0, -20.0]);
        assert_eq!(extract_scalar_values("+2.40% to Crit"), vec![2.4]);
        assert_eq!(extract_scalar_values("-5% to Fire Res"), vec![-5.0]);
        assert_eq!(extract_scalar_values("10+20"), vec![10.0, 20.0]);
        assert_eq!(
            extract_scalar_values("Adds 24 to 48 Cold Damage"),
            vec![24.0, 48.0]
        );
        assert_eq!(extract_scalar_values("5."), vec![5.0]);
        assert_eq!(extract_scalar_values("10.5.3"), vec![10.5, 3.0]);
        assert_eq!(extract_scalar_values("+-5"), vec![-5.0]);
    }

    #[test]
    fn price_note_parses_fraction_and_currency_aliases() {
        assert_eq!(
            parse_price_note("Note: ~price 10/4 exalted"),
            Some((2.5, "exalted".to_string(), "price".to_string()))
        );
        assert_eq!(
            parse_price_note("~b/o 1.5 div"),
            Some((1.5, "divine".to_string(), "b/o".to_string()))
        );
        assert_eq!(parse_price_note("Note: ~price 10/0 ex"), None);
        assert_eq!(parse_price_note("Note: ~price 0 ex"), None);
    }

    #[test]
    fn base64_poecdn_icon_decoding_extracts_path() {
        // `[{"f":"Art/2DItems/Weapons/TwoHandWeapons/Bows/Bow1.dds"}]`
        let payload = r#"[{"f":"Art/2DItems/Weapons/TwoHandWeapons/Bows/Bow1.dds"}]"#;
        let url_b64 =
            "W3siZiI6IkFydC8yREl0ZW1zL1dlYXBvbnMvVHdvSGFuZFdlYXBvbnMvQm93cy9Cb3cxLmRkcyJ9XQ==";
        let url = format!("https://web.poecdn.com/gen/image/{url_b64}/test.png");
        assert!(payload.contains("Bow1"));
        assert_eq!(
            decode_poecdn_icon_path(&url),
            "/Art/2DItems/Weapons/TwoHandWeapons/Bows/Bow1.dds"
        );
    }

    #[test]
    fn empty_and_whitespace_inputs_return_error() {
        assert!(matches!(parse_item_text(""), Err(ParseError::EmptyText(_))));
        assert!(matches!(
            parse_item_text("   \n  "),
            Err(ParseError::EmptyText(_))
        ));
        assert!(matches!(
            parse_item_text("--------"),
            Err(ParseError::NoValidBlock(_))
        ));
    }
}

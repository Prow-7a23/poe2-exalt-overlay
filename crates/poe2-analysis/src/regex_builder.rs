//! Pure PoE 2 1.0 Waystone danger analyzer and stash/vendor RegEx builder.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/regex_builder.py` (28 EN/TR chips, 250-char limit).
//! Uses pure `regex` crate (zero lookarounds).

use once_cell::sync::Lazy;
use poe2_core::models::{ModOrigin, ParsedItem};
use poe2_core::text::tr_lower;
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

pub const STASH_REGEX_LIMIT: usize = 250;

const HIGH_RARITY_THRESHOLD: i32 = 60;
const HIGH_PACK_SIZE_THRESHOLD: i32 = 25;
const HIGH_DROP_THRESHOLD: i32 = 100;

/// Severity level for Waystone / Precursor Tablet badges.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum BadgeLevel {
    Critical,
    Danger,
    Warn,
    Good,
}

impl BadgeLevel {
    pub fn color_hex(&self) -> &'static str {
        match self {
            BadgeLevel::Critical => "#F46060",
            BadgeLevel::Danger => "#F39C4F",
            BadgeLevel::Warn => "#F3CA63",
            BadgeLevel::Good => "#3DDC84",
        }
    }

    fn severity_order(&self) -> u8 {
        match self {
            BadgeLevel::Critical => 0,
            BadgeLevel::Danger => 1,
            BadgeLevel::Warn => 2,
            BadgeLevel::Good => 3,
        }
    }
}

/// Group category for a stash regex chip.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum RegexGroup {
    Waystone,
    Tablet,
    Gear,
}

/// A single Waystone / Precursor Tablet modifier badge.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct WaystoneBadge {
    pub level: BadgeLevel,
    pub code: String,
    pub label: String,
    pub detail: String,
}

/// A predefined EN/TR stash search chip.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RegexChip {
    pub key: &'static str,
    pub group: RegexGroup,
    pub pattern_en: &'static str,
    pub pattern_tr: &'static str,
    pub negate: bool,
}

/// Result produced by `build_stash_regex`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct StashRegexResult {
    pub pattern: String,
    pub length: usize,
    pub limit: usize,
    pub exceeds_limit: bool,
    pub active_keys: Vec<String>,
}

/// Backwards-compatible alias matching Python's `RegexResult`.
pub type RegexResult = StashRegexResult;

/// All 28 PoE 2 1.0 stash search chips (12 Waystone, 8 Tablet, 8 Gear).
pub const REGEX_CHIPS: &[RegexChip] = &[
    // --- Waystone / Maps (12) ---
    RegexChip {
        key: "no_max_res",
        group: RegexGroup::Waystone,
        pattern_en: r"max.*res",
        pattern_tr: r"maks.*dir",
        negate: true,
    },
    RegexChip {
        key: "no_ele_pen",
        group: RegexGroup::Waystone,
        pattern_en: r"penetrat",
        pattern_tr: r"deler",
        negate: true,
    },
    RegexChip {
        key: "no_ele_weak",
        group: RegexGroup::Waystone,
        pattern_en: r"weakn",
        pattern_tr: r"zayıflı",
        negate: true,
    },
    RegexChip {
        key: "no_temp_chains",
        group: RegexGroup::Waystone,
        pattern_en: r"temporal",
        pattern_tr: r"zaman zinc",
        negate: true,
    },
    RegexChip {
        key: "no_less_recovery",
        group: RegexGroup::Waystone,
        pattern_en: r"less rec|red.*rec|no rec|cannot reg",
        pattern_tr: r"geri kazan.*az|yenilenemez",
        negate: true,
    },
    RegexChip {
        key: "no_crit",
        group: RegexGroup::Waystone,
        pattern_en: r"crit",
        pattern_tr: r"kritik",
        negate: true,
    },
    RegexChip {
        key: "no_ground_dmg",
        group: RegexGroup::Waystone,
        pattern_en: r"ground",
        pattern_tr: r"zemin",
        negate: true,
    },
    RegexChip {
        key: "t15_16",
        group: RegexGroup::Waystone,
        pattern_en: r"tier 1[56]",
        pattern_tr: r"kademe 1[56]",
        negate: false,
    },
    RegexChip {
        key: "rare_only",
        group: RegexGroup::Waystone,
        pattern_en: r"rarity: r",
        pattern_tr: r"nadirlik: nadir",
        negate: false,
    },
    RegexChip {
        key: "high_rarity",
        group: RegexGroup::Waystone,
        pattern_en: r"rity: \+([6-9]\d|\d{3})%",
        pattern_tr: r"nadir.*: \+([6-9]\d|\d{3})%",
        negate: false,
    },
    RegexChip {
        key: "high_packsize",
        group: RegexGroup::Waystone,
        pattern_en: r"size: \+([2-9]\d|\d{3})%",
        pattern_tr: r"boyut.*: \+([2-9]\d|\d{3})%",
        negate: false,
    },
    RegexChip {
        key: "nexus_4mod",
        group: RegexGroup::Waystone,
        pattern_en: r"revives.*: [0-2]",
        pattern_tr: r"diril.*: [0-2]",
        negate: false,
    },
    // --- Precursor Tablet (8) ---
    RegexChip {
        key: "breach",
        group: RegexGroup::Tablet,
        pattern_en: r"breach",
        pattern_tr: r"yarık",
        negate: false,
    },
    RegexChip {
        key: "ritual",
        group: RegexGroup::Tablet,
        pattern_en: r"ritual",
        pattern_tr: r"ritüel",
        negate: false,
    },
    RegexChip {
        key: "delirium",
        group: RegexGroup::Tablet,
        pattern_en: r"delirium",
        pattern_tr: r"hezeyan",
        negate: false,
    },
    RegexChip {
        key: "expedition",
        group: RegexGroup::Tablet,
        pattern_en: r"expedition",
        pattern_tr: r"keşif",
        negate: false,
    },
    RegexChip {
        key: "abyss",
        group: RegexGroup::Tablet,
        pattern_en: r"abyss",
        pattern_tr: r"uçurum",
        negate: false,
    },
    RegexChip {
        key: "overseer",
        group: RegexGroup::Tablet,
        pattern_en: r"overseer",
        pattern_tr: r"gözetmen",
        negate: false,
    },
    RegexChip {
        key: "irradiated",
        group: RegexGroup::Tablet,
        pattern_en: r"irradiated",
        pattern_tr: r"ışın almış",
        negate: false,
    },
    RegexChip {
        key: "temple",
        group: RegexGroup::Tablet,
        pattern_en: r"temple",
        pattern_tr: r"tapınak",
        negate: false,
    },
    // --- Gear / Vendor (8) ---
    RegexChip {
        key: "ms_25",
        group: RegexGroup::Gear,
        pattern_en: r"(2[5-9]|3[0-5])%.*move",
        pattern_tr: r"%(2[5-9]|3[0-5]).*hareket",
        negate: false,
    },
    RegexChip {
        key: "life_70",
        group: RegexGroup::Gear,
        pattern_en: r"\+([7-9]\d|\d{3}).*max.*life",
        pattern_tr: r"\+([7-9]\d|\d{3}).*maks.*can",
        negate: false,
    },
    RegexChip {
        key: "dual_res",
        group: RegexGroup::Gear,
        pattern_en: r#""(fire|cold) res" "(fire|light) res" "(cold|light) res""#,
        pattern_tr: r#""(ateş|soğuk) dir" "(ateş|yıldırım) dir" "(soğuk|yıldırım) dir""#,
        negate: false,
    },
    RegexChip {
        key: "spirit",
        group: RegexGroup::Gear,
        pattern_en: r"to spirit",
        pattern_tr: r"ruha \+",
        negate: false,
    },
    RegexChip {
        key: "plus_skill",
        group: RegexGroup::Gear,
        pattern_en: r"\+\d+ to level of all",
        pattern_tr: r"seviyesine \+",
        negate: false,
    },
    RegexChip {
        key: "rarity",
        group: RegexGroup::Gear,
        pattern_en: r"ity of items",
        pattern_tr: r"eşya nadirliği",
        negate: false,
    },
    RegexChip {
        key: "open_socket",
        group: RegexGroup::Gear,
        pattern_en: r"socket",
        pattern_tr: r"yuva",
        negate: false,
    },
    RegexChip {
        key: "magic_rare",
        group: RegexGroup::Gear,
        pattern_en: r"rarity: (m|r)",
        pattern_tr: r"nadirlik: (s|n)",
        negate: false,
    },
];

static CHIPS_BY_KEY: Lazy<HashMap<&'static str, &'static RegexChip>> =
    Lazy::new(|| REGEX_CHIPS.iter().map(|c| (c.key, c)).collect());

static MAX_RES_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)(?:-\s*(\d+)\s*%\s*(?:to\s+)?(?:all\s+)?maximum\s+(?:player\s+|elemental\s+)?resistances?",
        r"|(\d+)\s*%\s*(?:less|reduced)\s+maximum\s+(?:player\s+|elemental\s+)?resistances?",
        r"|maksimum\s+(?:oyuncu\s+|elemental\s+)?direnç.*-\s*%?\s*(\d+))"
    ))
    .expect("valid MAX_RES_RE")
});
static ELE_PEN_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)(?:monsters?\s+(?:hits?\s+)?penetrate\s+(\d+)\s*%\s*(?:elemental|fire|cold|lightning|chaos)?\s*resistances?",
        r"|canavar.*direnç.*%?\s*(\d+)\s*deler)"
    ))
    .expect("valid ELE_PEN_RE")
});
static ELE_WEAK_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)(?:elemental weakness|elemental zayıflı)").expect("valid ELE_WEAK_RE")
});
static TEMP_CHAINS_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)(?:temporal chains|zaman zincir)").expect("valid TEMP_CHAINS_RE")
});
static ENFEEBLE_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)(?:enfeeble|zayıflatma)").expect("valid ENFEEBLE_RE"));
static RECOVERY_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)(?:cannot\s+regenerate\s+(?:life|mana|energy shield)",
        r"|no\s+(?:life|mana|energy shield)(?:\s+(?:or|and)\s+(?:life|mana|energy shield))*\s+recovery",
        r"|(\d+)\s*%\s*(?:less|reduced)\s+(?:recovery\s+rate|(?:life|mana|energy shield)(?:\s+(?:and|or)\s+(?:life|mana|energy shield))*\s+recovery)",
        r"|geri kazanım hız.*daha az",
        r"|yenilenemez)"
    ))
    .expect("valid RECOVERY_RE")
});
static CRIT_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)(?:monsters?\s+have\s+(\d+)\s*%\s*increased\s+critical\s+(?:hit\s+)?chance",
        r"|\+?\s*(\d+)\s*%\s*to\s+monster\s+critical\s+(?:damage\s+bonus|multiplier)",
        r"|canavar.*kritik)"
    ))
    .expect("valid CRIT_RE")
});
static EXTRA_DMG_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)(?:gain(?:s)?\s+(\d+)\s*%\s*of\s+(?:physical\s+)?damage\s+as\s+extra\s+(fire|cold|lightning|chaos)\s+damage",
        r"|extra\s+(fire|cold|lightning|chaos)\s+damage",
        r"|ekstra\s+(ateş|soğuk|yıldırım|kaos)\s+hasar)"
    ))
    .expect("valid EXTRA_DMG_RE")
});
static FLASK_CHARGES_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)(?:(\d+)\s*%\s*(?:reduced|less)\s+flask\s+charges|şişe\s+şarj.*azaltılmış)")
        .expect("valid FLASK_CHARGES_RE")
});
static GROUND_DMG_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)\b(chilled|ignited|shocked|burning|desecrated)\s+ground\b",
        r"|(soğutulmuş|tutuşmuş|şoklu|yanan|lanetli)\s+zemin"
    ))
    .expect("valid GROUND_DMG_RE")
});

/// Look up a predefined chip by key.
pub fn find_regex_chip(key: &str) -> Option<&'static RegexChip> {
    CHIPS_BY_KEY.get(key.trim()).copied()
}

fn is_waystone_or_tablet(item: &ParsedItem) -> (bool, bool) {
    let cls_l = item.item_class.to_lowercase();
    let base_l = item.base_type.to_lowercase();
    let is_waystone =
        cls_l.contains("waystone") || base_l.contains("waystone") || item.waystone_tier.is_some();
    let is_tablet = cls_l.contains("tablet")
        || base_l.contains("precursor tablet")
        || base_l.ends_with(" tablet");
    (is_waystone, is_tablet)
}

fn first_match_number<'a>(caps: &regex::Captures<'a>) -> Option<&'a str> {
    for i in 1..caps.len() {
        if let Some(m) = caps.get(i) {
            let s = m.as_str();
            if !s.is_empty() && s.chars().all(|c| c.is_ascii_digit()) {
                return Some(s);
            }
        }
    }
    None
}

fn title_case_word(word: &str) -> String {
    let mut chars = word.chars();
    let Some(first) = chars.next() else {
        return String::new();
    };
    let mut out = String::with_capacity(word.len());
    for uc in first.to_uppercase() {
        out.push(uc);
    }
    out.push_str(&tr_lower(chars.as_str()));
    out
}

/// Analyze PoE 2 1.0 Waystone / Precursor Tablet modifiers into severity badges.
///
/// Returns an empty list for normal gear, weapons, jewellery, flasks, etc.
/// Intentionally omits PoE 1 instant physical/elemental reflect warnings.
pub fn analyze_waystone_mods(item: &ParsedItem) -> Vec<WaystoneBadge> {
    let (is_waystone, is_tablet) = is_waystone_or_tablet(item);
    if !is_waystone && !is_tablet {
        return Vec::new();
    }

    let mut badges_by_code: HashMap<String, WaystoneBadge> = HashMap::new();
    let mut add = |level: BadgeLevel, code: String, label: String, detail: String| {
        let should_insert = match badges_by_code.get(&code) {
            None => true,
            Some(existing) => level.severity_order() < existing.level.severity_order(),
        };
        if should_insert {
            badges_by_code.insert(
                code.clone(),
                WaystoneBadge {
                    level,
                    code,
                    label,
                    detail,
                },
            );
        }
    };

    let mut explicit_count = 0usize;
    for mod_entry in &item.mods {
        if matches!(
            mod_entry.origin,
            ModOrigin::Explicit | ModOrigin::Fractured | ModOrigin::Desecrated
        ) {
            explicit_count += 1;
        }
        let text = if !mod_entry.clean_text.trim().is_empty() {
            mod_entry.clean_text.trim()
        } else {
            mod_entry.raw_text.trim()
        };
        if text.is_empty() {
            continue;
        }
        // Use Turkish-aware lowercase fallback for matching Turkish map mod phrases reliably.
        let text_tr = tr_lower(text);

        // --- Critical (#F46060) ---
        if let Some(caps) = MAX_RES_RE
            .captures(text)
            .or_else(|| MAX_RES_RE.captures(&text_tr))
        {
            let lbl = match first_match_number(&caps) {
                Some(val) => format!("-{val}% Max Res"),
                None => "-Max Res".to_string(),
            };
            add(
                BadgeLevel::Critical,
                "max_res".to_string(),
                lbl,
                "Overcapping resistances does NOT mitigate -Max Player Resistances.".to_string(),
            );
        }

        if let Some(caps) = ELE_PEN_RE
            .captures(text)
            .or_else(|| ELE_PEN_RE.captures(&text_tr))
        {
            let lbl = match first_match_number(&caps) {
                Some(val) => format!("{val}% Ele Pen"),
                None => "Ele Pen".to_string(),
            };
            add(
                BadgeLevel::Critical,
                "ele_pen".to_string(),
                lbl,
                "Overcapping resistances does NOT mitigate Monster Elemental Penetration."
                    .to_string(),
            );
        }

        // --- Danger (#F39C4F) ---
        if ELE_WEAK_RE.is_match(text) || ELE_WEAK_RE.is_match(&text_tr) {
            add(
                BadgeLevel::Danger,
                "ele_weak".to_string(),
                "Ele Weakness".to_string(),
                "Curse lowers elemental resistances; sufficient overcap mitigates this."
                    .to_string(),
            );
        }

        if TEMP_CHAINS_RE.is_match(text) || TEMP_CHAINS_RE.is_match(&text_tr) {
            add(
                BadgeLevel::Danger,
                "temp_chains".to_string(),
                "Temp Chains".to_string(),
                "Slows action speed and extends debuff durations.".to_string(),
            );
        }

        if ENFEEBLE_RE.is_match(text) || ENFEEBLE_RE.is_match(&text_tr) {
            add(
                BadgeLevel::Danger,
                "enfeeble".to_string(),
                "Enfeeble".to_string(),
                "Reduces player damage, critical chance, and accuracy.".to_string(),
            );
        }

        if let Some(caps) = RECOVERY_RE
            .captures(text)
            .or_else(|| RECOVERY_RE.captures(&text_tr))
        {
            let lbl = match first_match_number(&caps) {
                Some(val) => format!("-{val}% Recovery"),
                None => "No/Less Recovery".to_string(),
            };
            add(
                BadgeLevel::Danger,
                "less_recovery".to_string(),
                lbl,
                "Severely reduces Life, Mana, or Energy Shield recovery.".to_string(),
            );
        }

        // --- Warn (#F3CA63) ---
        if CRIT_RE.is_match(text) || CRIT_RE.is_match(&text_tr) {
            add(
                BadgeLevel::Warn,
                "crit".to_string(),
                "Monster Crit".to_string(),
                "Increased monster critical hit chance or critical damage bonus.".to_string(),
            );
        }

        if let Some(caps) = EXTRA_DMG_RE
            .captures(text)
            .or_else(|| EXTRA_DMG_RE.captures(&text_tr))
        {
            let elem_raw = caps
                .get(2)
                .or_else(|| caps.get(3))
                .or_else(|| caps.get(4))
                .map(|m| m.as_str())
                .unwrap_or("");
            let elem = title_case_word(elem_raw);
            let val = caps.get(1).map(|m| m.as_str());
            let lbl = match (elem.is_empty(), val) {
                (false, Some(v)) => format!("Extra {elem} {v}%"),
                (false, None) => format!("Extra {elem}"),
                (true, _) => "Extra Elem Dmg".to_string(),
            };
            let code = if !elem.is_empty() {
                format!("extra_{}", elem.to_lowercase())
            } else {
                "extra_dmg".to_string()
            };
            add(
                BadgeLevel::Warn,
                code,
                lbl,
                "Monsters deal bonus elemental or chaos damage on hit.".to_string(),
            );
        }

        if let Some(caps) = FLASK_CHARGES_RE
            .captures(text)
            .or_else(|| FLASK_CHARGES_RE.captures(&text_tr))
        {
            let lbl = match first_match_number(&caps) {
                Some(val) => format!("-{val}% Flask Chg"),
                None => "Reduced Flasks".to_string(),
            };
            add(
                BadgeLevel::Warn,
                "flask_charges".to_string(),
                lbl,
                "Players gain reduced flask charges.".to_string(),
            );
        }

        if let Some(caps) = GROUND_DMG_RE
            .captures(text)
            .or_else(|| GROUND_DMG_RE.captures(&text_tr))
        {
            let g_raw = caps
                .get(1)
                .or_else(|| caps.get(2))
                .map(|m| m.as_str())
                .unwrap_or("");
            let gtype = title_case_word(g_raw);
            let lbl = if !gtype.is_empty() {
                format!("{gtype} Ground")
            } else {
                "Ground Effect".to_string()
            };
            add(
                BadgeLevel::Warn,
                "ground_dmg".to_string(),
                lbl,
                "Hazardous ground patches present throughout the area.".to_string(),
            );
        }
    }

    // --- Good (#3DDC84) ---
    if is_waystone && explicit_count >= 4 {
        add(
            BadgeLevel::Good,
            "nexus_ready".to_string(),
            "Nexus Ready (4+)".to_string(),
            format!("{explicit_count} explicit mods — eligible for Corrupted Nexus progression."),
        );
    }

    if let Some(rarity) = item.waystone_rarity {
        if rarity >= HIGH_RARITY_THRESHOLD {
            add(
                BadgeLevel::Good,
                "high_rarity".to_string(),
                format!("Rarity +{rarity}%"),
                "High item rarity bonus on this Waystone.".to_string(),
            );
        }
    }

    if let Some(pack_size) = item.waystone_pack_size {
        if pack_size >= HIGH_PACK_SIZE_THRESHOLD {
            add(
                BadgeLevel::Good,
                "high_packsize".to_string(),
                format!("Pack +{pack_size}%"),
                "High monster pack size bonus.".to_string(),
            );
        }
    }

    if let Some(drop_chance) = item.waystone_drop_chance {
        if drop_chance >= HIGH_DROP_THRESHOLD {
            add(
                BadgeLevel::Good,
                "high_drop".to_string(),
                format!("Drop +{drop_chance}%"),
                "High Waystone drop chance bonus.".to_string(),
            );
        }
    }

    let mut result: Vec<WaystoneBadge> = badges_by_code.into_values().collect();
    result.sort_by(|a, b| {
        a.level
            .severity_order()
            .cmp(&b.level.severity_order())
            .then_with(|| a.code.cmp(&b.code))
    });
    result
}

/// Build a PoE 2 stash/vendor search RegEx from selected chip keys and optional custom terms.
///
/// Format:
/// - Positive terms: quoted AND groups (`"term1" "term2"`).
/// - Tablet family chips: OR-combined inside one quoted group (`"breach|ritual"`).
/// - Negated exclusion chips (and `!term` custom terms): single NOR group (`"!p1|p2"`).
pub fn build_stash_regex(
    selected_keys: &[&str],
    lang: &str,
    custom_terms: &[&str],
    limit: usize,
) -> StashRegexResult {
    let use_tr = lang.trim().to_lowercase().starts_with("tr");
    let mut seen: HashSet<&str> = HashSet::new();
    let mut active_keys: Vec<String> = Vec::new();
    let mut neg_terms: Vec<String> = Vec::new();
    let mut tablet_terms: Vec<String> = Vec::new();
    let mut pos_blocks: Vec<String> = Vec::new();

    for raw_key in selected_keys {
        let key = raw_key.trim();
        if key.is_empty() || seen.contains(key) {
            continue;
        }
        let Some(chip) = find_regex_chip(key) else {
            continue;
        };
        seen.insert(key);
        active_keys.push(key.to_string());
        let pat = (if use_tr {
            chip.pattern_tr
        } else {
            chip.pattern_en
        })
        .trim();
        if pat.is_empty() {
            continue;
        }
        if chip.negate {
            neg_terms.push(pat.to_string());
        } else if chip.group == RegexGroup::Tablet {
            tablet_terms.push(pat.to_string());
        } else if pat.contains('"') {
            pos_blocks.push(pat.to_string());
        } else {
            pos_blocks.push(format!("\"{pat}\""));
        }
    }

    for raw_term in custom_terms {
        let mut term = raw_term.trim();
        if term.is_empty() {
            continue;
        }
        if term.len() >= 2 && term.starts_with('"') && term.ends_with('"') {
            term = term[1..term.len() - 1].trim();
        }
        if term.is_empty() {
            continue;
        }
        if let Some(rest) = term.strip_prefix('!') {
            let inner = rest.trim();
            if !inner.is_empty() {
                neg_terms.push(inner.to_string());
            }
        } else {
            pos_blocks.push(format!("\"{term}\""));
        }
    }

    let mut parts: Vec<String> = Vec::new();
    if !tablet_terms.is_empty() {
        parts.push(format!("\"{}\"", tablet_terms.join("|")));
    }
    parts.extend(pos_blocks);
    if !neg_terms.is_empty() {
        parts.push(format!("\"!{}\"", neg_terms.join("|")));
    }

    let pattern = parts.join(" ");
    // Python len(pattern) counts Unicode scalar values (chars), not UTF-8 bytes.
    let length = pattern.chars().count();
    let eff_limit = limit.max(1);
    StashRegexResult {
        pattern,
        length,
        limit: eff_limit,
        exceeds_limit: length > eff_limit,
        active_keys,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn has_28_chips_and_enforces_250_char_limit() {
        assert_eq!(REGEX_CHIPS.len(), 28);
        let res_tr = build_stash_regex(&["rarity"], "tr", &[], STASH_REGEX_LIMIT);
        assert_eq!(res_tr.pattern, "\"eşya nadirliği\"");
        assert_eq!(res_tr.length, 16);
        assert!(!res_tr.exceeds_limit);

        let long_term = "a".repeat(260);
        let over = build_stash_regex(&[], "en", &[long_term.as_str()], STASH_REGEX_LIMIT);
        assert!(over.exceeds_limit);
        assert_eq!(over.limit, 250);
    }

    #[test]
    fn combines_tablets_positive_and_negated_groups() {
        let res = build_stash_regex(
            &["breach", "ritual", "t15_16", "no_max_res", "no_ele_pen"],
            "en",
            &["!reflect", "custom mod"],
            STASH_REGEX_LIMIT,
        );
        assert_eq!(
            res.pattern,
            "\"breach|ritual\" \"tier 1[56]\" \"custom mod\" \"!max.*res|penetrat|reflect\""
        );
    }

    #[test]
    fn ignores_non_waystone_items() {
        let sword = ParsedItem {
            item_class: "Two Hand Swords".to_string(),
            base_type: "Broad Sword".to_string(),
            ..Default::default()
        };
        assert!(analyze_waystone_mods(&sword).is_empty());
    }
}

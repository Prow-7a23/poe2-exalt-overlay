//! Item & stat catalog loading (`core_stats.json`, `item_names.json`) and
//! fuzzy autocomplete / typo correction matching v1.47 `smart_search_presets.py`.

use once_cell::sync::Lazy;
use poe2_core::data_loader::load_data_json_string;
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::Path;

/// Mapping from `item_names.json` base class names to `stat_matcher::CATEGORIES` canonical keys.
pub const BASE_CLASS_TO_CATEGORY: &[(&str, &str)] = &[
    ("Two Hand Sword", "Two Hand Swords"),
    ("One Hand Sword", "One Hand Swords"),
    ("Two Hand Axe", "Two Hand Axes"),
    ("One Hand Axe", "One Hand Axes"),
    ("Two Hand Mace", "Two Hand Maces"),
    ("One Hand Mace", "One Hand Maces"),
    ("Warstaff", "Quarterstaves"),
    ("Quarterstaff", "Quarterstaves"),
    ("Staff", "Staves"),
    ("Bow", "Bows"),
    ("Crossbow", "Crossbows"),
    ("Wand", "Wands"),
    ("Sceptre", "Sceptres"),
    ("Spear", "Spears"),
    ("Dagger", "Daggers"),
    ("Claw", "Claws"),
    ("Flail", "Flails"),
    ("TrapTool", "Traps"),
    ("Talisman", "Talismans"),
    ("Helmet", "Helmets"),
    ("Body Armour", "Body Armours"),
    ("Gloves", "Gloves"),
    ("Boots", "Boots"),
    ("Shield", "Shields"),
    ("Buckler", "Bucklers"),
    ("Targe", "Targes"),
    ("Focus", "Foci"),
    ("Quiver", "Quivers"),
    ("Ring", "Rings"),
    ("Amulet", "Amulets"),
    ("Belt", "Belts"),
    ("Jewel", "Jewels"),
    ("Life Flask", "Life Flasks"),
    ("Mana Flask", "Mana Flasks"),
    ("Charm", "Charms"),
    ("Waystone", "Waystones"),
    ("TowerAugment", "Precursor Tablets"),
    ("Relic", "Sanctum Relics"),
];

const SUGGESTER_WEAPON_CLASSES: &[&str] = &[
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

const SUGGESTER_ARMOUR_CLASSES: &[&str] = &[
    "All Armour",
    "Helmets",
    "Body Armours",
    "Gloves",
    "Boots",
    "Shields",
    "Bucklers",
    "Targes",
    "Crest Shields",
    "Tower Shields",
    "Foci",
];

static SUGGESTION_SUFFIX_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)\s*\[(?:Base|Unique)(?:\s*·[^\]]*)?\]\s*$").unwrap());

static DEFAULT_SUGGESTER: Lazy<ItemCatalogSuggester> =
    Lazy::new(|| load_item_catalog_suggester(None));

/// Raw `matchers[]` entry from `shared/data/core_stats.json`.
#[derive(Debug, Clone, Deserialize)]
pub struct RawStatMatcher {
    #[serde(default)]
    pub string: Option<String>,
    #[serde(default)]
    pub negate: bool,
    #[serde(default)]
    pub value: Option<f64>,
}

/// Raw stat catalog entry from `shared/data/core_stats.json`.
#[derive(Debug, Clone, Deserialize)]
pub struct RawStatEntry {
    #[serde(default, rename = "ref")]
    pub ref_text: String,
    #[serde(default)]
    pub id: String,
    #[serde(default = "default_any_scope")]
    pub scope: String,
    #[serde(default)]
    pub matchers: Vec<RawStatMatcher>,
    /// Preserves original JSON insertion order (without requiring `serde_json/preserve_order`).
    #[serde(default, deserialize_with = "deserialize_ordered_string_pairs")]
    pub ids: Vec<(String, String)>,
}

fn default_any_scope() -> String {
    "any".to_string()
}

fn deserialize_ordered_string_pairs<'de, D>(
    deserializer: D,
) -> Result<Vec<(String, String)>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    struct PairsVisitor;

    impl<'de> serde::de::Visitor<'de> for PairsVisitor {
        type Value = Vec<(String, String)>;

        fn expecting(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            formatter.write_str("a JSON object mapping stat group to stat ID")
        }

        fn visit_map<M>(self, mut map: M) -> Result<Self::Value, M::Error>
        where
            M: serde::de::MapAccess<'de>,
        {
            let mut out = Vec::with_capacity(map.size_hint().unwrap_or(0));
            while let Some((k, v)) = map.next_entry::<String, Option<String>>()? {
                if let Some(val) = v {
                    out.push((k, val));
                }
            }
            Ok(out)
        }
    }

    deserializer.deserialize_map(PairsVisitor)
}

/// Deserialized `shared/data/item_names.json` payload.
#[derive(Debug, Clone, Default, Deserialize)]
pub struct ItemNamesCatalog {
    #[serde(default)]
    pub bases: BTreeMap<String, String>,
    #[serde(default)]
    pub uniques: BTreeMap<String, String>,
}

/// Load `core_stats.json` preferring `hot_data_dir` over bundled `shared/data`.
pub fn load_core_stats_json(hot_data_dir: Option<&Path>) -> std::io::Result<String> {
    load_data_json_string("core_stats.json", hot_data_dir)
}

/// Load and parse `core_stats.json` via `poe2_core::data_loader::load_data_json_string`.
pub fn load_core_stats(hot_data_dir: Option<&Path>) -> std::io::Result<Vec<RawStatEntry>> {
    let raw = load_core_stats_json(hot_data_dir)?;
    serde_json::from_str(&raw).map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))
}

/// Load `item_names.json` preferring `hot_data_dir` over bundled `shared/data`.
pub fn load_item_names_json(hot_data_dir: Option<&Path>) -> std::io::Result<String> {
    load_data_json_string("item_names.json", hot_data_dir)
}

/// Load and parse `item_names.json` via `poe2_core::data_loader::load_data_json_string`.
pub fn load_item_names(hot_data_dir: Option<&Path>) -> std::io::Result<ItemNamesCatalog> {
    let raw = load_item_names_json(hot_data_dir)?;
    serde_json::from_str(&raw).map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))
}

/// Look up canonical `CATEGORIES` item class for a base class string from `item_names.json`.
pub fn base_class_to_category(raw_cls: &str) -> &'static str {
    BASE_CLASS_TO_CATEGORY
        .iter()
        .find(|(k, _)| *k == raw_cls)
        .map(|(_, v)| *v)
        .unwrap_or("")
}

/// Autocomplete suggestion representing a known Unique or Base item.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ItemSuggestion {
    /// `"unique"` or `"base"`.
    pub kind: String,
    pub name: String,
    pub base_type: String,
    pub item_class: String,
}

impl ItemSuggestion {
    pub fn display(&self) -> String {
        if self.kind == "unique" {
            let base_part = if self.base_type.is_empty() {
                String::new()
            } else {
                format!(" ({})", self.base_type)
            };
            let cls_part = if self.item_class.is_empty() {
                String::new()
            } else {
                format!(" · {}", self.item_class)
            };
            format!("{}{base_part} [Unique{cls_part}]", self.name)
        } else {
            let cls_part = if self.item_class.is_empty() {
                String::new()
            } else {
                format!(" · {}", self.item_class)
            };
            format!("{} [Base{cls_part}]", self.name)
        }
    }

    pub fn query_text(&self) -> &str {
        &self.name
    }
}

/// Strip autocomplete suffix tags like `"[Base · Two Hand Swords]"` or `"[Unique · ...]"`.
pub fn strip_suggestion_suffix(text: &str) -> String {
    SUGGESTION_SUFFIX_RE
        .replace(text.trim(), "")
        .trim()
        .to_string()
}

/// Return a cached default `ItemCatalogSuggester` loaded from bundled `item_names.json`.
pub fn load_default_item_catalog_suggester() -> &'static ItemCatalogSuggester {
    &DEFAULT_SUGGESTER
}

/// Load a fresh `ItemCatalogSuggester` using `load_data_json_string` (hot-data first).
pub fn load_item_catalog_suggester(hot_data_dir: Option<&Path>) -> ItemCatalogSuggester {
    match load_item_names(hot_data_dir) {
        Ok(cat) => ItemCatalogSuggester::new(cat.uniques, cat.bases),
        Err(_) => ItemCatalogSuggester::new(BTreeMap::new(), BTreeMap::new()),
    }
}

/// Fast autocomplete and typo corrector over 525 Uniques + 2,516 Base items.
#[derive(Debug, Clone)]
pub struct ItemCatalogSuggester {
    uniques: BTreeMap<String, String>,
    bases: BTreeMap<String, String>,
    all_items: Vec<ItemSuggestion>,
    by_lower: HashMap<String, ItemSuggestion>,
    unique_lower_names: Vec<String>,
    base_lower_names: Vec<String>,
}

impl ItemCatalogSuggester {
    pub fn new(uniques: BTreeMap<String, String>, bases: BTreeMap<String, String>) -> Self {
        let mut all_items = Vec::with_capacity(uniques.len() + bases.len());
        let mut by_lower = HashMap::with_capacity(uniques.len() + bases.len());
        let mut unique_lower_names = Vec::with_capacity(uniques.len());
        let mut base_lower_names = Vec::with_capacity(bases.len());

        // BTreeMap iterates in sorted key order, matching Python `sorted(self._uniques.items())`.
        for (u_name, b_name) in &uniques {
            let raw_cls = bases.get(b_name).map(String::as_str).unwrap_or("");
            let item_cls = base_class_to_category(raw_cls).to_string();
            let sug = ItemSuggestion {
                kind: "unique".to_string(),
                name: u_name.clone(),
                base_type: b_name.clone(),
                item_class: item_cls,
            };
            let low = u_name.to_lowercase();
            by_lower.insert(low.clone(), sug.clone());
            unique_lower_names.push(low);
            all_items.push(sug);
        }

        for (b_name, raw_cls) in &bases {
            let item_cls = base_class_to_category(raw_cls).to_string();
            let sug = ItemSuggestion {
                kind: "base".to_string(),
                name: b_name.clone(),
                base_type: b_name.clone(),
                item_class: item_cls,
            };
            let low = b_name.to_lowercase();
            by_lower.entry(low.clone()).or_insert_with(|| sug.clone());
            base_lower_names.push(low);
            all_items.push(sug);
        }

        Self {
            uniques,
            bases,
            all_items,
            by_lower,
            unique_lower_names,
            base_lower_names,
        }
    }

    pub fn from_file(path: &Path) -> Self {
        let Ok(raw) = std::fs::read_to_string(path) else {
            return Self::new(BTreeMap::new(), BTreeMap::new());
        };
        Self::from_json_str(&raw).unwrap_or_else(|_| Self::new(BTreeMap::new(), BTreeMap::new()))
    }

    pub fn from_json_str(raw: &str) -> Result<Self, serde_json::Error> {
        let cat: ItemNamesCatalog = serde_json::from_str(raw)?;
        Ok(Self::new(cat.uniques, cat.bases))
    }

    pub fn uniques(&self) -> &BTreeMap<String, String> {
        &self.uniques
    }

    pub fn bases(&self) -> &BTreeMap<String, String> {
        &self.bases
    }

    pub fn all_items(&self) -> &[ItemSuggestion] {
        &self.all_items
    }

    pub fn unique_count(&self) -> usize {
        self.unique_lower_names.len()
    }

    pub fn base_count(&self) -> usize {
        self.base_lower_names.len()
    }

    fn matches_scope(&self, sug: &ItemSuggestion, item_class: &str, rarity: &str) -> bool {
        let rar = rarity.trim().to_lowercase();
        if rar == "unique" && sug.kind != "unique" {
            return false;
        }
        if matches!(rar.as_str(), "normal" | "magic" | "rare" | "nonunique") && sug.kind == "unique"
        {
            return false;
        }
        let cls = item_class.trim();
        if !cls.is_empty() && cls != "ALL" {
            return match cls {
                "All Weapons" => SUGGESTER_WEAPON_CLASSES.contains(&sug.item_class.as_str()),
                "All Armour" => SUGGESTER_ARMOUR_CLASSES.contains(&sug.item_class.as_str()),
                "One Hand Melee" => matches!(
                    sug.item_class.as_str(),
                    "One Hand Swords"
                        | "One Hand Axes"
                        | "One Hand Maces"
                        | "Daggers"
                        | "Claws"
                        | "Flails"
                        | "Spears"
                ),
                "Two Hand Melee" => matches!(
                    sug.item_class.as_str(),
                    "Two Hand Swords" | "Two Hand Axes" | "Two Hand Maces" | "Quarterstaves"
                ),
                "One Hand Weapons" => matches!(
                    sug.item_class.as_str(),
                    "One Hand Swords"
                        | "One Hand Axes"
                        | "One Hand Maces"
                        | "Daggers"
                        | "Claws"
                        | "Flails"
                        | "Spears"
                        | "Wands"
                        | "Sceptres"
                ),
                other => sug.item_class == other,
            };
        }
        true
    }

    pub fn is_known_name(&self, query: &str) -> bool {
        let mut q = strip_suggestion_suffix(query).to_lowercase();
        if q.is_empty() {
            return true;
        }
        for prefix in ["superior ", "exceptional ", "runemastered ", "runeforged "] {
            if let Some(rest) = q.strip_prefix(prefix) {
                q = rest.trim().to_string();
            }
        }
        if self.by_lower.contains_key(&q) {
            return true;
        }
        for u_low in &self.unique_lower_names {
            if q.starts_with(&format!("{u_low} ")) || q.starts_with(&format!("{u_low}(")) {
                return true;
            }
        }
        false
    }

    pub fn lookup(&self, query: &str) -> Option<&ItemSuggestion> {
        let q = strip_suggestion_suffix(query).to_lowercase();
        if q.is_empty() {
            return None;
        }
        if let Some(hit) = self.by_lower.get(&q) {
            return Some(hit);
        }
        for u_low in &self.unique_lower_names {
            if q.starts_with(&format!("{u_low} ")) || q.starts_with(&format!("{u_low}(")) {
                return self.by_lower.get(u_low);
            }
        }
        for prefix in ["superior ", "exceptional ", "runemastered ", "runeforged "] {
            if let Some(rest) = q.strip_prefix(prefix) {
                let stripped = rest.trim();
                if let Some(hit) = self.by_lower.get(stripped) {
                    return Some(hit);
                }
            }
        }
        None
    }

    pub fn suggest(
        &self,
        query: &str,
        item_class: &str,
        rarity: &str,
        limit: usize,
    ) -> Vec<ItemSuggestion> {
        if limit == 0 {
            return Vec::new();
        }
        let q = query.trim().to_lowercase();
        let pool: Vec<&ItemSuggestion> = self
            .all_items
            .iter()
            .filter(|s| self.matches_scope(s, item_class, rarity))
            .collect();
        if q.is_empty() {
            return pool.into_iter().take(limit).cloned().collect();
        }

        let tokens: Vec<String> = q
            .replace(['(', ')'], " ")
            .split_whitespace()
            .map(str::to_string)
            .collect();
        let mut prefix_hits = Vec::new();
        let mut sub_hits = Vec::new();
        for s in &pool {
            let hay = format!("{} {}", s.name, s.base_type).to_lowercase();
            if s.name.to_lowercase().starts_with(&q) {
                prefix_hits.push((*s).clone());
            } else if tokens.iter().all(|tok| hay.contains(tok.as_str())) {
                sub_hits.push((*s).clone());
            }
        }

        let mut results = prefix_hits;
        results.extend(sub_hits);
        if results.len() >= limit {
            results.truncate(limit);
            return results;
        }

        let mut seen: HashSet<(String, String)> = results
            .iter()
            .map(|s| (s.kind.clone(), s.name.clone()))
            .collect();
        let fuzzy = self.fuzzy_candidates(&q, &pool, limit - results.len());
        for s in fuzzy {
            let key = (s.kind.clone(), s.name.clone());
            if seen.insert(key) {
                results.push(s);
                if results.len() >= limit {
                    break;
                }
            }
        }
        results.truncate(limit);
        results
    }

    fn fuzzy_candidates(
        &self,
        q_low: &str,
        pool: &[&ItemSuggestion],
        limit: usize,
    ) -> Vec<ItemSuggestion> {
        if q_low.chars().count() < 3 || limit == 0 {
            return Vec::new();
        }
        let mut name_map: HashMap<String, &ItemSuggestion> = HashMap::new();
        let mut name_order: Vec<String> = Vec::new();
        for s in pool {
            let key = s.name.to_lowercase();
            if let std::collections::hash_map::Entry::Vacant(e) = name_map.entry(key.clone()) {
                e.insert(*s);
                name_order.push(key);
            }
        }

        let poss_refs: Vec<&str> = name_order.iter().map(String::as_str).collect();
        let close = get_close_matches(q_low, &poss_refs, limit, 0.62);
        let mut out: Vec<ItemSuggestion> = close
            .into_iter()
            .filter_map(|c| name_map.get(&c).map(|s| (*s).clone()))
            .collect();
        let mut seen: HashSet<(String, String)> = out
            .iter()
            .map(|s| (s.kind.clone(), s.name.clone()))
            .collect();

        if out.len() < limit && !q_low.contains(' ') {
            let mut first_word_map: HashMap<String, Vec<&ItemSuggestion>> = HashMap::new();
            let mut fw_order: Vec<String> = Vec::new();
            for s in pool {
                let name_low = s.name.to_lowercase();
                if let Some(fw) = name_low.split_whitespace().next() {
                    if !first_word_map.contains_key(fw) {
                        fw_order.push(fw.to_string());
                    }
                    first_word_map.entry(fw.to_string()).or_default().push(*s);
                }
            }
            let fw_refs: Vec<&str> = fw_order.iter().map(String::as_str).collect();
            let fw_close = get_close_matches(q_low, &fw_refs, limit, 0.68);
            for fw in fw_close {
                if let Some(items) = first_word_map.get(&fw) {
                    for s in items {
                        let key = (s.kind.clone(), s.name.clone());
                        if seen.insert(key) {
                            out.push((*s).clone());
                            if out.len() >= limit {
                                return out;
                            }
                        }
                    }
                }
            }
        }
        out
    }

    pub fn best_typo_match(
        &self,
        query: &str,
        item_class: &str,
        rarity: &str,
    ) -> Option<ItemSuggestion> {
        let q = query.trim();
        if q.chars().count() < 3 || self.is_known_name(q) {
            return None;
        }
        let scoped: Vec<&ItemSuggestion> = self
            .all_items
            .iter()
            .filter(|s| self.matches_scope(s, item_class, rarity))
            .collect();
        let all_refs: Vec<&ItemSuggestion> = self.all_items.iter().collect();
        let pool = if scoped.is_empty() {
            &all_refs
        } else {
            &scoped
        };
        let q_low = q.to_lowercase();
        let mut hits = self.fuzzy_candidates(&q_low, pool, 3);
        if hits.is_empty() && scoped.len() < all_refs.len() && !scoped.is_empty() {
            hits = self.fuzzy_candidates(&q_low, &all_refs, 3);
        }
        hits.into_iter().next()
    }
}

/// Exact Python `difflib.get_close_matches` port using Ratcliff/Obershelp similarity.
pub(crate) fn get_close_matches(
    word: &str,
    possibilities: &[&str],
    n: usize,
    cutoff: f64,
) -> Vec<String> {
    if n == 0 || possibilities.is_empty() {
        return Vec::new();
    }
    let word_chars: Vec<char> = word.chars().collect();
    let mut scored: Vec<(f64, &str)> = Vec::new();

    for &cand in possibilities {
        let cand_chars: Vec<char> = cand.chars().collect();
        if real_quick_ratio(word_chars.len(), cand_chars.len()) < cutoff {
            continue;
        }
        let score = sequence_matcher_ratio(&word_chars, &cand_chars);
        if score >= cutoff {
            scored.push((score, cand));
        }
    }

    // Python `heapq.nlargest(n, result)` breaks ties by string descending.
    scored.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| b.1.cmp(a.1)));
    scored.truncate(n);
    scored.into_iter().map(|(_, s)| s.to_string()).collect()
}

fn real_quick_ratio(len_a: usize, len_b: usize) -> f64 {
    let total = len_a + len_b;
    if total == 0 {
        return 1.0;
    }
    (2.0 * len_a.min(len_b) as f64) / total as f64
}

/// Ratcliff/Obershelp similarity matching Python `difflib.SequenceMatcher(None, a, b).ratio()`.
fn sequence_matcher_ratio(a: &[char], b: &[char]) -> f64 {
    let total = a.len() + b.len();
    if total == 0 {
        return 1.0;
    }
    let mut matches = 0usize;
    let mut stack = vec![(0usize, a.len(), 0usize, b.len())];
    while let Some((alo, ahi, blo, bhi)) = stack.pop() {
        let (i, j, k) = find_longest_match(a, b, alo, ahi, blo, bhi);
        if k > 0 {
            matches += k;
            if alo < i && blo < j {
                stack.push((alo, i, blo, j));
            }
            if i + k < ahi && j + k < bhi {
                stack.push((i + k, ahi, j + k, bhi));
            }
        }
    }
    (2.0 * matches as f64) / total as f64
}

fn find_longest_match(
    a: &[char],
    b: &[char],
    alo: usize,
    ahi: usize,
    blo: usize,
    bhi: usize,
) -> (usize, usize, usize) {
    let mut b2j: HashMap<char, Vec<usize>> = HashMap::new();
    for (idx, &ch) in b.iter().enumerate().take(bhi).skip(blo) {
        b2j.entry(ch).or_default().push(idx);
    }

    let mut best_i = alo;
    let mut best_j = blo;
    let mut best_size = 0usize;
    let mut j2len: HashMap<usize, usize> = HashMap::new();

    for (i, &ch) in a.iter().enumerate().take(ahi).skip(alo) {
        let mut new_j2len: HashMap<usize, usize> = HashMap::new();
        if let Some(positions) = b2j.get(&ch) {
            for &j in positions {
                let k = j2len.get(&j.wrapping_sub(1)).copied().unwrap_or(0) + 1;
                new_j2len.insert(j, k);
                if k > best_size {
                    best_i = i + 1 - k;
                    best_j = j + 1 - k;
                    best_size = k;
                }
            }
        }
        j2len = new_j2len;
    }

    (best_i, best_j, best_size)
}

/// Format a float matching Python's `str(int(f)) if f.is_integer() else f"{f:g}"`.
pub(crate) fn fmt_num_py(val: f64) -> String {
    if !val.is_finite() {
        return val.to_string();
    }
    let normalized = if val == 0.0 { 0.0 } else { val };
    if normalized.fract() == 0.0 && normalized.abs() < 9.0e18 {
        return format!("{}", normalized as i64);
    }
    let abs = normalized.abs();
    if (1e-4..1e6).contains(&abs) {
        // Python `{:g}` uses 6 significant digits by default.
        let s = format!("{normalized:.6e}");
        let (mantissa, exp_str) = s.split_once('e').unwrap_or((&s, "0"));
        let exp: i32 = exp_str.parse().unwrap_or(0);
        let digits = mantissa.replace(['-', '.'], "");
        let sign = if normalized < 0.0 { "-" } else { "" };
        if exp >= 0 {
            let int_len = (exp + 1) as usize;
            let raw = if int_len >= digits.len() {
                format!("{sign}{digits}{}", "0".repeat(int_len - digits.len()))
            } else {
                let frac = digits[int_len..].trim_end_matches('0');
                if frac.is_empty() {
                    format!("{sign}{}", &digits[..int_len])
                } else {
                    format!("{sign}{}.{frac}", &digits[..int_len])
                }
            };
            raw
        } else {
            let zeros = (-exp - 1) as usize;
            let trimmed = digits.trim_end_matches('0');
            format!("{sign}0.{}{trimmed}", "0".repeat(zeros))
        }
    } else {
        // Wait: fallback for scientific notation matching `{:g}`.
        let prec_s = format!("{normalized:.5e}");
        let (mantissa, exp_str) = prec_s.split_once('e').unwrap_or((&prec_s, "0"));
        let exp: i32 = exp_str.parse().unwrap_or(0);
        let m_trim = if mantissa.contains('.') {
            mantissa.trim_end_matches('0').trim_end_matches('.')
        } else {
            mantissa
        };
        let exp_sign = if exp >= 0 { "+" } else { "-" };
        format!("{m_trim}e{exp_sign}{:02}", exp.abs())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fmt_num_py_matches_python_g() {
        assert_eq!(fmt_num_py(0.0), "0");
        assert_eq!(fmt_num_py(-0.0), "0");
        assert_eq!(fmt_num_py(7.0), "7");
        assert_eq!(fmt_num_py(6.2), "6.2");
        assert_eq!(fmt_num_py(6.24), "6.24");
        assert_eq!(fmt_num_py(299.7), "299.7");
        assert_eq!(fmt_num_py(12.5), "12.5");
        assert_eq!(fmt_num_py(0.0001), "0.0001");
        assert_eq!(fmt_num_py(0.00001), "1e-05");
        assert_eq!(fmt_num_py(1_234_567.0), "1234567");
    }

    #[test]
    fn sequence_matcher_ratio_matches_python() {
        let a: Vec<char> = "agnor".chars().collect();
        let b: Vec<char> = "agnar".chars().collect();
        assert!((sequence_matcher_ratio(&a, &b) - 0.8).abs() < 1e-12);
    }

    #[test]
    fn catalog_loads_counts_and_looks_up_agnar() {
        let sug = load_item_catalog_suggester(None);
        assert_eq!(sug.unique_count(), 525);
        assert_eq!(sug.base_count(), 2516);
        assert!(sug.is_known_name("Agnar"));
        assert!(sug.is_known_name("Agnar Runemastered Vampiric Longsword"));
        assert!(!sug.is_known_name("agnor"));
        let hit = sug
            .lookup("Agnar (Vampiric Longsword) [Unique · Two Hand Swords]")
            .unwrap();
        assert_eq!(hit.name, "Agnar");
        assert_eq!(hit.base_type, "Vampiric Longsword");
        assert_eq!(hit.item_class, "Two Hand Swords");
        assert_eq!(
            hit.display(),
            "Agnar (Vampiric Longsword) [Unique · Two Hand Swords]"
        );
    }
}

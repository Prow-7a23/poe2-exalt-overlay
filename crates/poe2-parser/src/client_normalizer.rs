//! Multi-language Path of Exile 2 (Ctrl+C / Ctrl+Alt+C) item text normalizer.
//!
//! Supported official PoE 2 client languages:
//! - `en` (English — pass-through)
//! - `tr`, `fr`, `de`, `pt`, `ru`, `th`, `tw`, `es`, `kr`, `jp` (lazy-loaded on demand)

use once_cell::sync::Lazy;
use poe2_core::data_loader::load_data_json_string;
use poe2_core::text::tr_lower;
use regex::{Captures, Regex, RegexBuilder};
use serde_json::Value;
use std::cmp::Reverse;
use std::collections::{HashMap, HashSet};
use std::path::Path;
use std::sync::{Arc, RwLock};

/// Supported official PoE 2 client language codes.
pub const SUPPORTED_CLIENT_LANGS: &[&str] = &[
    "en", "tr", "fr", "de", "pt", "ru", "th", "tw", "es", "kr", "jp",
];

/// Lightweight built-in marker map used before loading any full language dictionary JSON.
/// Preserves Python dict insertion order for deterministic detection parity.
const LANG_ITEM_CLASS_MARKERS: &[(&str, &[&str])] = &[
    ("tr", &["Eşya Sınıfı", "Öğe Sınıfı"]),
    ("fr", &["Classe d'objet"]),
    ("de", &["Gegenstandsklasse"]),
    ("pt", &["Classe do Item"]),
    ("ru", &["Класс предмета"]),
    ("th", &["ชนิดไอเทม", "ชนิดไอเท็ม"]),
    ("tw", &["物品種類"]),
    ("es", &["Clase de objeto"]),
    ("kr", &["아이템 종류"]),
    ("jp", &["アイテムクラス"]),
];

const COMMON_ORIGIN_TAGS: &[(&str, &str)] = &[
    ("augmented", "augmented"),
    ("implicit", "implicit"),
    ("rune", "rune"),
    ("enchant", "enchant"),
    ("fractured", "fractured"),
    ("desecrated", "desecrated"),
    ("crafted", "crafted"),
    ("augment", "augment"),
];

const COMMON_MOD_TAGS: &[(&str, &str)] = &[
    ("zırh", "Armour"),
    ("kaçınma", "Evasion"),
    ("enerji kalkanı", "Energy Shield"),
    ("rünik koruma", "Runic Ward"),
    ("elemental", "Elemental"),
    ("ateş", "Fire"),
    ("soğuk", "Cold"),
    ("yıldırım", "Lightning"),
    ("kaos", "Chaos"),
    ("direnç", "Resistance"),
    ("can", "Life"),
    ("mana", "Mana"),
    ("fiziksel", "Physical"),
    ("hasar", "Damage"),
    ("saldırı", "Attack"),
    ("büyü", "Caster"),
    ("hız", "Speed"),
    ("kritik", "Critical"),
    ("nitelik", "Attribute"),
    ("mücevher", "Jewel"),
    ("yetenek", "Skill"),
    ("değer", "Resource"),
    ("etki", "Effect"),
];

const FALLBACK_TR_MODS: &[(&str, &str)] = &[
    ("%# zırh artışı", "#% increased Armour"),
    ("soğuk direncine %+#", "+#% to Cold Resistance"),
    ("ateş direncine %+#", "+#% to Fire Resistance"),
    ("yıldırım direncine %+#", "+#% to Lightning Resistance"),
    ("kaos direncine %+#", "+#% to Chaos Resistance"),
];

static MOD_HEADER_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"^\{\s*(.+?)\s*\}$").unwrap());
static COLON_SPLIT_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"[:：]").unwrap());
static TRAILING_TAG_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"\s*[（(]([^()（）]+)[）)]\s*$").unwrap());
/// Matches a number with optional inline roll range: `74(68-79)`, `26(26-30)`, `12.5(10-15)`, `26`.
static NUM_WITH_ROLL_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(
        r"\d+(?:\.\d+)?(?:\s*[（(]\s*-?\d+(?:\.\d+)?\s*(?:[-–—−]\s*-?\d+(?:\.\d+)?)?\s*[）)])?",
    )
    .unwrap()
});
static WS_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+").unwrap());
static WS_BEFORE_PAREN_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\s+\(").unwrap());
static REVERSED_ATTR_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"\b(Str|Dex|Int)\s*:?\s*(\d+)\b").unwrap());
static LEVEL_NORM_RE: Lazy<Regex> = Lazy::new(|| Regex::new(r"\bLevel\s*:?\s*(\d+)").unwrap());

/// Parsed per-language client dictionary loaded lazily from `client_maps/{lang}.json`.
#[derive(Debug)]
pub struct ClientLangMap {
    pub lang: String,
    pub cjk: bool,
    pub item_class_markers: Vec<String>,
    pub item_class_headers: HashSet<String>,
    pub rarity_headers: HashSet<String>,
    pub headers: HashMap<String, String>,
    pub headers_low: HashMap<String, String>,
    pub rarities: HashMap<String, String>,
    pub flags: HashMap<String, String>,
    pub mod_headers: Vec<(String, String)>,
    pub origin_tags: HashMap<String, String>,
    pub req_tokens: Vec<(Regex, String)>,
    pub classes: HashMap<String, String>,
    pub classes_low: HashMap<String, String>,
    pub bases: HashMap<String, String>,
    pub bases_low: HashMap<String, String>,
    pub bases_sorted: Vec<(String, String)>,
    pub uniques: HashMap<String, String>,
    pub uniques_low: HashMap<String, String>,
    pub mods: HashMap<String, String>,
}

static CLIENT_MAP_CACHE: Lazy<RwLock<HashMap<String, Arc<ClientLangMap>>>> =
    Lazy::new(|| RwLock::new(HashMap::new()));

fn is_european_decimal_lang(lang: &str) -> bool {
    matches!(lang, "tr" | "de" | "fr" | "ru" | "es" | "pt")
}

/// Locale-aware lowercase helper (`tr` folds `İ -> i` and `I -> ı` via `poe2_core::text::tr_lower`).
pub fn lang_lower(text: &str, lang: &str) -> String {
    if lang == "tr" {
        tr_lower(text)
    } else {
        text.to_lowercase()
    }
}

/// Clears all lazily loaded non-English client language map caches.
pub fn reset_client_map_caches() {
    let mut guard = CLIENT_MAP_CACHE.write().unwrap_or_else(|e| e.into_inner());
    guard.clear();
}

/// Returns how many non-English client language maps are currently loaded in memory.
pub fn loaded_client_map_count() -> usize {
    let guard = CLIENT_MAP_CACHE.read().unwrap_or_else(|e| e.into_inner());
    guard.len()
}

fn json_str_map(raw: &Value, key: &str) -> HashMap<String, String> {
    let mut out = HashMap::new();
    if let Some(obj) = raw.get(key).and_then(Value::as_object) {
        for (k, v) in obj {
            out.insert(k.clone(), json_val_to_str(v));
        }
    }
    out
}

fn json_val_to_str(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Null => "None".to_string(),
        Value::Bool(true) => "True".to_string(),
        Value::Bool(false) => "False".to_string(),
        other => other.to_string(),
    }
}

fn default_markers_for(lang: &str) -> Vec<String> {
    for &(code, markers) in LANG_ITEM_CLASS_MARKERS {
        if code == lang {
            return markers.iter().map(|s| (*s).to_string()).collect();
        }
    }
    Vec::new()
}

fn build_client_lang_map(lang: &str, raw: &Value) -> ClientLangMap {
    let mut headers = HashMap::new();
    if let Some(obj) = raw.get("headers").and_then(Value::as_object) {
        for (k, v) in obj {
            let clean_k = k.trim().trim_end_matches(&[':', '：'][..]).trim();
            headers.insert(clean_k.to_string(), json_val_to_str(v));
        }
    }
    let headers_low: HashMap<String, String> = headers
        .iter()
        .map(|(k, v)| (lang_lower(k, lang), v.clone()))
        .collect();

    let rarities: HashMap<String, String> = json_str_map(raw, "rarities")
        .into_iter()
        .map(|(k, v)| (lang_lower(k.trim(), lang), v))
        .collect();

    let flags: HashMap<String, String> = json_str_map(raw, "flags")
        .into_iter()
        .map(|(k, v)| (lang_lower(k.trim(), lang), v))
        .collect();

    let mut mod_headers: Vec<(String, String)> =
        json_str_map(raw, "mod_headers").into_iter().collect();
    // Sort by Unicode scalar count descending to match Python `len(kv[0])`.
    mod_headers.sort_by(|a, b| {
        Reverse(a.0.chars().count())
            .cmp(&Reverse(b.0.chars().count()))
            .then_with(|| a.0.cmp(&b.0))
    });

    let mut origin_tags: HashMap<String, String> = COMMON_ORIGIN_TAGS
        .iter()
        .map(|(k, v)| ((*k).to_string(), (*v).to_string()))
        .collect();
    for (k, v) in json_str_map(raw, "origin_tags") {
        origin_tags.insert(lang_lower(k.trim(), lang), v);
    }

    let mut req_tokens = Vec::new();
    if let Some(arr) = raw.get("req_tokens").and_then(Value::as_array) {
        for entry in arr {
            if let Some(pair) = entry.as_array() {
                if pair.len() == 2 {
                    if let Some(pat) = pair[0].as_str() {
                        let repl = json_val_to_str(&pair[1]);
                        if let Ok(re) = RegexBuilder::new(pat).case_insensitive(true).build() {
                            req_tokens.push((re, repl));
                        }
                    }
                }
            }
        }
    }

    let classes = json_str_map(raw, "classes");
    let classes_low: HashMap<String, String> = classes
        .iter()
        .map(|(k, v)| (lang_lower(k, lang), v.clone()))
        .collect();

    let bases = json_str_map(raw, "bases");
    let bases_low: HashMap<String, String> = bases
        .iter()
        .map(|(k, v)| (lang_lower(k, lang), v.clone()))
        .collect();
    let mut bases_sorted: Vec<(String, String)> = bases_low
        .iter()
        .map(|(k, v)| (k.clone(), v.clone()))
        .collect();
    bases_sorted.sort_by(|a, b| {
        Reverse(a.0.chars().count())
            .cmp(&Reverse(b.0.chars().count()))
            .then_with(|| a.0.cmp(&b.0))
    });

    let uniques = json_str_map(raw, "uniques");
    let uniques_low: HashMap<String, String> = uniques
        .iter()
        .map(|(k, v)| (lang_lower(k, lang), v.clone()))
        .collect();

    let mut mods = HashMap::new();
    if lang == "tr" {
        for &(k, v) in FALLBACK_TR_MODS {
            mods.insert(k.to_string(), v.to_string());
        }
    }
    for (k, v) in json_str_map(raw, "mods") {
        mods.insert(lang_lower(&k, lang), v.clone());
        if lang == "tr" && k.is_ascii() {
            mods.insert(k.to_ascii_lowercase(), v);
        }
    }

    let item_class_markers: Vec<String> = raw
        .get("item_class_markers")
        .and_then(Value::as_array)
        .filter(|arr| !arr.is_empty())
        .map(|arr| {
            arr.iter()
                .filter_map(|v| v.as_str().map(str::to_string))
                .collect()
        })
        .unwrap_or_else(|| default_markers_for(lang));

    let item_class_headers: HashSet<String> = item_class_markers
        .iter()
        .map(|m| lang_lower(m, lang))
        .collect();

    let rarity_headers: HashSet<String> = headers
        .iter()
        .filter(|(_, v)| v.as_str() == "Rarity")
        .map(|(k, _)| lang_lower(k, lang))
        .collect();

    let cjk = raw
        .get("cjk")
        .and_then(Value::as_bool)
        .unwrap_or(matches!(lang, "tw" | "jp" | "th"));

    ClientLangMap {
        lang: lang.to_string(),
        cjk,
        item_class_markers,
        item_class_headers,
        rarity_headers,
        headers,
        headers_low,
        rarities,
        flags,
        mod_headers,
        origin_tags,
        req_tokens,
        classes,
        classes_low,
        bases,
        bases_low,
        bases_sorted,
        uniques,
        uniques_low,
        mods,
    }
}

fn read_lang_json(lang: &str, hot_data_dir: Option<&Path>) -> Value {
    let rel = format!("client_maps/{lang}.json");
    if let Ok(text) = load_data_json_string(&rel, hot_data_dir) {
        if let Ok(val @ Value::Object(_)) = serde_json::from_str::<Value>(&text) {
            return val;
        }
        return Value::Object(serde_json::Map::new());
    }
    if lang == "tr" {
        if let Ok(text) = load_data_json_string("tr_client_map.json", hot_data_dir) {
            if let Ok(val @ Value::Object(_)) = serde_json::from_str::<Value>(&text) {
                return val;
            }
        }
    }
    Value::Object(serde_json::Map::new())
}

/// Lazily loads and caches the dictionary for a specific client language.
/// English (`"en"`) never touches disk or inserts into the cache.
pub fn load_client_lang_map(lang: &str) -> Arc<ClientLangMap> {
    if lang == "en" {
        return Arc::new(build_client_lang_map("en", &Value::Null));
    }
    {
        let guard = CLIENT_MAP_CACHE.read().unwrap_or_else(|e| e.into_inner());
        if let Some(cached) = guard.get(lang) {
            return Arc::clone(cached);
        }
    }

    // Perform disk I/O and JSON parsing outside the cache lock.
    let raw = read_lang_json(lang, None);
    let built = Arc::new(build_client_lang_map(lang, &raw));

    let mut guard = CLIENT_MAP_CACHE.write().unwrap_or_else(|e| e.into_inner());
    Arc::clone(guard.entry(lang.to_string()).or_insert_with(|| built))
}

/// Loads a client language map from an explicit `hot_data_dir` (falling back to bundled data)
/// without polluting the default global cache.
pub fn load_client_lang_map_with_hot_dir(
    lang: &str,
    hot_data_dir: Option<&Path>,
) -> Arc<ClientLangMap> {
    if hot_data_dir.is_none() {
        return load_client_lang_map(lang);
    }
    if lang == "en" {
        return Arc::new(build_client_lang_map("en", &Value::Null));
    }
    let raw = read_lang_json(lang, hot_data_dir);
    Arc::new(build_client_lang_map(lang, &raw))
}

/// Splits text on `\r\n`, `\n`, or `\r` like Python `str.splitlines()` (for the PoE2 clipboard subset).
fn py_splitlines(text: &str) -> Vec<&str> {
    let mut lines = Vec::new();
    let bytes = text.as_bytes();
    let mut start = 0;
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'\r' {
            lines.push(&text[start..i]);
            if i + 1 < bytes.len() && bytes[i + 1] == b'\n' {
                i += 2;
            } else {
                i += 1;
            }
            start = i;
        } else if bytes[i] == b'\n' {
            lines.push(&text[start..i]);
            i += 1;
            start = i;
        } else {
            i += 1;
        }
    }
    if start < bytes.len() {
        lines.push(&text[start..]);
    }
    lines
}

/// Detects the PoE 2 client language of clipboard text without loading any JSON dictionary.
/// Returns `None` if the text does not look like a PoE 2 item.
pub fn detect_poe2_item_lang(text: &str) -> Option<&'static str> {
    if text.is_empty() {
        return None;
    }
    if text.contains("Item Class:") || text.contains("Item Class：") {
        return Some("en");
    }
    let head = py_splitlines(text)
        .into_iter()
        .take(6)
        .collect::<Vec<_>>()
        .join("\n");

    for &(lang, markers) in LANG_ITEM_CLASS_MARKERS {
        for &marker in markers {
            if head.contains(&format!("{marker}:")) || head.contains(&format!("{marker}：")) {
                return Some(lang);
            }
        }
    }
    for &(lang, markers) in LANG_ITEM_CLASS_MARKERS {
        for &marker in markers {
            if text.contains(&format!("{marker}:")) || text.contains(&format!("{marker}：")) {
                return Some(lang);
            }
        }
    }
    None
}

/// Returns `true` if `text` matches a PoE 2 item header in any supported client language.
pub fn is_poe2_item_text(text: &str) -> bool {
    detect_poe2_item_lang(text).is_some()
}

/// Replaces European decimal commas matching `(?<=\d),(?=\d{1,2}(?!\d))` without lookarounds.
/// Leaves thousands separators like `1,234` untouched while converting `1,5` -> `1.5` and `1,25%` -> `1.25%`.
pub(crate) fn replace_european_decimal_commas(input: &str) -> String {
    if !input.contains(',') {
        return input.to_string();
    }
    let bytes = input.as_bytes();
    let len = bytes.len();
    let mut out = String::with_capacity(len);
    let mut i = 0;
    while i < len {
        let b = bytes[i];
        if b == b',' && i > 0 && bytes[i - 1].is_ascii_digit() {
            let d1 = i + 1 < len && bytes[i + 1].is_ascii_digit();
            let d2 = d1 && i + 2 < len && bytes[i + 2].is_ascii_digit();
            let d3 = d2 && i + 3 < len && bytes[i + 3].is_ascii_digit();
            if d1 && !d3 {
                out.push('.');
                i += 1;
                continue;
            }
        }
        // Preserve full UTF-8 scalar sequence safely.
        let ch = input[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

/// Normalizes augmented/inline numeric formatting around roll ranges and fullwidth CJK digits/punctuation
/// without lookarounds.
pub fn normalize_augmented_numbers(input: &str) -> String {
    let norm = input
        .replace('\u{3000}', " ")
        .replace('％', "%")
        .replace('（', "(")
        .replace('）', ")")
        .replace('−', "-");
    let bytes = norm.as_bytes();
    let mut out = String::with_capacity(norm.len());
    let mut i = 0;
    while i < bytes.len() {
        let ch = norm[i..].chars().next().unwrap();
        if ch.is_whitespace() && i > 0 && bytes[i - 1].is_ascii_digit() {
            let mut j = i;
            while j < bytes.len() {
                let next_ch = norm[j..].chars().next().unwrap();
                if next_ch.is_whitespace() {
                    j += next_ch.len_utf8();
                } else {
                    break;
                }
            }
            if j < bytes.len() && bytes[j] == b'(' {
                // Only collapse whitespace before `(` when `(` starts a signed/numeric roll range.
                let mut k = j + 1;
                while k < bytes.len() && bytes[k].is_ascii_whitespace() {
                    k += 1;
                }
                if k < bytes.len() && bytes[k] == b'-' {
                    k += 1;
                }
                if k < bytes.len() && bytes[k].is_ascii_digit() {
                    i = j;
                    continue;
                }
            }
        }
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

fn split_kv(line: &str) -> Option<(&str, &str)> {
    let m = COLON_SPLIT_RE.find(line)?;
    Some((line[..m.start()].trim(), line[m.end()..].trim()))
}

fn translate_class(value: &str, data: &ClientLangMap) -> String {
    let cleaned = value.trim();
    if let Some(en) = data.classes.get(cleaned) {
        return en.clone();
    }
    data.classes_low
        .get(&lang_lower(cleaned, &data.lang))
        .cloned()
        .unwrap_or_else(|| cleaned.to_string())
}

fn translate_base_or_magic_name(line: &str, rarity: &str, data: &ClientLangMap) -> String {
    let cleaned = line.trim();
    let low = lang_lower(cleaned, &data.lang);
    if let Some(en) = data.bases_low.get(&low) {
        return en.clone();
    }
    if rarity == "Magic" {
        let min_len = if data.cjk { 2 } else { 4 };
        for (loc_base_low, en_base) in &data.bases_sorted {
            if loc_base_low.chars().count() < min_len {
                continue;
            }
            if low == *loc_base_low {
                return en_base.clone();
            }
            if data.cjk {
                if low.ends_with(loc_base_low.as_str()) {
                    return en_base.clone();
                }
            } else if low.ends_with(&format!(" {loc_base_low}")) {
                return en_base.clone();
            }
        }
    }
    cleaned.to_string()
}

fn lookup_mod_tag(tag: &str) -> Option<&'static str> {
    let folded = lang_lower(tag, "tr");
    COMMON_MOD_TAGS
        .iter()
        .find(|(k, _)| *k == folded)
        .map(|(_, v)| *v)
}

fn translate_mod_header(line: &str, data: &ClientLangMap) -> String {
    let Some(caps) = MOD_HEADER_RE.captures(line.trim()) else {
        return line.to_string();
    };
    let mut inner = caps[1]
        .replace('：', ":")
        .replace('（', "(")
        .replace('）', ")");
    for (loc_word, en_word) in &data.mod_headers {
        inner = inner.replace(loc_word.as_str(), en_word.as_str());
    }
    if data.lang == "tr" {
        for sep in [" — ", " - "] {
            if let Some((head, tail)) = inner.split_once(sep) {
                let mapped_tags: Vec<String> = tail
                    .split(',')
                    .map(|t| {
                        let trimmed = t.trim();
                        lookup_mod_tag(trimmed)
                            .map(str::to_string)
                            .unwrap_or_else(|| trimmed.to_string())
                    })
                    .collect();
                inner = format!("{head}{sep}{}", mapped_tags.join(", "));
                break;
            }
        }
    }
    format!("{{ {inner} }}")
}

fn translate_requirements(value: &str, data: &ClientLangMap) -> String {
    let mut out = value
        .replace('（', "(")
        .replace('）', ")")
        .replace('：', ":")
        .replace('、', ", ");
    for (re, repl) in &data.req_tokens {
        out = re.replace_all(&out, repl.as_str()).into_owned();
    }
    out = REVERSED_ATTR_RE.replace_all(&out, "${2} ${1}").into_owned();
    out = LEVEL_NORM_RE.replace_all(&out, "Level ${1}").into_owned();
    WS_RE.replace_all(&out, " ").trim().to_string()
}

fn apply_template_values(en_tpl: &str, values: &[String]) -> String {
    let mut out = String::with_capacity(en_tpl.len() + values.len() * 4);
    let mut idx = 0usize;
    for ch in en_tpl.chars() {
        if ch == '#' && idx < values.len() {
            out.push_str(&values[idx]);
            idx += 1;
        } else {
            out.push(ch);
        }
    }
    out
}

fn translate_stat_line(line: &str, data: &ClientLangMap) -> String {
    let stripped = line.trim();
    if stripped.is_empty() {
        return line.to_string();
    }

    let mut tag_suffix = String::new();
    let mut body = stripped;
    if let Some(caps) = TRAILING_TAG_RE.captures(stripped) {
        let full = caps.get(0).unwrap();
        let raw_tag = caps[1].trim();
        if let Some(mapped_tag) = data.origin_tags.get(&lang_lower(raw_tag, &data.lang)) {
            tag_suffix = format!(" ({mapped_tag})");
            body = stripped[..full.start()].trim();
        }
    }

    let mut norm_body = body.replace('\u{3000}', " ").replace('％', "%");
    if is_european_decimal_lang(&data.lang) {
        norm_body = replace_european_decimal_commas(&norm_body);
    }

    let mut values: Vec<String> = Vec::new();
    let tpl = NUM_WITH_ROLL_RE
        .replace_all(&norm_body, |caps: &Captures<'_>| {
            let raw_v = caps[0]
                .replace('（', "(")
                .replace('）', ")")
                .replace('−', "-");
            let raw_v = WS_BEFORE_PAREN_RE.replace_all(&raw_v, "(").into_owned();
            values.push(raw_v);
            "#"
        })
        .into_owned();

    let tpl_norm = WS_RE.replace_all(&tpl, " ").trim().to_string();
    let key = lang_lower(&tpl_norm, &data.lang);

    let mut en_tpl: Option<&str> = data.mods.get(&key).map(String::as_str);
    if en_tpl.is_none() && data.lang == "tr" && tpl_norm.is_ascii() {
        en_tpl = data
            .mods
            .get(&tpl_norm.to_ascii_lowercase())
            .map(String::as_str);
    }
    if en_tpl.is_none() {
        let mut candidates = vec![
            key.replace("+%", "%+").replace("-%", "%-"),
            key.replace("%+", "+%").replace("%-", "-%"),
            key.replace("+%#", "+#%").replace("-%#", "-#%"),
            key.replace("%+#", "%#").replace("%-#", "%#"),
            key.replace("%+#", "+%#").replace("%-#", "-%#"),
            key.replace("+#", "#").replace("-#", "#"),
            key.replace("#%", "# %"),
            key.replace("%# ", "#% "),
        ];
        if let Some(rest) = key.strip_prefix('+') {
            candidates.push(rest.to_string());
        }
        for ck in candidates {
            if let Some(found) = data.mods.get(&ck) {
                en_tpl = Some(found.as_str());
                if key.starts_with('-')
                    && !found.starts_with('-')
                    && !values.is_empty()
                    && !values[0].starts_with('-')
                {
                    values[0] = format!("-{}", values[0]);
                }
                break;
            }
        }
    }

    let Some(tpl_str) = en_tpl else {
        return if !tag_suffix.is_empty() {
            format!("{body}{tag_suffix}")
        } else {
            line.to_string()
        };
    };

    let rendered = apply_template_values(tpl_str, &values);
    format!("{rendered}{tag_suffix}")
}

fn normalize_property_or_line(line: &str, data: &ClientLangMap) -> String {
    let stripped = line.trim();
    let low = lang_lower(stripped, &data.lang);
    if let Some(flag) = data.flags.get(&low) {
        return flag.clone();
    }

    if stripped.starts_with('{') && stripped.ends_with('}') {
        return translate_mod_header(stripped, data);
    }

    if let Some((key_clean, raw_val)) = split_kv(stripped) {
        let en_key = data
            .headers
            .get(key_clean)
            .or_else(|| data.headers_low.get(&lang_lower(key_clean, &data.lang)))
            .or_else(|| {
                if data.lang == "tr" && key_clean.is_ascii() {
                    data.headers_low.get(&key_clean.to_ascii_lowercase())
                } else {
                    None
                }
            });
        if let Some(en_key) = en_key {
            if en_key == "Requirements" {
                let en_val = translate_requirements(raw_val, data);
                return if !en_val.is_empty() {
                    format!("Requirements: {en_val}")
                } else {
                    "Requirements:".to_string()
                };
            }
            let mut en_val = raw_val
                .replace('％', "%")
                .replace('（', "(")
                .replace('）', ")");
            if let Some(caps) = TRAILING_TAG_RE.captures(&en_val) {
                let full = caps.get(0).unwrap();
                let raw_tag = caps[1].trim();
                if let Some(mapped_tag) = data.origin_tags.get(&lang_lower(raw_tag, &data.lang)) {
                    let prefix = en_val[..full.start()].trim();
                    en_val = format!("{prefix} ({mapped_tag})");
                }
            }
            return format!("{en_key}: {en_val}");
        }
    }

    translate_stat_line(stripped, data)
}

/// Normalizes PoE 2 clipboard text from any supported client language into English.
/// English and unrecognized inputs are returned unchanged.
pub fn normalize_poe2_clipboard_text(raw_text: &str) -> String {
    normalize_poe2_clipboard_text_with_hot_dir(raw_text, None)
}

/// Same as [`normalize_poe2_clipboard_text`], optionally preferring `hot_data_dir` for client maps.
pub fn normalize_poe2_clipboard_text_with_hot_dir(
    raw_text: &str,
    hot_data_dir: Option<&Path>,
) -> String {
    if raw_text.is_empty() {
        return String::new();
    }
    let normalized = raw_text
        .replace("\r\n", "\n")
        .replace('\r', "\n")
        .trim()
        .to_string();
    let Some(lang) = detect_poe2_item_lang(&normalized) else {
        return raw_text.to_string();
    };
    if lang == "en" {
        return raw_text.to_string();
    }

    let data = load_client_lang_map_with_hot_dir(lang, hot_data_dir);
    let mut out_blocks: Vec<String> = Vec::new();
    let mut rarity = "Normal".to_string();

    for (b_idx, block) in normalized.split("--------").enumerate() {
        let lines: Vec<&str> = block
            .split('\n')
            .map(str::trim)
            .filter(|ln| !ln.is_empty())
            .collect();
        if lines.is_empty() {
            continue;
        }

        if b_idx == 0 {
            let mut out_lines: Vec<String> = Vec::new();
            let mut header_name_lines: Vec<&str> = Vec::new();
            for ln in lines {
                if let Some((k_clean, v_clean)) = split_kv(ln) {
                    let k_low = lang_lower(k_clean, lang);
                    if data.item_class_headers.contains(&k_low) {
                        out_lines.push(format!("Item Class: {}", translate_class(v_clean, &data)));
                        continue;
                    }
                    if data.rarity_headers.contains(&k_low) {
                        rarity = data
                            .rarities
                            .get(&lang_lower(v_clean, lang))
                            .cloned()
                            .unwrap_or_else(|| v_clean.to_string());
                        out_lines.push(format!("Rarity: {rarity}"));
                        continue;
                    }
                }
                header_name_lines.push(ln);
            }

            if rarity == "Unique" && header_name_lines.len() >= 2 {
                let uniq_loc = header_name_lines[0];
                let base_loc = header_name_lines[1];
                let uniq_en = data
                    .uniques_low
                    .get(&lang_lower(uniq_loc, lang))
                    .cloned()
                    .unwrap_or_else(|| uniq_loc.to_string());
                out_lines.push(uniq_en);
                out_lines.push(translate_base_or_magic_name(base_loc, &rarity, &data));
            } else if rarity == "Rare" && header_name_lines.len() >= 2 {
                out_lines.push(header_name_lines[0].to_string());
                out_lines.push(translate_base_or_magic_name(
                    header_name_lines[1],
                    &rarity,
                    &data,
                ));
            } else {
                for nl in header_name_lines {
                    out_lines.push(translate_base_or_magic_name(nl, &rarity, &data));
                }
            }
            out_blocks.push(out_lines.join("\n"));
        } else {
            let mut out_lines: Vec<String> = Vec::new();
            let mut in_requirements_block = false;
            for ln in lines {
                if in_requirements_block {
                    out_lines.push(translate_requirements(ln, &data));
                    continue;
                }
                let norm_ln = normalize_property_or_line(ln, &data);
                if norm_ln == "Requirements:" || norm_ln.starts_with("Requirements: ") {
                    in_requirements_block = true;
                }
                out_lines.push(norm_ln);
            }
            out_blocks.push(out_lines.join("\n"));
        }
    }

    out_blocks.join("\n--------\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn european_decimal_commas_rewrite_without_lookarounds() {
        assert_eq!(replace_european_decimal_commas("1,5"), "1.5");
        assert_eq!(replace_european_decimal_commas("1,25%"), "1.25%");
        assert_eq!(replace_european_decimal_commas("1,234"), "1,234");
        assert_eq!(replace_european_decimal_commas("1,2,3"), "1.2.3");
        assert_eq!(replace_european_decimal_commas("a,5"), "a,5");
        assert_eq!(
            replace_european_decimal_commas("12,05 (10,5-15)"),
            "12.05 (10.5-15)"
        );
    }

    #[test]
    fn augmented_number_normalization_handles_cjk_and_spacing() {
        assert_eq!(
            normalize_augmented_numbers("７４".replace('７', "7").replace('４', "4").as_str()),
            "74"
        );
        assert_eq!(normalize_augmented_numbers("74 （68−79）％"), "74(68-79)%");
        assert_eq!(
            normalize_augmented_numbers("Adds 10 (5-15) Fire"),
            "Adds 10(5-15) Fire"
        );
        assert_eq!(
            normalize_augmented_numbers("10 (implicit)"),
            "10 (implicit)"
        );
    }

    #[test]
    fn detect_lang_recognizes_all_11_and_respects_colon_rule() {
        assert_eq!(detect_poe2_item_lang("Item Class: Bows"), Some("en"));
        assert_eq!(detect_poe2_item_lang("Eşya Sınıfı: Yay"), Some("tr"));
        assert_eq!(detect_poe2_item_lang("Classe d'objet: Arcs"), Some("fr"));
        assert_eq!(detect_poe2_item_lang("Classe d'objet : Arcs"), None);
        assert_eq!(
            detect_poe2_item_lang("Gegenstandsklasse: Bögen"),
            Some("de")
        );
        assert_eq!(detect_poe2_item_lang("Classe do Item: Arcos"), Some("pt"));
        assert_eq!(detect_poe2_item_lang("Класс предмета: Луки"), Some("ru"));
        assert_eq!(detect_poe2_item_lang("ชนิดไอเทม: ธนู"), Some("th"));
        assert_eq!(detect_poe2_item_lang("物品種類: 弓"), Some("tw"));
        assert_eq!(detect_poe2_item_lang("Clase de objeto: Arcos"), Some("es"));
        assert_eq!(detect_poe2_item_lang("아이템 종류: 활"), Some("kr"));
        assert_eq!(detect_poe2_item_lang("アイテムクラス：弓"), Some("jp"));
        assert_eq!(detect_poe2_item_lang("Hello world"), None);
    }
}

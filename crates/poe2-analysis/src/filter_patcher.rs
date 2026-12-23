//! Pure PoE 2 loot filter (`.filter`) safe patcher with backup & atomic write.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/filter_patcher.py`.
//! - Strips any previous `# BEGIN POE2-EXALT-OVERLAY` ... `# END POE2-EXALT-OVERLAY` block
//!   so re-patching is idempotent.
//! - Creates a `.bak` backup when overwriting an existing output file, and writes atomically
//!   via `poe2_core::data_loader::atomic_write_text`.

use crate::build_profile::BUILD_PRESETS;
use once_cell::sync::Lazy;
use poe2_core::data_loader::atomic_write_text;
use poe2_core::models::{CurrencyRates, EconomyQuote};
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::io;
use std::path::{Path, PathBuf};

pub const BEGIN_MARKER: &str = "# BEGIN POE2-EXALT-OVERLAY";
pub const END_MARKER: &str = "# END POE2-EXALT-OVERLAY";
pub const DEFAULT_OUTPUT_SUFFIX: &str = "_PoE2Exalt";
const MAX_BASETYPES_PER_BLOCK: usize = 12;

static PATCH_BLOCK_RE: Lazy<Regex> = Lazy::new(|| {
    let begin = regex::escape(BEGIN_MARKER);
    let end = regex::escape(END_MARKER);
    Regex::new(&format!(
        r"(?ms)^[ \t]*{begin}[^\n]*\n.*?^[ \t]*{end}[^\n]*\n?"
    ))
    .expect("valid PATCH_BLOCK_RE")
});

static CURRENCY_CATEGORIES: Lazy<HashSet<&'static str>> =
    Lazy::new(|| ["Currency", "Stackable Currency"].into_iter().collect());
static OMEN_CATEGORIES: Lazy<HashSet<&'static str>> =
    Lazy::new(|| ["Ritual", "Omen", "Omens"].into_iter().collect());
static SOCKETABLE_CATEGORIES: Lazy<HashSet<&'static str>> = Lazy::new(|| {
    ["Runes", "Rune", "SoulCores", "Soul Cores", "SoulCore"]
        .into_iter()
        .collect()
});
static OTHER_EXCHANGE_CATEGORIES: Lazy<HashSet<&'static str>> = Lazy::new(|| {
    [
        "Essences",
        "Fragments",
        "Breach",
        "Delirium",
        "Abyss",
        "Forgemarks",
    ]
    .into_iter()
    .collect()
});

/// Safe PoE 2 item classes mapped to each `BUILD_PRESETS` key.
pub fn get_build_base_classes(preset_key: &str) -> &'static [&'static str] {
    match normalize_preset_key(preset_key) {
        "deadeye_lightning" => &["Bows", "Quivers"],
        "titan_slam" => &["Two Hand Maces", "One Hand Maces", "Body Armours"],
        "witch_minions" => &["Sceptres", "Foci"],
        "stormweaver_es" => &["Wands", "Foci", "Staves"],
        "invoker_crit" => &["Quarterstaves"],
        _ => &[],
    }
}

/// Return a known `BUILD_PRESETS` key, falling back to `"custom"`.
pub fn normalize_preset_key(preset_key: &str) -> &'static str {
    let key = preset_key.trim().to_lowercase();
    match key.as_str() {
        "deadeye_lightning" if BUILD_PRESETS.contains_key("deadeye_lightning") => {
            "deadeye_lightning"
        }
        "titan_slam" if BUILD_PRESETS.contains_key("titan_slam") => "titan_slam",
        "witch_minions" if BUILD_PRESETS.contains_key("witch_minions") => "witch_minions",
        "stormweaver_es" if BUILD_PRESETS.contains_key("stormweaver_es") => "stormweaver_es",
        "invoker_crit" if BUILD_PRESETS.contains_key("invoker_crit") => "invoker_crit",
        _ => "custom",
    }
}

/// Summary counts for a generated `.filter` patch block.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PatchStats {
    pub s_tier_count: usize,
    pub a_tier_count: usize,
    pub build_base_count: usize,
    pub preset_key: String,
    pub s_threshold_ex: f64,
    pub a_threshold_ex: f64,
}

fn sanitize_filter_token(value: &str) -> String {
    let cleaned = value
        .replace('"', "")
        .replace(['\r', '\n'], " ")
        .replace('#', "");
    cleaned.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn quote_list(values: &[&str]) -> String {
    values
        .iter()
        .map(|v| sanitize_filter_token(v))
        .filter(|s| !s.is_empty())
        .map(|s| format!("\"{s}\""))
        .collect::<Vec<_>>()
        .join(" ")
}

fn quote_list_strings(values: &[String]) -> String {
    let refs: Vec<&str> = values.iter().map(String::as_str).collect();
    quote_list(&refs)
}

fn is_eligible_quote(quote: &EconomyQuote) -> bool {
    let cat = quote.category.as_str();
    if CURRENCY_CATEGORIES.contains(cat)
        || OMEN_CATEGORIES.contains(cat)
        || SOCKETABLE_CATEGORIES.contains(cat)
        || OTHER_EXCHANGE_CATEGORIES.contains(cat)
    {
        return true;
    }
    let name_low = quote.name.to_lowercase();
    let base_low = quote.base_type.to_lowercase();
    name_low.contains("omen of ")
        || name_low.contains("soul core of ")
        || base_low.contains("soul core of ")
        || name_low.contains(" rune")
        || base_low.contains(" rune")
}

fn quote_filter_name(quote: &EconomyQuote) -> String {
    let name = sanitize_filter_token(&quote.name);
    let base = sanitize_filter_token(&quote.base_type);
    if !base.is_empty() && quote.category.starts_with("Unique") {
        base
    } else if !name.is_empty() {
        name
    } else {
        base
    }
}

fn quote_group_key(category: &str) -> &'static str {
    if CURRENCY_CATEGORIES.contains(category) {
        "currency"
    } else if OMEN_CATEGORIES.contains(category) {
        "omen"
    } else if SOCKETABLE_CATEGORIES.contains(category) {
        "socketable"
    } else {
        "other"
    }
}

fn group_heading_and_class(group_key: &str) -> (&'static str, Option<&'static str>) {
    match group_key {
        "currency" => ("Currency", Some("Stackable Currency")),
        "omen" => ("Omens", Some("Omen")),
        "socketable" => ("Runes & Soul Cores", None),
        _ => ("High-Value Exchange", None),
    }
}

fn resolve_exalted_value(quote: &EconomyQuote, ex_per_div: f64) -> f64 {
    if quote.exalted_value > 0.0 {
        return quote.exalted_value;
    }
    if quote.divine_value > 0.0 && ex_per_div > 0.0 {
        return quote.divine_value * ex_per_div;
    }
    0.0
}

type TierGroups = HashMap<&'static str, Vec<String>>;

fn classify_quotes(
    quotes: &[EconomyQuote],
    rates: Option<&CurrencyRates>,
    high_div: f64,
    mid_ex: f64,
) -> (TierGroups, TierGroups, f64, f64) {
    let ex_per_div = rates
        .map(|r| r.exalted_per_divine)
        .filter(|&v| v > 0.0)
        .unwrap_or(0.0);
    let safe_high_div = high_div.max(0.0);
    let safe_mid_ex = mid_ex.max(0.0);
    let s_threshold_ex = if ex_per_div > 0.0 {
        safe_high_div * ex_per_div
    } else {
        0.0
    };

    let mut best_by_name: HashMap<String, (&'static str, &'static str, f64)> = HashMap::new();
    for quote in quotes {
        if !is_eligible_quote(quote) {
            continue;
        }
        let item_name = quote_filter_name(quote);
        if item_name.is_empty() {
            continue;
        }
        let ex_val = resolve_exalted_value(quote, ex_per_div);
        let div_val = quote.divine_value;

        let is_s_tier = if s_threshold_ex > 0.0 {
            ex_val >= s_threshold_ex
        } else {
            safe_high_div > 0.0 && div_val >= safe_high_div
        };

        let tier = if is_s_tier {
            "S"
        } else if safe_mid_ex > 0.0 && ex_val >= safe_mid_ex {
            "A"
        } else {
            continue;
        };

        let mut group_key = quote_group_key(&quote.category);
        if group_key == "other" {
            let low = item_name.to_lowercase();
            if low.contains("omen of ") {
                group_key = "omen";
            } else if low.contains("soul core of ") || low.ends_with(" rune") {
                group_key = "socketable";
            }
        }

        match best_by_name.get(&item_name).copied() {
            None => {
                best_by_name.insert(item_name, (tier, group_key, ex_val));
            }
            Some((prev_tier, _prev_grp, prev_ex)) => {
                if (tier == "S" && prev_tier != "S") || (tier == prev_tier && ex_val > prev_ex) {
                    best_by_name.insert(item_name, (tier, group_key, ex_val));
                }
            }
        }
    }

    let mut s_groups: TierGroups = ["currency", "omen", "socketable", "other"]
        .into_iter()
        .map(|k| (k, Vec::new()))
        .collect();
    let mut a_groups: TierGroups = ["currency", "omen", "socketable", "other"]
        .into_iter()
        .map(|k| (k, Vec::new()))
        .collect();

    for (item_name, (tier, group_key, _)) in best_by_name {
        if tier == "S" {
            s_groups.entry(group_key).or_default().push(item_name);
        } else {
            a_groups.entry(group_key).or_default().push(item_name);
        }
    }

    for v in s_groups.values_mut() {
        v.sort();
    }
    for v in a_groups.values_mut() {
        v.sort();
    }

    (s_groups, a_groups, s_threshold_ex, safe_mid_ex)
}

fn format_tier_block(
    tier_label: &str,
    group_label: &str,
    filter_class: Option<&str>,
    names: &[String],
    styles: &[&str],
) -> Vec<String> {
    let mut lines = vec![format!("Show # POE2-EXALT {tier_label} {group_label}")];
    if let Some(cls) = filter_class {
        lines.push(format!("    Class == \"{}\"", sanitize_filter_token(cls)));
    }
    lines.push(format!("    BaseType == {}", quote_list_strings(names)));
    for s in styles {
        lines.push(format!("    {s}"));
    }
    lines
}

/// Compute S-tier, A-tier, and build-base rule counts without formatting.
pub fn compute_patch_stats(
    quotes: &[EconomyQuote],
    rates: Option<&CurrencyRates>,
    preset_key: &str,
    high_div: f64,
    mid_ex: f64,
    include_build_bases: bool,
) -> PatchStats {
    let norm_preset = normalize_preset_key(preset_key);
    let (s_groups, a_groups, s_thr, a_thr) = classify_quotes(quotes, rates, high_div, mid_ex);
    let bases = if include_build_bases {
        get_build_base_classes(norm_preset)
    } else {
        &[]
    };
    PatchStats {
        s_tier_count: s_groups.values().map(Vec::len).sum(),
        a_tier_count: a_groups.values().map(Vec::len).sum(),
        build_base_count: bases.len(),
        preset_key: norm_preset.to_string(),
        s_threshold_ex: s_thr,
        a_threshold_ex: a_thr,
    }
}

/// Build an idempotent, valid PoE 2 `.filter` overlay patch block.
pub fn build_filter_patch_block(
    quotes: &[EconomyQuote],
    rates: Option<&CurrencyRates>,
    preset_key: &str,
    high_div: f64,
    mid_ex: f64,
    include_build_bases: bool,
) -> String {
    let norm_preset = normalize_preset_key(preset_key);
    let (s_groups, a_groups, s_thr, a_thr) = classify_quotes(quotes, rates, high_div, mid_ex);

    let s_styles = [
        "SetFontSize 45",
        "SetTextColor 255 255 255 255",
        "SetBorderColor 255 224 128 255",
        "SetBackgroundColor 140 24 24 245",
        "PlayAlertSound 6 300",
        "MinimapIcon 0 Red Star",
        "PlayEffect Red",
    ];
    let a_styles = [
        "SetFontSize 40",
        "SetTextColor 255 236 168 255",
        "SetBorderColor 243 202 99 255",
        "SetBackgroundColor 42 30 12 240",
        "PlayAlertSound 2 220",
        "MinimapIcon 1 Yellow Circle",
        "PlayEffect Yellow",
    ];

    let ex_div_note = if s_thr > 0.0 {
        format!("{s_thr:.0} Ex")
    } else {
        "div-rate N/A".to_string()
    };
    let mut lines = vec![
        BEGIN_MARKER.to_string(),
        format!(
            "# Generated by PoE2 Exalt Overlay | Preset: {norm_preset} | S >= {:.2} Div ({ex_div_note}) | A >= {a_thr:.1} Ex",
            high_div.max(0.0)
        ),
        String::new(),
    ];

    let group_order = ["currency", "omen", "socketable", "other"];
    let mut has_rules = false;

    for group_key in group_order {
        let Some(names) = s_groups.get(group_key) else {
            continue;
        };
        if names.is_empty() {
            continue;
        }
        let (group_label, filter_class) = group_heading_and_class(group_key);
        for chunk in names.chunks(MAX_BASETYPES_PER_BLOCK) {
            lines.extend(format_tier_block(
                "S-Tier",
                group_label,
                filter_class,
                chunk,
                &s_styles,
            ));
            lines.push(String::new());
            has_rules = true;
        }
    }

    for group_key in group_order {
        let Some(names) = a_groups.get(group_key) else {
            continue;
        };
        if names.is_empty() {
            continue;
        }
        let (group_label, filter_class) = group_heading_and_class(group_key);
        for chunk in names.chunks(MAX_BASETYPES_PER_BLOCK) {
            lines.extend(format_tier_block(
                "A-Tier",
                group_label,
                filter_class,
                chunk,
                &a_styles,
            ));
            lines.push(String::new());
            has_rules = true;
        }
    }

    if include_build_bases {
        let base_classes = get_build_base_classes(norm_preset);
        if !base_classes.is_empty() {
            lines.push(format!(
                "Show # POE2-EXALT Build Base Highlight ({norm_preset})"
            ));
            lines.push("    Rarity <= Rare".to_string());
            lines.push("    AreaLevel >= 65".to_string());
            lines.push(format!("    Class == {}", quote_list(base_classes)));
            lines.push("    SetFontSize 36".to_string());
            lines.push("    SetTextColor 224 242 254 255".to_string());
            lines.push("    SetBorderColor 96 165 250 255".to_string());
            lines.push("    SetBackgroundColor 18 32 48 225".to_string());
            lines.push("    MinimapIcon 2 Blue Diamond".to_string());
            lines.push(String::new());
            has_rules = true;
        }
    }

    if !has_rules {
        lines.push(
            "# No items met the configured thresholds (adjust S/A thresholds or preset)."
                .to_string(),
        );
        lines.push(String::new());
    }

    lines.push(END_MARKER.to_string());
    let mut out = lines.join("\n");
    out.push('\n');
    out
}

/// Remove any existing `POE2-EXALT-OVERLAY` patch blocks from filter text.
pub fn strip_patch_block(content: &str) -> String {
    if content.is_empty() {
        return String::new();
    }
    let normalized = content.replace("\r\n", "\n").replace('\r', "\n");
    let stripped = PATCH_BLOCK_RE.replace_all(&normalized, "");
    stripped.trim_start_matches('\n').to_string()
}

/// Compute a safe non-overwriting output path next to `source_path`.
pub fn default_output_path(source_path: &Path) -> PathBuf {
    let stem = source_path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("filter");
    let ext = source_path
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("filter");
    let new_stem = if stem.ends_with(DEFAULT_OUTPUT_SUFFIX) {
        format!("{stem}_Safe")
    } else {
        format!("{stem}{DEFAULT_OUTPUT_SUFFIX}")
    };
    source_path.with_file_name(format!("{new_stem}.{ext}"))
}

fn backup_path_for(target: &Path) -> PathBuf {
    let mut os = target.as_os_str().to_os_string();
    os.push(".bak");
    PathBuf::from(os)
}

fn paths_refer_to_same_file(source: &Path, output: &Path) -> bool {
    if let (Ok(sc), Ok(oc)) = (std::fs::canonicalize(source), std::fs::canonicalize(output)) {
        if sc == oc {
            return true;
        }
    }
    source == output
}

fn compose_patched_filter(raw_source: &str, patch_block: &str) -> String {
    let without_bom = raw_source.strip_prefix('\u{feff}').unwrap_or(raw_source);
    let body = strip_patch_block(without_bom);

    let normalized_block = patch_block.replace("\r\n", "\n").replace('\r', "\n");
    let mut block_clean = normalized_block.trim_matches('\n').to_string();
    if !block_clean.is_empty() {
        if !block_clean.contains(BEGIN_MARKER) {
            block_clean = format!("{BEGIN_MARKER}\n{block_clean}\n{END_MARKER}");
        }
        if !body.is_empty() {
            format!("{block_clean}\n\n{body}")
        } else {
            format!("{block_clean}\n")
        }
    } else {
        body
    }
}

/// Read `source_path`, replace any prior overlay block, back up `output_path` to `.bak`
/// if it already exists, and write `output_path` atomically.
///
/// Mirrors v1.47.0 safety by rejecting `source_path == output_path`.
pub fn patch_filter_file(
    source_path: &Path,
    output_path: &Path,
    patch_block: &str,
) -> io::Result<PathBuf> {
    if !source_path.exists() {
        return Err(io::Error::new(
            io::ErrorKind::NotFound,
            format!("Source filter file not found: {}", source_path.display()),
        ));
    }
    if source_path.is_dir() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            format!(
                "Source path is a directory, not a .filter file: {}",
                source_path.display()
            ),
        ));
    }
    if output_path.exists() && output_path.is_dir() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            format!(
                "Output path is a directory, not a .filter file: {}",
                output_path.display()
            ),
        ));
    }
    if paths_refer_to_same_file(source_path, output_path) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "Output path cannot be the same as the source .filter file.",
        ));
    }

    let raw_source = std::fs::read_to_string(source_path)?;
    let merged = compose_patched_filter(&raw_source, patch_block);

    if output_path.exists() {
        let bak = backup_path_for(output_path);
        std::fs::copy(output_path, bak)?;
    }

    atomic_write_text(output_path, &merged)?;
    Ok(output_path.to_path_buf())
}

/// Create a `<target>.bak` backup and atomically patch a `.filter` file in place.
pub fn patch_filter_file_in_place(target_path: &Path, patch_block: &str) -> io::Result<PathBuf> {
    if !target_path.exists() {
        return Err(io::Error::new(
            io::ErrorKind::NotFound,
            format!("Filter file not found: {}", target_path.display()),
        ));
    }
    if target_path.is_dir() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            format!(
                "Target path is a directory, not a .filter file: {}",
                target_path.display()
            ),
        ));
    }
    let raw_source = std::fs::read_to_string(target_path)?;
    let merged = compose_patched_filter(&raw_source, patch_block);
    let bak = backup_path_for(target_path);
    std::fs::copy(target_path, &bak)?;
    atomic_write_text(target_path, &merged)?;
    Ok(bak)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn patches_atomically_and_creates_bak() {
        let dir = tempfile::tempdir().unwrap();
        let src = dir.path().join("base.filter");
        let out = default_output_path(&src);
        std::fs::write(&src, "Show\n    BaseType \"Gold\"\n").unwrap();

        let block = build_filter_patch_block(&[], None, "deadeye_lightning", 1.0, 20.0, true);
        patch_filter_file(&src, &out, &block).unwrap();
        assert!(out.exists());
        assert!(!backup_path_for(&out).exists());

        // Re-patching existing output creates .bak and remains idempotent.
        patch_filter_file(&src, &out, &block).unwrap();
        assert!(backup_path_for(&out).exists());
        let content = std::fs::read_to_string(&out).unwrap();
        assert_eq!(content.matches(BEGIN_MARKER).count(), 1);
        assert_eq!(content.matches(END_MARKER).count(), 1);

        // Rejects identical source & output.
        assert!(patch_filter_file(&src, &src, &block).is_err());

        // In-place helper creates .bak and updates atomically.
        let bak = patch_filter_file_in_place(&src, &block).unwrap();
        assert!(bak.exists());
        assert_eq!(
            std::fs::read_to_string(&bak).unwrap(),
            "Show\n    BaseType \"Gold\"\n"
        );
    }
}

//! Item quality grading (`S`/`A`/`B`/`C`/`TRASH`), Hero Mod detection, Divine ROI,
//! and D4-style equipped delta comparison.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/item_grader.py`.

use crate::craft_advisor::{classify_item_category, infer_affix_side};
use crate::upgrade_finder::{composite_power_score, extract_item_metrics};
use poe2_core::i18n::{t, t_args};
use poe2_core::models::{CurrencyRates, ItemMod, ModOrigin, ParsedItem, TradeFilterRow};
use poe2_core::text::round_py;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;

const JEWELLERY_CLASSES: &[&str] = &["Rings", "Amulets", "Belts"];

/// D4-style equipped comparison chip `(symbol, label, color_hex)`.
pub type DeltaChip = (String, String, String);

/// Grading result matching v1.47.0 `tests/golden/analysis_golden.json#grade_bow` 1:1.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ItemGradeResult {
    pub score: i32,
    pub grade: String,
    pub verdict: String,
    pub hero_mods: Vec<String>,
    pub divine_roi_note: String,
    pub divine_percentile: Option<f64>,
    pub equipped_slot: String,
    pub equipped_title: String,
    pub equipped_deltas: Vec<DeltaChip>,
}

pub fn grade_color(grade: &str) -> &'static str {
    match grade {
        "S" => "#F8D476",
        "A" => "#6EE7A8",
        "B" => "#7CC4FF",
        "C" => "#B8C0D2",
        "TRASH" => "#8C97B0",
        _ => "#B8C0D2",
    }
}

pub fn grade_badge_text(grade: &str) -> String {
    let key = match grade {
        "S" => "overlay.grade.s_tier",
        "A" => "overlay.grade.a_tier",
        "B" => "overlay.grade.b_tier",
        "C" => "overlay.grade.c_tier",
        "TRASH" => "overlay.grade.trash",
        _ => "overlay.grade.c_tier",
    };
    t(key)
}

pub fn verdict_color(verdict: &str) -> &'static str {
    match verdict {
        "keep" => "#3DDC84",
        "sell" => "#F3CA63",
        "craft" => "#6EA8FE",
        "disenchant" => "#9DA7BE",
        _ => "#9DA7BE",
    }
}

pub fn verdict_badge_text(verdict: &str) -> String {
    t(&format!("overlay.grade.verdict.{verdict}"))
}

fn is_affix_origin(origin: ModOrigin) -> bool {
    matches!(
        origin,
        ModOrigin::Explicit | ModOrigin::Fractured | ModOrigin::Desecrated | ModOrigin::Crafted
    )
}

fn tier_quality(tier: Option<i32>, is_low_value: bool, is_key_mod: bool) -> f64 {
    if is_low_value {
        return 0.08;
    }
    match tier {
        None => {
            if is_key_mod {
                0.72
            } else {
                0.45
            }
        }
        Some(t) if t <= 1 => 1.0,
        Some(2) => 0.86,
        Some(3) => 0.68,
        Some(4) => 0.48,
        Some(5) => 0.28,
        Some(_) => 0.12,
    }
}

fn mod_roll_percentile(m: &ItemMod) -> Option<f64> {
    let lo = m.roll_min?;
    let hi = m.roll_max?;
    if hi <= lo {
        return None;
    }
    let val = *m.values.first()?;
    Some(((val - lo) / (hi - lo)).clamp(0.0, 1.0) * 100.0)
}

fn match_filter_row<'a>(
    m: &ItemMod,
    filter_rows: &'a [TradeFilterRow],
) -> Option<&'a TradeFilterRow> {
    let clean_low = m.clean_text.trim().to_lowercase();
    if clean_low.is_empty() {
        return None;
    }
    filter_rows.iter().find(|row| {
        !matches!(
            row.origin_tag.as_str(),
            "DPS" | "DEF" | "META" | "SOCK" | "CORR" | "PSD" | "MAP"
        ) && row.label.trim().to_lowercase() == clean_low
    })
}

fn count_open_affixes(item: &ParsedItem, affix_mods: &[&ItemMod]) -> i32 {
    let (max_affixes, max_side) = match item.rarity.trim() {
        "Rare" => (6, 3),
        "Magic" => (2, 1),
        _ => return 0,
    };

    let category = classify_item_category(item);
    let mut prefixes = 0;
    let mut suffixes = 0;
    let mut unknown = 0;
    for m in affix_mods {
        let side = match m.affix_type.as_deref().map(str::to_lowercase).as_deref() {
            Some("prefix") => "prefix",
            Some("suffix") => "suffix",
            _ => infer_affix_side(&m.clean_text, category),
        };
        match side {
            "prefix" => prefixes += 1,
            "suffix" => suffixes += 1,
            _ => unknown += 1,
        }
    }
    if item.unrevealed_desecrated {
        unknown += 1;
    }

    let occupied = (prefixes + suffixes + unknown).min(max_affixes);
    if unknown == 0 {
        (max_side - prefixes.min(max_side)).max(0) + (max_side - suffixes.min(max_side)).max(0)
    } else {
        (max_affixes - occupied).max(0)
    }
}

fn truncate_mod_text(text: &str) -> String {
    let trimmed = text.trim();
    if trimmed.chars().count() > 46 {
        let head: String = trimmed.chars().take(43).collect();
        format!("{}…", head.trim_end())
    } else {
        trimmed.to_string()
    }
}

fn format_hero_mod(m: &ItemMod, row: Option<&TradeFilterRow>) -> String {
    let txt = truncate_mod_text(&m.clean_text);
    let tier_prefix = if let Some(t) = m.tier.filter(|&t| t > 0) {
        format!("T{t} ")
    } else if let Some(r) = row.filter(|r| !r.tier_tag.is_empty()) {
        format!("{} ", r.tier_tag)
    } else {
        String::new()
    };
    format!("{tier_prefix}{txt}").trim().to_string()
}

fn select_hero_mods(
    affix_mods: &[&ItemMod],
    filter_rows: &[TradeFilterRow],
    item: &ParsedItem,
) -> Vec<String> {
    let mut candidates: Vec<(f64, String)> = Vec::new();
    let mut seen: HashSet<String> = HashSet::new();

    for m in affix_mods {
        let row = match_filter_row(m, filter_rows);
        let is_low = row.is_some_and(|r| r.is_low_value);
        let is_key = row.is_some_and(|r| r.is_key_mod);
        if is_low {
            continue;
        }

        let mut priority = 0.0;
        match m.tier {
            Some(1) => priority += 50.0,
            Some(2) => priority += 32.0,
            Some(3) => priority += 10.0,
            _ => {}
        }
        if is_key {
            priority += 35.0;
        }
        if m.origin == ModOrigin::Fractured {
            priority += 12.0;
        } else if m.origin == ModOrigin::Desecrated {
            priority += 8.0;
        }
        if let Some(pct) = mod_roll_percentile(m) {
            priority += pct * 0.12;
        }

        if priority >= 32.0 {
            let label = format_hero_mod(m, row);
            if seen.insert(label.to_lowercase()) {
                candidates.push((priority, label));
            }
        }
    }

    // Implicit / Grants Skill jackpot lines (e.g. +1 Arrow, Grants Skill).
    for m in &item.mods {
        if m.origin != ModOrigin::Implicit {
            continue;
        }
        if let Some(row) = match_filter_row(m, filter_rows) {
            if row.is_key_mod || row.origin_tag == "SKILL" {
                let txt = truncate_mod_text(&m.clean_text);
                if seen.insert(txt.to_lowercase()) {
                    candidates.push((42.0, txt));
                }
            }
        }
    }

    candidates.sort_by(|a, b| b.0.total_cmp(&a.0));
    candidates.into_iter().take(3).map(|(_, l)| l).collect()
}

fn build_divine_analysis(item: &ParsedItem, affix_mods: &[&ItemMod]) -> (Option<f64>, String) {
    if item.corrupted || item.sanctified {
        return (None, String::new());
    }

    let pcts: Vec<f64> = affix_mods
        .iter()
        .filter(|m| m.origin != ModOrigin::Fractured)
        .filter_map(|m| mod_roll_percentile(m))
        .collect();
    if pcts.is_empty() {
        return (None, String::new());
    }

    let avg_pct = round_py(pcts.iter().sum::<f64>() / pcts.len() as f64, 1);
    let mut note = if avg_pct < 40.0 {
        let ps = avg_pct.to_string();
        t_args("overlay.grade.divine_low", &[("pct", &ps)])
    } else if avg_pct >= 80.0 {
        let ps = avg_pct.to_string();
        t_args("overlay.grade.divine_high", &[("pct", &ps)])
    } else {
        String::new()
    };

    if JEWELLERY_CLASSES.contains(&item.item_class.as_str())
        && (item.quality > 0 || !note.is_empty())
    {
        let cat_note = t("overlay.grade.divine_cat_note");
        if note.is_empty() {
            note = cat_note.trim().to_string();
        } else {
            note.push_str(&cat_note);
        }
    }

    (Some(avg_pct), note)
}

fn fmt_delta_val(delta: f64, unit: &str, dec: usize) -> String {
    let sign = if delta > 0.0 { "+" } else { "-" };
    let mag = delta.abs();
    if dec > 0 {
        format!("{sign}{mag:.dec$}{unit}")
    } else {
        format!("{sign}{}{unit}", round_py(mag, 0) as i64)
    }
}

fn build_equipped_deltas(
    item: &ParsedItem,
    equipped_item: Option<&ParsedItem>,
) -> (Vec<DeltaChip>, bool) {
    let Some(eq) = equipped_item else {
        return (Vec::new(), false);
    };
    let m_cur = extract_item_metrics(eq);
    let m_new = extract_item_metrics(item);
    let g = |m: &std::collections::HashMap<&'static str, f64>, k: &'static str| {
        m.get(k).copied().unwrap_or(0.0)
    };

    let score_cur = composite_power_score(&m_cur);
    let score_new = composite_power_score(&m_new);

    let is_weapon = g(&m_cur, "dps") > 0.0 || g(&m_new, "dps") > 0.0;
    let is_armour = !is_weapon && (g(&m_cur, "total_def") > 0.0 || g(&m_new, "total_def") > 0.0);

    let mut specs: Vec<(&'static str, &'static str, &'static str, usize, f64)> = Vec::new();
    if is_weapon {
        specs.push(("dps", "DPS", "", 1, 0.5));
    } else if is_armour {
        if g(&m_cur, "energy_shield") > 0.0
            && g(&m_cur, "armour") == 0.0
            && g(&m_cur, "evasion") == 0.0
            && g(&m_new, "armour") == 0.0
            && g(&m_new, "evasion") == 0.0
        {
            specs.push(("energy_shield", "ES", "", 0, 0.5));
        } else if g(&m_cur, "armour") > 0.0
            && g(&m_cur, "evasion") == 0.0
            && g(&m_cur, "energy_shield") == 0.0
            && g(&m_new, "evasion") == 0.0
            && g(&m_new, "energy_shield") == 0.0
        {
            specs.push(("armour", "AR", "", 0, 0.5));
        } else if g(&m_cur, "evasion") > 0.0
            && g(&m_cur, "armour") == 0.0
            && g(&m_cur, "energy_shield") == 0.0
            && g(&m_new, "armour") == 0.0
            && g(&m_new, "energy_shield") == 0.0
        {
            specs.push(("evasion", "EV", "", 0, 0.5));
        } else {
            specs.push(("total_def", "Def", "", 0, 0.5));
        }
    }
    specs.extend([
        ("life", "Life", "", 0, 0.5),
        ("move_speed", "MS", "%", 0, 0.5),
        ("ele_res", "Res", "%", 0, 0.5),
        ("chaos_res", "Chaos", "%", 0, 0.5),
        ("spirit", "Spirit", "", 0, 0.5),
        ("skill_levels", "Skills", "", 0, 0.5),
    ]);

    let mut chips: Vec<DeltaChip> = Vec::new();
    let mut gains = 0usize;
    let mut losses = 0usize;

    for (key, label, unit, dec, thresh) in specs {
        let c0 = g(&m_cur, key);
        let c1 = g(&m_new, key);
        if c0 == 0.0 && c1 == 0.0 {
            continue;
        }
        let delta = c1 - c0;
        if delta > thresh {
            gains += 1;
            chips.push((
                "▲".to_string(),
                format!("{label} {}", fmt_delta_val(delta, unit, dec)),
                "#3DDC84".to_string(),
            ));
        } else if delta < -thresh {
            losses += 1;
            chips.push((
                "▼".to_string(),
                format!("{label} {}", fmt_delta_val(delta, unit, dec)),
                "#F46060".to_string(),
            ));
        } else {
            chips.push(("●".to_string(), format!("{label} ="), "#8C97B0".to_string()));
        }
    }

    let score_delta = round_py(score_new - score_cur, 1);
    if score_delta > 0.5 {
        chips.push((
            "▲".to_string(),
            format!("Score +{score_delta:.0}"),
            "#3DDC84".to_string(),
        ));
    } else if score_delta < -0.5 {
        chips.push((
            "▼".to_string(),
            format!("Score {score_delta:.0}"),
            "#F46060".to_string(),
        ));
    } else if score_cur > 0.0 || score_new > 0.0 {
        chips.push((
            "●".to_string(),
            "Score =".to_string(),
            "#8C97B0".to_string(),
        ));
    }

    let strict_upgrade = gains >= 1 && losses == 0 && score_delta >= 0.0;
    if chips.len() > 5 {
        let last = chips.pop().unwrap();
        chips.truncate(4);
        chips.push(last);
    }
    (chips, strict_upgrade)
}

/// Grade an item based on mod tiers, roll percentiles, market price, and equipped comparison.
pub fn grade_item(
    item: &ParsedItem,
    filter_rows: &[TradeFilterRow],
    rates: Option<&CurrencyRates>,
    median_exalted: Option<f64>,
    equipped_item: Option<&ParsedItem>,
    equipped_slot: &str,
) -> ItemGradeResult {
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

    let mut mod_scores: Vec<f64> = Vec::new();
    let mut roll_pcts: Vec<f64> = Vec::new();
    let mut key_count = 0usize;
    let mut low_count = 0usize;

    for m in &affix_mods {
        let row = match_filter_row(m, filter_rows);
        let is_low = row.is_some_and(|r| r.is_low_value);
        let is_key = row.is_some_and(|r| r.is_key_mod);
        if is_low {
            low_count += 1;
        } else if is_key {
            key_count += 1;
        }
        let mut ms = tier_quality(m.tier, is_low, is_key);
        if is_key && !is_low {
            ms *= 1.25;
        }
        mod_scores.push(ms);
        if let Some(pct) = mod_roll_percentile(m) {
            roll_pcts.push(pct / 100.0);
        }
    }

    for m in &item.mods {
        if m.origin == ModOrigin::Implicit {
            if let Some(row) = match_filter_row(m, filter_rows) {
                if row.is_key_mod || row.origin_tag == "SKILL" {
                    key_count += 1;
                }
            }
        }
    }

    let open_affixes = count_open_affixes(item, &affix_mods);
    let rarity = item.rarity.trim();

    let mut raw_score = if rarity == "Unique" {
        let avg_pct = if !roll_pcts.is_empty() {
            roll_pcts.iter().sum::<f64>() / roll_pcts.len() as f64
        } else {
            0.55
        };
        52.0 + ((avg_pct - 0.5) * 32.0) + (key_count as f64 * 6.0).min(22.0)
    } else if rarity == "Normal" {
        let ilvl = item.item_level.unwrap_or(0);
        let mut s = 18.0
            + if ilvl >= 82 {
                12.0
            } else if ilvl >= 75 {
                6.0
            } else {
                0.0
            };
        if item.rune_sockets >= 2 {
            s += 8.0;
        }
        s
    } else {
        let max_affixes = if rarity == "Magic" { 2.0 } else { 6.0 };
        let (tier_avg, tier_pts) = if !mod_scores.is_empty() {
            let avg = mod_scores.iter().sum::<f64>() / mod_scores.len() as f64;
            (avg, (avg * 48.0).min(56.0))
        } else {
            (0.0, 0.0)
        };
        let key_pts = (key_count as f64 * 7.5).min(22.0);
        let roll_pts = if !roll_pcts.is_empty() {
            (roll_pcts.iter().sum::<f64>() / roll_pcts.len() as f64) * 14.0
        } else if !mod_scores.is_empty() {
            7.0
        } else {
            0.0
        };
        let fill_pts = ((affix_mods.len() as f64 / max_affixes) * 10.0).min(10.0);
        let craft_bonus =
            if open_affixes >= 1 && tier_avg >= 0.72 && !item.corrupted && !item.sanctified {
                6.0
            } else {
                0.0
            };
        let mut s =
            tier_pts + key_pts + roll_pts + fill_pts + craft_bonus - (low_count as f64 * 2.5);
        if rarity == "Magic" {
            s = s.min(78.0);
        }
        s
    };

    let one_div_ex = rates.map(|r| r.exalted_per_divine).filter(|&v| v > 0.0);

    if let Some(med) = median_exalted.filter(|&v| v > 0.0) {
        if one_div_ex.is_some_and(|d| med >= d) {
            raw_score = raw_score.max(90.0);
        } else if med >= 50.0 {
            raw_score = raw_score.max(80.0);
        } else if med >= 25.0 {
            raw_score = raw_score.max(72.0);
        } else if med >= 5.0 {
            raw_score = raw_score.max(54.0);
        } else if med >= 1.0 {
            raw_score = raw_score.max(32.0);
        }
    }

    let score = round_py(raw_score.clamp(0.0, 100.0), 0) as i32;
    let is_div_plus = one_div_ex.is_some_and(|d| median_exalted.is_some_and(|m| m >= d));

    let grade = if score >= 85 || is_div_plus {
        "S"
    } else if score >= 70 || median_exalted.is_some_and(|m| m >= 25.0) {
        "A"
    } else if score >= 50 || median_exalted.is_some_and(|m| m >= 5.0) {
        "B"
    } else if score >= 30 || median_exalted.is_some_and(|m| m >= 1.0) {
        "C"
    } else {
        "TRASH"
    };

    let (equipped_deltas, strict_upgrade) = build_equipped_deltas(item, equipped_item);
    let can_craft = !item.corrupted
        && !item.sanctified
        && matches!(rarity, "Rare" | "Magic")
        && open_affixes > 0;
    let high_value = is_div_plus || median_exalted.is_some_and(|m| m >= 25.0);
    let listed_ready = item.listed_price.is_some_and(|p| p > 0.0);

    let verdict = if strict_upgrade {
        "keep"
    } else if grade == "TRASH" {
        "disenchant"
    } else if high_value || listed_ready {
        "sell"
    } else if can_craft
        && matches!(grade, "S" | "A" | "B")
        && median_exalted.is_none_or(|m| m < 25.0)
    {
        "craft"
    } else if matches!(grade, "S" | "A") {
        "sell"
    } else if grade == "B" && can_craft {
        "craft"
    } else if grade == "B" {
        "sell"
    } else if median_exalted.is_some_and(|m| m < 2.0) {
        "disenchant"
    } else if can_craft {
        "craft"
    } else {
        "sell"
    };

    let hero_mods = select_hero_mods(&affix_mods, filter_rows, item);
    let (divine_percentile, divine_roi_note) = build_divine_analysis(item, &affix_mods);

    ItemGradeResult {
        score,
        grade: grade.to_string(),
        verdict: verdict.to_string(),
        hero_mods,
        divine_roi_note,
        divine_percentile,
        equipped_slot: if equipped_item.is_some() {
            equipped_slot.to_string()
        } else {
            String::new()
        },
        equipped_title: equipped_item
            .map(ParsedItem::display_title)
            .unwrap_or_default(),
        equipped_deltas,
    }
}

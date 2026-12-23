//! Zero-API Quad/Dump-Tab item triage engine (Gold / Blue / Dim).
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/dump_triage.py`. Classifies already-fetched
//! `ShopItemAudit` entries without issuing extra Trade2 requests.

use once_cell::sync::Lazy;
use poe2_core::models::{ItemMod, ModOrigin, ParsedItem, ShopItemAudit};
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

/// Triage tier matching v1.47.0 `dump_triage.py` (`gold` = inspect/keep, `blue` = check/quick-sell, `dim` = vendor).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum TriageTier {
    Gold,
    Blue,
    Dim,
}

impl TriageTier {
    pub fn as_str(&self) -> &'static str {
        match self {
            TriageTier::Gold => "gold",
            TriageTier::Blue => "blue",
            TriageTier::Dim => "dim",
        }
    }

    /// Semantic bucket alias (`keep` / `check` / `vendor`).
    pub fn bucket_name(&self) -> &'static str {
        match self {
            TriageTier::Gold => "keep",
            TriageTier::Blue => "check",
            TriageTier::Dim => "vendor",
        }
    }
}

/// Alias matching ergonomic verdict naming (`keep`/`check`/`vendor` mapped onto `Gold`/`Blue`/`Dim`).
pub type TriageVerdict = TriageTier;

/// Single item classification produced by `triage_items` / `triage_dump_items`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct TriageResult {
    pub listing_id: String,
    pub tab_name: String,
    pub stash_x: Option<i32>,
    pub stash_y: Option<i32>,
    pub tier: TriageTier,
    pub est_exalted: Option<f64>,
    pub reason: String,
}

/// Summary counts for triaged dump tab items.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub struct TriageSummary {
    pub gold: usize,
    pub blue: usize,
    pub dim: usize,
    pub total: usize,
}

/// Stash cell coordinate key `(x, y)` mapped to a bucket verdict.
pub type StashCellBucketMap = BTreeMap<(i32, i32), TriageTier>;

static KEY_MOD_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(concat!(
        r"(?i)(?:",
        r"to maximum life|",
        r"to all elemental resistances|",
        r"to (?:fire|cold|lightning|chaos) resistance|",
        r"increased movement speed|",
        r"to level of all .*skills|",
        r"to spirit|",
        r"increased physical damage|",
        r"adds \d+.*(?:physical|fire|cold|lightning|chaos) damage|",
        r"increased (?:attack|cast) speed|",
        r"increased critical (?:hit chance|damage bonus)|",
        r"increased rarity of items found|",
        r"increased (?:armour|evasion rating|energy shield)|",
        r"to maximum energy shield|",
        r"to maximum mana|",
        r"minions deal .*increased damage|",
        r"increased spell damage|",
        r"increased elemental damage with attacks",
        r")"
    ))
    .expect("valid KEY_MOD_RE")
});

fn is_affix_origin(origin: ModOrigin) -> bool {
    matches!(
        origin,
        ModOrigin::Explicit | ModOrigin::Fractured | ModOrigin::Desecrated | ModOrigin::Crafted
    )
}

fn effective_exalted(audit: &ShopItemAudit) -> Option<f64> {
    if let Some(m) = audit.market_exalted {
        if m > 0.0 {
            return Some(m);
        }
    }
    if audit.listed_exalted > 0.0 {
        return Some(audit.listed_exalted);
    }
    None
}

fn mod_roll_pct(mod_entry: &ItemMod) -> Option<f64> {
    let lo = mod_entry.roll_min?;
    let hi = mod_entry.roll_max?;
    if hi <= lo {
        return None;
    }
    let val = *mod_entry.values.first()?;
    let pct = (val - lo) / (hi - lo);
    Some(pct.clamp(0.0, 1.0) * 100.0)
}

fn is_key_mod(mod_entry: &ItemMod) -> bool {
    let txt = if !mod_entry.clean_text.trim().is_empty() {
        mod_entry.clean_text.trim()
    } else {
        mod_entry.raw_text.trim()
    };
    if txt.is_empty() {
        return false;
    }
    KEY_MOD_RE.is_match(txt)
}

fn has_high_roll_unique(item: &ParsedItem) -> bool {
    if item.rarity.trim().to_lowercase() != "unique" {
        return false;
    }
    item.mods
        .iter()
        .filter_map(mod_roll_pct)
        .any(|pct| pct >= 75.0)
}

fn classify_audit(audit: &ShopItemAudit, gold_min_ex: f64, blue_min_ex: f64) -> TriageResult {
    let item = &audit.item;
    let est_ex = effective_exalted(audit);

    let has_fractured = item.mods.iter().any(|m| m.origin == ModOrigin::Fractured);
    let has_desecrated =
        item.unrevealed_desecrated || item.mods.iter().any(|m| m.origin == ModOrigin::Desecrated);
    let high_roll_unique = has_high_roll_unique(item);
    let t1_count = item
        .mods
        .iter()
        .filter(|m| is_affix_origin(m.origin) && m.tier.is_some_and(|t| t <= 1))
        .count();
    let key_mod_count = item
        .mods
        .iter()
        .filter(|m| is_affix_origin(m.origin) && is_key_mod(m))
        .count();
    let ilvl = item.item_level.unwrap_or(0);

    let (tier, reason) = if has_fractured {
        (TriageTier::Gold, "fractured")
    } else if has_desecrated {
        (TriageTier::Gold, "desecrated")
    } else if high_roll_unique {
        (TriageTier::Gold, "unique_high_roll")
    } else if est_ex.is_some_and(|v| v >= gold_min_ex) {
        (TriageTier::Gold, "value_gold")
    } else if t1_count >= 2 {
        (TriageTier::Gold, "multi_t1")
    } else if ilvl >= 80 && key_mod_count >= 1 {
        (TriageTier::Gold, "high_ilvl_key_mod")
    } else if est_ex.is_some_and(|v| v >= blue_min_ex) {
        (TriageTier::Blue, "value_blue")
    } else if t1_count == 1 || key_mod_count >= 2 {
        (TriageTier::Blue, "synergy_blue")
    } else if ilvl >= 75 && key_mod_count >= 1 {
        (TriageTier::Blue, "ilvl_key_blue")
    } else {
        (TriageTier::Dim, "vendor")
    };

    TriageResult {
        listing_id: audit.listing_id.clone(),
        tab_name: audit.tab_name.clone(),
        stash_x: audit.stash_x,
        stash_y: audit.stash_y,
        tier,
        est_exalted: est_ex,
        reason: reason.to_string(),
    }
}

/// Classify `ShopItemAudit` items into Gold / Blue / Dim with zero API calls.
pub fn triage_items(
    audits: &[ShopItemAudit],
    gold_min_ex: f64,
    blue_min_ex: f64,
) -> Vec<TriageResult> {
    let safe_gold = gold_min_ex.max(0.0);
    let safe_blue = blue_min_ex.clamp(0.0, safe_gold);
    audits
        .iter()
        .map(|audit| classify_audit(audit, safe_gold, safe_blue))
        .collect()
}

/// Alias matching task specification (`gold_min_ex = 50.0`, `blue_min_ex = 10.0` typical defaults).
pub fn triage_dump_items(
    audits: &[ShopItemAudit],
    gold_min_ex: f64,
    blue_min_ex: f64,
) -> Vec<TriageResult> {
    triage_items(audits, gold_min_ex, blue_min_ex)
}

/// Return tier counts (`gold`, `blue`, `dim`, `total`).
pub fn summarize_triage(results: &[TriageResult]) -> TriageSummary {
    let mut summary = TriageSummary {
        total: results.len(),
        ..Default::default()
    };
    for res in results {
        match res.tier {
            TriageTier::Gold => summary.gold += 1,
            TriageTier::Blue => summary.blue += 1,
            TriageTier::Dim => summary.dim += 1,
        }
    }
    summary
}

/// Build a `listing_id -> tier` mapping for stash overlays.
pub fn triage_map_by_id(results: &[TriageResult]) -> BTreeMap<String, TriageTier> {
    results
        .iter()
        .filter(|res| !res.listing_id.is_empty())
        .map(|res| (res.listing_id.clone(), res.tier))
        .collect()
}

/// Build a stash cell coordinate `(stash_x, stash_y) -> tier` mapping for overlay cell rendering.
/// If multiple items overlap a coordinate, the highest-priority tier (`Gold > Blue > Dim`) wins.
pub fn triage_map_by_cell(results: &[TriageResult]) -> StashCellBucketMap {
    let mut map = StashCellBucketMap::new();
    for res in results {
        if let (Some(x), Some(y)) = (res.stash_x, res.stash_y) {
            let entry = map.entry((x, y)).or_insert(res.tier);
            if tier_priority(res.tier) < tier_priority(*entry) {
                *entry = res.tier;
            }
        }
    }
    map
}

fn tier_priority(tier: TriageTier) -> u8 {
    match tier {
        TriageTier::Gold => 0,
        TriageTier::Blue => 1,
        TriageTier::Dim => 2,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make_audit(
        id: &str,
        x: i32,
        y: i32,
        item: ParsedItem,
        market: Option<f64>,
    ) -> ShopItemAudit {
        ShopItemAudit {
            listing_id: id.to_string(),
            tab_name: "Dump".to_string(),
            item,
            listed_amount: 0.0,
            listed_currency: "exalted".to_string(),
            listed_exalted: 0.0,
            stash_x: Some(x),
            stash_y: Some(y),
            indexed: String::new(),
            age_hours: None,
            age_text: "?".to_string(),
            sale_type: "securable".to_string(),
            gold_fee: None,
            market_exalted: market,
            market_source: "pending".to_string(),
            market_sample_size: 0,
            diff_pct: None,
            verdict: "pending".to_string(),
            verdict_label: String::new(),
            suggested_exalted: None,
            trade_url: String::new(),
            stale: false,
            note: String::new(),
        }
    }

    #[test]
    fn triages_keep_check_vendor_and_maps_cells() {
        let mut frac = ParsedItem {
            rarity: "Rare".to_string(),
            ..Default::default()
        };
        frac.mods.push(ItemMod {
            clean_text: "+50 to maximum Life".to_string(),
            origin: ModOrigin::Fractured,
            ..Default::default()
        });

        let mut blue_item = ParsedItem {
            rarity: "Rare".to_string(),
            item_level: Some(76),
            ..Default::default()
        };
        blue_item.mods.push(ItemMod {
            clean_text: "30% increased Movement Speed".to_string(),
            origin: ModOrigin::Explicit,
            ..Default::default()
        });

        let junk = ParsedItem {
            rarity: "Rare".to_string(),
            item_level: Some(40),
            ..Default::default()
        };

        let mut high_unique = ParsedItem {
            rarity: "Unique".to_string(),
            ..Default::default()
        };
        high_unique.mods.push(ItemMod {
            clean_text: "+40% to Fire Resistance".to_string(),
            values: vec![40.0],
            roll_min: Some(20.0),
            roll_max: Some(40.0),
            origin: ModOrigin::Explicit,
            ..Default::default()
        });

        let audits = vec![
            make_audit("g1", 0, 0, frac, None),
            make_audit("g2", 1, 0, high_unique, None),
            make_audit("b1", 2, 1, blue_item, None),
            make_audit("d1", 3, 2, junk, None),
        ];

        let results = triage_dump_items(&audits, 50.0, 10.0);
        assert_eq!(results[0].tier, TriageTier::Gold);
        assert_eq!(results[0].reason, "fractured");
        assert_eq!(results[0].tier.bucket_name(), "keep");

        assert_eq!(results[1].tier, TriageTier::Gold);
        assert_eq!(results[1].reason, "unique_high_roll");

        assert_eq!(results[2].tier, TriageTier::Blue);
        assert_eq!(results[2].reason, "ilvl_key_blue");
        assert_eq!(results[2].tier.bucket_name(), "check");

        assert_eq!(results[3].tier, TriageTier::Dim);
        assert_eq!(results[3].reason, "vendor");
        assert_eq!(results[3].tier.bucket_name(), "vendor");

        let summary = summarize_triage(&results);
        assert_eq!(summary.gold, 2);
        assert_eq!(summary.blue, 1);
        assert_eq!(summary.dim, 1);
        assert_eq!(summary.total, 4);

        let cells = triage_map_by_cell(&results);
        assert_eq!(cells.get(&(0, 0)), Some(&TriageTier::Gold));
        assert_eq!(cells.get(&(2, 1)), Some(&TriageTier::Blue));
        assert_eq!(cells.get(&(3, 2)), Some(&TriageTier::Dim));
        assert_eq!(
            triage_map_by_id(&results).get("g1"),
            Some(&TriageTier::Gold)
        );
    }
}

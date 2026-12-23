//! Shared data models matching v1.47.0 `poe2_exalt_overlay/models.py` 1:1.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, Default)]
#[serde(rename_all = "lowercase")]
pub enum ModOrigin {
    #[default]
    Explicit,
    Implicit,
    Rune,
    Enchant,
    Fractured,
    Desecrated,
    Crafted,
}

impl ModOrigin {
    pub fn as_str(&self) -> &'static str {
        match self {
            ModOrigin::Explicit => "explicit",
            ModOrigin::Implicit => "implicit",
            ModOrigin::Rune => "rune",
            ModOrigin::Enchant => "enchant",
            ModOrigin::Fractured => "fractured",
            ModOrigin::Desecrated => "desecrated",
            ModOrigin::Crafted => "crafted",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct ItemMod {
    pub raw_text: String,
    pub clean_text: String,
    #[serde(default)]
    pub values: Vec<f64>,
    #[serde(default)]
    pub origin: ModOrigin,
    #[serde(default)]
    pub affix_type: Option<String>,
    #[serde(default)]
    pub tier: Option<i32>,
    #[serde(default)]
    pub mod_name: Option<String>,
    #[serde(default)]
    pub roll_min: Option<f64>,
    #[serde(default)]
    pub roll_max: Option<f64>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct WeaponStats {
    #[serde(default)]
    pub phys_dps: f64,
    #[serde(default)]
    pub ele_dps: f64,
    #[serde(default)]
    pub fire_dps: f64,
    #[serde(default)]
    pub cold_dps: f64,
    #[serde(default)]
    pub lightning_dps: f64,
    #[serde(default)]
    pub chaos_dps: f64,
    #[serde(default)]
    pub total_dps: f64,
    #[serde(default)]
    pub pdps_q20: f64,
    #[serde(default)]
    pub total_dps_q20: f64,
    #[serde(default)]
    pub aps: f64,
    #[serde(default)]
    pub crit_chance: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct ArmourStats {
    #[serde(default)]
    pub armour: f64,
    #[serde(default)]
    pub evasion: f64,
    #[serde(default)]
    pub energy_shield: f64,
    #[serde(default)]
    pub block_chance: f64,
    #[serde(default)]
    pub spirit: f64,
}

pub type DisplayProperty = (String, Vec<(String, i32)>);

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ParsedItem {
    #[serde(default)]
    pub raw_text: String,
    #[serde(default)]
    pub item_class: String,
    #[serde(default)]
    pub rarity: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub base_type: String,
    #[serde(default)]
    pub item_level: Option<i32>,
    #[serde(default)]
    pub quality: i32,
    #[serde(default)]
    pub corrupted: bool,
    #[serde(default)]
    pub unidentified: bool,
    #[serde(default)]
    pub mirrored: bool,
    #[serde(default)]
    pub sanctified: bool,
    #[serde(default)]
    pub unrevealed_desecrated: bool,
    #[serde(default = "default_one_i32")]
    pub stack_size: i32,
    #[serde(default = "default_one_i32")]
    pub max_stack: i32,
    #[serde(default)]
    pub gem_level: Option<i32>,
    #[serde(default)]
    pub rune_sockets: i32,
    #[serde(default)]
    pub weapon: Option<WeaponStats>,
    #[serde(default)]
    pub armour: Option<ArmourStats>,
    #[serde(default)]
    pub mods: Vec<ItemMod>,
    #[serde(default)]
    pub pseudo_totals: HashMap<String, f64>,
    #[serde(default)]
    pub listed_price: Option<f64>,
    #[serde(default)]
    pub listed_currency: String,
    #[serde(default)]
    pub listed_note_type: String,
    #[serde(default)]
    pub req_level: Option<i32>,
    #[serde(default)]
    pub req_str: Option<i32>,
    #[serde(default)]
    pub req_dex: Option<i32>,
    #[serde(default)]
    pub req_int: Option<i32>,
    #[serde(default)]
    pub waystone_tier: Option<i32>,
    #[serde(default)]
    pub monster_level: Option<i32>,
    #[serde(default)]
    pub waystone_revives: Option<i32>,
    #[serde(default)]
    pub waystone_pack_size: Option<i32>,
    #[serde(default)]
    pub waystone_drop_chance: Option<i32>,
    #[serde(default)]
    pub waystone_magic_monsters: Option<i32>,
    #[serde(default)]
    pub waystone_rare_monsters: Option<i32>,
    #[serde(default)]
    pub waystone_rarity: Option<i32>,
    #[serde(default)]
    pub area_level: Option<i32>,
    #[serde(default)]
    pub num_trials: Option<i32>,
    #[serde(default)]
    pub ultimatum_reward: String,
    #[serde(default)]
    pub ultimatum_sacrifice: String,
    #[serde(default)]
    pub icon_url: String,
    #[serde(default)]
    pub socket_icons: Vec<String>,
    #[serde(default)]
    pub display_properties: Vec<DisplayProperty>,
    #[serde(default)]
    pub note: String,
    #[serde(default = "default_one_i32")]
    pub grid_w: i32,
    #[serde(default = "default_one_i32")]
    pub grid_h: i32,
}

fn default_one_i32() -> i32 {
    1
}

impl Default for ParsedItem {
    fn default() -> Self {
        Self {
            raw_text: String::new(),
            item_class: String::new(),
            rarity: String::new(),
            name: String::new(),
            base_type: String::new(),
            item_level: None,
            quality: 0,
            corrupted: false,
            unidentified: false,
            mirrored: false,
            sanctified: false,
            unrevealed_desecrated: false,
            stack_size: 1,
            max_stack: 1,
            gem_level: None,
            rune_sockets: 0,
            weapon: None,
            armour: None,
            mods: Vec::new(),
            pseudo_totals: HashMap::new(),
            listed_price: None,
            listed_currency: String::new(),
            listed_note_type: String::new(),
            req_level: None,
            req_str: None,
            req_dex: None,
            req_int: None,
            waystone_tier: None,
            monster_level: None,
            waystone_revives: None,
            waystone_pack_size: None,
            waystone_drop_chance: None,
            waystone_magic_monsters: None,
            waystone_rare_monsters: None,
            waystone_rarity: None,
            area_level: None,
            num_trials: None,
            ultimatum_reward: String::new(),
            ultimatum_sacrifice: String::new(),
            icon_url: String::new(),
            socket_icons: Vec::new(),
            display_properties: Vec::new(),
            note: String::new(),
            grid_w: 1,
            grid_h: 1,
        }
    }
}

impl ParsedItem {
    pub fn display_title(&self) -> String {
        if !self.name.is_empty() && !self.base_type.is_empty() && self.name != self.base_type {
            format!("{} ({})", self.name, self.base_type)
        } else if !self.name.is_empty() {
            self.name.clone()
        } else if !self.base_type.is_empty() {
            self.base_type.clone()
        } else if !self.item_class.is_empty() {
            self.item_class.clone()
        } else {
            "Bilinmeyen Eşya".to_string()
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct CurrencyRates {
    #[serde(default)]
    pub league: String,
    #[serde(default)]
    pub exalted_per_divine: f64,
    #[serde(default)]
    pub exalted_per_chaos: f64,
    #[serde(default)]
    pub currency_to_exalted: HashMap<String, f64>,
    #[serde(default)]
    pub fetched_at: f64,
    #[serde(default = "default_poe_ninja")]
    pub source: String,
}

fn default_poe_ninja() -> String {
    "poe.ninja".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct EconomyQuote {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub base_type: String,
    #[serde(default)]
    pub category: String,
    #[serde(default)]
    pub exalted_value: f64,
    #[serde(default)]
    pub divine_value: f64,
    #[serde(default)]
    pub chaos_value: f64,
    #[serde(default)]
    pub change_7d: Option<f64>,
    #[serde(default)]
    pub sparkline: Vec<Option<f64>>,
    #[serde(default)]
    pub volume_exalted: Option<f64>,
    #[serde(default)]
    pub listing_count: Option<i64>,
    #[serde(default)]
    pub corrupted: bool,
    #[serde(default)]
    pub icon_url: String,
    #[serde(default = "default_poe_ninja")]
    pub source: String,
    #[serde(default)]
    pub variant: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct TradeFilterRow {
    pub label: String,
    #[serde(default)]
    pub stat_id: Option<String>,
    #[serde(default)]
    pub filter_kind: Option<String>,
    #[serde(default)]
    pub value: Option<f64>,
    #[serde(default)]
    pub min_val: Option<f64>,
    #[serde(default)]
    pub max_val: Option<f64>,
    #[serde(default)]
    pub invert: bool,
    #[serde(default)]
    pub enabled: bool,
    #[serde(default = "default_exp_tag")]
    pub origin_tag: String,
    #[serde(default)]
    pub tier_tag: String,
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub is_key_mod: bool,
    #[serde(default)]
    pub is_low_value: bool,
}

fn default_exp_tag() -> String {
    "EXP".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct TradeListing {
    pub listing_id: String,
    #[serde(default)]
    pub seller: String,
    #[serde(default)]
    pub indexed: String,
    #[serde(default)]
    pub age_text: String,
    #[serde(default)]
    pub original_amount: f64,
    #[serde(default)]
    pub original_currency: String,
    #[serde(default)]
    pub exalted_value: f64,
    #[serde(default)]
    pub divine_value: f64,
    #[serde(default = "default_securable")]
    pub sale_type: String,
    #[serde(default)]
    pub gold_fee: Option<i64>,
    #[serde(default)]
    pub item_name: String,
    #[serde(default)]
    pub item_level: Option<i32>,
    #[serde(default)]
    pub corrupted: bool,
    #[serde(default)]
    pub seller_url: String,
    #[serde(default)]
    pub parsed_item: Option<ParsedItem>,
    #[serde(default)]
    pub hideout_token: String,
    #[serde(default)]
    pub whisper_token: String,
    #[serde(default)]
    pub whisper_text: String,
    #[serde(default)]
    pub continue_token: String,
    #[serde(default)]
    pub note: String,
    #[serde(default)]
    pub icon_url: String,
}

fn default_securable() -> String {
    "securable".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct TradeActionResult {
    #[serde(default)]
    pub status: String,
    #[serde(default)]
    pub message: String,
    #[serde(default)]
    pub continue_token: String,
    #[serde(default)]
    pub whisper_text: String,
    #[serde(default)]
    pub seller_url: String,
    #[serde(default)]
    pub fallback_url: String,
    #[serde(default)]
    pub http_status: u16,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct TradeSearchResult {
    #[serde(default)]
    pub query_id: String,
    #[serde(default)]
    pub total: usize,
    #[serde(default)]
    pub trade_url: String,
    #[serde(default)]
    pub listings: Vec<TradeListing>,
    #[serde(default)]
    pub unique_seller_count: usize,
    #[serde(default)]
    pub min_exalted: Option<f64>,
    #[serde(default)]
    pub median_exalted: Option<f64>,
    #[serde(default)]
    pub max_exalted: Option<f64>,
    #[serde(default)]
    pub suggested_exalted: Option<f64>,
    #[serde(default)]
    pub warning: Option<String>,
    #[serde(default)]
    pub error: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct PriceCheckContext {
    pub item: ParsedItem,
    pub league: String,
    pub rates: CurrencyRates,
    #[serde(default)]
    pub economy_quote: Option<EconomyQuote>,
    #[serde(default)]
    pub unidentified_candidates: Vec<EconomyQuote>,
    #[serde(default)]
    pub filter_rows: Vec<TradeFilterRow>,
    #[serde(default)]
    pub trade_url: String,
    #[serde(default = "default_trade_rare")]
    pub mode: String,
}

fn default_trade_rare() -> String {
    "trade_rare".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct UniqueStatOption {
    pub stat_id: String,
    pub label: String,
    #[serde(default = "default_explicit_str")]
    pub origin: String,
    #[serde(default)]
    pub obs_min: Option<f64>,
    #[serde(default)]
    pub obs_max: Option<f64>,
    #[serde(default)]
    pub variable: bool,
}

fn default_explicit_str() -> String {
    "explicit".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ShopItemAudit {
    pub listing_id: String,
    pub tab_name: String,
    pub item: ParsedItem,
    #[serde(default)]
    pub listed_amount: f64,
    #[serde(default)]
    pub listed_currency: String,
    #[serde(default)]
    pub listed_exalted: f64,
    #[serde(default)]
    pub stash_x: Option<i32>,
    #[serde(default)]
    pub stash_y: Option<i32>,
    #[serde(default)]
    pub indexed: String,
    #[serde(default)]
    pub age_hours: Option<f64>,
    #[serde(default = "default_qmark")]
    pub age_text: String,
    #[serde(default = "default_securable")]
    pub sale_type: String,
    #[serde(default)]
    pub gold_fee: Option<i64>,
    #[serde(default)]
    pub market_exalted: Option<f64>,
    #[serde(default = "default_pending")]
    pub market_source: String,
    #[serde(default)]
    pub market_sample_size: usize,
    #[serde(default)]
    pub diff_pct: Option<f64>,
    #[serde(default = "default_pending")]
    pub verdict: String,
    #[serde(default)]
    pub verdict_label: String,
    #[serde(default)]
    pub suggested_exalted: Option<f64>,
    #[serde(default)]
    pub trade_url: String,
    #[serde(default)]
    pub stale: bool,
    #[serde(default)]
    pub note: String,
}

fn default_qmark() -> String {
    "?".to_string()
}

fn default_pending() -> String {
    "pending".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SoldShopEvent {
    pub listing_id: String,
    pub title: String,
    pub tab_name: String,
    pub listed_exalted: f64,
    pub listed_raw: String,
    pub first_seen: String,
    pub sold_detected_at: String,
    #[serde(default)]
    pub duration_hours: Option<f64>,
    #[serde(default = "default_qmark")]
    pub duration_text: String,
    #[serde(default)]
    pub speed_hint: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct ShopScanResult {
    #[serde(default)]
    pub account_name: String,
    #[serde(default)]
    pub league: String,
    #[serde(default)]
    pub total_listed: usize,
    #[serde(default)]
    pub items: Vec<ShopItemAudit>,
    #[serde(default)]
    pub sold_events: Vec<SoldShopEvent>,
    #[serde(default)]
    pub tabs: Vec<String>,
    #[serde(default)]
    pub shop_trade_url: String,
    #[serde(default)]
    pub error: Option<String>,
    #[serde(default)]
    pub warning: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct UpgradeSearchOptions {
    #[serde(default = "default_twenty")]
    pub max_budget: f64,
    #[serde(default = "default_ex_eq")]
    pub budget_currency: String,
    #[serde(default)]
    pub max_level: Option<i32>,
    #[serde(default = "default_ten")]
    pub min_gain_pct: f64,
    #[serde(default = "default_auto")]
    pub primary_metric: String,
    #[serde(default = "default_sort")]
    pub sort_mode: String,
    #[serde(default = "default_true")]
    pub instant_only: bool,
    #[serde(default = "default_true")]
    pub include_uniques: bool,
    #[serde(default)]
    pub same_base_only: bool,
    #[serde(default)]
    pub name_query: String,
    #[serde(default = "default_upgrade")]
    pub search_mode: String,
    #[serde(default)]
    pub item_class_override: String,
    #[serde(default = "default_any")]
    pub rarity_filter: String,
    #[serde(default)]
    pub match_all_mods: bool,
}

fn default_twenty() -> f64 {
    20.0
}
fn default_ten() -> f64 {
    10.0
}
fn default_ex_eq() -> String {
    "exalted_eq".to_string()
}
fn default_auto() -> String {
    "auto".to_string()
}
fn default_sort() -> String {
    "best_in_budget".to_string()
}
fn default_true() -> bool {
    true
}
fn default_upgrade() -> String {
    "upgrade".to_string()
}
fn default_any() -> String {
    "any".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct UpgradeStatDelta {
    pub label: String,
    pub current_val: f64,
    pub candidate_val: f64,
    pub delta: f64,
    #[serde(default)]
    pub unit: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct UpgradeCandidate {
    pub listing: TradeListing,
    pub item: ParsedItem,
    pub primary_label: String,
    pub current_primary: f64,
    pub candidate_primary: f64,
    #[serde(default)]
    pub primary_gain_pct: Option<f64>,
    pub score: f64,
    #[serde(default)]
    pub deltas: Vec<UpgradeStatDelta>,
    #[serde(default)]
    pub pros: Vec<String>,
    #[serde(default)]
    pub cons: Vec<String>,
    #[serde(default = "default_upgrade")]
    pub verdict: String,
    #[serde(default)]
    pub verdict_label: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct UpgradeSearchResult {
    pub current_item: ParsedItem,
    pub league: String,
    pub query_id: String,
    pub total: usize,
    pub trade_url: String,
    #[serde(default)]
    pub candidates: Vec<UpgradeCandidate>,
    #[serde(default)]
    pub warning: Option<String>,
    #[serde(default)]
    pub error: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CraftItemAnalysis {
    pub item: ParsedItem,
    pub item_category: String,
    pub can_modify_affixes: bool,
    pub can_quality_socket: bool,
    pub is_locked: bool,
    #[serde(default)]
    pub lock_reason: String,
    #[serde(default)]
    pub max_affixes: i32,
    #[serde(default)]
    pub occupied_affixes: i32,
    #[serde(default)]
    pub open_affixes: i32,
    #[serde(default)]
    pub prefix_count: i32,
    #[serde(default)]
    pub suffix_count: i32,
    #[serde(default)]
    pub unknown_side_count: i32,
    #[serde(default)]
    pub affix_counts_exact: bool,
    #[serde(default)]
    pub max_quality: i32,
    #[serde(default)]
    pub current_quality: i32,
    #[serde(default)]
    pub missing_quality: i32,
    #[serde(default)]
    pub max_sockets: i32,
    #[serde(default)]
    pub current_sockets: i32,
    #[serde(default)]
    pub missing_sockets: i32,
    #[serde(default)]
    pub filled_rune_mods: i32,
    #[serde(default)]
    pub has_desecrated: bool,
    #[serde(default)]
    pub unrevealed_desecrated: bool,
    #[serde(default)]
    pub has_fractured: bool,
    #[serde(default)]
    pub has_crafted: bool,
    #[serde(default = "default_mid")]
    pub item_tier_hint: String,
    #[serde(default = "default_unknown")]
    pub damage_profile: String,
    #[serde(default)]
    pub highlights: Vec<String>,
}

fn default_mid() -> String {
    "mid".to_string()
}

fn default_unknown() -> String {
    "unknown".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CraftRecommendation {
    pub step_order: i32,
    pub phase: String,
    pub phase_label: String,
    pub currency_name: String,
    #[serde(default = "default_one_i32")]
    pub quantity: i32,
    #[serde(default)]
    pub unit_price_ex: Option<f64>,
    #[serde(default)]
    pub total_cost_ex: Option<f64>,
    #[serde(default = "default_safe")]
    pub risk: String,
    #[serde(default = "default_risk_label")]
    pub risk_label: String,
    #[serde(default = "default_budget")]
    pub budget_tier: String,
    #[serde(default = "default_budget_label")]
    pub budget_label: String,
    #[serde(default)]
    pub category_tag: String,
    #[serde(default)]
    pub action_title: String,
    #[serde(default)]
    pub why: String,
    #[serde(default)]
    pub warning: String,
    #[serde(default)]
    pub synergy_with: String,
}

fn default_safe() -> String {
    "safe".to_string()
}

fn default_risk_label() -> String {
    "Güvenli".to_string()
}

fn default_budget() -> String {
    "budget".to_string()
}

fn default_budget_label() -> String {
    "Ekonomik".to_string()
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CraftPlanResult {
    pub analysis: CraftItemAnalysis,
    #[serde(default = "default_auto")]
    pub budget_mode: String,
    #[serde(default = "default_auto")]
    pub goal: String,
    #[serde(default)]
    pub league: String,
    #[serde(default)]
    pub rates: CurrencyRates,
    #[serde(default)]
    pub verdict_headline: String,
    #[serde(default)]
    pub safe_total_ex: f64,
    #[serde(default)]
    pub warnings: Vec<String>,
    #[serde(default)]
    pub recommendations: Vec<CraftRecommendation>,
}

/// Format an Exalted Orb value matching v1.47 UI style (`format_exalted`).
pub fn format_exalted(value: f64) -> String {
    if !value.is_finite() {
        return "—".to_string();
    }
    if value >= 100.0 {
        format!("{value:.0} Ex")
    } else if value >= 10.0 {
        format!("{value:.1} Ex")
    } else {
        format!("{value:.2} Ex")
    }
}

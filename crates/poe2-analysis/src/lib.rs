//! PoE2 Exalt Overlay v2.0 analysis, pricing, grading, crafting, shop, triage,
//! ascendancy, build profile, stash regex, loot filter patcher, and alert policy crate.

pub mod alerts;
pub mod ascendancy;
pub mod build_profile;
pub mod craft_advisor;
pub mod dump_triage;
pub mod filter_patcher;
pub mod item_grader;
pub mod pricer;
pub mod regex_builder;
pub mod shop_tracker;
pub mod upgrade_finder;

pub use alerts::{
    chime_tones_for_tier, classify_value_tier, AlertGate, AlertRulePolicy, ChimeTone,
};
pub use ascendancy::{
    assess_trial_item, build_ascendancy_trade_query, AscendancyFinder, AscendancyPreset,
    AscendancySearchOptions, AscendancySearchResult, AscendancyStage, AssessmentVerdict,
    RelicTarget, TrialAssessment, ASCENDANCY_PRESETS, ASCENDANCY_STAGES, RELIC_TARGETS,
};
pub use build_profile::{
    aggregate_equipped_profile, evaluate_item_against_build, extract_item_contributions,
    get_build_profile_path, import_build_file, import_pob2_code, load_build_profile,
    save_build_profile, BuildEvalResult, BuildPreset, BuildProfile, BuildProfileStore,
    CapCheckResult, EvalChip, ItemContributions, BUILD_PRESETS, MAX_POB_XML_BYTES,
    POE2_DEFAULT_CHAOS_TARGET, POE2_DEFAULT_ELE_PENALTY, PRESET_ORDER,
};
pub use craft_advisor::{
    analyze_item_for_craft, build_craft_plan, classify_item_category, compute_craft_ev_options,
    format_est_price, grade_waystone_or_tablet, infer_affix_side, load_craft_pools, CraftEVOption,
    CraftItemAnalysis, CraftPlanResult, CraftRecommendation, WaystoneGradeResult,
};
pub use dump_triage::{
    summarize_triage, triage_dump_items, triage_items, triage_map_by_cell, triage_map_by_id,
    StashCellBucketMap, TriageResult, TriageSummary, TriageTier, TriageVerdict,
};
pub use filter_patcher::{
    build_filter_patch_block, compute_patch_stats, default_output_path, get_build_base_classes,
    normalize_preset_key, patch_filter_file, patch_filter_file_in_place, strip_patch_block,
    PatchStats, BEGIN_MARKER, DEFAULT_OUTPUT_SUFFIX, END_MARKER,
};
pub use item_grader::{
    grade_badge_text, grade_color, grade_item, verdict_badge_text, verdict_color, DeltaChip,
    ItemGradeResult,
};
pub use pricer::{
    build_price_check_context, format_exalted, format_exalted_with_divine, is_exchange_item,
    PriceChecker,
};
pub use regex_builder::{
    analyze_waystone_mods, build_stash_regex, find_regex_chip, BadgeLevel, RegexChip, RegexGroup,
    RegexResult, StashRegexResult, WaystoneBadge, REGEX_CHIPS, STASH_REGEX_LIMIT,
};
pub use shop_tracker::{
    build_reprice_ladder, compute_profit_ledger, compute_reprice_suggestion,
    evaluate_pricing_verdict, item_content_fingerprint, shop_verdict_label, ProfitLedger,
    ProfitLedgerSummary, RepriceRecommendation, ShopHistoryStore, ShopTracker, SoldShopEvent,
};
pub use upgrade_finder::{
    compare_candidate, composite_power_score, custom_candidate_from_listing, extract_item_metrics,
    infer_gear_slot, is_slot_compatible, merge_2h_parry_listings, normalize_slot_alias,
    resolve_sort_order, score_upgrade_candidates, should_use_2h_parry_multi, slot_item_classes,
    sort_candidates, summarize_equipped_item, upgrade_verdict_label, EquippedGearStore,
    UpgradeFinder, SLOT_ORDER, SORT_MODES,
};

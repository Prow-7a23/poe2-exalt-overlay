//! PoE2 Exalt Overlay v2.0 stat matcher, Trade2 query builder, smart presets & catalog suggester.

pub mod catalog;
pub mod live_query;
pub mod matcher;
pub mod presets;

pub use catalog::{
    base_class_to_category, load_core_stats, load_core_stats_json,
    load_default_item_catalog_suggester, load_item_catalog_suggester, load_item_names,
    load_item_names_json, strip_suggestion_suffix, ItemCatalogSuggester, ItemNamesCatalog,
    ItemSuggestion, RawStatEntry, RawStatMatcher, BASE_CLASS_TO_CATEGORY,
};
pub use live_query::{
    build_live_search_payload, build_live_ws_url, compute_comparison_bounds,
    convert_price_to_exalted, extract_price_bounds, extract_price_cap, format_payload_conditions,
    LiveSearchFilterSpec, LiveStatFilterSpec, ALLOWED_PRICE_CURRENCIES,
};
pub use matcher::{
    build_seller_trade_url, build_trade_site_url, category_for, default_match_count,
    is_armour_class, is_attack_weapon_class, is_weapon_class, normalize_mod_template, python_quote,
    to_live_trade_url, StatCatalogEntry, StatMatcher, TradeQueryOptions, TrialTradeQueryOptions,
    ARMOUR_CLASSES, CATEGORIES, WEAPON_CLASSES,
};
pub use presets::{
    apply_extra_filters_to_payload, extract_unique_stat_options, find_verified_chip,
    format_human_query_summary, get_known_unique_mods, get_smart_presets, known_unique_mods_table,
    load_unique_mod_cache, save_unique_mod_cache, ExtraStatFilter, SmartPresetChip, VERIFIED_CHIPS,
};

//! PoE2 Exalt Overlay v2.0 economy client (`poe.ninja` + `poe2db.tw` fallback), sparkline & Ange calc.

pub mod client;
pub mod exchange_calc;
pub mod sparkline;

pub use client::{
    get_category_label, parse_exchange_payload, parse_poe2db_economy_html, parse_stash_payload,
    percent_encode_query, poe2db_category_slug, EconomyClient, EconomyError, LeagueInfo,
    ALL_EXCHANGE_CATEGORIES, ALL_STASH_CATEGORIES, CORE_EXCHANGE_CATEGORIES, CORE_STASH_CATEGORIES,
    DEFAULT_CACHE_TTL_SECS, DEFAULT_NINJA_COOLDOWN_SECS, POE2DB_BASE, POE2DB_CATEGORY_SLUGS,
    POE2SCOUT_BASE, POE_NINJA_BASE,
};
pub use exchange_calc::{
    best_conversion_route, compute_flip_radar, compute_manual_ange_flip, currency_display_label,
    normalize_currency_key, ConversionRoute, FlipOpportunity, ManualFlipResult,
};
pub use sparkline::reconstruct_price_history;

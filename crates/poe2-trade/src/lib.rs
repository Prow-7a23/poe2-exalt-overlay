//! PoE2 Exalt Overlay v2.0 Trade2 HTTP client, rate limiter, Live WS pool & passive watcher.

pub mod client;
pub mod live_ws;
pub mod rate_limit;
pub mod watcher;

pub use client::{
    build_account_shop_query, convert_to_exalted, format_duration_short, localize_trade_api_error,
    parse_age_hours, AccountShopResult, FetchDetailedResult, Trade2Client, Trade2Error,
    TradeSearchResponse, DEFAULT_API_BASE_URL, DEFAULT_SITE_BASE_URL, FETCH_BATCH_SIZE,
};
pub use live_ws::{
    build_live_ws_request, build_live_ws_url_with_base, parse_ws_frame, passes_price_bounds,
    ListingSource, LiveWatchSpec, LiveWatchState, LiveWsEvent, LiveWsManager, ParsedWsFrame,
    WatchStatus, DEFAULT_WS_BASE_URL, FALLBACK_POLL_INTERVAL, MAX_NEW_IDS_PER_FRAME,
    MAX_WATCH_ROWS, REQUIRED_WS_ORIGIN,
};
pub use rate_limit::{
    parse_rate_limit_header, parse_rate_state_header, parse_retry_after, safety_margin,
    RateLimitManager, RateLimitWaitError, RateRule, RateState, DEFAULT_429_BACKOFF,
    MIN_REQUEST_INTERVAL,
};
pub use watcher::{
    clamp_poll_interval, LiveSearchWatcher, WatchHit, WatchRule, DEFAULT_WATCHER_FILENAME,
    MAX_HITS, MAX_POLL_INTERVAL_S, MAX_SEEN_IDS, MIN_POLL_INTERVAL_S,
};

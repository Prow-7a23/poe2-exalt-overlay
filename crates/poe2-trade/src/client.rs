//! Official Path of Exile 2 Trade2 async HTTP client.
//!
//! Ported from `poe2_exalt_overlay/trade_client.py` with configurable base URLs,
//! batched 10-ID `/fetch`, redacted `Debug` output for `POESESSID`, and pacing via
//! [`RateLimitManager`].

use crate::rate_limit::RateLimitManager;
use chrono::{DateTime, NaiveDateTime, Utc};
use poe2_core::i18n::{t, t_args};
use poe2_core::models::{CurrencyRates, TradeActionResult, TradeListing, TradeSearchResult};
use poe2_core::text::round_py;
use poe2_core::APP_VERSION;
use poe2_matcher::{build_seller_trade_url, build_trade_site_url, python_quote, to_live_trade_url};
use poe2_parser::{normalize_currency_alias, parse_trade_api_item};
use reqwest::header::{HeaderMap, HeaderValue, ACCEPT, CONTENT_TYPE, COOKIE, ORIGIN, REFERER};
use reqwest::{Client, Response};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::cmp::Ordering;
use std::collections::{BTreeSet, HashSet};
use std::fmt;
use std::sync::{Arc, RwLock};
use std::time::Duration;
use thiserror::Error;

/// Default official PoE2 Trade2 API base URL.
pub const DEFAULT_API_BASE_URL: &str = "https://pathofexile2.com";

/// Default official PoE2 Trade browser site base URL.
pub const DEFAULT_SITE_BASE_URL: &str = "https://pathofexile2.com";

/// Maximum number of listing IDs per GGG `/api/trade/fetch` request.
pub const FETCH_BATCH_SIZE: usize = 10;

/// Redact any occurrence of `secret` from log/error strings.
pub(crate) fn redact_secret(text: &str, secret: &str) -> String {
    let trimmed = secret.trim();
    if trimmed.is_empty() || !text.contains(trimmed) {
        return text.to_string();
    }
    text.replace(trimmed, "[REDACTED]")
}

/// Errors produced by [`Trade2Client`].
#[derive(Debug, Error, Clone, PartialEq, Eq)]
pub enum Trade2Error {
    #[error("{message}")]
    Http { status: u16, message: String },
    #[error("{message}")]
    InvalidResponse { status: u16, message: String },
    #[error("{message}")]
    Connection { message: String },
}

impl Trade2Error {
    /// Return the HTTP status code associated with this error, if any.
    pub fn http_status(&self) -> Option<u16> {
        match self {
            Trade2Error::Http { status, .. } => Some(*status),
            Trade2Error::InvalidResponse { status, .. } => Some(*status),
            Trade2Error::Connection { .. } => None,
        }
    }

    /// Return the localized/formatted diagnostic message.
    pub fn message(&self) -> &str {
        match self {
            Trade2Error::Http { message, .. }
            | Trade2Error::InvalidResponse { message, .. }
            | Trade2Error::Connection { message } => message,
        }
    }
}

/// Raw result returned by [`Trade2Client::search`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TradeSearchResponse {
    pub query_id: String,
    pub total: usize,
    pub result_ids: Vec<String>,
    pub trade_url: String,
}

/// Diagnostic result returned by [`Trade2Client::fetch_listings_by_ids_detailed`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct FetchDetailedResult {
    pub listings: Vec<TradeListing>,
    pub error: String,
    pub http_status: Option<u16>,
}

/// Result returned by [`Trade2Client::fetch_account_listings`].
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct AccountShopResult {
    pub total: usize,
    pub entries: Vec<Value>,
    pub shop_trade_url: String,
    pub error: Option<String>,
    pub warning: Option<String>,
}

/// Convert a currency price into Exalted Orbs using `rates`, rounded to 2 decimals.
/// Matches `poe2_exalt_overlay/trade_client.py:convert_to_exalted`.
pub fn convert_to_exalted(amount: f64, currency: &str, rates: &CurrencyRates) -> f64 {
    let raw = currency.trim().to_lowercase();
    let cur = normalize_currency_alias(&raw);
    if cur == "exalted" || matches!(raw.as_str(), "exalted" | "exalt" | "exa" | "exalted-orb") {
        return round_py(amount, 2);
    }
    let mult = rates
        .currency_to_exalted
        .get(&cur)
        .copied()
        .filter(|&v| v > 0.0)
        .or_else(|| {
            rates
                .currency_to_exalted
                .get(&raw)
                .copied()
                .filter(|&v| v > 0.0)
        });
    if let Some(m) = mult {
        return round_py(amount * m, 2);
    }
    if cur == "divine" && rates.exalted_per_divine > 0.0 {
        return round_py(amount * rates.exalted_per_divine, 2);
    }
    if cur == "chaos" && rates.exalted_per_chaos > 0.0 {
        return round_py(amount * rates.exalted_per_chaos, 2);
    }
    0.0
}

/// Localize known PoE2 Trade/Whisper API error strings into the active UI language.
/// Returns `None` when no known pattern matches so callers can surface the raw message.
pub fn localize_trade_api_error(message: &str, http_status: u16) -> Option<String> {
    let low = message.trim().to_lowercase();
    if [
        "item no longer available",
        "no longer available",
        "resource not found",
        "listing not found",
        "item has been sold",
    ]
    .iter()
    .any(|k| low.contains(k))
    {
        return Some(t("trade.err.item_unavailable"));
    }
    if low.contains("do not disturb") || low.contains(" dnd") || low == "dnd" {
        return Some(t("trade.err.seller_dnd"));
    }
    if ["player is offline", "not online", "is offline"]
        .iter()
        .any(|k| low.contains(k))
    {
        return Some(t("trade.err.seller_offline"));
    }
    if low.contains("hideout")
        && [
            "unavailable",
            "cannot",
            "unable",
            "full",
            "not accessible",
            "locked",
        ]
        .iter()
        .any(|k| low.contains(k))
    {
        return Some(t("trade.err.hideout_unavailable"));
    }
    if ["own hideout", "own listing", "to yourself"]
        .iter()
        .any(|k| low.contains(k))
    {
        return Some(t("trade.err.own_listing"));
    }
    if [
        "must be logged in",
        "not logged in",
        "not in game",
        "cannot be reached",
        "character not online",
    ]
    .iter()
    .any(|k| low.contains(k))
    {
        return Some(t("trade.err.not_in_game"));
    }
    if ["no longer listed", "item moved"]
        .iter()
        .any(|k| low.contains(k))
        || (low.contains("price") && (low.contains("changed") || low.contains("mismatch")))
    {
        return Some(t("trade.err.price_changed"));
    }
    if [
        "query has expired",
        "invalid query",
        "invalid token",
        "token expired",
        "expired",
    ]
    .iter()
    .any(|k| low.contains(k))
    {
        return Some(t("trade.err.expired_token"));
    }
    if http_status == 429
        || ["rate limit", "too many requests"]
            .iter()
            .any(|k| low.contains(k))
    {
        return Some(t("trade.err.rate_limited"));
    }
    if http_status == 401 || low.contains("unauthorized") {
        return Some(t("trade.err.unauthorized"));
    }
    if http_status == 403 || low.contains("forbidden") {
        return Some(t("trade.err.forbidden"));
    }
    if ["timed out", "timeout"].iter().any(|k| low.contains(k)) {
        return Some(t("trade.err.timeout"));
    }
    if [
        "connection error",
        "connecterror",
        "name or service not known",
        "failed to establish",
    ]
    .iter()
    .any(|k| low.contains(k))
    {
        return Some(t("trade.err.connection"));
    }
    None
}

/// Build the official Trade2 query payload fetching a user's Market / Public Stash listings.
pub fn build_account_shop_query(account_name: &str, status: &str) -> Value {
    json!({
        "query": {
            "status": { "option": status },
            "filters": {
                "trade_filters": {
                    "filters": {
                        "account": { "input": account_name.trim() }
                    }
                }
            }
        },
        "sort": { "indexed": "desc" }
    })
}

/// Parse an ISO-8601 listing timestamp into elapsed hours (clamped `>= 0.0`).
pub fn parse_age_hours(iso_ts: &str) -> Option<f64> {
    let trimmed = iso_ts.trim();
    if trimmed.is_empty() {
        return None;
    }
    let dt = if let Ok(parsed) = DateTime::parse_from_rfc3339(trimmed) {
        parsed.with_timezone(&Utc)
    } else if let Ok(naive) = NaiveDateTime::parse_from_str(trimmed, "%Y-%m-%dT%H:%M:%S") {
        naive.and_utc()
    } else if let Ok(naive) = NaiveDateTime::parse_from_str(trimmed, "%Y-%m-%dT%H:%M:%S%.f") {
        naive.and_utc()
    } else {
        return None;
    };
    let secs = (Utc::now() - dt).num_milliseconds() as f64 / 1000.0;
    Some((secs / 3600.0).max(0.0))
}

/// Format an elapsed duration in hours matching `poe2_exalt_overlay/i18n.py:format_duration_short`.
pub fn format_duration_short(hours: Option<f64>) -> String {
    let Some(h) = hours else {
        return "?".to_string();
    };
    if !h.is_finite() || h < 0.0 {
        return "?".to_string();
    }
    let mins = h * 60.0;
    if mins < 1.0 {
        return t("shop.dur.lt1m");
    }
    if mins < 60.0 {
        let val = format!("{}", round_py(mins, 0) as i64);
        return t_args("shop.dur.m", &[("val", &val)]);
    }
    if h < 24.0 {
        let val = format!("{h}");
        return t_args("shop.dur.h", &[("val", &val)]);
    }
    let val = format!("{}", h / 24.0);
    t_args("shop.dur.d", &[("val", &val)])
}

fn format_age(iso_ts: &str) -> String {
    match parse_age_hours(iso_ts) {
        Some(h) => format_duration_short(Some(h)),
        None => "?".to_string(),
    }
}

fn value_to_f64(val: Option<&Value>) -> Option<f64> {
    match val? {
        Value::Number(n) => n.as_f64(),
        Value::String(s) => s.trim().parse::<f64>().ok(),
        _ => None,
    }
}

fn value_to_i64(val: Option<&Value>) -> Option<i64> {
    match val? {
        Value::Bool(_) => None,
        Value::Number(n) => n.as_i64().or_else(|| n.as_f64().map(|f| f as i64)),
        Value::String(s) => s.trim().parse::<i64>().ok(),
        _ => None,
    }
}

fn value_to_i32(val: Option<&Value>) -> Option<i32> {
    value_to_i64(val).and_then(|v| i32::try_from(v).ok())
}

fn value_to_usize(val: Option<&Value>) -> Option<usize> {
    value_to_i64(val).and_then(|v| usize::try_from(v).ok())
}

fn value_to_clean_str(val: Option<&Value>) -> String {
    match val {
        Some(Value::String(s)) => s.trim().to_string(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

fn normalize_icon_url(raw: &str) -> String {
    let trimmed = raw.trim();
    if let Some(rest) = trimmed.strip_prefix("//") {
        format!("https://{rest}")
    } else if trimmed.starts_with('/') {
        format!("https://web.poecdn.com{trimmed}")
    } else {
        trimmed.to_string()
    }
}

fn format_http_error(status: u16, body_text: &str, fallback_key: &str, is_shop: bool) -> String {
    if status == 403 {
        return if is_shop {
            t("trade.shop_403")
        } else {
            t("trade.http_403")
        };
    }
    if status == 429 {
        return t("trade.http_429");
    }
    let detail = serde_json::from_str::<Value>(body_text)
        .ok()
        .and_then(|v| match v.get("error") {
            Some(Value::Object(obj)) => {
                let m = value_to_clean_str(obj.get("message"));
                (!m.is_empty()).then_some(m)
            }
            Some(other) => {
                let m = value_to_clean_str(Some(other));
                (!m.is_empty()).then_some(m)
            }
            None => None,
        })
        .unwrap_or_default();

    let code_str = status.to_string();
    let msg = t_args(fallback_key, &[("code", &code_str)]);
    if !detail.is_empty() {
        let base = msg.trim_end_matches('.');
        format!("{base}: {detail}")
    } else if msg.ends_with('.') {
        msg
    } else {
        format!("{msg}.")
    }
}

fn parse_json_object(status: u16, body_text: &str) -> Result<Value, Trade2Error> {
    let code_str = status.to_string();
    let prefix = t_args("trade.search_err", &[("code", &code_str)]);
    let parsed: Value =
        serde_json::from_str(body_text).map_err(|_| Trade2Error::InvalidResponse {
            status,
            message: format!("{prefix}: invalid JSON response"),
        })?;
    if !parsed.is_object() {
        return Err(Trade2Error::InvalidResponse {
            status,
            message: format!("{prefix}: unexpected JSON payload"),
        });
    }
    Ok(parsed)
}

fn python_median(sorted_vals: &[f64]) -> Option<f64> {
    let n = sorted_vals.len();
    if n == 0 {
        return None;
    }
    let mid = n / 2;
    if n % 2 == 1 {
        Some(sorted_vals[mid])
    } else {
        Some((sorted_vals[mid - 1] + sorted_vals[mid]) / 2.0)
    }
}

fn build_default_http_client() -> Client {
    let mut headers = HeaderMap::new();
    let ua = format!("PoE2-Exalt-Overlay/{APP_VERSION} (desktop-price-checker)");
    if let Ok(hv) = HeaderValue::from_str(&ua) {
        headers.insert(reqwest::header::USER_AGENT, hv);
    }
    headers.insert(ACCEPT, HeaderValue::from_static("application/json"));
    headers.insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
    Client::builder()
        .default_headers(headers)
        .timeout(Duration::from_secs(12))
        .build()
        .expect("reqwest client with rustls-tls-native-roots")
}

/// Async Path of Exile 2 Trade2 HTTP client.
///
/// Implements a custom `Debug` representation that always redacts `poesessid`.
#[derive(Clone)]
pub struct Trade2Client {
    http: Client,
    api_base_url: String,
    site_base_url: String,
    poesessid: Arc<RwLock<String>>,
    limiter: RateLimitManager,
}

impl fmt::Debug for Trade2Client {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let has_sess = self
            .poesessid
            .read()
            .map(|s| !s.is_empty())
            .unwrap_or(false);
        f.debug_struct("Trade2Client")
            .field("api_base_url", &self.api_base_url)
            .field("site_base_url", &self.site_base_url)
            .field("poesessid", &if has_sess { "[REDACTED]" } else { "" })
            .field("limiter", &self.limiter)
            .finish()
    }
}

impl Default for Trade2Client {
    fn default() -> Self {
        Self::new("")
    }
}

impl Trade2Client {
    /// Create a client targeting the official `https://pathofexile2.com` endpoints.
    pub fn new(poesessid: impl Into<String>) -> Self {
        Self::with_base_urls(poesessid, DEFAULT_API_BASE_URL, DEFAULT_SITE_BASE_URL)
    }

    /// Create a client with configurable API and site base URLs (e.g., for `wiremock`).
    pub fn with_base_urls(
        poesessid: impl Into<String>,
        api_base_url: impl Into<String>,
        site_base_url: impl Into<String>,
    ) -> Self {
        Self {
            http: build_default_http_client(),
            api_base_url: api_base_url.into().trim_end_matches('/').to_string(),
            site_base_url: site_base_url.into().trim_end_matches('/').to_string(),
            poesessid: Arc::new(RwLock::new(poesessid.into().trim().to_string())),
            limiter: RateLimitManager::new(),
        }
    }

    /// Replace the [`RateLimitManager`] used by this client (shares state when cloned).
    pub fn with_limiter(mut self, limiter: RateLimitManager) -> Self {
        self.limiter = limiter;
        self
    }

    /// Replace the underlying [`reqwest::Client`].
    pub fn with_http_client(mut self, http: Client) -> Self {
        self.http = http;
        self
    }

    /// Return a handle to this client's [`RateLimitManager`].
    pub fn limiter(&self) -> &RateLimitManager {
        &self.limiter
    }

    /// Return the configured Trade2 API base URL.
    pub fn api_base_url(&self) -> &str {
        &self.api_base_url
    }

    /// Return the configured Trade2 browser site base URL.
    pub fn site_base_url(&self) -> &str {
        &self.site_base_url
    }

    /// Update the `POESESSID` cookie value safely.
    pub fn set_poesessid(&self, poesessid: &str) {
        if let Ok(mut guard) = self.poesessid.write() {
            *guard = poesessid.trim().to_string();
        }
    }

    /// Return whether a non-empty `POESESSID` is currently configured.
    pub fn has_poesessid(&self) -> bool {
        self.poesessid
            .read()
            .map(|s| !s.is_empty())
            .unwrap_or(false)
    }

    fn current_poesessid(&self) -> String {
        self.poesessid.read().map(|s| s.clone()).unwrap_or_default()
    }

    fn request_headers(&self) -> (HeaderMap, String) {
        let mut headers = HeaderMap::new();
        let sess = self.current_poesessid();
        // Never send an empty POESESSID cookie.
        if !sess.is_empty() {
            if let Ok(hv) = HeaderValue::from_str(&format!("POESESSID={sess}")) {
                headers.insert(COOKIE, hv);
            }
        }
        (headers, sess)
    }

    fn direct_trade_url(&self, league: &str, query_id: &str) -> String {
        let enc_league = python_quote(league, false);
        format!(
            "{}/trade/search/poe2/{enc_league}/{query_id}",
            self.site_base_url
        )
    }

    fn rewrite_site_url(&self, url: String) -> String {
        if self.site_base_url == DEFAULT_SITE_BASE_URL {
            url
        } else if let Some(rest) = url.strip_prefix(DEFAULT_SITE_BASE_URL) {
            format!("{}{rest}", self.site_base_url)
        } else {
            url
        }
    }

    async fn read_response_text(resp: Response, secret: &str) -> (u16, HeaderMap, String) {
        let status = resp.status().as_u16();
        let headers = resp.headers().clone();
        let body = resp.text().await.unwrap_or_default();
        (status, headers, redact_secret(&body, secret))
    }

    /// Register a query on Trade2 and return `(query_id, url, error)`.
    pub async fn create_trade_search(
        &self,
        league: &str,
        query_payload: &Value,
        live: bool,
    ) -> (String, String, String) {
        let mut fallback = self.rewrite_site_url(build_trade_site_url(league, query_payload));
        if live {
            fallback = to_live_trade_url(&fallback);
        }
        match self.search(league, query_payload).await {
            Ok(resp) if !resp.query_id.is_empty() => {
                let url = if live {
                    format!("{}/live", resp.trade_url)
                } else {
                    resp.trade_url
                };
                (resp.query_id, url, String::new())
            }
            Ok(_) => (
                String::new(),
                fallback,
                t_args("trade.search_err", &[("code", "200")]),
            ),
            Err(err) => (String::new(), fallback, err.message().to_string()),
        }
    }

    /// Register a query on Trade2 and return its direct URL (or fallback `?q=` URL).
    pub async fn create_trade_search_url(
        &self,
        league: &str,
        query_payload: &Value,
        live: bool,
    ) -> String {
        self.create_trade_search(league, query_payload, live)
            .await
            .1
    }

    /// Execute `POST /api/trade/search/poe2/{league}` with pacing and rate-limit tracking.
    pub async fn search(
        &self,
        league: &str,
        query_payload: &Value,
    ) -> Result<TradeSearchResponse, Trade2Error> {
        let encoded_league = python_quote(league, false);
        let search_url = format!(
            "{}/api/trade/search/poe2/{encoded_league}",
            self.api_base_url
        );
        let fallback_url = self.rewrite_site_url(build_trade_site_url(league, query_payload));

        let _waited = self.limiter.acquire("search").await;
        let (headers, sess) = self.request_headers();

        let resp = self
            .http
            .post(&search_url)
            .headers(headers)
            .json(query_payload)
            .send()
            .await
            .map_err(|err| {
                let clean = redact_secret(&err.to_string(), &sess);
                Trade2Error::Connection {
                    message: t_args("trade.conn_err", &[("err", &clean)]),
                }
            })?;

        let (status, resp_headers, body_text) = Self::read_response_text(resp, &sess).await;
        self.limiter
            .update_from_headers("search", &resp_headers, status)
            .await;

        if status >= 400 {
            return Err(Trade2Error::Http {
                status,
                message: format_http_error(status, &body_text, "trade.search_err", false),
            });
        }

        let search_data = parse_json_object(status, &body_text)?;
        let query_id = value_to_clean_str(search_data.get("id"));
        let total = value_to_usize(search_data.get("total")).unwrap_or(0);
        let result_ids = search_data
            .get("result")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .map(|v| value_to_clean_str(Some(v)))
                    .filter(|s| !s.is_empty())
                    .collect()
            })
            .unwrap_or_default();

        let trade_url = if !query_id.is_empty() {
            self.direct_trade_url(league, &query_id)
        } else {
            fallback_url
        };

        Ok(TradeSearchResponse {
            query_id,
            total,
            result_ids,
            trade_url,
        })
    }

    async fn fetch_chunk_raw(
        &self,
        query_id: &str,
        chunk: &[String],
    ) -> Result<Vec<Value>, Trade2Error> {
        let joined_ids = chunk
            .iter()
            .map(|id| python_quote(id, false))
            .collect::<Vec<_>>()
            .join(",");
        let enc_qid = python_quote(query_id, false);
        let fetch_url = format!(
            "{}/api/trade/fetch/{joined_ids}?query={enc_qid}&realm=poe2",
            self.api_base_url
        );

        let _waited = self.limiter.acquire("fetch").await;
        let (headers, sess) = self.request_headers();

        let resp = self
            .http
            .get(&fetch_url)
            .headers(headers)
            .send()
            .await
            .map_err(|err| {
                let clean = redact_secret(&err.to_string(), &sess);
                Trade2Error::Connection {
                    message: t_args("trade.fetch_err", &[("err", &clean)]),
                }
            })?;

        let (status, resp_headers, body_text) = Self::read_response_text(resp, &sess).await;
        self.limiter
            .update_from_headers("fetch", &resp_headers, status)
            .await;

        if status != 200 {
            return Err(Trade2Error::Http {
                status,
                message: format_http_error(status, &body_text, "trade.fetch_http", false),
            });
        }

        let fetch_data = parse_json_object(status, &body_text)?;
        let entries = fetch_data
            .get("result")
            .and_then(Value::as_array)
            .map(|arr| arr.iter().filter(|e| e.is_object()).cloned().collect())
            .unwrap_or_default();
        Ok(entries)
    }

    /// Batched 10-ID `/api/trade/fetch` call returning parsed [`TradeListing`] items.
    pub async fn fetch(
        &self,
        league: &str,
        query_id: &str,
        item_ids: &[String],
        rates: &CurrencyRates,
        query_payload: Option<&Value>,
        exclude_account: &str,
    ) -> Result<Vec<TradeListing>, Trade2Error> {
        let clean_ids: Vec<String> = item_ids
            .iter()
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .collect();
        if clean_ids.is_empty() || query_id.trim().is_empty() {
            return Ok(Vec::new());
        }

        let mut raw_entries = Vec::new();
        for chunk in clean_ids.chunks(FETCH_BATCH_SIZE) {
            let mut batch = self.fetch_chunk_raw(query_id, chunk).await?;
            raw_entries.append(&mut batch);
        }

        let (listings, _self_filtered) = self.parse_raw_entries(
            &raw_entries,
            league,
            query_payload,
            rates,
            exclude_account,
            query_id,
            None,
        );
        Ok(listings)
    }

    /// Execute a Trade2 search followed by batched 10-ID fetches, self-exclusion,
    /// and outlier-resistant unique-seller median calculation.
    pub async fn search_and_fetch(
        &self,
        league: &str,
        query_payload: &Value,
        rates: &CurrencyRates,
        max_listings: usize,
        exclude_account: &str,
        sort_by_price: bool,
    ) -> TradeSearchResult {
        let fallback_url = self.rewrite_site_url(build_trade_site_url(league, query_payload));
        let search_resp = match self.search(league, query_payload).await {
            Ok(r) => r,
            Err(err) => {
                return TradeSearchResult {
                    query_id: String::new(),
                    total: 0,
                    trade_url: fallback_url,
                    error: Some(err.message().to_string()),
                    ..Default::default()
                };
            }
        };

        let result_ids: Vec<String> = search_resp
            .result_ids
            .into_iter()
            .take(max_listings)
            .collect();
        let direct_url = search_resp.trade_url;
        let query_id = search_resp.query_id;
        let total = search_resp.total;

        if result_ids.is_empty() {
            let warn_msg = if total > 0 {
                format!(
                    "{} (total={total}, 0 fetchable IDs returned)",
                    t("trade.no_listings")
                )
            } else {
                t("trade.no_listings")
            };
            return TradeSearchResult {
                query_id,
                total,
                trade_url: direct_url,
                warning: Some(warn_msg),
                ..Default::default()
            };
        }

        let mut raw_entries: Vec<Value> = Vec::new();
        let mut chunk_warn: Option<String> = None;
        for chunk in result_ids.chunks(FETCH_BATCH_SIZE) {
            match self.fetch_chunk_raw(&query_id, chunk).await {
                Ok(mut batch) => raw_entries.append(&mut batch),
                Err(err) => {
                    if !raw_entries.is_empty() {
                        let count_s = raw_entries.len().to_string();
                        chunk_warn = Some(match err {
                            Trade2Error::Http { status, .. } => {
                                let code_s = status.to_string();
                                t_args("trade.partial_fetch_http", &[("code", &code_s)])
                            }
                            other => t_args(
                                "trade.partial_fetch_err",
                                &[("count", &count_s), ("err", other.message())],
                            ),
                        });
                        break;
                    }
                    return TradeSearchResult {
                        query_id,
                        total,
                        trade_url: direct_url,
                        error: Some(err.message().to_string()),
                        ..Default::default()
                    };
                }
            }
        }

        let mut unconverted: Vec<String> = Vec::new();
        let (mut listings, self_filtered) = self.parse_raw_entries(
            &raw_entries,
            league,
            Some(query_payload),
            rates,
            exclude_account,
            &query_id,
            Some(&mut unconverted),
        );

        let cmp_ex = |a: &TradeListing, b: &TradeListing| {
            a.exalted_value
                .partial_cmp(&b.exalted_value)
                .unwrap_or(Ordering::Equal)
        };
        if sort_by_price {
            listings.sort_by(cmp_ex);
        }

        // Outlier-resistant unique-seller median (first 5 unique cheapest sellers).
        let mut price_sorted_refs: Vec<&TradeListing> = listings.iter().collect();
        if !sort_by_price {
            price_sorted_refs.sort_by(|a, b| cmp_ex(a, b));
        }

        let mut unique_seller_prices: Vec<f64> = Vec::new();
        let mut seen_sellers: HashSet<String> = HashSet::new();
        for lst in price_sorted_refs {
            let s_key = lst.seller.to_lowercase();
            if seen_sellers.insert(s_key) {
                unique_seller_prices.push(lst.exalted_value);
            }
        }

        let mut warning = chunk_warn;
        if listings.is_empty() && self_filtered > 0 {
            warning = Some(t("trade.only_self"));
        } else if listings.is_empty() && !unconverted.is_empty() {
            let cur_list = unconverted
                .iter()
                .cloned()
                .collect::<BTreeSet<_>>()
                .into_iter()
                .take(5)
                .collect::<Vec<_>>()
                .join(", ");
            warning = Some(format!(
                "{} listing(s) hidden due to unrated currency ({cur_list}).",
                unconverted.len()
            ));
        } else if warning.is_none() && !unconverted.is_empty() {
            let cur_list = unconverted
                .iter()
                .cloned()
                .collect::<BTreeSet<_>>()
                .into_iter()
                .take(5)
                .collect::<Vec<_>>()
                .join(", ");
            warning = Some(format!(
                "{} listing(s) skipped due to unrated currency ({cur_list}).",
                unconverted.len()
            ));
        } else if warning.is_none() && total > 0 && total < 5 {
            let tot_s = total.to_string();
            warning = Some(t_args("trade.low_results", &[("total", &tot_s)]));
        }

        let min_ex = unique_seller_prices.first().copied();
        let max_ex = unique_seller_prices.last().copied();
        let sample_end = unique_seller_prices.len().min(5);
        let med_ex = python_median(&unique_seller_prices[..sample_end]).map(|v| round_py(v, 1));
        let suggested = med_ex.map(|v| round_py(v, 1));

        TradeSearchResult {
            query_id,
            total,
            trade_url: direct_url,
            listings,
            unique_seller_count: unique_seller_prices.len(),
            min_exalted: min_ex,
            median_exalted: med_ex,
            max_exalted: max_ex,
            suggested_exalted: suggested,
            warning,
            error: None,
        }
    }

    /// Fetch up to 10 listing IDs (used by Live Search WebSocket events) with explicit HTTP diagnostics.
    pub async fn fetch_listings_by_ids_detailed(
        &self,
        league: &str,
        query_id: &str,
        item_ids: &[String],
        rates: &CurrencyRates,
        query_payload: Option<&Value>,
        exclude_account: &str,
    ) -> FetchDetailedResult {
        let clean_ids: Vec<String> = item_ids
            .iter()
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .take(FETCH_BATCH_SIZE)
            .collect();
        if clean_ids.is_empty() || query_id.trim().is_empty() {
            return FetchDetailedResult::default();
        }

        match self.fetch_chunk_raw(query_id, &clean_ids).await {
            Ok(raw_entries) => {
                let (listings, _sf) = self.parse_raw_entries(
                    &raw_entries,
                    league,
                    query_payload,
                    rates,
                    exclude_account,
                    query_id,
                    None,
                );
                FetchDetailedResult {
                    listings,
                    error: String::new(),
                    http_status: Some(200),
                }
            }
            Err(err) => FetchDetailedResult {
                listings: Vec::new(),
                http_status: err.http_status(),
                error: err.message().to_string(),
            },
        }
    }

    /// Convenience wrapper over [`Trade2Client::fetch_listings_by_ids_detailed`].
    pub async fn fetch_listings_by_ids(
        &self,
        league: &str,
        query_id: &str,
        item_ids: &[String],
        rates: &CurrencyRates,
        query_payload: Option<&Value>,
        exclude_account: &str,
    ) -> Vec<TradeListing> {
        self.fetch_listings_by_ids_detailed(
            league,
            query_id,
            item_ids,
            rates,
            query_payload,
            exclude_account,
        )
        .await
        .listings
    }

    /// Poll newest listings (`sort: { indexed: "desc" }`) for Live Search fallback polling.
    pub async fn poll_newest_listings(
        &self,
        league: &str,
        query_payload: &Value,
        rates: &CurrencyRates,
        max_listings: usize,
        exclude_account: &str,
    ) -> TradeSearchResult {
        let mut poll_payload = if query_payload.is_object() {
            query_payload.clone()
        } else {
            json!({})
        };
        if let Some(obj) = poll_payload.as_object_mut() {
            obj.insert("sort".to_string(), json!({ "indexed": "desc" }));
        }
        self.search_and_fetch(
            league,
            &poll_payload,
            rates,
            max_listings,
            exclude_account,
            false,
        )
        .await
    }

    /// Fetch the user's own PoE2 Market / Public Stash listings via `build_account_shop_query`.
    pub async fn fetch_account_listings(
        &self,
        league: &str,
        account_name: &str,
        max_items: usize,
    ) -> AccountShopResult {
        let acct = account_name.trim();
        if acct.is_empty() {
            return AccountShopResult {
                error: Some(t("trade.enter_account")),
                ..Default::default()
            };
        }

        let payload = build_account_shop_query(acct, "any");
        let shop_trade_url = self.rewrite_site_url(build_trade_site_url(league, &payload));
        let encoded_league = python_quote(league, false);
        let search_url = format!(
            "{}/api/trade/search/poe2/{encoded_league}",
            self.api_base_url
        );

        let _waited = self.limiter.acquire("search").await;
        let (headers, sess) = self.request_headers();

        let resp = match self
            .http
            .post(&search_url)
            .headers(headers)
            .json(&payload)
            .send()
            .await
        {
            Ok(r) => r,
            Err(err) => {
                let clean = redact_secret(&err.to_string(), &sess);
                return AccountShopResult {
                    shop_trade_url,
                    error: Some(t_args("trade.shop_conn_err", &[("err", &clean)])),
                    ..Default::default()
                };
            }
        };

        let (status, resp_headers, body_text) = Self::read_response_text(resp, &sess).await;
        self.limiter
            .update_from_headers("search", &resp_headers, status)
            .await;

        if status >= 400 {
            return AccountShopResult {
                shop_trade_url,
                error: Some(format_http_error(
                    status,
                    &body_text,
                    "trade.shop_err",
                    true,
                )),
                ..Default::default()
            };
        }

        let search_data = match parse_json_object(status, &body_text) {
            Ok(d) => d,
            Err(err) => {
                return AccountShopResult {
                    shop_trade_url,
                    error: Some(err.message().to_string()),
                    ..Default::default()
                };
            }
        };

        let query_id = value_to_clean_str(search_data.get("id"));
        let total = value_to_usize(search_data.get("total")).unwrap_or(0);
        let result_ids: Vec<String> = search_data
            .get("result")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .map(|v| value_to_clean_str(Some(v)))
                    .filter(|s| !s.is_empty())
                    .take(max_items)
                    .collect()
            })
            .unwrap_or_default();

        let direct_url = if !query_id.is_empty() {
            self.direct_trade_url(league, &query_id)
        } else {
            shop_trade_url
        };

        if result_ids.is_empty() {
            return AccountShopResult {
                total,
                shop_trade_url: direct_url,
                warning: Some(t("trade.shop_no_listings")),
                ..Default::default()
            };
        }

        let mut raw_entries: Vec<Value> = Vec::new();
        let mut warning: Option<String> = None;
        for chunk in result_ids.chunks(FETCH_BATCH_SIZE) {
            match self.fetch_chunk_raw(&query_id, chunk).await {
                Ok(mut batch) => raw_entries.append(&mut batch),
                Err(err) => {
                    if !raw_entries.is_empty() {
                        let count_s = raw_entries.len().to_string();
                        warning = Some(match err {
                            Trade2Error::Http { status, .. } => {
                                let code_s = status.to_string();
                                t_args("trade.shop_partial_http", &[("code", &code_s)])
                            }
                            other => t_args(
                                "trade.shop_partial_err",
                                &[("count", &count_s), ("err", other.message())],
                            ),
                        });
                        break;
                    }
                    let err_msg = match err {
                        Trade2Error::Connection { message } => {
                            t_args("trade.shop_fetch_err", &[("err", &message)])
                        }
                        other => other.message().to_string(),
                    };
                    return AccountShopResult {
                        total,
                        shop_trade_url: direct_url,
                        error: Some(err_msg),
                        ..Default::default()
                    };
                }
            }
        }

        if total > raw_entries.len() && warning.is_none() {
            let tot_s = total.to_string();
            let cnt_s = raw_entries.len().to_string();
            warning = Some(t_args(
                "trade.shop_total_cap",
                &[("total", &tot_s), ("count", &cnt_s)],
            ));
        }

        AccountShopResult {
            total,
            entries: raw_entries,
            shop_trade_url: direct_url,
            error: None,
            warning,
        }
    }

    /// Execute a single-shot (never auto-retried) hideout travel / whisper request.
    pub async fn travel_to_hideout(&self, listing: &mut TradeListing) -> TradeActionResult {
        let token = if !listing.hideout_token.trim().is_empty() {
            listing.hideout_token.trim().to_string()
        } else {
            listing.whisper_token.trim().to_string()
        };

        let sess = self.current_poesessid();
        if sess.is_empty() {
            if listing.sale_type != "securable" && !listing.whisper_text.is_empty() {
                return TradeActionResult {
                    status: "copied_whisper".to_string(),
                    message: format!("Copied whisper message for {}.", listing.seller),
                    whisper_text: listing.whisper_text.clone(),
                    seller_url: listing.seller_url.clone(),
                    ..Default::default()
                };
            }
            return TradeActionResult {
                status: "auth_required".to_string(),
                message: "POESESSID is required for direct Hideout travel.".to_string(),
                seller_url: listing.seller_url.clone(),
                whisper_text: listing.whisper_text.clone(),
                ..Default::default()
            };
        }

        if token.is_empty() {
            if !listing.whisper_text.is_empty() {
                return TradeActionResult {
                    status: "copied_whisper".to_string(),
                    message: format!("Copied whisper message for {}.", listing.seller),
                    whisper_text: listing.whisper_text.clone(),
                    seller_url: listing.seller_url.clone(),
                    ..Default::default()
                };
            }
            return TradeActionResult {
                status: "no_token".to_string(),
                message: "Listing hideout token unavailable (search again after saving a valid pathofexile2.com POESESSID).".to_string(),
                seller_url: listing.seller_url.clone(),
                whisper_text: listing.whisper_text.clone(),
                ..Default::default()
            };
        }

        let _waited = self.limiter.acquire("whisper").await;

        let mut headers = HeaderMap::new();
        if let Ok(hv) = HeaderValue::from_str(&format!("POESESSID={sess}")) {
            headers.insert(COOKIE, hv);
        }
        headers.insert(ORIGIN, HeaderValue::from_static("https://pathofexile2.com"));
        headers.insert(
            REFERER,
            HeaderValue::from_static("https://pathofexile2.com/trade"),
        );
        headers.insert(
            "X-Requested-With",
            HeaderValue::from_static("XMLHttpRequest"),
        );
        headers.insert(
            ACCEPT,
            HeaderValue::from_static("application/json, text/plain, */*"),
        );
        headers.insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));

        let mut payload = json!({ "token": token });
        if !listing.continue_token.is_empty() {
            if let Some(obj) = payload.as_object_mut() {
                obj.insert(
                    "continue".to_string(),
                    Value::String(listing.continue_token.clone()),
                );
            }
        }

        let whisper_url = format!("{}/api/trade/whisper", self.api_base_url);
        let resp = match self
            .http
            .post(&whisper_url)
            .headers(headers)
            .json(&payload)
            .send()
            .await
        {
            Ok(r) => r,
            Err(err) => {
                return TradeActionResult {
                    status: "error".to_string(),
                    message: redact_secret(&err.to_string(), &sess),
                    seller_url: listing.seller_url.clone(),
                    whisper_text: listing.whisper_text.clone(),
                    ..Default::default()
                };
            }
        };

        let (status, resp_headers, body_text) = Self::read_response_text(resp, &sess).await;
        self.limiter
            .update_from_headers("whisper", &resp_headers, status)
            .await;

        let body: Value = serde_json::from_str(&body_text).unwrap_or_else(|_| json!({}));

        if status == 401 || status == 403 {
            listing.continue_token.clear();
            let reason = if status == 401 {
                "POESESSID invalid, expired, or from wrong domain (pathofexile2.com required)."
            } else {
                "Request blocked by server/Cloudflare (HTTP 403)."
            };
            return TradeActionResult {
                status: "auth_required".to_string(),
                message: format!("HTTP {status}: {reason}"),
                seller_url: listing.seller_url.clone(),
                whisper_text: listing.whisper_text.clone(),
                http_status: status,
                ..Default::default()
            };
        }

        if let Some(err_obj) = body.get("error").and_then(Value::as_object) {
            let err_code = value_to_i64(err_obj.get("code"));
            let err_msg = {
                let raw = value_to_clean_str(err_obj.get("message"));
                if raw.is_empty() {
                    format!("HTTP {status}")
                } else {
                    raw
                }
            };
            if matches!(err_code, Some(2 | 6 | 8)) {
                listing.continue_token.clear();
                return TradeActionResult {
                    status: "token_expired".to_string(),
                    message: err_msg,
                    seller_url: listing.seller_url.clone(),
                    whisper_text: listing.whisper_text.clone(),
                    http_status: status,
                    ..Default::default()
                };
            }
            return TradeActionResult {
                status: "error".to_string(),
                message: err_msg,
                seller_url: listing.seller_url.clone(),
                whisper_text: listing.whisper_text.clone(),
                http_status: status,
                ..Default::default()
            };
        }

        if status == 429 {
            return TradeActionResult {
                status: "error".to_string(),
                message: t("trade.http_429"),
                seller_url: listing.seller_url.clone(),
                whisper_text: listing.whisper_text.clone(),
                http_status: 429,
                ..Default::default()
            };
        }

        if status >= 400 {
            return TradeActionResult {
                status: "error".to_string(),
                message: format!("HTTP {status}"),
                seller_url: listing.seller_url.clone(),
                whisper_text: listing.whisper_text.clone(),
                http_status: status,
                ..Default::default()
            };
        }

        if let Some(cont_val) = body.get("continue") {
            let cont = value_to_clean_str(Some(cont_val));
            if !cont.is_empty() {
                listing.continue_token = cont.clone();
                return TradeActionResult {
                    status: "in_demand".to_string(),
                    message: "High demand item; click Hideout again to confirm.".to_string(),
                    continue_token: cont,
                    seller_url: listing.seller_url.clone(),
                    http_status: status,
                    ..Default::default()
                };
            }
        }

        listing.continue_token.clear();
        TradeActionResult {
            status: "success".to_string(),
            message: format!("Travel request sent for {}.", listing.seller),
            seller_url: listing.seller_url.clone(),
            http_status: status,
            ..Default::default()
        }
    }

    /// Alias for [`Trade2Client::travel_to_hideout`].
    pub async fn whisper(&self, listing: &mut TradeListing) -> TradeActionResult {
        self.travel_to_hideout(listing).await
    }

    #[allow(clippy::too_many_arguments)]
    fn parse_raw_entries(
        &self,
        raw_entries: &[Value],
        league: &str,
        query_payload: Option<&Value>,
        rates: &CurrencyRates,
        exclude_account: &str,
        query_id: &str,
        mut unconverted_out: Option<&mut Vec<String>>,
    ) -> (Vec<TradeListing>, usize) {
        let mut listings = Vec::new();
        let exclude_norm = exclude_account.trim().to_lowercase();
        let mut self_filtered = 0usize;
        let direct_base = if !query_id.is_empty() {
            self.direct_trade_url(league, query_id)
        } else {
            String::new()
        };

        for entry in raw_entries {
            let Some(entry_obj) = entry.as_object() else {
                continue;
            };
            let listing_val = entry_obj.get("listing");
            let listing_obj = listing_val.and_then(Value::as_object);
            let price_obj = listing_obj
                .and_then(|l| l.get("price"))
                .and_then(Value::as_object);

            let amount = value_to_f64(price_obj.and_then(|p| p.get("amount"))).unwrap_or(0.0);
            if amount <= 0.0 || !amount.is_finite() {
                continue;
            }
            let currency = price_obj
                .and_then(|p| p.get("currency"))
                .and_then(Value::as_str)
                .map(|s| s.to_lowercase())
                .unwrap_or_else(|| "exalted".to_string());

            let ex_val = convert_to_exalted(amount, &currency, rates);
            if ex_val <= 0.0 {
                if let Some(out) = unconverted_out.as_deref_mut() {
                    out.push(currency);
                }
                continue;
            }
            let div_val = if rates.exalted_per_divine > 0.0 {
                round_py(ex_val / rates.exalted_per_divine, 2)
            } else {
                0.0
            };

            let seller = listing_obj
                .and_then(|l| l.get("account"))
                .and_then(Value::as_object)
                .and_then(|a| a.get("name"))
                .and_then(Value::as_str)
                .filter(|s| !s.is_empty())
                .map(str::to_string)
                .unwrap_or_else(|| t("trade.unknown_seller"));

            if !exclude_norm.is_empty() && seller.to_lowercase() == exclude_norm {
                self_filtered += 1;
                continue;
            }

            let indexed = listing_obj
                .and_then(|l| l.get("indexed"))
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string();
            let fee_val = listing_obj.and_then(|l| l.get("fee"));
            let has_fee = matches!(fee_val, Some(v) if !v.is_null());
            let method = listing_obj
                .and_then(|l| l.get("method"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let lst_status = listing_obj
                .and_then(|l| l.get("status"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let sale_type = if has_fee || method == "securable" || lst_status == "securable" {
                "securable"
            } else {
                "whisper"
            };

            let hideout_token =
                value_to_clean_str(listing_obj.and_then(|l| l.get("hideout_token")));
            let whisper_token =
                value_to_clean_str(listing_obj.and_then(|l| l.get("whisper_token")));
            let whisper_text = value_to_clean_str(listing_obj.and_then(|l| l.get("whisper")));

            let item_val = entry_obj.get("item");
            let item_obj = item_val.and_then(Value::as_object);
            let note_text = {
                let lnote = value_to_clean_str(listing_obj.and_then(|l| l.get("note")));
                if !lnote.is_empty() {
                    lnote
                } else {
                    value_to_clean_str(item_obj.and_then(|i| i.get("note")))
                }
            };
            let raw_icon =
                normalize_icon_url(&value_to_clean_str(item_obj.and_then(|i| i.get("icon"))));

            let raw_name = item_obj
                .and_then(|i| i.get("name"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let raw_type = item_obj
                .and_then(|i| i.get("typeLine"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let item_name = if !raw_name.is_empty() && !raw_type.is_empty() {
                format!("{raw_name} ({raw_type})")
            } else if !raw_name.is_empty() {
                raw_name.to_string()
            } else {
                raw_type.to_string()
            };

            let parsed = item_val
                .filter(|v| v.is_object())
                .map(|item_v| parse_trade_api_item(item_v, listing_val));

            let effective_icon = parsed
                .as_ref()
                .map(|p| p.icon_url.as_str())
                .filter(|s| !s.is_empty())
                .map(str::to_string)
                .unwrap_or(raw_icon);

            let seller_url = if let Some(qp) = query_payload {
                self.rewrite_site_url(build_seller_trade_url(league, qp, &seller))
            } else if !direct_base.is_empty() {
                format!("{direct_base}?account={}", python_quote(&seller, false))
            } else {
                String::new()
            };

            let note = if !note_text.is_empty() {
                note_text
            } else {
                parsed.as_ref().map(|p| p.note.clone()).unwrap_or_default()
            };

            listings.push(TradeListing {
                listing_id: value_to_clean_str(entry_obj.get("id")),
                seller,
                indexed: indexed.clone(),
                age_text: format_age(&indexed),
                original_amount: amount,
                original_currency: currency,
                exalted_value: ex_val,
                divine_value: div_val,
                sale_type: sale_type.to_string(),
                gold_fee: value_to_i64(fee_val),
                item_name,
                item_level: value_to_i32(item_obj.and_then(|i| i.get("ilvl"))),
                corrupted: item_obj
                    .and_then(|i| i.get("corrupted"))
                    .and_then(Value::as_bool)
                    .unwrap_or(false),
                seller_url,
                parsed_item: parsed,
                hideout_token,
                whisper_token,
                whisper_text,
                continue_token: String::new(),
                note,
                icon_url: effective_icon,
            });
        }

        (listings, self_filtered)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use poe2_core::i18n::set_language;
    use std::collections::HashMap;

    #[test]
    fn debug_redacts_poesessid() {
        let secret = "super_secret_session_cookie_12345";
        let client = Trade2Client::new(secret);
        let dbg = format!("{client:?}");
        assert!(!dbg.contains(secret));
        assert!(dbg.contains("[REDACTED]"));

        let empty = Trade2Client::new("   ");
        let empty_dbg = format!("{empty:?}");
        assert!(!empty_dbg.contains("[REDACTED]"));
        assert!(!empty.has_poesessid());
    }

    #[test]
    fn convert_to_exalted_handles_aliases_and_bankers_rounding() {
        let mut cur_map = HashMap::new();
        cur_map.insert("regal".to_string(), 0.25);
        let rates = CurrencyRates {
            league: "Standard".to_string(),
            exalted_per_divine: 300.0,
            exalted_per_chaos: 1.5,
            currency_to_exalted: cur_map,
            ..Default::default()
        };
        assert_eq!(convert_to_exalted(10.045, "exalt", &rates), 10.04);
        assert_eq!(convert_to_exalted(2.0, "divine", &rates), 600.0);
        assert_eq!(convert_to_exalted(3.0, "chaos", &rates), 4.5);
        assert_eq!(convert_to_exalted(4.0, "regal", &rates), 1.0);
        assert_eq!(convert_to_exalted(5.0, "unknown_orb", &rates), 0.0);
    }

    #[test]
    fn localize_trade_api_error_matches_tr_en_zh() {
        set_language("tr");
        assert_eq!(
            localize_trade_api_error("Resource not found; Item no longer available", 404)
                .as_deref(),
            Some("Bu ilan satılmış veya artık mevcut değil.")
        );
        assert_eq!(
            localize_trade_api_error("Player is offline", 400).as_deref(),
            Some("Satıcı çevrimdışı.")
        );
        assert_eq!(
            localize_trade_api_error("This player is in Do Not Disturb mode", 400).as_deref(),
            Some("Satıcı Rahatsız Etmeyin (DND) modunda.")
        );
        assert_eq!(
            localize_trade_api_error("Hideout is full or unavailable", 400).as_deref(),
            Some("Satıcının Hideout'una şu anda girilemiyor (dolu veya kapalı olabilir).")
        );
        assert_eq!(
            localize_trade_api_error("You must be logged in to use this feature", 400).as_deref(),
            Some("Oyunda aktif karakteriniz bulunamadı — Path of Exile 2'ye giriş yapıp tekrar deneyin.")
        );
        assert_eq!(
            localize_trade_api_error("Query has expired", 400).as_deref(),
            Some("Arama veya ilan jetonunun süresi dolmuş — lütfen aramayı yenileyin.")
        );
        assert_eq!(
            localize_trade_api_error("", 429).as_deref(),
            Some("Çok fazla istek gönderildi — birkaç saniye bekleyip tekrar deneyin.")
        );
        assert_eq!(
            localize_trade_api_error("", 401).as_deref(),
            Some(
                "Oturum geçersiz veya süresi dolmuş (POESESSID'i pathofexile2.com'dan yenileyin)."
            )
        );
        assert_eq!(
            localize_trade_api_error("", 403).as_deref(),
            Some("İstek sunucu tarafından engellendi (HTTP 403).")
        );
        assert_eq!(
            localize_trade_api_error("Request timed out", 0).as_deref(),
            Some("Bağlantı zaman aşımına uğradı — tekrar deneyin.")
        );
        assert_eq!(
            localize_trade_api_error("ConnectError: failed to establish", 0).as_deref(),
            Some("Sunucuya bağlanılamadı — internet bağlantınızı kontrol edin.")
        );
        assert_eq!(
            localize_trade_api_error("Completely unexpected GGG quirk", 500),
            None
        );

        set_language("en");
        assert_eq!(
            localize_trade_api_error("Resource not found; Item no longer available", 404)
                .as_deref(),
            Some("This listing has been sold or is no longer available.")
        );

        set_language("zh");
        assert_eq!(
            localize_trade_api_error("Resource not found; Item no longer available", 404)
                .as_deref(),
            Some("该商品已售出或已下架。")
        );
    }

    #[test]
    fn build_account_shop_query_matches_trade2_shape() {
        let q = build_account_shop_query("  Player#1234  ", "any");
        assert_eq!(
            q,
            json!({
                "query": {
                    "status": { "option": "any" },
                    "filters": {
                        "trade_filters": {
                            "filters": {
                                "account": { "input": "Player#1234" }
                            }
                        }
                    }
                },
                "sort": { "indexed": "desc" }
            })
        );
    }
}

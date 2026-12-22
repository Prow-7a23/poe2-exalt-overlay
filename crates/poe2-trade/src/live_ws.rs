//! Native `tokio-tungstenite` multi-watch Live Search WebSocket manager.
//!
//! Ported from `poe2_exalt_overlay/ui/live_search_window.py` (`_open_watch_socket`,
//! WS frame dispatch for `auth`/`new`/`gone`/`error`, Min–Max Exalted bounds,
//! and 45s HTTP fallback polling with silent first-poll baseline dedup).
//!
//! Strictly passive: never auto-buys, auto-whispers, or auto-teleports.

use crate::client::{redact_secret, Trade2Client};
use futures_util::{SinkExt, StreamExt};
use poe2_core::models::{CurrencyRates, TradeListing};
use poe2_core::APP_VERSION;
use poe2_matcher::{extract_price_bounds, python_quote};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, HashSet};
use std::fmt;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, RwLock};
use std::time::Duration;
use tokio::sync::{broadcast, watch, Mutex};
use tokio::task::JoinHandle;
use tokio::time::{Instant, MissedTickBehavior};
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::http::header::{COOKIE, ORIGIN, USER_AGENT};
use tokio_tungstenite::tungstenite::http::{HeaderValue, Request};
use tokio_tungstenite::tungstenite::Message;

/// Default official PoE2 Live Search WebSocket base URL.
pub const DEFAULT_WS_BASE_URL: &str = "wss://pathofexile2.com";

/// Maximum number of retained listings per watch card.
pub const MAX_WATCH_ROWS: usize = 25;

/// Maximum number of listing IDs forwarded to `/fetch` per WS `new` frame.
pub const MAX_NEW_IDS_PER_FRAME: usize = 10;

/// Safe default interval for HTTP fallback polling when WebSocket goes silent.
pub const FALLBACK_POLL_INTERVAL: Duration = Duration::from_secs(45);

/// Required `Origin` header value for PoE2 WebSocket live search handshakes.
pub const REQUIRED_WS_ORIGIN: &str = "https://pathofexile2.com";

/// Build a Live Search WebSocket URL with a configurable base (e.g. `ws://127.0.0.1:PORT`).
pub fn build_live_ws_url_with_base(ws_base_url: &str, league: &str, query_id: &str) -> String {
    format!(
        "{}/api/trade/live/poe2/{}/{}",
        ws_base_url.trim_end_matches('/'),
        python_quote(league.trim(), false),
        python_quote(query_id.trim(), false),
    )
}

/// Build the exact `tokio-tungstenite` handshake request with required headers:
/// `Origin: https://pathofexile2.com`, `User-Agent: poe2-exalt-overlay/{version}`,
/// and `Cookie: POESESSID={poesessid}` (when non-empty).
pub fn build_live_ws_request(url: &str, poesessid: &str) -> Result<Request<()>, String> {
    let mut req = url
        .into_client_request()
        .map_err(|e| redact_secret(&format!("invalid WebSocket URL: {e}"), poesessid))?;
    let headers = req.headers_mut();
    headers.insert(ORIGIN, HeaderValue::from_static(REQUIRED_WS_ORIGIN));

    let ua = format!("poe2-exalt-overlay/{APP_VERSION}");
    let ua_val =
        HeaderValue::from_str(&ua).map_err(|e| format!("invalid User-Agent header: {e}"))?;
    headers.insert(USER_AGENT, ua_val);

    let sess = poesessid.trim();
    if !sess.is_empty() {
        let cookie_val = HeaderValue::from_str(&format!("POESESSID={sess}"))
            .map_err(|_| "invalid POESESSID header value".to_string())?;
        headers.insert(COOKIE, cookie_val);
    }
    Ok(req)
}

/// Parsed fields from a single PoE2 Live Search WebSocket text frame.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct ParsedWsFrame {
    pub auth: Option<bool>,
    pub error: Option<String>,
    pub new_ids: Vec<String>,
    pub gone_ids: Vec<String>,
}

/// Parse a JSON WebSocket frame from `/api/trade/live/poe2/...`.
/// Caps `new_ids` at [`MAX_NEW_IDS_PER_FRAME`] (10 IDs).
pub fn parse_ws_frame(raw: &str) -> Option<ParsedWsFrame> {
    let data: Value = serde_json::from_str(raw).ok()?;
    let obj = data.as_object()?;

    let auth = obj.get("auth").and_then(Value::as_bool);
    let error = obj.get("error").and_then(|v| match v {
        Value::Null | Value::Bool(false) => None,
        Value::String(s) => {
            let trimmed = s.trim();
            (!trimmed.is_empty()).then(|| trimmed.to_string())
        }
        other => Some(other.to_string()),
    });

    let new_ids = obj
        .get("new")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|v| match v {
                    Value::String(s) => {
                        let t = s.trim();
                        (!t.is_empty()).then(|| t.to_string())
                    }
                    Value::Number(n) => Some(n.to_string()),
                    _ => None,
                })
                .take(MAX_NEW_IDS_PER_FRAME)
                .collect()
        })
        .unwrap_or_default();

    let gone_ids = obj
        .get("gone")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|v| match v {
                    Value::String(s) => {
                        let t = s.trim();
                        (!t.is_empty()).then(|| t.to_string())
                    }
                    Value::Number(n) => Some(n.to_string()),
                    _ => None,
                })
                .collect()
        })
        .unwrap_or_default();

    Some(ParsedWsFrame {
        auth,
        error,
        new_ids,
        gone_ids,
    })
}

/// Lifecycle status of a single live watch session.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, Default)]
pub enum WatchStatus {
    #[default]
    Stopped,
    NoSess,
    Connecting,
    Authenticating,
    Live,
    Http401,
    Http403,
    Error(String),
}

impl WatchStatus {
    pub fn is_auth_blocked(&self) -> bool {
        matches!(self, WatchStatus::Http401 | WatchStatus::Http403)
    }
}

/// Origin of a newly discovered listing batch.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ListingSource {
    WebSocket,
    FallbackPoll,
}

/// Events broadcast by [`LiveWsManager`].
#[derive(Debug, Clone, PartialEq)]
pub enum LiveWsEvent {
    Connected {
        watch_id: String,
    },
    Auth {
        watch_id: String,
        ok: bool,
    },
    NewListings {
        watch_id: String,
        query_id: String,
        listings: Vec<TradeListing>,
        source: ListingSource,
    },
    FetchError {
        watch_id: String,
        query_id: String,
        error: String,
        http_status: Option<u16>,
    },
    Gone {
        watch_id: String,
        gone_ids: Vec<String>,
    },
    PollBaselineInitialized {
        watch_id: String,
        baseline_count: usize,
        total: usize,
    },
    Error {
        watch_id: String,
        message: String,
        http_status: Option<u16>,
    },
    Disconnected {
        watch_id: String,
    },
}

/// Configuration for registering/starting a live watch session.
#[derive(Debug, Clone)]
pub struct LiveWatchSpec {
    pub watch_id: String,
    pub league: String,
    pub query_id: String,
    pub live_url: String,
    pub payload: Option<Value>,
    pub label: String,
    pub min_exalted: f64,
    pub cap_exalted: f64,
    pub hide_above_cap: bool,
    pub exclude_account: String,
}

impl LiveWatchSpec {
    /// Build a watch spec extracting `(min_exalted, cap_exalted)` from `payload` when provided.
    pub fn from_payload(
        watch_id: impl Into<String>,
        league: impl Into<String>,
        query_id: impl Into<String>,
        payload: Value,
        rates: Option<&CurrencyRates>,
        hide_above_cap: bool,
    ) -> Self {
        let (min_ex, max_ex) = extract_price_bounds(Some(&payload), rates);
        let league_s = league.into();
        let qid_s = query_id.into();
        let live_url = format!(
            "https://pathofexile2.com/trade/search/poe2/{}/{}/live",
            python_quote(league_s.trim(), false),
            python_quote(qid_s.trim(), false),
        );
        Self {
            watch_id: watch_id.into(),
            league: league_s,
            query_id: qid_s,
            live_url,
            payload: Some(payload),
            label: String::new(),
            min_exalted: min_ex,
            cap_exalted: max_ex,
            hide_above_cap,
            exclude_account: String::new(),
        }
    }
}

/// Check whether `exalted_value` satisfies a watch's Min–Max Exalted bounds.
pub fn passes_price_bounds(
    exalted_value: f64,
    min_exalted: f64,
    cap_exalted: f64,
    hide_above_cap: bool,
) -> bool {
    if !hide_above_cap {
        return true;
    }
    if min_exalted > 0.0 && exalted_value < min_exalted {
        return false;
    }
    if cap_exalted > 0.0 && exalted_value > cap_exalted {
        return false;
    }
    true
}

/// Snapshot of a single live watch session's state.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct LiveWatchState {
    pub watch_id: String,
    pub league: String,
    pub query_id: String,
    pub live_url: String,
    pub payload: Option<Value>,
    pub label: String,
    pub listings: Vec<TradeListing>,
    pub listing_ids: HashSet<String>,
    pub sold_ids: HashSet<String>,
    pub unread_ids: HashSet<String>,
    pub unread_count: usize,
    pub min_exalted: f64,
    pub cap_exalted: f64,
    pub hide_above_cap: bool,
    pub connected: bool,
    pub auth_ok: bool,
    pub status: WatchStatus,
    pub ws_ids_received: usize,
    pub fetch_errors: usize,
    pub last_fetch_error: String,
    pub poll_initialized: bool,
    pub poll_baseline_ids: HashSet<String>,
    pub poll_total: Option<usize>,
    pub poll_error: String,
    pub poll_in_flight: bool,
}

impl LiveWatchState {
    fn from_spec(spec: &LiveWatchSpec) -> Self {
        Self {
            watch_id: spec.watch_id.clone(),
            league: spec.league.trim().to_string(),
            query_id: spec.query_id.trim().to_string(),
            live_url: spec.live_url.clone(),
            payload: spec.payload.clone(),
            label: spec.label.clone(),
            listings: Vec::new(),
            listing_ids: HashSet::new(),
            sold_ids: HashSet::new(),
            unread_ids: HashSet::new(),
            unread_count: 0,
            min_exalted: spec.min_exalted.max(0.0),
            cap_exalted: spec.cap_exalted.max(0.0),
            hide_above_cap: spec.hide_above_cap,
            connected: false,
            auth_ok: false,
            status: WatchStatus::Stopped,
            ws_ids_received: 0,
            fetch_errors: 0,
            last_fetch_error: String::new(),
            poll_initialized: false,
            poll_baseline_ids: HashSet::new(),
            poll_total: None,
            poll_error: String::new(),
            poll_in_flight: false,
        }
    }

    /// Check whether `exalted_value` passes this watch's Min–Max Exalted bounds.
    pub fn passes_price_bounds(&self, exalted_value: f64) -> bool {
        passes_price_bounds(
            exalted_value,
            self.min_exalted,
            self.cap_exalted,
            self.hide_above_cap,
        )
    }

    /// Check whether a listing should be highlighted as a deal (unsold and `0 < value <= cap`).
    pub fn is_deal(&self, listing: &TradeListing) -> bool {
        let sold = !listing.listing_id.is_empty() && self.sold_ids.contains(&listing.listing_id);
        !sold
            && self.cap_exalted > 0.0
            && listing.exalted_value > 0.0
            && listing.exalted_value <= self.cap_exalted
    }

    /// Insert new listings newest-first while applying dedup, Min–Max Exalted bounds,
    /// and the [`MAX_WATCH_ROWS`] cap. Returns the listings actually inserted.
    pub fn add_listings(
        &mut self,
        incoming: &[TradeListing],
        mark_unread: bool,
    ) -> Vec<TradeListing> {
        let mut inserted = Vec::new();
        for lst in incoming.iter().rev() {
            let lid = lst.listing_id.trim();
            if !lid.is_empty() && self.listing_ids.contains(lid) {
                continue;
            }
            if !self.passes_price_bounds(lst.exalted_value) {
                continue;
            }
            self.listings.insert(0, lst.clone());
            if !lid.is_empty() {
                self.listing_ids.insert(lid.to_string());
                if mark_unread && !self.sold_ids.contains(lid) {
                    self.unread_ids.insert(lid.to_string());
                    self.unread_count += 1;
                }
            } else if mark_unread {
                self.unread_count += 1;
            }
            while self.listings.len() > MAX_WATCH_ROWS {
                if let Some(dropped) = self.listings.pop() {
                    let did = dropped.listing_id.trim();
                    if !did.is_empty() {
                        self.listing_ids.remove(did);
                        if self.unread_ids.remove(did) {
                            self.unread_count = self.unread_count.saturating_sub(1);
                        }
                    }
                }
            }
            inserted.push(lst.clone());
        }
        if !inserted.is_empty() {
            self.last_fetch_error.clear();
            inserted.reverse();
        }
        inserted
    }

    /// Mark listing IDs as sold/gone and adjust unread counts accordingly.
    pub fn mark_gone(&mut self, gone_ids: &[String]) -> Vec<String> {
        let mut newly_gone = Vec::new();
        for raw in gone_ids {
            let g = raw.trim();
            if g.is_empty() {
                continue;
            }
            if self.sold_ids.insert(g.to_string()) {
                if self.unread_ids.remove(g) {
                    self.unread_count = self.unread_count.saturating_sub(1);
                }
                newly_gone.push(g.to_string());
            }
        }
        newly_gone
    }

    /// Clear unread state on this watch.
    pub fn mark_read(&mut self) {
        self.unread_ids.clear();
        self.unread_count = 0;
    }
}

struct WatchEntry {
    state: LiveWatchState,
    exclude_account: String,
    cancel: Option<watch::Sender<bool>>,
    task: Option<JoinHandle<()>>,
}

/// Multi-watch async WebSocket manager with `/fetch` hydration and 45s fallback HTTP polling.
///
/// Implements a custom `Debug` representation that always redacts `poesessid`.
#[derive(Clone)]
pub struct LiveWsManager {
    client: Trade2Client,
    ws_base_url: String,
    poesessid: Arc<RwLock<String>>,
    rates: Arc<RwLock<CurrencyRates>>,
    poll_enabled: Arc<AtomicBool>,
    poll_interval: Duration,
    watches: Arc<Mutex<HashMap<String, WatchEntry>>>,
    events: broadcast::Sender<LiveWsEvent>,
}

impl fmt::Debug for LiveWsManager {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let has_sess = self
            .poesessid
            .read()
            .map(|s| !s.is_empty())
            .unwrap_or(false);
        f.debug_struct("LiveWsManager")
            .field("ws_base_url", &self.ws_base_url)
            .field("poesessid", &if has_sess { "[REDACTED]" } else { "" })
            .field("poll_enabled", &self.poll_enabled.load(Ordering::Relaxed))
            .field("poll_interval", &self.poll_interval)
            .field("client", &self.client)
            .finish()
    }
}

impl LiveWsManager {
    /// Create a manager targeting the official `wss://pathofexile2.com` endpoint.
    pub fn new(client: Trade2Client, poesessid: impl Into<String>, rates: CurrencyRates) -> Self {
        Self::with_ws_base_url(client, DEFAULT_WS_BASE_URL, poesessid, rates)
    }

    /// Create a manager with a configurable WS base URL (e.g., for a local `TcpListener`).
    pub fn with_ws_base_url(
        client: Trade2Client,
        ws_base_url: impl Into<String>,
        poesessid: impl Into<String>,
        rates: CurrencyRates,
    ) -> Self {
        let (events, _) = broadcast::channel(256);
        Self {
            client,
            ws_base_url: ws_base_url.into().trim_end_matches('/').to_string(),
            poesessid: Arc::new(RwLock::new(poesessid.into().trim().to_string())),
            rates: Arc::new(RwLock::new(rates)),
            poll_enabled: Arc::new(AtomicBool::new(true)),
            poll_interval: FALLBACK_POLL_INTERVAL,
            watches: Arc::new(Mutex::new(HashMap::new())),
            events,
        }
    }

    /// Configure the HTTP fallback polling interval (default: 45s).
    pub fn with_poll_interval(mut self, interval: Duration) -> Self {
        self.poll_interval = interval;
        self
    }

    /// Enable or disable background HTTP fallback polling.
    pub fn set_poll_enabled(&self, enabled: bool) {
        self.poll_enabled.store(enabled, Ordering::Relaxed);
    }

    /// Update the `POESESSID` cookie used for new WebSocket handshakes and HTTP calls.
    pub fn set_poesessid(&self, poesessid: &str) {
        if let Ok(mut guard) = self.poesessid.write() {
            *guard = poesessid.trim().to_string();
        }
        self.client.set_poesessid(poesessid);
    }

    /// Update currency conversion rates used when hydrating listings.
    pub fn set_rates(&self, rates: CurrencyRates) {
        if let Ok(mut guard) = self.rates.write() {
            *guard = rates;
        }
    }

    /// Subscribe to real-time [`LiveWsEvent`] updates from all watches.
    pub fn subscribe(&self) -> broadcast::Receiver<LiveWsEvent> {
        self.events.subscribe()
    }

    /// Return a cloned snapshot of a watch's current state.
    pub async fn watch_state(&self, watch_id: &str) -> Option<LiveWatchState> {
        let guard = self.watches.lock().await;
        guard.get(watch_id).map(|e| e.state.clone())
    }

    /// Return cloned snapshots of all registered watches.
    pub async fn all_watch_states(&self) -> Vec<LiveWatchState> {
        let guard = self.watches.lock().await;
        guard.values().map(|e| e.state.clone()).collect()
    }

    /// Count watches that are currently connected or authenticating/live.
    pub async fn active_watch_count(&self) -> usize {
        let guard = self.watches.lock().await;
        guard
            .values()
            .filter(|e| {
                e.state.connected
                    || e.state.auth_ok
                    || matches!(
                        e.state.status,
                        WatchStatus::Connecting | WatchStatus::Authenticating
                    )
            })
            .count()
    }

    /// Register or update a watch and optionally open its WebSocket task immediately.
    pub async fn add_or_update_watch(&self, spec: LiveWatchSpec, auto_open: bool) -> String {
        let watch_id = spec.watch_id.clone();

        // Stop any previously running task outside the lock.
        let prev = {
            let mut guard = self.watches.lock().await;
            let prev_handle = guard.get_mut(&watch_id).and_then(|e| {
                let c = e.cancel.take();
                let t = e.task.take();
                c.zip(t)
            });
            let mut state = LiveWatchState::from_spec(&spec);
            let sess_empty = self.current_poesessid().is_empty();
            if sess_empty {
                state.status = WatchStatus::NoSess;
            }
            guard.insert(
                watch_id.clone(),
                WatchEntry {
                    state,
                    exclude_account: spec.exclude_account.clone(),
                    cancel: None,
                    task: None,
                },
            );
            prev_handle
        };
        if let Some((cancel_tx, handle)) = prev {
            let _ = cancel_tx.send(true);
            let _ = handle.await;
        }

        if auto_open && !spec.league.trim().is_empty() && !spec.query_id.trim().is_empty() {
            let _ = self.start_watch(&watch_id).await;
        }
        watch_id
    }

    /// Open (or restart) the WebSocket loop for an existing watch.
    pub async fn start_watch(&self, watch_id: &str) -> Result<(), String> {
        let sess = self.current_poesessid();
        if sess.is_empty() {
            let mut guard = self.watches.lock().await;
            if let Some(entry) = guard.get_mut(watch_id) {
                entry.state.status = WatchStatus::NoSess;
            }
            return Err("POESESSID is required for Live Search WebSocket.".to_string());
        }

        let (prev, league, query_id) = {
            let mut guard = self.watches.lock().await;
            let Some(entry) = guard.get_mut(watch_id) else {
                return Err(format!("unknown watch_id: {watch_id}"));
            };
            let prev_handle = entry.cancel.take().zip(entry.task.take());
            let league = entry.state.league.clone();
            let query_id = entry.state.query_id.clone();
            entry.state.status = WatchStatus::Connecting;
            (prev_handle, league, query_id)
        };
        if let Some((cancel_tx, handle)) = prev {
            let _ = cancel_tx.send(true);
            let _ = handle.await;
        }

        if league.is_empty() || query_id.is_empty() {
            return Err("watch is missing league or query_id".to_string());
        }

        let (cancel_tx, cancel_rx) = watch::channel(false);
        let mgr = self.clone();
        let wid = watch_id.to_string();
        let handle = tokio::spawn(async move {
            mgr.run_watch_task(wid, league, query_id, cancel_rx).await;
        });

        let mut guard = self.watches.lock().await;
        if let Some(entry) = guard.get_mut(watch_id) {
            entry.cancel = Some(cancel_tx);
            entry.task = Some(handle);
        } else {
            drop(guard);
            let _ = cancel_tx.send(true);
            let _ = handle.await;
        }
        Ok(())
    }

    /// Stop a single watch's WebSocket connection and wait for task shutdown.
    pub async fn stop_watch(&self, watch_id: &str) {
        let task_pair = {
            let mut guard = self.watches.lock().await;
            guard.get_mut(watch_id).and_then(|e| {
                e.state.connected = false;
                e.state.auth_ok = false;
                e.state.status = WatchStatus::Stopped;
                e.cancel.take().zip(e.task.take())
            })
        };
        if let Some((cancel_tx, handle)) = task_pair {
            let _ = cancel_tx.send(true);
            let _ = handle.await;
        }
    }

    /// Stop and remove a watch completely.
    pub async fn remove_watch(&self, watch_id: &str) -> bool {
        let removed = {
            let mut guard = self.watches.lock().await;
            guard.remove(watch_id)
        };
        if let Some(mut entry) = removed {
            if let Some((cancel_tx, handle)) = entry.cancel.take().zip(entry.task.take()) {
                let _ = cancel_tx.send(true);
                let _ = handle.await;
            }
            true
        } else {
            false
        }
    }

    /// Stop all active watch WebSocket connections.
    pub async fn stop_all(&self) {
        let tasks: Vec<(watch::Sender<bool>, JoinHandle<()>)> = {
            let mut guard = self.watches.lock().await;
            guard
                .values_mut()
                .filter_map(|e| {
                    e.state.connected = false;
                    e.state.auth_ok = false;
                    e.state.status = WatchStatus::Stopped;
                    e.cancel.take().zip(e.task.take())
                })
                .collect()
        };
        for (cancel_tx, _) in &tasks {
            let _ = cancel_tx.send(true);
        }
        for (_, handle) in tasks {
            let _ = handle.await;
        }
    }

    /// Execute one safe HTTP fallback poll for `watch_id`.
    ///
    /// First automatic poll (`force_show = false`) silently populates `poll_baseline_ids`
    /// without emitting `NewListings`, matching `live_search_window.py:add_polled_listings`.
    pub async fn trigger_watch_poll(&self, watch_id: &str, force_show: bool) -> usize {
        let snapshot = {
            let mut guard = self.watches.lock().await;
            let Some(entry) = guard.get_mut(watch_id) else {
                return 0;
            };
            if entry.state.poll_in_flight {
                return 0;
            }
            let Some(payload) = entry.state.payload.clone() else {
                return 0;
            };
            entry.state.poll_in_flight = true;
            entry.state.poll_error.clear();
            (
                entry.state.league.clone(),
                entry.state.query_id.clone(),
                payload,
                entry.exclude_account.clone(),
            )
        };

        let (league, query_id, payload, exclude_account) = snapshot;
        let rates = self.current_rates();
        let res = self
            .client
            .poll_newest_listings(&league, &payload, &rates, 10, &exclude_account)
            .await;

        let event_to_emit = {
            let mut guard = self.watches.lock().await;
            let Some(entry) = guard.get_mut(watch_id) else {
                return 0;
            };
            entry.state.poll_in_flight = false;

            if let Some(err) = res.error {
                entry.state.poll_error = err.trim().to_string();
                return 0;
            }
            entry.state.poll_error.clear();
            entry.state.poll_total = Some(res.total);

            if !entry.state.poll_initialized {
                entry.state.poll_initialized = true;
                for lst in &res.listings {
                    let lid = lst.listing_id.trim();
                    if !lid.is_empty() {
                        entry.state.poll_baseline_ids.insert(lid.to_string());
                    }
                }
                if force_show && !res.listings.is_empty() {
                    let slice = &res.listings[..res.listings.len().min(5)];
                    let added = entry.state.add_listings(slice, false);
                    let count = added.len();
                    let ev = (!added.is_empty()).then(|| LiveWsEvent::NewListings {
                        watch_id: watch_id.to_string(),
                        query_id,
                        listings: added,
                        source: ListingSource::FallbackPoll,
                    });
                    (count, ev)
                } else {
                    let ev = Some(LiveWsEvent::PollBaselineInitialized {
                        watch_id: watch_id.to_string(),
                        baseline_count: entry.state.poll_baseline_ids.len(),
                        total: res.total,
                    });
                    (0, ev)
                }
            } else {
                let mut new_items = Vec::new();
                for lst in &res.listings {
                    let lid = lst.listing_id.trim();
                    if !lid.is_empty()
                        && (entry.state.poll_baseline_ids.contains(lid)
                            || entry.state.listing_ids.contains(lid))
                    {
                        continue;
                    }
                    if !lid.is_empty() {
                        entry.state.poll_baseline_ids.insert(lid.to_string());
                    }
                    new_items.push(lst.clone());
                }

                if !new_items.is_empty() {
                    let added = entry.state.add_listings(&new_items, true);
                    let count = added.len();
                    let ev = (!added.is_empty()).then(|| LiveWsEvent::NewListings {
                        watch_id: watch_id.to_string(),
                        query_id,
                        listings: added,
                        source: ListingSource::FallbackPoll,
                    });
                    (count, ev)
                } else if force_show && entry.state.listings.is_empty() && !res.listings.is_empty()
                {
                    let slice = &res.listings[..res.listings.len().min(5)];
                    let added = entry.state.add_listings(slice, false);
                    let count = added.len();
                    let ev = (!added.is_empty()).then(|| LiveWsEvent::NewListings {
                        watch_id: watch_id.to_string(),
                        query_id,
                        listings: added,
                        source: ListingSource::FallbackPoll,
                    });
                    (count, ev)
                } else {
                    (0, None)
                }
            }
        };

        let (count, maybe_ev) = event_to_emit;
        if let Some(ev) = maybe_ev {
            let _ = self.events.send(ev);
        }
        count
    }

    fn current_poesessid(&self) -> String {
        self.poesessid.read().map(|s| s.clone()).unwrap_or_default()
    }

    fn current_rates(&self) -> CurrencyRates {
        self.rates.read().map(|r| r.clone()).unwrap_or_default()
    }

    async fn run_watch_task(
        &self,
        watch_id: String,
        league: String,
        query_id: String,
        mut cancel_rx: watch::Receiver<bool>,
    ) {
        let sess = self.current_poesessid();
        let url = build_live_ws_url_with_base(&self.ws_base_url, &league, &query_id);
        let request = match build_live_ws_request(&url, &sess) {
            Ok(req) => req,
            Err(msg) => {
                self.record_ws_error(&watch_id, msg, None).await;
                return;
            }
        };

        let connect_res = tokio::select! {
            biased;
            _ = cancel_rx.changed() => {
                return;
            }
            res = tokio_tungstenite::connect_async(request) => res,
        };

        let (ws_stream, _resp) = match connect_res {
            Ok(pair) => pair,
            Err(err) => {
                let (status_opt, watch_status, msg) = match &err {
                    tokio_tungstenite::tungstenite::Error::Http(resp) => {
                        let code = resp.status().as_u16();
                        if code == 401 {
                            (Some(401), WatchStatus::Http401, "HTTP 401".to_string())
                        } else if code == 403 {
                            (Some(403), WatchStatus::Http403, "HTTP 403".to_string())
                        } else {
                            (
                                Some(code),
                                WatchStatus::Error(format!("HTTP {code}")),
                                format!("HTTP {code}"),
                            )
                        }
                    }
                    other => {
                        let clean = redact_secret(&other.to_string(), &sess);
                        (None, WatchStatus::Error(clean.clone()), clean)
                    }
                };
                {
                    let mut guard = self.watches.lock().await;
                    if let Some(entry) = guard.get_mut(&watch_id) {
                        entry.state.connected = false;
                        entry.state.auth_ok = false;
                        entry.state.status = watch_status;
                    }
                }
                let _ = self.events.send(LiveWsEvent::Error {
                    watch_id: watch_id.clone(),
                    message: msg,
                    http_status: status_opt,
                });
                return;
            }
        };

        {
            let mut guard = self.watches.lock().await;
            if let Some(entry) = guard.get_mut(&watch_id) {
                entry.state.connected = true;
                entry.state.auth_ok = false;
                entry.state.status = WatchStatus::Authenticating;
            }
        }
        let _ = self.events.send(LiveWsEvent::Connected {
            watch_id: watch_id.clone(),
        });

        let (mut write, mut read) = ws_stream.split();
        let mut poll_tick =
            tokio::time::interval_at(Instant::now() + self.poll_interval, self.poll_interval);
        poll_tick.set_missed_tick_behavior(MissedTickBehavior::Delay);

        loop {
            tokio::select! {
                biased;
                _ = cancel_rx.changed() => {
                    let _ = tokio::time::timeout(
                        Duration::from_millis(250),
                        write.send(Message::Close(None)),
                    ).await;
                    break;
                }
                maybe_msg = read.next() => {
                    match maybe_msg {
                        Some(Ok(Message::Text(text))) => {
                            self.handle_text_frame(&watch_id, &league, &query_id, text.as_str()).await;
                        }
                        Some(Ok(Message::Ping(payload))) => {
                            if write.send(Message::Pong(payload)).await.is_err() {
                                break;
                            }
                        }
                        Some(Ok(Message::Close(_))) | None => {
                            break;
                        }
                        Some(Err(err)) => {
                            let clean = redact_secret(&err.to_string(), &sess);
                            self.record_ws_error(&watch_id, clean, None).await;
                            break;
                        }
                        Some(Ok(_)) => {}
                    }
                }
                _ = poll_tick.tick() => {
                    if self.poll_enabled.load(Ordering::Relaxed) && !self.current_poesessid().is_empty() {
                        let should_poll = {
                            let guard = self.watches.lock().await;
                            guard.get(&watch_id).is_some_and(|e| {
                                !e.state.status.is_auth_blocked()
                                    && e.state.payload.is_some()
                                    && !e.state.poll_in_flight
                            })
                        };
                        if should_poll {
                            let _ = self.trigger_watch_poll(&watch_id, false).await;
                        }
                    }
                }
            }
        }

        let was_connected = {
            let mut guard = self.watches.lock().await;
            if let Some(entry) = guard.get_mut(&watch_id) {
                let was = entry.state.connected;
                entry.state.connected = false;
                entry.state.auth_ok = false;
                if matches!(
                    entry.state.status,
                    WatchStatus::Live | WatchStatus::Connecting | WatchStatus::Authenticating
                ) {
                    entry.state.status = WatchStatus::Stopped;
                }
                was
            } else {
                false
            }
        };
        if was_connected {
            let _ = self.events.send(LiveWsEvent::Disconnected { watch_id });
        }
    }

    async fn record_ws_error(&self, watch_id: &str, message: String, http_status: Option<u16>) {
        {
            let mut guard = self.watches.lock().await;
            if let Some(entry) = guard.get_mut(watch_id) {
                entry.state.connected = false;
                entry.state.auth_ok = false;
                entry.state.status = WatchStatus::Error(message.clone());
            }
        }
        let _ = self.events.send(LiveWsEvent::Error {
            watch_id: watch_id.to_string(),
            message,
            http_status,
        });
    }

    async fn handle_text_frame(&self, watch_id: &str, league: &str, query_id: &str, raw: &str) {
        let Some(frame) = parse_ws_frame(raw) else {
            return;
        };

        // 1. Auth transitions
        if let Some(auth_ok) = frame.auth {
            {
                let mut guard = self.watches.lock().await;
                if let Some(entry) = guard.get_mut(watch_id) {
                    if auth_ok {
                        entry.state.auth_ok = true;
                        entry.state.connected = true;
                        entry.state.status = WatchStatus::Live;
                    } else {
                        entry.state.auth_ok = false;
                        entry.state.status = WatchStatus::Http401;
                    }
                }
            }
            let _ = self.events.send(LiveWsEvent::Auth {
                watch_id: watch_id.to_string(),
                ok: auth_ok,
            });
        }

        // 2. Server-sent error message
        if let Some(err_msg) = frame.error {
            let clean = redact_secret(&err_msg, &self.current_poesessid());
            {
                let mut guard = self.watches.lock().await;
                if let Some(entry) = guard.get_mut(watch_id) {
                    entry.state.last_fetch_error = clean.clone();
                }
            }
            let _ = self.events.send(LiveWsEvent::Error {
                watch_id: watch_id.to_string(),
                message: clean,
                http_status: None,
            });
        }

        // 3. New listing IDs (already capped at 10) -> hydrate via /fetch outside lock
        if !frame.new_ids.is_empty() {
            let (payload, exclude_account) = {
                let mut guard = self.watches.lock().await;
                let Some(entry) = guard.get_mut(watch_id) else {
                    return;
                };
                entry.state.ws_ids_received += frame.new_ids.len();
                (entry.state.payload.clone(), entry.exclude_account.clone())
            };

            let rates = self.current_rates();
            let fetch_res = self
                .client
                .fetch_listings_by_ids_detailed(
                    league,
                    query_id,
                    &frame.new_ids,
                    &rates,
                    payload.as_ref(),
                    &exclude_account,
                )
                .await;

            if !fetch_res.error.is_empty() {
                {
                    let mut guard = self.watches.lock().await;
                    if let Some(entry) = guard.get_mut(watch_id) {
                        entry.state.fetch_errors += 1;
                        entry.state.last_fetch_error = fetch_res.error.clone();
                    }
                }
                let _ = self.events.send(LiveWsEvent::FetchError {
                    watch_id: watch_id.to_string(),
                    query_id: query_id.to_string(),
                    error: fetch_res.error,
                    http_status: fetch_res.http_status,
                });
            } else {
                let added = {
                    let mut guard = self.watches.lock().await;
                    guard
                        .get_mut(watch_id)
                        .map(|entry| entry.state.add_listings(&fetch_res.listings, true))
                        .unwrap_or_default()
                };
                if !added.is_empty() {
                    let _ = self.events.send(LiveWsEvent::NewListings {
                        watch_id: watch_id.to_string(),
                        query_id: query_id.to_string(),
                        listings: added,
                        source: ListingSource::WebSocket,
                    });
                }
            }
        }

        // 4. Gone listing IDs
        if !frame.gone_ids.is_empty() {
            let newly_gone = {
                let mut guard = self.watches.lock().await;
                guard
                    .get_mut(watch_id)
                    .map(|entry| entry.state.mark_gone(&frame.gone_ids))
                    .unwrap_or_default()
            };
            if !newly_gone.is_empty() {
                let _ = self.events.send(LiveWsEvent::Gone {
                    watch_id: watch_id.to_string(),
                    gone_ids: newly_gone,
                });
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_listing(id: &str, ex: f64) -> TradeListing {
        TradeListing {
            listing_id: id.to_string(),
            seller: format!("Seller-{id}"),
            indexed: "2026-12-22T00:00:00Z".to_string(),
            age_text: "1m".to_string(),
            original_amount: ex,
            original_currency: "exalted".to_string(),
            exalted_value: ex,
            divine_value: ex / 300.0,
            sale_type: "securable".to_string(),
            gold_fee: Some(100),
            item_name: "Gold Ring".to_string(),
            item_level: Some(80),
            corrupted: false,
            seller_url: String::new(),
            parsed_item: None,
            hideout_token: String::new(),
            whisper_token: String::new(),
            whisper_text: String::new(),
            continue_token: String::new(),
            note: String::new(),
            icon_url: String::new(),
        }
    }

    #[test]
    fn build_ws_request_sets_required_headers_and_omits_empty_cookie() {
        let url = build_live_ws_url_with_base("ws://127.0.0.1:9001", "Rise of the Abyssal", "Q123");
        assert_eq!(
            url,
            "ws://127.0.0.1:9001/api/trade/live/poe2/Rise%20of%20the%20Abyssal/Q123"
        );

        let req = build_live_ws_request(&url, "sess_abc").unwrap();
        assert_eq!(
            req.headers().get(ORIGIN).unwrap().to_str().unwrap(),
            "https://pathofexile2.com"
        );
        assert_eq!(
            req.headers().get(USER_AGENT).unwrap().to_str().unwrap(),
            format!("poe2-exalt-overlay/{APP_VERSION}")
        );
        assert_eq!(
            req.headers().get(COOKIE).unwrap().to_str().unwrap(),
            "POESESSID=sess_abc"
        );

        let req_no_sess = build_live_ws_request(&url, "   ").unwrap();
        assert!(req_no_sess.headers().get(COOKIE).is_none());
    }

    #[test]
    fn parse_ws_frame_caps_new_ids_at_10() {
        let ids: Vec<String> = (1..=15).map(|i| format!("id_{i}")).collect();
        let raw = serde_json::json!({
            "auth": true,
            "new": ids,
            "gone": ["old1", "  ", "old2"],
            "error": "minor warning"
        })
        .to_string();

        let frame = parse_ws_frame(&raw).unwrap();
        assert_eq!(frame.auth, Some(true));
        assert_eq!(frame.new_ids.len(), 10);
        assert_eq!(frame.new_ids[0], "id_1");
        assert_eq!(frame.new_ids[9], "id_10");
        assert_eq!(frame.gone_ids, vec!["old1", "old2"]);
        assert_eq!(frame.error.as_deref(), Some("minor warning"));
    }

    #[test]
    fn min_max_exalted_bounds_and_gone_tracking_work() {
        let spec = LiveWatchSpec {
            watch_id: "w1".to_string(),
            league: "Standard".to_string(),
            query_id: "Q1".to_string(),
            live_url: String::new(),
            payload: None,
            label: "Ring".to_string(),
            min_exalted: 10.0,
            cap_exalted: 50.0,
            hide_above_cap: true,
            exclude_account: String::new(),
        };
        let mut st = LiveWatchState::from_spec(&spec);
        let added = st.add_listings(
            &[
                sample_listing("low", 5.0),
                sample_listing("ok1", 10.0),
                sample_listing("ok2", 50.0),
                sample_listing("high", 51.0),
            ],
            true,
        );
        let added_ids: Vec<&str> = added.iter().map(|l| l.listing_id.as_str()).collect();
        assert_eq!(added_ids, vec!["ok1", "ok2"]);
        assert_eq!(st.unread_count, 2);

        let gone = st.mark_gone(&["ok1".to_string()]);
        assert_eq!(gone, vec!["ok1"]);
        assert!(st.sold_ids.contains("ok1"));
        assert_eq!(st.unread_count, 1);
    }

    #[test]
    fn debug_redacts_poesessid() {
        let secret = "ws_super_secret_98765";
        let mgr = LiveWsManager::new(Trade2Client::new(secret), secret, CurrencyRates::default());
        let dbg = format!("{mgr:?}");
        assert!(!dbg.contains(secret));
        assert!(dbg.contains("[REDACTED]"));
    }
}

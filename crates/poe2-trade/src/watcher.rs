//! Passive, rate-limit-safe live Trade2 search watcher.
//!
//! Ported from `poe2_exalt_overlay/live_watcher.py`.
//!
//! Safety guarantees:
//! - Enforces [`MIN_POLL_INTERVAL_S`] (`45`) seconds between polls per rule.
//! - Deduplicates listings by `listing_id` using a 1,000-ID FIFO dedup ring.
//! - Automatically pauses a rule when HTTP 403 or 429 is returned.
//! - NEVER auto-buys, auto-whispers, or auto-teleports.

use poe2_core::config::get_config_dir;
use poe2_core::data_loader::atomic_write_text;
use poe2_core::models::{TradeListing, TradeSearchResult};
use poe2_core::text::round_py;
use serde::{Deserialize, Deserializer, Serialize, Serializer};
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet, VecDeque};
use std::path::{Path, PathBuf};

/// Minimum allowed poll interval per watch rule (seconds).
pub const MIN_POLL_INTERVAL_S: u64 = 45;

/// Maximum clamped poll interval per watch rule (seconds).
pub const MAX_POLL_INTERVAL_S: u64 = 300;

/// Default watcher persistence filename inside the config directory.
pub const DEFAULT_WATCHER_FILENAME: &str = "live_watcher.json";

/// Maximum listing IDs retained per rule's dedup ring.
pub const MAX_SEEN_IDS: usize = 1000;

/// Maximum recent hits retained in memory.
pub const MAX_HITS: usize = 200;

/// Clamp a poll interval into safe Trade2 bounds (`45..=300` seconds).
pub fn clamp_poll_interval(interval_s: f64) -> u64 {
    if !interval_s.is_finite() {
        return 60;
    }
    let rounded = round_py(interval_s, 0);
    if rounded <= MIN_POLL_INTERVAL_S as f64 {
        MIN_POLL_INTERVAL_S
    } else if rounded >= MAX_POLL_INTERVAL_S as f64 {
        MAX_POLL_INTERVAL_S
    } else {
        rounded as u64
    }
}

fn is_word_byte(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'_'
}

fn contains_word(haystack: &str, needle: &str) -> bool {
    let bytes = haystack.as_bytes();
    let nbytes = needle.as_bytes();
    if nbytes.is_empty() || nbytes.len() > bytes.len() {
        return false;
    }
    let mut start = 0;
    while let Some(rel) = haystack[start..].find(needle) {
        let idx = start + rel;
        let end = idx + nbytes.len();
        let left_ok = idx == 0 || !is_word_byte(bytes[idx - 1]);
        let right_ok = end == bytes.len() || !is_word_byte(bytes[end]);
        if left_ok && right_ok {
            return true;
        }
        start = idx + 1;
    }
    false
}

fn contains_rate_limit_phrase(low: &str) -> bool {
    let mut start = 0;
    while let Some(rel) = low[start..].find("rate") {
        let rest = &low[start + rel + 4..];
        let trimmed = rest.trim_start_matches(|c: char| c.is_whitespace() || c == '_' || c == '-');
        if trimmed.starts_with("limit") {
            return true;
        }
        start += rel + 4;
    }
    false
}

fn is_rate_limit_error(err: &str) -> bool {
    let low = err.to_lowercase();
    contains_word(&low, "429")
        || contains_rate_limit_phrase(&low)
        || low.contains("too many requests")
}

fn is_forbidden_error(err: &str) -> bool {
    let low = err.to_lowercase();
    contains_word(&low, "403")
        || low.contains("forbidden")
        || low.contains("cloudflare")
        || low.contains("access denied")
}

/// A single passive Trade2 search watch rule.
#[derive(Debug, Clone, PartialEq)]
pub struct WatchRule {
    pub rule_id: String,
    pub name: String,
    pub league: String,
    pub query_payload: Value,
    pub max_price_ex: Option<f64>,
    pub interval_s: u64,
    pub enabled: bool,
    pub last_seen_ids: HashSet<String>,
    seen_order: VecDeque<String>,
    pub last_checked_at: f64,
    pub hit_count: usize,
    pub status: String,
}

#[derive(Serialize, Deserialize)]
struct WatchRuleWire {
    #[serde(default)]
    rule_id: String,
    #[serde(default)]
    name: String,
    #[serde(default)]
    league: String,
    #[serde(default)]
    query_payload: Value,
    #[serde(default)]
    max_price_ex: Option<Value>,
    #[serde(default)]
    interval_s: Option<u64>,
    #[serde(default = "default_true")]
    enabled: bool,
    #[serde(default)]
    last_seen_ids: Vec<String>,
    #[serde(default)]
    last_checked_at: f64,
    #[serde(default)]
    hit_count: usize,
    #[serde(default)]
    status: String,
}

fn default_true() -> bool {
    true
}

fn normalize_max_price_value(val: Option<Value>) -> Option<f64> {
    let parsed = match val? {
        Value::Number(n) => n.as_f64(),
        Value::String(s) => s.trim().parse::<f64>().ok(),
        _ => None,
    }?;
    (parsed.is_finite() && parsed > 0.0).then_some(parsed)
}

impl WatchRule {
    /// Construct a new normalized [`WatchRule`] with `interval_s >= 45`.
    pub fn new(
        rule_id: impl Into<String>,
        name: impl Into<String>,
        league: impl Into<String>,
        query_payload: Value,
        max_price_ex: Option<f64>,
        interval_s: u64,
    ) -> Self {
        let mut rule = Self {
            rule_id: rule_id.into().trim().to_string(),
            name: {
                let n = name.into().trim().to_string();
                if n.is_empty() {
                    "Rule".to_string()
                } else {
                    n
                }
            },
            league: league.into().trim().to_string(),
            query_payload: if query_payload.is_object() {
                query_payload
            } else {
                json!({})
            },
            max_price_ex: max_price_ex.filter(|v| v.is_finite() && *v > 0.0),
            interval_s: if interval_s == 0 {
                60
            } else {
                interval_s.max(MIN_POLL_INTERVAL_S)
            },
            enabled: true,
            last_seen_ids: HashSet::new(),
            seen_order: VecDeque::new(),
            last_checked_at: 0.0,
            hit_count: 0,
            status: "idle".to_string(),
        };
        rule.normalize();
        rule
    }

    fn normalize(&mut self) {
        self.interval_s = if self.interval_s == 0 {
            60
        } else {
            self.interval_s.max(MIN_POLL_INTERVAL_S)
        };
        if !self.query_payload.is_object() {
            self.query_payload = json!({});
        }
        self.max_price_ex = self.max_price_ex.filter(|v| v.is_finite() && *v > 0.0);
        self.reconcile_seen_ring();
    }

    fn record_seen(&mut self, id: &str) -> bool {
        let clean = id.trim();
        if clean.is_empty() || self.last_seen_ids.contains(clean) {
            return false;
        }
        self.last_seen_ids.insert(clean.to_string());
        self.seen_order.push_back(clean.to_string());
        self.trim_seen_ring();
        true
    }

    fn reconcile_seen_ring(&mut self) {
        self.seen_order.retain(|id| self.last_seen_ids.contains(id));
        let in_order: HashSet<String> = self.seen_order.iter().cloned().collect();
        let mut extras: Vec<String> = self
            .last_seen_ids
            .iter()
            .filter(|id| !in_order.contains(*id))
            .cloned()
            .collect();
        extras.sort();
        for id in extras {
            self.seen_order.push_back(id);
        }
        self.trim_seen_ring();
    }

    fn trim_seen_ring(&mut self) {
        while self.seen_order.len() > MAX_SEEN_IDS {
            if let Some(evicted) = self.seen_order.pop_front() {
                self.last_seen_ids.remove(&evicted);
            }
        }
    }

    /// Return whether `listing_id` is currently tracked in the 1,000-ID dedup ring.
    pub fn has_seen(&self, listing_id: &str) -> bool {
        self.last_seen_ids.contains(listing_id.trim())
    }

    /// Return the current number of listing IDs in the dedup ring.
    pub fn seen_count(&self) -> usize {
        self.last_seen_ids.len()
    }
}

impl Serialize for WatchRule {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        let mut ordered: Vec<String> = self
            .seen_order
            .iter()
            .filter(|id| self.last_seen_ids.contains(*id))
            .cloned()
            .collect();
        if ordered.len() != self.last_seen_ids.len() {
            let in_order: HashSet<String> = ordered.iter().cloned().collect();
            let mut extras: Vec<String> = self
                .last_seen_ids
                .iter()
                .filter(|id| !in_order.contains(*id))
                .cloned()
                .collect();
            extras.sort();
            ordered.extend(extras);
        }
        if ordered.len() > MAX_SEEN_IDS {
            ordered = ordered.split_off(ordered.len() - MAX_SEEN_IDS);
        }

        let wire = WatchRuleWire {
            rule_id: self.rule_id.clone(),
            name: self.name.clone(),
            league: self.league.clone(),
            query_payload: if self.query_payload.is_object() {
                self.query_payload.clone()
            } else {
                json!({})
            },
            max_price_ex: self.max_price_ex.map(|v| json!(v)),
            interval_s: Some(self.interval_s.max(MIN_POLL_INTERVAL_S)),
            enabled: self.enabled,
            last_seen_ids: ordered,
            last_checked_at: self.last_checked_at,
            hit_count: self.hit_count,
            status: self.status.clone(),
        };
        wire.serialize(serializer)
    }
}

impl<'de> Deserialize<'de> for WatchRule {
    fn deserialize<D>(deserializer: D) -> Result<Self, D::Error>
    where
        D: Deserializer<'de>,
    {
        let wire = WatchRuleWire::deserialize(deserializer)?;
        let mut last_seen_ids = HashSet::new();
        let mut seen_order = VecDeque::new();
        for raw in wire.last_seen_ids {
            let clean = raw.trim();
            if !clean.is_empty() && last_seen_ids.insert(clean.to_string()) {
                seen_order.push_back(clean.to_string());
            }
        }
        while seen_order.len() > MAX_SEEN_IDS {
            if let Some(evicted) = seen_order.pop_front() {
                last_seen_ids.remove(&evicted);
            }
        }

        let name = {
            let trimmed = wire.name.trim();
            if trimmed.is_empty() {
                "Rule".to_string()
            } else {
                trimmed.to_string()
            }
        };
        let status = {
            let trimmed = wire.status.trim();
            if trimmed.is_empty() {
                "idle".to_string()
            } else {
                trimmed.to_string()
            }
        };
        let raw_interval = wire.interval_s.unwrap_or(60);
        let interval_s = if raw_interval == 0 {
            60
        } else {
            raw_interval.max(MIN_POLL_INTERVAL_S)
        };

        Ok(WatchRule {
            rule_id: wire.rule_id.trim().to_string(),
            name,
            league: wire.league.trim().to_string(),
            query_payload: if wire.query_payload.is_object() {
                wire.query_payload
            } else {
                json!({})
            },
            max_price_ex: normalize_max_price_value(wire.max_price_ex),
            interval_s,
            enabled: wire.enabled,
            last_seen_ids,
            seen_order,
            last_checked_at: wire.last_checked_at,
            hit_count: wire.hit_count,
            status,
        })
    }
}

/// A newly discovered listing matching a [`WatchRule`] (passive alert only).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct WatchHit {
    pub rule_id: String,
    pub rule_name: String,
    pub listing: TradeListing,
    pub found_at: f64,
}

#[derive(Serialize, Deserialize)]
struct WatcherFile {
    #[serde(default = "default_version")]
    version: u32,
    #[serde(default)]
    rules: Vec<Value>,
}

fn default_version() -> u32 {
    1
}

/// Manages passive Trade2 watch rules, polling intervals, 1,000-ID dedup ring, and atomic JSON persistence.
#[derive(Debug, Clone)]
pub struct LiveSearchWatcher {
    path: PathBuf,
    rule_order: Vec<String>,
    rules: HashMap<String, WatchRule>,
    hits: Vec<WatchHit>,
}

impl Default for LiveSearchWatcher {
    fn default() -> Self {
        Self::new(None)
    }
}

impl LiveSearchWatcher {
    /// Create a watcher persisted at `path` (or the default config directory location).
    pub fn new(path: Option<PathBuf>) -> Self {
        Self {
            path: path.unwrap_or_else(|| get_config_dir().join(DEFAULT_WATCHER_FILENAME)),
            rule_order: Vec::new(),
            rules: HashMap::new(),
            hits: Vec::new(),
        }
    }

    /// Return the JSON persistence path.
    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Return all watch rules in insertion order.
    pub fn rules(&self) -> Vec<&WatchRule> {
        self.rule_order
            .iter()
            .filter_map(|id| self.rules.get(id))
            .collect()
    }

    /// Return recent passive watch hits (newest first).
    pub fn hits(&self) -> &[WatchHit] {
        &self.hits
    }

    /// Lookup a single rule by ID.
    pub fn get_rule(&self, rule_id: &str) -> Option<&WatchRule> {
        self.rules.get(rule_id)
    }

    /// Insert or replace a watch rule, clamping `interval_s` to at least `45`.
    pub fn add_rule(&mut self, mut rule: WatchRule) -> &WatchRule {
        rule.normalize();
        let rid = rule.rule_id.clone();
        if !self.rules.contains_key(&rid) {
            self.rule_order.push(rid.clone());
        }
        self.rules.insert(rid.clone(), rule);
        self.rules.get(&rid).expect("just inserted")
    }

    /// Remove a rule by ID, returning `true` if it existed.
    pub fn remove_rule(&mut self, rule_id: &str) -> bool {
        if self.rules.remove(rule_id).is_some() {
            self.rule_order.retain(|id| id != rule_id);
            true
        } else {
            false
        }
    }

    /// Enable or pause a watch rule while preserving `paused_403` / `paused_429` reasons when disabling.
    pub fn set_rule_enabled(&mut self, rule_id: &str, enabled: bool) -> bool {
        let Some(rule) = self.rules.get_mut(rule_id) else {
            return false;
        };
        rule.enabled = enabled;
        if enabled {
            if rule.status.starts_with("paused") {
                rule.status = "idle".to_string();
            }
        } else if !rule.status.starts_with("paused_4") {
            rule.status = "paused".to_string();
        }
        true
    }

    /// Clear recorded hit history.
    pub fn clear_hits(&mut self) {
        self.hits.clear();
    }

    /// Return enabled rules whose safe cooldown window (`>= 45s`) has elapsed.
    pub fn due_rules(&self, now: f64) -> Vec<&WatchRule> {
        self.rule_order
            .iter()
            .filter_map(|id| self.rules.get(id))
            .filter(|rule| {
                if !rule.enabled {
                    return false;
                }
                let min_wait = rule.interval_s.max(MIN_POLL_INTERVAL_S) as f64;
                rule.last_checked_at <= 0.0 || (now - rule.last_checked_at) >= min_wait
            })
            .collect()
    }

    /// Process a Trade2 search response, dedup listings through the 1,000-ID ring,
    /// and auto-pause on HTTP 403 / 429.
    pub fn record_poll_result(
        &mut self,
        rule_id: &str,
        result: &TradeSearchResult,
        now: f64,
    ) -> Vec<WatchHit> {
        let Some(rule) = self.rules.get_mut(rule_id) else {
            return Vec::new();
        };

        rule.last_checked_at = now;
        rule.reconcile_seen_ring();

        if let Some(err) = result
            .error
            .as_deref()
            .map(str::trim)
            .filter(|s| !s.is_empty())
        {
            if is_rate_limit_error(err) {
                rule.enabled = false;
                rule.status = "paused_429".to_string();
                return Vec::new();
            }
            if is_forbidden_error(err) {
                rule.enabled = false;
                rule.status = "paused_403".to_string();
                return Vec::new();
            }
            let snippet: String = err.chars().take(60).collect();
            rule.status = format!("error: {snippet}");
            return Vec::new();
        }

        rule.status = "ok".to_string();
        let mut new_hits = Vec::new();
        for listing in &result.listings {
            let lid = listing.listing_id.trim();
            if lid.is_empty() || !rule.record_seen(lid) {
                continue;
            }
            if let Some(max_ex) = rule.max_price_ex {
                if max_ex > 0.0 && (listing.exalted_value <= 0.0 || listing.exalted_value > max_ex)
                {
                    continue;
                }
            }
            rule.hit_count += 1;
            new_hits.push(WatchHit {
                rule_id: rule.rule_id.clone(),
                rule_name: rule.name.clone(),
                listing: listing.clone(),
                found_at: now,
            });
        }

        if !new_hits.is_empty() {
            let mut combined = new_hits.clone();
            combined.append(&mut self.hits);
            combined.truncate(MAX_HITS);
            self.hits = combined;
        }
        new_hits
    }

    /// Atomically persist watch rules to `self.path` via `poe2_core::data_loader::atomic_write_text`.
    pub fn save(&self) -> std::io::Result<PathBuf> {
        let rules_vec: Vec<Value> = self
            .rules()
            .into_iter()
            .filter_map(|r| serde_json::to_value(r).ok())
            .collect();
        let payload = WatcherFile {
            version: 1,
            rules: rules_vec,
        };
        let raw = serde_json::to_string_pretty(&payload)
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
        atomic_write_text(&self.path, &raw)?;
        Ok(self.path.clone())
    }

    /// Load persisted watch rules if present; safely ignore missing or corrupt files.
    pub fn load(&mut self) {
        if !self.path.exists() {
            return;
        }
        let Ok(raw) = std::fs::read_to_string(&self.path) else {
            return;
        };
        let Ok(data) = serde_json::from_str::<Value>(&raw) else {
            return;
        };
        let Some(rules_arr) = data
            .as_object()
            .and_then(|obj| obj.get("rules"))
            .and_then(Value::as_array)
        else {
            return;
        };

        let mut loaded_order = Vec::new();
        let mut loaded_map = HashMap::new();
        for item in rules_arr {
            if !item.is_object() {
                continue;
            }
            if let Ok(rule) = serde_json::from_value::<WatchRule>(item.clone()) {
                if !rule.rule_id.is_empty() {
                    if !loaded_map.contains_key(&rule.rule_id) {
                        loaded_order.push(rule.rule_id.clone());
                    }
                    loaded_map.insert(rule.rule_id.clone(), rule);
                }
            }
        }
        self.rule_order = loaded_order;
        self.rules = loaded_map;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make_listing(id: &str, name: &str, ex: f64) -> TradeListing {
        TradeListing {
            listing_id: id.to_string(),
            seller: "Exile#1".to_string(),
            indexed: "2026-12-19T12:00:00Z".to_string(),
            age_text: "1m".to_string(),
            original_amount: ex,
            original_currency: "exalted".to_string(),
            exalted_value: ex,
            divine_value: ex / 300.0,
            sale_type: "securable".to_string(),
            gold_fee: None,
            item_name: name.to_string(),
            item_level: Some(80),
            corrupted: false,
            seller_url: String::new(),
            parsed_item: None,
            hideout_token: format!("tok-{id}"),
            whisper_token: String::new(),
            whisper_text: String::new(),
            continue_token: String::new(),
            note: String::new(),
            icon_url: String::new(),
        }
    }

    #[test]
    fn clamp_dedup_pause_and_atomic_persistence() {
        assert_eq!(MIN_POLL_INTERVAL_S, 45);
        assert_eq!(clamp_poll_interval(10.0), 45);
        assert_eq!(clamp_poll_interval(999.0), 300);
        assert_eq!(clamp_poll_interval(f64::NAN), 60);
        assert_eq!(clamp_poll_interval(45.4), 45);

        let dir = tempfile::tempdir().unwrap();
        let store_path = dir.path().join("watcher.json");
        let mut watcher = LiveSearchWatcher::new(Some(store_path.clone()));

        let r1 = WatchRule::new(
            "r1",
            "Cheap Ring",
            "Standard",
            json!({"query": {}}),
            Some(20.0),
            10,
        );
        assert_eq!(r1.interval_s, 45);
        watcher.add_rule(r1);
        assert_eq!(watcher.due_rules(1000.0).len(), 1);

        let res1 = TradeSearchResult {
            query_id: "q1".to_string(),
            total: 2,
            listings: vec![
                make_listing("L1", "Good Ring", 15.0),
                make_listing("L2", "Expensive Ring", 50.0),
            ],
            ..Default::default()
        };
        let hits1 = watcher.record_poll_result("r1", &res1, 1000.0);
        assert_eq!(hits1.len(), 1);
        assert_eq!(hits1[0].listing.listing_id, "L1");
        assert_eq!(watcher.get_rule("r1").unwrap().hit_count, 1);
        assert_eq!(watcher.get_rule("r1").unwrap().status, "ok");

        assert!(watcher.due_rules(1040.0).is_empty());
        assert_eq!(watcher.due_rules(1045.0).len(), 1);

        let dup = watcher.record_poll_result("r1", &res1, 1050.0);
        assert!(dup.is_empty());
        assert_eq!(watcher.get_rule("r1").unwrap().hit_count, 1);

        let res_429 = TradeSearchResult {
            error: Some("Trade2 HTTP 429: Too Many Requests".to_string()),
            ..Default::default()
        };
        assert!(watcher
            .record_poll_result("r1", &res_429, 1100.0)
            .is_empty());
        let rule_after_429 = watcher.get_rule("r1").unwrap();
        assert!(!rule_after_429.enabled);
        assert_eq!(rule_after_429.status, "paused_429");
        assert!(watcher.due_rules(2000.0).is_empty());

        assert!(watcher.set_rule_enabled("r1", true));
        let res_403 = TradeSearchResult {
            error: Some("HTTP 403 Forbidden (Cloudflare)".to_string()),
            ..Default::default()
        };
        watcher.record_poll_result("r1", &res_403, 1200.0);
        let rule_after_403 = watcher.get_rule("r1").unwrap();
        assert!(!rule_after_403.enabled);
        assert_eq!(rule_after_403.status, "paused_403");

        assert!(watcher.set_rule_enabled("r1", true));
        let saved = watcher.save().unwrap();
        assert_eq!(saved, store_path);
        assert!(store_path.exists());

        let mut reloaded = LiveSearchWatcher::new(Some(store_path));
        reloaded.load();
        let rr = reloaded.get_rule("r1").unwrap();
        assert_eq!(rr.name, "Cheap Ring");
        assert_eq!(rr.interval_s, 45);
        assert!(rr.has_seen("L1"));
        assert!(rr.has_seen("L2"));
        assert_eq!(rr.hit_count, 1);
        assert!(reloaded.remove_rule("r1"));
        assert!(reloaded.get_rule("r1").is_none());

        let corrupt = dir.path().join("corrupt.json");
        std::fs::write(&corrupt, "{not valid json").unwrap();
        let mut safe = LiveSearchWatcher::new(Some(corrupt));
        safe.load();
        assert!(safe.rules().is_empty());
    }

    #[test]
    fn dedup_ring_caps_at_1000_evicting_oldest() {
        let mut watcher = LiveSearchWatcher::new(None);
        watcher.add_rule(WatchRule::new(
            "r1",
            "Ring",
            "Standard",
            json!({}),
            None,
            45,
        ));
        let listings: Vec<TradeListing> = (0..1050)
            .map(|i| make_listing(&format!("L{i}"), "Ring", 5.0))
            .collect();
        let res = TradeSearchResult {
            listings,
            ..Default::default()
        };
        watcher.record_poll_result("r1", &res, 100.0);
        let rule = watcher.get_rule("r1").unwrap();
        assert_eq!(rule.seen_count(), MAX_SEEN_IDS);
        assert!(!rule.has_seen("L0"));
        assert!(!rule.has_seen("L49"));
        assert!(rule.has_seen("L50"));
        assert!(rule.has_seen("L1049"));
        assert_eq!(watcher.hits().len(), MAX_HITS);
    }
}

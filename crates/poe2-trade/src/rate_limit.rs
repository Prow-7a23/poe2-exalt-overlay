//! Async, lock-across-await-free Trade2 API rate limit manager.
//!
//! Parses `X-Rate-Limit-Ip` (`max:period:penalty,...`),
//! `X-Rate-Limit-Ip-State` (`hits:period:active_penalty,...`), and `Retry-After`
//! headers while enforcing a `0.85s` minimum inter-request floor and safety margin
//! (`2` when `max >= 4`, else `1`).

use chrono::{DateTime, Utc};
use poe2_core::i18n::t_args;
use poe2_core::text::round_py;
use reqwest::header::HeaderMap;
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;
use thiserror::Error;
use tokio::sync::Mutex;
use tokio::time::Instant;

/// Minimum pacing floor between consecutive Trade2 API requests.
pub const MIN_REQUEST_INTERVAL: Duration = Duration::from_millis(850);

/// Default penalty backoff when HTTP 429 omits `Retry-After` and active penalty headers.
pub const DEFAULT_429_BACKOFF: Duration = Duration::from_secs(15);

/// Returned by [`RateLimitManager::check`] when a bucket is currently blocked.
#[derive(Debug, Error, Clone, PartialEq)]
#[error("{message}")]
pub struct RateLimitWaitError {
    pub wait_seconds: f64,
    pub message: String,
}

impl RateLimitWaitError {
    pub fn new(wait_seconds: f64, message: Option<String>) -> Self {
        let clamped = wait_seconds.max(1.0);
        let msg = message.unwrap_or_else(|| {
            let sec = format!("{}", round_py(clamped, 0) as i64);
            t_args("trade.rate_wait", &[("sec", &sec)])
        });
        Self {
            wait_seconds: clamped,
            message: msg,
        }
    }
}

/// One tier from `X-Rate-Limit-Ip` (`max_hits:period_secs:penalty_secs`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RateRule {
    pub max_hits: u32,
    pub period_secs: u64,
    pub penalty_secs: u64,
}

/// One tier from `X-Rate-Limit-Ip-State` (`cur_hits:period_secs:active_penalty_secs`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RateState {
    pub cur_hits: u32,
    pub period_secs: u64,
    pub active_penalty_secs: u64,
}

/// Compute the safety margin reserved before hitting a tier's maximum.
/// Returns `2` when `max_hits >= 4`, else `1`.
pub fn safety_margin(max_hits: u32) -> u32 {
    if max_hits >= 4 {
        2
    } else {
        1
    }
}

/// Parse an `X-Rate-Limit-Ip` header value into structured [`RateRule`] tiers.
pub fn parse_rate_limit_header(header: &str) -> Vec<RateRule> {
    header
        .split(',')
        .filter_map(|part| {
            let mut it = part.trim().split(':');
            let max_hits = it.next()?.trim().parse::<u32>().ok()?;
            let period_secs = it.next()?.trim().parse::<u64>().ok()?;
            let penalty_secs = it.next()?.trim().parse::<u64>().ok()?;
            if it.next().is_some() {
                return None;
            }
            Some(RateRule {
                max_hits,
                period_secs,
                penalty_secs,
            })
        })
        .collect()
}

/// Parse an `X-Rate-Limit-Ip-State` header value into structured [`RateState`] tiers.
pub fn parse_rate_state_header(header: &str) -> Vec<RateState> {
    header
        .split(',')
        .filter_map(|part| {
            let mut it = part.trim().split(':');
            let cur_hits = it.next()?.trim().parse::<u32>().ok()?;
            let period_secs = it.next()?.trim().parse::<u64>().ok()?;
            let active_penalty_secs = it.next()?.trim().parse::<u64>().ok()?;
            if it.next().is_some() {
                return None;
            }
            Some(RateState {
                cur_hits,
                period_secs,
                active_penalty_secs,
            })
        })
        .collect()
}

/// Parse a `Retry-After` header value as delta seconds or RFC 2822 HTTP-date.
pub fn parse_retry_after(header: &str) -> Option<Duration> {
    let trimmed = header.trim();
    if trimmed.is_empty() {
        return None;
    }
    if let Ok(sec) = trimmed.parse::<f64>() {
        if sec.is_finite() && sec >= 0.0 {
            return Some(Duration::from_secs_f64(sec));
        }
        return None;
    }
    if let Ok(dt) = DateTime::parse_from_rfc2822(trimmed) {
        let delta = dt.with_timezone(&Utc) - Utc::now();
        if let Ok(std_dur) = delta.to_std() {
            return Some(std_dur);
        }
        return Some(Duration::ZERO);
    }
    None
}

#[derive(Debug, Default)]
struct BucketState {
    rules: Vec<RateRule>,
    states: Vec<RateState>,
    blocked_until: Option<Instant>,
    next_slot_at: Option<Instant>,
}

#[derive(Debug, Default)]
struct LimiterInner {
    buckets: HashMap<String, BucketState>,
    next_global_slot_at: Option<Instant>,
}

impl LimiterInner {
    fn reserve_locked(&mut self, bucket: &str, now: Instant, min_interval: Duration) -> Instant {
        let global_ready = self.next_global_slot_at.unwrap_or(now);
        let entry = self.buckets.entry(bucket.to_string()).or_default();
        let bucket_ready = entry
            .blocked_until
            .unwrap_or(now)
            .max(entry.next_slot_at.unwrap_or(now));
        let immediate_ready = now.max(global_ready);
        let allowed = immediate_ready.max(bucket_ready);

        entry.next_slot_at = Some(allowed + min_interval);
        // Only advance the global burst floor when the bucket is not sitting on a long penalty,
        // so a 429 on `search` never starves an unrelated bucket like `whisper`.
        if allowed <= immediate_ready {
            self.next_global_slot_at = Some(allowed + min_interval);
        }
        allowed
    }

    fn update_bucket_locked(
        &mut self,
        bucket: &str,
        headers: &HeaderMap,
        status_code: u16,
        now: Instant,
    ) {
        let entry = self.buckets.entry(bucket.to_string()).or_default();
        let mut applied_block = false;

        if let Some(retry_after_val) = headers
            .get(reqwest::header::RETRY_AFTER)
            .and_then(|v| v.to_str().ok())
            .and_then(parse_retry_after)
        {
            if retry_after_val > Duration::ZERO {
                let target = now + retry_after_val;
                entry.blocked_until =
                    Some(entry.blocked_until.map_or(target, |cur| cur.max(target)));
                applied_block = true;
            }
        }

        let limit_hdr = headers.get("x-rate-limit-ip").and_then(|v| v.to_str().ok());
        let state_hdr = headers
            .get("x-rate-limit-ip-state")
            .and_then(|v| v.to_str().ok());

        match (limit_hdr, state_hdr) {
            (Some(lim), Some(st)) => {
                let rules = parse_rate_limit_header(lim);
                let states = parse_rate_state_header(st);
                for (rule, state) in rules.iter().zip(states.iter()) {
                    if state.active_penalty_secs > 0 {
                        let target = now + Duration::from_secs(state.active_penalty_secs);
                        entry.blocked_until =
                            Some(entry.blocked_until.map_or(target, |cur| cur.max(target)));
                        applied_block = true;
                    } else if rule.max_hits >= 1 && state.cur_hits > 0 {
                        let margin = safety_margin(rule.max_hits);
                        let threshold = rule.max_hits.saturating_sub(margin);
                        if state.cur_hits >= threshold {
                            let wait_secs = (rule.period_secs as f64).clamp(2.0, 15.0);
                            let target = now + Duration::from_secs_f64(wait_secs);
                            entry.blocked_until =
                                Some(entry.blocked_until.map_or(target, |cur| cur.max(target)));
                            applied_block = true;
                        }
                    }
                }
                entry.rules = rules;
                entry.states = states;
            }
            (Some(lim), None) => {
                entry.rules = parse_rate_limit_header(lim);
            }
            (None, Some(st)) => {
                let states = parse_rate_state_header(st);
                for state in &states {
                    if state.active_penalty_secs > 0 {
                        let target = now + Duration::from_secs(state.active_penalty_secs);
                        entry.blocked_until =
                            Some(entry.blocked_until.map_or(target, |cur| cur.max(target)));
                        applied_block = true;
                    }
                }
                entry.states = states;
            }
            (None, None) => {}
        }

        if status_code == 429 && !applied_block {
            let target = now + DEFAULT_429_BACKOFF;
            entry.blocked_until = Some(entry.blocked_until.map_or(target, |cur| cur.max(target)));
        }
    }
}

/// Thread-safe async rate limiter that never holds a `MutexGuard` across `.await`.
#[derive(Debug, Clone)]
pub struct RateLimitManager {
    inner: Arc<Mutex<LimiterInner>>,
    min_interval: Duration,
}

impl Default for RateLimitManager {
    fn default() -> Self {
        Self::new()
    }
}

impl RateLimitManager {
    /// Create a manager with the default `0.85s` minimum inter-request floor.
    pub fn new() -> Self {
        Self::with_min_interval(MIN_REQUEST_INTERVAL)
    }

    /// Create a manager with a custom minimum inter-request floor.
    pub fn with_min_interval(min_interval: Duration) -> Self {
        Self {
            inner: Arc::new(Mutex::new(LimiterInner::default())),
            min_interval,
        }
    }

    /// Reserve the next permitted request slot without sleeping.
    pub async fn reserve_slot(&self, bucket: &str) -> Instant {
        let now = Instant::now();
        let mut inner = self.inner.lock().await;
        inner.reserve_locked(bucket, now, self.min_interval)
    }

    /// Reserve a slot under the mutex, drop the guard immediately, then sleep until allowed.
    /// Returns how long this call waited.
    pub async fn acquire(&self, bucket: &str) -> Duration {
        let allowed = {
            let now = Instant::now();
            let mut inner = self.inner.lock().await;
            inner.reserve_locked(bucket, now, self.min_interval)
        };
        let now = Instant::now();
        if allowed > now {
            tokio::time::sleep_until(allowed).await;
            allowed.saturating_duration_since(now)
        } else {
            Duration::ZERO
        }
    }

    /// Return remaining penalty / safety-margin wait time for `bucket` without reserving a slot.
    pub async fn wait_remaining(&self, bucket: &str) -> Duration {
        let now = Instant::now();
        let inner = self.inner.lock().await;
        inner
            .buckets
            .get(bucket)
            .and_then(|b| b.blocked_until)
            .map(|until| until.saturating_duration_since(now))
            .unwrap_or(Duration::ZERO)
    }

    /// Fail-fast check mirroring v1.47 `RateLimiter.check`.
    pub async fn check(&self, bucket: &str) -> Result<(), RateLimitWaitError> {
        let wait = self.wait_remaining(bucket).await;
        if wait > Duration::ZERO {
            let secs = wait.as_secs_f64();
            let sec_txt = format!("{secs:.0}");
            return Err(RateLimitWaitError::new(
                secs,
                Some(t_args("trade.rate_wait_active", &[("sec", &sec_txt)])),
            ));
        }
        Ok(())
    }

    /// Update rate-limit state from HTTP response headers and status code.
    pub async fn update_from_headers(&self, bucket: &str, headers: &HeaderMap, status_code: u16) {
        let now = Instant::now();
        let mut inner = self.inner.lock().await;
        inner.update_bucket_locked(bucket, headers, status_code, now);
    }

    /// Inspect last parsed rules for `bucket` (primarily for diagnostics/tests).
    pub async fn bucket_rules(&self, bucket: &str) -> Vec<RateRule> {
        let inner = self.inner.lock().await;
        inner
            .buckets
            .get(bucket)
            .map(|b| b.rules.clone())
            .unwrap_or_default()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use reqwest::header::HeaderValue;

    #[test]
    fn parses_rate_limit_headers_and_safety_margin() {
        assert_eq!(safety_margin(1), 1);
        assert_eq!(safety_margin(2), 1);
        assert_eq!(safety_margin(3), 1);
        assert_eq!(safety_margin(4), 2);
        assert_eq!(safety_margin(12), 2);

        let rules = parse_rate_limit_header("5:10:60, 15:60:120");
        assert_eq!(
            rules,
            vec![
                RateRule {
                    max_hits: 5,
                    period_secs: 10,
                    penalty_secs: 60
                },
                RateRule {
                    max_hits: 15,
                    period_secs: 60,
                    penalty_secs: 120
                },
            ]
        );
        let states = parse_rate_state_header("3:10:0, 4:60:30");
        assert_eq!(
            states,
            vec![
                RateState {
                    cur_hits: 3,
                    period_secs: 10,
                    active_penalty_secs: 0
                },
                RateState {
                    cur_hits: 4,
                    period_secs: 60,
                    active_penalty_secs: 30
                },
            ]
        );
        assert!(parse_rate_limit_header("bad:data").is_empty());
        assert_eq!(parse_retry_after("7"), Some(Duration::from_secs(7)));
        assert_eq!(parse_retry_after("2.5"), Some(Duration::from_secs_f64(2.5)));
        assert_eq!(parse_retry_after("invalid"), None);
    }

    #[tokio::test(start_paused = true)]
    async fn enforces_850ms_pacing_floor_across_sequential_and_concurrent_calls() {
        let limiter = RateLimitManager::new();
        let start = Instant::now();

        let waited1 = limiter.acquire("search").await;
        assert_eq!(waited1, Duration::ZERO);
        assert_eq!(start.elapsed(), Duration::ZERO);

        let waited2 = limiter.acquire("search").await;
        assert_eq!(waited2, Duration::from_millis(850));
        assert_eq!(start.elapsed(), Duration::from_millis(850));

        // Concurrent calls must reserve staggered slots without holding lock across await.
        let l_a = limiter.clone();
        let l_b = limiter.clone();
        let t_a = tokio::spawn(async move {
            let w = l_a.acquire("fetch").await;
            (w, Instant::now())
        });
        let t_b = tokio::spawn(async move {
            let w = l_b.acquire("fetch").await;
            (w, Instant::now())
        });

        let (wa, ta) = t_a.await.unwrap();
        let (wb, tb) = t_b.await.unwrap();
        let mut times = [ta.duration_since(start), tb.duration_since(start)];
        times.sort();
        assert_eq!(times[0], Duration::from_millis(1700));
        assert_eq!(times[1], Duration::from_millis(2550));
        assert!(wa >= Duration::from_millis(850) && wb >= Duration::from_millis(850));
    }

    #[tokio::test(start_paused = true)]
    async fn applies_safety_margin_for_high_and_low_max_hits() {
        let limiter = RateLimitManager::new();

        // max=4 -> margin=2 -> threshold=2. Hit=1 should NOT block.
        let mut h1 = HeaderMap::new();
        h1.insert("X-Rate-Limit-Ip", HeaderValue::from_static("4:10:60"));
        h1.insert("X-Rate-Limit-Ip-State", HeaderValue::from_static("1:10:0"));
        limiter.update_from_headers("search", &h1, 200).await;
        assert_eq!(limiter.wait_remaining("search").await, Duration::ZERO);

        // Hit=2 reaches threshold (4-2=2) -> blocks for period clamped [2,15] = 10s.
        let mut h2 = HeaderMap::new();
        h2.insert("X-Rate-Limit-Ip", HeaderValue::from_static("4:10:60"));
        h2.insert("X-Rate-Limit-Ip-State", HeaderValue::from_static("2:10:0"));
        limiter.update_from_headers("search", &h2, 200).await;
        assert_eq!(
            limiter.wait_remaining("search").await,
            Duration::from_secs(10)
        );

        // max=3 -> margin=1 -> threshold=2. Hit=1 should NOT block; Hit=2 blocks for clamped 15s.
        let mut h3 = HeaderMap::new();
        h3.insert("X-Rate-Limit-Ip", HeaderValue::from_static("3:30:60"));
        h3.insert("X-Rate-Limit-Ip-State", HeaderValue::from_static("1:30:0"));
        limiter.update_from_headers("fetch", &h3, 200).await;
        assert_eq!(limiter.wait_remaining("fetch").await, Duration::ZERO);

        let mut h4 = HeaderMap::new();
        h4.insert("X-Rate-Limit-Ip", HeaderValue::from_static("3:30:60"));
        h4.insert("X-Rate-Limit-Ip-State", HeaderValue::from_static("2:30:0"));
        limiter.update_from_headers("fetch", &h4, 200).await;
        assert_eq!(
            limiter.wait_remaining("fetch").await,
            Duration::from_secs(15)
        );
    }

    #[tokio::test(start_paused = true)]
    async fn enforces_429_penalty_and_retry_after_without_starving_other_buckets() {
        let limiter = RateLimitManager::new();
        let start = Instant::now();

        // 429 with explicit Retry-After: 12
        let mut headers = HeaderMap::new();
        headers.insert(reqwest::header::RETRY_AFTER, HeaderValue::from_static("12"));
        headers.insert("X-Rate-Limit-Ip", HeaderValue::from_static("5:10:60"));
        headers.insert("X-Rate-Limit-Ip-State", HeaderValue::from_static("5:10:25"));
        limiter.update_from_headers("search", &headers, 429).await;

        // Active penalty (25s) overrides shorter Retry-After (12s).
        assert_eq!(
            limiter.wait_remaining("search").await,
            Duration::from_secs(25)
        );
        assert!(limiter.check("search").await.is_err());

        // Unrelated bucket must NOT be blocked by search's penalty.
        assert_eq!(limiter.wait_remaining("whisper").await, Duration::ZERO);
        let w_whisper = limiter.acquire("whisper").await;
        assert_eq!(w_whisper, Duration::ZERO);

        // Next `search` call waits the full 25s penalty.
        let waited = limiter.acquire("search").await;
        assert_eq!(waited, Duration::from_secs(25));
        assert_eq!(start.elapsed(), Duration::from_secs(25));

        // 429 with NO headers falls back to 15s default backoff.
        limiter
            .update_from_headers("fetch", &HeaderMap::new(), 429)
            .await;
        assert_eq!(limiter.wait_remaining("fetch").await, DEFAULT_429_BACKOFF);
    }
}

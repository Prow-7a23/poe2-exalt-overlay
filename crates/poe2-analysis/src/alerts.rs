//! Value-tier classification, chime tone specs, and alert throttle/dedup policy.
//!
//! Ported from v1.47.0 `poe2_exalt_overlay/alerts.py` without OS-specific audio dependencies
//! so the Tauri host can synthesize/play tones cleanly across platforms.

use poe2_core::models::CurrencyRates;
use poe2_core::text::round_py;
use std::collections::HashMap;
use std::time::{Duration, Instant};

/// Audio tone specification `(frequency_hz, duration_ms)`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ChimeTone {
    pub freq_hz: u32,
    pub dur_ms: u32,
}

/// Classify an item's exalted value into an alert tier matching v1.47.0 `alerts.py`.
///
/// Returns:
/// - `0`: quiet (below threshold or invalid)
/// - `1`: mid-value hit (`>= mid_ex`)
/// - `2`: jackpot hit (`>= high_div * rates.exalted_per_divine` when rate is known)
pub fn classify_value_tier(
    exalted_value: f64,
    rates: Option<&CurrencyRates>,
    mid_ex: f64,
    high_div: f64,
) -> u8 {
    if !exalted_value.is_finite() || exalted_value <= 0.0 {
        return 0;
    }

    let div_rate = rates.map(|r| r.exalted_per_divine).unwrap_or(0.0);
    if div_rate.is_finite()
        && div_rate > 0.0
        && high_div.is_finite()
        && high_div > 0.0
        && exalted_value >= high_div * div_rate
    {
        return 2;
    }

    if mid_ex.is_finite() && mid_ex > 0.0 && exalted_value >= mid_ex {
        return 1;
    }

    0
}

/// Build the chime tone sequence matching v1.47.0 `play_value_chime`.
///
/// Returns an empty vector when disabled, muted (`volume <= 0.0`), or `tier == 0`.
pub fn chime_tones_for_tier(tier: u8, enabled: bool, volume: f64) -> Vec<ChimeTone> {
    if !enabled || tier == 0 || !volume.is_finite() || volume <= 0.0 {
        return Vec::new();
    }
    let vol = volume.clamp(0.0, 1.0);
    let scale = 0.85 + 0.30 * vol;
    if tier >= 2 {
        vec![
            ChimeTone {
                freq_hz: 659,
                dur_ms: round_py(95.0 * scale, 0).max(1.0) as u32,
            },
            ChimeTone {
                freq_hz: 988,
                dur_ms: round_py(155.0 * scale, 0).max(1.0) as u32,
            },
        ]
    } else {
        vec![ChimeTone {
            freq_hz: 587,
            dur_ms: round_py(85.0 * scale, 0).max(1.0) as u32,
        }]
    }
}

/// Alert throttle and deduplication policy to prevent duplicate/noisy alerts.
#[derive(Debug, Clone)]
pub struct AlertRulePolicy {
    pub enabled: bool,
    pub mid_ex: f64,
    pub high_div: f64,
    pub global_cooldown: Duration,
    pub dedup_window: Duration,
    pub max_tracked_keys: usize,
}

impl Default for AlertRulePolicy {
    fn default() -> Self {
        Self {
            enabled: true,
            mid_ex: 15.0,
            high_div: 1.0,
            global_cooldown: Duration::from_millis(750),
            dedup_window: Duration::from_secs(60),
            max_tracked_keys: 512,
        }
    }
}

/// Stateful alert gate enforcing global cooldown throttling and per-key deduplication.
#[derive(Debug)]
pub struct AlertGate {
    policy: AlertRulePolicy,
    last_global_emit: Option<Instant>,
    seen_keys: HashMap<String, Instant>,
}

impl AlertGate {
    pub fn new(policy: AlertRulePolicy) -> Self {
        Self {
            policy,
            last_global_emit: None,
            seen_keys: HashMap::new(),
        }
    }

    pub fn policy(&self) -> &AlertRulePolicy {
        &self.policy
    }

    pub fn set_policy(&mut self, policy: AlertRulePolicy) {
        self.policy = policy;
    }

    pub fn clear(&mut self) {
        self.last_global_emit = None;
        self.seen_keys.clear();
    }

    /// Evaluate whether an alert with `dedup_key` and `exalted_value` should emit at `now`.
    ///
    /// Returns `Some(tier)` if allowed (and records the emission), or `None` if suppressed
    /// by disabled policy, tier 0, deduplication window, or global cooldown.
    pub fn evaluate_and_record(
        &mut self,
        dedup_key: &str,
        exalted_value: f64,
        rates: Option<&CurrencyRates>,
        now: Instant,
    ) -> Option<u8> {
        if !self.policy.enabled {
            return None;
        }
        let tier = classify_value_tier(
            exalted_value,
            rates,
            self.policy.mid_ex,
            self.policy.high_div,
        );
        if tier == 0 {
            return None;
        }

        self.prune_expired(now);

        if !dedup_key.is_empty() {
            if let Some(&prev) = self.seen_keys.get(dedup_key) {
                if now.saturating_duration_since(prev) < self.policy.dedup_window {
                    return None;
                }
            }
        }

        if let Some(prev_global) = self.last_global_emit {
            if now.saturating_duration_since(prev_global) < self.policy.global_cooldown {
                return None;
            }
        }

        self.last_global_emit = Some(now);
        if !dedup_key.is_empty() {
            if self.seen_keys.len() >= self.policy.max_tracked_keys {
                if let Some(oldest_key) = self
                    .seen_keys
                    .iter()
                    .min_by_key(|(_, ts)| *ts)
                    .map(|(k, _)| k.clone())
                {
                    self.seen_keys.remove(&oldest_key);
                }
            }
            self.seen_keys.insert(dedup_key.to_string(), now);
        }
        Some(tier)
    }

    fn prune_expired(&mut self, now: Instant) {
        let window = self.policy.dedup_window;
        self.seen_keys
            .retain(|_, ts| now.saturating_duration_since(*ts) < window);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_rates() -> CurrencyRates {
        CurrencyRates {
            league: "Standard".to_string(),
            exalted_per_divine: 300.0,
            exalted_per_chaos: 10.0,
            ..Default::default()
        }
    }

    #[test]
    fn classifies_value_tiers_accurately() {
        let rates = test_rates();
        assert_eq!(classify_value_tier(0.0, Some(&rates), 15.0, 1.0), 0);
        assert_eq!(classify_value_tier(-5.0, Some(&rates), 15.0, 1.0), 0);
        assert_eq!(classify_value_tier(f64::NAN, Some(&rates), 15.0, 1.0), 0);
        assert_eq!(classify_value_tier(14.9, Some(&rates), 15.0, 1.0), 0);
        assert_eq!(classify_value_tier(15.0, Some(&rates), 15.0, 1.0), 1);
        assert_eq!(classify_value_tier(299.9, Some(&rates), 15.0, 1.0), 1);
        assert_eq!(classify_value_tier(300.0, Some(&rates), 15.0, 1.0), 2);
        // Without divine rate, falls back to mid tier.
        assert_eq!(classify_value_tier(500.0, None, 15.0, 1.0), 1);
    }

    #[test]
    fn chime_tones_scale_with_volume() {
        assert!(chime_tones_for_tier(0, true, 0.8).is_empty());
        assert!(chime_tones_for_tier(2, false, 0.8).is_empty());
        assert!(chime_tones_for_tier(2, true, 0.0).is_empty());
        let t1 = chime_tones_for_tier(1, true, 0.5);
        assert_eq!(t1.len(), 1);
        assert_eq!(t1[0].freq_hz, 587);
        assert_eq!(t1[0].dur_ms, 85);
        let t2 = chime_tones_for_tier(2, true, 1.0);
        assert_eq!(t2.len(), 2);
        assert_eq!(t2[0].freq_hz, 659);
        assert_eq!(t2[1].freq_hz, 988);
    }

    #[test]
    fn alert_gate_throttles_and_deduplicates() {
        let rates = test_rates();
        let mut gate = AlertGate::new(AlertRulePolicy {
            enabled: true,
            mid_ex: 15.0,
            high_div: 1.0,
            global_cooldown: Duration::from_millis(500),
            dedup_window: Duration::from_secs(10),
            max_tracked_keys: 2,
        });
        let t0 = Instant::now();
        assert_eq!(
            gate.evaluate_and_record("k1", 50.0, Some(&rates), t0),
            Some(1)
        );
        // Blocked by global cooldown.
        assert_eq!(
            gate.evaluate_and_record("k2", 400.0, Some(&rates), t0 + Duration::from_millis(100)),
            None
        );
        // Same key still blocked by dedup after cooldown.
        assert_eq!(
            gate.evaluate_and_record("k1", 400.0, Some(&rates), t0 + Duration::from_secs(2)),
            None
        );
        // Different key emits after cooldown.
        assert_eq!(
            gate.evaluate_and_record("k2", 400.0, Some(&rates), t0 + Duration::from_secs(2)),
            Some(2)
        );
        // Same key allowed once dedup window expires.
        assert_eq!(
            gate.evaluate_and_record("k1", 50.0, Some(&rates), t0 + Duration::from_secs(12)),
            Some(1)
        );
    }
}

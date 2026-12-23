//! Pure PoE 2 mapping session tracker with `area_id#seed` portal re-entry guard
//! and atomic JSON snapshot persistence.

use std::path::Path;
use std::sync::Arc;

use poe2_core::data_loader::atomic_write_text;
use poe2_core::text::tr_lower;
use serde::{Deserialize, Serialize};

use crate::client_log::{
    is_entered_town_name, is_hideout_area, now_unix_secs, town_name_from_area_id, LogEvent,
    LogEventKind, TelemetryError,
};

/// Maximum number of recent zone visits retained in `SessionSnapshot::recent_zones`.
pub const MAX_RECENT_ZONES: usize = 50;

const MAP_AREA_ID_PREFIXES: &[&str] =
    &["map", "endgame_map", "atlas", "pinnacle", "citadel", "uber"];

/// Single zone or map visit recorded during a session (matches v1.47.0 `ZoneVisit` JSON schema).
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct MapRun {
    #[serde(default)]
    pub zone_name: String,
    #[serde(default)]
    pub area_id: String,
    #[serde(default)]
    pub area_level: Option<i32>,
    #[serde(default)]
    pub instance_key: String,
    #[serde(default)]
    pub entered_at: f64,
    #[serde(default)]
    pub left_at: Option<f64>,
    #[serde(default)]
    pub duration_s: f64,
    #[serde(default)]
    pub deaths: u32,
    #[serde(default)]
    pub is_hideout: bool,
    #[serde(default)]
    pub is_town: bool,
    #[serde(default)]
    pub is_map: bool,
    #[serde(default)]
    pub completed: bool,
}

/// Alias matching Python v1.47.0 `session_tracker.ZoneVisit`.
pub type ZoneVisit = MapRun;

/// Immutable snapshot of mapping session telemetry suitable for UI rendering and JSON persistence.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct SessionSnapshot {
    #[serde(default)]
    pub is_running: bool,
    #[serde(default)]
    pub elapsed_s: f64,
    #[serde(default)]
    pub active_map_name: String,
    #[serde(default)]
    pub active_map_area_id: String,
    #[serde(default)]
    pub active_map_level: Option<i32>,
    #[serde(default)]
    pub active_map_elapsed_s: f64,
    #[serde(default)]
    pub current_zone_name: String,
    #[serde(default)]
    pub current_in_hideout: bool,
    #[serde(default)]
    pub current_in_town: bool,
    #[serde(default)]
    pub last_town: String,
    #[serde(default)]
    pub maps_completed: u32,
    #[serde(default)]
    pub maps_per_hour: f64,
    #[serde(default)]
    pub hideout_pct: f64,
    #[serde(default)]
    pub hideout_s: f64,
    #[serde(default)]
    pub deaths: u32,
    #[serde(default)]
    pub levels_gained: u32,
    #[serde(default)]
    pub exalted_earned: f64,
    #[serde(default)]
    pub divine_rate: f64,
    #[serde(default)]
    pub div_per_hour: f64,
    #[serde(default)]
    pub recent_zones: Vec<MapRun>,
}

impl SessionSnapshot {
    /// Convenience accessor returning whether the player is currently in a hideout.
    pub fn in_hideout(&self) -> bool {
        self.current_in_hideout
    }
}

#[derive(Debug, Clone)]
struct TrackedVisit {
    id: u64,
    visit: MapRun,
}

fn norm_key(text: &str) -> String {
    tr_lower(text.trim())
}

fn classify_zone(area_name: &str, area_id: &str, area_level: Option<i32>) -> (bool, bool, bool) {
    let is_hideout = is_hideout_area(area_id) || is_hideout_area(area_name);
    if is_hideout {
        return (true, false, false);
    }

    let town_from_id = if area_id.is_empty() {
        None
    } else {
        town_name_from_area_id(area_id)
    };
    let is_town = town_from_id.is_some() || is_entered_town_name(area_name);
    if is_town {
        return (false, true, false);
    }

    let id_low = area_id.trim().to_lowercase();
    if MAP_AREA_ID_PREFIXES.iter().any(|p| id_low.starts_with(p)) {
        return (false, false, true);
    }
    if area_level.is_some_and(|lvl| lvl >= 65) {
        return (false, false, true);
    }
    if area_id.is_empty() && area_level.is_none() && !area_name.trim().is_empty() {
        return (false, false, true);
    }
    (false, false, false)
}

fn display_zone_name(area_name: &str, area_id: &str) -> String {
    let trimmed_name = area_name.trim();
    if !trimmed_name.is_empty() {
        return trimmed_name.to_string();
    }
    let trimmed_id = area_id.trim();
    if !trimmed_id.is_empty() {
        return town_name_from_area_id(trimmed_id).unwrap_or_else(|| trimmed_id.to_string());
    }
    String::new()
}

/// Live mapping session tracker driven by `ClientLogTailer` events.
///
/// Same-instance re-entry guard: returning to the active map after a hideout/town trip
/// (matching `area_id#seed` `instance_key`, or matching `area_id`/`area_name` when no
/// distinct seeded `instance_key` is present) resumes the active map run and timer
/// instead of double-counting `maps_completed`.
pub struct SessionTracker {
    now_fn: Arc<dyn Fn() -> f64 + Send + Sync>,
    running: bool,
    last_tick: Option<f64>,
    elapsed_s: f64,
    hideout_s: f64,

    deaths: u32,
    levels_gained: u32,
    last_char_level: Option<i32>,
    exalted_earned: f64,
    divine_rate: f64,
    maps_completed: u32,
    last_town: String,

    next_visit_id: u64,
    recent_zones: Vec<TrackedVisit>,
    current_visit: Option<TrackedVisit>,
    active_map: Option<TrackedVisit>,
    last_area_gen_ts: Option<f64>,
    last_area_gen_key: String,
    in_active_map_now: bool,
}

impl std::fmt::Debug for SessionTracker {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("SessionTracker")
            .field("running", &self.running)
            .field("elapsed_s", &self.elapsed_s)
            .field("hideout_s", &self.hideout_s)
            .field("maps_completed", &self.maps_completed)
            .field("deaths", &self.deaths)
            .field("last_town", &self.last_town)
            .field("in_active_map_now", &self.in_active_map_now)
            .finish()
    }
}

impl Default for SessionTracker {
    fn default() -> Self {
        Self::new()
    }
}

impl SessionTracker {
    /// Create a new `SessionTracker` backed by wall-clock UNIX timestamps.
    pub fn new() -> Self {
        Self::with_clock(now_unix_secs)
    }

    /// Create a new `SessionTracker` with a custom clock function (useful for deterministic tests).
    pub fn with_clock<F>(now_fn: F) -> Self
    where
        F: Fn() -> f64 + Send + Sync + 'static,
    {
        Self {
            now_fn: Arc::new(now_fn),
            running: false,
            last_tick: None,
            elapsed_s: 0.0,
            hideout_s: 0.0,
            deaths: 0,
            levels_gained: 0,
            last_char_level: None,
            exalted_earned: 0.0,
            divine_rate: 0.0,
            maps_completed: 0,
            last_town: String::new(),
            next_visit_id: 1,
            recent_zones: Vec::new(),
            current_visit: None,
            active_map: None,
            last_area_gen_ts: None,
            last_area_gen_key: String::new(),
            in_active_map_now: false,
        }
    }

    pub fn is_running(&self) -> bool {
        self.running
    }

    pub fn in_hideout(&self) -> bool {
        self.current_visit
            .as_ref()
            .is_some_and(|cv| cv.visit.is_hideout)
    }

    pub fn last_town(&self) -> &str {
        &self.last_town
    }

    pub fn deaths(&self) -> u32 {
        self.deaths
    }

    pub fn start(&mut self) {
        if self.running {
            return;
        }
        self.running = true;
        self.last_tick = Some((self.now_fn)());
    }

    pub fn pause(&mut self) {
        if !self.running {
            return;
        }
        let now = self.safe_now();
        self.advance_to(now);
        self.running = false;
        self.last_tick = None;
    }

    pub fn reset(&mut self) {
        self.elapsed_s = 0.0;
        self.hideout_s = 0.0;
        self.deaths = 0;
        self.levels_gained = 0;
        self.last_char_level = None;
        self.exalted_earned = 0.0;
        self.maps_completed = 0;
        self.last_town.clear();
        self.recent_zones.clear();
        self.current_visit = None;
        self.active_map = None;
        self.last_area_gen_ts = None;
        self.last_area_gen_key.clear();
        self.in_active_map_now = false;
        self.last_tick = self.running.then(|| (self.now_fn)());
    }

    pub fn set_divine_rate(&mut self, exalted_per_divine: f64) {
        if !exalted_per_divine.is_finite() || exalted_per_divine < 0.0 {
            return;
        }
        self.divine_rate = exalted_per_divine;
    }

    pub fn add_realized_profit(&mut self, exalted: f64) {
        if !exalted.is_finite() {
            return;
        }
        self.exalted_earned += exalted;
    }

    fn safe_now(&self) -> f64 {
        let now = (self.now_fn)();
        match self.last_tick {
            Some(last) if now < last => last,
            _ => now,
        }
    }

    fn event_ts(&self, ev: &LogEvent) -> f64 {
        let now = (self.now_fn)();
        if ev.timestamp > 0.0 {
            if let Some(last) = self.last_tick {
                if (ev.timestamp - now).abs() <= 86_400.0 {
                    return last.max(ev.timestamp);
                }
            } else {
                return ev.timestamp;
            }
        }
        self.safe_now()
    }

    /// Synchronize edits to a tracked visit across `active_map`, `current_visit`, and `recent_zones`
    /// without relying on `Rc<RefCell<_>>` so `SessionTracker` remains `Send + Sync`.
    fn sync_visit(&mut self, updated: &TrackedVisit) {
        if let Some(active) = self.active_map.as_mut() {
            if active.id == updated.id {
                active.visit = updated.visit.clone();
            }
        }
        if let Some(current) = self.current_visit.as_mut() {
            if current.id == updated.id {
                current.visit = updated.visit.clone();
            }
        }
        if let Some(slot) = self.recent_zones.iter_mut().find(|z| z.id == updated.id) {
            slot.visit = updated.visit.clone();
        }
    }

    fn advance_to(&mut self, ts: f64) {
        if !self.running {
            return;
        }
        let Some(last_tick) = self.last_tick else {
            self.last_tick = Some(ts);
            return;
        };
        let delta = ts - last_tick;
        if delta <= 0.0 {
            return;
        }
        self.elapsed_s += delta;
        if let Some(mut current) = self.current_visit.clone() {
            current.visit.duration_s += delta;
            if current.visit.is_hideout {
                self.hideout_s += delta;
            }
            self.sync_visit(&current);
        }
        self.last_tick = Some(ts);
    }

    fn alloc_visit(&mut self, visit: MapRun) -> TrackedVisit {
        let id = self.next_visit_id;
        self.next_visit_id += 1;
        TrackedVisit { id, visit }
    }

    fn append_visit(&mut self, tracked: TrackedVisit) {
        self.recent_zones.push(tracked);
        if self.recent_zones.len() > MAX_RECENT_ZONES {
            let overflow = self.recent_zones.len() - MAX_RECENT_ZONES;
            self.recent_zones.drain(0..overflow);
        }
    }

    fn is_same_active_map(&self, area_name: &str, area_id: &str, instance_key: &str) -> bool {
        let Some(active) = self.active_map.as_ref().map(|t| &t.visit) else {
            return false;
        };

        // If both carry explicit instance keys with seeds, compare them directly
        // so opening a brand-new instance of the same map layout counts separately.
        if !active.instance_key.is_empty() && !instance_key.is_empty() {
            let active_has_seed = active.instance_key.contains('#');
            let new_has_seed = instance_key.contains('#');
            if active_has_seed && new_has_seed {
                return active.instance_key == instance_key;
            }
            if active.instance_key == instance_key {
                return true;
            }
        }

        // Portal re-entry without seed: match by area_id or normalized area_name.
        if !area_id.is_empty()
            && !active.area_id.is_empty()
            && area_id.trim().to_lowercase() == active.area_id.trim().to_lowercase()
        {
            return true;
        }
        if !area_name.is_empty()
            && !active.zone_name.is_empty()
            && norm_key(area_name) == norm_key(&active.zone_name)
        {
            return true;
        }
        false
    }

    fn handle_zone_transition(&mut self, ev: &LogEvent, ts: f64) {
        let name = display_zone_name(&ev.area_name, &ev.area_id);
        if name.is_empty() {
            return;
        }
        let (is_hideout, is_town, is_map) =
            classify_zone(&ev.area_name, &ev.area_id, ev.area_level);

        // Pair `area_entered` directly following `area_generated` (same zone load).
        if ev.kind == LogEventKind::AreaEntered {
            if let (Some(mut current), Some(gen_ts)) =
                (self.current_visit.clone(), self.last_area_gen_ts)
            {
                let key_match =
                    !ev.instance_key.is_empty() && ev.instance_key == self.last_area_gen_key;
                let id_match = !ev.area_id.is_empty()
                    && ev.area_id.to_lowercase() == current.visit.area_id.to_lowercase();
                if (ts - gen_ts).abs() <= 60.0 && (key_match || id_match) {
                    current.visit.zone_name = name.clone();
                    if !ev.area_id.is_empty() && current.visit.area_id.is_empty() {
                        current.visit.area_id = ev.area_id.clone();
                    }
                    if ev.area_level.is_some() && current.visit.area_level.is_none() {
                        current.visit.area_level = ev.area_level;
                    }
                    if !ev.instance_key.is_empty() && current.visit.instance_key.is_empty() {
                        current.visit.instance_key = ev.instance_key.clone();
                    }
                    if is_town {
                        self.last_town = name;
                    }
                    self.sync_visit(&current);
                    self.last_area_gen_ts = None;
                    self.last_area_gen_key.clear();
                    return;
                }
            }
        }

        if ev.kind == LogEventKind::AreaGenerated {
            self.last_area_gen_ts = Some(ts);
            self.last_area_gen_key = ev.instance_key.clone();
        } else {
            self.last_area_gen_ts = None;
            self.last_area_gen_key.clear();
        }

        // Same-instance re-entry guard for maps (portal back from hideout/town).
        if is_map && self.is_same_active_map(&ev.area_name, &ev.area_id, &ev.instance_key) {
            if let Some(mut active) = self.active_map.clone() {
                if let Some(mut current) = self.current_visit.clone() {
                    if current.id != active.id {
                        current.visit.left_at = Some(ts);
                        self.sync_visit(&current);
                    }
                }
                let trimmed_name = ev.area_name.trim();
                if !trimmed_name.is_empty() && active.visit.zone_name == active.visit.area_id {
                    active.visit.zone_name = trimmed_name.to_string();
                }
                if ev.area_level.is_some() && active.visit.area_level.is_none() {
                    active.visit.area_level = ev.area_level;
                }
                if !ev.instance_key.is_empty()
                    && ev.instance_key.contains('#')
                    && !active.visit.instance_key.contains('#')
                {
                    active.visit.instance_key = ev.instance_key.clone();
                }
                active.visit.left_at = None;
                self.sync_visit(&active);
                self.current_visit = Some(active);
                self.in_active_map_now = true;
                return;
            }
        }

        // Close previous visit.
        if let Some(mut current) = self.current_visit.clone() {
            current.visit.left_at = Some(ts);
            self.sync_visit(&current);
        }

        // Consecutive hideout entered events without leaving shouldn't duplicate rows.
        if let Some(mut current) = self.current_visit.clone() {
            if is_hideout
                && current.visit.is_hideout
                && norm_key(&name) == norm_key(&current.visit.zone_name)
            {
                current.visit.left_at = None;
                self.sync_visit(&current);
                return;
            }
        }

        if is_map {
            if let Some(mut active) = self.active_map.clone() {
                active.visit.completed = true;
                if active.visit.left_at.is_none() {
                    active.visit.left_at = Some(ts);
                }
                self.sync_visit(&active);
            }
            let tracked = self.alloc_visit(MapRun {
                zone_name: name,
                area_id: ev.area_id.clone(),
                area_level: ev.area_level,
                instance_key: ev.instance_key.clone(),
                entered_at: ts,
                left_at: None,
                duration_s: 0.0,
                deaths: 0,
                is_hideout: false,
                is_town: false,
                is_map: true,
                completed: false,
            });
            self.active_map = Some(tracked.clone());
            self.current_visit = Some(tracked.clone());
            self.in_active_map_now = true;
            self.maps_completed += 1;
            self.append_visit(tracked);
            return;
        }

        if is_town {
            self.last_town = name.clone();
        }
        let tracked = self.alloc_visit(MapRun {
            zone_name: name,
            area_id: ev.area_id.clone(),
            area_level: ev.area_level,
            instance_key: ev.instance_key.clone(),
            entered_at: ts,
            left_at: None,
            duration_s: 0.0,
            deaths: 0,
            is_hideout,
            is_town,
            is_map: false,
            completed: false,
        });
        self.current_visit = Some(tracked.clone());
        self.in_active_map_now = false;
        self.append_visit(tracked);
    }

    /// Process a single `LogEvent` if the session is currently running.
    pub fn on_log_event(&mut self, ev: &LogEvent) {
        if !self.running {
            return;
        }
        let ts = self.event_ts(ev);
        self.advance_to(ts);

        match ev.kind {
            LogEventKind::AreaGenerated | LogEventKind::AreaEntered => {
                self.handle_zone_transition(ev, ts);
            }
            LogEventKind::Death => {
                self.deaths += 1;
                if let Some(mut current) = self.current_visit.clone() {
                    current.visit.deaths += 1;
                    self.sync_visit(&current);
                }
            }
            LogEventKind::LevelUp => match ev.area_level {
                Some(lvl) if lvl > 0 => {
                    match self.last_char_level {
                        None => self.levels_gained += 1,
                        Some(prev) if lvl > prev => {
                            self.levels_gained += (lvl - prev) as u32;
                        }
                        Some(_) => {}
                    }
                    self.last_char_level = Some(lvl);
                }
                _ => self.levels_gained += 1,
            },
            LogEventKind::Whisper => {}
        }
    }

    /// Process a batch of `LogEvent`s in order.
    pub fn ingest_events(&mut self, events: &[LogEvent]) {
        if !self.running || events.is_empty() {
            return;
        }
        for ev in events {
            self.on_log_event(ev);
        }
    }

    /// Advance session timers (if running) and return a cloned `SessionSnapshot`.
    pub fn snapshot(&mut self) -> SessionSnapshot {
        if self.running {
            let now = self.safe_now();
            self.advance_to(now);
        }

        let elapsed = self.elapsed_s;
        let hideout_pct = if elapsed > 0.0 {
            (self.hideout_s / elapsed * 100.0).clamp(0.0, 100.0)
        } else {
            0.0
        };
        let maps_per_hour = if elapsed >= 1.0 {
            f64::from(self.maps_completed) * 3600.0 / elapsed
        } else {
            0.0
        };
        let div_per_hour = if elapsed >= 1.0 && self.divine_rate > 0.0 {
            (self.exalted_earned / self.divine_rate) * 3600.0 / elapsed
        } else {
            0.0
        };

        let active = self.active_map.as_ref().map(|t| &t.visit);
        let cur = self.current_visit.as_ref().map(|t| &t.visit);

        SessionSnapshot {
            is_running: self.running,
            elapsed_s: elapsed,
            active_map_name: active.map(|a| a.zone_name.clone()).unwrap_or_default(),
            active_map_area_id: active.map(|a| a.area_id.clone()).unwrap_or_default(),
            active_map_level: active.and_then(|a| a.area_level),
            active_map_elapsed_s: active.map(|a| a.duration_s).unwrap_or(0.0),
            current_zone_name: cur.map(|c| c.zone_name.clone()).unwrap_or_default(),
            current_in_hideout: cur.is_some_and(|c| c.is_hideout),
            current_in_town: cur.is_some_and(|c| c.is_town),
            last_town: self.last_town.clone(),
            maps_completed: self.maps_completed,
            maps_per_hour,
            hideout_pct,
            hideout_s: self.hideout_s,
            deaths: self.deaths,
            levels_gained: self.levels_gained,
            exalted_earned: self.exalted_earned,
            divine_rate: self.divine_rate,
            div_per_hour,
            recent_zones: self.recent_zones.iter().map(|t| t.visit.clone()).collect(),
        }
    }

    /// Take a snapshot and persist it atomically as UTF-8 JSON to `path`.
    pub fn save(&mut self, path: impl AsRef<Path>) -> Result<(), TelemetryError> {
        let snap = self.snapshot();
        save_snapshot(&snap, path)
    }
}

/// Atomically persist a `SessionSnapshot` as pretty-printed UTF-8 JSON using `NamedTempFile::persist`
/// via `poe2_core::data_loader::atomic_write_text`.
pub fn save_snapshot(
    snapshot: &SessionSnapshot,
    path: impl AsRef<Path>,
) -> Result<(), TelemetryError> {
    let json = serde_json::to_string_pretty(snapshot)?;
    atomic_write_text(path.as_ref(), &json)?;
    Ok(())
}

/// Load a `SessionSnapshot` JSON file, returning `None` if missing or malformed.
pub fn load_snapshot(path: impl AsRef<Path>) -> Option<SessionSnapshot> {
    let target = path.as_ref();
    if !target.is_file() {
        return None;
    }
    let content = std::fs::read_to_string(target).ok()?;
    let mut snapshot: SessionSnapshot = serde_json::from_str(&content).ok()?;
    if snapshot.recent_zones.len() > MAX_RECENT_ZONES {
        let overflow = snapshot.recent_zones.len() - MAX_RECENT_ZONES;
        snapshot.recent_zones.drain(0..overflow);
    }
    Some(snapshot)
}

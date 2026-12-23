//! PoE2 Exalt Overlay v2.0 `Client.txt` tailer and mapping session tracker.

pub mod client_log;
pub mod session_tracker;

pub use client_log::{
    detect_client_log_paths, find_poe2_client_log, get_current_zone_status, is_entered_town_name,
    is_hideout_area, is_town_area, parse_log_line, parse_log_line_with_fallback,
    parse_zone_status_from_text, run_watcher, start_notify_watcher, town_name_from_area_id,
    ClientLogTailer, LogEvent, LogEventKind, TelemetryError, ZoneStatus,
};
pub use session_tracker::{
    load_snapshot, save_snapshot, MapRun, SessionSnapshot, SessionTracker, ZoneVisit,
    MAX_RECENT_ZONES,
};

pub fn crate_ready() -> bool {
    true
}

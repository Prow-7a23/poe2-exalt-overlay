//! Path of Exile 2 `logs/Client.txt` parser, passive hideout/town tracker,
//! incremental byte-offset tailer, and `notify`-backed async watcher.

#[cfg(any(windows, test))]
use std::collections::HashSet;
use std::fs::{File, Metadata, OpenOptions};
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use chrono::{Local, LocalResult, NaiveDate, TimeZone};
use notify::{Event, RecommendedWatcher, RecursiveMode, Watcher};
use once_cell::sync::Lazy;
use poe2_core::text::tr_lower;
use regex::Regex;
use serde::{Deserialize, Serialize};
use thiserror::Error;
use tokio::sync::{mpsc, watch};

/// Tail window (512 KB) used when passively scanning `Client.txt` for current zone status.
const TAIL_BYTES: u64 = 512 * 1024;

static LOG_TS_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"^(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2}):(\d{2})").unwrap());

static ENTERED_PATTERNS: Lazy<Vec<Regex>> = Lazy::new(|| {
    vec![
        Regex::new(r"\]\s*:\s*You have entered (.+?)\.\s*$").unwrap(),
        Regex::new(r"(?i)\]\s*:\s*(.+?)\s+bölgesine girdiniz\.\s*$").unwrap(),
        Regex::new(r"(?i)\]\s*:\s*(Sığınağa|.+?Sığınağına)\s+girdiniz\.\s*$").unwrap(),
    ]
});

static GENERATING_RE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r#"Generating level (\d+) area "([^"]+)"(?:\s+with seed\s+(\d+))?"#).unwrap()
});

static WHISPER_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)\]\s*@(?:From|To|Gelen|Giden)\s+").unwrap());

static DEATH_PATTERNS: Lazy<Vec<Regex>> = Lazy::new(|| {
    vec![
        Regex::new(r"(?i)\]\s*:\s*.+?\s+has been slain\.\s*$").unwrap(),
        Regex::new(r"(?i)\]\s*:\s*.+?\s+(?:katledildi|öldü)\.\s*$").unwrap(),
    ]
});

static LEVEL_UP_PATTERNS: Lazy<Vec<Regex>> = Lazy::new(|| {
    vec![
        Regex::new(r"(?i)\]\s*:\s*.+?\s+is now level\s+(\d+)\.\s*$").unwrap(),
        Regex::new(
            r"(?i)\]\s*:\s*(?:.+?\s+)?(?:artık\s+)?(\d+)\.\s*seviye(?:de(?:siniz)?|ye\s+ulaştı| oldu)?\.?\s*$",
        )
        .unwrap(),
        Regex::new(r"(?i)\]\s*:\s*.+?\s+seviye\s+(\d+)\s+oldu\.?\s*$").unwrap(),
    ]
});

static TOWN_AREA_ID_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)^(?:g\d+|act\d+|endgame)_town(?:_\d+)?$").unwrap());

/// Known town names lowercased with Turkish folding (matching v1.47.0 `client_log.py`).
const KNOWN_TOWN_NAMES_LOW: &[&str] = &[
    "clearfell encampment",
    "the ardura caravan",
    "ardura caravan",
    "ziggurat encampment",
    "the ziggurat refuge",
    "ziggurat refuge",
    "kingsmarch",
    "the hideaway",
    "hideaway",
    "gizli yer",
    "all that remains",
    "sığınak",
];

/// Errors emitted by `poe2-telemetry` IO, serialization, and watcher helpers.
#[derive(Debug, Error)]
pub enum TelemetryError {
    #[error("IO error: {0}")]
    Io(#[from] std::io::Error),
    #[error("JSON serialization error: {0}")]
    Json(#[from] serde_json::Error),
    #[error("File watcher error: {0}")]
    Watch(#[from] notify::Error),
}

/// Structured event category emitted by `parse_log_line`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum LogEventKind {
    AreaGenerated,
    AreaEntered,
    Death,
    LevelUp,
    Whisper,
}

/// Parsed `Client.txt` log line matching v1.47.0 `client_log.LogEvent`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct LogEvent {
    pub kind: LogEventKind,
    pub timestamp: f64,
    #[serde(default)]
    pub area_name: String,
    #[serde(default)]
    pub area_id: String,
    #[serde(default)]
    pub area_level: Option<i32>,
    #[serde(default)]
    pub instance_key: String,
    #[serde(default)]
    pub raw_line: String,
}

/// Current zone summary extracted passively from the tail of `Client.txt`.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct ZoneStatus {
    pub current_area: String,
    pub in_hideout: bool,
    pub last_town: String,
    pub log_path: String,
}

pub(crate) fn now_unix_secs() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

/// Return `true` when `area` represents a hideout (English or Turkish, using `tr_lower`).
pub fn is_hideout_area(area: &str) -> bool {
    let stripped = area.trim();
    if stripped.is_empty() {
        return false;
    }
    let low = stripped.to_lowercase();
    let tr_low = tr_lower(stripped);
    low.contains("hideout") || tr_low.contains("sığınak") || tr_low.contains("sığınağ")
}

/// Map language-independent internal town area IDs (`G1_town`..`G6_town`, `endgame_town`)
/// to canonical English display names.
pub fn town_name_from_area_id(area_id: &str) -> Option<String> {
    let low = area_id.trim().to_lowercase();
    let mapped = match low.as_str() {
        "g1_town" => Some("Clearfell Encampment"),
        "g2_town" => Some("The Ardura Caravan"),
        "g3_town" => Some("Ziggurat Encampment"),
        "g4_town" => Some("Kingsmarch"),
        "g5_town" => Some("The Hideaway"),
        "g6_town" => Some("All That Remains"),
        "endgame_town" => Some("The Ziggurat Refuge"),
        _ => None,
    };
    if let Some(name) = mapped {
        return Some(name.to_string());
    }
    if low.starts_with("map_") || low.starts_with("maps_") {
        return None;
    }
    if TOWN_AREA_ID_RE.is_match(&low) {
        return Some(area_id.to_string());
    }
    None
}

/// Return `true` when a localized entered area name matches a known town (excluding hideouts).
pub fn is_entered_town_name(name: &str) -> bool {
    let low = tr_lower(name.trim());
    if low.is_empty() || is_hideout_area(&low) {
        return false;
    }
    KNOWN_TOWN_NAMES_LOW
        .iter()
        .any(|&town| town != "sığınak" && low.contains(town))
}

/// Return `true` when `area` is either a town area ID (`G1_town`..`G6_town`, `endgame_town`, etc.)
/// or a known town name (EN/TR), never matching hideouts or `map_*_town` layouts.
pub fn is_town_area(area: &str) -> bool {
    let trimmed = area.trim();
    if trimmed.is_empty() || is_hideout_area(trimmed) {
        return false;
    }
    town_name_from_area_id(trimmed).is_some() || is_entered_town_name(trimmed)
}

fn match_entered_area(line: &str) -> Option<String> {
    for pat in ENTERED_PATTERNS.iter() {
        if let Some(caps) = pat.captures(line) {
            if let Some(m) = caps.get(1) {
                return Some(m.as_str().trim().to_string());
            }
        }
    }
    None
}

fn parse_log_timestamp(line: &str, fallback: Option<f64>) -> f64 {
    if let Some(caps) = LOG_TS_RE.captures(line) {
        let year = caps.get(1).and_then(|m| m.as_str().parse::<i32>().ok());
        let month = caps.get(2).and_then(|m| m.as_str().parse::<u32>().ok());
        let day = caps.get(3).and_then(|m| m.as_str().parse::<u32>().ok());
        let hour = caps.get(4).and_then(|m| m.as_str().parse::<u32>().ok());
        let minute = caps.get(5).and_then(|m| m.as_str().parse::<u32>().ok());
        let second = caps.get(6).and_then(|m| m.as_str().parse::<u32>().ok());

        if let (Some(y), Some(mo), Some(d), Some(h), Some(mi), Some(s)) =
            (year, month, day, hour, minute, second)
        {
            if let Some(naive_dt) =
                NaiveDate::from_ymd_opt(y, mo, d).and_then(|date| date.and_hms_opt(h, mi, s))
            {
                match Local.from_local_datetime(&naive_dt) {
                    LocalResult::Single(dt) | LocalResult::Ambiguous(dt, _) => {
                        return dt.timestamp() as f64;
                    }
                    LocalResult::None => {}
                }
            }
        }
    }
    fallback.unwrap_or_else(now_unix_secs)
}

fn make_instance_key(area_id: &str, seed: Option<&str>) -> String {
    let base = area_id.trim().to_lowercase();
    if base.is_empty() {
        return String::new();
    }
    match seed.map(str::trim).filter(|s| !s.is_empty()) {
        Some(s) => format!("{base}#{s}"),
        None => base,
    }
}

/// Parse a single `Client.txt` line into a structured `LogEvent`, or `None` if irrelevant.
pub fn parse_log_line(line: &str) -> Option<LogEvent> {
    parse_log_line_with_fallback(line, None)
}

/// Parse a single `Client.txt` line with an explicit fallback UNIX timestamp when no prefix timestamp exists.
pub fn parse_log_line_with_fallback(line: &str, fallback_ts: Option<f64>) -> Option<LogEvent> {
    let stripped = line.trim_end_matches(['\r', '\n']);
    if stripped.is_empty() {
        return None;
    }

    if let Some(caps) = GENERATING_RE.captures(stripped) {
        let level = caps.get(1)?.as_str().parse::<i32>().ok()?;
        let area_id = caps.get(2)?.as_str().trim();
        let seed = caps.get(3).map(|m| m.as_str());
        let area_name = town_name_from_area_id(area_id).unwrap_or_else(|| {
            if is_hideout_area(area_id) {
                area_id.to_string()
            } else {
                String::new()
            }
        });
        return Some(LogEvent {
            kind: LogEventKind::AreaGenerated,
            timestamp: parse_log_timestamp(stripped, fallback_ts),
            area_name,
            area_id: area_id.to_string(),
            area_level: Some(level),
            instance_key: make_instance_key(area_id, seed),
            raw_line: stripped.to_string(),
        });
    }

    if WHISPER_RE.is_match(stripped) {
        return Some(LogEvent {
            kind: LogEventKind::Whisper,
            timestamp: parse_log_timestamp(stripped, fallback_ts),
            area_name: String::new(),
            area_id: String::new(),
            area_level: None,
            instance_key: String::new(),
            raw_line: stripped.to_string(),
        });
    }

    if let Some(entered) = match_entered_area(stripped) {
        return Some(LogEvent {
            kind: LogEventKind::AreaEntered,
            timestamp: parse_log_timestamp(stripped, fallback_ts),
            area_name: entered,
            area_id: String::new(),
            area_level: None,
            instance_key: String::new(),
            raw_line: stripped.to_string(),
        });
    }

    for pat in DEATH_PATTERNS.iter() {
        if pat.is_match(stripped) {
            return Some(LogEvent {
                kind: LogEventKind::Death,
                timestamp: parse_log_timestamp(stripped, fallback_ts),
                area_name: String::new(),
                area_id: String::new(),
                area_level: None,
                instance_key: String::new(),
                raw_line: stripped.to_string(),
            });
        }
    }

    for pat in LEVEL_UP_PATTERNS.iter() {
        if let Some(caps) = pat.captures(stripped) {
            if let Some(level) = caps.get(1).and_then(|m| m.as_str().parse::<i32>().ok()) {
                return Some(LogEvent {
                    kind: LogEventKind::LevelUp,
                    timestamp: parse_log_timestamp(stripped, fallback_ts),
                    area_name: String::new(),
                    area_id: String::new(),
                    area_level: Some(level),
                    instance_key: String::new(),
                    raw_line: stripped.to_string(),
                });
            }
        }
    }

    None
}

#[cfg(any(windows, test))]
fn build_windows_log_candidates(program_files_86: &str, program_files: &str) -> Vec<PathBuf> {
    let drives = ["C:", "D:", "E:", "F:"];
    let rel_paths = [
        r"Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"Grinding Gear Games\Path of Exile 2\logs\Client.txt",
        r"Epic Games\PathOfExile2\logs\Client.txt",
        r"Games\Path of Exile 2\logs\Client.txt",
    ];

    let mut raw: Vec<String> = Vec::new();
    for base in [program_files_86, program_files] {
        let base_trimmed = base.trim_end_matches(['\\', '/']);
        for rel in rel_paths {
            raw.push(format!(r"{base_trimmed}\{rel}"));
        }
    }
    for drv in drives {
        for rel in rel_paths {
            raw.push(format!(r"{drv}\{rel}"));
        }
    }

    let mut seen: HashSet<String> = HashSet::new();
    let mut unique: Vec<PathBuf> = Vec::new();
    for candidate in raw {
        let key = candidate.to_lowercase();
        if seen.insert(key) {
            unique.push(PathBuf::from(candidate));
        }
    }
    unique
}

/// Detect common Path of Exile 2 `logs/Client.txt` installation paths on Windows.
/// Returns an empty `Vec` on non-Windows platforms, matching v1.47.0 `candidate_poe2_log_paths()`.
pub fn detect_client_log_paths() -> Vec<PathBuf> {
    #[cfg(windows)]
    {
        let pf86 = std::env::var("ProgramFiles(x86)")
            .ok()
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| r"C:\Program Files (x86)".to_string());
        let pf = std::env::var("ProgramFiles")
            .ok()
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| r"C:\Program Files".to_string());
        build_windows_log_candidates(&pf86, &pf)
    }
    #[cfg(not(windows))]
    {
        Vec::new()
    }
}

/// Find the active `Client.txt` path, preferring `custom_path` when it points to an existing file,
/// otherwise returning the most recently modified detected installation log.
pub fn find_poe2_client_log(custom_path: &str) -> Option<PathBuf> {
    let trimmed = custom_path.trim();
    if !trimmed.is_empty() {
        let cp = PathBuf::from(trimmed);
        if cp.is_file() {
            return Some(cp);
        }
    }
    detect_client_log_paths()
        .into_iter()
        .filter(|p| p.is_file())
        .max_by_key(|p| {
            std::fs::metadata(p)
                .and_then(|m| m.modified())
                .unwrap_or(UNIX_EPOCH)
        })
}

/// Open a file for read-only access without blocking writers or log rotation on Windows.
fn open_shared_read(path: &Path) -> std::io::Result<File> {
    let mut opts = OpenOptions::new();
    opts.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        // FILE_SHARE_READ (0x1) | FILE_SHARE_WRITE (0x2) | FILE_SHARE_DELETE (0x4)
        opts.share_mode(0x7);
    }
    opts.open(path)
}

fn file_inode(meta: &Metadata) -> Option<u64> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let ino = meta.ino();
        if ino == 0 {
            None
        } else {
            Some(ino)
        }
    }
    #[cfg(not(unix))]
    {
        let _ = meta;
        None
    }
}

/// Incremental byte-offset tailer for PoE 2 `logs/Client.txt`.
///
/// Opens the file with shared read/write/delete access on Windows (`share_mode(0x7)`),
/// closes the handle immediately after each `poll()`, holds back incomplete trailing
/// lines until `\n` arrives, and detects truncation or rotation (size shrink or inode change).
#[derive(Debug)]
pub struct ClientLogTailer {
    explicit_path: Option<PathBuf>,
    active_path: Option<PathBuf>,
    offset: u64,
    inode: Option<u64>,
    remainder: Vec<u8>,
    start_at_end: bool,
    pending_gen: Option<LogEvent>,
}

impl Default for ClientLogTailer {
    fn default() -> Self {
        Self::new(None, true)
    }
}

impl ClientLogTailer {
    pub fn new(path: Option<PathBuf>, start_at_end: bool) -> Self {
        let mut tailer = Self {
            explicit_path: path.filter(|p| !p.as_os_str().is_empty()),
            active_path: None,
            offset: 0,
            inode: None,
            remainder: Vec::new(),
            start_at_end,
            pending_gen: None,
        };
        if let Some(resolved) = tailer.resolved_path() {
            tailer.bind_path(resolved, tailer.start_at_end);
        }
        tailer
    }

    /// Return the active `Client.txt` path if it exists on disk.
    pub fn resolved_path(&self) -> Option<PathBuf> {
        match &self.explicit_path {
            Some(p) => p.is_file().then(|| p.clone()),
            None => find_poe2_client_log(""),
        }
    }

    /// Switch the watched `Client.txt` path (`None` enables auto-discovery).
    pub fn set_path(&mut self, path: Option<PathBuf>, seek_end: Option<bool>) {
        let new_explicit = path.filter(|p| !p.as_os_str().is_empty());
        if new_explicit == self.explicit_path && seek_end.is_none() {
            return;
        }
        self.explicit_path = new_explicit;
        self.active_path = None;
        self.offset = 0;
        self.inode = None;
        self.remainder.clear();
        self.pending_gen = None;
        if let Some(resolved) = self.resolved_path() {
            let should_seek_end = seek_end.unwrap_or(self.start_at_end);
            self.bind_path(resolved, should_seek_end);
        }
    }

    /// Move the read offset to the current end of the resolved file.
    pub fn seek_to_end(&mut self) {
        if let Some(resolved) = self.resolved_path() {
            self.bind_path(resolved, true);
        }
    }

    /// Reset the read offset to byte 0 and drop any buffered partial line.
    pub fn seek_to_start(&mut self) {
        self.offset = 0;
        self.remainder.clear();
        self.pending_gen = None;
    }

    fn bind_path(&mut self, path: PathBuf, seek_end: bool) {
        self.remainder.clear();
        self.pending_gen = None;
        match std::fs::metadata(&path) {
            Ok(meta) => {
                self.inode = file_inode(&meta);
                self.offset = if seek_end { meta.len() } else { 0 };
            }
            Err(_) => {
                self.inode = None;
                self.offset = 0;
            }
        }
        self.active_path = Some(path);
    }

    fn attach_pending_generation(&mut self, ev: LogEvent) -> LogEvent {
        let Some(pending) = self.pending_gen.take() else {
            return ev;
        };
        if (ev.timestamp - pending.timestamp).abs() <= 60.0 {
            LogEvent {
                kind: ev.kind,
                timestamp: ev.timestamp,
                area_name: ev.area_name,
                area_id: pending.area_id,
                area_level: pending.area_level,
                instance_key: pending.instance_key,
                raw_line: ev.raw_line,
            }
        } else {
            ev
        }
    }

    /// Read newly appended bytes and return parsed `LogEvent`s.
    pub fn poll(&mut self) -> Vec<LogEvent> {
        let Some(path) = self.resolved_path() else {
            return Vec::new();
        };

        if self.active_path.as_deref() != Some(path.as_path()) {
            // If an explicit file did not exist when constructed and appears later,
            // read from byte 0 so initial lines written right after creation aren't missed.
            let seek_end =
                self.start_at_end && self.active_path.is_none() && self.explicit_path.is_none();
            self.bind_path(path.clone(), seek_end);
        }

        let meta = match std::fs::metadata(&path) {
            Ok(m) => m,
            Err(_) => return Vec::new(),
        };
        let size = meta.len();
        let ino = file_inode(&meta);

        // Truncation or log rotation detection
        let rotated = self.inode.is_some() && ino.is_some() && ino != self.inode;
        if size < self.offset || rotated {
            self.offset = 0;
            self.remainder.clear();
            self.pending_gen = None;
            self.inode = ino;
        }

        if size == self.offset {
            return Vec::new();
        }

        let mut chunk = Vec::new();
        let read_res = (|| -> std::io::Result<()> {
            let mut fh = open_shared_read(&path)?;
            fh.seek(SeekFrom::Start(self.offset))?;
            fh.read_to_end(&mut chunk)?;
            Ok(())
        })();
        if read_res.is_err() || chunk.is_empty() {
            return Vec::new();
        }

        self.offset = self.offset.saturating_add(chunk.len() as u64);
        self.inode = ino;

        let mut data = std::mem::take(&mut self.remainder);
        data.extend_from_slice(&chunk);

        let Some(last_nl) = data.iter().rposition(|&b| b == b'\n') else {
            self.remainder = data;
            return Vec::new();
        };

        let complete = &data[..=last_nl];
        self.remainder = data[last_nl + 1..].to_vec();
        let text = String::from_utf8_lossy(complete);

        let mut events = Vec::new();
        for raw_line in text.lines() {
            let Some(ev) = parse_log_line(raw_line) else {
                continue;
            };
            match ev.kind {
                LogEventKind::AreaGenerated => {
                    self.pending_gen = Some(ev.clone());
                    events.push(ev);
                }
                LogEventKind::AreaEntered => {
                    events.push(self.attach_pending_generation(ev));
                }
                _ => events.push(ev),
            }
        }
        events
    }

    fn watch_dir_hint(&self) -> Option<PathBuf> {
        let target = self
            .resolved_path()
            .or_else(|| self.explicit_path.clone())?;
        target
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .map(Path::to_path_buf)
    }
}

/// Start a non-recursive `notify` file watcher on `dir`, sending coalesced notifications to `tx`.
pub fn start_notify_watcher(
    dir: &Path,
    tx: mpsc::Sender<()>,
) -> Result<RecommendedWatcher, TelemetryError> {
    let mut watcher = notify::recommended_watcher(move |res: notify::Result<Event>| {
        if res.is_ok() {
            let _ = tx.try_send(());
        }
    })?;
    watcher.watch(dir, RecursiveMode::NonRecursive)?;
    Ok(watcher)
}

/// Run an async `notify`-driven tail loop with periodic fallback polling (critical for Windows
/// buffered writes to `Client.txt`). Never holds the `MutexGuard` across `.await`.
pub async fn run_watcher<F>(
    tailer: Arc<Mutex<ClientLogTailer>>,
    poll_interval: Duration,
    mut shutdown: watch::Receiver<bool>,
    mut on_events: F,
) -> Result<(), TelemetryError>
where
    F: FnMut(Vec<LogEvent>) + Send,
{
    let (fs_tx, mut fs_rx) = mpsc::channel::<()>(16);
    let mut watched_dir: Option<PathBuf> = None;
    let mut _active_watcher: Option<RecommendedWatcher> = None;

    loop {
        if *shutdown.borrow() {
            break;
        }

        let (events, desired_dir) = {
            let mut guard = tailer.lock().unwrap_or_else(|e| e.into_inner());
            (guard.poll(), guard.watch_dir_hint())
        };

        if desired_dir != watched_dir {
            _active_watcher = None;
            watched_dir = desired_dir.clone();
            if let Some(dir) = desired_dir {
                if dir.is_dir() {
                    match start_notify_watcher(&dir, fs_tx.clone()) {
                        Ok(watcher) => {
                            _active_watcher = Some(watcher);
                        }
                        Err(err) => {
                            tracing::warn!(
                                dir = %dir.display(),
                                error = %err,
                                "Client.txt notify watcher unavailable; falling back to polling"
                            );
                        }
                    }
                }
            }
        }

        if !events.is_empty() {
            on_events(events);
        }

        tokio::select! {
            changed = shutdown.changed() => {
                if changed.is_err() || *shutdown.borrow() {
                    break;
                }
            }
            maybe_sig = fs_rx.recv() => {
                if maybe_sig.is_some() {
                    while fs_rx.try_recv().is_ok() {}
                }
            }
            _ = tokio::time::sleep(poll_interval) => {}
        }
    }
    Ok(())
}

/// Parse current zone, hideout flag, and last town from the tail text of `Client.txt`.
pub fn parse_zone_status_from_text(log_text: &str, log_path: &str) -> ZoneStatus {
    let mut current_area = String::new();
    let mut in_hideout = false;
    let mut last_town = String::new();

    for line in log_text.lines() {
        if let Some(caps) = GENERATING_RE.captures(line) {
            if let Some(m) = caps.get(2) {
                let area_id = m.as_str().trim();
                if is_hideout_area(area_id) {
                    current_area = area_id.to_string();
                    in_hideout = true;
                } else if let Some(town) = town_name_from_area_id(area_id) {
                    last_town = town.clone();
                    current_area = town;
                    in_hideout = false;
                } else {
                    current_area = area_id.to_string();
                    in_hideout = false;
                }
            }
            continue;
        }

        if let Some(entered) = match_entered_area(line) {
            if is_hideout_area(&entered) {
                current_area = entered;
                in_hideout = true;
            } else {
                current_area = entered.clone();
                in_hideout = false;
                if is_entered_town_name(&entered) {
                    last_town = entered;
                }
            }
        }
    }

    ZoneStatus {
        current_area,
        in_hideout,
        last_town,
        log_path: log_path.to_string(),
    }
}

/// Passively read the last 512 KB of `Client.txt` and return the current `ZoneStatus`.
pub fn get_current_zone_status(custom_path: &str) -> ZoneStatus {
    let Some(path) = find_poe2_client_log(custom_path) else {
        return ZoneStatus::default();
    };
    let log_path = path.to_string_lossy().into_owned();
    let res = (|| -> std::io::Result<String> {
        let mut fh = open_shared_read(&path)?;
        let size = fh.metadata()?.len();
        if size > TAIL_BYTES {
            fh.seek(SeekFrom::Start(size - TAIL_BYTES))?;
        }
        let mut buf = Vec::new();
        fh.read_to_end(&mut buf)?;
        Ok(String::from_utf8_lossy(&buf).into_owned())
    })();

    match res {
        Ok(text) => parse_zone_status_from_text(&text, &log_path),
        Err(_) => ZoneStatus {
            log_path,
            ..ZoneStatus::default()
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn windows_candidates_deduplicate_preserving_order() {
        let paths = build_windows_log_candidates(r"C:\Program Files (x86)", r"C:\Program Files");
        assert!(paths.len() >= 25);
        assert_eq!(
            paths[0],
            PathBuf::from(
                r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt"
            )
        );
        let lower_set: HashSet<String> = paths
            .iter()
            .map(|p| p.to_string_lossy().to_lowercase())
            .collect();
        assert_eq!(lower_set.len(), paths.len());
    }
}

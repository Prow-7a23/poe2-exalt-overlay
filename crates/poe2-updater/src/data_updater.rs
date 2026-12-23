//! Hot-data JSON bundle updater (port of `poe2_exalt_overlay/data_updater.py`).
//!
//! Fetches `data-manifest.json` and `poe2-data-bundle.zip` from GitHub Releases,
//! enforces strict archive security limits (zip-slip, symlinks, JSON-only allowlist,
//! streaming uncompressed byte cap, whole-bundle and per-file SHA-256), and performs
//! an atomic staged directory swap with Windows AV lock retry and rollback.

use crate::updater::{is_newer_version, LATEST_RELEASE_API};
use crate::{
    clear_readonly, constant_time_eq, is_safe_http_url, is_transient_lock_error, is_valid_sha256,
    parse_sha256_hex, remove_path_force, retry_fs_with_policy, unique_scratch_suffix,
    validate_common_zip_path, validate_unix_mode, verify_file_sha256, ProgressCallback,
    UpdaterError,
};
use poe2_core::config::get_cache_dir;
use poe2_core::APP_VERSION;
use regex::Regex;
use serde::{Deserialize, Deserializer, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashSet};
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, LazyLock, Mutex};
use std::time::Duration;
use tempfile::{Builder as TempBuilder, NamedTempFile};
use zip::ZipArchive;

pub const DATA_BUNDLE_ASSET: &str = "poe2-data-bundle.zip";
pub const DATA_MANIFEST_ASSET: &str = "data-manifest.json";
pub const MANIFEST_FILENAME: &str = ".manifest.json";

/// Maximum allowed compressed bundle size: 50 MiB.
pub const MAX_ZIP_BYTES: u64 = 50 * 1024 * 1024;
/// Maximum allowed total uncompressed payload size: 150 MiB.
pub const MAX_UNCOMPRESSED_BYTES: u64 = 150 * 1024 * 1024;
/// Maximum allowed number of JSON file entries in a bundle.
pub const MAX_ENTRIES: usize = 500;
/// Maximum allowed manifest JSON payload size when fetching remotely: 5 MiB.
pub const MAX_MANIFEST_BYTES: u64 = 5 * 1024 * 1024;

static DRIVE_PREFIX_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[a-zA-Z]:").expect("valid drive regex"));

fn default_schema_version() -> u32 {
    1
}

fn default_bundle_name() -> String {
    DATA_BUNDLE_ASSET.to_string()
}

/// Configurable extraction limits (defaults to hardened production constants).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ExtractionLimits {
    pub max_zip_bytes: u64,
    pub max_uncompressed_bytes: u64,
    pub max_entries: usize,
}

impl Default for ExtractionLimits {
    fn default() -> Self {
        Self {
            max_zip_bytes: MAX_ZIP_BYTES,
            max_uncompressed_bytes: MAX_UNCOMPRESSED_BYTES,
            max_entries: MAX_ENTRIES,
        }
    }
}

/// Per-file metadata entry inside `data-manifest.json`.
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct HotDataFileEntry {
    pub sha256: String,
    #[serde(default)]
    pub size: u64,
}

impl<'de> Deserialize<'de> for HotDataFileEntry {
    fn deserialize<D>(deserializer: D) -> Result<Self, D::Error>
    where
        D: Deserializer<'de>,
    {
        #[derive(Deserialize)]
        #[serde(untagged)]
        enum RawEntry {
            Object {
                sha256: String,
                #[serde(default)]
                size: u64,
            },
            HashOnly(String),
        }

        match RawEntry::deserialize(deserializer)? {
            RawEntry::Object { sha256, size } => Ok(Self {
                sha256: sha256.trim().to_ascii_lowercase(),
                size,
            }),
            RawEntry::HashOnly(sha256) => Ok(Self {
                sha256: sha256.trim().to_ascii_lowercase(),
                size: 0,
            }),
        }
    }
}

/// Schema for `data-manifest.json` and the installed `.manifest.json`.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct HotDataManifest {
    #[serde(default = "default_schema_version")]
    pub schema_version: u32,
    pub data_version: String,
    #[serde(default)]
    pub min_app_version: String,
    #[serde(default = "default_bundle_name")]
    pub bundle_name: String,
    #[serde(default)]
    pub bundle_size: u64,
    #[serde(default)]
    pub bundle_sha256: String,
    #[serde(default)]
    pub file_count: usize,
    #[serde(default)]
    pub release_tag: String,
    #[serde(default)]
    pub created_at: String,
    #[serde(default)]
    pub files: BTreeMap<String, HotDataFileEntry>,
}

/// Resolved hot-data update descriptor ready for `HotDataUpdater::download_and_install`.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct DataUpdateInfo {
    pub data_version: String,
    pub bundle_url: String,
    pub bundle_size: u64,
    pub bundle_sha256: String,
    pub manifest_url: String,
    pub file_count: usize,
    pub release_tag: String,
    #[serde(default)]
    pub min_app_version: String,
    #[serde(default)]
    pub files: BTreeMap<String, HotDataFileEntry>,
}

/// Result of checking GitHub Releases for a newer hot-data bundle.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum HotDataStatus {
    UpToDate {
        local_version: String,
    },
    UpdateAvailable {
        local_version: String,
        info: DataUpdateInfo,
    },
    NoBundleFound,
    IncompatibleAppVersion {
        current_app_version: String,
        min_app_version: String,
        data_version: String,
    },
}

/// Returns the default hot-data override directory (`<cache_dir>/hot_data`).
pub fn default_hot_data_dir() -> PathBuf {
    get_cache_dir().join("hot_data")
}

fn is_windows_reserved_stem(filename: &str) -> bool {
    let stem = filename
        .split('.')
        .next()
        .unwrap_or("")
        .to_ascii_uppercase();
    matches!(
        stem.as_str(),
        "CON"
            | "PRN"
            | "AUX"
            | "NUL"
            | "COM1"
            | "COM2"
            | "COM3"
            | "COM4"
            | "COM5"
            | "COM6"
            | "COM7"
            | "COM8"
            | "COM9"
            | "LPT1"
            | "LPT2"
            | "LPT3"
            | "LPT4"
            | "LPT5"
            | "LPT6"
            | "LPT7"
            | "LPT8"
            | "LPT9"
    )
}

/// Validates and normalizes a hot-data ZIP entry or manifest path.
///
/// Allowed file paths (after stripping an optional single leading `data/` prefix
/// for v1.47.0 bundle compatibility):
/// - root `*.json`
/// - `client_maps/*.json`
///
/// Rejects ZIP-slip (`..`, leading `/`, Windows drive letters, `:`, `\`), null bytes,
/// `.manifest.json`, Windows reserved device names, nested subdirs, and non-JSON files.
pub fn validate_data_entry_path(raw_name: &str, is_dir: bool) -> Result<String, UpdaterError> {
    validate_common_zip_path(raw_name, raw_name.as_bytes())?;
    if DRIVE_PREFIX_RE.is_match(raw_name) {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Windows drive prefix not allowed: {raw_name:?}"
        )));
    }

    if !is_dir && raw_name.ends_with('/') {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "File entry must not end with '/': {raw_name:?}"
        )));
    }

    let trimmed = if is_dir {
        raw_name.trim_end_matches('/')
    } else {
        raw_name
    };
    if trimmed.is_empty() {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Invalid root entry in archive: {raw_name:?}"
        )));
    }

    let parts: Vec<&str> = trimmed.split('/').collect();
    for part in &parts {
        if part.is_empty() || *part == "." || *part == ".." {
            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                "Unsafe path segment in archive entry: {raw_name:?}"
            )));
        }
        if part.ends_with(' ') || part.ends_with('.') {
            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                "Trailing dot/space in path segment: {raw_name:?}"
            )));
        }
    }

    // Strip at most one leading "data" segment so v1.47.0 bundles (`data/...`) install
    // directly into `hot_data/` matching `poe2_core::data_loader::resolve_data_file`.
    let rel_parts: &[&str] = if parts.first() == Some(&"data") {
        &parts[1..]
    } else {
        &parts[..]
    };

    if is_dir {
        return match rel_parts {
            [] => Ok("data".to_string()),
            ["client_maps"] => Ok("client_maps".to_string()),
            _ => Err(UpdaterError::UnsafeArchiveEntry(format!(
                "Directory not allowed in hot-data archive: {raw_name:?}"
            ))),
        };
    }

    let normalized = match rel_parts {
        [file] => {
            validate_json_filename(file, raw_name)?;
            (*file).to_string()
        }
        ["client_maps", file] => {
            validate_json_filename(file, raw_name)?;
            format!("client_maps/{file}")
        }
        _ => {
            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                "Only root '*.json' or 'client_maps/*.json' entries are allowed: {raw_name:?}"
            )));
        }
    };

    Ok(normalized)
}

fn validate_json_filename(file: &str, raw_name: &str) -> Result<(), UpdaterError> {
    let lower = file.to_ascii_lowercase();
    if !lower.ends_with(".json") {
        return Err(UpdaterError::DisallowedFileType(format!(
            "Non-JSON file not allowed in archive: {raw_name:?}"
        )));
    }
    if lower == ".json" {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Invalid empty JSON filename: {raw_name:?}"
        )));
    }
    if lower == MANIFEST_FILENAME {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Archive must not contain reserved {MANIFEST_FILENAME}: {raw_name:?}"
        )));
    }
    if is_windows_reserved_stem(file) {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Reserved Windows device filename rejected: {raw_name:?}"
        )));
    }
    Ok(())
}

/// Validates and canonicalizes manifest `files` keys to normalized relative POSIX paths.
pub(crate) fn normalize_manifest_files(
    raw_files: &BTreeMap<String, HotDataFileEntry>,
    max_entries: usize,
) -> Result<BTreeMap<String, HotDataFileEntry>, UpdaterError> {
    if raw_files.len() > max_entries {
        return Err(UpdaterError::EntryLimitExceeded {
            limit: max_entries,
            detail: "Manifest contains too many files.".to_string(),
        });
    }
    let mut normalized = BTreeMap::new();
    for (raw_key, entry) in raw_files {
        let key = validate_data_entry_path(raw_key, false)?;
        let digest = entry.sha256.trim().to_ascii_lowercase();
        if !is_valid_sha256(&digest) {
            return Err(UpdaterError::InvalidChecksum(format!(
                "Invalid SHA-256 in manifest for {raw_key:?}"
            )));
        }
        if normalized
            .insert(
                key.clone(),
                HotDataFileEntry {
                    sha256: digest,
                    size: entry.size,
                },
            )
            .is_some()
        {
            return Err(UpdaterError::DuplicateEntry(format!(
                "Duplicate normalized manifest entry: {key:?}"
            )));
        }
    }
    Ok(normalized)
}

/// Reads and validates `.manifest.json` from `hot_data_dir`.
fn read_valid_local_manifest(hot_data_dir: &Path) -> Option<HotDataManifest> {
    let manifest_path = hot_data_dir.join(MANIFEST_FILENAME);
    let meta = fs::symlink_metadata(&manifest_path).ok()?;
    if meta.file_type().is_symlink() || !meta.is_file() {
        return None;
    }
    let raw = fs::read_to_string(&manifest_path).ok()?;
    let mut manifest: HotDataManifest = serde_json::from_str(&raw).ok()?;
    if manifest.data_version.trim().is_empty() {
        return None;
    }
    manifest.files = normalize_manifest_files(&manifest.files, MAX_ENTRIES).ok()?;
    Some(manifest)
}

/// Resolves a verified hot-data JSON file inside `hot_data_dir`, or `None` if absent,
/// unverified, corrupt, symlinked, or escaping `hot_data_dir`.
pub fn resolve_hot_data_file(rel_path: &str, hot_data_dir: &Path) -> Option<PathBuf> {
    if !hot_data_dir.is_dir() {
        return None;
    }
    let normalized = validate_data_entry_path(rel_path, false).ok()?;
    let manifest = read_valid_local_manifest(hot_data_dir)?;
    if manifest.files.is_empty() || !manifest.files.contains_key(&normalized) {
        return None;
    }

    let mut candidate = hot_data_dir.to_path_buf();
    for seg in normalized.split('/') {
        candidate.push(seg);
    }
    let meta = fs::symlink_metadata(&candidate).ok()?;
    if meta.file_type().is_symlink() || !meta.is_file() {
        return None;
    }
    let base_canon = fs::canonicalize(hot_data_dir).ok()?;
    let cand_canon = fs::canonicalize(&candidate).ok()?;
    if !cand_canon.starts_with(&base_canon) {
        return None;
    }
    Some(candidate)
}

fn find_release_data_assets(assets: &[Value]) -> (Option<&Value>, Option<&Value>) {
    let mut manifest_asset = None;
    let mut bundle_asset = None;
    for asset in assets {
        let name = asset
            .get("name")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_ascii_lowercase();
        if name == DATA_MANIFEST_ASSET {
            manifest_asset = Some(asset);
        } else if name == DATA_BUNDLE_ASSET {
            bundle_asset = Some(asset);
        }
    }
    (manifest_asset, bundle_asset)
}

fn select_release_payload(payload: &Value) -> Option<(String, &Value, &Value)> {
    let candidates: Vec<&Value> = match payload {
        Value::Object(_) => vec![payload],
        Value::Array(items) => items
            .iter()
            .filter(|item| {
                item.is_object() && !item.get("draft").and_then(Value::as_bool).unwrap_or(false)
            })
            .collect(),
        _ => return None,
    };

    for release in candidates {
        let Some(assets) = release.get("assets").and_then(Value::as_array) else {
            continue;
        };
        let (Some(manifest_asset), Some(bundle_asset)) = find_release_data_assets(assets) else {
            continue;
        };
        let tag = release
            .get("tag_name")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_string();
        return Some((tag, manifest_asset, bundle_asset));
    }
    None
}

fn parse_non_negative_u64(val: Option<&Value>) -> Option<u64> {
    match val? {
        Value::Number(n) => n.as_u64(),
        Value::String(s) => s.trim().parse::<u64>().ok(),
        _ => None,
    }
}

/// Cleans up stale `.hot_data_old_*` and `.hot_data_stage_*` directories left by prior runs.
fn cleanup_stale_scratch(scratch_parent: &Path, skip: Option<&Path>) {
    let Ok(entries) = fs::read_dir(scratch_parent) else {
        return;
    };
    let skip_canon = skip.and_then(|p| fs::canonicalize(p).ok());
    for entry in entries.flatten() {
        let name = entry.file_name();
        let name_str = name.to_string_lossy();
        if !name_str.starts_with(".hot_data_old_") && !name_str.starts_with(".hot_data_stage_") {
            continue;
        }
        let path = entry.path();
        if let Some(ref sc) = skip_canon {
            if fs::canonicalize(&path).ok().as_ref() == Some(sc) {
                continue;
            }
        }
        remove_path_force(&path);
    }
}

fn atomic_copy_file(
    src: &Path,
    dest: &Path,
    retries: usize,
    base_delay: Duration,
) -> Result<(), UpdaterError> {
    if let Some(parent) = dest.parent() {
        fs::create_dir_all(parent)?;
    }
    let parent = dest
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let mut tmp = NamedTempFile::new_in(parent)?;
    {
        let mut reader = File::open(src)?;
        io::copy(&mut reader, &mut tmp)?;
        tmp.as_file().sync_all()?;
    }
    clear_readonly(dest);
    let tmp_path = tmp.into_temp_path();
    let dest_owned = dest.to_path_buf();
    let res = retry_fs_with_policy(|| fs::rename(&tmp_path, &dest_owned), retries, base_delay);
    if let Err(err) = res {
        let _ = fs::remove_file(&tmp_path);
        return Err(UpdaterError::Io(err));
    }
    Ok(())
}

fn collect_relative_files(base: &Path, current: &Path, out: &mut Vec<PathBuf>) -> io::Result<()> {
    for entry in fs::read_dir(current)? {
        let entry = entry?;
        let path = entry.path();
        let meta = fs::symlink_metadata(&path)?;
        if meta.file_type().is_symlink() {
            continue;
        }
        if meta.is_dir() {
            collect_relative_files(base, &path, out)?;
        } else if meta.is_file() {
            if let Ok(rel) = path.strip_prefix(base) {
                out.push(rel.to_path_buf());
            }
        }
    }
    Ok(())
}

fn collect_dirs_deepest_first(current: &Path, out: &mut Vec<PathBuf>) -> io::Result<()> {
    for entry in fs::read_dir(current)? {
        let entry = entry?;
        let path = entry.path();
        let meta = fs::symlink_metadata(&path)?;
        if meta.file_type().is_symlink() || !meta.is_dir() {
            continue;
        }
        collect_dirs_deepest_first(&path, out)?;
        out.push(path);
    }
    Ok(())
}

/// Fallback used when Windows locks the directory itself against renaming.
/// Atomically replaces every data file first and writes `.manifest.json` LAST.
fn sync_directory_in_place(
    stage_dir: &Path,
    target_dir: &Path,
    retries: usize,
    base_delay: Duration,
) -> Result<(), UpdaterError> {
    fs::create_dir_all(target_dir)?;
    let mut all_rels = Vec::new();
    collect_relative_files(stage_dir, stage_dir, &mut all_rels)?;

    let manifest_rel = PathBuf::from(MANIFEST_FILENAME);
    let mut data_rels: Vec<PathBuf> = all_rels
        .iter()
        .filter(|r| **r != manifest_rel)
        .cloned()
        .collect();
    data_rels.sort();

    for rel in &data_rels {
        atomic_copy_file(
            &stage_dir.join(rel),
            &target_dir.join(rel),
            retries,
            base_delay,
        )?;
    }

    let has_manifest = all_rels.contains(&manifest_rel);
    if has_manifest {
        atomic_copy_file(
            &stage_dir.join(&manifest_rel),
            &target_dir.join(&manifest_rel),
            retries,
            base_delay,
        )?;
    }

    let expected: HashSet<PathBuf> = all_rels.into_iter().collect();
    let mut existing = Vec::new();
    collect_relative_files(target_dir, target_dir, &mut existing)?;
    for rel in existing {
        if !expected.contains(&rel) {
            let p = target_dir.join(rel);
            clear_readonly(&p);
            let _ = fs::remove_file(p);
        }
    }

    let mut dirs = Vec::new();
    let _ = collect_dirs_deepest_first(target_dir, &mut dirs);
    for dir in dirs {
        let _ = fs::remove_dir(dir);
    }

    remove_path_force(stage_dir);
    Ok(())
}

/// Atomically swaps `stage_dir` into `target_dir` with retry loop and rollback on failure.
pub fn atomic_swap_directory(
    stage_dir: &Path,
    target_dir: &Path,
    scratch_parent: &Path,
) -> Result<(), UpdaterError> {
    atomic_swap_directory_with_ops(
        stage_dir,
        target_dir,
        scratch_parent,
        |src, dst| fs::rename(src, dst),
        5,
        Duration::from_millis(80),
    )
}

/// Testable variant of [`atomic_swap_directory`] with injectable rename closure and retry policy.
pub fn atomic_swap_directory_with_ops<F>(
    stage_dir: &Path,
    target_dir: &Path,
    scratch_parent: &Path,
    mut rename_fn: F,
    retries: usize,
    base_delay: Duration,
) -> Result<(), UpdaterError>
where
    F: FnMut(&Path, &Path) -> io::Result<()>,
{
    if let Some(parent) = target_dir.parent() {
        fs::create_dir_all(parent)?;
    }
    cleanup_stale_scratch(scratch_parent, Some(stage_dir));

    let backup_dir = scratch_parent.join(format!(".hot_data_old_{}", unique_scratch_suffix()));
    let existing_meta = fs::symlink_metadata(target_dir).ok();
    let had_existing = existing_meta.is_some();
    let target_is_real_dir = existing_meta
        .as_ref()
        .is_some_and(|m| !m.file_type().is_symlink() && m.is_dir());

    if had_existing {
        if let Err(err) =
            retry_fs_with_policy(|| rename_fn(target_dir, &backup_dir), retries, base_delay)
        {
            if target_is_real_dir && is_transient_lock_error(&err) {
                tracing::warn!(
                    error = %err,
                    "Target hot-data dir locked; falling back to in-place atomic file sync"
                );
                return sync_directory_in_place(stage_dir, target_dir, retries, base_delay);
            }
            return Err(UpdaterError::SwapFailed(format!(
                "Failed to move existing hot-data directory aside: {err}"
            )));
        }
    }

    if let Err(err) = retry_fs_with_policy(|| rename_fn(stage_dir, target_dir), retries, base_delay)
    {
        // Roll back existing directory if it was moved to backup.
        if had_existing
            && fs::symlink_metadata(&backup_dir).is_ok()
            && fs::symlink_metadata(target_dir).is_err()
        {
            if let Err(rb_err) =
                retry_fs_with_policy(|| rename_fn(&backup_dir, target_dir), retries, base_delay)
            {
                tracing::error!(error = %rb_err, "Failed to roll back hot-data backup directory");
            }
        }
        return Err(UpdaterError::SwapFailed(format!(
            "Failed to swap staged hot-data directory into place (rolled back): {err}"
        )));
    }

    if fs::symlink_metadata(&backup_dir).is_ok() {
        remove_path_force(&backup_dir);
    }
    Ok(())
}

/// Safely extracts a hot-data ZIP archive into `stage_dir`, enforcing all security limits,
/// JSON validity, and per-file SHA-256 verification against `expected_files`.
pub fn extract_and_verify_bundle_with_limits(
    zip_path: &Path,
    stage_dir: &Path,
    expected_file_count: usize,
    expected_files: &BTreeMap<String, HotDataFileEntry>,
    limits: ExtractionLimits,
) -> Result<BTreeMap<String, HotDataFileEntry>, UpdaterError> {
    if expected_files.is_empty() {
        return Err(UpdaterError::InvalidManifest(
            "Manifest 'files' map must not be empty for per-file SHA-256 verification.".to_string(),
        ));
    }
    let normalized_expected = normalize_manifest_files(expected_files, limits.max_entries)?;
    let stage_canon = fs::canonicalize(stage_dir)?;

    let file = File::open(zip_path)?;
    let zip_len = file.metadata()?.len();
    if zip_len > limits.max_zip_bytes {
        return Err(UpdaterError::SizeLimitExceeded {
            limit: limits.max_zip_bytes,
            detail: format!("ZIP archive size {zip_len} bytes exceeds limit"),
        });
    }

    let mut archive = ZipArchive::new(file)?;
    let max_headers = limits.max_entries.saturating_mul(2);
    if archive.len() > max_headers {
        return Err(UpdaterError::EntryLimitExceeded {
            limit: max_headers,
            detail: format!("Archive contains {} headers", archive.len()),
        });
    }

    let mut seen_files: HashSet<String> = HashSet::new();
    let mut extracted: BTreeMap<String, HotDataFileEntry> = BTreeMap::new();
    let mut total_extracted: u64 = 0;

    for idx in 0..archive.len() {
        let mut entry = archive.by_index(idx)?;
        let raw_name = entry.name().to_string();
        let raw_bytes = entry.name_raw().to_vec();

        if entry.encrypted() {
            return Err(UpdaterError::EncryptedEntry(raw_name));
        }

        validate_unix_mode(&raw_name, entry.unix_mode())?;
        validate_common_zip_path(&raw_name, &raw_bytes)?;

        let is_dir = entry.is_dir();
        let normalized = validate_data_entry_path(&raw_name, is_dir)?;
        if is_dir {
            continue;
        }

        if !seen_files.insert(normalized.clone()) {
            return Err(UpdaterError::DuplicateEntry(normalized));
        }
        if seen_files.len() > limits.max_entries {
            return Err(UpdaterError::EntryLimitExceeded {
                limit: limits.max_entries,
                detail: format!("More than {} JSON files in bundle", limits.max_entries),
            });
        }

        // Fast-fail if header already claims excessive size (do not rely on header alone!).
        if entry.size() > limits.max_uncompressed_bytes {
            return Err(UpdaterError::SizeLimitExceeded {
                limit: limits.max_uncompressed_bytes,
                detail: format!("Header size {} exceeds limit for {raw_name}", entry.size()),
            });
        }

        // Enforce streaming byte cap using `.take(remaining + 1)` so forged headers cannot bypass.
        let remaining = limits
            .max_uncompressed_bytes
            .saturating_sub(total_extracted);
        let mut limited_reader = (&mut entry).take(remaining.saturating_add(1));
        let mut hasher = Sha256::new();
        let mut content = Vec::new();
        let mut chunk = [0u8; 64 * 1024];
        let mut file_bytes: u64 = 0;

        loop {
            let n = limited_reader.read(&mut chunk)?;
            if n == 0 {
                break;
            }
            let n_u64 = n as u64;
            file_bytes = file_bytes.saturating_add(n_u64);
            total_extracted = total_extracted.saturating_add(n_u64);
            if total_extracted > limits.max_uncompressed_bytes {
                return Err(UpdaterError::SizeLimitExceeded {
                    limit: limits.max_uncompressed_bytes,
                    detail: format!(
                        "Streamed uncompressed bytes exceeded limit while extracting {normalized}"
                    ),
                });
            }
            hasher.update(&chunk[..n]);
            content.extend_from_slice(&chunk[..n]);
        }

        // Validate UTF-8 and JSON syntax before staging.
        serde_json::from_slice::<Value>(&content).map_err(|source| UpdaterError::CorruptJson {
            path: normalized.clone(),
            source,
        })?;

        // Verify per-file SHA-256 against manifest BEFORE staging.
        let expected_entry = normalized_expected.get(&normalized).ok_or_else(|| {
            UpdaterError::InvalidManifest(format!(
                "Unexpected file in bundle not listed in manifest: {normalized}"
            ))
        })?;
        let actual_digest_bytes = hasher.finalize();
        let expected_bytes = parse_sha256_hex(&expected_entry.sha256)
            .ok_or_else(|| UpdaterError::InvalidChecksum(expected_entry.sha256.clone()))?;
        if !constant_time_eq(actual_digest_bytes.as_slice(), &expected_bytes) {
            let actual_hex = hex::encode(actual_digest_bytes);
            return Err(UpdaterError::ChecksumMismatch {
                target: normalized,
                expected: expected_entry.sha256[..12].to_string(),
                actual: actual_hex[..12].to_string(),
            });
        }
        let actual_hex = hex::encode(actual_digest_bytes);

        let mut target_path = stage_dir.to_path_buf();
        for seg in normalized.split('/') {
            target_path.push(seg);
        }
        if let Some(parent) = target_path.parent() {
            fs::create_dir_all(parent)?;
            let parent_canon = fs::canonicalize(parent)?;
            if !parent_canon.starts_with(&stage_canon) {
                return Err(UpdaterError::UnsafeArchiveEntry(format!(
                    "Path traversal detected for parent of {raw_name:?}"
                )));
            }
        }

        let mut out_file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&target_path)?;
        out_file.write_all(&content)?;
        out_file.sync_all()?;

        let target_canon = fs::canonicalize(&target_path)?;
        if !target_canon.starts_with(&stage_canon) {
            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                "Path traversal detected after write for {raw_name:?}"
            )));
        }

        extracted.insert(
            normalized,
            HotDataFileEntry {
                sha256: actual_hex,
                size: file_bytes,
            },
        );
    }

    if extracted.is_empty() {
        return Err(UpdaterError::InvalidManifest(
            "Data bundle contains no JSON files.".to_string(),
        ));
    }

    if expected_file_count > 0 && extracted.len() != expected_file_count {
        return Err(UpdaterError::InvalidManifest(format!(
            "File count mismatch: expected {expected_file_count}, got {}",
            extracted.len()
        )));
    }

    for required_key in normalized_expected.keys() {
        if !extracted.contains_key(required_key) {
            return Err(UpdaterError::InvalidManifest(format!(
                "Bundle missing manifest file: {required_key}"
            )));
        }
    }

    Ok(extracted)
}

/// Async hot-data updater fetching `data-manifest.json` + `poe2-data-bundle.zip` via `reqwest`.
#[derive(Clone)]
pub struct HotDataUpdater {
    client: reqwest::Client,
    api_url: String,
    hot_data_dir: PathBuf,
    cache_dir: PathBuf,
    limits: ExtractionLimits,
    swap_lock: Arc<Mutex<()>>,
}

impl std::fmt::Debug for HotDataUpdater {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("HotDataUpdater")
            .field("api_url", &self.api_url)
            .field("hot_data_dir", &self.hot_data_dir)
            .field("cache_dir", &self.cache_dir)
            .field("limits", &self.limits)
            .finish_non_exhaustive()
    }
}

impl HotDataUpdater {
    /// Creates a new `HotDataUpdater` with a hardened default `reqwest::Client`.
    pub fn new(
        hot_data_dir: Option<PathBuf>,
        cache_dir: Option<PathBuf>,
        api_url: Option<String>,
    ) -> Result<Self, UpdaterError> {
        let mut headers = reqwest::header::HeaderMap::new();
        headers.insert(
            reqwest::header::ACCEPT,
            reqwest::header::HeaderValue::from_static("application/vnd.github+json"),
        );
        let client = reqwest::Client::builder()
            .connect_timeout(Duration::from_secs(8))
            .timeout(Duration::from_secs(120))
            .redirect(reqwest::redirect::Policy::limited(10))
            .default_headers(headers)
            .user_agent(format!("PoE2-Exalt-Overlay/{APP_VERSION}"))
            .build()?;

        Ok(Self::with_client(client, hot_data_dir, cache_dir, api_url))
    }

    /// Creates a new `HotDataUpdater` using an existing `reqwest::Client`.
    pub fn with_client(
        client: reqwest::Client,
        hot_data_dir: Option<PathBuf>,
        cache_dir: Option<PathBuf>,
        api_url: Option<String>,
    ) -> Self {
        let resolved_hot = hot_data_dir.unwrap_or_else(default_hot_data_dir);
        let resolved_cache = cache_dir.unwrap_or_else(|| {
            resolved_hot
                .parent()
                .map(Path::to_path_buf)
                .unwrap_or_else(get_cache_dir)
        });
        Self {
            client,
            api_url: api_url.unwrap_or_else(|| LATEST_RELEASE_API.to_string()),
            hot_data_dir: resolved_hot,
            cache_dir: resolved_cache,
            limits: ExtractionLimits::default(),
            swap_lock: Arc::new(Mutex::new(())),
        }
    }

    /// Overrides extraction limits (useful for testing tight zip-bomb caps).
    pub fn with_limits(mut self, limits: ExtractionLimits) -> Self {
        self.limits = limits;
        self
    }

    pub fn hot_data_dir(&self) -> &Path {
        &self.hot_data_dir
    }

    pub fn cache_dir(&self) -> &Path {
        &self.cache_dir
    }

    pub fn local_manifest(&self) -> Option<HotDataManifest> {
        read_valid_local_manifest(&self.hot_data_dir)
    }

    pub fn local_data_version(&self) -> String {
        self.local_manifest()
            .map(|m| m.data_version.trim().to_string())
            .unwrap_or_default()
    }

    pub fn resolve_data_file(&self, rel_path: &str) -> Option<PathBuf> {
        resolve_hot_data_file(rel_path, &self.hot_data_dir)
    }

    async fn fetch_bounded_bytes(
        &self,
        url: &str,
        max_bytes: u64,
    ) -> Result<Vec<u8>, UpdaterError> {
        if !is_safe_http_url(url) {
            return Err(UpdaterError::InvalidUrl(url.to_string()));
        }
        let mut resp = self
            .client
            .get(url)
            .timeout(Duration::from_secs(15))
            .send()
            .await?
            .error_for_status()?;
        if let Some(cl) = resp.content_length() {
            if cl > max_bytes {
                return Err(UpdaterError::SizeLimitExceeded {
                    limit: max_bytes,
                    detail: format!("Content-Length {cl} exceeds limit for {url}"),
                });
            }
        }
        let mut buf = Vec::new();
        while let Some(chunk) = resp.chunk().await? {
            if (buf.len() as u64).saturating_add(chunk.len() as u64) > max_bytes {
                return Err(UpdaterError::SizeLimitExceeded {
                    limit: max_bytes,
                    detail: format!("Response body exceeded limit for {url}"),
                });
            }
            buf.extend_from_slice(&chunk);
        }
        Ok(buf)
    }

    /// Checks GitHub Releases for a compatible hot-data update and returns rich status.
    pub async fn check_status(
        &self,
        current_app_version: &str,
        force: bool,
    ) -> Result<HotDataStatus, UpdaterError> {
        let release_bytes = self
            .fetch_bounded_bytes(&self.api_url, MAX_MANIFEST_BYTES)
            .await?;
        let payload: Value = serde_json::from_slice(&release_bytes)?;

        let Some((release_tag, manifest_asset, bundle_asset)) = select_release_payload(&payload)
        else {
            return Ok(HotDataStatus::NoBundleFound);
        };

        let manifest_url = manifest_asset
            .get("browser_download_url")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_string();
        let bundle_url = bundle_asset
            .get("browser_download_url")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_string();

        if !is_safe_http_url(&manifest_url) || !is_safe_http_url(&bundle_url) {
            return Err(UpdaterError::InvalidUrl(
                "Manifest or bundle download URL is not safe HTTP(S)".to_string(),
            ));
        }

        let manifest_bytes = self
            .fetch_bounded_bytes(&manifest_url, MAX_MANIFEST_BYTES)
            .await?;
        let manifest: HotDataManifest = serde_json::from_slice(&manifest_bytes)?;

        let data_version = manifest.data_version.trim().to_string();
        if data_version.is_empty() {
            return Err(UpdaterError::InvalidManifest(
                "Missing 'data_version' field.".to_string(),
            ));
        }

        let min_app_version = manifest.min_app_version.trim().to_string();
        if !min_app_version.is_empty() && is_newer_version(&min_app_version, current_app_version) {
            return Ok(HotDataStatus::IncompatibleAppVersion {
                current_app_version: current_app_version.to_string(),
                min_app_version,
                data_version,
            });
        }

        let bundle_sha256 = manifest.bundle_sha256.trim().to_ascii_lowercase();
        if !is_valid_sha256(&bundle_sha256) {
            return Err(UpdaterError::InvalidChecksum(format!(
                "Invalid bundle_sha256: {bundle_sha256:?}"
            )));
        }

        let bundle_name = if manifest.bundle_name.trim().is_empty() {
            DATA_BUNDLE_ASSET.to_string()
        } else {
            manifest.bundle_name.trim().to_string()
        };
        if !bundle_name.eq_ignore_ascii_case(DATA_BUNDLE_ASSET) {
            return Err(UpdaterError::InvalidManifest(format!(
                "Unexpected bundle_name {bundle_name:?}; expected {DATA_BUNDLE_ASSET:?}"
            )));
        }

        let bundle_size = if manifest.bundle_size > 0 {
            manifest.bundle_size
        } else {
            parse_non_negative_u64(bundle_asset.get("size")).unwrap_or(0)
        };
        if bundle_size > self.limits.max_zip_bytes {
            return Err(UpdaterError::SizeLimitExceeded {
                limit: self.limits.max_zip_bytes,
                detail: format!("Manifest bundle_size {bundle_size} exceeds limit"),
            });
        }

        if manifest.file_count > self.limits.max_entries {
            return Err(UpdaterError::EntryLimitExceeded {
                limit: self.limits.max_entries,
                detail: format!("Manifest file_count {} exceeds limit", manifest.file_count),
            });
        }

        let files = normalize_manifest_files(&manifest.files, self.limits.max_entries)?;
        if files.is_empty() {
            return Err(UpdaterError::InvalidManifest(
                "Manifest 'files' map must not be empty.".to_string(),
            ));
        }

        let local_version = self.local_data_version();
        if !force && !local_version.is_empty() && !is_newer_version(&data_version, &local_version) {
            return Ok(HotDataStatus::UpToDate { local_version });
        }

        let info = DataUpdateInfo {
            data_version,
            bundle_url,
            bundle_size,
            bundle_sha256,
            manifest_url,
            file_count: manifest.file_count,
            release_tag,
            min_app_version,
            files,
        };
        Ok(HotDataStatus::UpdateAvailable {
            local_version,
            info,
        })
    }

    /// Convenience wrapper returning `Some(DataUpdateInfo)` when a newer bundle is available.
    pub async fn check_for_data_update(
        &self,
        current_app_version: &str,
        force: bool,
    ) -> Result<Option<DataUpdateInfo>, UpdaterError> {
        match self.check_status(current_app_version, force).await? {
            HotDataStatus::UpdateAvailable { info, .. } => Ok(Some(info)),
            _ => Ok(None),
        }
    }

    async fn stream_bundle_to_temp(
        &self,
        info: &DataUpdateInfo,
        progress_cb: Option<&ProgressCallback>,
        cancel_flag: Option<&Arc<AtomicBool>>,
    ) -> Result<(NamedTempFile, u64, String), UpdaterError> {
        fs::create_dir_all(&self.cache_dir)?;
        let mut tmp = TempBuilder::new()
            .prefix(".hot_data_")
            .suffix(".zip.part")
            .tempfile_in(&self.cache_dir)?;

        let mut resp = self
            .client
            .get(&info.bundle_url)
            .timeout(Duration::from_secs(120))
            .send()
            .await?
            .error_for_status()?;

        let mut total = info.bundle_size;
        if let Some(cl) = resp.content_length() {
            if cl > self.limits.max_zip_bytes {
                return Err(UpdaterError::SizeLimitExceeded {
                    limit: self.limits.max_zip_bytes,
                    detail: format!("Content-Length {cl} exceeds max bundle size"),
                });
            }
            total = cl;
        }

        let mut downloaded: u64 = 0;
        let mut hasher = Sha256::new();
        while let Some(chunk) = resp.chunk().await? {
            if cancel_flag.is_some_and(|f| f.load(Ordering::Acquire)) {
                return Err(UpdaterError::Cancelled);
            }
            if chunk.is_empty() {
                continue;
            }
            downloaded = downloaded.saturating_add(chunk.len() as u64);
            if downloaded > self.limits.max_zip_bytes {
                return Err(UpdaterError::SizeLimitExceeded {
                    limit: self.limits.max_zip_bytes,
                    detail: format!("Downloaded bytes {downloaded} exceeded max bundle size"),
                });
            }
            hasher.update(&chunk);
            tmp.write_all(&chunk)?;
            if let Some(cb) = progress_cb {
                cb(downloaded, total);
            }
        }
        tmp.as_file().sync_all()?;
        Ok((tmp, downloaded, hex::encode(hasher.finalize())))
    }

    /// Downloads, verifies (whole-bundle SHA-256 + per-file SHA-256 + all zip limits),
    /// stages, and atomically swaps a hot-data bundle into `hot_data_dir`.
    pub async fn download_and_install(
        &self,
        info: &DataUpdateInfo,
        progress_cb: Option<ProgressCallback>,
        cancel_flag: Option<Arc<AtomicBool>>,
    ) -> Result<HotDataManifest, UpdaterError> {
        if info.data_version.trim().is_empty() {
            return Err(UpdaterError::InvalidManifest(
                "Missing data_version.".to_string(),
            ));
        }
        if !is_safe_http_url(&info.bundle_url) {
            return Err(UpdaterError::InvalidUrl(info.bundle_url.clone()));
        }
        let expected_bundle_bytes = parse_sha256_hex(&info.bundle_sha256)
            .ok_or_else(|| UpdaterError::InvalidChecksum(info.bundle_sha256.clone()))?;
        if info.bundle_size > self.limits.max_zip_bytes {
            return Err(UpdaterError::SizeLimitExceeded {
                limit: self.limits.max_zip_bytes,
                detail: format!("Declared bundle_size {} exceeds limit", info.bundle_size),
            });
        }

        let (tmp_zip, actual_size, actual_sha_hex) = self
            .stream_bundle_to_temp(info, progress_cb.as_ref(), cancel_flag.as_ref())
            .await?;

        let actual_bundle_bytes = parse_sha256_hex(&actual_sha_hex)
            .ok_or_else(|| UpdaterError::InvalidChecksum(actual_sha_hex.clone()))?;
        if !constant_time_eq(&actual_bundle_bytes, &expected_bundle_bytes) {
            let exp_norm = hex::encode(expected_bundle_bytes);
            return Err(UpdaterError::ChecksumMismatch {
                target: DATA_BUNDLE_ASSET.to_string(),
                expected: exp_norm[..12].to_string(),
                actual: actual_sha_hex[..12].to_string(),
            });
        }

        // Defense-in-depth re-check of written file hash (guards against temp tampering/disk corruption).
        let zip_path = tmp_zip.path().to_path_buf();
        let stage_parent = self.cache_dir.clone();
        let hot_data_dir = self.hot_data_dir.clone();
        let expected_files = info.files.clone();
        let expected_file_count = info.file_count;
        let expected_sha = info.bundle_sha256.trim().to_ascii_lowercase();
        let data_version = info.data_version.trim().to_string();
        let min_app_version = info.min_app_version.trim().to_string();
        let release_tag = info.release_tag.trim().to_string();
        let limits = self.limits;
        let swap_lock = Arc::clone(&self.swap_lock);

        let manifest =
            tokio::task::spawn_blocking(move || -> Result<HotDataManifest, UpdaterError> {
                let _ = verify_file_sha256(&zip_path, &expected_sha, DATA_BUNDLE_ASSET)?;

                fs::create_dir_all(&stage_parent)?;
                let stage_tmp = TempBuilder::new()
                    .prefix(".hot_data_stage_")
                    .tempdir_in(&stage_parent)?;

                let extracted_files = extract_and_verify_bundle_with_limits(
                    &zip_path,
                    stage_tmp.path(),
                    expected_file_count,
                    &expected_files,
                    limits,
                )?;

                let installed_manifest = HotDataManifest {
                    schema_version: 1,
                    data_version,
                    min_app_version,
                    bundle_name: DATA_BUNDLE_ASSET.to_string(),
                    bundle_size: actual_size,
                    bundle_sha256: actual_sha_hex,
                    file_count: extracted_files.len(),
                    release_tag,
                    created_at: String::new(),
                    files: extracted_files,
                };

                let manifest_json = serde_json::to_string_pretty(&installed_manifest)?;
                let manifest_path = stage_tmp.path().join(MANIFEST_FILENAME);
                let mut mf = OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .open(&manifest_path)?;
                mf.write_all(manifest_json.as_bytes())?;
                mf.sync_all()?;
                drop(mf);

                // Acquire std Mutex strictly inside spawn_blocking (never across `.await`).
                let _guard = swap_lock
                    .lock()
                    .unwrap_or_else(|poisoned| poisoned.into_inner());
                let stage_path = stage_tmp.keep();
                let swap_res = atomic_swap_directory(&stage_path, &hot_data_dir, &stage_parent);
                if swap_res.is_err() && stage_path.exists() {
                    remove_path_force(&stage_path);
                }
                swap_res?;
                Ok(installed_manifest)
            })
            .await??;

        drop(tmp_zip);
        tracing::info!(
            data_version = %manifest.data_version,
            files = manifest.file_count,
            "Installed hot-data bundle atomically"
        );
        Ok(manifest)
    }

    /// Removes the installed hot-data override directory so bundled data is used again.
    pub fn rollback_or_clear(&self) -> Result<(), UpdaterError> {
        let _guard = self
            .swap_lock
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        let target = &self.hot_data_dir;
        let Ok(meta) = fs::symlink_metadata(target) else {
            return Ok(());
        };
        if meta.file_type().is_symlink() || meta.is_file() {
            clear_readonly(target);
            fs::remove_file(target)?;
            return Ok(());
        }
        let manifest_path = target.join(MANIFEST_FILENAME);
        if fs::symlink_metadata(&manifest_path).is_ok() {
            clear_readonly(&manifest_path);
            let _ = retry_fs_with_policy(
                || fs::remove_file(&manifest_path),
                5,
                Duration::from_millis(80),
            );
        }
        remove_path_force(target);
        if fs::symlink_metadata(target).is_ok() {
            return Err(UpdaterError::SwapFailed(format!(
                "Failed to clear hot-data directory: {}",
                target.display()
            )));
        }
        Ok(())
    }
}

//! Application updater (port of `poe2_exalt_overlay/updater.py`).
//!
//! Checks GitHub Releases API, compares semver/date versions, downloads and parses
//! `SHA256SUMS.txt`, verifies SHA-256 digests, returns verified installer metadata
//! for `InstallMode::Installed`, and performs pure-Rust portable self-update via
//! atomic `.exe` -> `.exe.old` rename (ZERO PowerShell, ZERO cmd, ZERO batch scripts).

use crate::{
    clear_readonly, constant_time_eq, is_safe_http_url, is_valid_sha256, parse_sha256_hex,
    retry_fs, validate_common_zip_path, validate_unix_mode, verify_file_sha256, ProgressCallback,
    UpdaterError,
};
use poe2_core::config::get_cache_dir;
use poe2_core::APP_VERSION;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::cmp::Ordering;
use std::collections::HashMap;
use std::ffi::OsString;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::sync::atomic::{AtomicBool, Ordering as AtomicOrdering};
use std::sync::{Arc, LazyLock};
use std::time::Duration;
use tempfile::{Builder as TempBuilder, NamedTempFile};
use zip::ZipArchive;

pub const GITHUB_REPO: &str = "akinba/poe2-exalt-overlay";
pub const LATEST_RELEASE_API: &str =
    "https://api.github.com/repos/akinba/poe2-exalt-overlay/releases/latest";
pub const RELEASES_PAGE_URL: &str = "https://github.com/akinba/poe2-exalt-overlay/releases";

/// Maximum allowed size of an application update download: 512 MiB.
pub const MAX_APP_DOWNLOAD_BYTES: u64 = 512 * 1024 * 1024;
/// Maximum allowed size of `SHA256SUMS.txt`: 1 MiB.
pub const MAX_SHA256SUMS_BYTES: u64 = 1024 * 1024;
/// Maximum allowed size of release metadata JSON: 5 MiB.
pub const MAX_RELEASE_JSON_BYTES: u64 = 5 * 1024 * 1024;
/// Maximum allowed size of a portable update ZIP archive: 512 MiB.
pub const MAX_PORTABLE_ZIP_BYTES: u64 = 512 * 1024 * 1024;
/// Maximum allowed total uncompressed bytes when extracting a portable ZIP: 1 GiB.
pub const MAX_PORTABLE_UNCOMPRESSED_BYTES: u64 = 1024 * 1024 * 1024;
/// Maximum allowed entry count in a portable ZIP archive.
pub const MAX_PORTABLE_ENTRIES: usize = 10_000;

static DIGITS_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\d+").expect("valid digits regex"));
static SHA256SUM_LINE_RE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^([a-fA-F0-9]{64})\s+\*?(.+)$").expect("valid sha256sum regex"));

/// Installation mode determining update strategy.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum InstallMode {
    /// Installed via Inno Setup (`unins000.exe` present beside executable).
    Installed,
    /// Standalone or portable directory distribution (supports atomic exe swap).
    Portable,
}

/// Kind of downloadable release asset.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum AssetKind {
    Setup,
    PortableZip,
    LegacyExe,
    None,
}

/// Outcome status of an update check.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CheckStatus {
    UpToDate,
    UpdateAvailable,
    Skipped,
    Error,
}

/// Metadata describing a release and its best matching asset for the current install mode.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct UpdateInfo {
    pub current_version: String,
    pub latest_version: String,
    pub tag_name: String,
    pub title: String,
    #[serde(alias = "notes_markdown")]
    pub release_notes: String,
    pub published_at: String,
    pub release_url: String,
    pub asset_name: String,
    #[serde(alias = "asset_url")]
    pub download_url: String,
    pub asset_size: u64,
    pub asset_kind: AssetKind,
    #[serde(alias = "expected_sha256")]
    pub sha256: String,
    pub is_update_available: bool,
    pub install_mode: InstallMode,
}

/// Verified installer metadata returned in [`InstallMode::Installed`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct InstalledUpdateMetadata {
    pub version: String,
    pub tag_name: String,
    pub asset_name: String,
    pub download_url: String,
    pub asset_size: u64,
    pub sha256: String,
    pub release_notes: String,
    pub release_url: String,
    pub published_at: String,
    pub installer_args: Vec<String>,
}

/// Result returned by [`AppUpdater::check_for_updates`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct UpdateCheckResult {
    pub info: Option<UpdateInfo>,
    pub status: CheckStatus,
    pub error: String,
}

/// Result of an atomic portable executable swap.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PortableSwapResult {
    pub exe_path: PathBuf,
    pub backup_path: PathBuf,
    pub updated_from: String,
}

/// Pre-release token for semver ordering (numeric tokens sort before alpha tokens).
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PreToken {
    Numeric(u64),
    Alpha(String),
}

/// Parsed version key supporting semver, pre-release, build metadata, and 4-part date versions.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VersionKey {
    pub base: Vec<u64>,
    pub is_final: bool,
    pub pre: Vec<PreToken>,
}

impl Ord for VersionKey {
    fn cmp(&self, other: &Self) -> Ordering {
        let max_len = self.base.len().max(other.base.len());
        for i in 0..max_len {
            let l = self.base.get(i).copied().unwrap_or(0);
            let r = other.base.get(i).copied().unwrap_or(0);
            match l.cmp(&r) {
                Ordering::Equal => continue,
                non_eq => return non_eq,
            }
        }
        match self.is_final.cmp(&other.is_final) {
            Ordering::Equal => {}
            non_eq => return non_eq,
        }
        for (lp, rp) in self.pre.iter().zip(other.pre.iter()) {
            let ord = match (lp, rp) {
                (PreToken::Numeric(a), PreToken::Numeric(b)) => a.cmp(b),
                (PreToken::Alpha(a), PreToken::Alpha(b)) => a.cmp(b),
                (PreToken::Numeric(_), PreToken::Alpha(_)) => Ordering::Less,
                (PreToken::Alpha(_), PreToken::Numeric(_)) => Ordering::Greater,
            };
            if ord != Ordering::Equal {
                return ord;
            }
        }
        self.pre.len().cmp(&other.pre.len())
    }
}

impl PartialOrd for VersionKey {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// Parses a version string matching v1.47.0 `updater._parse_version_key`.
pub fn parse_version_key(version_str: &str) -> VersionKey {
    let trimmed = version_str.trim().trim_start_matches(['v', 'V']);
    let without_build = trimmed.split('+').next().unwrap_or("");
    let (base_part, pre_part) = match without_build.split_once('-') {
        Some((b, p)) => (b, p),
        None => (without_build, ""),
    };

    let mut nums: Vec<u64> = DIGITS_RE
        .find_iter(base_part)
        .filter_map(|m| m.as_str().parse::<u64>().ok())
        .collect();
    while nums.len() < 3 {
        nums.push(0);
    }
    nums.truncate(4);

    if pre_part.is_empty() {
        return VersionKey {
            base: nums,
            is_final: true,
            pre: Vec::new(),
        };
    }

    let mut pre = Vec::new();
    for raw_tok in pre_part.split('.') {
        let tok = raw_tok.trim();
        if tok.is_empty() {
            continue;
        }
        if tok.bytes().all(|b| b.is_ascii_digit()) {
            if let Ok(n) = tok.parse::<u64>() {
                pre.push(PreToken::Numeric(n));
                continue;
            }
        }
        pre.push(PreToken::Alpha(tok.to_ascii_lowercase()));
    }

    VersionKey {
        base: nums,
        is_final: false,
        pre,
    }
}

/// Parses just the numeric version tuple (padded to at least 3 segments, max 4).
pub fn parse_version(version_str: &str) -> Vec<u64> {
    parse_version_key(version_str).base
}

/// Returns `true` if `latest` is strictly newer than `current`.
pub fn is_newer_version(latest: &str, current: &str) -> bool {
    parse_version_key(latest) > parse_version_key(current)
}

/// Extracts a safe basename from either POSIX or Windows paths (no traversal allowed).
fn safe_basename(raw_path: &str) -> Option<String> {
    let trimmed = raw_path.trim();
    if trimmed.is_empty() || trimmed.contains('\0') {
        return None;
    }
    let name = trimmed.rsplit(['/', '\\']).next()?.trim();
    if name.is_empty() || name == "." || name == ".." || name.contains(':') {
        return None;
    }
    if name.chars().any(|c| c.is_control()) {
        return None;
    }
    Some(name.to_string())
}

/// Parses `SHA256SUMS.txt` into a map keyed by both exact basename and lowercased basename.
pub fn parse_sha256sums(text: &str) -> HashMap<String, String> {
    let mut map = HashMap::new();
    for line in text.lines() {
        let s = line.trim();
        if s.is_empty() || s.starts_with('#') {
            continue;
        }
        if let Some(caps) = SHA256SUM_LINE_RE.captures(s) {
            let digest = caps[1].to_ascii_lowercase();
            if let Some(filename) = safe_basename(&caps[2]) {
                let lower = filename.to_ascii_lowercase();
                map.insert(filename, digest.clone());
                map.insert(lower, digest);
            }
        }
    }
    map
}

/// Detects whether an executable was installed via NSIS (`uninstall.exe`) or legacy Inno Setup (`unins000.exe`).
pub fn detect_install_mode(exe_path: &Path) -> InstallMode {
    let has_uninstaller = exe_path.parent().is_some_and(|dir| {
        dir.join("uninstall.exe").is_file() || dir.join("unins000.exe").is_file()
    });
    if has_uninstaller {
        InstallMode::Installed
    } else {
        InstallMode::Portable
    }
}

/// Returns the default updates download directory.
pub fn default_updates_dir() -> PathBuf {
    #[cfg(windows)]
    {
        let base = std::env::var_os("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                std::env::var_os("USERPROFILE")
                    .map(PathBuf::from)
                    .unwrap_or_default()
                    .join("AppData")
                    .join("Local")
            });
        base.join("PoE2ExaltOverlay").join("updates")
    }
    #[cfg(not(windows))]
    {
        get_cache_dir().join("updates")
    }
}

/// Selects the best release asset for the requested [`InstallMode`].
///
/// - `Installed`: `PoE2-Exalt-Overlay-Setup.exe` > `*setup.exe` > portable `.zip` > legacy `.exe`
/// - `Portable`: portable `.zip` > non-setup `.exe` > setup `.exe`
pub fn select_best_asset(assets: &[Value], mode: InstallMode) -> (Option<&Value>, AssetKind) {
    if assets.is_empty() {
        return (None, AssetKind::None);
    }

    let asset_name_lower = |a: &Value| -> String {
        a.get("name")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_ascii_lowercase()
    };

    let find_exact_setup = || {
        assets
            .iter()
            .find(|a| asset_name_lower(a) == "poe2-exalt-overlay-setup.exe")
            .or_else(|| {
                assets.iter().find(|a| {
                    let nl = asset_name_lower(a);
                    nl.ends_with("-setup.exe") || nl.ends_with("setup.exe")
                })
            })
    };
    let find_portable_zip = || {
        assets.iter().find(|a| {
            let nl = asset_name_lower(a);
            nl.ends_with(".zip") && nl.contains("portable")
        })
    };
    let find_non_setup_exe = || {
        assets.iter().find(|a| {
            let nl = asset_name_lower(a);
            nl.ends_with(".exe") && !nl.ends_with("setup.exe")
        })
    };
    let find_any_exe = || {
        assets
            .iter()
            .find(|a| asset_name_lower(a).ends_with(".exe"))
    };

    match mode {
        InstallMode::Installed => {
            if let Some(a) = find_exact_setup() {
                return (Some(a), AssetKind::Setup);
            }
            if let Some(a) = find_portable_zip() {
                return (Some(a), AssetKind::PortableZip);
            }
            if let Some(a) = find_any_exe() {
                return (Some(a), AssetKind::LegacyExe);
            }
        }
        InstallMode::Portable => {
            if let Some(a) = find_portable_zip() {
                return (Some(a), AssetKind::PortableZip);
            }
            if let Some(a) = find_non_setup_exe() {
                return (Some(a), AssetKind::LegacyExe);
            }
            if let Some(a) = find_exact_setup() {
                return (Some(a), AssetKind::Setup);
            }
        }
    }

    (None, AssetKind::None)
}

/// Builds NSIS silent relaunch arguments matching Tauri 2 `installer.nsi` (`/UPDATE`) and `src-tauri/nsis/hooks.nsh`.
pub fn build_installer_args(current_version: &str) -> Vec<String> {
    vec![
        "/S".to_string(),
        "/UPDATE".to_string(),
        "/RELAUNCH=1".to_string(),
        format!("/PREVVER={current_version}"),
    ]
}

/// Returns `<exe_path>.old` (preserving the full existing filename, e.g. `app.exe` -> `app.exe.old`).
fn backup_exe_path(exe_path: &Path) -> PathBuf {
    let mut os: OsString = exe_path.as_os_str().to_os_string();
    os.push(".old");
    PathBuf::from(os)
}

/// Safely extracts a portable update ZIP archive into `dest_dir`.
///
/// Rejects ZIP-slip, backslashes, Windows drive letters, colons, null bytes, symlinks,
/// special files, encrypted entries, and enforces streaming byte and entry caps.
pub fn extract_portable_zip_safe(
    zip_path: &Path,
    dest_dir: &Path,
    max_zip_bytes: u64,
    max_uncompressed_bytes: u64,
    max_entries: usize,
) -> Result<Vec<PathBuf>, UpdaterError> {
    let file = File::open(zip_path)?;
    let zip_len = file.metadata()?.len();
    if zip_len > max_zip_bytes {
        return Err(UpdaterError::SizeLimitExceeded {
            limit: max_zip_bytes,
            detail: format!("Portable ZIP size {zip_len} exceeds limit"),
        });
    }

    fs::create_dir_all(dest_dir)?;
    let dest_canon = fs::canonicalize(dest_dir)?;

    let mut archive = ZipArchive::new(file)?;
    if archive.len() > max_entries {
        return Err(UpdaterError::EntryLimitExceeded {
            limit: max_entries,
            detail: format!("Portable ZIP contains {} entries", archive.len()),
        });
    }

    let mut total_extracted: u64 = 0;
    let mut extracted_paths = Vec::new();
    let mut seen_rel = std::collections::HashSet::new();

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
        if !is_dir && raw_name.ends_with('/') {
            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                "File entry ends with '/': {raw_name:?}"
            )));
        }
        let trimmed = if is_dir {
            raw_name.trim_end_matches('/')
        } else {
            &raw_name
        };
        if trimmed.is_empty() {
            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                "Invalid root entry in portable archive: {raw_name:?}"
            )));
        }
        let parts: Vec<&str> = trimmed.split('/').collect();
        for part in &parts {
            if part.is_empty() || *part == "." || *part == ".." {
                return Err(UpdaterError::UnsafeArchiveEntry(format!(
                    "Unsafe path segment in portable archive: {raw_name:?}"
                )));
            }
        }

        let mut target = dest_dir.to_path_buf();
        for part in &parts {
            target.push(part);
        }

        if is_dir {
            fs::create_dir_all(&target)?;
            let dir_canon = fs::canonicalize(&target)?;
            if !dir_canon.starts_with(&dest_canon) {
                return Err(UpdaterError::UnsafeArchiveEntry(format!(
                    "Directory escapes extraction root: {raw_name:?}"
                )));
            }
            continue;
        }

        let norm = parts.join("/");
        if !seen_rel.insert(norm.clone()) {
            return Err(UpdaterError::DuplicateEntry(norm));
        }

        if entry.size() > max_uncompressed_bytes {
            return Err(UpdaterError::SizeLimitExceeded {
                limit: max_uncompressed_bytes,
                detail: format!("Header size {} exceeds limit for {raw_name}", entry.size()),
            });
        }

        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent)?;
            let parent_canon = fs::canonicalize(parent)?;
            if !parent_canon.starts_with(&dest_canon) {
                return Err(UpdaterError::UnsafeArchiveEntry(format!(
                    "File parent escapes extraction root: {raw_name:?}"
                )));
            }
        }

        let remaining = max_uncompressed_bytes.saturating_sub(total_extracted);
        let mut reader = (&mut entry).take(remaining.saturating_add(1));
        let mut out_file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&target)?;
        let mut buf = [0u8; 64 * 1024];

        loop {
            let n = reader.read(&mut buf)?;
            if n == 0 {
                break;
            }
            total_extracted = total_extracted.saturating_add(n as u64);
            if total_extracted > max_uncompressed_bytes {
                drop(out_file);
                let _ = fs::remove_file(&target);
                return Err(UpdaterError::SizeLimitExceeded {
                    limit: max_uncompressed_bytes,
                    detail: format!(
                        "Streamed uncompressed bytes exceeded limit extracting {raw_name}"
                    ),
                });
            }
            out_file.write_all(&buf[..n])?;
        }
        out_file.sync_all()?;

        #[cfg(unix)]
        if let Some(mode) = entry.unix_mode() {
            use std::os::unix::fs::PermissionsExt;
            let safe_mode = mode & 0o755;
            if safe_mode != 0 {
                let _ = fs::set_permissions(&target, fs::Permissions::from_mode(safe_mode));
            }
        }

        let target_canon = fs::canonicalize(&target)?;
        if !target_canon.starts_with(&dest_canon) {
            let _ = fs::remove_file(&target);
            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                "Extracted file escapes root: {raw_name:?}"
            )));
        }
        extracted_paths.push(target);
    }

    Ok(extracted_paths)
}

/// Atomically swaps `current_exe` -> `<current_exe>.old` and moves `new_exe` into `current_exe`.
///
/// Stages a sibling copy in `current_exe.parent()` first if needed so both renames remain
/// on the same filesystem. Rolls back `<current_exe>.old` -> `current_exe` if the second
/// rename fails.
pub fn atomic_swap_executable(current_exe: &Path, new_exe: &Path) -> Result<PathBuf, UpdaterError> {
    let cur_meta = fs::symlink_metadata(current_exe)
        .map_err(|_| UpdaterError::NotFound(current_exe.display().to_string()))?;
    if cur_meta.file_type().is_symlink() || !cur_meta.is_file() {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Current executable is not a regular file: {}",
            current_exe.display()
        )));
    }

    let new_meta = fs::symlink_metadata(new_exe)
        .map_err(|_| UpdaterError::NotFound(new_exe.display().to_string()))?;
    if new_meta.file_type().is_symlink() || !new_meta.is_file() {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Replacement executable is not a regular file: {}",
            new_exe.display()
        )));
    }

    let exe_dir = current_exe
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .ok_or_else(|| UpdaterError::SwapFailed("Current executable has no parent dir".into()))?;
    let backup_path = backup_exe_path(current_exe);

    // Stage `new_exe` as a sibling temp file in `exe_dir` to guarantee same-volume atomic rename.
    let mut staged = TempBuilder::new()
        .prefix(".exe_update_")
        .suffix(".tmp")
        .tempfile_in(exe_dir)?;
    {
        let mut src = File::open(new_exe)?;
        io::copy(&mut src, &mut staged)?;
        staged.as_file().sync_all()?;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let cur_mode = cur_meta.permissions().mode();
        let new_mode = new_meta.permissions().mode();
        let mode = if (new_mode & 0o111) != 0 {
            new_mode & 0o777
        } else {
            cur_mode & 0o777
        };
        let _ = fs::set_permissions(staged.path(), fs::Permissions::from_mode(mode));
    }

    if fs::symlink_metadata(&backup_path).is_ok() {
        clear_readonly(&backup_path);
        retry_fs(|| fs::remove_file(&backup_path)).map_err(|e| {
            UpdaterError::SwapFailed(format!(
                "Failed to remove stale backup {}: {e}",
                backup_path.display()
            ))
        })?;
    }

    let staged_path = staged.into_temp_path();

    // Step 1: atomic rename current `.exe` -> `.exe.old`.
    if let Err(err) = retry_fs(|| fs::rename(current_exe, &backup_path)) {
        let _ = fs::remove_file(&staged_path);
        return Err(UpdaterError::SwapFailed(format!(
            "Failed to rename {} to {}: {err}",
            current_exe.display(),
            backup_path.display()
        )));
    }

    // Step 2: atomic rename staged new `.exe` -> `current_exe`, rolling back on failure.
    if let Err(err) = retry_fs(|| fs::rename(&staged_path, current_exe)) {
        let _ = retry_fs(|| fs::rename(&backup_path, current_exe));
        let _ = fs::remove_file(&staged_path);
        return Err(UpdaterError::SwapFailed(format!(
            "Failed to move new executable into {} (rolled back): {err}",
            current_exe.display()
        )));
    }

    Ok(backup_path)
}

/// Removes a leftover `<current_exe>.old` backup created by a previous portable self-update.
pub fn cleanup_old_executable(current_exe: &Path) {
    let backup = backup_exe_path(current_exe);
    if fs::symlink_metadata(&backup).is_ok() {
        clear_readonly(&backup);
        let _ = fs::remove_file(&backup);
    }
}

/// Builds a direct `std::process::Command` to relaunch the newly swapped executable
/// with `--updated-from=<previous_version>` (zero PowerShell/cmd/batch scripts).
pub fn build_relaunch_command(
    exe_path: &Path,
    previous_version: &str,
) -> Result<Command, UpdaterError> {
    if !exe_path.is_file() {
        return Err(UpdaterError::NotFound(exe_path.display().to_string()));
    }
    let prev = previous_version.trim();
    if prev.is_empty() || prev.contains('\0') || prev.chars().any(|c| c.is_control()) {
        return Err(UpdaterError::InvalidArgument(format!(
            "Invalid previous version string: {previous_version:?}"
        )));
    }

    let mut cmd = Command::new(exe_path);
    cmd.arg(format!("--updated-from={prev}"));
    if let Some(parent) = exe_path.parent() {
        cmd.current_dir(parent);
    }

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const DETACHED_PROCESS: u32 = 0x0000_0008;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
        cmd.creation_flags(DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP);
    }

    Ok(cmd)
}

/// Spawns the newly swapped executable directly with `--updated-from=<previous_version>`.
pub fn spawn_relaunch(exe_path: &Path, previous_version: &str) -> Result<Child, UpdaterError> {
    let mut cmd = build_relaunch_command(exe_path, previous_version)?;
    Ok(cmd.spawn()?)
}

/// Builds a direct `std::process::Command` to launch a SHA-256 verified NSIS installer
/// silently with `/S /UPDATE /RELAUNCH=1 /PREVVER=<current_version>` (zero PowerShell/cmd/bat).
pub fn build_installer_command(
    installer_path: &Path,
    info: &UpdateInfo,
    current_version: &str,
) -> Result<Command, UpdaterError> {
    if !installer_path.is_file() {
        return Err(UpdaterError::NotFound(installer_path.display().to_string()));
    }
    let prev = current_version.trim();
    if prev.is_empty() || prev.contains('\0') || prev.chars().any(|c| c.is_control()) {
        return Err(UpdaterError::InvalidArgument(format!(
            "Invalid previous version string: {current_version:?}"
        )));
    }
    if info.sha256.trim().is_empty() {
        return Err(UpdaterError::MissingChecksum(info.asset_name.clone()));
    }
    // Re-verify SHA-256 on disk immediately before launching the installer executable.
    verify_file_sha256(installer_path, &info.sha256, &info.asset_name)?;

    let mut cmd = Command::new(installer_path);
    cmd.args(build_installer_args(prev));
    if let Some(parent) = installer_path.parent() {
        cmd.current_dir(parent);
    }

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const DETACHED_PROCESS: u32 = 0x0000_0008;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
        cmd.creation_flags(DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP);
    }

    Ok(cmd)
}

/// Spawns a verified NSIS installer detached from the current process.
pub fn spawn_installer(
    installer_path: &Path,
    info: &UpdateInfo,
    current_version: &str,
) -> Result<Child, UpdaterError> {
    let mut cmd = build_installer_command(installer_path, info, current_version)?;
    Ok(cmd.spawn()?)
}

fn find_portable_content_root(stage_dir: &Path) -> io::Result<PathBuf> {
    let mut files = 0usize;
    let mut dirs = Vec::new();
    for entry in fs::read_dir(stage_dir)? {
        let entry = entry?;
        let meta = fs::symlink_metadata(entry.path())?;
        if meta.is_dir() && !meta.file_type().is_symlink() {
            dirs.push(entry.path());
        } else {
            files += 1;
        }
    }
    if files == 0 && dirs.len() == 1 {
        Ok(dirs.into_iter().next().expect("checked len == 1"))
    } else {
        Ok(stage_dir.to_path_buf())
    }
}

fn locate_executable_in_dir(
    root: &Path,
    preferred_name: Option<&std::ffi::OsStr>,
) -> Option<PathBuf> {
    if let Some(name) = preferred_name {
        let exact = root.join(name);
        if fs::symlink_metadata(&exact)
            .ok()
            .is_some_and(|m| !m.file_type().is_symlink() && m.is_file())
        {
            return Some(exact);
        }
    }
    let mut exe_candidates = Vec::new();
    for entry in fs::read_dir(root).ok()? {
        let entry = entry.ok()?;
        let path = entry.path();
        let meta = fs::symlink_metadata(&path).ok()?;
        if meta.file_type().is_symlink() || !meta.is_file() {
            continue;
        }
        let is_exe = path
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| e.eq_ignore_ascii_case("exe"));
        if is_exe {
            exe_candidates.push(path);
        }
    }
    if exe_candidates.len() == 1 {
        exe_candidates.into_iter().next()
    } else {
        None
    }
}

/// Async GitHub Releases application updater supporting `Installed` and `Portable` modes.
#[derive(Clone)]
pub struct AppUpdater {
    client: reqwest::Client,
    api_url: String,
    updates_dir: PathBuf,
    install_mode: InstallMode,
}

impl std::fmt::Debug for AppUpdater {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("AppUpdater")
            .field("api_url", &self.api_url)
            .field("updates_dir", &self.updates_dir)
            .field("install_mode", &self.install_mode)
            .finish_non_exhaustive()
    }
}

impl AppUpdater {
    /// Creates a new `AppUpdater` with a hardened default `reqwest::Client`.
    pub fn new(
        updates_dir: Option<PathBuf>,
        api_url: Option<String>,
        install_mode: InstallMode,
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

        Ok(Self::with_client(
            client,
            updates_dir,
            api_url,
            install_mode,
        ))
    }

    /// Creates a new `AppUpdater` using an existing `reqwest::Client`.
    pub fn with_client(
        client: reqwest::Client,
        updates_dir: Option<PathBuf>,
        api_url: Option<String>,
        install_mode: InstallMode,
    ) -> Self {
        Self {
            client,
            api_url: api_url.unwrap_or_else(|| LATEST_RELEASE_API.to_string()),
            updates_dir: updates_dir.unwrap_or_else(default_updates_dir),
            install_mode,
        }
    }

    pub fn install_mode(&self) -> InstallMode {
        self.install_mode
    }

    pub fn updates_dir(&self) -> &Path {
        &self.updates_dir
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

    async fn fetch_sha256_map(&self, assets: &[Value]) -> HashMap<String, String> {
        let Some(sums_asset) = assets.iter().find(|a| {
            a.get("name")
                .and_then(Value::as_str)
                .is_some_and(|n| n.trim().eq_ignore_ascii_case("sha256sums.txt"))
        }) else {
            return HashMap::new();
        };
        let url = sums_asset
            .get("browser_download_url")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim();
        if !is_safe_http_url(url) {
            return HashMap::new();
        }
        match self.fetch_bounded_bytes(url, MAX_SHA256SUMS_BYTES).await {
            Ok(bytes) => match String::from_utf8(bytes) {
                Ok(text) => parse_sha256sums(&text),
                Err(_) => HashMap::new(),
            },
            Err(_) => HashMap::new(),
        }
    }

    /// Checks GitHub Releases API for a newer application version and resolves its SHA-256.
    pub async fn check_for_updates(
        &self,
        current_version: &str,
        ignore_skipped: bool,
        skipped_version: &str,
    ) -> UpdateCheckResult {
        let bytes = match self
            .fetch_bounded_bytes(&self.api_url, MAX_RELEASE_JSON_BYTES)
            .await
        {
            Ok(b) => b,
            Err(err) => {
                return UpdateCheckResult {
                    info: None,
                    status: CheckStatus::Error,
                    error: err.to_string(),
                };
            }
        };

        let data: Value = match serde_json::from_slice(&bytes) {
            Ok(v) => v,
            Err(err) => {
                return UpdateCheckResult {
                    info: None,
                    status: CheckStatus::Error,
                    error: err.to_string(),
                };
            }
        };

        let Some(obj) = data.as_object() else {
            return UpdateCheckResult {
                info: None,
                status: CheckStatus::Error,
                error: "Invalid release payload".to_string(),
            };
        };

        let tag = obj
            .get("tag_name")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_string();
        let fallback_name = obj.get("name").and_then(Value::as_str).unwrap_or("").trim();
        let latest_ver = {
            let stripped = tag.trim_start_matches(['v', 'V']);
            if stripped.is_empty() {
                fallback_name.to_string()
            } else {
                stripped.to_string()
            }
        };
        if latest_ver.is_empty() {
            return UpdateCheckResult {
                info: None,
                status: CheckStatus::Error,
                error: "Empty release tag".to_string(),
            };
        }

        let assets: Vec<Value> = obj
            .get("assets")
            .and_then(Value::as_array)
            .map(|arr| arr.iter().filter(|v| v.is_object()).cloned().collect())
            .unwrap_or_default();

        let (best_asset, asset_kind) = select_best_asset(&assets, self.install_mode);
        let asset_name = best_asset
            .and_then(|a| a.get("name"))
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_string();
        let download_url = best_asset
            .and_then(|a| a.get("browser_download_url"))
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_string();
        let asset_size = best_asset
            .and_then(|a| a.get("size"))
            .and_then(Value::as_u64)
            .unwrap_or(0);

        let newer = is_newer_version(&latest_ver, current_version);
        let mut sha256 = String::new();
        if newer {
            if let Some(asset) = best_asset {
                if let Some(raw_digest) = asset.get("digest").and_then(Value::as_str) {
                    let lower = raw_digest.trim().to_ascii_lowercase();
                    if let Some(hex_part) = lower.strip_prefix("sha256:") {
                        if is_valid_sha256(hex_part) {
                            sha256 = hex_part.trim().to_string();
                        }
                    }
                }
                if sha256.is_empty() {
                    let sums = self.fetch_sha256_map(&assets).await;
                    let lower_name = asset_name.to_ascii_lowercase();
                    if let Some(found) = sums.get(&asset_name).or_else(|| sums.get(&lower_name)) {
                        sha256 = found.clone();
                    }
                }
            }
        }

        let published_at: String = obj
            .get("published_at")
            .and_then(Value::as_str)
            .unwrap_or("")
            .chars()
            .take(10)
            .collect();

        let info = UpdateInfo {
            current_version: current_version.to_string(),
            latest_version: latest_ver.clone(),
            tag_name: if tag.is_empty() {
                format!("v{latest_ver}")
            } else {
                tag
            },
            title: obj
                .get("name")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .map(ToString::to_string)
                .unwrap_or_else(|| format!("PoE2 Exalt Overlay v{latest_ver}")),
            release_notes: obj
                .get("body")
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string(),
            published_at,
            release_url: obj
                .get("html_url")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .unwrap_or(RELEASES_PAGE_URL)
                .to_string(),
            asset_name,
            download_url,
            asset_size,
            asset_kind,
            sha256,
            is_update_available: newer,
            install_mode: self.install_mode,
        };

        if !newer {
            return UpdateCheckResult {
                info: Some(info),
                status: CheckStatus::UpToDate,
                error: String::new(),
            };
        }
        if !ignore_skipped
            && !skipped_version.trim().is_empty()
            && parse_version_key(skipped_version) == parse_version_key(&latest_ver)
        {
            return UpdateCheckResult {
                info: Some(info),
                status: CheckStatus::Skipped,
                error: String::new(),
            };
        }
        UpdateCheckResult {
            info: Some(info),
            status: CheckStatus::UpdateAvailable,
            error: String::new(),
        }
    }

    /// Validates and builds installer metadata for [`InstallMode::Installed`].
    pub fn prepare_installed_update(
        &self,
        info: &UpdateInfo,
    ) -> Result<InstalledUpdateMetadata, UpdaterError> {
        if !is_safe_http_url(&info.download_url) {
            return Err(UpdaterError::InvalidUrl(info.download_url.clone()));
        }
        let sha256 = info.sha256.trim().to_ascii_lowercase();
        if sha256.is_empty() {
            return Err(UpdaterError::MissingChecksum(info.asset_name.clone()));
        }
        if !is_valid_sha256(&sha256) {
            return Err(UpdaterError::InvalidChecksum(sha256));
        }
        Ok(InstalledUpdateMetadata {
            version: info.latest_version.clone(),
            tag_name: info.tag_name.clone(),
            asset_name: info.asset_name.clone(),
            download_url: info.download_url.clone(),
            asset_size: info.asset_size,
            sha256,
            release_notes: info.release_notes.clone(),
            release_url: info.release_url.clone(),
            published_at: info.published_at.clone(),
            installer_args: build_installer_args(&info.current_version),
        })
    }

    /// Downloads an update asset to `updates_dir`, enforces size limit and SHA-256 verification.
    pub async fn download_update(
        &self,
        info: &UpdateInfo,
        progress_cb: Option<ProgressCallback>,
        cancel_flag: Option<Arc<AtomicBool>>,
        require_sha256: bool,
    ) -> Result<PathBuf, UpdaterError> {
        if !is_safe_http_url(&info.download_url) || info.asset_name.trim().is_empty() {
            return Err(UpdaterError::MissingAsset(
                "No downloadable asset URL available.".to_string(),
            ));
        }
        let safe_name = safe_basename(&info.asset_name)
            .ok_or_else(|| UpdaterError::UnsafeArchiveEntry(info.asset_name.clone()))?;

        let expected_sha = info.sha256.trim().to_ascii_lowercase();
        if require_sha256 && expected_sha.is_empty() {
            return Err(UpdaterError::MissingChecksum(safe_name));
        }
        let expected_bytes = if expected_sha.is_empty() {
            None
        } else {
            Some(
                parse_sha256_hex(&expected_sha)
                    .ok_or_else(|| UpdaterError::InvalidChecksum(expected_sha.clone()))?,
            )
        };

        fs::create_dir_all(&self.updates_dir)?;
        let target_path = self.updates_dir.join(&safe_name);
        let part_path = self.updates_dir.join(format!("{safe_name}.part"));
        if fs::symlink_metadata(&part_path).is_ok() {
            let _ = fs::remove_file(&part_path);
        }

        let mut resp = self
            .client
            .get(&info.download_url)
            .timeout(Duration::from_secs(180))
            .send()
            .await?
            .error_for_status()?;

        let mut total = info.asset_size;
        if let Some(cl) = resp.content_length() {
            if cl > MAX_APP_DOWNLOAD_BYTES {
                return Err(UpdaterError::SizeLimitExceeded {
                    limit: MAX_APP_DOWNLOAD_BYTES,
                    detail: format!("Content-Length {cl} exceeds app download limit"),
                });
            }
            total = cl;
        }

        let mut part_file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&part_path)?;
        let mut hasher = Sha256::new();
        let mut downloaded: u64 = 0;

        let stream_res: Result<(), UpdaterError> = async {
            while let Some(chunk) = resp.chunk().await? {
                if cancel_flag
                    .as_ref()
                    .is_some_and(|f| f.load(AtomicOrdering::Acquire))
                {
                    return Err(UpdaterError::Cancelled);
                }
                if chunk.is_empty() {
                    continue;
                }
                downloaded = downloaded.saturating_add(chunk.len() as u64);
                if downloaded > MAX_APP_DOWNLOAD_BYTES {
                    return Err(UpdaterError::SizeLimitExceeded {
                        limit: MAX_APP_DOWNLOAD_BYTES,
                        detail: format!("Downloaded {downloaded} bytes exceeds app download limit"),
                    });
                }
                hasher.update(&chunk);
                part_file.write_all(&chunk)?;
                if let Some(ref cb) = progress_cb {
                    cb(downloaded, total);
                }
            }
            part_file.sync_all()?;
            Ok(())
        }
        .await;

        drop(part_file);
        if let Err(err) = stream_res {
            let _ = fs::remove_file(&part_path);
            return Err(err);
        }

        if let Some(expected_arr) = expected_bytes {
            let actual_arr = hasher.finalize();
            if !constant_time_eq(actual_arr.as_slice(), &expected_arr) {
                let actual_hex = hex::encode(actual_arr);
                let _ = fs::remove_file(&part_path);
                return Err(UpdaterError::ChecksumMismatch {
                    target: safe_name,
                    expected: expected_sha[..12].to_string(),
                    actual: actual_hex[..12].to_string(),
                });
            }
        }

        if fs::symlink_metadata(&target_path).is_ok() {
            clear_readonly(&target_path);
            let _ = fs::remove_file(&target_path);
        }
        retry_fs(|| fs::rename(&part_path, &target_path)).map_err(|err| {
            let _ = fs::remove_file(&part_path);
            UpdaterError::Io(err)
        })?;

        Ok(target_path)
    }

    /// Applies a verified portable update purely in Rust (no PowerShell, cmd, or batch scripts).
    ///
    /// Re-verifies SHA-256 on `downloaded_path`, safely extracts if ZIP, and atomically
    /// renames `current_exe` -> `<current_exe>.old` and moves the new executable in place.
    /// Does NOT spawn the relaunched process; callers should invoke [`spawn_relaunch`]
    /// and exit promptly.
    pub fn apply_portable_update(
        &self,
        downloaded_path: &Path,
        info: &UpdateInfo,
        current_exe: &Path,
        current_version: &str,
    ) -> Result<PortableSwapResult, UpdaterError> {
        if self.install_mode != InstallMode::Portable {
            return Err(UpdaterError::UnsupportedMode(
                "Portable self-update is only available in Portable install mode.".to_string(),
            ));
        }
        if !downloaded_path.is_file() {
            return Err(UpdaterError::NotFound(
                downloaded_path.display().to_string(),
            ));
        }
        if info.sha256.trim().is_empty() {
            return Err(UpdaterError::MissingChecksum(info.asset_name.clone()));
        }
        // Re-verify SHA-256 immediately before touching the executable.
        verify_file_sha256(downloaded_path, &info.sha256, &info.asset_name)?;

        let is_zip = info.asset_kind == AssetKind::PortableZip
            || downloaded_path
                .extension()
                .and_then(|e| e.to_str())
                .is_some_and(|e| e.eq_ignore_ascii_case("zip"));

        if is_zip {
            let stage_dir = TempBuilder::new()
                .prefix(".portable_stage_")
                .tempdir_in(&self.updates_dir)?;
            extract_portable_zip_safe(
                downloaded_path,
                stage_dir.path(),
                MAX_PORTABLE_ZIP_BYTES,
                MAX_PORTABLE_UNCOMPRESSED_BYTES,
                MAX_PORTABLE_ENTRIES,
            )?;
            let content_root = find_portable_content_root(stage_dir.path())?;
            let new_exe = locate_executable_in_dir(&content_root, current_exe.file_name())
                .ok_or_else(|| {
                    UpdaterError::MissingAsset(
                        "No executable found inside portable ZIP archive.".to_string(),
                    )
                })?;

            let backup_path = atomic_swap_executable(current_exe, &new_exe)?;

            // Copy any sibling files in a portable `--onedir` archive safely.
            if let Some(exe_dir) = current_exe.parent() {
                let exe_dir_canon = fs::canonicalize(exe_dir)?;
                let mut sibling_files = Vec::new();
                collect_portable_files(&content_root, &content_root, &mut sibling_files)?;
                let cur_name = current_exe.file_name();
                let new_exe_rel = new_exe.strip_prefix(&content_root).ok();

                for rel in sibling_files {
                    if new_exe_rel == Some(rel.as_path()) {
                        continue;
                    }
                    if rel.components().count() == 1 && rel.file_name() == cur_name {
                        continue;
                    }
                    let dest = exe_dir.join(&rel);
                    if let Some(parent) = dest.parent() {
                        fs::create_dir_all(parent)?;
                        if !fs::canonicalize(parent)?.starts_with(&exe_dir_canon) {
                            let _ = retry_fs(|| fs::rename(&backup_path, current_exe));
                            return Err(UpdaterError::UnsafeArchiveEntry(format!(
                                "Sibling file escapes executable dir: {}",
                                rel.display()
                            )));
                        }
                    }
                    if let Err(err) = atomic_copy_sibling(&content_root.join(&rel), &dest) {
                        let _ = retry_fs(|| fs::rename(&backup_path, current_exe));
                        return Err(err);
                    }
                }
            }

            return Ok(PortableSwapResult {
                exe_path: current_exe.to_path_buf(),
                backup_path,
                updated_from: current_version.to_string(),
            });
        }

        if info.asset_kind == AssetKind::Setup {
            return Err(UpdaterError::UnsupportedMode(
                "Refusing to swap Inno Setup installer as portable executable.".to_string(),
            ));
        }

        let backup_path = atomic_swap_executable(current_exe, downloaded_path)?;
        Ok(PortableSwapResult {
            exe_path: current_exe.to_path_buf(),
            backup_path,
            updated_from: current_version.to_string(),
        })
    }

    /// Cleans up old downloaded installers, archives, partial files, and legacy script artifacts.
    pub fn cleanup_old_downloads(&self, keep_filename: &str) {
        let Ok(entries) = fs::read_dir(&self.updates_dir) else {
            return;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if !path.is_file() {
                continue;
            }
            if !keep_filename.is_empty()
                && path.file_name().and_then(|n| n.to_str()) == Some(keep_filename)
            {
                continue;
            }
            let is_cleanup_ext = path.extension().and_then(|e| e.to_str()).is_some_and(|e| {
                matches!(
                    e.to_ascii_lowercase().as_str(),
                    "exe" | "zip" | "part" | "ps1" | "cmd" | "bat"
                )
            });
            if is_cleanup_ext {
                clear_readonly(&path);
                let _ = fs::remove_file(path);
            }
        }
    }
}

fn collect_portable_files(base: &Path, current: &Path, out: &mut Vec<PathBuf>) -> io::Result<()> {
    for entry in fs::read_dir(current)? {
        let entry = entry?;
        let path = entry.path();
        let meta = fs::symlink_metadata(&path)?;
        if meta.file_type().is_symlink() {
            continue;
        }
        if meta.is_dir() {
            collect_portable_files(base, &path, out)?;
        } else if meta.is_file() {
            if let Ok(rel) = path.strip_prefix(base) {
                out.push(rel.to_path_buf());
            }
        }
    }
    Ok(())
}

fn atomic_copy_sibling(src: &Path, dest: &Path) -> Result<(), UpdaterError> {
    let parent = dest
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let mut tmp = NamedTempFile::new_in(parent)?;
    {
        let mut r = File::open(src)?;
        io::copy(&mut r, &mut tmp)?;
        tmp.as_file().sync_all()?;
    }
    clear_readonly(dest);
    let tmp_path = tmp.into_temp_path();
    if let Err(err) = retry_fs(|| fs::rename(&tmp_path, dest)) {
        let _ = fs::remove_file(&tmp_path);
        return Err(UpdaterError::Io(err));
    }
    Ok(())
}

//! PoE2 Exalt Overlay v2.0 application and hot-data updater with hardened security limits.
//!
//! Zero shell scripts, zero PowerShell, zero batch scripts: portable self-updates
//! verify SHA-256 digests, safely extract archives in pure Rust, and perform atomic
//! executable replacement (`current.exe` -> `current.exe.old`).

pub mod data_updater;
pub mod updater;

use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{self, Read};
use std::path::Path;
use std::sync::Arc;
use std::time::Duration;
use thiserror::Error;

/// Optional progress callback receiving `(downloaded_bytes, total_bytes)`.
/// `total_bytes` is `0` when the server does not report a content length.
pub type ProgressCallback = Arc<dyn Fn(u64, u64) + Send + Sync>;

/// Unified error type returned by hot-data and application updater operations.
#[derive(Debug, Error)]
pub enum UpdaterError {
    #[error("HTTP request failed: {0}")]
    Http(#[from] reqwest::Error),

    #[error("I/O error: {0}")]
    Io(#[from] io::Error),

    #[error("ZIP archive error: {0}")]
    Zip(#[from] zip::result::ZipError),

    #[error("JSON error: {0}")]
    Json(#[from] serde_json::Error),

    #[error("Invalid URL: {0}")]
    InvalidUrl(String),

    #[error("Invalid manifest: {0}")]
    InvalidManifest(String),

    #[error("Missing expected SHA-256 checksum: {0}")]
    MissingChecksum(String),

    #[error("Invalid SHA-256 checksum format: {0}")]
    InvalidChecksum(String),

    #[error("SHA-256 mismatch for {target}: expected {expected}..., got {actual}...")]
    ChecksumMismatch {
        target: String,
        expected: String,
        actual: String,
    },

    #[error("Size limit exceeded ({limit} bytes): {detail}")]
    SizeLimitExceeded { limit: u64, detail: String },

    #[error("Archive entry limit exceeded ({limit}): {detail}")]
    EntryLimitExceeded { limit: usize, detail: String },

    #[error("Unsafe archive entry rejected: {0}")]
    UnsafeArchiveEntry(String),

    #[error("Symlink entry rejected in archive: {0}")]
    SymlinkRejected(String),

    #[error("Disallowed file type in archive: {0}")]
    DisallowedFileType(String),

    #[error("Duplicate archive entry: {0}")]
    DuplicateEntry(String),

    #[error("Encrypted archive entry rejected: {0}")]
    EncryptedEntry(String),

    #[error("Corrupt JSON file in bundle ({path}): {source}")]
    CorruptJson {
        path: String,
        #[source]
        source: serde_json::Error,
    },

    #[error("Missing release asset: {0}")]
    MissingAsset(String),

    #[error("Invalid release payload: {0}")]
    InvalidPayload(String),

    #[error("Atomic swap failed: {0}")]
    SwapFailed(String),

    #[error("Download cancelled")]
    Cancelled,

    #[error("Unsupported update operation: {0}")]
    UnsupportedMode(String),

    #[error("File not found: {0}")]
    NotFound(String),

    #[error("Invalid version or argument: {0}")]
    InvalidArgument(String),

    #[error("Background task failed: {0}")]
    TaskJoin(#[from] tokio::task::JoinError),
}

pub use data_updater::{
    atomic_swap_directory, atomic_swap_directory_with_ops, resolve_hot_data_file,
    validate_data_entry_path, DataUpdateInfo, ExtractionLimits, HotDataFileEntry, HotDataManifest,
    HotDataStatus, HotDataUpdater, DATA_BUNDLE_ASSET, DATA_MANIFEST_ASSET, MANIFEST_FILENAME,
    MAX_ENTRIES, MAX_UNCOMPRESSED_BYTES, MAX_ZIP_BYTES,
};
pub use updater::{
    atomic_swap_executable, build_installer_args, build_installer_command, build_relaunch_command,
    cleanup_old_executable, detect_install_mode, extract_portable_zip_safe, is_newer_version,
    parse_sha256sums, parse_version, parse_version_key, select_best_asset, spawn_installer,
    spawn_relaunch, AppUpdater, AssetKind, CheckStatus, InstallMode, InstalledUpdateMetadata,
    PortableSwapResult, PreToken, UpdateCheckResult, UpdateInfo, VersionKey, GITHUB_REPO,
    LATEST_RELEASE_API, MAX_APP_DOWNLOAD_BYTES, MAX_PORTABLE_ENTRIES,
    MAX_PORTABLE_UNCOMPRESSED_BYTES, MAX_PORTABLE_ZIP_BYTES, RELEASES_PAGE_URL,
};

/// Returns `true` only for `https://` or `http://` URLs with no embedded control chars.
pub(crate) fn is_safe_http_url(url: &str) -> bool {
    let trimmed = url.trim();
    if trimmed.is_empty() || trimmed.chars().any(|c| c.is_control()) {
        return false;
    }
    let lower = trimmed.to_ascii_lowercase();
    (lower.starts_with("https://") && trimmed.len() > "https://".len())
        || (lower.starts_with("http://") && trimmed.len() > "http://".len())
}

/// Decodes a 64-char hex SHA-256 string (case-insensitive after trim) into raw 32 bytes.
pub(crate) fn parse_sha256_hex(raw: &str) -> Option<[u8; 32]> {
    let trimmed = raw.trim();
    if trimmed.len() != 64 || !trimmed.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let mut out = [0u8; 32];
    hex::decode_to_slice(trimmed, &mut out).ok()?;
    Some(out)
}

/// Returns `true` if `value` is a valid 64-character hex SHA-256 digest (trimmed).
pub fn is_valid_sha256(value: &str) -> bool {
    parse_sha256_hex(value).is_some()
}

/// Constant-time comparison for equal-length byte slices (prevents timing leaks).
pub(crate) fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (&x, &y) in a.iter().zip(b.iter()) {
        diff |= x ^ y;
    }
    diff == 0
}

/// Streams a file from disk and returns its lowercase 64-char SHA-256 hex digest.
pub fn compute_file_sha256(path: &Path) -> Result<String, UpdaterError> {
    let mut file = File::open(path)?;
    let mut hasher = Sha256::new();
    let mut buf = vec![0u8; 1024 * 1024];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    Ok(hex::encode(hasher.finalize()))
}

/// Verifies a file's SHA-256 digest using constant-time byte comparison.
pub(crate) fn verify_file_sha256(
    path: &Path,
    expected_hex: &str,
    label: &str,
) -> Result<String, UpdaterError> {
    let expected_bytes = parse_sha256_hex(expected_hex)
        .ok_or_else(|| UpdaterError::InvalidChecksum(expected_hex.to_string()))?;
    let actual_hex = compute_file_sha256(path)?;
    let actual_bytes = parse_sha256_hex(&actual_hex)
        .ok_or_else(|| UpdaterError::InvalidChecksum(actual_hex.clone()))?;
    if !constant_time_eq(&actual_bytes, &expected_bytes) {
        let exp_norm = hex::encode(expected_bytes);
        return Err(UpdaterError::ChecksumMismatch {
            target: label.to_string(),
            expected: exp_norm[..12].to_string(),
            actual: actual_hex[..12].to_string(),
        });
    }
    Ok(actual_hex)
}

/// Identifies transient file-lock errors (e.g., Windows AV scanner or indexer locks).
pub(crate) fn is_transient_lock_error(err: &io::Error) -> bool {
    #[cfg(windows)]
    {
        err.kind() == io::ErrorKind::PermissionDenied
            || matches!(err.raw_os_error(), Some(5) | Some(32))
    }
    #[cfg(not(windows))]
    {
        err.kind() == io::ErrorKind::PermissionDenied
    }
}

/// Retries a filesystem operation with exponential backoff on transient lock errors.
pub fn retry_fs<T, F>(mut op: F) -> io::Result<T>
where
    F: FnMut() -> io::Result<T>,
{
    retry_fs_with_policy(&mut op, 5, Duration::from_millis(80))
}

/// Retries a filesystem operation with configurable retry count and base delay.
pub fn retry_fs_with_policy<T, F>(mut op: F, retries: usize, base_delay: Duration) -> io::Result<T>
where
    F: FnMut() -> io::Result<T>,
{
    let mut delay = base_delay;
    let max_delay = Duration::from_millis(500);
    for attempt in 0..=retries {
        match op() {
            Ok(v) => return Ok(v),
            Err(err) => {
                if !is_transient_lock_error(&err) || attempt >= retries {
                    return Err(err);
                }
                if !delay.is_zero() {
                    std::thread::sleep(delay);
                }
                delay = delay.saturating_mul(2).min(max_delay);
            }
        }
    }
    unreachable!("retry loop always returns on final attempt")
}

/// Validates a ZIP entry's Unix mode to reject symlinks and special device files.
pub(crate) fn validate_unix_mode(
    raw_name: &str,
    unix_mode: Option<u32>,
) -> Result<(), UpdaterError> {
    if let Some(mode) = unix_mode {
        let file_type = mode & 0o170000;
        if file_type != 0 {
            if file_type == 0o120000 {
                return Err(UpdaterError::SymlinkRejected(raw_name.to_string()));
            }
            if file_type != 0o100000 && file_type != 0o040000 {
                return Err(UpdaterError::UnsafeArchiveEntry(format!(
                    "Unsupported special file type ({file_type:#o}) in archive: {raw_name:?}"
                )));
            }
        }
    }
    Ok(())
}

/// Rejects raw ZIP-slip path patterns common to both hot-data and portable archives.
pub(crate) fn validate_common_zip_path(
    raw_name: &str,
    name_bytes: &[u8],
) -> Result<(), UpdaterError> {
    if raw_name.is_empty() || name_bytes.is_empty() {
        return Err(UpdaterError::UnsafeArchiveEntry(
            "Empty archive entry name.".to_string(),
        ));
    }
    if raw_name.contains('\0') || name_bytes.contains(&0) {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Null byte in archive entry: {raw_name:?}"
        )));
    }
    if raw_name.contains('\\') || name_bytes.contains(&b'\\') {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Backslash not allowed in archive entry: {raw_name:?}"
        )));
    }
    if raw_name.starts_with('/') {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Absolute path not allowed in archive entry: {raw_name:?}"
        )));
    }
    // Reject Windows drive letters (e.g. "C:") and NTFS alternate data streams (":").
    if raw_name.contains(':') {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Colon / Windows drive prefix not allowed in archive entry: {raw_name:?}"
        )));
    }
    if raw_name.chars().any(|c| c.is_control()) {
        return Err(UpdaterError::UnsafeArchiveEntry(format!(
            "Control character not allowed in archive entry: {raw_name:?}"
        )));
    }
    Ok(())
}

/// Generates a short unique suffix for scratch directories without extra crates.
pub(crate) fn unique_scratch_suffix() -> String {
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::time::{SystemTime, UNIX_EPOCH};

    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos() as u64)
        .unwrap_or(0);
    let seq = COUNTER.fetch_add(1, Ordering::Relaxed);
    format!(
        "{}_{}_{:08x}",
        std::process::id(),
        seq,
        (nanos ^ seq) as u32
    )
}

/// Removes a file or directory tree best-effort, clearing read-only bits before retrying.
pub(crate) fn remove_path_force(path: &Path) {
    let Ok(meta) = std::fs::symlink_metadata(path) else {
        return;
    };
    if meta.file_type().is_symlink() || meta.is_file() {
        clear_readonly(path);
        let _ = std::fs::remove_file(path);
        return;
    }
    if meta.is_dir() {
        if let Ok(entries) = std::fs::read_dir(path) {
            for entry in entries.flatten() {
                remove_path_force(&entry.path());
            }
        }
        clear_readonly(path);
        let _ = std::fs::remove_dir(path);
    }
}

pub(crate) fn clear_readonly(path: &Path) {
    if let Ok(meta) = std::fs::symlink_metadata(path) {
        if meta.file_type().is_symlink() {
            return;
        }
        let mut perms = meta.permissions();
        if perms.readonly() {
            #[allow(clippy::permissions_set_readonly_false)]
            perms.set_readonly(false);
            let _ = std::fs::set_permissions(path, perms);
        }
    }
}

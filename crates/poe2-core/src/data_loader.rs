//! Hot-data-first JSON asset loader and atomic file write helpers.

use std::io::Write;
use std::path::{Path, PathBuf};
use tempfile::NamedTempFile;

/// Bundled `shared/data` directory relative to the repo root (used in dev/test and as fallback).
pub fn bundled_data_dir() -> PathBuf {
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    manifest_dir.join("../../shared/data")
}

/// Resolve a data file preferring `%LOCALAPPDATA%\PoE2ExaltOverlay\cache\hot_data\<rel>`
/// over bundled `shared/data/<rel>`.
pub fn resolve_data_file(rel_path: &str, hot_data_dir: Option<&Path>) -> Option<PathBuf> {
    if let Some(hot) = hot_data_dir {
        let candidate = hot.join(rel_path);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    let bundled = bundled_data_dir().join(rel_path);
    if bundled.is_file() {
        return Some(bundled);
    }
    None
}

/// Read a JSON file from hot-data (if present) or bundled `shared/data`.
pub fn load_data_json_string(
    rel_path: &str,
    hot_data_dir: Option<&Path>,
) -> std::io::Result<String> {
    let path = resolve_data_file(rel_path, hot_data_dir).ok_or_else(|| {
        std::io::Error::new(
            std::io::ErrorKind::NotFound,
            format!("Data file not found: {rel_path}"),
        )
    })?;
    std::fs::read_to_string(path)
}

/// Atomically write bytes to `target` using a sibling temp file + fsync + persist.
pub fn atomic_write_bytes(target: &Path, data: &[u8]) -> std::io::Result<()> {
    let parent = target
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    std::fs::create_dir_all(parent)?;
    let mut tmp = NamedTempFile::new_in(parent)?;
    tmp.write_all(data)?;
    tmp.as_file().sync_all()?;
    tmp.persist(target).map_err(|e| e.error)?;
    Ok(())
}

/// Atomically write UTF-8 text to `target`.
pub fn atomic_write_text(target: &Path, content: &str) -> std::io::Result<()> {
    atomic_write_bytes(target, content.as_bytes())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolve_prefers_hot_data_then_bundled() {
        let tmp = tempfile::tempdir().unwrap();
        let bundled = resolve_data_file("item_names.json", Some(tmp.path()));
        assert!(bundled.is_some());
        assert!(bundled.unwrap().ends_with("shared/data/item_names.json"));

        let hot_file = tmp.path().join("item_names.json");
        std::fs::write(&hot_file, "{}").unwrap();
        let picked = resolve_data_file("item_names.json", Some(tmp.path()));
        assert_eq!(picked.unwrap(), hot_file);
    }

    #[test]
    fn atomic_write_creates_parent_and_replaces() {
        let tmp = tempfile::tempdir().unwrap();
        let target = tmp.path().join("nested").join("cfg.json");
        atomic_write_text(&target, "{\"a\":1}").unwrap();
        assert_eq!(std::fs::read_to_string(&target).unwrap(), "{\"a\":1}");
        atomic_write_text(&target, "{\"a\":2}").unwrap();
        assert_eq!(std::fs::read_to_string(&target).unwrap(), "{\"a\":2}");
    }
}

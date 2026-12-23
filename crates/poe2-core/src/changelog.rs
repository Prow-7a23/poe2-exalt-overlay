//! Changelog entries loaded from `shared/changelog.json`.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ChangelogEntry {
    pub version: String,
    pub date: String,
    #[serde(default)]
    pub title: HashMap<String, String>,
    #[serde(default)]
    pub features: HashMap<String, Vec<String>>,
    #[serde(default)]
    pub fixes: HashMap<String, Vec<String>>,
    #[serde(default)]
    pub security: HashMap<String, Vec<String>>,
}

pub fn load_changelog() -> Vec<ChangelogEntry> {
    serde_json::from_str(include_str!("../../../shared/changelog.json")).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loads_shared_changelog() {
        let entries = load_changelog();
        assert!(entries.len() >= 40);
        assert_eq!(entries[0].version, crate::APP_VERSION);
    }
}

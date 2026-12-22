//! v1.47.0-compatible `AppConfig` with tolerant deserializers, redacted `Debug`, backup & atomic save.

use crate::data_loader::atomic_write_text;
use serde::{Deserialize, Deserializer, Serialize};
use serde_json::Value;
use std::collections::HashMap;
use std::fmt;
use std::path::{Path, PathBuf};

/// Platform-appropriate config directory matching v1.47 `config.py:get_config_dir()`.
pub fn get_config_dir() -> PathBuf {
    #[cfg(windows)]
    {
        let base = std::env::var_os("APPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                std::env::var_os("USERPROFILE")
                    .map(PathBuf::from)
                    .unwrap_or_default()
                    .join("AppData")
                    .join("Roaming")
            });
        base.join("PoE2ExaltOverlay")
    }
    #[cfg(not(windows))]
    {
        let base = std::env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                std::env::var_os("HOME")
                    .map(PathBuf::from)
                    .unwrap_or_default()
                    .join(".config")
            });
        base.join("poe2-exalt-overlay")
    }
}

/// Platform-appropriate cache directory matching v1.47 `config.py:get_cache_dir()`.
pub fn get_cache_dir() -> PathBuf {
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
        base.join("PoE2ExaltOverlay").join("cache")
    }
    #[cfg(not(windows))]
    {
        let base = std::env::var_os("XDG_CACHE_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                std::env::var_os("HOME")
                    .map(PathBuf::from)
                    .unwrap_or_default()
                    .join(".cache")
            });
        base.join("poe2-exalt-overlay")
    }
}

fn de_tolerant_bool<'de, D>(deserializer: D) -> Result<bool, D::Error>
where
    D: Deserializer<'de>,
{
    let val = Value::deserialize(deserializer)?;
    Ok(match val {
        Value::Bool(b) => b,
        Value::Number(n) => n.as_f64().unwrap_or(0.0) != 0.0,
        Value::String(s) => matches!(
            s.trim().to_ascii_lowercase().as_str(),
            "1" | "true" | "yes" | "on"
        ),
        _ => false,
    })
}

fn de_lang<'de, D>(deserializer: D) -> Result<String, D::Error>
where
    D: Deserializer<'de>,
{
    let raw = Option::<String>::deserialize(deserializer)?.unwrap_or_default();
    Ok(normalize_language_code(&raw).to_string())
}

pub fn normalize_language_code(raw: &str) -> &'static str {
    let low = raw.trim().to_ascii_lowercase().replace('_', "-");
    if low.starts_with("en") {
        "en"
    } else if low.starts_with("zh") || low.starts_with("cn") {
        "zh"
    } else {
        "tr"
    }
}

fn default_auto() -> String {
    "auto".to_string()
}
fn default_tr() -> String {
    "tr".to_string()
}
fn default_custom() -> String {
    "custom".to_string()
}
fn default_ex_eq() -> String {
    "exalted_eq".to_string()
}
fn default_hk_price() -> String {
    "Ctrl+D".to_string()
}
fn default_hk_trade() -> String {
    "Ctrl+Alt+D".to_string()
}
fn default_hk_quick() -> String {
    "Ctrl+Shift+D".to_string()
}
fn default_hk_dash() -> String {
    "F9".to_string()
}
fn default_hk_hideout() -> String {
    "F5".to_string()
}
fn default_true() -> bool {
    true
}
fn default_overlay_opacity() -> f64 {
    0.94
}
fn default_dash_opacity() -> f64 {
    0.95
}
fn default_min_roll() -> f64 {
    0.85
}
fn default_upgrade_budget() -> f64 {
    20.0
}
fn default_grid() -> i32 {
    12
}
fn default_alerts_mid() -> f64 {
    15.0
}
fn default_alerts_high() -> f64 {
    1.0
}
fn default_max_sold() -> i32 {
    500
}
fn default_watcher_interval() -> i32 {
    60
}
fn default_quick_replies() -> Vec<String> {
    vec![
        "/remaining".into(),
        "/passives".into(),
        "/dnd".into(),
        "1 min in map".into(),
        "ty gl!".into(),
        "sold, sry".into(),
    ]
}

#[derive(Clone, Serialize, Deserialize)]
pub struct AppConfig {
    #[serde(default = "default_auto")]
    pub league: String,
    #[serde(default = "default_tr", deserialize_with = "de_lang")]
    pub language: String,
    #[serde(default = "default_hk_price")]
    pub hotkey_price_check: String,
    #[serde(default = "default_hk_trade")]
    pub hotkey_open_trade: String,
    #[serde(default = "default_hk_quick")]
    pub hotkey_quick_search: String,
    #[serde(default = "default_hk_dash")]
    pub hotkey_toggle_dashboard: String,
    #[serde(default = "default_hk_hideout")]
    pub hotkey_hideout: String,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub hideout_f5_open_world_map: bool,
    #[serde(default = "default_overlay_opacity")]
    pub overlay_opacity: f64,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub dashboard_overlay_mode: bool,
    #[serde(default = "default_dash_opacity")]
    pub dashboard_opacity: f64,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub show_ingame_dock: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub instant_buyout_only: bool,
    #[serde(default = "default_min_roll")]
    pub min_roll_ratio: f64,
    #[serde(default)]
    pub poesessid: String,
    #[serde(default)]
    pub account_name: String,
    #[serde(default)]
    pub character_level: i32,
    #[serde(default = "default_upgrade_budget")]
    pub upgrade_budget: f64,
    #[serde(default = "default_ex_eq")]
    pub upgrade_budget_currency: String,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub show_dashboard_on_start: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub auto_check_updates: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub show_whats_new: bool,
    #[serde(default)]
    pub last_seen_version: String,
    #[serde(default)]
    pub skipped_version: String,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub stash_highlight_enabled: bool,
    #[serde(default = "default_grid")]
    pub stash_highlight_grid: i32,
    #[serde(default)]
    pub stash_highlight_rect: Option<Vec<i32>>,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub stash_heatmap_enabled: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub alerts_enabled: bool,
    #[serde(default = "default_alerts_mid")]
    pub alerts_mid_exalted: f64,
    #[serde(default = "default_alerts_high")]
    pub alerts_high_divines: f64,
    #[serde(default, deserialize_with = "de_tolerant_bool")]
    pub chat_macros_enabled: bool,
    #[serde(default)]
    pub client_log_path: String,
    #[serde(default = "default_custom")]
    pub active_build_preset: String,
    #[serde(default = "default_max_sold")]
    pub shop_max_sold_history: i32,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub session_hud_enabled: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub hud_show_chaos: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub hud_show_zone: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub hud_show_deaths: bool,
    #[serde(default = "default_true", deserialize_with = "de_tolerant_bool")]
    pub hud_show_build: bool,
    #[serde(default, deserialize_with = "de_tolerant_bool")]
    pub watcher_enabled: bool,
    #[serde(default = "default_watcher_interval")]
    pub watcher_interval_s: i32,
    #[serde(default = "default_quick_replies")]
    pub quick_replies: Vec<String>,
    #[serde(default)]
    pub history: Vec<HashMap<String, Value>>,
    #[serde(default)]
    pub ui_layout: HashMap<String, Value>,
    #[serde(flatten)]
    pub extra: HashMap<String, Value>,
}

/// Custom Debug implementation that redacts `poesessid` so secrets never leak to logs.
impl fmt::Debug for AppConfig {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("AppConfig")
            .field("league", &self.league)
            .field("language", &self.language)
            .field("account_name", &self.account_name)
            .field(
                "poesessid",
                &if self.poesessid.is_empty() {
                    ""
                } else {
                    "<REDACTED>"
                },
            )
            .field("overlay_opacity", &self.overlay_opacity)
            .field("dashboard_opacity", &self.dashboard_opacity)
            .field("watcher_interval_s", &self.watcher_interval_s)
            .finish_non_exhaustive()
    }
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            league: default_auto(),
            language: default_tr(),
            hotkey_price_check: default_hk_price(),
            hotkey_open_trade: default_hk_trade(),
            hotkey_quick_search: default_hk_quick(),
            hotkey_toggle_dashboard: default_hk_dash(),
            hotkey_hideout: default_hk_hideout(),
            hideout_f5_open_world_map: true,
            overlay_opacity: default_overlay_opacity(),
            dashboard_overlay_mode: true,
            dashboard_opacity: default_dash_opacity(),
            show_ingame_dock: true,
            instant_buyout_only: true,
            min_roll_ratio: default_min_roll(),
            poesessid: String::new(),
            account_name: String::new(),
            character_level: 0,
            upgrade_budget: default_upgrade_budget(),
            upgrade_budget_currency: default_ex_eq(),
            show_dashboard_on_start: true,
            auto_check_updates: true,
            show_whats_new: true,
            last_seen_version: String::new(),
            skipped_version: String::new(),
            stash_highlight_enabled: true,
            stash_highlight_grid: default_grid(),
            stash_highlight_rect: None,
            stash_heatmap_enabled: true,
            alerts_enabled: true,
            alerts_mid_exalted: default_alerts_mid(),
            alerts_high_divines: default_alerts_high(),
            chat_macros_enabled: false,
            client_log_path: String::new(),
            active_build_preset: default_custom(),
            shop_max_sold_history: default_max_sold(),
            session_hud_enabled: true,
            hud_show_chaos: true,
            hud_show_zone: true,
            hud_show_deaths: true,
            hud_show_build: true,
            watcher_enabled: false,
            watcher_interval_s: default_watcher_interval(),
            quick_replies: default_quick_replies(),
            history: Vec::new(),
            ui_layout: HashMap::new(),
            extra: HashMap::new(),
        }
    }
}

impl AppConfig {
    pub fn config_path() -> PathBuf {
        get_config_dir().join("config.json")
    }

    pub fn normalize(&mut self) {
        self.language = normalize_language_code(&self.language).to_string();
        self.overlay_opacity = self.overlay_opacity.clamp(0.45, 1.0);
        self.dashboard_opacity = self.dashboard_opacity.clamp(0.55, 1.0);
        self.min_roll_ratio = self.min_roll_ratio.clamp(0.50, 1.0);
        self.character_level = self.character_level.clamp(0, 100);
        self.stash_highlight_grid = if self.stash_highlight_grid == 24 {
            24
        } else {
            12
        };
        self.watcher_interval_s = self.watcher_interval_s.clamp(45, 300);
        self.shop_max_sold_history = self.shop_max_sold_history.clamp(50, 2000);
        if self.upgrade_budget < 0.0 || !self.upgrade_budget.is_finite() {
            self.upgrade_budget = 20.0;
        }
        if !matches!(
            self.upgrade_budget_currency.as_str(),
            "exalted_eq" | "exalted" | "divine" | "chaos"
        ) {
            self.upgrade_budget_currency = "exalted_eq".to_string();
        }
    }

    pub fn load(path: Option<&Path>) -> Self {
        let target = path.map(PathBuf::from).unwrap_or_else(Self::config_path);
        let Ok(raw) = std::fs::read_to_string(&target) else {
            return Self::default();
        };
        // Backup legacy v1 config once before first v2 mutation
        if target.exists() {
            let bak = target.with_extension("json.v1.bak");
            if !bak.exists() {
                let _ = std::fs::copy(&target, &bak);
            }
        }
        let mut cfg: AppConfig = serde_json::from_str(&raw).unwrap_or_default();
        cfg.normalize();
        cfg
    }

    pub fn save(&mut self, path: Option<&Path>) -> std::io::Result<PathBuf> {
        self.normalize();
        let target = path.map(PathBuf::from).unwrap_or_else(Self::config_path);
        let text = serde_json::to_string_pretty(self)
            .map_err(|e| std::io::Error::new(std::io::ErrorKind::InvalidData, e))?;
        atomic_write_text(&target, &text)?;
        Ok(target)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn config_deserializes_tolerant_v1_values_and_redacts_secret() {
        let raw = r#"{
            "language": "zh-CN",
            "instant_buyout_only": "true",
            "overlay_opacity": 0.1,
            "watcher_interval_s": 5,
            "poesessid": "super_secret_cookie_value",
            "legacy_unknown_key": 42
        }"#;
        let tmp = tempfile::tempdir().unwrap();
        let p = tmp.path().join("config.json");
        std::fs::write(&p, raw).unwrap();

        let cfg = AppConfig::load(Some(&p));
        assert_eq!(cfg.language, "zh");
        assert!(cfg.instant_buyout_only);
        assert!((cfg.overlay_opacity - 0.45).abs() < 1e-9);
        assert_eq!(cfg.watcher_interval_s, 45);
        assert_eq!(cfg.extra.get("legacy_unknown_key"), Some(&Value::from(42)));
        assert!(tmp.path().join("config.json.v1.bak").exists());

        let dbg = format!("{cfg:?}");
        assert!(!dbg.contains("super_secret_cookie_value"));
        assert!(dbg.contains("<REDACTED>"));
    }
}

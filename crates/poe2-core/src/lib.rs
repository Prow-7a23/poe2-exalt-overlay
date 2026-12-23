//! Core models, config, i18n, text normalization, icons, cheatsheets, and changelog for PoE2 Exalt Overlay v2.0.

pub mod changelog;
pub mod cheatsheets;
pub mod config;
pub mod data_loader;
pub mod i18n;
pub mod icon_resolver;
pub mod models;
pub mod text;

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");
pub const APP_NAME: &str = "PoE2 Exalt Overlay";

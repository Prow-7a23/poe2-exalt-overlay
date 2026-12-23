//! Central shared application state, safe secret redaction, hotkey pump, and background tasks.

use crate::windows::{collect_overlay_hwnds, open_or_focus_window, toggle_window};
use poe2_analysis::{
    grade_item, AlertGate, AlertRulePolicy, BuildProfileStore, EquippedGearStore, ItemGradeResult,
    PriceChecker, ShopHistoryStore,
};
use poe2_core::config::{get_cache_dir, get_config_dir, normalize_language_code, AppConfig};
use poe2_core::icon_resolver::BaseIconResolver;
use poe2_core::models::{
    CurrencyRates, EconomyQuote, PriceCheckContext, ShopItemAudit, TradeListing, TradeSearchResult,
};
use poe2_economy::EconomyClient;
use poe2_matcher::StatMatcher;
use poe2_parser::parse_item_text;
use poe2_telemetry::{
    find_poe2_client_log, load_snapshot, save_snapshot, ClientLogTailer, SessionTracker,
};
use poe2_trade::{LiveSearchWatcher, LiveWsEvent, LiveWsManager, Trade2Client};
use poe2_updater::{
    detect_install_mode, AppUpdater, CheckStatus, DataUpdateInfo, HotDataUpdater,
    UpdateCheckResult, UpdateInfo,
};
use poe2_win::{
    play_alert_sound, read_clipboard_text, send_copy_item_chord, send_hideout_or_return,
    ClipboardGuard, HotkeyBinding, HotkeyId, HotkeyManager, LegacyInstanceGuard,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::fmt;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64};
use std::sync::{mpsc, Arc};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tauri::{AppHandle, Emitter, Manager};
use tokio::sync::{watch, Mutex, RwLock};
use tracing::{info, warn};

const MAX_LIVE_HITS_BUFFER: usize = 500;
const MAX_HISTORY_ITEMS: usize = 100;

/// Redact any accidental occurrence of `secret` from logs or user-facing error messages.
pub fn redact_secret(text: &str, secret: &str) -> String {
    let trimmed = secret.trim();
    if trimmed.is_empty() || !text.contains(trimmed) {
        return text.to_string();
    }
    text.replace(trimmed, "<REDACTED>")
}

/// Safe public projection of `AppConfig` sent to WebViews — NEVER includes raw `poesessid`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ConfigResponse {
    pub league: String,
    pub language: String,
    pub hotkey_price_check: String,
    pub hotkey_open_trade: String,
    pub hotkey_quick_search: String,
    pub hotkey_toggle_dashboard: String,
    pub hotkey_hideout: String,
    pub hideout_f5_open_world_map: bool,
    pub overlay_opacity: f64,
    pub dashboard_overlay_mode: bool,
    pub dashboard_opacity: f64,
    pub show_ingame_dock: bool,
    pub instant_buyout_only: bool,
    pub min_roll_ratio: f64,
    pub poesessid_set: bool,
    pub account_name: String,
    pub character_level: i32,
    pub upgrade_budget: f64,
    pub upgrade_budget_currency: String,
    pub show_dashboard_on_start: bool,
    pub auto_check_updates: bool,
    pub show_whats_new: bool,
    pub last_seen_version: String,
    pub skipped_version: String,
    pub stash_highlight_enabled: bool,
    pub stash_highlight_grid: i32,
    pub stash_highlight_rect: Option<Vec<i32>>,
    pub stash_heatmap_enabled: bool,
    pub alerts_enabled: bool,
    pub alerts_mid_exalted: f64,
    pub alerts_high_divines: f64,
    pub chat_macros_enabled: bool,
    pub client_log_path: String,
    pub active_build_preset: String,
    pub shop_max_sold_history: i32,
    pub session_hud_enabled: bool,
    pub hud_show_chaos: bool,
    pub hud_show_zone: bool,
    pub hud_show_deaths: bool,
    pub hud_show_build: bool,
    pub watcher_enabled: bool,
    pub watcher_interval_s: i32,
    pub quick_replies: Vec<String>,
    pub history: Vec<HashMap<String, Value>>,
    pub ui_layout: HashMap<String, Value>,
    pub extra: HashMap<String, Value>,
}

impl From<&AppConfig> for ConfigResponse {
    fn from(cfg: &AppConfig) -> Self {
        Self {
            league: cfg.league.clone(),
            language: cfg.language.clone(),
            hotkey_price_check: cfg.hotkey_price_check.clone(),
            hotkey_open_trade: cfg.hotkey_open_trade.clone(),
            hotkey_quick_search: cfg.hotkey_quick_search.clone(),
            hotkey_toggle_dashboard: cfg.hotkey_toggle_dashboard.clone(),
            hotkey_hideout: cfg.hotkey_hideout.clone(),
            hideout_f5_open_world_map: cfg.hideout_f5_open_world_map,
            overlay_opacity: cfg.overlay_opacity,
            dashboard_overlay_mode: cfg.dashboard_overlay_mode,
            dashboard_opacity: cfg.dashboard_opacity,
            show_ingame_dock: cfg.show_ingame_dock,
            instant_buyout_only: cfg.instant_buyout_only,
            min_roll_ratio: cfg.min_roll_ratio,
            poesessid_set: !cfg.poesessid.trim().is_empty(),
            account_name: cfg.account_name.clone(),
            character_level: cfg.character_level,
            upgrade_budget: cfg.upgrade_budget,
            upgrade_budget_currency: cfg.upgrade_budget_currency.clone(),
            show_dashboard_on_start: cfg.show_dashboard_on_start,
            auto_check_updates: cfg.auto_check_updates,
            show_whats_new: cfg.show_whats_new,
            last_seen_version: cfg.last_seen_version.clone(),
            skipped_version: cfg.skipped_version.clone(),
            stash_highlight_enabled: cfg.stash_highlight_enabled,
            stash_highlight_grid: cfg.stash_highlight_grid,
            stash_highlight_rect: cfg.stash_highlight_rect.clone(),
            stash_heatmap_enabled: cfg.stash_heatmap_enabled,
            alerts_enabled: cfg.alerts_enabled,
            alerts_mid_exalted: cfg.alerts_mid_exalted,
            alerts_high_divines: cfg.alerts_high_divines,
            chat_macros_enabled: cfg.chat_macros_enabled,
            client_log_path: cfg.client_log_path.clone(),
            active_build_preset: cfg.active_build_preset.clone(),
            shop_max_sold_history: cfg.shop_max_sold_history,
            session_hud_enabled: cfg.session_hud_enabled,
            hud_show_chaos: cfg.hud_show_chaos,
            hud_show_zone: cfg.hud_show_zone,
            hud_show_deaths: cfg.hud_show_deaths,
            hud_show_build: cfg.hud_show_build,
            watcher_enabled: cfg.watcher_enabled,
            watcher_interval_s: cfg.watcher_interval_s,
            quick_replies: cfg.quick_replies.clone(),
            history: cfg.history.clone(),
            ui_layout: cfg.ui_layout.clone(),
            extra: cfg.extra.clone(),
        }
    }
}

/// Partial or full config patch accepted by `save_config`.
/// `poesessid` is overwritten ONLY when non-empty, or cleared when `clear_poesessid == Some(true)`.
#[derive(Default, Deserialize)]
pub struct SaveConfigPatch {
    pub league: Option<String>,
    pub language: Option<String>,
    pub hotkey_price_check: Option<String>,
    pub hotkey_open_trade: Option<String>,
    pub hotkey_quick_search: Option<String>,
    pub hotkey_toggle_dashboard: Option<String>,
    pub hotkey_hideout: Option<String>,
    pub hideout_f5_open_world_map: Option<bool>,
    pub overlay_opacity: Option<f64>,
    pub dashboard_overlay_mode: Option<bool>,
    pub dashboard_opacity: Option<f64>,
    pub show_ingame_dock: Option<bool>,
    pub instant_buyout_only: Option<bool>,
    pub min_roll_ratio: Option<f64>,
    pub poesessid: Option<String>,
    pub clear_poesessid: Option<bool>,
    pub account_name: Option<String>,
    pub character_level: Option<i32>,
    pub upgrade_budget: Option<f64>,
    pub upgrade_budget_currency: Option<String>,
    pub show_dashboard_on_start: Option<bool>,
    pub auto_check_updates: Option<bool>,
    pub show_whats_new: Option<bool>,
    pub last_seen_version: Option<String>,
    pub skipped_version: Option<String>,
    pub stash_highlight_enabled: Option<bool>,
    pub stash_highlight_grid: Option<i32>,
    pub stash_highlight_rect: Option<Option<Vec<i32>>>,
    pub stash_heatmap_enabled: Option<bool>,
    pub alerts_enabled: Option<bool>,
    pub alerts_mid_exalted: Option<f64>,
    pub alerts_high_divines: Option<f64>,
    pub chat_macros_enabled: Option<bool>,
    pub client_log_path: Option<String>,
    pub active_build_preset: Option<String>,
    pub shop_max_sold_history: Option<i32>,
    pub session_hud_enabled: Option<bool>,
    pub hud_show_chaos: Option<bool>,
    pub hud_show_zone: Option<bool>,
    pub hud_show_deaths: Option<bool>,
    pub hud_show_build: Option<bool>,
    pub watcher_enabled: Option<bool>,
    pub watcher_interval_s: Option<i32>,
    pub quick_replies: Option<Vec<String>>,
    pub ui_layout: Option<HashMap<String, Value>>,
}

impl fmt::Debug for SaveConfigPatch {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("SaveConfigPatch")
            .field("league", &self.league)
            .field("language", &self.language)
            .field(
                "poesessid",
                &match self.poesessid.as_deref() {
                    Some(s) if !s.is_empty() => "<REDACTED>",
                    _ => "",
                },
            )
            .field("clear_poesessid", &self.clear_poesessid)
            .finish_non_exhaustive()
    }
}

impl SaveConfigPatch {
    pub fn apply_to(self, cfg: &mut AppConfig) {
        if let Some(v) = self.league {
            cfg.league = v;
        }
        if let Some(v) = self.language {
            cfg.language = normalize_language_code(&v).to_string();
        }
        if let Some(v) = self.hotkey_price_check {
            cfg.hotkey_price_check = v;
        }
        if let Some(v) = self.hotkey_open_trade {
            cfg.hotkey_open_trade = v;
        }
        if let Some(v) = self.hotkey_quick_search {
            cfg.hotkey_quick_search = v;
        }
        if let Some(v) = self.hotkey_toggle_dashboard {
            cfg.hotkey_toggle_dashboard = v;
        }
        if let Some(v) = self.hotkey_hideout {
            cfg.hotkey_hideout = v;
        }
        if let Some(v) = self.hideout_f5_open_world_map {
            cfg.hideout_f5_open_world_map = v;
        }
        if let Some(v) = self.overlay_opacity {
            cfg.overlay_opacity = v;
        }
        if let Some(v) = self.dashboard_overlay_mode {
            cfg.dashboard_overlay_mode = v;
        }
        if let Some(v) = self.dashboard_opacity {
            cfg.dashboard_opacity = v;
        }
        if let Some(v) = self.show_ingame_dock {
            cfg.show_ingame_dock = v;
        }
        if let Some(v) = self.instant_buyout_only {
            cfg.instant_buyout_only = v;
        }
        if let Some(v) = self.min_roll_ratio {
            cfg.min_roll_ratio = v;
        }
        if self.clear_poesessid == Some(true) {
            cfg.poesessid.clear();
        } else if let Some(s) = self.poesessid {
            let trimmed = s.trim();
            if !trimmed.is_empty() {
                cfg.poesessid = trimmed.to_string();
            }
        }
        if let Some(v) = self.account_name {
            cfg.account_name = v.trim().to_string();
        }
        if let Some(v) = self.character_level {
            cfg.character_level = v;
        }
        if let Some(v) = self.upgrade_budget {
            cfg.upgrade_budget = v;
        }
        if let Some(v) = self.upgrade_budget_currency {
            cfg.upgrade_budget_currency = v;
        }
        if let Some(v) = self.show_dashboard_on_start {
            cfg.show_dashboard_on_start = v;
        }
        if let Some(v) = self.auto_check_updates {
            cfg.auto_check_updates = v;
        }
        if let Some(v) = self.show_whats_new {
            cfg.show_whats_new = v;
        }
        if let Some(v) = self.last_seen_version {
            cfg.last_seen_version = v;
        }
        if let Some(v) = self.skipped_version {
            cfg.skipped_version = v;
        }
        if let Some(v) = self.stash_highlight_enabled {
            cfg.stash_highlight_enabled = v;
        }
        if let Some(v) = self.stash_highlight_grid {
            cfg.stash_highlight_grid = v;
        }
        if let Some(v) = self.stash_highlight_rect {
            cfg.stash_highlight_rect = v;
        }
        if let Some(v) = self.stash_heatmap_enabled {
            cfg.stash_heatmap_enabled = v;
        }
        if let Some(v) = self.alerts_enabled {
            cfg.alerts_enabled = v;
        }
        if let Some(v) = self.alerts_mid_exalted {
            cfg.alerts_mid_exalted = v;
        }
        if let Some(v) = self.alerts_high_divines {
            cfg.alerts_high_divines = v;
        }
        if let Some(v) = self.chat_macros_enabled {
            cfg.chat_macros_enabled = v;
        }
        if let Some(v) = self.client_log_path {
            cfg.client_log_path = v.trim().to_string();
        }
        if let Some(v) = self.active_build_preset {
            cfg.active_build_preset = v;
        }
        if let Some(v) = self.shop_max_sold_history {
            cfg.shop_max_sold_history = v;
        }
        if let Some(v) = self.session_hud_enabled {
            cfg.session_hud_enabled = v;
        }
        if let Some(v) = self.hud_show_chaos {
            cfg.hud_show_chaos = v;
        }
        if let Some(v) = self.hud_show_zone {
            cfg.hud_show_zone = v;
        }
        if let Some(v) = self.hud_show_deaths {
            cfg.hud_show_deaths = v;
        }
        if let Some(v) = self.hud_show_build {
            cfg.hud_show_build = v;
        }
        if let Some(v) = self.watcher_enabled {
            cfg.watcher_enabled = v;
        }
        if let Some(v) = self.watcher_interval_s {
            cfg.watcher_interval_s = v;
        }
        if let Some(v) = self.quick_replies {
            cfg.quick_replies = poe2_win::sanitize_quick_replies(&v);
        }
        if let Some(v) = self.ui_layout {
            cfg.ui_layout = v;
        }
        cfg.normalize();
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LiveHitRecord {
    pub watch_id: String,
    pub query_id: String,
    pub source: String,
    pub listing: TradeListing,
    pub alert_tier: Option<u8>,
    pub received_at: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PriceCheckResponse {
    pub context: PriceCheckContext,
    pub icon_url: String,
    pub trade_result: Option<TradeSearchResult>,
    pub grade: Option<ItemGradeResult>,
    pub equipped_slot: String,
}

pub struct AppState {
    pub config: RwLock<AppConfig>,
    pub config_path: PathBuf,
    pub hot_data_dir: PathBuf,
    pub cache_dir: PathBuf,
    pub resource_dir: Option<PathBuf>,
    pub session_path: PathBuf,
    pub updated_from: Option<String>,
    pub rates: RwLock<CurrencyRates>,
    pub economy_quotes: RwLock<Vec<EconomyQuote>>,
    pub economy_client: Arc<EconomyClient>,
    pub trade_client: Arc<Trade2Client>,
    pub stat_matcher: Arc<StatMatcher>,
    pub icon_resolver: Arc<BaseIconResolver>,
    pub live_ws: Arc<LiveWsManager>,
    pub live_hits: RwLock<Vec<LiveHitRecord>>,
    pub shop_watcher: Arc<RwLock<LiveSearchWatcher>>,
    pub equipped_store: Arc<Mutex<EquippedGearStore>>,
    pub shop_history: Arc<Mutex<ShopHistoryStore>>,
    pub build_store: Arc<Mutex<BuildProfileStore>>,
    pub session_tracker: Arc<Mutex<SessionTracker>>,
    pub last_shop_items: RwLock<Vec<ShopItemAudit>>,
    pub last_price_ctx: RwLock<Option<PriceCheckContext>>,
    pub last_price_response: RwLock<Option<PriceCheckResponse>>,
    pub last_item_preview: RwLock<Option<Value>>,
    pub item_preview_lock: Mutex<()>,
    pub item_preview_gen: AtomicU64,
    pub pending_dashboard_tab: RwLock<Option<usize>>,
    pub pending_modal: RwLock<Option<String>>,
    pub icon_http_client: reqwest::Client,
    pub hotkey_manager: std::sync::Mutex<Option<HotkeyManager>>,
    pub legacy_guard: std::sync::Mutex<Option<LegacyInstanceGuard>>,
    pub alert_gate: Mutex<AlertGate>,
    pub hot_data_updater: Arc<HotDataUpdater>,
    pub app_updater: Arc<AppUpdater>,
    pub latest_update_info: RwLock<Option<UpdateInfo>>,
    pub latest_data_update: RwLock<Option<DataUpdateInfo>>,
    pub update_install_busy: AtomicBool,
    pub update_cancel_flag: std::sync::Mutex<Option<Arc<AtomicBool>>>,
    pub drag_gen: AtomicU64,
    pub is_quitting: AtomicBool,
    pub shutdown_tx: watch::Sender<bool>,
}

impl fmt::Debug for AppState {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("AppState")
            .field("config_path", &self.config_path)
            .field("hot_data_dir", &self.hot_data_dir)
            .field("cache_dir", &self.cache_dir)
            .field("updated_from", &self.updated_from)
            .finish_non_exhaustive()
    }
}

fn unix_now_f64() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

pub fn build_hotkey_bindings(cfg: &AppConfig) -> Vec<HotkeyBinding> {
    let pairs = [
        (HotkeyId::PriceCheck, cfg.hotkey_price_check.as_str()),
        (HotkeyId::OpenTrade, cfg.hotkey_open_trade.as_str()),
        (HotkeyId::QuickSearch, cfg.hotkey_quick_search.as_str()),
        (
            HotkeyId::ToggleDashboard,
            cfg.hotkey_toggle_dashboard.as_str(),
        ),
        (HotkeyId::Hideout, cfg.hotkey_hideout.as_str()),
    ];
    let mut out = Vec::with_capacity(pairs.len());
    for (id, spec) in pairs {
        if let Some(binding) = HotkeyBinding::parse(id, spec) {
            out.push(binding);
        } else {
            warn!("Ignoring invalid hotkey binding for {:?}: {}", id, spec);
        }
    }
    out
}

impl AppState {
    pub fn init(
        updated_from: Option<String>,
        resource_dir: Option<PathBuf>,
        legacy_guard: Option<LegacyInstanceGuard>,
    ) -> Result<Self, String> {
        let config_dir = get_config_dir();
        let config_path = AppConfig::config_path();
        let cache_dir = get_cache_dir();
        let hot_data_dir = cache_dir.join("hot_data");
        let _ = std::fs::create_dir_all(&config_dir);
        let _ = std::fs::create_dir_all(&hot_data_dir);

        let cfg = AppConfig::load(Some(&config_path));
        poe2_core::i18n::set_language(&cfg.language);

        if let Some(ref res) = resource_dir {
            for candidate in [
                res.join("data"),
                res.join("shared").join("data"),
                res.join("_up_").join("shared").join("data"),
            ] {
                if candidate.is_dir() {
                    poe2_core::data_loader::set_resource_data_dir(candidate);
                    break;
                }
            }
        }

        let economy_client = Arc::new(
            EconomyClient::new(Some(cache_dir.clone()))
                .map_err(|e| format!("Failed to initialize EconomyClient: {e}"))?,
        );
        let trade_client = Arc::new(Trade2Client::new(cfg.poesessid.clone()));
        let stat_matcher = Arc::new(StatMatcher::with_dirs(
            Some(cache_dir.clone()),
            Some(hot_data_dir.clone()),
        ));
        let icon_resolver = Arc::new(BaseIconResolver::load(Some(&hot_data_dir)));
        let live_ws = Arc::new(LiveWsManager::new(
            (*trade_client).clone(),
            cfg.poesessid.clone(),
            CurrencyRates::default(),
        ));

        let mut watcher = LiveSearchWatcher::new(Some(config_dir.join("watcher_rules.json")));
        watcher.load();
        let shop_watcher = Arc::new(RwLock::new(watcher));

        let equipped_store = Arc::new(Mutex::new(EquippedGearStore::new(Some(
            config_dir.join("equipped_gear.json"),
        ))));
        let shop_history = Arc::new(Mutex::new(ShopHistoryStore::new(
            Some(config_dir.join("shop_snapshots.json")),
            cfg.shop_max_sold_history.max(50) as usize,
        )));
        let build_store = Arc::new(Mutex::new(BuildProfileStore::new(Some(
            config_dir.join("build_profile.json"),
        ))));

        let session_path = config_dir.join("session_snapshot.json");
        let mut tracker = SessionTracker::new();
        if let Some(prev) = load_snapshot(&session_path) {
            info!(
                "Loaded previous session snapshot ({} maps, {} deaths)",
                prev.maps_completed, prev.deaths
            );
        }
        tracker.start();
        let session_tracker = Arc::new(Mutex::new(tracker));

        let alert_policy = AlertRulePolicy {
            enabled: cfg.alerts_enabled,
            mid_ex: cfg.alerts_mid_exalted,
            high_div: cfg.alerts_high_divines,
            ..Default::default()
        };
        let alert_gate = Mutex::new(AlertGate::new(alert_policy));

        let hot_data_updater = Arc::new(
            HotDataUpdater::new(Some(hot_data_dir.clone()), Some(cache_dir.clone()), None)
                .map_err(|e| format!("Failed to initialize HotDataUpdater: {e}"))?,
        );
        let install_mode = std::env::current_exe()
            .map(|p| detect_install_mode(&p))
            .unwrap_or(poe2_updater::InstallMode::Portable);
        let app_updater = Arc::new(
            AppUpdater::new(Some(cache_dir.join("updates")), None, install_mode)
                .map_err(|e| format!("Failed to initialize AppUpdater: {e}"))?,
        );

        let (shutdown_tx, _) = watch::channel(false);

        Ok(Self {
            config: RwLock::new(cfg),
            config_path,
            hot_data_dir,
            cache_dir,
            resource_dir,
            session_path,
            updated_from,
            rates: RwLock::new(CurrencyRates::default()),
            economy_quotes: RwLock::new(Vec::new()),
            economy_client,
            trade_client,
            stat_matcher,
            icon_resolver,
            live_ws,
            live_hits: RwLock::new(Vec::new()),
            shop_watcher,
            equipped_store,
            shop_history,
            build_store,
            session_tracker,
            last_shop_items: RwLock::new(Vec::new()),
            last_price_ctx: RwLock::new(None),
            last_price_response: RwLock::new(None),
            last_item_preview: RwLock::new(None),
            item_preview_lock: Mutex::new(()),
            item_preview_gen: AtomicU64::new(0),
            pending_dashboard_tab: RwLock::new(None),
            pending_modal: RwLock::new(None),
            icon_http_client: crate::icon_protocol::build_icon_http_client(),
            hotkey_manager: std::sync::Mutex::new(None),
            legacy_guard: std::sync::Mutex::new(legacy_guard),
            alert_gate,
            hot_data_updater,
            app_updater,
            latest_update_info: RwLock::new(None),
            latest_data_update: RwLock::new(None),
            update_install_busy: AtomicBool::new(false),
            update_cancel_flag: std::sync::Mutex::new(None),
            drag_gen: AtomicU64::new(0),
            is_quitting: AtomicBool::new(false),
            shutdown_tx,
        })
    }

    pub async fn sync_credentials_and_policies(&self) {
        let (sess, enabled, mid_ex, high_div) = {
            let cfg = self.config.read().await;
            (
                cfg.poesessid.clone(),
                cfg.alerts_enabled,
                cfg.alerts_mid_exalted,
                cfg.alerts_high_divines,
            )
        };
        self.trade_client.set_poesessid(&sess);
        self.live_ws.set_poesessid(&sess);
        let mut gate = self.alert_gate.lock().await;
        gate.set_policy(AlertRulePolicy {
            enabled,
            mid_ex,
            high_div,
            ..Default::default()
        });
    }

    pub async fn resolve_active_league(&self, league_override: Option<&str>) -> String {
        let configured = match league_override {
            Some(l) if !l.trim().is_empty() => l.trim().to_string(),
            _ => self.config.read().await.league.clone(),
        };
        self.economy_client.resolve_league(&configured).await
    }

    pub async fn refresh_economy(
        &self,
        app: &AppHandle,
        force: bool,
        include_all: bool,
    ) -> Result<(String, CurrencyRates, usize), String> {
        let league = self.resolve_active_league(None).await;
        self.economy_client
            .ensure_loaded(&league, include_all, force)
            .await;
        let rates = self.economy_client.get_rates(&league).await;
        let quotes = self
            .economy_client
            .get_all_quotes(&league, include_all)
            .await;
        let count = quotes.len();
        {
            let mut r = self.rates.write().await;
            *r = rates.clone();
        }
        {
            let mut q = self.economy_quotes.write().await;
            *q = quotes;
        }
        self.live_ws.set_rates(rates.clone());
        {
            let mut tracker = self.session_tracker.lock().await;
            tracker.set_divine_rate(rates.exalted_per_divine);
        }
        let _ = app.emit(
            "market-refreshed",
            json!({
                "league": league,
                "quote_count": count,
                "exalted_per_divine": rates.exalted_per_divine,
                "exalted_per_chaos": rates.exalted_per_chaos,
                "fetched_at": rates.fetched_at,
            }),
        );
        Ok((league, rates, count))
    }

    pub async fn run_price_check(
        &self,
        raw_text: &str,
        run_trade: bool,
    ) -> Result<PriceCheckResponse, String> {
        let parsed = parse_item_text(raw_text).map_err(|e| e.to_string())?;
        let cfg = self.config.read().await.clone();
        let checker = PriceChecker::new(
            &cfg,
            &self.economy_client,
            &self.stat_matcher,
            &self.trade_client,
        );
        let ctx = checker.prepare_check_item(parsed).await;
        let icon_url = self.icon_resolver.resolve(&ctx.item);

        let trade_result = if run_trade && ctx.mode != "exchange" {
            let mut res = checker
                .run_trade_search(
                    &ctx,
                    &ctx.filter_rows,
                    false,
                    false,
                    cfg.instant_buyout_only,
                )
                .await;
            if let Some(err) = res.error.take() {
                res.error = Some(redact_secret(&err, &cfg.poesessid));
            }
            Some(res)
        } else {
            None
        };

        let equipped_map = {
            let store = self.equipped_store.lock().await;
            store.load_all()
        };
        let slot_titles: HashMap<String, String> = equipped_map
            .iter()
            .map(|(k, v)| (k.clone(), v.display_title()))
            .collect();
        let inferred_slot = poe2_analysis::infer_gear_slot(&ctx.item, Some(&slot_titles), 1);
        let equipped_item = equipped_map.get(&inferred_slot);
        let median_ex = trade_result
            .as_ref()
            .and_then(|t| t.median_exalted)
            .or_else(|| ctx.economy_quote.as_ref().map(|q| q.exalted_value));
        let grade = Some(grade_item(
            &ctx.item,
            &ctx.filter_rows,
            Some(&ctx.rates),
            median_ex,
            equipped_item,
            &inferred_slot,
        ));

        {
            let mut last = self.last_price_ctx.write().await;
            *last = Some(ctx.clone());
        }

        // Persist concise history entry (never contains POESESSID).
        {
            let mut entry = HashMap::new();
            entry.insert("title".into(), json!(ctx.item.display_title()));
            entry.insert("base_type".into(), json!(ctx.item.base_type));
            entry.insert("rarity".into(), json!(ctx.item.rarity));
            entry.insert("item_class".into(), json!(ctx.item.item_class));
            entry.insert("mode".into(), json!(ctx.mode));
            entry.insert("icon_url".into(), json!(icon_url));
            entry.insert("median_exalted".into(), json!(median_ex));
            entry.insert("timestamp".into(), json!(unix_now_f64()));

            let mut wcfg = self.config.write().await;
            wcfg.history.insert(0, entry);
            if wcfg.history.len() > MAX_HISTORY_ITEMS {
                wcfg.history.truncate(MAX_HISTORY_ITEMS);
            }
            let _ = wcfg.save(Some(&self.config_path));
        }

        let resp = PriceCheckResponse {
            context: ctx,
            icon_url,
            trade_result,
            grade,
            equipped_slot: inferred_slot,
        };
        *self.last_price_response.write().await = Some(resp.clone());
        Ok(resp)
    }

    pub async fn trigger_price_check_text(
        &self,
        app: &AppHandle,
        raw_text: &str,
    ) -> Result<PriceCheckResponse, String> {
        let resp = self.run_price_check(raw_text, false).await?;
        let _ = open_or_focus_window(app, "price-overlay");
        let _ = app.emit("price-check-result", &resp);
        Ok(resp)
    }

    pub async fn check_updates_and_emit(&self, app: &AppHandle, manual: bool) -> UpdateCheckResult {
        let skipped = self.config.read().await.skipped_version.clone();
        let res = self
            .app_updater
            .check_for_updates(poe2_core::APP_VERSION, manual, &skipped)
            .await;
        if let Some(ref info) = res.info {
            let mut latest = self.latest_update_info.write().await;
            *latest = Some(info.clone());
            if res.status == CheckStatus::UpdateAvailable {
                let _ = app.emit("update-available", info);
            }
        }
        let _ = app.emit("update-status", &res);
        res
    }

    pub async fn start_hotkeys(&self, app: AppHandle) -> Result<usize, String> {
        let bindings = {
            let cfg = self.config.read().await;
            build_hotkey_bindings(&cfg)
        };
        let count = bindings.len();
        let hwnds = collect_overlay_hwnds(&app);
        let (tx, rx) = mpsc::channel::<HotkeyId>();

        let new_mgr = HotkeyManager::start(bindings, hwnds, tx)
            .map_err(|e| format!("Failed to start HotkeyManager: {e}"))?;
        {
            let mut guard = self
                .hotkey_manager
                .lock()
                .map_err(|_| "hotkey_manager poisoned".to_string())?;
            if let Some(mut old) = guard.take() {
                old.stop();
            }
            *guard = Some(new_mgr);
        }

        // Dedicated lightweight bridge thread receives hotkey events until channel closes.
        std::thread::Builder::new()
            .name("poe2-hotkey-bridge".into())
            .spawn(move || {
                while let Ok(hk) = rx.recv() {
                    let hk_name = match hk {
                        HotkeyId::PriceCheck => "price_check",
                        HotkeyId::OpenTrade => "open_trade",
                        HotkeyId::QuickSearch => "quick_search",
                        HotkeyId::ToggleDashboard => "toggle_dashboard",
                        HotkeyId::Hideout => "hideout",
                    };
                    let _ = app.emit("hotkey-triggered", json!({ "hotkey": hk_name }));
                    match hk {
                        HotkeyId::ToggleDashboard => {
                            let _ = toggle_window(&app, "dashboard");
                        }
                        HotkeyId::QuickSearch => {
                            let _ = crate::windows::open_dashboard_modal(&app, "quick-search");
                        }
                        HotkeyId::PriceCheck | HotkeyId::OpenTrade => {
                            let app_h = app.clone();
                            let open_trade = hk == HotkeyId::OpenTrade;
                            tauri::async_runtime::spawn(async move {
                                let text = tokio::task::spawn_blocking(|| {
                                    let prior =
                                        read_clipboard_text().ok().flatten().unwrap_or_default();
                                    let seq_before = poe2_win::get_clipboard_sequence_number();
                                    let _guard = ClipboardGuard::save().ok();
                                    let mut changed = false;

                                    if send_copy_item_chord(true).is_ok() {
                                        for _ in 0..12 {
                                            std::thread::sleep(Duration::from_millis(15));
                                            if poe2_win::get_clipboard_sequence_number()
                                                != seq_before
                                            {
                                                changed = true;
                                                break;
                                            }
                                        }
                                    }

                                    if !changed && send_copy_item_chord(false).is_ok() {
                                        for _ in 0..11 {
                                            std::thread::sleep(Duration::from_millis(15));
                                            if poe2_win::get_clipboard_sequence_number()
                                                != seq_before
                                            {
                                                changed = true;
                                                break;
                                            }
                                        }
                                    }

                                    let captured =
                                        read_clipboard_text().ok().flatten().unwrap_or_default();
                                    if changed && !captured.trim().is_empty() {
                                        captured
                                    } else if parse_item_text(&prior).is_ok() {
                                        prior
                                    } else {
                                        captured
                                    }
                                })
                                .await
                                .unwrap_or_default();
                                if text.trim().is_empty() {
                                    return;
                                }
                                if let Some(state) = app_h.try_state::<AppState>() {
                                    if let Ok(resp) =
                                        state.trigger_price_check_text(&app_h, &text).await
                                    {
                                        if open_trade && !resp.context.trade_url.is_empty() {
                                            let _ = open_or_focus_window(&app_h, "price-overlay");
                                            let _ = app_h.emit(
                                                "open-trade-url",
                                                json!({ "url": resp.context.trade_url }),
                                            );
                                        }
                                    }
                                }
                            });
                        }
                        HotkeyId::Hideout => {
                            let app_h = app.clone();
                            tauri::async_runtime::spawn(async move {
                                let in_ho = if let Some(state) = app_h.try_state::<AppState>() {
                                    let tracker = state.session_tracker.lock().await;
                                    tracker.in_hideout()
                                } else {
                                    false
                                };
                                let _ = tokio::task::spawn_blocking(move || {
                                    let _ = send_hideout_or_return(in_ho);
                                })
                                .await;
                            });
                        }
                    }
                }
            })
            .map_err(|e| format!("Failed to spawn hotkey bridge thread: {e}"))?;

        Ok(count)
    }

    pub async fn reregister_hotkeys(&self, app: &AppHandle) -> Result<usize, String> {
        let bindings = {
            let cfg = self.config.read().await;
            build_hotkey_bindings(&cfg)
        };
        let count = bindings.len();
        let hwnds = collect_overlay_hwnds(app);
        let needs_start = {
            let guard = self
                .hotkey_manager
                .lock()
                .map_err(|_| "hotkey_manager poisoned".to_string())?;
            if let Some(mgr) = guard.as_ref() {
                mgr.set_allowlisted_hwnds(hwnds)
                    .map_err(|e| e.to_string())?;
                mgr.update_bindings(bindings).map_err(|e| e.to_string())?;
                false
            } else {
                true
            }
        };
        if needs_start {
            return self.start_hotkeys(app.clone()).await;
        }
        Ok(count)
    }

    pub fn start_background_tasks(&self, app: AppHandle) {
        // 1. Live WS event pump
        {
            let app_h = app.clone();
            let mut rx = self.live_ws.subscribe();
            let mut shutdown_rx = self.shutdown_tx.subscribe();
            tauri::async_runtime::spawn(async move {
                loop {
                    tokio::select! {
                        changed = shutdown_rx.changed() => {
                            if changed.is_err() || *shutdown_rx.borrow() {
                                break;
                            }
                        }
                        ev = rx.recv() => {
                            match ev {
                                Ok(event) => handle_live_ws_event(&app_h, event).await,
                                Err(tokio::sync::broadcast::error::RecvError::Lagged(n)) => {
                                    warn!("LiveWs event receiver lagged by {n} messages");
                                }
                                Err(tokio::sync::broadcast::error::RecvError::Closed) => break,
                            }
                        }
                    }
                }
            });
        }

        // 2. Client.txt telemetry & session HUD pump
        {
            let app_h = app.clone();
            let mut shutdown_rx = self.shutdown_tx.subscribe();
            tauri::async_runtime::spawn(async move {
                let mut tailer_opt: Option<ClientLogTailer> =
                    Some(ClientLogTailer::new(None, true));
                let mut last_configured_path = String::new();
                let mut tick_count: u64 = 0;
                let mut interval = tokio::time::interval(Duration::from_millis(1500));
                loop {
                    tokio::select! {
                        changed = shutdown_rx.changed() => {
                            if changed.is_err() || *shutdown_rx.borrow() {
                                break;
                            }
                        }
                        _ = interval.tick() => {
                            let Some(state) = app_h.try_state::<AppState>() else {
                                break;
                            };
                            let desired = state.config.read().await.client_log_path.clone();
                            let mut tailer = tailer_opt
                                .take()
                                .unwrap_or_else(|| ClientLogTailer::new(None, true));
                            if desired != last_configured_path || tailer.resolved_path().is_none() {
                                last_configured_path = desired.clone();
                                let resolved = find_poe2_client_log(&desired);
                                tailer.set_path(resolved, Some(true));
                            }
                            let events = tokio::task::spawn_blocking(move || {
                                let evs = tailer.poll();
                                (tailer, evs)
                            })
                            .await;
                            let Ok((returned_tailer, evs)) = events else {
                                continue;
                            };
                            tailer_opt = Some(returned_tailer);

                            let snapshot = {
                                let mut tracker = state.session_tracker.lock().await;
                                if !evs.is_empty() {
                                    tracker.ingest_events(&evs);
                                }
                                tracker.snapshot()
                            };
                            tick_count += 1;
                            if tick_count.is_multiple_of(20) {
                                let _ = save_snapshot(&snapshot, &state.session_path);
                            }
                            let _ = app_h.emit("session-tick", &snapshot);
                        }
                    }
                }
            });
        }

        // 3. Passive shop watcher pump (45-300s interval rules)
        {
            let app_h = app.clone();
            let mut shutdown_rx = self.shutdown_tx.subscribe();
            tauri::async_runtime::spawn(async move {
                let mut interval = tokio::time::interval(Duration::from_secs(5));
                loop {
                    tokio::select! {
                        changed = shutdown_rx.changed() => {
                            if changed.is_err() || *shutdown_rx.borrow() {
                                break;
                            }
                        }
                        _ = interval.tick() => {
                            let Some(state) = app_h.try_state::<AppState>() else {
                                break;
                            };
                            let (enabled, exclude_account) = {
                                let cfg = state.config.read().await;
                                (cfg.watcher_enabled, cfg.account_name.clone())
                            };
                            if !enabled {
                                continue;
                            }
                            let now = unix_now_f64();
                            let due: Vec<(String, String, Value, Option<f64>)> = {
                                let watcher = state.shop_watcher.read().await;
                                watcher
                                    .due_rules(now)
                                    .into_iter()
                                    .map(|r| {
                                        (
                                            r.rule_id.clone(),
                                            r.league.clone(),
                                            r.query_payload.clone(),
                                            r.max_price_ex,
                                        )
                                    })
                                    .collect()
                            };
                            if due.is_empty() {
                                continue;
                            }
                            let rates = state.rates.read().await.clone();
                            let mut any_hits = false;
                            for (rule_id, league, payload, _cap) in due {
                                let res = state
                                    .trade_client
                                    .poll_newest_listings(
                                        &league,
                                        &payload,
                                        &rates,
                                        10,
                                        &exclude_account,
                                    )
                                    .await;
                                let mut watcher = state.shop_watcher.write().await;
                                let added = watcher.record_poll_result(&rule_id, &res, now);
                                if !added.is_empty() {
                                    any_hits = true;
                                }
                                let _ = watcher.save();
                            }
                            if any_hits {
                                let hits = state.shop_watcher.read().await.hits().to_vec();
                                let _ = app_h.emit("shop-update", json!({ "hits": hits }));
                            }
                        }
                    }
                }
            });
        }

        // 4. Startup economy warm-up + optional auto update check
        {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                if let Some(state) = app_h.try_state::<AppState>() {
                    let _ = state.refresh_economy(&app_h, false, false).await;
                    let auto_check = state.config.read().await.auto_check_updates;
                    if auto_check {
                        let _ = state.check_updates_and_emit(&app_h, false).await;
                    }
                }
            });
        }
    }

    pub async fn shutdown(&self) {
        self.is_quitting
            .store(true, std::sync::atomic::Ordering::SeqCst);
        self.drag_gen
            .fetch_add(1, std::sync::atomic::Ordering::SeqCst);
        let _ = self.shutdown_tx.send(true);
        self.live_ws.stop_all().await;
        if let Ok(mut guard) = self.hotkey_manager.lock() {
            if let Some(mut mgr) = guard.take() {
                mgr.stop();
            }
        }
        {
            let mut tracker = self.session_tracker.lock().await;
            let _ = tracker.save(&self.session_path);
        }
        {
            let watcher = self.shop_watcher.read().await;
            let _ = watcher.save();
        }
        if let Ok(mut guard) = self.legacy_guard.lock() {
            let _ = guard.take();
        }
    }
}

async fn handle_live_ws_event(app: &AppHandle, event: LiveWsEvent) {
    let Some(state) = app.try_state::<AppState>() else {
        return;
    };
    let secret = state.config.read().await.poesessid.clone();

    match event {
        LiveWsEvent::NewListings {
            watch_id,
            query_id,
            listings,
            source,
        } => {
            let src_label = format!("{source:?}");
            let rates = state.rates.read().await.clone();
            let now_inst = Instant::now();
            let mut emitted_records = Vec::new();
            let mut max_tier: u8 = 0;

            for lst in listings {
                let tier = {
                    let mut gate = state.alert_gate.lock().await;
                    gate.evaluate_and_record(
                        &lst.listing_id,
                        lst.exalted_value,
                        Some(&rates),
                        now_inst,
                    )
                };
                if let Some(t) = tier {
                    max_tier = max_tier.max(t);
                }
                emitted_records.push(LiveHitRecord {
                    watch_id: watch_id.clone(),
                    query_id: query_id.clone(),
                    source: src_label.clone(),
                    listing: lst,
                    alert_tier: tier,
                    received_at: unix_now_f64(),
                });
            }

            if max_tier > 0 {
                let _ = play_alert_sound(None);
            }

            {
                let mut hits = state.live_hits.write().await;
                for rec in emitted_records.iter().rev() {
                    hits.insert(0, rec.clone());
                }
                if hits.len() > MAX_LIVE_HITS_BUFFER {
                    hits.truncate(MAX_LIVE_HITS_BUFFER);
                }
            }
            let _ = app.emit("live-hit", &emitted_records);
        }
        LiveWsEvent::Connected { watch_id } => {
            let _ = app.emit(
                "live-status",
                json!({ "watch_id": watch_id, "status": "connected" }),
            );
        }
        LiveWsEvent::Auth { watch_id, ok } => {
            let _ = app.emit(
                "live-status",
                json!({ "watch_id": watch_id, "status": "auth", "ok": ok }),
            );
        }
        LiveWsEvent::Disconnected { watch_id } => {
            let _ = app.emit(
                "live-status",
                json!({ "watch_id": watch_id, "status": "disconnected" }),
            );
        }
        LiveWsEvent::Gone { watch_id, gone_ids } => {
            let _ = app.emit(
                "live-status",
                json!({ "watch_id": watch_id, "status": "gone", "gone_ids": gone_ids }),
            );
        }
        LiveWsEvent::PollBaselineInitialized {
            watch_id,
            baseline_count,
            total,
        } => {
            let _ = app.emit(
                "live-status",
                json!({
                    "watch_id": watch_id,
                    "status": "baseline",
                    "baseline_count": baseline_count,
                    "total": total,
                }),
            );
        }
        LiveWsEvent::FetchError {
            watch_id,
            query_id,
            error,
            http_status,
        } => {
            let _ = app.emit(
                "live-status",
                json!({
                    "watch_id": watch_id,
                    "query_id": query_id,
                    "status": "fetch_error",
                    "error": redact_secret(&error, &secret),
                    "http_status": http_status,
                }),
            );
        }
        LiveWsEvent::Error {
            watch_id,
            message,
            http_status,
        } => {
            let _ = app.emit(
                "live-status",
                json!({
                    "watch_id": watch_id,
                    "status": "error",
                    "message": redact_secret(&message, &secret),
                    "http_status": http_status,
                }),
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn config_response_and_patch_never_leak_poesessid() {
        let mut cfg = AppConfig {
            poesessid: "ultra_secret_token_xyz".into(),
            ..Default::default()
        };

        let resp = ConfigResponse::from(&cfg);
        assert!(resp.poesessid_set);
        let serialized = serde_json::to_string(&resp).unwrap();
        assert!(!serialized.contains("ultra_secret_token_xyz"));
        assert!(!serialized.contains("\"poesessid\""));
        assert!(serialized.contains("\"poesessid_set\":true"));

        // Empty patch preserves existing secret.
        let patch = SaveConfigPatch {
            poesessid: Some("   ".into()),
            ..Default::default()
        };
        patch.apply_to(&mut cfg);
        assert_eq!(cfg.poesessid, "ultra_secret_token_xyz");

        // Non-empty patch updates secret and Debug redacts it.
        let update_patch = SaveConfigPatch {
            poesessid: Some("new_secret_token_abc".into()),
            ..Default::default()
        };
        let dbg = format!("{update_patch:?}");
        assert!(!dbg.contains("new_secret_token_abc"));
        assert!(dbg.contains("<REDACTED>"));
        update_patch.apply_to(&mut cfg);
        assert_eq!(cfg.poesessid, "new_secret_token_abc");

        // Redact helper strips accidental secret echo in errors.
        let err = redact_secret("HTTP 403 cookie=new_secret_token_abc", &cfg.poesessid);
        assert_eq!(err, "HTTP 403 cookie=<REDACTED>");

        // Explicit clear flag removes secret.
        let clear_patch = SaveConfigPatch {
            clear_poesessid: Some(true),
            ..Default::default()
        };
        clear_patch.apply_to(&mut cfg);
        assert!(cfg.poesessid.is_empty());
        assert!(!ConfigResponse::from(&cfg).poesessid_set);
    }
}

//! Full typed `#[tauri::command]` IPC surface covering all 11 Dashboard tabs and 7 windows.

use crate::state::{redact_secret, AppState, ConfigResponse, PriceCheckResponse, SaveConfigPatch};
use crate::tray::{retranslate_tray, sync_tray_dock_checked};
use crate::windows::{self, SavedWindowGeometry, ALL_WINDOW_LABELS};
use poe2_analysis::{
    aggregate_equipped_profile, analyze_item_for_craft, analyze_waystone_mods, assess_trial_item,
    build_craft_plan, build_filter_patch_block, build_reprice_ladder, build_stash_regex,
    compute_craft_ev_options, compute_patch_stats, compute_profit_ledger,
    evaluate_item_against_build, grade_waystone_or_tablet, import_build_file, import_pob2_code,
    patch_filter_file, patch_filter_file_in_place, strip_patch_block, summarize_triage,
    triage_dump_items, AscendancyFinder, AscendancySearchOptions, AscendancySearchResult,
    AscendancyStage, BuildEvalResult, BuildPreset, BuildProfile, CraftEVOption, CraftItemAnalysis,
    CraftPlanResult, PatchStats, PriceChecker, ProfitLedger, RelicTarget, RepriceRecommendation,
    ShopTracker, SoldShopEvent, StashRegexResult, TriageResult, TriageSummary, TrialAssessment,
    UpgradeFinder, WaystoneBadge, WaystoneGradeResult, ASCENDANCY_PRESETS, ASCENDANCY_STAGES,
    BUILD_PRESETS, PRESET_ORDER, RELIC_TARGETS,
};
use poe2_core::changelog::{load_changelog, ChangelogEntry};
use poe2_core::cheatsheets::load_cheatsheets;
use poe2_core::config::normalize_language_code;
use poe2_core::data_loader::atomic_write_text;
use poe2_core::i18n::{catalog_for, get_language, set_language as set_core_language};
use poe2_core::models::{
    CurrencyRates, EconomyQuote, ParsedItem, PriceCheckContext, ShopScanResult, TradeActionResult,
    TradeFilterRow, TradeListing, TradeSearchResult, UniqueStatOption, UpgradeSearchOptions,
    UpgradeSearchResult,
};
use poe2_economy::{
    best_conversion_route, compute_flip_radar, compute_manual_ange_flip, ConversionRoute,
    FlipOpportunity, LeagueInfo, ManualFlipResult,
};
use poe2_matcher::{
    build_live_search_payload, extract_unique_stat_options, get_smart_presets,
    LiveSearchFilterSpec, SmartPresetChip, StatCatalogEntry,
};
use poe2_parser::parse_item_text as parse_item_text_core;
use poe2_telemetry::{
    detect_client_log_paths, get_current_zone_status, SessionSnapshot, ZoneStatus,
};
use poe2_trade::{LiveWatchSpec, LiveWatchState, WatchHit, WatchRule};
use poe2_updater::{
    AssetKind, CheckStatus, HotDataStatus, InstallMode, UpdateCheckResult, UpdaterError,
};
use poe2_win::geometry::{cell_to_pixel_rect, Rect, StashGridConfig};
use poe2_win::{
    get_foreground_window_info, play_alert_sound, sanitize_chat_message, send_hideout_or_return,
    send_poe2_chat_command, validate_quick_reply_preset, ForegroundWindowInfo, IS_WINDOWS,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, HashMap};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, State};
use tauri_plugin_clipboard_manager::ClipboardExt;
use tauri_plugin_opener::OpenerExt;

// ---------------------------------------------------------------------------
// App / Config / Windows / i18n / Changelog
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Serialize)]
pub struct AppInfo {
    pub name: &'static str,
    pub version: &'static str,
    pub platform: &'static str,
    pub is_windows: bool,
    pub updated_from: Option<String>,
    pub language: String,
    pub window_labels: Vec<&'static str>,
}

#[tauri::command]
pub fn get_app_info(state: State<'_, AppState>) -> AppInfo {
    AppInfo {
        name: poe2_core::APP_NAME,
        version: poe2_core::APP_VERSION,
        platform: std::env::consts::OS,
        is_windows: IS_WINDOWS,
        updated_from: state.updated_from.clone(),
        language: get_language().to_string(),
        window_labels: ALL_WINDOW_LABELS.to_vec(),
    }
}

#[tauri::command]
pub async fn get_config(state: State<'_, AppState>) -> Result<ConfigResponse, String> {
    let cfg = state.config.read().await;
    Ok(ConfigResponse::from(&*cfg))
}

#[tauri::command]
pub async fn save_config(
    app: AppHandle,
    state: State<'_, AppState>,
    patch: SaveConfigPatch,
) -> Result<ConfigResponse, String> {
    let show_dock_patch = patch.show_ingame_dock;
    let (resp, lang, dash_hk, show_dock, dash_overlay_mode) = {
        let mut cfg = state.config.write().await;
        patch.apply_to(&mut cfg);
        cfg.save(Some(&state.config_path))
            .map_err(|e| e.to_string())?;
        (
            ConfigResponse::from(&*cfg),
            cfg.language.clone(),
            cfg.hotkey_toggle_dashboard.clone(),
            cfg.show_ingame_dock,
            cfg.dashboard_overlay_mode,
        )
    };
    set_core_language(&lang);
    retranslate_tray(&app, &lang, &dash_hk);
    sync_tray_dock_checked(&app, show_dock);
    state.sync_credentials_and_policies().await;
    windows::sync_dashboard_overlay_mode(&app, dash_overlay_mode);
    if let Some(should_show) = show_dock_patch {
        if should_show {
            let _ = windows::open_or_focus_window(&app, "ingame-dock");
        } else {
            let _ = windows::hide_window(&app, "ingame-dock");
        }
    }
    let _ = app.emit("config-updated", &resp);
    Ok(resp)
}

#[tauri::command]
pub async fn set_language(
    app: AppHandle,
    state: State<'_, AppState>,
    lang: String,
) -> Result<String, String> {
    let norm = normalize_language_code(&lang).to_string();
    let dash_hk = {
        let mut cfg = state.config.write().await;
        cfg.language = norm.clone();
        cfg.save(Some(&state.config_path))
            .map_err(|e| e.to_string())?;
        cfg.hotkey_toggle_dashboard.clone()
    };
    set_core_language(&norm);
    retranslate_tray(&app, &norm, &dash_hk);
    let _ = app.emit("language-changed", json!({ "language": norm }));
    Ok(norm)
}

#[tauri::command]
pub fn get_locale_catalog(lang: String) -> HashMap<String, String> {
    catalog_for(&lang).clone()
}

#[tauri::command]
pub fn get_changelog() -> Vec<ChangelogEntry> {
    load_changelog()
}

#[tauri::command]
pub fn get_cheatsheets(state: State<'_, AppState>) -> Value {
    load_cheatsheets(Some(&state.hot_data_dir))
}

#[tauri::command]
pub async fn open_window(app: AppHandle, label: String) -> Result<(), String> {
    windows::open_or_focus_window(&app, &label).map(|_| ())
}

const DASHBOARD_TAB_IDS: [&str; 11] = [
    "market",
    "shop",
    "upgrade",
    "craft",
    "regex",
    "session",
    "build",
    "ascendancy",
    "test",
    "history",
    "settings",
];

#[derive(Debug, Clone, Serialize)]
pub struct PendingUiActions {
    pub tab: Option<usize>,
    pub modal: Option<String>,
}

#[tauri::command]
pub async fn open_dashboard_tab(
    app: AppHandle,
    state: State<'_, AppState>,
    tab_index: usize,
) -> Result<(), String> {
    let clamped = tab_index.min(DASHBOARD_TAB_IDS.len() - 1);
    *state.pending_dashboard_tab.write().await = Some(clamped);
    windows::show_dashboard_tab(&app, clamped, DASHBOARD_TAB_IDS[clamped])
}

#[tauri::command]
pub async fn consume_pending_ui_actions(
    state: State<'_, AppState>,
) -> Result<PendingUiActions, String> {
    let tab = state.pending_dashboard_tab.write().await.take();
    let modal = state.pending_modal.write().await.take();
    Ok(PendingUiActions { tab, modal })
}

#[tauri::command]
pub async fn hide_window(app: AppHandle, label: String) -> Result<(), String> {
    windows::hide_window(&app, &label)
}

#[tauri::command]
pub async fn toggle_window(app: AppHandle, label: String) -> Result<bool, String> {
    windows::toggle_window(&app, &label)
}

#[tauri::command]
pub async fn resize_window(
    app: AppHandle,
    label: String,
    width: f64,
    height: f64,
) -> Result<(), String> {
    windows::resize_window(&app, &label, width, height)
}

#[tauri::command]
pub async fn begin_window_drag(
    app: AppHandle,
    state: State<'_, AppState>,
    label: String,
) -> Result<bool, String> {
    windows::begin_window_drag(&app, &state, &label).await
}

#[tauri::command]
pub async fn end_window_drag(state: State<'_, AppState>) -> Result<(), String> {
    windows::end_window_drag(&state);
    Ok(())
}

async fn hide_item_preview_locked(app: &AppHandle, state: &AppState) {
    *state.last_item_preview.write().await = None;
    let _ = windows::hide_window(app, "item-preview");
    let _ = app.emit(
        "item-preview-update",
        json!({ "item": null, "visible": false }),
    );
}

#[tauri::command]
pub async fn show_item_preview(
    app: AppHandle,
    state: State<'_, AppState>,
    payload: Value,
) -> Result<(), String> {
    let gen = state.item_preview_gen.fetch_add(1, Ordering::SeqCst) + 1;
    let _guard = state.item_preview_lock.lock().await;
    if state.item_preview_gen.load(Ordering::SeqCst) != gen {
        return Ok(());
    }
    let visible = payload
        .get("visible")
        .and_then(Value::as_bool)
        .unwrap_or(true);
    let has_item = payload.get("item").is_some_and(|v| !v.is_null());
    if !visible || !has_item {
        hide_item_preview_locked(&app, &state).await;
        return Ok(());
    }
    let anchor_x = payload
        .get("anchor_x")
        .and_then(Value::as_i64)
        .map(|v| v as i32);
    let anchor_y = payload
        .get("anchor_y")
        .and_then(Value::as_i64)
        .map(|v| v as i32);
    *state.last_item_preview.write().await = Some(payload.clone());
    let win = windows::show_item_preview_window(&app, anchor_x, anchor_y)?;
    if state.item_preview_gen.load(Ordering::SeqCst) != gen {
        let _ = windows::hide_window(&app, "item-preview");
        return Ok(());
    }
    let _ = win.emit("item-preview-update", &payload);
    let _ = app.emit("item-preview-update", &payload);
    Ok(())
}

#[tauri::command]
pub async fn hide_item_preview(app: AppHandle, state: State<'_, AppState>) -> Result<(), String> {
    let gen = state.item_preview_gen.fetch_add(1, Ordering::SeqCst) + 1;
    let _guard = state.item_preview_lock.lock().await;
    if state.item_preview_gen.load(Ordering::SeqCst) != gen {
        return Ok(());
    }
    hide_item_preview_locked(&app, &state).await;
    Ok(())
}

#[tauri::command]
pub async fn get_last_item_preview(state: State<'_, AppState>) -> Result<Option<Value>, String> {
    Ok(state.last_item_preview.read().await.clone())
}

#[tauri::command]
pub async fn get_last_price_check(
    state: State<'_, AppState>,
) -> Result<Option<PriceCheckResponse>, String> {
    Ok(state.last_price_response.read().await.clone())
}

#[tauri::command]
pub async fn set_click_through(app: AppHandle, label: String, enabled: bool) -> Result<(), String> {
    windows::set_window_click_through(&app, &label, enabled)
}

#[tauri::command]
pub async fn set_always_on_top(app: AppHandle, label: String, enabled: bool) -> Result<(), String> {
    windows::set_window_always_on_top(&app, &label, enabled)
}

#[tauri::command]
pub async fn persist_window_geometry(
    app: AppHandle,
    label: String,
) -> Result<Option<SavedWindowGeometry>, String> {
    windows::persist_window_geometry(&app, &label).await
}

#[tauri::command]
pub async fn reset_ui_layout(app: AppHandle) -> Result<(), String> {
    windows::reset_ui_layout(&app).await
}

#[tauri::command]
pub fn open_external_url(app: AppHandle, url: String) -> Result<(), String> {
    let trimmed = url.trim();
    if trimmed.is_empty() || trimmed.chars().any(|c| c.is_control()) {
        return Err("Invalid URL".into());
    }
    let parsed = url::Url::parse(trimmed).map_err(|_| "Invalid URL format".to_string())?;
    match parsed.scheme() {
        "http" | "https" => app
            .opener()
            .open_url(parsed.as_str(), None::<&str>)
            .map_err(|e| e.to_string()),
        _ => Err("Only http:// and https:// URLs are allowed".into()),
    }
}

// ---------------------------------------------------------------------------
// Hotkeys / Win32 / Chat
// ---------------------------------------------------------------------------

fn format_win_input_err(err: poe2_win::WinError) -> String {
    match err {
        poe2_win::WinError::ElevationMismatch => poe2_core::i18n::t("dock.err.admin"),
        other => other.to_string(),
    }
}

#[tauri::command]
pub async fn reregister_hotkeys(
    app: AppHandle,
    state: State<'_, AppState>,
) -> Result<usize, String> {
    state.reregister_hotkeys(&app).await
}

#[tauri::command]
pub fn get_foreground_info() -> ForegroundWindowInfo {
    get_foreground_window_info()
}

#[tauri::command]
pub async fn send_chat_command(command: String) -> Result<(), String> {
    let clean = sanitize_chat_message(&command);
    if clean.is_empty() {
        return Err("Empty chat command".into());
    }
    tokio::task::spawn_blocking(move || {
        poe2_win::focus_poe2_window().map_err(format_win_input_err)?;
        send_poe2_chat_command(&clean).map_err(format_win_input_err)
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn send_hideout_action(
    state: State<'_, AppState>,
    in_hideout: Option<bool>,
) -> Result<(), String> {
    let is_ho = match in_hideout {
        Some(v) => v,
        None => state.session_tracker.lock().await.in_hideout(),
    };
    tokio::task::spawn_blocking(move || {
        poe2_win::focus_poe2_window().map_err(format_win_input_err)?;
        send_hideout_or_return(is_ho).map_err(format_win_input_err)
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn send_quick_reply(text: String) -> Result<(), String> {
    let valid =
        validate_quick_reply_preset(&text).ok_or_else(|| "Invalid quick reply text".to_string())?;
    tokio::task::spawn_blocking(move || {
        poe2_win::focus_poe2_window().map_err(format_win_input_err)?;
        send_poe2_chat_command(&valid).map_err(format_win_input_err)
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
pub fn copy_text(app: AppHandle, text: String) -> Result<(), String> {
    app.clipboard().write_text(text).map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn play_alert_chime(wav_path: Option<String>) -> Result<(), String> {
    let path_opt = wav_path.map(PathBuf::from);
    tokio::task::spawn_blocking(move || {
        play_alert_sound(path_opt.as_deref()).map_err(|e| e.to_string())
    })
    .await
    .map_err(|e| e.to_string())?
}

// ---------------------------------------------------------------------------
// Parse / Price Check / Trade / History
// ---------------------------------------------------------------------------

#[tauri::command]
pub fn parse_item_text(raw_text: String) -> Result<ParsedItem, String> {
    parse_item_text_core(&raw_text).map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn price_check_text(
    state: State<'_, AppState>,
    raw_text: String,
    run_trade: Option<bool>,
) -> Result<PriceCheckResponse, String> {
    state
        .run_price_check(&raw_text, run_trade.unwrap_or(false))
        .await
}

#[tauri::command]
pub async fn search_trade_context(
    state: State<'_, AppState>,
    context: PriceCheckContext,
    filter_rows: Vec<TradeFilterRow>,
    use_base_type: bool,
    match_all: bool,
    instant_only: bool,
) -> Result<TradeSearchResult, String> {
    let cfg = state.config.read().await.clone();
    let checker = PriceChecker::new(
        &cfg,
        &state.economy_client,
        &state.stat_matcher,
        &state.trade_client,
    );
    let mut res = checker
        .run_trade_search(
            &context,
            &filter_rows,
            use_base_type,
            match_all,
            instant_only,
        )
        .await;
    if let Some(err) = res.error.take() {
        res.error = Some(redact_secret(&err, &cfg.poesessid));
    }
    Ok(res)
}

#[tauri::command]
pub async fn trade_whisper(
    state: State<'_, AppState>,
    mut listing: TradeListing,
) -> Result<TradeActionResult, String> {
    let sess = state.config.read().await.poesessid.clone();
    state.trade_client.set_poesessid(&sess);
    let mut res = state.trade_client.whisper(&mut listing).await;
    res.message = redact_secret(&res.message, &sess);
    Ok(res)
}

#[tauri::command]
pub async fn trade_travel_hideout(
    state: State<'_, AppState>,
    mut listing: TradeListing,
) -> Result<TradeActionResult, String> {
    let sess = state.config.read().await.poesessid.clone();
    state.trade_client.set_poesessid(&sess);
    let mut res = state.trade_client.travel_to_hideout(&mut listing).await;
    res.message = redact_secret(&res.message, &sess);
    Ok(res)
}

#[tauri::command]
pub async fn get_history(
    state: State<'_, AppState>,
) -> Result<Vec<HashMap<String, Value>>, String> {
    Ok(state.config.read().await.history.clone())
}

#[tauri::command]
pub async fn clear_history(state: State<'_, AppState>) -> Result<(), String> {
    let mut cfg = state.config.write().await;
    cfg.history.clear();
    cfg.save(Some(&state.config_path))
        .map_err(|e| e.to_string())?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Economy / Unique Stats / Exchange / Flip Radar / Stat Catalog
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn fetch_leagues(
    state: State<'_, AppState>,
    force_refresh: Option<bool>,
) -> Result<Vec<LeagueInfo>, String> {
    Ok(state
        .economy_client
        .get_leagues(force_refresh.unwrap_or(false))
        .await)
}

#[tauri::command]
pub async fn fetch_currency_rates(
    state: State<'_, AppState>,
    league: Option<String>,
    force_refresh: Option<bool>,
) -> Result<CurrencyRates, String> {
    let resolved = state.resolve_active_league(league.as_deref()).await;
    state
        .economy_client
        .ensure_loaded(&resolved, false, force_refresh.unwrap_or(false))
        .await;
    let rates = state.economy_client.get_rates(&resolved).await;
    *state.rates.write().await = rates.clone();
    state.live_ws.set_rates(rates.clone());
    Ok(rates)
}

#[tauri::command]
pub async fn fetch_economy_quotes(
    state: State<'_, AppState>,
    league: Option<String>,
    include_all: Option<bool>,
    force_refresh: Option<bool>,
) -> Result<Vec<EconomyQuote>, String> {
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let all = include_all.unwrap_or(false);
    state
        .economy_client
        .ensure_loaded(&resolved, all, force_refresh.unwrap_or(false))
        .await;
    let quotes = state.economy_client.get_all_quotes(&resolved, all).await;
    *state.economy_quotes.write().await = quotes.clone();
    Ok(quotes)
}

#[tauri::command]
pub async fn search_economy_items(
    state: State<'_, AppState>,
    query: String,
    category: Option<String>,
    league: Option<String>,
    include_all: Option<bool>,
) -> Result<Vec<EconomyQuote>, String> {
    let resolved = state.resolve_active_league(league.as_deref()).await;
    Ok(state
        .economy_client
        .search_market(
            &resolved,
            &query,
            category.as_deref(),
            include_all.unwrap_or(false),
        )
        .await)
}

#[tauri::command]
pub fn get_unique_stat_options(
    state: State<'_, AppState>,
    unique_name: String,
    listings: Option<Vec<TradeListing>>,
) -> Vec<UniqueStatOption> {
    let list = listings.unwrap_or_default();
    extract_unique_stat_options(&unique_name, &list, &state.stat_matcher, None, true)
}

#[tauri::command]
pub async fn compute_exchange_route(
    state: State<'_, AppState>,
    amount: f64,
    from_currency: String,
    to_currency: String,
) -> Result<Vec<ConversionRoute>, String> {
    let rates = state.rates.read().await.clone();
    let quotes = state.economy_quotes.read().await.clone();
    Ok(best_conversion_route(
        amount,
        &from_currency,
        &to_currency,
        &rates,
        Some(&quotes),
    ))
}

#[tauri::command]
pub async fn get_flip_radar(
    state: State<'_, AppState>,
    top_n: Option<usize>,
) -> Result<Vec<FlipOpportunity>, String> {
    let rates = state.rates.read().await.clone();
    let quotes = state.economy_quotes.read().await.clone();
    Ok(compute_flip_radar(
        &quotes,
        Some(&rates),
        top_n.unwrap_or(20),
    ))
}

#[tauri::command]
pub fn compute_manual_flip(
    buy_price_ex: f64,
    sell_price_ex: f64,
    quantity: f64,
    gold_fee_per_trade: i64,
) -> ManualFlipResult {
    compute_manual_ange_flip(buy_price_ex, sell_price_ex, quantity, gold_fee_per_trade)
}

#[tauri::command]
pub fn search_stat_catalog(
    state: State<'_, AppState>,
    item_class: String,
    query: Option<String>,
    limit: Option<usize>,
) -> Vec<StatCatalogEntry> {
    let q = query.unwrap_or_default().trim().to_lowercase();
    let max_n = limit.unwrap_or(50).min(200);
    state
        .stat_matcher
        .catalog_entries_for_class(&item_class)
        .into_iter()
        .filter(|e| {
            q.is_empty()
                || e.display.to_lowercase().contains(&q)
                || e.ref_text.to_lowercase().contains(&q)
                || e.search_text.to_lowercase().contains(&q)
                || e.stat_id.to_lowercase().contains(&q)
        })
        .take(max_n)
        .collect()
}

#[tauri::command]
pub fn get_search_presets(
    item_class: String,
    rarity: String,
    unique_name: Option<String>,
) -> Vec<SmartPresetChip> {
    get_smart_presets(&item_class, &rarity, unique_name.as_deref().unwrap_or(""))
}

// ---------------------------------------------------------------------------
// Live Search WS & Multi-Watch
// ---------------------------------------------------------------------------

#[derive(Debug, Deserialize)]
pub struct StartWatchRequest {
    pub watch_id: String,
    pub label: Option<String>,
    pub league: Option<String>,
    pub payload: Value,
    pub hide_above_cap: Option<bool>,
}

#[tauri::command]
pub async fn live_start_watch(
    state: State<'_, AppState>,
    req: StartWatchRequest,
) -> Result<String, String> {
    let (sess, exclude_account) = {
        let cfg = state.config.read().await;
        (cfg.poesessid.clone(), cfg.account_name.clone())
    };
    state.trade_client.set_poesessid(&sess);
    state.live_ws.set_poesessid(&sess);

    let league = state.resolve_active_league(req.league.as_deref()).await;
    let rates = state.rates.read().await.clone();
    state.live_ws.set_rates(rates.clone());

    let (query_id, _url, search_err) = state
        .trade_client
        .create_trade_search(&league, &req.payload, true)
        .await;
    if !search_err.is_empty() || query_id.is_empty() {
        let msg = if search_err.is_empty() {
            "Failed to create live trade search query".to_string()
        } else {
            redact_secret(&search_err, &sess)
        };
        return Err(msg);
    }

    let mut spec = LiveWatchSpec::from_payload(
        req.watch_id.clone(),
        league,
        query_id,
        req.payload,
        Some(&rates),
        req.hide_above_cap.unwrap_or(false),
    );
    spec.label = req.label.unwrap_or_else(|| req.watch_id.clone());
    spec.exclude_account = exclude_account;

    let id = state.live_ws.add_or_update_watch(spec, false).await;
    state
        .live_ws
        .start_watch(&id)
        .await
        .map_err(|e| redact_secret(&e, &sess))?;
    Ok(id)
}

#[tauri::command]
pub async fn live_stop_watch(state: State<'_, AppState>, watch_id: String) -> Result<(), String> {
    state.live_ws.stop_watch(&watch_id).await;
    Ok(())
}

#[tauri::command]
pub async fn live_stop_all(state: State<'_, AppState>) -> Result<(), String> {
    state.live_ws.stop_all().await;
    Ok(())
}

#[tauri::command]
pub async fn live_list_watches(state: State<'_, AppState>) -> Result<Vec<LiveWatchState>, String> {
    Ok(state.live_ws.all_watch_states().await)
}

#[tauri::command]
pub fn live_build_query(state: State<'_, AppState>, spec: LiveSearchFilterSpec) -> Value {
    build_live_search_payload(&spec, Some(&state.stat_matcher))
}

#[tauri::command]
pub async fn live_clear_hits(
    state: State<'_, AppState>,
    scope: Option<String>,
) -> Result<(), String> {
    match scope.as_deref().unwrap_or("all") {
        "live" => {
            state.live_hits.write().await.clear();
        }
        "watcher" => {
            let mut watcher = state.shop_watcher.write().await;
            watcher.clear_hits();
            let _ = watcher.save();
        }
        _ => {
            state.live_hits.write().await.clear();
            let mut watcher = state.shop_watcher.write().await;
            watcher.clear_hits();
            let _ = watcher.save();
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// My Shop / Ledger / Reprice / Watcher / Dump Triage
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn shop_scan(
    state: State<'_, AppState>,
    account_name: Option<String>,
    league: Option<String>,
    max_items: Option<usize>,
) -> Result<ShopScanResult, String> {
    let cfg = state.config.read().await.clone();
    let acct = account_name
        .filter(|s| !s.trim().is_empty())
        .unwrap_or_else(|| cfg.account_name.clone());
    let snap_path = { state.shop_history.lock().await.path.clone() };
    let tracker = ShopTracker::new(
        &cfg,
        &state.economy_client,
        &state.stat_matcher,
        &state.trade_client,
        Some(snap_path),
        cfg.shop_max_sold_history.max(50) as usize,
    );
    let mut res = tracker
        .scan_shop(&acct, league.as_deref(), max_items.unwrap_or(50))
        .await;
    if let Some(err) = res.error.take() {
        res.error = Some(redact_secret(&err, &cfg.poesessid));
    }
    *state.last_shop_items.write().await = res.items.clone();
    Ok(res)
}

#[tauri::command]
pub async fn shop_get_history(
    state: State<'_, AppState>,
    account_name: Option<String>,
    league: Option<String>,
) -> Result<Vec<SoldShopEvent>, String> {
    let cfg = state.config.read().await.clone();
    let acct = account_name
        .filter(|s| !s.trim().is_empty())
        .unwrap_or_else(|| cfg.account_name.clone());
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let store = state.shop_history.lock().await;
    Ok(store.load_sold_events(&resolved, &acct))
}

#[tauri::command]
pub async fn shop_set_craft_cost(
    state: State<'_, AppState>,
    league: Option<String>,
    account_name: Option<String>,
    listing_id: String,
    cost_ex: Option<f64>,
) -> Result<bool, String> {
    let cfg = state.config.read().await.clone();
    let acct = account_name
        .filter(|s| !s.trim().is_empty())
        .unwrap_or_else(|| cfg.account_name.clone());
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let store = state.shop_history.lock().await;
    Ok(store.update_sale_craft_cost(&resolved, &acct, &listing_id, cost_ex))
}

#[tauri::command]
pub async fn shop_get_profit_ledger(
    state: State<'_, AppState>,
    account_name: Option<String>,
    league: Option<String>,
) -> Result<ProfitLedger, String> {
    let cfg = state.config.read().await.clone();
    let acct = account_name
        .filter(|s| !s.trim().is_empty())
        .unwrap_or_else(|| cfg.account_name.clone());
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let rates = state.rates.read().await.clone();
    let events = state
        .shop_history
        .lock()
        .await
        .load_sold_events(&resolved, &acct);
    Ok(compute_profit_ledger(&events, Some(&rates), None))
}

#[tauri::command]
pub async fn shop_get_reprice_ladder(
    state: State<'_, AppState>,
) -> Result<BTreeMap<String, RepriceRecommendation>, String> {
    let items = state.last_shop_items.read().await.clone();
    Ok(build_reprice_ladder(&items))
}

#[derive(Debug, Serialize)]
pub struct WatcherStateResponse {
    pub enabled: bool,
    pub interval_s: i32,
    pub rules: Vec<WatchRule>,
    pub hits: Vec<WatchHit>,
}

#[tauri::command]
pub async fn watcher_list_rules(
    state: State<'_, AppState>,
) -> Result<WatcherStateResponse, String> {
    let (enabled, interval_s) = {
        let cfg = state.config.read().await;
        (cfg.watcher_enabled, cfg.watcher_interval_s)
    };
    let watcher = state.shop_watcher.read().await;
    Ok(WatcherStateResponse {
        enabled,
        interval_s,
        rules: watcher.rules().into_iter().cloned().collect(),
        hits: watcher.hits().to_vec(),
    })
}

#[tauri::command]
pub async fn watcher_save_rule(
    state: State<'_, AppState>,
    rule: WatchRule,
) -> Result<WatchRule, String> {
    let mut watcher = state.shop_watcher.write().await;
    let saved = watcher.add_rule(rule).clone();
    watcher.save().map_err(|e| e.to_string())?;
    Ok(saved)
}

#[tauri::command]
pub async fn watcher_delete_rule(
    state: State<'_, AppState>,
    rule_id: String,
) -> Result<bool, String> {
    let mut watcher = state.shop_watcher.write().await;
    let removed = watcher.remove_rule(&rule_id);
    watcher.save().map_err(|e| e.to_string())?;
    Ok(removed)
}

#[tauri::command]
pub async fn watcher_toggle(state: State<'_, AppState>, enabled: bool) -> Result<bool, String> {
    let mut cfg = state.config.write().await;
    cfg.watcher_enabled = enabled;
    cfg.save(Some(&state.config_path))
        .map_err(|e| e.to_string())?;
    Ok(enabled)
}

#[tauri::command]
pub async fn watcher_set_interval(
    state: State<'_, AppState>,
    interval_s: i32,
) -> Result<i32, String> {
    let mut cfg = state.config.write().await;
    cfg.watcher_interval_s = interval_s;
    cfg.save(Some(&state.config_path))
        .map_err(|e| e.to_string())?;
    Ok(cfg.watcher_interval_s)
}

#[derive(Debug, Serialize)]
pub struct TriageDumpResponse {
    pub results: Vec<TriageResult>,
    pub summary: TriageSummary,
}

#[tauri::command]
pub async fn triage_dump(
    state: State<'_, AppState>,
    gold_min_ex: Option<f64>,
    blue_min_ex: Option<f64>,
) -> Result<TriageDumpResponse, String> {
    let audits = state.last_shop_items.read().await.clone();
    let results = triage_dump_items(
        &audits,
        gold_min_ex.unwrap_or(50.0),
        blue_min_ex.unwrap_or(10.0),
    );
    let summary = summarize_triage(&results);
    Ok(TriageDumpResponse { results, summary })
}

// ---------------------------------------------------------------------------
// Equipped Gear / Upgrades / Custom Search
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn equipped_list(
    state: State<'_, AppState>,
) -> Result<Vec<(String, ParsedItem)>, String> {
    Ok(state.equipped_store.lock().await.load_all_ordered())
}

#[tauri::command]
pub async fn equipped_set(
    state: State<'_, AppState>,
    raw_text: String,
    slot: Option<String>,
    preferred_weapon_set: Option<i32>,
) -> Result<(String, ParsedItem), String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    let saved_slot = state
        .equipped_store
        .lock()
        .await
        .save_item(&item, slot.as_deref(), preferred_weapon_set.unwrap_or(1))
        .map_err(|e| e.to_string())?;
    Ok((saved_slot, item))
}

#[tauri::command]
pub async fn equipped_remove(state: State<'_, AppState>, slot: String) -> Result<(), String> {
    state
        .equipped_store
        .lock()
        .await
        .remove_slot(&slot)
        .map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn upgrade_search(
    state: State<'_, AppState>,
    current_item: ParsedItem,
    filter_rows: Vec<TradeFilterRow>,
    options: UpgradeSearchOptions,
    league: Option<String>,
    keep_caps_and_reqs: Option<bool>,
) -> Result<UpgradeSearchResult, String> {
    let cfg = state.config.read().await.clone();
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let rates = state.rates.read().await.clone();
    let profile = state.build_store.lock().await.load();
    let finder = UpgradeFinder::new(&cfg, &state.stat_matcher, &state.trade_client);
    let mut res = finder
        .search_upgrades(
            &current_item,
            &filter_rows,
            &options,
            &resolved,
            &rates,
            Some(&profile),
            keep_caps_and_reqs.unwrap_or(true),
        )
        .await;
    if let Some(err) = res.error.take() {
        res.error = Some(redact_secret(&err, &cfg.poesessid));
    }
    Ok(res)
}

#[tauri::command]
pub async fn custom_gear_search(
    state: State<'_, AppState>,
    item_class: String,
    filter_rows: Vec<TradeFilterRow>,
    options: UpgradeSearchOptions,
    league: Option<String>,
) -> Result<UpgradeSearchResult, String> {
    let cfg = state.config.read().await.clone();
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let rates = state.rates.read().await.clone();
    let finder = UpgradeFinder::new(&cfg, &state.stat_matcher, &state.trade_client);
    let mut res = finder
        .search_custom(&item_class, &filter_rows, &options, &resolved, &rates)
        .await;
    if let Some(err) = res.error.take() {
        res.error = Some(redact_secret(&err, &cfg.poesessid));
    }
    Ok(res)
}

// ---------------------------------------------------------------------------
// Craft Advisor
// ---------------------------------------------------------------------------

#[tauri::command]
pub fn craft_analyze_item(raw_text: String) -> Result<CraftItemAnalysis, String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    Ok(analyze_item_for_craft(&item))
}

#[tauri::command]
pub async fn craft_build_plan(
    state: State<'_, AppState>,
    raw_text: String,
    budget_mode: Option<String>,
    goal: Option<String>,
    league: Option<String>,
) -> Result<CraftPlanResult, String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let quotes = state.economy_quotes.read().await.clone();
    let rates = state.rates.read().await.clone();
    Ok(build_craft_plan(
        &item,
        &resolved,
        budget_mode.as_deref().unwrap_or("auto"),
        goal.as_deref().unwrap_or("auto"),
        Some(&quotes),
        Some(&rates),
        Some(&state.hot_data_dir),
    ))
}

#[tauri::command]
pub async fn craft_compute_ev(
    state: State<'_, AppState>,
    raw_text: String,
    goal: Option<String>,
    league: Option<String>,
) -> Result<Vec<CraftEVOption>, String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let quotes = state.economy_quotes.read().await.clone();
    let rates = state.rates.read().await.clone();
    Ok(compute_craft_ev_options(
        &item,
        Some(&quotes),
        Some(&rates),
        &resolved,
        goal.as_deref().unwrap_or("auto"),
        Some(&state.hot_data_dir),
    ))
}

#[tauri::command]
pub fn craft_grade_waystone(raw_text: String) -> Result<Option<WaystoneGradeResult>, String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    Ok(grade_waystone_or_tablet(&item))
}

// ---------------------------------------------------------------------------
// RegEx / Waystone / Filter Patcher
// ---------------------------------------------------------------------------

#[tauri::command]
pub fn build_regex(
    selected_keys: Vec<String>,
    lang: Option<String>,
    custom_terms: Option<Vec<String>>,
    limit: Option<usize>,
) -> StashRegexResult {
    let key_refs: Vec<&str> = selected_keys.iter().map(String::as_str).collect();
    let customs = custom_terms.unwrap_or_default();
    let custom_refs: Vec<&str> = customs.iter().map(String::as_str).collect();
    build_stash_regex(
        &key_refs,
        lang.as_deref().unwrap_or_else(|| get_language()),
        &custom_refs,
        limit.unwrap_or(poe2_analysis::STASH_REGEX_LIMIT),
    )
}

#[tauri::command]
pub fn analyze_waystone(raw_text: String) -> Result<Vec<WaystoneBadge>, String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    Ok(analyze_waystone_mods(&item))
}

#[derive(Debug, Serialize)]
pub struct FilterPatchPreview {
    pub stats: PatchStats,
    pub block: String,
}

#[tauri::command]
pub async fn preview_filter_patch(
    state: State<'_, AppState>,
    preset_key: String,
    high_div: Option<f64>,
    mid_ex: Option<f64>,
    include_build_bases: Option<bool>,
) -> Result<FilterPatchPreview, String> {
    let cfg = state.config.read().await;
    let hd = high_div.unwrap_or(cfg.alerts_high_divines);
    let me = mid_ex.unwrap_or(cfg.alerts_mid_exalted);
    drop(cfg);
    let rates = state.rates.read().await.clone();
    let quotes = state.economy_quotes.read().await.clone();
    let inc = include_build_bases.unwrap_or(true);
    let stats = compute_patch_stats(&quotes, Some(&rates), &preset_key, hd, me, inc);
    let block = build_filter_patch_block(&quotes, Some(&rates), &preset_key, hd, me, inc);
    Ok(FilterPatchPreview { stats, block })
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
pub async fn apply_filter_patch(
    state: State<'_, AppState>,
    source_path: String,
    output_path: Option<String>,
    preset_key: String,
    high_div: Option<f64>,
    mid_ex: Option<f64>,
    include_build_bases: Option<bool>,
    in_place: Option<bool>,
) -> Result<String, String> {
    let cfg = state.config.read().await;
    let hd = high_div.unwrap_or(cfg.alerts_high_divines);
    let me = mid_ex.unwrap_or(cfg.alerts_mid_exalted);
    drop(cfg);
    let rates = state.rates.read().await.clone();
    let quotes = state.economy_quotes.read().await.clone();
    let block = build_filter_patch_block(
        &quotes,
        Some(&rates),
        &preset_key,
        hd,
        me,
        include_build_bases.unwrap_or(true),
    );
    let src = PathBuf::from(&source_path);
    let res_path = if in_place.unwrap_or(false) {
        patch_filter_file_in_place(&src, &block).map_err(|e| e.to_string())?
    } else {
        let out = output_path
            .map(PathBuf::from)
            .unwrap_or_else(|| poe2_analysis::default_output_path(&src));
        patch_filter_file(&src, &out, &block).map_err(|e| e.to_string())?
    };
    Ok(res_path.to_string_lossy().into_owned())
}

#[tauri::command]
pub fn strip_filter_patch(target_path: String) -> Result<String, String> {
    let path = Path::new(&target_path);
    if !path.is_file() {
        return Err(format!("Filter file not found: {target_path}"));
    }
    let raw = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    let bak = path.with_extension("filter.bak");
    std::fs::copy(path, &bak).map_err(|e| e.to_string())?;
    let stripped = strip_patch_block(&raw);
    atomic_write_text(path, &stripped).map_err(|e| e.to_string())?;
    Ok(path.to_string_lossy().into_owned())
}

// ---------------------------------------------------------------------------
// Session / Client.txt Telemetry
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn session_get_snapshot(state: State<'_, AppState>) -> Result<SessionSnapshot, String> {
    let mut tracker = state.session_tracker.lock().await;
    Ok(tracker.snapshot())
}

#[tauri::command]
pub async fn session_toggle(
    state: State<'_, AppState>,
    running: bool,
) -> Result<SessionSnapshot, String> {
    let mut tracker = state.session_tracker.lock().await;
    if running {
        tracker.start();
    } else {
        tracker.pause();
    }
    Ok(tracker.snapshot())
}

#[tauri::command]
pub async fn session_reset(state: State<'_, AppState>) -> Result<SessionSnapshot, String> {
    let mut tracker = state.session_tracker.lock().await;
    tracker.reset();
    let snap = tracker.snapshot();
    let _ = tracker.save(&state.session_path);
    Ok(snap)
}

#[tauri::command]
pub fn session_detect_logs() -> Vec<String> {
    detect_client_log_paths()
        .into_iter()
        .map(|p| p.to_string_lossy().into_owned())
        .collect()
}

#[tauri::command]
pub async fn session_set_log_path(
    state: State<'_, AppState>,
    path: String,
) -> Result<String, String> {
    let trimmed = path.trim().to_string();
    let mut cfg = state.config.write().await;
    cfg.client_log_path = trimmed.clone();
    cfg.save(Some(&state.config_path))
        .map_err(|e| e.to_string())?;
    Ok(trimmed)
}

#[tauri::command]
pub async fn session_get_zone_status(
    state: State<'_, AppState>,
    custom_path: Option<String>,
) -> Result<ZoneStatus, String> {
    let path = match custom_path {
        Some(p) if !p.trim().is_empty() => p,
        _ => state.config.read().await.client_log_path.clone(),
    };
    tokio::task::spawn_blocking(move || get_current_zone_status(&path))
        .await
        .map_err(|e| e.to_string())
}

// ---------------------------------------------------------------------------
// Build Profile & PoB2
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn build_get_profile(state: State<'_, AppState>) -> Result<BuildProfile, String> {
    Ok(state.build_store.lock().await.load())
}

#[tauri::command]
pub async fn build_save_profile(
    state: State<'_, AppState>,
    profile: BuildProfile,
) -> Result<BuildProfile, String> {
    state
        .build_store
        .lock()
        .await
        .save(&profile)
        .map_err(|e| e.to_string())?;
    Ok(profile)
}

#[tauri::command]
pub fn build_list_presets() -> Vec<BuildPreset> {
    PRESET_ORDER
        .iter()
        .filter_map(|k| BUILD_PRESETS.get(k).cloned())
        .collect()
}

#[tauri::command]
pub async fn build_apply_preset(
    state: State<'_, AppState>,
    preset_key: String,
) -> Result<BuildProfile, String> {
    let mut cfg = state.config.write().await;
    cfg.active_build_preset = preset_key.clone();
    cfg.save(Some(&state.config_path))
        .map_err(|e| e.to_string())?;
    drop(cfg);

    let store = state.build_store.lock().await;
    let mut profile = store.load();
    profile.preset_key = preset_key;
    store.save(&profile).map_err(|e| e.to_string())?;
    Ok(profile)
}

#[tauri::command]
pub async fn build_sync_equipped(state: State<'_, AppState>) -> Result<BuildProfile, String> {
    let equipped_map: HashMap<String, ParsedItem> = state
        .equipped_store
        .lock()
        .await
        .load_all()
        .into_iter()
        .collect();
    let store = state.build_store.lock().await;
    let current = store.load();
    let aggregated = aggregate_equipped_profile(&equipped_map, Some(&current));
    store.save(&aggregated).map_err(|e| e.to_string())?;
    Ok(aggregated)
}

#[tauri::command]
pub async fn build_evaluate_item(
    state: State<'_, AppState>,
    raw_text: String,
    replaced_raw_text: Option<String>,
) -> Result<BuildEvalResult, String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    let replaced = match replaced_raw_text {
        Some(ref t) if !t.trim().is_empty() => {
            Some(parse_item_text_core(t).map_err(|e| e.to_string())?)
        }
        _ => None,
    };
    let profile = state.build_store.lock().await.load();
    Ok(evaluate_item_against_build(
        &item,
        &profile,
        replaced.as_ref(),
    ))
}

#[tauri::command]
pub async fn build_import_pob2(
    state: State<'_, AppState>,
    payload: String,
    save: Option<bool>,
) -> Result<BuildProfile, String> {
    let trimmed = payload.trim();
    let profile = if trimmed.starts_with('<') || trimmed.starts_with('{') {
        import_build_file(trimmed)?
    } else {
        import_pob2_code(trimmed)?
    };
    if save.unwrap_or(true) {
        state
            .build_store
            .lock()
            .await
            .save(&profile)
            .map_err(|e| e.to_string())?;
    }
    Ok(profile)
}

// ---------------------------------------------------------------------------
// Ascendancy & Trials
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Serialize)]
pub struct AscendancyPresetDto {
    pub key: &'static str,
    pub kind: &'static str,
    pub asc_points: i32,
    pub min_area_level: Option<i32>,
    pub max_area_level: Option<i32>,
    pub min_trials: Option<i32>,
    pub max_trials: Option<i32>,
    pub name_query: &'static str,
    pub label_key: &'static str,
    pub desc_key: &'static str,
    pub default_relic_stats: &'static [&'static str],
}

#[derive(Debug, Clone, Serialize)]
pub struct AscendancyMetadata {
    pub presets: Vec<AscendancyPresetDto>,
    pub stages: Vec<AscendancyStage>,
    pub relic_targets: Vec<RelicTarget>,
}

#[tauri::command]
pub fn ascendancy_get_metadata() -> AscendancyMetadata {
    AscendancyMetadata {
        presets: ASCENDANCY_PRESETS
            .iter()
            .map(|p| AscendancyPresetDto {
                key: p.key,
                kind: p.kind,
                asc_points: p.asc_points,
                min_area_level: p.min_area_level,
                max_area_level: p.max_area_level,
                min_trials: p.min_trials,
                max_trials: p.max_trials,
                name_query: p.name_query,
                label_key: p.label_key,
                desc_key: p.desc_key,
                default_relic_stats: p.default_relic_stats,
            })
            .collect(),
        stages: ASCENDANCY_STAGES.to_vec(),
        relic_targets: RELIC_TARGETS.to_vec(),
    }
}

#[tauri::command]
pub async fn ascendancy_search(
    state: State<'_, AppState>,
    options: AscendancySearchOptions,
    league: Option<String>,
) -> Result<AscendancySearchResult, String> {
    let cfg = state.config.read().await.clone();
    let resolved = state.resolve_active_league(league.as_deref()).await;
    let rates = state.rates.read().await.clone();
    let finder = AscendancyFinder::new(
        &cfg,
        &state.trade_client,
        Some(&state.economy_client),
        &state.stat_matcher,
    );
    let mut res = finder.search(options, &resolved, &rates).await;
    if let Some(err) = res.error.take() {
        res.error = Some(redact_secret(&err, &cfg.poesessid));
    }
    Ok(res)
}

#[tauri::command]
pub async fn ascendancy_assess_trial(
    state: State<'_, AppState>,
    raw_text: String,
) -> Result<TrialAssessment, String> {
    let item = parse_item_text_core(&raw_text).map_err(|e| e.to_string())?;
    let rates = state.rates.read().await.clone();
    let quotes = state.economy_quotes.read().await.clone();
    Ok(assess_trial_item(&item, Some(&rates), &quotes))
}

// ---------------------------------------------------------------------------
// Stash Highlight / Calibration
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn stash_save_calibration(
    state: State<'_, AppState>,
    rect: Vec<i32>,
    grid_size: i32,
) -> Result<ConfigResponse, String> {
    if rect.len() != 4 || rect[2] <= 0 || rect[3] <= 0 {
        return Err("Calibration rect must be [x, y, width, height] with positive size".into());
    }
    let mut cfg = state.config.write().await;
    cfg.stash_highlight_rect = Some(rect);
    cfg.stash_highlight_grid = if grid_size == 24 { 24 } else { 12 };
    cfg.save(Some(&state.config_path))
        .map_err(|e| e.to_string())?;
    Ok(ConfigResponse::from(&*cfg))
}

#[tauri::command]
pub async fn stash_get_cell_rects(
    state: State<'_, AppState>,
    screen_w: u32,
    screen_h: u32,
    cells: Vec<(u32, u32)>,
) -> Result<Vec<Option<Rect>>, String> {
    let cfg = state.config.read().await;
    let grid_cfg = if let Some(ref r) = cfg.stash_highlight_rect {
        if r.len() == 4 && screen_w > 0 && screen_h > 0 {
            StashGridConfig {
                rect: [
                    f64::from(r[0]) / f64::from(screen_w),
                    f64::from(r[1]) / f64::from(screen_h),
                    f64::from(r[2]) / f64::from(screen_w),
                    f64::from(r[3]) / f64::from(screen_h),
                ],
                grid_size: if cfg.stash_highlight_grid == 24 {
                    24
                } else {
                    12
                },
            }
        } else {
            StashGridConfig::default()
        }
    } else {
        StashGridConfig {
            grid_size: if cfg.stash_highlight_grid == 24 {
                24
            } else {
                12
            },
            ..StashGridConfig::default()
        }
    };
    Ok(cells
        .into_iter()
        .map(|(col, row)| cell_to_pixel_rect(&grid_cfg, screen_w, screen_h, col, row))
        .collect())
}

#[tauri::command]
pub async fn stash_toggle_overlay(app: AppHandle) -> Result<bool, String> {
    windows::toggle_window(&app, "stash-highlight")
}

// ---------------------------------------------------------------------------
// Hot Data & App Updater
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn hot_data_check(
    state: State<'_, AppState>,
    force: Option<bool>,
) -> Result<HotDataStatus, String> {
    let status = state
        .hot_data_updater
        .check_status(poe2_core::APP_VERSION, force.unwrap_or(false))
        .await
        .map_err(|e| e.to_string())?;
    if let HotDataStatus::UpdateAvailable { ref info, .. } = status {
        *state.latest_data_update.write().await = Some(info.clone());
    }
    Ok(status)
}

#[tauri::command]
pub async fn hot_data_install(state: State<'_, AppState>) -> Result<String, String> {
    let info = state
        .latest_data_update
        .read()
        .await
        .clone()
        .ok_or_else(|| "No hot-data update cached. Run hot_data_check first.".to_string())?;
    let manifest = state
        .hot_data_updater
        .download_and_install(&info, None, None)
        .await
        .map_err(|e| e.to_string())?;
    state.stat_matcher.reload_data_catalogs();
    Ok(manifest.data_version)
}

#[tauri::command]
pub fn hot_data_rollback(state: State<'_, AppState>) -> Result<(), String> {
    state
        .hot_data_updater
        .rollback_or_clear()
        .map_err(|e| e.to_string())?;
    state.stat_matcher.reload_data_catalogs();
    Ok(())
}

#[tauri::command]
pub async fn updater_check(
    app: AppHandle,
    state: State<'_, AppState>,
    manual: Option<bool>,
) -> Result<UpdateCheckResult, String> {
    Ok(state
        .check_updates_and_emit(&app, manual.unwrap_or(true))
        .await)
}

#[derive(Debug, Clone, Serialize)]
pub struct PortableSwapResponse {
    pub exe_path: String,
    pub backup_path: String,
    pub updated_from: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct UpdateInstallResponse {
    pub mode: String,
    pub launched: bool,
    pub installer_path: String,
    pub backup_path: String,
    pub updated_from: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct UpdateProgressEvent {
    pub stage: String,
    pub downloaded: u64,
    pub total: u64,
    pub pct: Option<u8>,
    pub message: String,
}

struct UpdateBusyGuard<'a>(&'a AppState);

impl Drop for UpdateBusyGuard<'_> {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.0.update_cancel_flag.lock() {
            *guard = None;
        }
        self.0.update_install_busy.store(false, Ordering::SeqCst);
    }
}

fn emit_update_progress(
    app: &AppHandle,
    stage: &str,
    downloaded: u64,
    total: u64,
    pct: Option<u8>,
    message: &str,
) {
    let _ = app.emit(
        "update-progress",
        UpdateProgressEvent {
            stage: stage.to_string(),
            downloaded,
            total,
            pct,
            message: message.to_string(),
        },
    );
}

#[cfg(windows)]
async fn prepare_clean_exit_for_update(app: &AppHandle, state: &AppState) {
    state.is_quitting.store(true, Ordering::SeqCst);
    for label in ALL_WINDOW_LABELS {
        if label != "stash-highlight" && label != "item-preview" {
            let _ = windows::persist_window_geometry(app, label).await;
        }
    }
    state.shutdown().await;
}

#[tauri::command]
pub fn updater_cancel_install(state: State<'_, AppState>) -> Result<bool, String> {
    let flag = state
        .update_cancel_flag
        .lock()
        .map_err(|_| "update_cancel_flag poisoned".to_string())?
        .clone();
    if let Some(active) = flag {
        active.store(true, Ordering::Release);
        return Ok(true);
    }
    Ok(false)
}

#[tauri::command]
pub async fn updater_install_update(
    app: AppHandle,
    state: State<'_, AppState>,
) -> Result<UpdateInstallResponse, String> {
    if state
        .update_install_busy
        .compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst)
        .is_err()
    {
        return Err("An update installation is already in progress.".to_string());
    }
    let _busy_guard = UpdateBusyGuard(&state);

    let cancel_flag = Arc::new(AtomicBool::new(false));
    if let Ok(mut guard) = state.update_cancel_flag.lock() {
        *guard = Some(Arc::clone(&cancel_flag));
    }

    let mut cached_info = state.latest_update_info.read().await.clone();
    if !cached_info.as_ref().is_some_and(|i| i.is_update_available) {
        let checked = state.check_updates_and_emit(&app, true).await;
        if checked.status == CheckStatus::Error {
            emit_update_progress(&app, "error", 0, 0, None, &checked.error);
            return Err(checked.error);
        }
        cached_info = checked.info;
    }

    let info = cached_info.ok_or_else(|| {
        let msg = "No update info available.".to_string();
        emit_update_progress(&app, "error", 0, 0, None, &msg);
        msg
    })?;
    if !info.is_update_available || info.download_url.trim().is_empty() {
        let msg = "No downloadable update is currently available.".to_string();
        emit_update_progress(&app, "error", 0, 0, None, &msg);
        return Err(msg);
    }

    emit_update_progress(&app, "downloading", 0, info.asset_size, Some(0), "");

    let app_for_cb = app.clone();
    let last_emit = Arc::new(std::sync::Mutex::new(
        Instant::now()
            .checked_sub(Duration::from_secs(1))
            .unwrap_or_else(Instant::now),
    ));
    let progress_cb: poe2_updater::ProgressCallback = Arc::new(move |done, total| {
        let is_final = total > 0 && done >= total;
        let should_emit = if is_final {
            true
        } else if let Ok(mut prev) = last_emit.lock() {
            if prev.elapsed() >= Duration::from_millis(80) {
                *prev = Instant::now();
                true
            } else {
                false
            }
        } else {
            false
        };
        if should_emit {
            let pct = done
                .saturating_mul(100)
                .checked_div(total)
                .map(|p| p.min(100) as u8);
            emit_update_progress(&app_for_cb, "downloading", done, total, pct, "");
        }
    });

    let downloaded = match state
        .app_updater
        .download_update(
            &info,
            Some(progress_cb),
            Some(Arc::clone(&cancel_flag)),
            true,
        )
        .await
    {
        Ok(path) => path,
        Err(UpdaterError::Cancelled) => {
            emit_update_progress(&app, "cancelled", 0, info.asset_size, None, "");
            return Err("Download cancelled".to_string());
        }
        Err(err) => {
            let msg = err.to_string();
            emit_update_progress(&app, "error", 0, info.asset_size, None, &msg);
            return Err(msg);
        }
    };

    let final_size = std::fs::metadata(&downloaded)
        .map(|m| m.len())
        .unwrap_or(info.asset_size);
    emit_update_progress(&app, "verifying", final_size, final_size, Some(100), "");
    state.app_updater.cleanup_old_downloads(&info.asset_name);

    let is_setup_install = info.asset_kind == AssetKind::Setup
        || state.app_updater.install_mode() == InstallMode::Installed;

    if is_setup_install {
        #[cfg_attr(not(windows), allow(unused_mut))]
        let mut cmd =
            poe2_updater::build_installer_command(&downloaded, &info, poe2_core::APP_VERSION)
                .map_err(|e| {
                    let msg = e.to_string();
                    emit_update_progress(&app, "error", final_size, final_size, None, &msg);
                    msg
                })?;

        emit_update_progress(&app, "launching", final_size, final_size, Some(100), "");

        #[cfg(windows)]
        {
            prepare_clean_exit_for_update(&app, &state).await;
            cmd.spawn().map_err(|e| {
                let msg = format!("Failed to launch installer: {e}");
                emit_update_progress(&app, "error", final_size, final_size, None, &msg);
                msg
            })?;
            let app_exit = app.clone();
            tauri::async_runtime::spawn(async move {
                tokio::time::sleep(Duration::from_millis(250)).await;
                app_exit.exit(0);
            });
            return Ok(UpdateInstallResponse {
                mode: "installed".to_string(),
                launched: true,
                installer_path: downloaded.to_string_lossy().into_owned(),
                backup_path: String::new(),
                updated_from: poe2_core::APP_VERSION.to_string(),
            });
        }
        #[cfg(not(windows))]
        {
            let _ = cmd;
            return Ok(UpdateInstallResponse {
                mode: "installed".to_string(),
                launched: false,
                installer_path: downloaded.to_string_lossy().into_owned(),
                backup_path: String::new(),
                updated_from: poe2_core::APP_VERSION.to_string(),
            });
        }
    }

    let current_exe = std::env::current_exe().map_err(|e| {
        let msg = e.to_string();
        emit_update_progress(&app, "error", final_size, final_size, None, &msg);
        msg
    })?;
    let swap = state
        .app_updater
        .apply_portable_update(&downloaded, &info, &current_exe, poe2_core::APP_VERSION)
        .map_err(|e| {
            let msg = e.to_string();
            emit_update_progress(&app, "error", final_size, final_size, None, &msg);
            msg
        })?;

    let legacy_resp = PortableSwapResponse {
        exe_path: swap.exe_path.to_string_lossy().into_owned(),
        backup_path: swap.backup_path.to_string_lossy().into_owned(),
        updated_from: swap.updated_from.clone(),
    };
    emit_update_progress(&app, "launching", final_size, final_size, Some(100), "");
    let _ = app.emit("update-ready-relaunch", &legacy_resp);

    #[cfg(windows)]
    {
        prepare_clean_exit_for_update(&app, &state).await;
        poe2_updater::spawn_relaunch(&swap.exe_path, &swap.updated_from).map_err(|e| {
            let msg = format!("Failed to relaunch updated executable: {e}");
            emit_update_progress(&app, "error", final_size, final_size, None, &msg);
            msg
        })?;
        let app_exit = app.clone();
        tauri::async_runtime::spawn(async move {
            tokio::time::sleep(Duration::from_millis(250)).await;
            app_exit.exit(0);
        });
        Ok(UpdateInstallResponse {
            mode: "portable".to_string(),
            launched: true,
            installer_path: swap.exe_path.to_string_lossy().into_owned(),
            backup_path: swap.backup_path.to_string_lossy().into_owned(),
            updated_from: swap.updated_from,
        })
    }
    #[cfg(not(windows))]
    {
        Ok(UpdateInstallResponse {
            mode: "portable".to_string(),
            launched: false,
            installer_path: swap.exe_path.to_string_lossy().into_owned(),
            backup_path: swap.backup_path.to_string_lossy().into_owned(),
            updated_from: swap.updated_from,
        })
    }
}

#[tauri::command]
pub async fn updater_install_portable(
    app: AppHandle,
    state: State<'_, AppState>,
) -> Result<PortableSwapResponse, String> {
    let res = updater_install_update(app, state).await?;
    Ok(PortableSwapResponse {
        exe_path: res.installer_path,
        backup_path: res.backup_path,
        updated_from: res.updated_from,
    })
}

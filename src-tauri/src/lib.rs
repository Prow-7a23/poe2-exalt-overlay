//! PoE2 Exalt Overlay v2.0 Tauri 2 native shell entry library.

pub mod commands;
pub mod icon_protocol;
pub mod state;
pub mod tray;
pub mod windows;

use state::AppState;
use tauri::{Emitter, Manager};
use tracing::{info, warn};

fn parse_updated_from_arg() -> Option<String> {
    std::env::args().find_map(|arg| {
        arg.strip_prefix("--updated-from=")
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(ToOwned::to_owned)
    })
}

fn init_tracing() {
    let filter = tracing_subscriber::EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info"));
    let _ = tracing_subscriber::fmt().with_env_filter(filter).try_init();
}

pub fn run() {
    init_tracing();
    let updated_from = parse_updated_from_arg();
    if let Some(ref prev) = updated_from {
        info!("Relaunched after update from v{prev}");
    }

    let mut legacy_guard = None;
    let max_attempts = if updated_from.is_some() { 35 } else { 1 };
    for attempt in 0..max_attempts {
        match poe2_win::LegacyInstanceGuard::try_acquire() {
            Ok(Some(g)) => {
                legacy_guard = Some(g);
                break;
            }
            Ok(None) => {
                if attempt + 1 < max_attempts {
                    std::thread::sleep(std::time::Duration::from_millis(150));
                    continue;
                }
                warn!("Another instance of PoE2 Exalt Overlay is already running; exiting.");
                return;
            }
            Err(err) => {
                warn!("Legacy instance guard check failed (continuing): {err}");
                break;
            }
        }
    }
    if updated_from.is_some() {
        // Give the exiting previous process a brief window to tear down its single-instance IPC handle.
        std::thread::sleep(std::time::Duration::from_millis(350));
    }

    // Clean up any leftover `.old` portable binary from a prior atomic self-update.
    if let Ok(exe) = std::env::current_exe() {
        poe2_updater::cleanup_old_executable(&exe);
    }

    #[cfg_attr(not(feature = "updater-plugin"), allow(unused_mut))]
    let mut builder = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = windows::open_or_focus_window(&app_h, "dashboard");
            });
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_clipboard_manager::init());

    #[cfg(feature = "updater-plugin")]
    {
        builder = builder.plugin(tauri_plugin_updater::Builder::new().build());
    }

    let app = builder
        .register_asynchronous_uri_scheme_protocol(
            icon_protocol::ICON_SCHEME,
            |ctx, req, responder| {
                let app_handle = ctx.app_handle().clone();
                if let Some(target_res) = icon_protocol::extract_remote_proxy_target(&req) {
                    match target_res {
                        Ok(target) => {
                            let (cache_dir, client) =
                                if let Some(state) = app_handle.try_state::<AppState>() {
                                    (state.cache_dir.clone(), state.icon_http_client.clone())
                                } else {
                                    (
                                        poe2_core::config::get_cache_dir(),
                                        icon_protocol::build_icon_http_client(),
                                    )
                                };
                            tauri::async_runtime::spawn(async move {
                                let resp = icon_protocol::handle_remote_icon_request(
                                    target, &cache_dir, &client,
                                )
                                .await;
                                responder.respond(resp);
                            });
                        }
                        Err(err) => {
                            responder.respond(icon_protocol::error_response(err));
                        }
                    }
                    return;
                }
                let roots = if let Some(state) = app_handle.try_state::<AppState>() {
                    icon_protocol::build_allowed_icon_roots(
                        &state.hot_data_dir,
                        &state.cache_dir,
                        state.resource_dir.as_deref(),
                    )
                } else {
                    let cache_dir = poe2_core::config::get_cache_dir();
                    let res_dir = app_handle.path().resource_dir().ok();
                    icon_protocol::build_allowed_icon_roots(
                        &cache_dir.join("hot_data"),
                        &cache_dir,
                        res_dir.as_deref(),
                    )
                };
                responder.respond(icon_protocol::handle_icon_request(&req, &roots));
            },
        )
        .setup(move |app| {
            let handle = app.handle().clone();
            let res_dir = handle.path().resource_dir().ok();
            let state = AppState::init(updated_from.clone(), res_dir, legacy_guard)?;

            let (lang, dash_hk, show_dash, show_dock) = {
                let cfg = state
                    .config
                    .try_read()
                    .map_err(|_| "initial config lock failed")?;
                (
                    cfg.language.clone(),
                    cfg.hotkey_toggle_dashboard.clone(),
                    cfg.show_dashboard_on_start,
                    cfg.show_ingame_dock,
                )
            };

            app.manage(state);

            if let Err(err) = tray::setup_tray(&handle, &lang, &dash_hk, show_dock) {
                warn!("System tray initialization skipped: {err}");
            }

            if show_dash {
                let _ = windows::open_or_focus_window(&handle, "dashboard");
            }
            if show_dock {
                let _ = windows::open_or_focus_window(&handle, "ingame-dock");
            }

            if let Some(prev) = updated_from.as_ref() {
                let _ = handle.emit(
                    "updated-from",
                    serde_json::json!({ "previous_version": prev }),
                );
            }

            let app_for_tasks = handle.clone();
            tauri::async_runtime::spawn(async move {
                if let Some(st) = app_for_tasks.try_state::<AppState>() {
                    if let Err(err) = st.start_hotkeys(app_for_tasks.clone()).await {
                        warn!("Hotkey manager start failed: {err}");
                    }
                    st.start_background_tasks(app_for_tasks.clone());
                }
            });

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            // App / Config / Windows / i18n / Changelog
            commands::get_app_info,
            commands::get_config,
            commands::save_config,
            commands::set_language,
            commands::get_locale_catalog,
            commands::get_changelog,
            commands::get_cheatsheets,
            commands::open_window,
            commands::open_dashboard_tab,
            commands::consume_pending_ui_actions,
            commands::hide_window,
            commands::toggle_window,
            commands::resize_window,
            commands::begin_window_drag,
            commands::end_window_drag,
            commands::set_click_through,
            commands::set_always_on_top,
            commands::persist_window_geometry,
            commands::reset_ui_layout,
            commands::open_external_url,
            commands::show_item_preview,
            commands::hide_item_preview,
            commands::get_last_item_preview,
            // Hotkeys / Win32 / Chat
            commands::reregister_hotkeys,
            commands::get_foreground_info,
            commands::send_chat_command,
            commands::send_hideout_action,
            commands::send_quick_reply,
            commands::copy_text,
            commands::play_alert_chime,
            // Parse / Price Check / Trade / History
            commands::parse_item_text,
            commands::price_check_text,
            commands::get_last_price_check,
            commands::search_trade_context,
            commands::trade_whisper,
            commands::trade_travel_hideout,
            commands::get_history,
            commands::clear_history,
            // Economy / Unique Stats / Exchange / Flip Radar / Stat Catalog
            commands::fetch_leagues,
            commands::fetch_currency_rates,
            commands::fetch_economy_quotes,
            commands::search_economy_items,
            commands::get_unique_stat_options,
            commands::compute_exchange_route,
            commands::get_flip_radar,
            commands::compute_manual_flip,
            commands::search_stat_catalog,
            commands::get_search_presets,
            // Live Search WS & Multi-Watch
            commands::live_start_watch,
            commands::live_stop_watch,
            commands::live_stop_all,
            commands::live_list_watches,
            commands::live_build_query,
            commands::live_clear_hits,
            // My Shop / Ledger / Reprice / Watcher / Dump Triage
            commands::shop_scan,
            commands::shop_get_history,
            commands::shop_set_craft_cost,
            commands::shop_get_profit_ledger,
            commands::shop_get_reprice_ladder,
            commands::watcher_list_rules,
            commands::watcher_save_rule,
            commands::watcher_delete_rule,
            commands::watcher_toggle,
            commands::watcher_set_interval,
            commands::triage_dump,
            // Equipped Gear / Upgrades / Custom Search
            commands::equipped_list,
            commands::equipped_set,
            commands::equipped_remove,
            commands::upgrade_search,
            commands::custom_gear_search,
            // Craft Advisor
            commands::craft_analyze_item,
            commands::craft_build_plan,
            commands::craft_compute_ev,
            commands::craft_grade_waystone,
            // RegEx / Waystone / Filter Patcher
            commands::build_regex,
            commands::analyze_waystone,
            commands::preview_filter_patch,
            commands::apply_filter_patch,
            commands::strip_filter_patch,
            // Session / Client.txt Telemetry
            commands::session_get_snapshot,
            commands::session_toggle,
            commands::session_reset,
            commands::session_detect_logs,
            commands::session_set_log_path,
            commands::session_get_zone_status,
            // Build Profile & PoB2
            commands::build_get_profile,
            commands::build_save_profile,
            commands::build_list_presets,
            commands::build_apply_preset,
            commands::build_sync_equipped,
            commands::build_evaluate_item,
            commands::build_import_pob2,
            // Ascendancy & Trials
            commands::ascendancy_get_metadata,
            commands::ascendancy_search,
            commands::ascendancy_assess_trial,
            // Stash Highlight / Calibration
            commands::stash_save_calibration,
            commands::stash_get_cell_rects,
            commands::stash_toggle_overlay,
            // Hot Data & App Updater
            commands::hot_data_check,
            commands::hot_data_install,
            commands::hot_data_rollback,
            commands::updater_check,
            commands::updater_install_update,
            commands::updater_cancel_install,
            commands::updater_install_portable,
        ])
        .build(tauri::generate_context!())
        .expect("error while building PoE2 Exalt Overlay Tauri application");

    app.run(|app_handle, event| {
        if matches!(event, tauri::RunEvent::ExitRequested { .. }) {
            let handle = app_handle.clone();
            tauri::async_runtime::block_on(async move {
                if let Some(state) = handle.try_state::<AppState>() {
                    state.shutdown().await;
                }
            });
        }
    });
}

//! System tray icon with all 11 localized menu actions matching v1.47 `ui/app.py`.

use crate::state::AppState;
use crate::windows::{show_dashboard_tab, toggle_window};
use poe2_core::i18n::t_lang;
use tauri::image::Image;
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIcon, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, Wry};
use tauri_plugin_clipboard_manager::ClipboardExt;

pub const TRAY_ID: &str = "poe2-exalt-tray";

pub struct TrayHandles {
    pub tray: TrayIcon<Wry>,
    pub toggle_dash: MenuItem<Wry>,
    pub shop: MenuItem<Wry>,
    pub upgrade: MenuItem<Wry>,
    pub craft: MenuItem<Wry>,
    pub dock: CheckMenuItem<Wry>,
    pub clip: MenuItem<Wry>,
    pub quick: MenuItem<Wry>,
    pub refresh: MenuItem<Wry>,
    pub whats_new: MenuItem<Wry>,
    pub check_updates: MenuItem<Wry>,
    pub quit: MenuItem<Wry>,
}

fn load_tray_icon(app: &AppHandle) -> Result<Image<'static>, String> {
    if let Some(icon) = app.default_window_icon() {
        return Ok(icon.clone().to_owned());
    }
    Image::from_bytes(include_bytes!("../icons/32x32.png"))
        .map(|img| img.to_owned())
        .map_err(|e| e.to_string())
}

pub fn setup_tray(
    app: &AppHandle,
    lang: &str,
    dash_hotkey: &str,
    dock_checked: bool,
) -> Result<(), String> {
    let toggle_dash = MenuItem::with_id(
        app,
        "toggle_dash",
        t_lang("app.tray.toggle_dash", lang, &[("hotkey", dash_hotkey)]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let shop = MenuItem::with_id(
        app,
        "shop",
        t_lang("app.tray.shop", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let upgrade = MenuItem::with_id(
        app,
        "upgrade",
        t_lang("app.tray.upgrade", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let craft = MenuItem::with_id(
        app,
        "craft",
        t_lang("app.tray.craft", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let dock = CheckMenuItem::with_id(
        app,
        "dock",
        t_lang("app.tray.dock", lang, &[]),
        true,
        dock_checked,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let clip = MenuItem::with_id(
        app,
        "clip",
        t_lang("app.tray.clip", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let quick = MenuItem::with_id(
        app,
        "quick",
        t_lang("app.tray.quick", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let refresh = MenuItem::with_id(
        app,
        "refresh",
        t_lang("app.tray.refresh", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let sep1 = PredefinedMenuItem::separator(app).map_err(|e| e.to_string())?;
    let whats_new = MenuItem::with_id(
        app,
        "whats_new",
        t_lang("app.tray.whats_new", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let check_updates = MenuItem::with_id(
        app,
        "check_updates",
        t_lang("app.tray.check_updates", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;
    let sep2 = PredefinedMenuItem::separator(app).map_err(|e| e.to_string())?;
    let quit = MenuItem::with_id(
        app,
        "quit",
        t_lang("app.tray.quit", lang, &[]),
        true,
        None::<&str>,
    )
    .map_err(|e| e.to_string())?;

    let menu = Menu::with_items(
        app,
        &[
            &toggle_dash,
            &shop,
            &upgrade,
            &craft,
            &dock,
            &clip,
            &quick,
            &refresh,
            &sep1,
            &whats_new,
            &check_updates,
            &sep2,
            &quit,
        ],
    )
    .map_err(|e| e.to_string())?;

    let icon = load_tray_icon(app)?;
    let tray = TrayIconBuilder::with_id(TRAY_ID)
        .icon(icon)
        .tooltip(t_lang("app.tray.tooltip", lang, &[]))
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app_handle, event| handle_tray_menu_event(app_handle, event.id.as_ref()))
        .on_tray_icon_event(|tray_icon, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                let app_h = tray_icon.app_handle().clone();
                tauri::async_runtime::spawn(async move {
                    let _ = toggle_window(&app_h, "dashboard");
                });
            }
        })
        .build(app)
        .map_err(|e| e.to_string())?;

    app.manage(TrayHandles {
        tray,
        toggle_dash,
        shop,
        upgrade,
        craft,
        dock,
        clip,
        quick,
        refresh,
        whats_new,
        check_updates,
        quit,
    });
    Ok(())
}

/// Retranslate the system tray tooltip and all 11 menu labels when language or hotkey changes.
pub fn retranslate_tray(app: &AppHandle, lang: &str, dash_hotkey: &str) {
    let Some(handles) = app.try_state::<TrayHandles>() else {
        return;
    };
    let _ = handles
        .tray
        .set_tooltip(Some(t_lang("app.tray.tooltip", lang, &[])));
    let _ = handles.toggle_dash.set_text(t_lang(
        "app.tray.toggle_dash",
        lang,
        &[("hotkey", dash_hotkey)],
    ));
    let _ = handles.shop.set_text(t_lang("app.tray.shop", lang, &[]));
    let _ = handles
        .upgrade
        .set_text(t_lang("app.tray.upgrade", lang, &[]));
    let _ = handles.craft.set_text(t_lang("app.tray.craft", lang, &[]));
    let _ = handles.dock.set_text(t_lang("app.tray.dock", lang, &[]));
    let _ = handles.clip.set_text(t_lang("app.tray.clip", lang, &[]));
    let _ = handles.quick.set_text(t_lang("app.tray.quick", lang, &[]));
    let _ = handles
        .refresh
        .set_text(t_lang("app.tray.refresh", lang, &[]));
    let _ = handles
        .whats_new
        .set_text(t_lang("app.tray.whats_new", lang, &[]));
    let _ = handles
        .check_updates
        .set_text(t_lang("app.tray.check_updates", lang, &[]));
    let _ = handles.quit.set_text(t_lang("app.tray.quit", lang, &[]));
}

pub fn sync_tray_dock_checked(app: &AppHandle, checked: bool) {
    if let Some(handles) = app.try_state::<TrayHandles>() {
        let _ = handles.dock.set_checked(checked);
    }
}

fn handle_tray_menu_event(app: &AppHandle, action_id: &str) {
    match action_id {
        "toggle_dash" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = toggle_window(&app_h, "dashboard");
            });
        }
        "shop" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = show_dashboard_tab(&app_h, 1, "shop");
            });
        }
        "upgrade" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = show_dashboard_tab(&app_h, 2, "upgrade");
            });
        }
        "craft" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = show_dashboard_tab(&app_h, 3, "craft");
            });
        }
        "dock" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let visible = toggle_window(&app_h, "ingame-dock").unwrap_or(false);
                sync_tray_dock_checked(&app_h, visible);
                if let Some(state) = app_h.try_state::<AppState>() {
                    let mut cfg = state.config.write().await;
                    cfg.show_ingame_dock = visible;
                    let _ = cfg.save(Some(&state.config_path));
                }
            });
        }
        "clip" => {
            let app_h = app.clone();
            let raw_clip = app
                .clipboard()
                .read_text()
                .ok()
                .or_else(|| poe2_win::read_clipboard_text().ok().flatten())
                .unwrap_or_default();
            tauri::async_runtime::spawn(async move {
                if let Some(state) = app_h.try_state::<AppState>() {
                    let _ = state.trigger_price_check_text(&app_h, &raw_clip).await;
                }
            });
        }
        "quick" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = crate::windows::open_dashboard_modal(&app_h, "quick-search");
            });
        }
        "refresh" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                if let Some(state) = app_h.try_state::<AppState>() {
                    let _ = state.refresh_economy(&app_h, true, false).await;
                }
            });
        }
        "whats_new" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = crate::windows::open_dashboard_modal(&app_h, "whats-new");
            });
        }
        "check_updates" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                if let Some(state) = app_h.try_state::<AppState>() {
                    let res = state.check_updates_and_emit(&app_h, true).await;
                    if res.status == poe2_updater::CheckStatus::UpdateAvailable {
                        let _ = crate::windows::open_dashboard_modal(&app_h, "update");
                    }
                }
            });
        }
        "quit" => {
            let app_h = app.clone();
            tauri::async_runtime::spawn(async move {
                if let Some(state) = app_h.try_state::<AppState>() {
                    state
                        .is_quitting
                        .store(true, std::sync::atomic::Ordering::SeqCst);
                }
                for label in crate::windows::ALL_WINDOW_LABELS {
                    if label != "stash-highlight" && label != "item-preview" {
                        let _ = crate::windows::persist_window_geometry(&app_h, label).await;
                    }
                }
                if let Some(state) = app_h.try_state::<AppState>() {
                    state.shutdown().await;
                }
                app_h.exit(0);
            });
        }
        _ => {}
    }
}

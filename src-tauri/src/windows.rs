//! Multi-window lifecycle manager for all 7 PoE2 Exalt Overlay Tauri windows.

use crate::state::AppState;
use poe2_win::geometry::{clamp_rect_to_work_area, Rect};
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::HashSet;
#[cfg(windows)]
use std::path::PathBuf;
use std::sync::atomic::Ordering;
use std::sync::{Mutex as StdMutex, OnceLock};
#[cfg(windows)]
use std::time::Duration;
use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, PhysicalPosition, PhysicalSize,
    Position, Size, WebviewUrl, WebviewWindow, WebviewWindowBuilder,
};

static IN_FLIGHT_WINDOWS: OnceLock<StdMutex<HashSet<String>>> = OnceLock::new();

fn in_flight_windows() -> &'static StdMutex<HashSet<String>> {
    IN_FLIGHT_WINDOWS.get_or_init(|| StdMutex::new(HashSet::new()))
}

struct InFlightWindowGuard(String);

impl InFlightWindowGuard {
    fn try_acquire(label: &str) -> Option<Self> {
        let mut guard = in_flight_windows().lock().ok()?;
        if guard.contains(label) {
            return None;
        }
        guard.insert(label.to_string());
        Some(Self(label.to_string()))
    }
}

impl Drop for InFlightWindowGuard {
    fn drop(&mut self) {
        if let Ok(mut guard) = in_flight_windows().lock() {
            guard.remove(&self.0);
        }
    }
}

pub const ALL_WINDOW_LABELS: [&str; 7] = [
    "dashboard",
    "price-overlay",
    "live-search",
    "ingame-dock",
    "item-preview",
    "stash-highlight",
    "cheatsheet",
];

#[derive(Debug, Clone, Copy)]
pub struct WindowSpec {
    pub label: &'static str,
    pub route: &'static str,
    pub title: &'static str,
    pub width: f64,
    pub height: f64,
    pub min_width: Option<f64>,
    pub min_height: Option<f64>,
    pub resizable: bool,
    pub decorations: bool,
    pub transparent: bool,
    pub always_on_top: bool,
    pub skip_taskbar: bool,
    pub click_through: bool,
    pub centered: bool,
    pub focus_on_show: bool,
    pub is_overlay: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SavedWindowGeometry {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
}

/// Map a window label to the SPA hash route defined in `frontend/src/App.tsx`.
pub fn window_route(label: &str) -> Option<&'static str> {
    match label {
        "dashboard" => Some("#/dashboard"),
        "price-overlay" => Some("#/overlay"),
        "live-search" => Some("#/live-search"),
        "ingame-dock" => Some("#/dock"),
        "item-preview" => Some("#/item-preview"),
        "stash-highlight" => Some("#/stash-highlight"),
        "cheatsheet" => Some("#/cheatsheet"),
        _ => None,
    }
}

/// Static window metadata for all 7 native windows.
pub fn window_spec(label: &str) -> Option<WindowSpec> {
    let spec = match label {
        "dashboard" => WindowSpec {
            label: "dashboard",
            route: "#/dashboard",
            title: "PoE2 Exalt Overlay",
            width: 1280.0,
            height: 840.0,
            min_width: Some(920.0),
            min_height: Some(620.0),
            resizable: true,
            decorations: true,
            transparent: false,
            always_on_top: false,
            skip_taskbar: false,
            click_through: false,
            centered: true,
            focus_on_show: true,
            is_overlay: false,
        },
        "price-overlay" => WindowSpec {
            label: "price-overlay",
            route: "#/overlay",
            title: "PoE2 Price Check",
            width: 440.0,
            height: 520.0,
            min_width: Some(360.0),
            min_height: Some(340.0),
            resizable: true,
            decorations: false,
            transparent: true,
            always_on_top: true,
            skip_taskbar: true,
            click_through: false,
            centered: false,
            focus_on_show: false,
            is_overlay: true,
        },
        "live-search" => WindowSpec {
            label: "live-search",
            route: "#/live-search",
            title: "PoE2 Live Search",
            width: 940.0,
            height: 680.0,
            min_width: Some(680.0),
            min_height: Some(460.0),
            resizable: true,
            decorations: true,
            transparent: false,
            always_on_top: false,
            skip_taskbar: false,
            click_through: false,
            centered: true,
            focus_on_show: true,
            is_overlay: false,
        },
        "ingame-dock" => WindowSpec {
            label: "ingame-dock",
            route: "#/dock",
            title: "PoE2 Dock",
            width: 560.0,
            height: 76.0,
            min_width: Some(96.0),
            min_height: Some(36.0),
            resizable: false,
            decorations: false,
            transparent: true,
            always_on_top: true,
            skip_taskbar: true,
            click_through: false,
            centered: false,
            focus_on_show: false,
            is_overlay: true,
        },
        "item-preview" => WindowSpec {
            label: "item-preview",
            route: "#/item-preview",
            title: "PoE2 Item Preview",
            width: 364.0,
            height: 460.0,
            min_width: None,
            min_height: None,
            resizable: false,
            decorations: false,
            transparent: true,
            always_on_top: true,
            skip_taskbar: true,
            click_through: true,
            centered: false,
            focus_on_show: false,
            is_overlay: true,
        },
        "stash-highlight" => WindowSpec {
            label: "stash-highlight",
            route: "#/stash-highlight",
            title: "PoE2 Stash Highlight",
            width: 1920.0,
            height: 1080.0,
            min_width: None,
            min_height: None,
            resizable: false,
            decorations: false,
            transparent: true,
            always_on_top: true,
            skip_taskbar: true,
            click_through: true,
            centered: false,
            focus_on_show: false,
            is_overlay: true,
        },
        "cheatsheet" => WindowSpec {
            label: "cheatsheet",
            route: "#/cheatsheet",
            title: "PoE2 Cheatsheet",
            width: 640.0,
            height: 520.0,
            min_width: Some(460.0),
            min_height: Some(360.0),
            resizable: true,
            decorations: false,
            transparent: false,
            always_on_top: true,
            skip_taskbar: true,
            click_through: false,
            centered: true,
            focus_on_show: true,
            is_overlay: true,
        },
        _ => return None,
    };
    Some(spec)
}

#[cfg(windows)]
fn webview2_data_dir() -> PathBuf {
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            std::env::var_os("USERPROFILE")
                .map(PathBuf::from)
                .unwrap_or_default()
                .join("AppData")
                .join("Local")
        });
    base.join("PoE2ExaltOverlay").join("WebView2")
}

#[cfg(windows)]
fn hwnd_of(window: &WebviewWindow) -> Option<isize> {
    window.hwnd().ok().map(|h| h.0 as isize)
}

#[cfg(not(windows))]
fn hwnd_of(_window: &WebviewWindow) -> Option<isize> {
    None
}

fn layout_key(label: &str) -> String {
    format!("window_{label}")
}

fn primary_work_area(app: &AppHandle) -> Rect {
    if let Ok(Some(monitor)) = app.primary_monitor() {
        let pos = monitor.position();
        let size = monitor.size();
        return Rect::new(pos.x, pos.y, size.width as i32, size.height as i32);
    }
    Rect::new(0, 0, 1920, 1080)
}

fn find_work_area_for_rect(app: &AppHandle, rect: Rect) -> Rect {
    if let Ok(monitors) = app.available_monitors() {
        let cx = rect.x + rect.width / 2;
        let cy = rect.y + rect.height / 2;
        for m in monitors {
            let mp = m.position();
            let ms = m.size();
            let mr = Rect::new(mp.x, mp.y, ms.width as i32, ms.height as i32);
            if mr.contains(cx, cy) {
                return mr;
            }
        }
    }
    primary_work_area(app)
}

pub fn clamp_saved_geometry(geom: &SavedWindowGeometry, work_area: Rect) -> Rect {
    let raw = Rect::new(
        geom.x,
        geom.y,
        geom.width.clamp(120, 7680) as i32,
        geom.height.clamp(80, 4320) as i32,
    );
    clamp_rect_to_work_area(raw, work_area)
}

fn load_saved_geometry(app: &AppHandle, label: &str) -> Option<SavedWindowGeometry> {
    let state = app.try_state::<AppState>()?;
    let val = state
        .config
        .try_read()
        .ok()?
        .ui_layout
        .get(&layout_key(label))?
        .clone();
    serde_json::from_value(val).ok()
}

fn load_stash_rect(app: &AppHandle) -> Option<[i32; 4]> {
    let state = app.try_state::<AppState>()?;
    let rect = state.config.try_read().ok()?.stash_highlight_rect.clone()?;
    if rect.len() == 4 && rect[2] > 0 && rect[3] > 0 {
        Some([rect[0], rect[1], rect[2], rect[3]])
    } else {
        None
    }
}

fn dashboard_overlay_mode_enabled(app: &AppHandle) -> bool {
    app.try_state::<AppState>()
        .and_then(|s| s.config.try_read().ok().map(|c| c.dashboard_overlay_mode))
        .unwrap_or(true)
}

/// Sync the live Dashboard window's always-on-top Z-order when `dashboard_overlay_mode` changes.
pub fn sync_dashboard_overlay_mode(app: &AppHandle, enabled: bool) {
    let Some(win) = app.get_webview_window("dashboard") else {
        return;
    };
    let _ = win.set_always_on_top(enabled);
    #[cfg(windows)]
    {
        if let Some(hwnd) = hwnd_of(&win) {
            let _ = app.run_on_main_thread(move || {
                let _ = poe2_win::set_window_topmost(hwnd, enabled);
            });
        }
    }
}

fn apply_native_window_styles(window: &WebviewWindow, spec: WindowSpec) {
    #[cfg(windows)]
    {
        if let Some(hwnd) = hwnd_of(window) {
            if spec.is_overlay {
                let _ = poe2_win::apply_overlay_styles(hwnd, spec.click_through);
                let _ = poe2_win::disable_win11_rounded_corners(hwnd);
                if spec.always_on_top {
                    let _ = poe2_win::set_topmost_no_activate(hwnd);
                }
            }
        }
    }
    #[cfg(not(windows))]
    {
        let _ = (window, spec);
    }
}

fn show_window(app: &AppHandle, window: &WebviewWindow, spec: WindowSpec) {
    let effective_topmost = if spec.label == "dashboard" {
        dashboard_overlay_mode_enabled(app)
    } else {
        spec.always_on_top
    };

    if spec.focus_on_show {
        let _ = window.set_always_on_top(effective_topmost);
        let _ = window.show();
        #[cfg(windows)]
        {
            if let Some(hwnd) = hwnd_of(window) {
                let win_clone = window.clone();
                let _ = app.run_on_main_thread(move || {
                    if spec.is_overlay {
                        apply_native_window_styles(&win_clone, spec);
                    }
                    let _ = poe2_win::bring_window_to_front(hwnd, effective_topmost);
                });
                return;
            }
        }
        let _ = window.set_focus();
    } else {
        // Always go through `window.show()` so `tao` sets `WindowFlags::VISIBLE = true`
        // (prevents subsequent `resize_window` calls from triggering `SW_HIDE`).
        let _ = window.show();
        #[cfg(windows)]
        {
            let win_clone = window.clone();
            let _ = app.run_on_main_thread(move || {
                apply_native_window_styles(&win_clone, spec);
            });
        }
    }
}

/// Sync all currently open overlay/app window HWNDs to the Win32 `HotkeyManager` allow-list.
pub fn sync_hotkey_allowlist(app: &AppHandle) {
    if let Some(state) = app.try_state::<AppState>() {
        let hwnds = collect_overlay_hwnds(app);
        if let Ok(guard) = state.hotkey_manager.lock() {
            if let Some(mgr) = guard.as_ref() {
                let _ = mgr.set_allowlisted_hwnds(hwnds);
            }
        }
    }
}

/// Collect platform HWNDs of all currently alive windows (Windows only; empty on non-Windows).
pub fn collect_overlay_hwnds(app: &AppHandle) -> Vec<isize> {
    let mut hwnds = Vec::new();
    for label in ALL_WINDOW_LABELS {
        if let Some(win) = app.get_webview_window(label) {
            if let Some(h) = hwnd_of(&win) {
                hwnds.push(h);
            }
        }
    }
    hwnds
}

fn build_window_hidden(app: &AppHandle, spec: WindowSpec) -> Result<WebviewWindow, String> {
    let label = spec.label;
    let url = WebviewUrl::App(format!("index.html{}", spec.route).into());
    let effective_topmost = if label == "dashboard" {
        dashboard_overlay_mode_enabled(app)
    } else {
        spec.always_on_top
    };
    let init_script = if spec.transparent {
        format!(
            "if (!window.location.hash) {{ window.location.hash = '{}'; }} \
             document.documentElement.classList.add('overlay-transparent'); \
             document.addEventListener('DOMContentLoaded', function() {{ \
               document.documentElement.classList.add('overlay-transparent'); \
               if (document.body) document.body.classList.add('overlay-transparent'); \
             }});",
            spec.route
        )
    } else {
        format!(
            "if (!window.location.hash) {{ window.location.hash = '{}'; }}",
            spec.route
        )
    };

    let mut builder = WebviewWindowBuilder::new(app, spec.label, url)
        .title(spec.title)
        .inner_size(spec.width, spec.height)
        .resizable(spec.resizable)
        .decorations(spec.decorations)
        .shadow(!spec.transparent && spec.decorations)
        .transparent(spec.transparent)
        .always_on_top(effective_topmost)
        .skip_taskbar(spec.skip_taskbar)
        .focused(spec.focus_on_show)
        .visible(false)
        .initialization_script(&init_script);

    if spec.transparent {
        builder = builder.no_redirection_bitmap(true);
    }

    if let (Some(mw), Some(mh)) = (spec.min_width, spec.min_height) {
        builder = builder.min_inner_size(mw, mh);
    }

    #[cfg(windows)]
    {
        let data_dir = webview2_data_dir();
        let _ = std::fs::create_dir_all(&data_dir);
        builder = builder.data_directory(data_dir);
    }

    if spec.centered && load_saved_geometry(app, label).is_none() {
        builder = builder.center();
    }

    let window = builder.build().map_err(|e| e.to_string())?;

    if spec.click_through {
        let _ = window.set_ignore_cursor_events(true);
    }

    if label == "stash-highlight" {
        position_stash_overlay(app, &window);
    } else if let Some(saved) = load_saved_geometry(app, label) {
        let area = find_work_area_for_rect(
            app,
            Rect::new(saved.x, saved.y, saved.width as i32, saved.height as i32),
        );
        let clamped = clamp_saved_geometry(&saved, area);
        let _ = window.set_position(Position::Physical(PhysicalPosition::new(
            clamped.x, clamped.y,
        )));
        if spec.resizable {
            let _ = window.set_size(Size::Physical(PhysicalSize::new(
                clamped.width.max(120) as u32,
                clamped.height.max(80) as u32,
            )));
        }
    } else if label == "ingame-dock" {
        let area = primary_work_area(app);
        let _ = window.set_position(Position::Logical(LogicalPosition::new(
            (area.x + area.width - spec.width as i32 - 20).max(area.x) as f64,
            (area.y + 80) as f64,
        )));
    }

    apply_native_window_styles(&window, spec);

    // Persist geometry on close, keep Dashboard resident in tray until quitting,
    // and hide item-preview when host windows lose focus or close.
    if label != "stash-highlight" {
        let app_clone = app.clone();
        let label_owned = spec.label.to_string();
        let is_dashboard = label == "dashboard";
        let hides_preview = matches!(label, "dashboard" | "live-search" | "price-overlay");
        window.on_window_event(move |event| match event {
            tauri::WindowEvent::CloseRequested { api, .. } => {
                if hides_preview {
                    let _ = hide_window(&app_clone, "item-preview");
                }
                let is_quitting = app_clone
                    .try_state::<AppState>()
                    .is_some_and(|s| s.is_quitting.load(Ordering::SeqCst));
                if is_dashboard && !is_quitting {
                    api.prevent_close();
                    let _ = hide_window(&app_clone, "dashboard");
                }
                let app_h = app_clone.clone();
                let lbl = label_owned.clone();
                tauri::async_runtime::spawn(async move {
                    let _ = persist_window_geometry(&app_h, &lbl).await;
                });
            }
            tauri::WindowEvent::Focused(false) if hides_preview => {
                let _ = hide_window(&app_clone, "item-preview");
            }
            _ => {}
        });
    }

    Ok(window)
}

/// Create a Tauri window if missing, apply saved clamped geometry and Win32 overlay styles,
/// and show it (without stealing focus for overlay windows).
pub fn open_or_focus_window(app: &AppHandle, label: &str) -> Result<WebviewWindow, String> {
    let spec = window_spec(label).ok_or_else(|| format!("Unknown window label: {label}"))?;

    if let Some(existing) = app.get_webview_window(label) {
        if label == "stash-highlight" {
            position_stash_overlay(app, &existing);
        }
        let _ = existing.unminimize();
        show_window(app, &existing, spec);
        sync_hotkey_allowlist(app);
        return Ok(existing);
    }

    let Some(_in_flight) = InFlightWindowGuard::try_acquire(label) else {
        if let Some(existing) = app.get_webview_window(label) {
            if label == "stash-highlight" {
                position_stash_overlay(app, &existing);
            }
            let _ = existing.unminimize();
            show_window(app, &existing, spec);
            sync_hotkey_allowlist(app);
            return Ok(existing);
        }
        return Err(format!("Window '{label}' is already initializing"));
    };

    if let Some(existing) = app.get_webview_window(label) {
        if label == "stash-highlight" {
            position_stash_overlay(app, &existing);
        }
        let _ = existing.unminimize();
        show_window(app, &existing, spec);
        sync_hotkey_allowlist(app);
        return Ok(existing);
    }

    let window = build_window_hidden(app, spec)?;
    show_window(app, &window, spec);
    sync_hotkey_allowlist(app);
    Ok(window)
}

/// Open (if missing) or reuse the single `item-preview` window, positioning it BEFORE showing
/// so it never flashes at a stale location or spawns duplicate native HWNDs.
pub fn show_item_preview_window(
    app: &AppHandle,
    anchor_x: Option<i32>,
    anchor_y: Option<i32>,
) -> Result<WebviewWindow, String> {
    let spec = window_spec("item-preview")
        .ok_or_else(|| "Unknown window label: item-preview".to_string())?;

    if let Some(existing) = app.get_webview_window("item-preview") {
        position_item_preview_window(app, &existing, anchor_x, anchor_y);
        let _ = existing.unminimize();
        show_window(app, &existing, spec);
        sync_hotkey_allowlist(app);
        return Ok(existing);
    }

    let Some(_in_flight) = InFlightWindowGuard::try_acquire("item-preview") else {
        if let Some(existing) = app.get_webview_window("item-preview") {
            position_item_preview_window(app, &existing, anchor_x, anchor_y);
            let _ = existing.unminimize();
            show_window(app, &existing, spec);
            sync_hotkey_allowlist(app);
            return Ok(existing);
        }
        return Err("Window 'item-preview' is already initializing".to_string());
    };

    if let Some(existing) = app.get_webview_window("item-preview") {
        position_item_preview_window(app, &existing, anchor_x, anchor_y);
        let _ = existing.unminimize();
        show_window(app, &existing, spec);
        sync_hotkey_allowlist(app);
        return Ok(existing);
    }

    let window = build_window_hidden(app, spec)?;
    position_item_preview_window(app, &window, anchor_x, anchor_y);
    show_window(app, &window, spec);
    sync_hotkey_allowlist(app);
    Ok(window)
}

fn position_stash_overlay(app: &AppHandle, window: &WebviewWindow) {
    if let Some([x, y, w, h]) = load_stash_rect(app) {
        let clamped = clamp_rect_to_work_area(Rect::new(x, y, w, h), primary_work_area(app));
        let _ = window.set_position(Position::Physical(PhysicalPosition::new(
            clamped.x, clamped.y,
        )));
        let _ = window.set_size(Size::Physical(PhysicalSize::new(
            clamped.width.max(100) as u32,
            clamped.height.max(100) as u32,
        )));
    } else {
        let area = primary_work_area(app);
        let _ = window.set_position(Position::Physical(PhysicalPosition::new(area.x, area.y)));
        let _ = window.set_size(Size::Physical(PhysicalSize::new(
            area.width.max(640) as u32,
            area.height.max(480) as u32,
        )));
    }
}

pub fn hide_window(app: &AppHandle, label: &str) -> Result<(), String> {
    if window_spec(label).is_none() {
        return Err(format!("Unknown window label: {label}"));
    }
    if let Some(win) = app.get_webview_window(label) {
        win.hide().map_err(|e| e.to_string())?;
    }
    Ok(())
}

/// Toggle visibility of `label`. Returns `true` if the window is now visible.
pub fn toggle_window(app: &AppHandle, label: &str) -> Result<bool, String> {
    if window_spec(label).is_none() {
        return Err(format!("Unknown window label: {label}"));
    }
    if let Some(win) = app.get_webview_window(label) {
        if win.is_visible().unwrap_or(false) {
            win.hide().map_err(|e| e.to_string())?;
            return Ok(false);
        }
    }
    open_or_focus_window(app, label)?;
    Ok(true)
}

pub fn resize_window(app: &AppHandle, label: &str, width: f64, height: f64) -> Result<(), String> {
    if window_spec(label).is_none() {
        return Err(format!("Unknown window label: {label}"));
    }
    let Some(win) = app.get_webview_window(label) else {
        return Ok(());
    };
    let w = width.clamp(96.0, 1400.0);
    let h = height.clamp(36.0, 900.0);
    win.set_size(Size::Logical(LogicalSize::new(w, h)))
        .map_err(|e| e.to_string())?;
    if let (Ok(pos), Ok(size)) = (win.outer_position(), win.outer_size()) {
        let area = find_work_area_for_rect(
            app,
            Rect::new(pos.x, pos.y, size.width as i32, size.height as i32),
        );
        let clamped = clamp_rect_to_work_area(
            Rect::new(pos.x, pos.y, size.width as i32, size.height as i32),
            area,
        );
        if clamped.x != pos.x || clamped.y != pos.y {
            let _ = win.set_position(Position::Physical(PhysicalPosition::new(
                clamped.x, clamped.y,
            )));
        }
    }
    Ok(())
}

pub fn position_item_preview_window(
    app: &AppHandle,
    window: &WebviewWindow,
    anchor_x: Option<i32>,
    anchor_y: Option<i32>,
) {
    let scale = window.scale_factor().unwrap_or(1.0);
    let (preview_w, preview_h) = match window.outer_size() {
        Ok(s) if s.width >= 120 && s.height >= 80 => (s.width as i32, s.height as i32),
        _ => (
            (364.0 * scale).round() as i32,
            (460.0 * scale).round() as i32,
        ),
    };
    let cursor = poe2_win::get_cursor_pos();
    let (base_x, base_y) = cursor
        .or_else(|| Some((anchor_x?, anchor_y?)))
        .unwrap_or((120, 120));
    let area = find_work_area_for_rect(app, Rect::new(base_x, base_y, 1, 1));
    let desired_x = if base_x + 20 + preview_w > area.x + area.width {
        base_x - preview_w - 16
    } else {
        base_x + 20
    };
    let clamped = clamp_rect_to_work_area(Rect::new(desired_x, base_y, preview_w, preview_h), area);
    let _ = window.set_position(Position::Physical(PhysicalPosition::new(
        clamped.x, clamped.y,
    )));
}

pub fn show_dashboard_tab(app: &AppHandle, tab_index: usize, tab_id: &str) -> Result<(), String> {
    if let Some(state) = app.try_state::<AppState>() {
        if let Ok(mut pending) = state.pending_dashboard_tab.try_write() {
            *pending = Some(tab_index);
        }
    }
    let win = open_or_focus_window(app, "dashboard")?;
    win.emit(
        "navigate-tab",
        json!({
            "index": tab_index,
            "tab": tab_id,
        }),
    )
    .map_err(|e| e.to_string())
}

pub fn open_dashboard_modal(app: &AppHandle, modal: &str) -> Result<(), String> {
    if let Some(state) = app.try_state::<AppState>() {
        if let Ok(mut pending) = state.pending_modal.try_write() {
            *pending = Some(modal.to_string());
        }
    }
    let win = open_or_focus_window(app, "dashboard")?;
    win.emit("open-modal", json!({ "modal": modal }))
        .map_err(|e| e.to_string())
}

pub fn set_window_click_through(app: &AppHandle, label: &str, enabled: bool) -> Result<(), String> {
    if window_spec(label).is_none() {
        return Err(format!("Unknown window label: {label}"));
    }
    let Some(win) = app.get_webview_window(label) else {
        return Ok(());
    };
    win.set_ignore_cursor_events(enabled)
        .map_err(|e| e.to_string())?;
    #[cfg(windows)]
    {
        if let Some(hwnd) = hwnd_of(&win) {
            let _ = poe2_win::set_click_through(hwnd, enabled);
        }
    }
    Ok(())
}

pub fn set_window_always_on_top(app: &AppHandle, label: &str, enabled: bool) -> Result<(), String> {
    if window_spec(label).is_none() {
        return Err(format!("Unknown window label: {label}"));
    }
    let Some(win) = app.get_webview_window(label) else {
        return Ok(());
    };
    win.set_always_on_top(enabled).map_err(|e| e.to_string())?;
    #[cfg(windows)]
    {
        if enabled {
            if let Some(hwnd) = hwnd_of(&win) {
                let _ = poe2_win::set_topmost_no_activate(hwnd);
            }
        }
    }
    Ok(())
}

pub async fn persist_window_geometry(
    app: &AppHandle,
    label: &str,
) -> Result<Option<SavedWindowGeometry>, String> {
    if window_spec(label).is_none() {
        return Err(format!("Unknown window label: {label}"));
    }
    let Some(win) = app.get_webview_window(label) else {
        return Ok(None);
    };
    let pos = win.outer_position().map_err(|e| e.to_string())?;
    let size = win.outer_size().map_err(|e| e.to_string())?;
    let geom = SavedWindowGeometry {
        x: pos.x,
        y: pos.y,
        width: size.width,
        height: size.height,
    };

    if let Some(state) = app.try_state::<AppState>() {
        let val = serde_json::to_value(&geom).map_err(|e| e.to_string())?;
        let mut cfg = state.config.write().await;
        cfg.ui_layout.insert(layout_key(label), val);
        cfg.save(Some(&state.config_path))
            .map_err(|e| e.to_string())?;
    }
    Ok(Some(geom))
}

pub async fn reset_ui_layout(app: &AppHandle) -> Result<(), String> {
    if let Some(state) = app.try_state::<AppState>() {
        let mut cfg = state.config.write().await;
        cfg.ui_layout.retain(|k, _| !k.starts_with("window_"));
        cfg.save(Some(&state.config_path))
            .map_err(|e| e.to_string())?;
    }

    for label in ALL_WINDOW_LABELS {
        if let (Some(win), Some(spec)) = (app.get_webview_window(label), window_spec(label)) {
            if label == "stash-highlight" {
                position_stash_overlay(app, &win);
            } else {
                let _ = win.set_size(Size::Logical(LogicalSize::new(spec.width, spec.height)));
                if spec.centered {
                    let _ = win.center();
                }
            }
        }
    }
    Ok(())
}

/// Clamp a dragged window's top-left position across one or more monitors so at least the
/// drag handle remains reachable without blocking multi-monitor movement.
pub fn clamp_drag_position(
    raw_x: i32,
    raw_y: i32,
    width: i32,
    height: i32,
    monitors: &[Rect],
) -> (i32, i32) {
    if monitors.is_empty() {
        return (raw_x, raw_y);
    }
    let w = width.max(1);
    let h = height.max(1);
    let cx = raw_x + w / 2;
    let cy = raw_y + h / 2;

    let chosen = monitors
        .iter()
        .copied()
        .find(|m| m.contains(cx, cy))
        .unwrap_or_else(|| {
            monitors
                .iter()
                .copied()
                .min_by_key(|m| {
                    let nx = cx.clamp(m.x, m.x + m.width);
                    let ny = cy.clamp(m.y, m.y + m.height);
                    let dx = i64::from(cx - nx);
                    let dy = i64::from(cy - ny);
                    dx * dx + dy * dy
                })
                .unwrap_or(monitors[0])
        });

    let min_visible_x = w.clamp(32, 64);
    let min_visible_y = h.clamp(24, 36);
    let min_x = chosen.x - w + min_visible_x;
    let max_x = chosen.x + chosen.width - min_visible_x;
    let min_y = chosen.y;
    let max_y = chosen.y + (chosen.height - min_visible_y).max(0);
    (raw_x.clamp(min_x, max_x), raw_y.clamp(min_y, max_y))
}

/// Start a native 120Hz cursor-polling drag loop on Windows so overlay dragging never gets
/// stuck inside `tao`'s `WM_NCLBUTTONDOWN` modal loop over Path of Exile 2.
/// Returns `Ok(true)` when handled natively, or `Ok(false)` when frontend should fall back.
pub async fn begin_window_drag(
    app: &AppHandle,
    state: &AppState,
    label: &str,
) -> Result<bool, String> {
    let spec = window_spec(label).ok_or_else(|| format!("Unknown window label: {label}"))?;
    if spec.click_through {
        return Err(format!(
            "Window '{label}' is click-through and cannot be dragged"
        ));
    }

    #[cfg(windows)]
    {
        let Some(win) = app.get_webview_window(label) else {
            return Ok(true);
        };
        let Some(hwnd) = hwnd_of(&win) else {
            return Ok(true);
        };
        if !poe2_win::is_left_mouse_button_down() {
            return Ok(true);
        }
        let Some((cursor_x, cursor_y)) = poe2_win::get_cursor_pos() else {
            return Ok(true);
        };
        let Some(rect) = poe2_win::get_window_rect(hwnd) else {
            return Ok(true);
        };
        let monitors: Vec<Rect> = app
            .available_monitors()
            .ok()
            .map(|list| {
                list.into_iter()
                    .map(|m| {
                        let p = m.position();
                        let s = m.size();
                        Rect::new(p.x, p.y, s.width as i32, s.height as i32)
                    })
                    .collect()
            })
            .unwrap_or_default();

        let offset_x = cursor_x - rect.x;
        let offset_y = cursor_y - rect.y;
        let keep_topmost = win.is_always_on_top().unwrap_or(spec.always_on_top);
        let my_gen = state.drag_gen.fetch_add(1, Ordering::SeqCst) + 1;
        let app_h = app.clone();
        let label_owned = label.to_string();

        tauri::async_runtime::spawn(async move {
            let mut last_x = rect.x;
            let mut last_y = rect.y;
            let mut moved = false;
            let mut interval = tokio::time::interval(Duration::from_millis(8));
            loop {
                interval.tick().await;
                let still_active = app_h
                    .try_state::<AppState>()
                    .is_some_and(|s| s.drag_gen.load(Ordering::SeqCst) == my_gen);
                if !still_active || !poe2_win::is_left_mouse_button_down() {
                    break;
                }
                let Some((cx, cy)) = poe2_win::get_cursor_pos() else {
                    break;
                };
                let (nx, ny) = clamp_drag_position(
                    cx - offset_x,
                    cy - offset_y,
                    rect.width,
                    rect.height,
                    &monitors,
                );
                if nx != last_x || ny != last_y {
                    last_x = nx;
                    last_y = ny;
                    moved = true;
                    let _ = app_h.run_on_main_thread(move || {
                        let _ = poe2_win::move_window_no_activate(hwnd, nx, ny, keep_topmost);
                    });
                }
            }
            if moved {
                let _ = persist_window_geometry(&app_h, &label_owned).await;
            }
        });
        Ok(true)
    }

    #[cfg(not(windows))]
    {
        let _ = (app, state);
        Ok(false)
    }
}

/// Cancel any active native drag loop immediately.
pub fn end_window_drag(state: &AppState) {
    state.drag_gen.fetch_add(1, Ordering::SeqCst);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clamp_drag_position_handles_single_and_multimonitor() {
        let primary = Rect::new(0, 0, 1920, 1080);
        let left_secondary = Rect::new(-1920, 0, 1920, 1080);

        // Single monitor: top bar stays reachable and right edge keeps >= 64px visible.
        let (x, y) = clamp_drag_position(2500, -120, 560, 76, &[primary]);
        assert_eq!(x, 1920 - 64);
        assert_eq!(y, 0);

        // Multi-monitor negative X: dragging onto left monitor is preserved.
        let (mx, my) = clamp_drag_position(-800, 120, 560, 76, &[primary, left_secondary]);
        assert_eq!(mx, -800);
        assert_eq!(my, 120);

        // Bottom edge keeps top drag strip inside viewport.
        let (_, by) = clamp_drag_position(300, 2000, 560, 76, &[primary]);
        assert_eq!(by, 1080 - 36);
    }

    #[test]
    fn all_seven_windows_have_valid_specs_and_routes() {
        assert_eq!(ALL_WINDOW_LABELS.len(), 7);
        for label in ALL_WINDOW_LABELS {
            let spec = window_spec(label).expect("spec exists");
            assert_eq!(spec.label, label);
            assert_eq!(window_route(label), Some(spec.route));
            assert!(spec.route.starts_with("#/"));
            assert!(spec.width > 0.0 && spec.height > 0.0);
        }
        assert_eq!(window_route("price-overlay"), Some("#/overlay"));
        assert_eq!(window_route("ingame-dock"), Some("#/dock"));
        assert_eq!(window_route("unknown"), None);
    }

    #[test]
    fn saved_geometry_clamps_to_work_area() {
        let work = Rect::new(0, 0, 1920, 1080);
        let offscreen = SavedWindowGeometry {
            x: 5000,
            y: -400,
            width: 800,
            height: 600,
        };
        let clamped = clamp_saved_geometry(&offscreen, work);
        assert!(clamped.x >= work.x && clamped.x + clamped.width <= work.x + work.width);
        assert!(clamped.y >= work.y && clamped.y + clamped.height <= work.y + work.height);
    }

    #[test]
    fn transparent_overlay_windows_are_frameless_and_shadowless() {
        for label in [
            "ingame-dock",
            "price-overlay",
            "item-preview",
            "stash-highlight",
        ] {
            let spec = window_spec(label).expect("spec exists");
            assert!(spec.transparent, "{label} should be transparent");
            assert!(!spec.decorations, "{label} should be undecorated");
            assert!(spec.is_overlay, "{label} should be an overlay");
        }
        let preview = window_spec("item-preview").expect("item-preview spec exists");
        assert_eq!(preview.width, 364.0);
        assert_eq!(preview.height, 460.0);
    }

    #[test]
    fn in_flight_window_guard_blocks_concurrent_label_and_releases_on_drop() {
        let first = InFlightWindowGuard::try_acquire("item-preview");
        assert!(first.is_some(), "first acquisition should succeed");
        assert!(
            InFlightWindowGuard::try_acquire("item-preview").is_none(),
            "concurrent acquisition for same label must be rejected"
        );
        let other = InFlightWindowGuard::try_acquire("price-overlay");
        assert!(other.is_some(), "different window label must not block");
        drop(other);
        drop(first);
        assert!(
            InFlightWindowGuard::try_acquire("item-preview").is_some(),
            "label must be acquirable again after guard drop"
        );
    }
}

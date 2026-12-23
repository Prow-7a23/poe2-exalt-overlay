//! PoE2 Exalt Overlay v2.0 Windows native hotkey, input, clipboard, overlay, and geometry helpers.
//!
//! Strictly uses focus-gated `RegisterHotKey` + `SetWinEventHook(EVENT_SYSTEM_FOREGROUND)`.
//! Never installs `WH_KEYBOARD_LL` hooks.

pub mod chat;
pub mod error;
pub mod geometry;
pub mod hotkey;
pub mod window_match;

#[cfg(not(windows))]
mod stub;
#[cfg(windows)]
mod win32;

#[cfg(windows)]
pub mod platform {
    pub const IS_WINDOWS: bool = true;
    pub use crate::win32::*;
}

#[cfg(not(windows))]
pub mod platform {
    pub const IS_WINDOWS: bool = false;
    pub use crate::stub::*;
}

pub use chat::{
    default_quick_replies, format_hideout_command, format_whisper_command, format_worldmap_command,
    sanitize_chat_message, sanitize_chat_message_with_limit, sanitize_quick_replies,
    validate_quick_reply_preset, DEFAULT_QUICK_REPLIES, MAX_CHAT_MESSAGE_LEN,
    MAX_QUICK_REPLY_PRESETS,
};
pub use error::{Result, WinError};
pub use geometry::{
    cell_to_pixel_rect, clamp_rect_to_work_area, pixel_to_cell, Rect, StashGridConfig,
};
pub use hotkey::{
    parse_hotkey, HotkeyBinding, HotkeyId, Modifiers, MOD_ALT, MOD_CONTROL, MOD_NOREPEAT,
    MOD_SHIFT, MOD_WIN, VK_U, WM_HOTKEY,
};
pub use platform::{
    apply_overlay_styles, bring_window_to_front, disable_win11_rounded_corners, find_poe2_hwnd,
    focus_poe2_window, get_clipboard_sequence_number, get_cursor_pos, get_foreground_window_info,
    get_window_rect, is_current_process_elevated, is_left_mouse_button_down,
    move_window_no_activate, play_alert_sound, read_clipboard_text, send_copy_item_chord,
    send_hideout_or_return, send_poe2_chat_command, send_poe2_key, set_click_through,
    set_topmost_no_activate, set_window_topmost, show_no_activate, write_clipboard_text,
    ClipboardGuard, HotkeyManager, LegacyInstanceGuard, IS_WINDOWS,
};
pub use window_match::{
    focus_hotkeys_should_be_active, is_poe2_exe_name, is_poe2_title, is_poe2_window,
    ForegroundWindowInfo, POE2_EXE_NAMES, POE_WINDOW_CLASS,
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn serde_round_trip_core_types() {
        let binding = HotkeyBinding::parse(HotkeyId::OpenTrade, "Ctrl+Alt+D").unwrap();
        let json = serde_json::to_string(&binding).unwrap();
        let back: HotkeyBinding = serde_json::from_str(&json).unwrap();
        assert_eq!(back, binding);

        let grid = StashGridConfig::quad([0.01, 0.14, 0.34, 0.60]);
        let gjson = serde_json::to_string(&grid).unwrap();
        let gback: StashGridConfig = serde_json::from_str(&gjson).unwrap();
        assert_eq!(gback, grid);

        let rect = Rect::new(-1920, 0, 400, 300);
        let rjson = serde_json::to_string(&rect).unwrap();
        let rback: Rect = serde_json::from_str(&rjson).unwrap();
        assert_eq!(rback, rect);
    }

    #[cfg(not(windows))]
    #[test]
    fn stub_surface_is_safe_on_non_windows() {
        use std::sync::mpsc;

        const { assert!(!IS_WINDOWS) };
        assert!(!is_current_process_elevated());
        assert_eq!(find_poe2_hwnd(), None);
        assert!(matches!(
            focus_poe2_window(),
            Err(WinError::UnsupportedPlatform)
        ));
        assert_eq!(get_cursor_pos(), None);
        assert_eq!(get_clipboard_sequence_number(), 0);
        assert!(!get_foreground_window_info().is_poe2);

        let (tx, _rx) = mpsc::channel();
        let mut mgr = HotkeyManager::start(vec![], vec![123], tx).unwrap();
        mgr.set_allowlisted_hwnds(vec![456]).unwrap();
        mgr.update_bindings(vec![]).unwrap();
        mgr.stop();

        assert!(matches!(
            send_copy_item_chord(true),
            Err(WinError::UnsupportedPlatform)
        ));
        assert!(matches!(
            send_poe2_chat_command("/hideout"),
            Err(WinError::UnsupportedPlatform)
        ));
        assert!(matches!(
            send_hideout_or_return(true),
            Err(WinError::UnsupportedPlatform)
        ));
        assert!(matches!(
            read_clipboard_text(),
            Err(WinError::UnsupportedPlatform)
        ));
        assert!(matches!(
            write_clipboard_text("x"),
            Err(WinError::UnsupportedPlatform)
        ));
        let mut clip = ClipboardGuard::save().unwrap();
        assert_eq!(clip.saved_text(), None);
        clip.restore().unwrap();

        apply_overlay_styles(1, true).unwrap();
        show_no_activate(1).unwrap();
        set_click_through(1, false).unwrap();
        set_topmost_no_activate(1).unwrap();
        assert_eq!(get_window_rect(1), None);
        assert!(!is_left_mouse_button_down());
        move_window_no_activate(1, 10, 20, true).unwrap();
        set_window_topmost(1, true).unwrap();
        bring_window_to_front(1, false).unwrap();
        disable_win11_rounded_corners(1).unwrap();
        play_alert_sound(None).unwrap();
        let _guard = LegacyInstanceGuard::try_acquire().unwrap().unwrap();
    }
}

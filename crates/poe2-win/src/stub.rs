//! Non-Windows stub implementations sharing the exact public API of `win32.rs`.
//!
//! Keeps downstream crates (`src-tauri`, tests, CLI) free of `#[cfg(windows)]` clutter
//! when compiling or running tests on Linux/macOS.

use crate::error::{Result, WinError};
use crate::geometry::Rect;
use crate::hotkey::{HotkeyBinding, HotkeyId};
use crate::window_match::ForegroundWindowInfo;
use std::collections::HashSet;
use std::path::Path;
use std::sync::mpsc::Sender;
use std::sync::{Arc, Mutex};

/// Focus-gated hotkey manager stub (no-op on non-Windows targets).
#[derive(Debug)]
pub struct HotkeyManager {
    bindings: Arc<Mutex<Vec<HotkeyBinding>>>,
    allowlisted_hwnds: Arc<Mutex<HashSet<isize>>>,
    _tx: Sender<HotkeyId>,
    stopped: bool,
}

impl HotkeyManager {
    /// Create a stub hotkey manager that never registers OS hotkeys.
    pub fn start(
        bindings: Vec<HotkeyBinding>,
        allowlisted_hwnds: Vec<isize>,
        tx: Sender<HotkeyId>,
    ) -> Result<Self> {
        let allow_set = allowlisted_hwnds.into_iter().filter(|&h| h != 0).collect();
        Ok(Self {
            bindings: Arc::new(Mutex::new(bindings)),
            allowlisted_hwnds: Arc::new(Mutex::new(allow_set)),
            _tx: tx,
            stopped: false,
        })
    }

    /// Replace the allow-listed overlay HWND set (stored locally on non-Windows).
    pub fn set_allowlisted_hwnds(&self, hwnds: Vec<isize>) -> Result<()> {
        let mut guard = self
            .allowlisted_hwnds
            .lock()
            .map_err(|_| WinError::HotkeyThread("allowlist lock poisoned".into()))?;
        *guard = hwnds.into_iter().filter(|&h| h != 0).collect();
        Ok(())
    }

    /// Replace the configured hotkey bindings (stored locally on non-Windows).
    pub fn update_bindings(&self, bindings: Vec<HotkeyBinding>) -> Result<()> {
        let mut guard = self
            .bindings
            .lock()
            .map_err(|_| WinError::HotkeyThread("bindings lock poisoned".into()))?;
        *guard = bindings;
        Ok(())
    }

    /// Stop the stub manager (idempotent no-op).
    pub fn stop(&mut self) {
        self.stopped = true;
    }
}

impl Drop for HotkeyManager {
    fn drop(&mut self) {
        self.stop();
    }
}

/// Returns empty foreground window info on non-Windows targets.
pub fn get_foreground_window_info() -> ForegroundWindowInfo {
    ForegroundWindowInfo::default()
}

/// Always returns `false` on non-Windows targets.
pub fn is_current_process_elevated() -> bool {
    false
}

/// Always returns `None` on non-Windows targets.
pub fn find_poe2_hwnd() -> Option<isize> {
    None
}

/// Returns [`WinError::UnsupportedPlatform`] on non-Windows targets.
pub fn focus_poe2_window() -> Result<()> {
    Err(WinError::UnsupportedPlatform)
}

/// Always returns `None` on non-Windows targets.
pub fn get_cursor_pos() -> Option<(i32, i32)> {
    None
}

/// Always returns `0` on non-Windows targets.
pub fn get_clipboard_sequence_number() -> u32 {
    0
}

/// Returns [`WinError::UnsupportedPlatform`] on non-Windows targets.
pub fn send_copy_item_chord(_extended: bool) -> Result<()> {
    Err(WinError::UnsupportedPlatform)
}

/// Returns [`WinError::UnsupportedPlatform`] on non-Windows targets.
pub fn send_poe2_key(_vk: u32) -> Result<()> {
    Err(WinError::UnsupportedPlatform)
}

/// Returns [`WinError::UnsupportedPlatform`] on non-Windows targets.
pub fn read_clipboard_text() -> Result<Option<String>> {
    Err(WinError::UnsupportedPlatform)
}

/// Returns [`WinError::UnsupportedPlatform`] on non-Windows targets.
pub fn write_clipboard_text(_text: &str) -> Result<()> {
    Err(WinError::UnsupportedPlatform)
}

/// No-op clipboard guard stub for non-Windows targets.
#[derive(Debug, Default)]
pub struct ClipboardGuard {
    previous: Option<String>,
    restored: bool,
}

impl ClipboardGuard {
    /// Create a stub guard without accessing any OS clipboard.
    pub fn save() -> Result<Self> {
        Ok(Self {
            previous: None,
            restored: false,
        })
    }

    /// Borrow the saved text (always `None` on non-Windows).
    pub fn saved_text(&self) -> Option<&str> {
        self.previous.as_deref()
    }

    /// Mark the stub guard as restored (no-op).
    pub fn restore(&mut self) -> Result<()> {
        self.restored = true;
        Ok(())
    }
}

impl Drop for ClipboardGuard {
    fn drop(&mut self) {
        self.restored = true;
    }
}

/// Returns [`WinError::UnsupportedPlatform`] on non-Windows targets.
pub fn send_poe2_chat_command(_cmd: &str) -> Result<()> {
    Err(WinError::UnsupportedPlatform)
}

/// Returns [`WinError::UnsupportedPlatform`] on non-Windows targets.
pub fn send_hideout_or_return(_in_hideout: bool) -> Result<()> {
    Err(WinError::UnsupportedPlatform)
}

/// No-op overlay style helper on non-Windows targets.
pub fn apply_overlay_styles(_hwnd: isize, _click_through: bool) -> Result<()> {
    Ok(())
}

/// No-op show helper on non-Windows targets.
pub fn show_no_activate(_hwnd: isize) -> Result<()> {
    Ok(())
}

/// No-op click-through helper on non-Windows targets.
pub fn set_click_through(_hwnd: isize, _enabled: bool) -> Result<()> {
    Ok(())
}

/// No-op topmost helper on non-Windows targets.
pub fn set_topmost_no_activate(_hwnd: isize) -> Result<()> {
    Ok(())
}

/// Always returns `None` on non-Windows targets.
pub fn get_window_rect(_hwnd: isize) -> Option<Rect> {
    None
}

/// Always returns `false` on non-Windows targets.
pub fn is_left_mouse_button_down() -> bool {
    false
}

/// No-op move helper on non-Windows targets.
pub fn move_window_no_activate(_hwnd: isize, _x: i32, _y: i32, _keep_topmost: bool) -> Result<()> {
    Ok(())
}

/// No-op topmost toggle helper on non-Windows targets.
pub fn set_window_topmost(_hwnd: isize, _topmost: bool) -> Result<()> {
    Ok(())
}

/// No-op bring-to-front helper on non-Windows targets.
pub fn bring_window_to_front(_hwnd: isize, _topmost: bool) -> Result<()> {
    Ok(())
}

/// No-op Windows 11 corner helper on non-Windows targets.
pub fn disable_win11_rounded_corners(_hwnd: isize) -> Result<()> {
    Ok(())
}

/// No-op alert sound helper on non-Windows targets.
pub fn play_alert_sound(_wav_path: Option<&Path>) -> Result<()> {
    Ok(())
}

/// No-op single-instance mutex guard stub on non-Windows targets.
#[derive(Debug)]
pub struct LegacyInstanceGuard;

impl LegacyInstanceGuard {
    /// Always succeeds on non-Windows targets.
    pub fn try_acquire() -> Result<Option<Self>> {
        Ok(Some(Self))
    }
}

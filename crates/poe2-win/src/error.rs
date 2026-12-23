//! Error types for Win32 overlay, hotkey, clipboard, and input helpers.

use thiserror::Error;

/// Crate-wide result alias for `poe2-win` operations.
pub type Result<T> = std::result::Result<T, WinError>;

/// Errors produced by `poe2-win` platform operations.
#[derive(Debug, Error)]
pub enum WinError {
    /// Operation requires Windows and was invoked on a non-Windows target.
    #[error("unsupported platform: Win32 operations require Windows")]
    UnsupportedPlatform,
    /// Hotkey specification could not be parsed into a Win32 `(modifiers, vk)` pair.
    #[error("invalid hotkey binding: {0}")]
    InvalidHotkey(String),
    /// Raw Win32 API failure with captured `GetLastError()` or HRESULT code.
    #[error("Win32 API `{api}` failed (code {code:#010x})")]
    Api { api: &'static str, code: u32 },
    /// Clipboard remained locked after bounded retries.
    #[error("clipboard unavailable after retries")]
    ClipboardBusy,
    /// Clipboard text could not be decoded as UTF-16.
    #[error("clipboard data is not valid UTF-16 text")]
    ClipboardFormat,
    /// Path of Exile 2 is not currently the foreground window.
    #[error("PoE 2 window is not in the foreground")]
    NotForeground,
    /// Chat command was empty after sanitization.
    #[error("empty or invalid chat command")]
    InvalidChatCommand,
    /// Target PoE 2 window is elevated while this process is not (UIPI blocks `SendInput`).
    #[error("UIPI elevation mismatch: PoE 2 is elevated while overlay is not")]
    ElevationMismatch,
    /// Provided window handle (`HWND`) was null/zero.
    #[error("invalid window handle (HWND 0)")]
    InvalidWindowHandle,
    /// Hotkey message-pump thread failed to start or register.
    #[error("hotkey manager thread failed: {0}")]
    HotkeyThread(String),
    /// Standard I/O error.
    #[error("IO error: {0}")]
    Io(#[from] std::io::Error),
}

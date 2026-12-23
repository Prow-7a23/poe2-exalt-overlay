//! Window class, title, and executable matching for Path of Exile 2.

use serde::{Deserialize, Serialize};
use std::collections::HashSet;

/// Win32 window class registered by the Path of Exile 2 client.
pub const POE_WINDOW_CLASS: &str = "POEWindowClass";

/// Known Path of Exile / Path of Exile 2 executable names (ASCII case-insensitive).
pub const POE2_EXE_NAMES: &[&str] = &[
    "PathOfExileSteam.exe",
    "PathOfExile.exe",
    "PathOfExile_KG.exe",
    "PathOfExile_x64.exe",
    "PathOfExile2.exe",
    "PathOfExile2Steam.exe",
];

/// Metadata snapshot of the foreground OS window.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct ForegroundWindowInfo {
    pub hwnd: isize,
    pub title: String,
    pub class_name: String,
    pub exe_name: String,
    pub pid: u32,
    pub is_poe2: bool,
    pub is_elevated: bool,
}

/// Returns `true` if a window title contains `"path of exile 2"` (ASCII case-insensitive),
/// matching `poe2_exalt_overlay/win_hook.py:is_poe2_title`.
pub fn is_poe2_title(title: &str) -> bool {
    title
        .trim()
        .to_ascii_lowercase()
        .contains("path of exile 2")
}

/// Returns `true` if an executable filename or full path matches a known PoE 2 executable
/// (ASCII case-insensitive).
pub fn is_poe2_exe_name(name_or_path: &str) -> bool {
    let trimmed = name_or_path.trim();
    if trimmed.is_empty() {
        return false;
    }
    let base = trimmed.rsplit(['\\', '/']).next().unwrap_or(trimmed);
    POE2_EXE_NAMES
        .iter()
        .any(|candidate| base.eq_ignore_ascii_case(candidate))
}

/// Returns `true` if window metadata identifies an authentic PoE 2 game window.
///
/// Requires `POEWindowClass` so browsers or editors with `"Path of Exile 2"` in their
/// title never trigger focus-gated hotkeys.
pub fn is_poe2_window(class_name: &str, title: &str, exe_name: &str) -> bool {
    if !class_name.trim().eq_ignore_ascii_case(POE_WINDOW_CLASS) {
        return false;
    }
    is_poe2_exe_name(exe_name) || is_poe2_title(title)
}

/// Returns `true` when focus-gated hotkeys should remain registered for the given foreground window.
pub fn focus_hotkeys_should_be_active(
    fg_hwnd: isize,
    is_poe2: bool,
    allowlisted_hwnds: &HashSet<isize>,
) -> bool {
    is_poe2 || (fg_hwnd != 0 && allowlisted_hwnds.contains(&fg_hwnd))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn title_matching_cases() {
        assert!(is_poe2_title("Path of Exile 2"));
        assert!(is_poe2_title("  PATH OF EXILE 2  "));
        assert!(is_poe2_title("Path of Exile 2 (DirectX12)"));
        assert!(!is_poe2_title("Path of Exile"));
        assert!(!is_poe2_title(""));
        assert!(!is_poe2_title("Notepad"));
    }

    #[test]
    fn exe_name_matching_cases() {
        for exe in POE2_EXE_NAMES {
            assert!(is_poe2_exe_name(exe), "expected match for {exe}");
            assert!(
                is_poe2_exe_name(&exe.to_ascii_lowercase()),
                "expected lowercase match for {exe}"
            );
            assert!(
                is_poe2_exe_name(&exe.to_ascii_uppercase()),
                "expected uppercase match for {exe}"
            );
        }
        assert!(is_poe2_exe_name(
            r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\PathOfExileSteam.exe"
        ));
        assert!(is_poe2_exe_name("/games/poe2/PathOfExile2Steam.exe"));
        assert!(!is_poe2_exe_name("chrome.exe"));
        assert!(!is_poe2_exe_name("PathOfExile2Launcher.exe"));
        assert!(!is_poe2_exe_name(""));
    }

    #[test]
    fn window_matching_requires_poe_class() {
        assert!(is_poe2_window(
            POE_WINDOW_CLASS,
            "Path of Exile 2",
            "PathOfExileSteam.exe"
        ));
        assert!(is_poe2_window(POE_WINDOW_CLASS, "Path of Exile 2", ""));
        assert!(is_poe2_window(
            "poewindowclass",
            "Custom Title",
            "PathOfExile2.exe"
        ));
        assert!(!is_poe2_window(
            "Chrome_WidgetWin_1",
            "Path of Exile 2 Trade",
            "chrome.exe"
        ));
        assert!(!is_poe2_window(
            "Notepad",
            "Path of Exile 2 notes.txt",
            "notepad.exe"
        ));
    }

    #[test]
    fn focus_gating_allows_poe2_and_allowlisted_only() {
        let allow: HashSet<isize> = [101, 202].into_iter().collect();
        assert!(focus_hotkeys_should_be_active(999, true, &allow));
        assert!(focus_hotkeys_should_be_active(101, false, &allow));
        assert!(!focus_hotkeys_should_be_active(303, false, &allow));
        assert!(!focus_hotkeys_should_be_active(0, false, &allow));
    }
}

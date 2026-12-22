//! PoE2 Exalt Overlay v2.0 Windows native Win32 hooks and overlays (Phase 2).

#[cfg(windows)]
pub mod platform {
    pub const IS_WINDOWS: bool = true;
}

#[cfg(not(windows))]
pub mod platform {
    pub const IS_WINDOWS: bool = false;
}

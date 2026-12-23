//! Cross-platform hotkey parsing and identifiers matching `poe2_exalt_overlay/win_hook.py`.

use serde::{Deserialize, Serialize};
use std::ops::{BitAnd, BitOr, BitOrAssign};

/// Win32 `WM_HOTKEY` window/thread message identifier.
pub const WM_HOTKEY: u32 = 0x0312;

/// Win32 `RegisterHotKey` modifier bit for Alt.
pub const MOD_ALT: u32 = 0x0001;
/// Win32 `RegisterHotKey` modifier bit for Control.
pub const MOD_CONTROL: u32 = 0x0002;
/// Win32 `RegisterHotKey` modifier bit for Shift.
pub const MOD_SHIFT: u32 = 0x0004;
/// Win32 `RegisterHotKey` modifier bit for Windows / Super key.
pub const MOD_WIN: u32 = 0x0008;
/// Win32 `RegisterHotKey` modifier bit disabling auto-repeat while held.
pub const MOD_NOREPEAT: u32 = 0x4000;

/// Win32 virtual-key code for `U` (PoE 2 World Map default).
pub const VK_U: u32 = 0x55;

/// Logical hotkey identifiers supported by PoE2 Exalt Overlay.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[repr(i32)]
pub enum HotkeyId {
    /// Price-check item under cursor (`Ctrl+D` default, focus-gated to PoE 2 / overlay).
    PriceCheck = 1,
    /// Open Trade2 search for item under cursor (`Ctrl+Alt+D` default, focus-gated).
    OpenTrade = 2,
    /// Open quick search popup (`Ctrl+Shift+D` default, focus-gated).
    QuickSearch = 3,
    /// Toggle dashboard overlay (`F9` default, always globally registered).
    ToggleDashboard = 4,
    /// Return to hideout or open World Map (`F5` default, focus-gated).
    Hideout = 5,
}

impl HotkeyId {
    /// All hotkey identifiers in registration order.
    pub const ALL: [HotkeyId; 5] = [
        HotkeyId::PriceCheck,
        HotkeyId::OpenTrade,
        HotkeyId::QuickSearch,
        HotkeyId::ToggleDashboard,
        HotkeyId::Hideout,
    ];

    /// Numeric Win32 `RegisterHotKey` identifier.
    pub fn as_id(self) -> i32 {
        self as i32
    }

    /// Recover a `HotkeyId` from a Win32 `WM_HOTKEY` `wParam` value.
    pub fn from_id(id: i32) -> Option<Self> {
        match id {
            1 => Some(Self::PriceCheck),
            2 => Some(Self::OpenTrade),
            3 => Some(Self::QuickSearch),
            4 => Some(Self::ToggleDashboard),
            5 => Some(Self::Hideout),
            _ => None,
        }
    }

    /// Returns `true` for hotkeys that stay registered regardless of foreground window.
    ///
    /// Only `ToggleDashboard` stays globally registered; gameplay hotkeys are strictly
    /// focus-gated to PoE 2 or an allow-listed overlay HWND.
    pub fn is_global(self) -> bool {
        matches!(self, Self::ToggleDashboard)
    }

    /// Default hotkey string matching `poe2_exalt_overlay/config.py`.
    pub fn default_binding_str(self) -> &'static str {
        match self {
            Self::PriceCheck => "Ctrl+D",
            Self::OpenTrade => "Ctrl+Alt+D",
            Self::QuickSearch => "Ctrl+Shift+D",
            Self::ToggleDashboard => "F9",
            Self::Hideout => "F5",
        }
    }
}

/// Bitflag wrapper for Win32 `RegisterHotKey` modifier bits.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Modifiers(u32);

impl Modifiers {
    pub const NONE: Self = Self(0);
    pub const ALT: Self = Self(MOD_ALT);
    pub const CONTROL: Self = Self(MOD_CONTROL);
    pub const SHIFT: Self = Self(MOD_SHIFT);
    pub const WIN: Self = Self(MOD_WIN);
    pub const NOREPEAT: Self = Self(MOD_NOREPEAT);

    /// Construct directly from raw Win32 modifier bits.
    pub const fn from_bits(bits: u32) -> Self {
        Self(bits)
    }

    /// Raw Win32 modifier bits.
    pub const fn bits(self) -> u32 {
        self.0
    }

    /// Returns `true` when no modifier bits are set.
    pub const fn is_empty(self) -> bool {
        self.0 == 0
    }

    /// Returns `true` if all bits in `other` are set in `self`.
    pub const fn contains(self, other: Self) -> bool {
        (self.0 & other.0) == other.0
    }

    /// Set all bits from `other`.
    pub fn insert(&mut self, other: Self) {
        self.0 |= other.0;
    }

    /// Clear all bits from `other`.
    pub fn remove(&mut self, other: Self) {
        self.0 &= !other.0;
    }

    /// Return a copy without the `MOD_NOREPEAT` bit.
    pub const fn without_norepeat(self) -> Self {
        Self(self.0 & !MOD_NOREPEAT)
    }
}

impl BitOr for Modifiers {
    type Output = Self;

    fn bitor(self, rhs: Self) -> Self::Output {
        Self(self.0 | rhs.0)
    }
}

impl BitOrAssign for Modifiers {
    fn bitor_assign(&mut self, rhs: Self) {
        self.0 |= rhs.0;
    }
}

impl BitAnd for Modifiers {
    type Output = Self;

    fn bitand(self, rhs: Self) -> Self::Output {
        Self(self.0 & rhs.0)
    }
}

/// A parsed hotkey bound to a logical [`HotkeyId`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct HotkeyBinding {
    pub id: HotkeyId,
    pub modifiers: Modifiers,
    pub vk: u32,
}

impl HotkeyBinding {
    /// Construct a binding from explicit modifier flags and Win32 virtual key code.
    pub const fn new(id: HotkeyId, modifiers: Modifiers, vk: u32) -> Self {
        Self { id, modifiers, vk }
    }

    /// Parse a human-readable hotkey string (e.g. `"Ctrl+Alt+D"`, `"F9"`) for `id`.
    pub fn parse(id: HotkeyId, spec: &str) -> Option<Self> {
        let (mods, vk) = parse_hotkey(spec)?;
        Some(Self {
            id,
            modifiers: Modifiers::from_bits(mods),
            vk,
        })
    }

    /// Raw Win32 modifier flags including `MOD_NOREPEAT` when present.
    pub const fn raw_modifiers(&self) -> u32 {
        self.modifiers.bits()
    }
}

fn special_vk(token: &str) -> Option<u32> {
    let vk = match token {
        "SPACE" => 0x20,
        "TAB" => 0x09,
        "ENTER" | "RETURN" => 0x0D,
        "ESC" | "ESCAPE" => 0x1B,
        "BACKSPACE" | "BS" => 0x08,
        "DELETE" | "DEL" => 0x2E,
        "INSERT" | "INS" => 0x2D,
        "HOME" => 0x24,
        "END" => 0x23,
        "PAGEUP" | "PGUP" => 0x21,
        "PAGEDOWN" | "PGDN" => 0x22,
        "UP" => 0x26,
        "DOWN" => 0x28,
        "LEFT" => 0x25,
        "RIGHT" => 0x27,
        "PAUSE" => 0x13,
        "CAPSLOCK" => 0x14,
        "PRINTSCREEN" | "PRTSC" => 0x2C,
        _ => return parse_function_or_numpad_vk(token),
    };
    Some(vk)
}

fn parse_function_or_numpad_vk(token: &str) -> Option<u32> {
    if let Some(rest) = token.strip_prefix('F') {
        if !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()) {
            let n: u32 = rest.parse().ok()?;
            if (1..=24).contains(&n) {
                return Some(0x70 + (n - 1));
            }
        }
        return None;
    }
    if let Some(rest) = token.strip_prefix("NUMPAD") {
        if rest.len() == 1 {
            let b = rest.as_bytes()[0];
            if b.is_ascii_digit() {
                return Some(0x60 + u32::from(b - b'0'));
            }
        }
        return None;
    }
    None
}

/// Parse a hotkey string such as `"Ctrl+Alt+D"` into a Win32 `(modifiers, vk)` pair.
///
/// Mirrors `poe2_exalt_overlay/win_hook.py:parse_hotkey`:
/// - Always sets `MOD_NOREPEAT` (`0x4000`).
/// - Recognizes `CTRL`/`CONTROL` (`0x2`), `ALT` (`0x1`), `SHIFT` (`0x4`), `WIN`/`SUPER` (`0x8`).
/// - Rejects unknown modifier tokens, empty segments, and non-ASCII keys.
/// - Supports `A`-`Z`, `0`-`9`, `F1`-`F24`, `NUMPAD0`-`NUMPAD9`, `Space`, `Tab`, `Enter`,
///   `Esc`/`Escape`, navigation/editing keys.
pub fn parse_hotkey(hotkey: &str) -> Option<(u32, u32)> {
    let trimmed = hotkey.trim();
    if trimmed.is_empty() {
        return None;
    }

    let mut parts: Vec<String> = Vec::new();
    for raw_part in trimmed.split('+') {
        let part = raw_part.trim();
        if part.is_empty() {
            return None;
        }
        parts.push(part.to_ascii_uppercase());
    }

    let (key_token, mod_tokens) = parts.split_last()?;
    let mut mods = MOD_NOREPEAT;
    for mod_tok in mod_tokens {
        match mod_tok.as_str() {
            "CTRL" | "CONTROL" => mods |= MOD_CONTROL,
            "ALT" => mods |= MOD_ALT,
            "SHIFT" => mods |= MOD_SHIFT,
            "WIN" | "SUPER" => mods |= MOD_WIN,
            _ => return None,
        }
    }

    if let Some(vk) = special_vk(key_token) {
        return Some((mods, vk));
    }
    if key_token.len() == 1 {
        let b = key_token.as_bytes()[0];
        if b.is_ascii_alphanumeric() {
            return Some((mods, u32::from(b)));
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_valid_combos_and_modifiers() {
        assert_eq!(
            parse_hotkey("Ctrl+Alt+D"),
            Some((MOD_NOREPEAT | MOD_CONTROL | MOD_ALT, u32::from(b'D')))
        );
        assert_eq!(
            parse_hotkey("control + shift + d"),
            Some((MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT, u32::from(b'D')))
        );
        assert_eq!(
            parse_hotkey("Win+Super+0"),
            Some((MOD_NOREPEAT | MOD_WIN, u32::from(b'0')))
        );
        assert_eq!(
            parse_hotkey("Alt+9"),
            Some((MOD_NOREPEAT | MOD_ALT, u32::from(b'9')))
        );
        assert_eq!(
            parse_hotkey("ctrl+i"),
            Some((MOD_NOREPEAT | MOD_CONTROL, 0x49))
        );
    }

    #[test]
    fn parse_function_and_special_keys() {
        assert_eq!(parse_hotkey("F1"), Some((MOD_NOREPEAT, 0x70)));
        assert_eq!(parse_hotkey("F5"), Some((MOD_NOREPEAT, 0x74)));
        assert_eq!(parse_hotkey("F9"), Some((MOD_NOREPEAT, 0x78)));
        assert_eq!(parse_hotkey("F12"), Some((MOD_NOREPEAT, 0x7B)));
        assert_eq!(parse_hotkey("f24"), Some((MOD_NOREPEAT, 0x87)));
        assert_eq!(
            parse_hotkey("Ctrl+Space"),
            Some((MOD_NOREPEAT | MOD_CONTROL, 0x20))
        );
        assert_eq!(
            parse_hotkey("Alt+Tab"),
            Some((MOD_NOREPEAT | MOD_ALT, 0x09))
        );
        assert_eq!(parse_hotkey("Enter"), Some((MOD_NOREPEAT, 0x0D)));
        assert_eq!(parse_hotkey("Escape"), Some((MOD_NOREPEAT, 0x1B)));
        assert_eq!(parse_hotkey("ESC"), Some((MOD_NOREPEAT, 0x1B)));
        assert_eq!(parse_hotkey("Numpad7"), Some((MOD_NOREPEAT, 0x67)));
    }

    #[test]
    fn parse_invalid_inputs_return_none() {
        for bad in [
            "",
            "   ",
            "+",
            "Ctrl+",
            "Ctrl++D",
            "Ctrl+Alt",
            "Bogus+D",
            "F0",
            "F25",
            "Ctrl+F99",
            "Ctrl+İ",
            "Ctrl+Unknown",
            "Numpad12",
            "Shift+-",
        ] {
            assert_eq!(parse_hotkey(bad), None, "expected None for {bad:?}");
        }
    }

    #[test]
    fn hotkey_id_scope_and_round_trip() {
        for id in HotkeyId::ALL {
            assert_eq!(HotkeyId::from_id(id.as_id()), Some(id));
            assert!(HotkeyBinding::parse(id, id.default_binding_str()).is_some());
            assert_eq!(id.is_global(), id == HotkeyId::ToggleDashboard);
        }
        assert_eq!(HotkeyId::from_id(0), None);
        assert_eq!(HotkeyId::from_id(99), None);
    }

    #[test]
    fn modifiers_bit_ops() {
        let mut m = Modifiers::NONE;
        m |= Modifiers::CONTROL;
        m.insert(Modifiers::ALT | Modifiers::NOREPEAT);
        assert!(m.contains(Modifiers::CONTROL | Modifiers::ALT));
        assert!(!m.contains(Modifiers::SHIFT));
        assert_eq!(m.without_norepeat().bits(), MOD_CONTROL | MOD_ALT);
        m.remove(Modifiers::ALT);
        assert_eq!(m.bits(), MOD_CONTROL | MOD_NOREPEAT);
    }
}

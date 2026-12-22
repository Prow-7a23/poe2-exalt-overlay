//! Backward-compatibility Turkish item normalizer layer matching v1.47.0 `tr_item_normalizer.py`.
//!
//! Core normalization and lazy `client_maps/tr.json` (with `tr_client_map.json` fallback)
//! live in [`crate::client_normalizer`].

use crate::client_normalizer::{detect_poe2_item_lang, load_client_lang_map};
pub use crate::client_normalizer::{
    is_poe2_item_text, normalize_poe2_clipboard_text, ClientLangMap,
};
pub use poe2_core::text::tr_lower;
use std::sync::Arc;

/// Common Turkish possessive/genitive/case suffixes stripped during lookup fallbacks.
const TR_POSSESSIVE_SUFFIXES: &[&str] = &[
    "'nın", "'nin", "'nun", "'nün", "'ın", "'in", "'un", "'ün", "nın", "nin", "nun", "nün",
];

/// Loads and caches the Turkish client map (`client_maps/tr.json`, falling back to `tr_client_map.json`).
pub fn load_tr_client_map() -> Arc<ClientLangMap> {
    load_client_lang_map("tr")
}

/// Returns `true` if `text` is a Turkish PoE 2 clipboard item block.
pub fn is_turkish_poe2_item_text(text: &str) -> bool {
    detect_poe2_item_lang(text) == Some("tr")
}

/// Converts Turkish prefix-percent syntax (`%50`, `%+26`, `%-10`, `%74(68-79)`) into
/// English postfix-percent syntax (`50%`, `+26%`, `-10%`, `74(68-79)%`) without lookarounds.
pub fn invert_tr_percent(input: &str) -> String {
    if !input.contains('%') {
        return input.to_string();
    }
    let bytes = input.as_bytes();
    let len = bytes.len();
    let mut out = String::with_capacity(len);
    let mut i = 0;
    while i < len {
        if bytes[i] == b'%' {
            // Check word/non-digit boundary before `%` (avoid flipping `50%`).
            let prev_is_digit = i > 0 && bytes[i - 1].is_ascii_digit();
            if !prev_is_digit && i + 1 < len {
                let mut j = i + 1;
                if matches!(bytes[j], b'+' | b'-') {
                    j += 1;
                }
                let num_start = j;
                while j < len && bytes[j].is_ascii_digit() {
                    j += 1;
                }
                if j > num_start {
                    if j + 1 < len && bytes[j] == b'.' && bytes[j + 1].is_ascii_digit() {
                        j += 1;
                        while j < len && bytes[j].is_ascii_digit() {
                            j += 1;
                        }
                    }
                    // Include optional inline roll range `(lo-hi)` immediately following the number.
                    if j < len && bytes[j] == b'(' {
                        if let Some(rel_close) = input[j..].find(')') {
                            let inner = &input[j + 1..j + rel_close];
                            if inner.chars().any(|c| c.is_ascii_digit())
                                && inner.chars().all(|c| {
                                    c.is_ascii_digit()
                                        || matches!(c, '.' | '-' | ' ' | '–' | '—' | '−')
                                })
                            {
                                j += rel_close + 1;
                            }
                        }
                    }
                    out.push_str(&input[i + 1..j]);
                    out.push('%');
                    i = j;
                    continue;
                }
            }
        }
        let ch = input[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

/// Strips common trailing Turkish possessive/genitive suffixes (e.g. `Aldur'un` -> `Aldur`)
/// while preserving short root words.
pub fn strip_tr_possessive_suffix(word: &str) -> &str {
    let trimmed = word.trim();
    for suffix in TR_POSSESSIVE_SUFFIXES {
        if let Some(prefix) = trimmed.strip_suffix(suffix) {
            if prefix.chars().count() >= 3 {
                return prefix;
            }
        }
    }
    trimmed
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tr_percent_inversion_handles_signs_and_ranges() {
        assert_eq!(invert_tr_percent("%50 zırh artışı"), "50% zırh artışı");
        assert_eq!(
            invert_tr_percent("Soğuk Direncine %+26(26-30)"),
            "Soğuk Direncine +26(26-30)%"
        );
        assert_eq!(invert_tr_percent("%-12.5 hasar"), "-12.5% hasar");
        assert_eq!(invert_tr_percent("74% already"), "74% already");
        assert_eq!(invert_tr_percent("%74(68-79) zırh"), "74(68-79)% zırh");
    }

    #[test]
    fn tr_possessive_suffix_stripping_keeps_root() {
        assert_eq!(strip_tr_possessive_suffix("Aldur'un"), "Aldur");
        assert_eq!(strip_tr_possessive_suffix("Atziri'nin"), "Atziri");
        assert_eq!(strip_tr_possessive_suffix("Ab'ın"), "Ab'ın");
        assert_eq!(strip_tr_possessive_suffix("Kılıç"), "Kılıç");
    }

    #[test]
    fn tr_lower_folds_turkish_i() {
        assert_eq!(tr_lower("İSTANBUL"), "istanbul");
        assert_eq!(tr_lower("IŞIK"), "ışık");
    }

    #[test]
    fn turkish_detection_checks_tr_only() {
        assert!(is_turkish_poe2_item_text(
            "Eşya Sınıfı: Yay\nNadirlik: Nadir"
        ));
        assert!(!is_turkish_poe2_item_text("Item Class: Bows\nRarity: Rare"));
        assert!(!is_turkish_poe2_item_text("Not an item"));
    }
}

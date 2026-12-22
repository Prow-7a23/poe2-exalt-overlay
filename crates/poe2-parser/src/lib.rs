//! PoE2 Exalt Overlay v2.0 11-language item normalizer and parser.

pub mod client_normalizer;
pub mod item_parser;
pub mod tr_normalizer;

pub use client_normalizer::{
    detect_poe2_item_lang, is_poe2_item_text, lang_lower, load_client_lang_map,
    load_client_lang_map_with_hot_dir, loaded_client_map_count, normalize_augmented_numbers,
    normalize_poe2_clipboard_text, normalize_poe2_clipboard_text_with_hot_dir,
    reset_client_map_caches, ClientLangMap, SUPPORTED_CLIENT_LANGS,
};
pub use item_parser::{
    clean_trade_markup, normalize_currency_alias, parse_item_text, parse_trade_api_item,
    reset_base_item_class_cache, ParseError,
};
pub use tr_normalizer::{
    invert_tr_percent, is_turkish_poe2_item_text, load_tr_client_map, strip_tr_possessive_suffix,
    tr_lower,
};

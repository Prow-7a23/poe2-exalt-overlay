"""Geriye dönük uyumluluk katmanı: tüm mantık client_normalizer modülündedir."""

from __future__ import annotations

from typing import Any

from .client_normalizer import (
    detect_poe2_item_lang,
    is_poe2_item_text,
    lang_lower,
    load_client_lang_map,
    normalize_poe2_clipboard_text,
)


def tr_lower(text: str) -> str:
    return lang_lower(text, "tr")


def load_tr_client_map() -> dict[str, Any]:
    return load_client_lang_map("tr")


def is_turkish_poe2_item_text(text: str) -> bool:
    return detect_poe2_item_lang(text) == "tr"


__all__ = [
    "is_poe2_item_text",
    "is_turkish_poe2_item_text",
    "load_tr_client_map",
    "normalize_poe2_clipboard_text",
    "tr_lower",
]

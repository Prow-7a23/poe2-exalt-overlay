"""Çoklu dil (12 UI dili — tüm resmi PoE 2 istemci dilleri + 简体中文) çeviri motoru."""

from __future__ import annotations

from typing import Any

from .locales import LOCALES

DEFAULT_LANGUAGE = "tr"

SUPPORTED_LANGUAGES: tuple[tuple[str, str], ...] = (
    ("tr", "Türkçe"),
    ("en", "English"),
    ("fr", "Français"),
    ("de", "Deutsch"),
    ("pt", "Português (Brasil)"),
    ("ru", "Русский"),
    ("th", "ไทย"),
    ("zh-tw", "繁體中文"),
    ("zh", "简体中文"),
    ("es", "Español"),
    ("ko", "한국어"),
    ("ja", "日本語"),
)

_CURRENT_LANGUAGE: str = DEFAULT_LANGUAGE


def normalize_language(lang: str | None) -> str:
    raw = str(lang or DEFAULT_LANGUAGE).strip().lower().replace("_", "-")
    if raw in ("zh-tw", "zh-hant", "zh-hk", "zh-mo", "tw") or raw.startswith(
        ("zh-tw", "zh-hant", "zh-hk", "zh-mo")
    ):
        return "zh-tw"
    if raw in ("zh", "cn") or raw.startswith("zh-"):
        return "zh"
    if raw in ("ko", "kr") or raw.startswith("ko-"):
        return "ko"
    if raw in ("ja", "jp") or raw.startswith("ja-"):
        return "ja"
    if raw in ("es", "sp") or raw.startswith("es-"):
        return "es"
    if raw in ("en", "us") or raw.startswith("en-"):
        return "en"
    for code in ("tr", "fr", "de", "pt", "ru", "th"):
        if raw == code or raw.startswith(f"{code}-"):
            return code
    return DEFAULT_LANGUAGE


def get_language() -> str:
    return _CURRENT_LANGUAGE


def set_language(lang: str | None) -> str:
    global _CURRENT_LANGUAGE
    _CURRENT_LANGUAGE = normalize_language(lang)
    return _CURRENT_LANGUAGE


def t(key: str, lang: str | None = None, **kwargs: Any) -> str:
    code = normalize_language(lang) if lang is not None else _CURRENT_LANGUAGE
    catalog = LOCALES.get(code) or LOCALES[DEFAULT_LANGUAGE]
    template = catalog.get(key)
    if template is None and code == "zh-tw":
        template = LOCALES.get("zh", {}).get(key)
    if template is None:
        template = LOCALES.get("en", {}).get(key)
    if template is None:
        template = LOCALES[DEFAULT_LANGUAGE].get(key, key)
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template


def category_label(category: str, lang: str | None = None) -> str:
    if not category:
        return ""
    key = f"cat.{category}"
    res = t(key, lang=lang)
    return category if res == key else res


def slot_label(slot_key: str, lang: str | None = None) -> str:
    if not slot_key:
        return ""
    key = f"slot.{slot_key}"
    res = t(key, lang=lang)
    return slot_key if res == key else res


def sample_label(slug: str, fallback: str = "", lang: str | None = None) -> str:
    key = f"sample.{slug}"
    res = t(key, lang=lang)
    return (fallback or slug) if res == key else res


def shop_verdict_label(verdict: str, lang: str | None = None) -> str:
    key = f"shop.verdict.{verdict}"
    res = t(key, lang=lang)
    return verdict if res == key else res


def upgrade_verdict_label(verdict: str, lang: str | None = None) -> str:
    key = f"upg.verdict.{verdict}"
    res = t(key, lang=lang)
    return verdict if res == key else res


def craft_risk_label(risk: str, lang: str | None = None) -> str:
    key = f"craft.risk.{risk}"
    res = t(key, lang=lang)
    return risk if res == key else res


def craft_budget_label(tier: str, lang: str | None = None) -> str:
    key = f"craft.budget.{tier}"
    res = t(key, lang=lang)
    return tier if res == key else res


def format_duration_short(hours: float | None, lang: str | None = None) -> str:
    if hours is None or hours < 0:
        return "?"
    mins = hours * 60.0
    if mins < 1.0:
        return t("shop.dur.lt1m", lang=lang)
    if mins < 60.0:
        return t("shop.dur.m", lang=lang, val=int(round(mins)))
    if hours < 24.0:
        return t("shop.dur.h", lang=lang, val=hours)
    return t("shop.dur.d", lang=lang, val=hours / 24.0)

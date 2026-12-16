"""Uygulama çoklu dil (i18n) metin katalogları."""

from . import en, tr, zh

LOCALES: dict[str, dict[str, str]] = {
    "tr": tr.STRINGS,
    "en": en.STRINGS,
    "zh": zh.STRINGS,
}

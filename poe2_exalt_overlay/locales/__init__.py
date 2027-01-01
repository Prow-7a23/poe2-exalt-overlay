"""Uygulama çoklu dil (i18n) metin katalogları (12 dil)."""

from . import de, en, es, fr, ja, ko, pt, ru, th, tr, zh, zh_tw

LOCALES: dict[str, dict[str, str]] = {
    "tr": tr.STRINGS,
    "en": en.STRINGS,
    "fr": fr.STRINGS,
    "de": de.STRINGS,
    "pt": pt.STRINGS,
    "ru": ru.STRINGS,
    "th": th.STRINGS,
    "zh-tw": zh_tw.STRINGS,
    "zh": zh.STRINGS,
    "es": es.STRINGS,
    "ko": ko.STRINGS,
    "ja": ja.STRINGS,
}

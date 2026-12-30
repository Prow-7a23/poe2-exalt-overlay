"""Çok dilli Path of Exile 2 (Ctrl+C / Ctrl+Alt+C) eşya metni normalleştirici.

Desteklenen resmi PoE 2 istemci dilleri:
- en (İngilizce — doğrudan geçiş)
- tr (Türkçe), fr (Français), de (Deutsch), pt (Português), ru (Русский),
  th (ไทย), tw (繁體中文), es (Español), kr (한국어), jp (日本語)
"""

from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

# Lightweight built-in marker map used before loading any full language dictionary JSON.
# Ensures instant startup and zero overhead for English items.
_LANG_ITEM_CLASS_MARKERS: dict[str, tuple[str, ...]] = {
    "tr": ("Eşya Sınıfı", "Öğe Sınıfı"),
    "fr": ("Classe d'objet",),
    "de": ("Gegenstandsklasse",),
    "pt": ("Classe do Item",),
    "ru": ("Класс предмета",),
    "th": ("ชนิดไอเทม", "ชนิดไอเท็ม"),
    "tw": ("物品種類",),
    "es": ("Clase de objeto",),
    "kr": ("아이템 종류",),
    "jp": ("アイテムクラス",),
}

_COMMON_ORIGIN_TAGS: dict[str, str] = {
    "augmented": "augmented",
    "implicit": "implicit",
    "rune": "rune",
    "enchant": "enchant",
    "fractured": "fractured",
    "desecrated": "desecrated",
    "crafted": "crafted",
    "augment": "augment",
}

_COMMON_MOD_TAGS: dict[str, str] = {
    "zırh": "Armour",
    "kaçınma": "Evasion",
    "enerji kalkanı": "Energy Shield",
    "rünik koruma": "Runic Ward",
    "elemental": "Elemental",
    "ateş": "Fire",
    "soğuk": "Cold",
    "yıldırım": "Lightning",
    "kaos": "Chaos",
    "direnç": "Resistance",
    "can": "Life",
    "mana": "Mana",
    "fiziksel": "Physical",
    "hasar": "Damage",
    "saldırı": "Attack",
    "büyü": "Caster",
    "hız": "Speed",
    "kritik": "Critical",
    "nitelik": "Attribute",
    "mücevher": "Jewel",
    "yetenek": "Skill",
    "değer": "Resource",
    "etki": "Effect",
}

_MOD_HEADER_RE = re.compile(r"^\{\s*(.+?)\s*\}$")
_COLON_SPLIT_RE = re.compile(r"[:：]")
_TRAILING_TAG_RE = re.compile(r"\s*[（(]([^()（）]+)[）)]\s*$")
# Matches a number with optional inline roll range: 74(68-79), 26(26-30), 12.5(10-15), 26
_NUM_WITH_ROLL_RE = re.compile(
    r"\d+(?:\.\d+)?(?:\s*[（(]\s*-?\d+(?:\.\d+)?\s*(?:[-–—−]\s*-?\d+(?:\.\d+)?)?\s*[）)])?"
)
_WS_RE = re.compile(r"\s+")
_COMMA_DECIMAL_RE = re.compile(r"(?<=\d),(?=\d{1,2}(?!\d))")
_EUROPEAN_DECIMAL_LANGS = frozenset({"tr", "de", "fr", "ru", "es", "pt"})

_FALLBACK_TR_MODS: dict[str, str] = {
    "%# zırh artışı": "#% increased Armour",
    "soğuk direncine %+#": "+#% to Cold Resistance",
    "ateş direncine %+#": "+#% to Fire Resistance",
    "yıldırım direncine %+#": "+#% to Lightning Resistance",
    "kaos direncine %+#": "+#% to Chaos Resistance",
}

SUPPORTED_CLIENT_LANGS: tuple[str, ...] = ("en", "tr", "fr", "de", "pt", "ru", "th", "tw", "es", "kr", "jp")

_TR_VOWEL_DROP_STEMS: dict[str, str] = {
    "göğsü": "göğüs",
    "boynu": "boyun",
    "omzu": "omuz",
    "alnı": "alın",
    "burnu": "burun",
    "mührü": "mühür",
    "ağzı": "ağız",
    "zehri": "zehir",
}

_TR_NK_SOFTENING_MAP: tuple[tuple[str, str], ...] = (
    ("ngı", "nk"),
    ("ngi", "nk"),
    ("ngu", "nk"),
    ("ngü", "nk"),
)

_TR_SOFTENING_MAP: tuple[tuple[str, str], ...] = (
    ("ğı", "k"),
    ("ği", "k"),
    ("ğu", "k"),
    ("ğü", "k"),
    ("cı", "ç"),
    ("ci", "ç"),
    ("cu", "ç"),
    ("cü", "ç"),
    ("bı", "p"),
    ("bi", "p"),
    ("bu", "p"),
    ("bü", "p"),
    ("dı", "t"),
    ("di", "t"),
    ("du", "t"),
    ("dü", "t"),
)

_TR_S_BUFFER_SUFFIXES: tuple[str, ...] = ("sı", "si", "su", "sü")
_TR_APOS_S_BUFFER_SUFFIXES: tuple[str, ...] = ("'sı", "'si", "'su", "'sü")
_TR_APOS_VOWEL_SUFFIXES: tuple[str, ...] = ("'ı", "'i", "'u", "'ü")
_TR_BARE_POSS_SUFFIXES: tuple[str, ...] = ("ı", "i", "u", "ü")

_TR_QUALITY_STRIP_PREFIXES: tuple[str, ...] = (
    "üstün ",
    "olağanüstü ",
    "kaliteli ",
)

_TR_TIER_PREFIXES: tuple[tuple[str, str], ...] = (
    ("rün işlemeli ", "Runeforged "),
    ("ründövümlü ", "Runeforged "),
    ("rün ustalıklı ", "Runemastered "),
    ("rün ustalığı ", "Runemastered "),
    ("zenginleştirilmiş ", "Enriched "),
    ("gelişmiş ", "Advanced "),
    ("uzman ", "Expert "),
)

_TR_PLURAL_CLASSES: dict[str, str] = {
    "yüzükler": "Rings",
    "başlıklar": "Helmets",
    "kasklar": "Helmets",
    "miğfer": "Helmets",
    "miğferler": "Helmets",
    "eldivenler": "Gloves",
    "çizme": "Boots",
    "çizmeler": "Boots",
    "ayakkabılar": "Boots",
    "gövde zırhları": "Body Armours",
    "zırh": "Body Armours",
    "zırhlar": "Body Armours",
    "kolyeler": "Amulets",
    "kemerler": "Belts",
    "tek elli kılıçlar": "One Hand Swords",
    "çift elli kılıçlar": "Two Hand Swords",
    "iki elli kılıçlar": "Two Hand Swords",
    "tek elli baltalar": "One Hand Axes",
    "çift elli baltalar": "Two Hand Axes",
    "iki elli baltalar": "Two Hand Axes",
    "tek elli topuzlar": "One Hand Maces",
    "çift elli topuzlar": "Two Hand Maces",
    "iki elli topuzlar": "Two Hand Maces",
    "mızraklar": "Spears",
    "yaylar": "Bows",
    "arbaletler": "Crossbows",
    "asalar": "Staves",
    "değnekler": "Wands",
    "dövüş sopaları": "Quarterstaves",
    "septerler": "Sceptres",
    "hançerler": "Daggers",
    "pençeler": "Claws",
    "gürzler": "Flails",
    "kalkan": "Shields",
    "kalkanlar": "Shields",
    "kule kalkanları": "Shields",
    "armalı kalkanlar": "Shields",
    "küçük kalkanlar": "Bucklers",
    "targeler": "Targes",
    "odaklar": "Foci",
    "sadaklar": "Quivers",
    "can şişeleri": "Life Flasks",
    "mana şişeleri": "Mana Flasks",
    "tılsımlar": "Charms",
    "mücevherler": "Jewels",
    "yoltaşları": "Waystones",
    "talismanlar": "Talismans",
    "tuzaklar": "Traps",
    "yadigârlar": "Relics",
    "yadigar": "Relics",
    "yadigarlar": "Relics",
    "alametler": "Omen",
}


def lang_lower(text: str, lang: str) -> str:
    if lang == "tr":
        return text.replace("İ", "i").replace("I", "ı").lower()
    return text.lower()


def _tr_nominative_variants(phrase_low: str) -> list[str]:
    """Türkçe 3. tekil iyelik ekli taban adını yalın (nominatif) adaylara dönüştürür."""
    cleaned = phrase_low.strip()
    if not cleaned:
        return []
    parts = cleaned.split(" ")
    last = parts[-1]
    prefix = " ".join(parts[:-1])
    stem_cands: list[str] = []

    def _add(cand: str) -> None:
        if cand and cand != last and cand not in stem_cands:
            stem_cands.append(cand)

    # Irregular vowel-drop stems (e.g. göğsü -> göğüs, mührü -> mühür)
    for irreg, repl in _TR_VOWEL_DROP_STEMS.items():
        if last.endswith(irreg):
            _add(last[: -len(irreg)] + repl)

    # Apostrophe possessive on loanword bases (e.g. claymore'u -> claymore, cinquedea'sı -> cinquedea)
    if len(last) >= 5 and last.endswith(_TR_APOS_S_BUFFER_SUFFIXES):
        _add(last[:-3])
    elif len(last) >= 4 and last.endswith(_TR_APOS_VOWEL_SUFFIXES):
        _add(last[:-2])

    # Vowel-stem -s- buffer (e.g. maskesi -> maske, çizmesi -> çizme, kolyesi -> kolye)
    if len(last) >= 5 and last.endswith(_TR_S_BUFFER_SUFFIXES):
        _add(last[:-2])

    # Consonant-softening reversal (nk/ng and ğ/c/b/d -> k/ç/p/t)
    if len(last) >= 5:
        for suf, repl in _TR_NK_SOFTENING_MAP:
            if last.endswith(suf):
                _add(last[:-3] + repl)
                break

    if len(last) >= 4:
        for suf, repl in _TR_SOFTENING_MAP:
            if last.endswith(suf):
                _add(last[:-2] + repl)
                break
        # Bare 3rd-person possessive vowel drop (e.g. kalkanı -> kalkan, eldiveni -> eldiven)
        if last.endswith(_TR_BARE_POSS_SUFFIXES):
            _add(last[:-1])

    out: list[str] = []
    for stem in stem_cands:
        full = f"{prefix} {stem}" if prefix else stem
        if full not in out:
            out.append(full)
    return out


def _client_maps_dir() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return base / "poe2_exalt_overlay" / "data" / "client_maps"
    return Path(__file__).resolve().parent / "data" / "client_maps"


def _legacy_tr_map_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return base / "poe2_exalt_overlay" / "data" / "tr_client_map.json"
    return Path(__file__).resolve().parent / "data" / "tr_client_map.json"


@lru_cache(maxsize=16)
def load_client_lang_map(lang: str) -> dict[str, Any]:
    """Belirli bir dilin sözlüğünü tembel (lazy) yükler ve önbelleğe alır."""
    from .data_updater import resolve_data_file

    path = resolve_data_file(f"client_maps/{lang}.json") or (_client_maps_dir() / f"{lang}.json")
    raw: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except Exception:
            raw = {}
    elif lang == "tr" and _legacy_tr_map_path().exists():
        try:
            raw = json.loads(_legacy_tr_map_path().read_text(encoding="utf-8"))
        except Exception:
            raw = {}

    headers = {str(k).strip().rstrip(":：").strip(): str(v) for k, v in (raw.get("headers") or {}).items()}
    headers_low = {lang_lower(k, lang): v for k, v in headers.items()}

    rarities = {lang_lower(str(k).strip(), lang): str(v) for k, v in (raw.get("rarities") or {}).items()}
    flags = {lang_lower(str(k).strip(), lang): str(v) for k, v in (raw.get("flags") or {}).items()}
    mod_headers: list[tuple[str, str]] = sorted(
        ((str(k), str(v)) for k, v in (raw.get("mod_headers") or {}).items()),
        key=lambda kv: len(kv[0]),
        reverse=True,
    )
    origin_tags = dict(_COMMON_ORIGIN_TAGS)
    for k, v in (raw.get("origin_tags") or {}).items():
        origin_tags[lang_lower(str(k).strip(), lang)] = str(v)

    req_tokens: list[tuple[re.Pattern[str], str]] = []
    for pair in raw.get("req_tokens") or []:
        if isinstance(pair, list) and len(pair) == 2:
            try:
                req_tokens.append((re.compile(pair[0], re.IGNORECASE), str(pair[1])))
            except re.error:
                pass

    classes = dict(raw.get("classes") or {})
    classes_low = {lang_lower(k, lang): v for k, v in classes.items()}
    classes_low_ifold: dict[str, str] = {}
    if lang == "tr":
        exact_classes = list(classes_low.items())
        for plural_k, en_cls in _TR_PLURAL_CLASSES.items():
            classes_low.setdefault(plural_k, en_cls)
        for cls_low, en_cls in exact_classes:
            stems = [cls_low] + _tr_nominative_variants(cls_low)
            for stem in stems:
                classes_low.setdefault(stem, en_cls)
                if not stem.endswith(("lar", "ler", "ları", "leri")):
                    for suf in ("lar", "ler", "ları", "leri"):
                        classes_low.setdefault(stem + suf, en_cls)
        for cls_low, en_cls in classes_low.items():
            classes_low_ifold.setdefault(cls_low.replace("ı", "i"), en_cls)

    lang_prefix = f"/{lang}/"
    bases: dict[str, str] = {}
    for k, v in (raw.get("bases") or {}).items():
        v_str = str(v)
        if v_str.startswith(lang_prefix):
            v_str = v_str.split("/", 2)[-1].strip()
        bases[str(k)] = v_str
    bases_low = {lang_lower(k, lang): v for k, v in bases.items()}
    bases_low_ifold: dict[str, str] = {}
    if lang == "tr":
        exact_bases = list(bases_low.items())
        for loc_low, en_val in exact_bases:
            for variant in _tr_nominative_variants(loc_low):
                bases_low.setdefault(variant, en_val)
        for loc_low, en_val in bases_low.items():
            bases_low_ifold.setdefault(loc_low.replace("ı", "i"), en_val)
    en_bases_low = {v.lower(): v for v in bases.values()}
    bases_sorted = sorted(bases_low.items(), key=lambda kv: len(kv[0]), reverse=True)

    uniques = dict(raw.get("uniques") or {})
    uniques_low = {lang_lower(k, lang): v for k, v in uniques.items()}

    mods: dict[str, str] = {}
    if lang == "tr":
        mods.update(_FALLBACK_TR_MODS)
    for k, v in (raw.get("mods") or {}).items():
        k_str = str(k)
        v_str = str(v)
        mods[lang_lower(k_str, lang)] = v_str
        if lang == "tr" and k_str.isascii():
            mods[k_str.lower()] = v_str

    # Also build punctuation-stripped fallback index for CJK/noisy spacing
    markers = tuple(raw.get("item_class_markers") or _LANG_ITEM_CLASS_MARKERS.get(lang, ()))
    item_class_headers = {lang_lower(m, lang) for m in markers}
    rarity_headers = {lang_lower(k, lang) for k, v in headers.items() if v == "Rarity"}

    return {
        "lang": lang,
        "cjk": bool(raw.get("cjk", lang in ("tw", "jp", "th"))),
        "item_class_markers": markers,
        "item_class_headers": item_class_headers,
        "rarity_headers": rarity_headers,
        "headers": headers,
        "headers_low": headers_low,
        "rarities": rarities,
        "flags": flags,
        "mod_headers": mod_headers,
        "origin_tags": origin_tags,
        "req_tokens": req_tokens,
        "classes": classes,
        "classes_low": classes_low,
        "classes_low_ifold": classes_low_ifold,
        "bases": bases,
        "bases_low": bases_low,
        "bases_low_ifold": bases_low_ifold,
        "en_bases_low": en_bases_low,
        "bases_sorted": bases_sorted,
        "uniques": uniques,
        "uniques_low": uniques_low,
        "mods": mods,
    }


def _header_markers_for_detection() -> list[tuple[str, str]]:
    """Checks all language Item Class markers without loading full JSON files."""
    pairs: list[tuple[str, str]] = []
    for lang, markers in _LANG_ITEM_CLASS_MARKERS.items():
        for m in markers:
            pairs.append((m, lang))
    return pairs


def detect_poe2_item_lang(text: str) -> str | None:
    """Panodaki PoE 2 eşya metninin istemci dilini algılar; eşya değilse None döner."""
    if not text:
        return None
    if "Item Class:" in text or "Item Class：" in text:
        return "en"
    # Check first few lines for fast, false-positive-free detection
    head = "\n".join(text.splitlines()[:6])
    for marker, lang in _header_markers_for_detection():
        if f"{marker}:" in head or f"{marker}：" in head:
            return lang
    # Fallback scan across whole text
    for marker, lang in _header_markers_for_detection():
        if f"{marker}:" in text or f"{marker}：" in text:
            return lang
    return None


def is_poe2_item_text(text: str) -> bool:
    """Panodaki metnin desteklenen herhangi bir dilde PoE 2 eşya metni olup olmadığını kontrol eder."""
    return detect_poe2_item_lang(text) is not None


def _split_kv(line: str) -> tuple[str, str] | None:
    m = _COLON_SPLIT_RE.search(line)
    if not m:
        return None
    return line[: m.start()].strip(), line[m.end() :].strip()


def _translate_class(value: str, data: dict[str, Any]) -> str:
    cleaned = value.strip()
    if cleaned in data["classes"]:
        return data["classes"][cleaned]
    lang = data["lang"]
    low = lang_lower(cleaned, lang)
    hit = data["classes_low"].get(low)
    if hit is not None:
        return hit
    if lang == "tr":
        ifold_map = data.get("classes_low_ifold") or {}
        hit = ifold_map.get(low.replace("ı", "i"))
        if hit is not None:
            return hit
    return cleaned


def _lookup_base(cand_low: str, lang: str, data: dict[str, Any]) -> str | None:
    hit = data["bases_low"].get(cand_low)
    if hit is not None:
        return hit
    if lang == "tr":
        ifold_map = data.get("bases_low_ifold") or {}
        return ifold_map.get(cand_low.replace("ı", "i"))
    return None


def _translate_base_or_magic_name(line: str, rarity: str, data: dict[str, Any]) -> str:
    cleaned = line.strip()
    lang = data["lang"]
    low = lang_lower(cleaned, lang)
    hit = _lookup_base(low, lang, data)
    if hit is not None:
        return hit

    work_low = low
    if lang == "tr":
        en_bases_low = data.get("en_bases_low") or {}
        work_ifold = work_low.replace("ı", "i")
        for q_pref in _TR_QUALITY_STRIP_PREFIXES:
            if work_low.startswith(q_pref) or work_ifold.startswith(q_pref.replace("ı", "i")):
                rest = work_low[len(q_pref) :].strip()
                if rest:
                    hit = _lookup_base(rest, lang, data)
                    if hit is not None:
                        return hit
                    work_low = rest
                    work_ifold = work_low.replace("ı", "i")
                break

        for tr_pref, en_pref in _TR_TIER_PREFIXES:
            if work_low.startswith(tr_pref) or work_ifold.startswith(tr_pref.replace("ı", "i")):
                rest = work_low[len(tr_pref) :].strip()
                if rest:
                    en_base = _lookup_base(rest, lang, data)
                    if en_base is not None:
                        full_cand = f"{en_pref}{en_base}"
                        return en_bases_low.get(full_cand.lower(), full_cand)
                break

    if rarity == "Magic":
        is_cjk = data["cjk"]
        min_len = 2 if is_cjk else 4
        en_bases_low = data.get("en_bases_low") or {}
        for loc_base_low, en_base in data["bases_sorted"]:
            if len(loc_base_low) < min_len:
                continue
            if work_low == loc_base_low:
                return en_base
            if is_cjk:
                if work_low.endswith(loc_base_low):
                    return en_base
            else:
                if work_low.endswith(" " + loc_base_low):
                    if lang == "tr":
                        lead = work_low[: -(len(loc_base_low) + 1)].strip()
                        lead_ifold = lead.replace("ı", "i")
                        for tr_pref, en_pref in _TR_TIER_PREFIXES:
                            tp = tr_pref.strip()
                            tp_ifold = tp.replace("ı", "i")
                            if (
                                lead == tp
                                or lead.endswith(" " + tp)
                                or lead_ifold == tp_ifold
                                or lead_ifold.endswith(" " + tp_ifold)
                            ):
                                full_cand = f"{en_pref}{en_base}"
                                return en_bases_low.get(full_cand.lower(), full_cand)
                    return en_base
        if lang == "tr" and not is_cjk:
            work_ifold = work_low.replace("ı", "i")
            for loc_base_low, en_base in data["bases_sorted"]:
                if len(loc_base_low) < min_len:
                    continue
                loc_ifold = loc_base_low.replace("ı", "i")
                if work_ifold == loc_ifold or work_ifold.endswith(" " + loc_ifold):
                    return en_base
    return cleaned


def _translate_mod_header(line: str, data: dict[str, Any]) -> str:
    m = _MOD_HEADER_RE.match(line.strip())
    if not m:
        return line
    inner = m.group(1).replace("：", ":").replace("（", "(").replace("）", ")")
    for loc_word, en_word in data["mod_headers"]:
        inner = inner.replace(loc_word, en_word)
    # Normalize Turkish mod tag descriptors after em-dash when present
    if data["lang"] == "tr":
        for sep in (" — ", " - "):
            if sep in inner:
                head, tail = inner.split(sep, 1)
                tags = [t.strip() for t in tail.split(",")]
                mapped_tags = [_COMMON_MOD_TAGS.get(lang_lower(t, "tr"), t) for t in tags]
                inner = f"{head}{sep}{', '.join(mapped_tags)}"
                break
    return f"{{ {inner} }}"


def _translate_requirements(value: str, data: dict[str, Any]) -> str:
    out = value.replace("（", "(").replace("）", ")").replace("：", ":").replace("、", ", ")
    for pat, repl in data["req_tokens"]:
        out = pat.sub(repl, out)
    # Normalize reversed attribute orders like "Str 86" -> "86 Str" (expected by item_parser.py)
    out = re.sub(r"\b(Str|Dex|Int)\s*:?\s*(\d+)\b", r"\2 \1", out)
    # Normalize Japanese/CJK "Level 54" variants (e.g., "レベル54" -> "Level 54")
    out = re.sub(r"\bLevel\s*:?\s*(\d+)", r"Level \1", out)
    return _WS_RE.sub(" ", out).strip()


def _apply_template_values(en_tpl: str, values: list[str]) -> str:
    idx = 0

    def _repl(_m: re.Match[str]) -> str:
        nonlocal idx
        if idx < len(values):
            val = values[idx]
            idx += 1
            return val
        return _m.group(0)

    return re.sub(r"#", _repl, en_tpl)


def _translate_stat_line(line: str, data: dict[str, Any]) -> str:
    stripped = line.strip()
    if not stripped:
        return line

    lang = data["lang"]
    tag_suffix = ""
    body = stripped
    m_tag = _TRAILING_TAG_RE.search(stripped)
    if m_tag:
        raw_tag = m_tag.group(1).strip()
        mapped_tag = data["origin_tags"].get(lang_lower(raw_tag, lang))
        if mapped_tag:
            tag_suffix = f" ({mapped_tag})"
            body = stripped[: m_tag.start()].strip()

    # Translate localized amulet anoint lines (e.g., "Fırtına Yüklü dağıtır (efsun)") before numeric templates
    if lang == "tr" and ("dağıtır" in lang_lower(body, lang) or lang_lower(body, lang).startswith("allocates ")):
        from .notable_passives import resolve_notable_from_text

        anoint_hit = resolve_notable_from_text(body)
        if anoint_hit is not None:
            return f"Allocates {anoint_hit.name}{tag_suffix}"

    # Extract numbers (keeping inline roll ranges like 74(68-79))
    values: list[str] = []

    def _capture(m: re.Match[str]) -> str:
        raw_v = m.group(0).replace("（", "(").replace("）", ")").replace("−", "-")
        raw_v = re.sub(r"\s+\(", "(", raw_v)
        values.append(raw_v)
        return "#"

    norm_body = body.replace("\u3000", " ").replace("％", "%")
    if lang in _EUROPEAN_DECIMAL_LANGS:
        norm_body = _COMMA_DECIMAL_RE.sub(".", norm_body)
    tpl = _NUM_WITH_ROLL_RE.sub(_capture, norm_body)
    tpl_norm = _WS_RE.sub(" ", tpl).strip()
    key = lang_lower(tpl_norm, lang)
    mods = data["mods"]

    en_tpl = mods.get(key)
    if en_tpl is None and lang == "tr" and tpl_norm.isascii():
        en_tpl = mods.get(tpl_norm.lower())
    if en_tpl is None:
        # Try sign/percent normalization variants across locales
        candidates = [
            key.replace("+%", "%+").replace("-%", "%-"),
            key.replace("%+", "+%").replace("%-", "-%"),
            key.replace("+%#", "+#%").replace("-%#", "-#%"),
            key.replace("%+#", "%#").replace("%-#", "%#"),
            key.replace("%+#", "+%#").replace("%-#", "-%#"),
            key.replace("+#", "#").replace("-#", "#"),
            key.replace("#%", "# %"),
            key.replace("%# ", "#% "),
        ]
        # Some EE2 stats.ndjson templates omit the leading "+" or "%" sign
        if key.startswith("+"):
            candidates.append(key[1:])
        for ck in candidates:
            if ck in mods:
                en_tpl = mods[ck]
                # Preserve explicit negative sign if stripped key matched
                if key.startswith("-") and not en_tpl.startswith("-") and values:
                    if not values[0].startswith("-"):
                        values[0] = f"-{values[0]}"
                break

    if en_tpl is None:
        return f"{body}{tag_suffix}" if tag_suffix else line

    rendered = _apply_template_values(en_tpl, values)
    return f"{rendered}{tag_suffix}"


def _normalize_property_or_line(line: str, data: dict[str, Any]) -> str:
    stripped = line.strip()
    lang = data["lang"]
    low = lang_lower(stripped, lang)
    if low in data["flags"]:
        return data["flags"][low]

    if stripped.startswith("{") and stripped.endswith("}"):
        return _translate_mod_header(stripped, data)

    kv = _split_kv(stripped)
    if kv:
        key_clean, en_val = kv
        en_key = (
            data["headers"].get(key_clean)
            or data["headers_low"].get(lang_lower(key_clean, lang))
            or (data["headers_low"].get(key_clean.lower()) if lang == "tr" and key_clean.isascii() else None)
        )
        if en_key:
            if en_key == "Requirements":
                en_val = _translate_requirements(en_val, data)
                return f"Requirements: {en_val}" if en_val else "Requirements:"
            else:
                en_val = en_val.replace("％", "%").replace("（", "(").replace("）", ")")
                m_tag = _TRAILING_TAG_RE.search(en_val)
                if m_tag:
                    raw_tag = m_tag.group(1).strip()
                    mapped_tag = data["origin_tags"].get(lang_lower(raw_tag, lang))
                    if mapped_tag:
                        en_val = f"{en_val[: m_tag.start()].strip()} ({mapped_tag})"
            return f"{en_key}: {en_val}"

    return _translate_stat_line(stripped, data)


def normalize_poe2_clipboard_text(raw_text: str) -> str:
    """Herhangi bir desteklenen PoE 2 istemci dilindeki eşya metnini İngilizceye normalize eder."""
    if not raw_text:
        return raw_text
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    lang = detect_poe2_item_lang(normalized)
    if lang is None or lang == "en":
        return raw_text

    data = load_client_lang_map(lang)
    raw_blocks = normalized.split("--------")
    out_blocks: list[str] = []
    rarity = "Normal"

    for b_idx, block in enumerate(raw_blocks):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue

        if b_idx == 0:
            out_lines: list[str] = []
            header_name_lines: list[str] = []
            for ln in lines:
                kv = _split_kv(ln)
                if kv:
                    k_clean, v_clean = kv
                    k_low = lang_lower(k_clean, lang)
                    if k_low in data["item_class_headers"]:
                        out_lines.append(f"Item Class: {_translate_class(v_clean, data)}")
                        continue
                    if k_low in data["rarity_headers"]:
                        rarity = data["rarities"].get(lang_lower(v_clean, lang), v_clean)
                        out_lines.append(f"Rarity: {rarity}")
                        continue
                header_name_lines.append(ln)

            if rarity == "Unique" and len(header_name_lines) >= 2:
                uniq_loc = header_name_lines[0]
                base_loc = header_name_lines[1]
                out_lines.append(data["uniques_low"].get(lang_lower(uniq_loc, lang), uniq_loc))
                out_lines.append(_translate_base_or_magic_name(base_loc, rarity, data))
            elif rarity == "Rare" and len(header_name_lines) >= 2:
                out_lines.append(header_name_lines[0])
                out_lines.append(_translate_base_or_magic_name(header_name_lines[1], rarity, data))
            else:
                for nl in header_name_lines:
                    out_lines.append(_translate_base_or_magic_name(nl, rarity, data))
            out_blocks.append("\n".join(out_lines))
        else:
            out_lines = []
            in_requirements_block = False
            for ln in lines:
                if in_requirements_block:
                    out_lines.append(_translate_requirements(ln, data))
                    continue
                norm_ln = _normalize_property_or_line(ln, data)
                if norm_ln == "Requirements:" or norm_ln.startswith("Requirements: "):
                    in_requirements_block = True
                out_lines.append(norm_ln)
            out_blocks.append("\n".join(out_lines))

    return "\n--------\n".join(out_blocks)

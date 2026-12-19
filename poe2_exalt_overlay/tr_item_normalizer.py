"""Türkçe Path of Exile 2 (Ctrl+C / Ctrl+Alt+C) eşya metinlerini İngilizceye normalize eder."""

from __future__ import annotations

import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

# Türkçe istemcide eşya başlık etiketleri
_TR_HEADER_MARKERS = (
    "Eşya Sınıfı:",
    "Öğe Sınıfı:",
)
_EN_HEADER_MARKERS = ("Item Class:",)

_HEADER_KEY_MAP: dict[str, str] = {
    "Eşya Sınıfı": "Item Class",
    "Öğe Sınıfı": "Item Class",
    "Nadirlik": "Rarity",
    "Eşya Seviyesi": "Item Level",
    "Öğe Seviyesi": "Item Level",
    "Eşya Nadirliği": "Item Rarity",
    "Kalite": "Quality",
    "Soketler": "Sockets",
    "Yükler": "Charges",
    "İstif Boyutu": "Stack Size",
    "Yığın Boyutu": "Stack Size",
    "Yoltaşı Kademesi": "Waystone Tier",
    "Harita Kademesi": "Waystone Tier",
    "Bölge Seviyesi": "Area Level",
    "Zırh": "Armour",
    "Kaçınma Oranı": "Evasion Rating",
    "Kaçınma": "Evasion Rating",
    "Enerji Kalkanı": "Energy Shield",
    "Rünik Koruma": "Runic Ward",
    "Fiziksel Hasar": "Physical Damage",
    "Elemental Hasar": "Elemental Damage",
    "Ateş Hasarı": "Fire Damage",
    "Soğuk Hasarı": "Cold Damage",
    "Yıldırım Hasarı": "Lightning Damage",
    "Kaos Hasarı": "Chaos Damage",
    "Kritik Vuruş Şansı": "Critical Hit Chance",
    "Saniye Başına Saldırı": "Attacks per Second",
    "Saniyedeki Saldırı": "Attacks per Second",
    "Silah Menzili": "Weapon Range",
    "Engelleme Şansı": "Block chance",
    "Blok Şansı": "Block chance",
    "Ruh": "Spirit",
    "Gerektirdiği": "Requirements",
    "Gereksinimler": "Requirements",
    "Not": "Note",
    "Can": "Life",
    "Mana": "Mana",
    "Süre": "Duration",
    "Canavar Paketi Boyutu": "Monster Pack Size",
    "Büyülü Canavarlar": "Magic Monsters",
    "Nadir Canavarlar": "Rare Monsters",
    "Yoltaşı Düşme Şansı": "Waystone Drop Chance",
}

_RARITY_MAP: dict[str, str] = {
    "normal": "Normal",
    "büyülü": "Magic",
    "sihirli": "Magic",
    "magic": "Magic",
    "nadir": "Rare",
    "rare": "Rare",
    "eşsiz": "Unique",
    "benzersiz": "Unique",
    "unique": "Unique",
    "para birimi": "Currency",
    "currency": "Currency",
    "yetenek taşı": "Gem",
    "destek taşı": "Gem",
    "taş": "Gem",
    "gem": "Gem",
}

_FLAG_MAP: dict[str, str] = {
    "bozulmuş": "Corrupted",
    "corrupted": "Corrupted",
    "tanımlanmamış": "Unidentified",
    "tanımlanmadı": "Unidentified",
    "unidentified": "Unidentified",
    "aynalanmış": "Mirrored",
    "mirrored": "Mirrored",
    "kutsanmış": "Sanctified",
    "sanctified": "Sanctified",
}

_ORIGIN_TAG_MAP: dict[str, str] = {
    "artırılmış": "augmented",
    "augmented": "augmented",
    "yerleşik": "implicit",
    "implicit": "implicit",
    "rün": "rune",
    "rune": "rune",
    "efsun": "enchant",
    "enchant": "enchant",
    "parçalanmış": "fractured",
    "fractured": "fractured",
    "kirletilmiş": "desecrated",
    "desecrated": "desecrated",
    "üretilmiş": "crafted",
    "crafted": "crafted",
    "takviye": "augment",
    "augment": "augment",
}

_MOD_HEADER_WORD_MAP: tuple[tuple[str, str], ...] = (
    ("Ön Ek Değiştirici", "Prefix Modifier"),
    ("Son Ek Değiştirici", "Suffix Modifier"),
    ("Yerleşik Değiştirici", "Implicit Modifier"),
    ("Kirletilmiş Değiştirici", "Desecrated Modifier"),
    ("Efsun Değiştirici", "Enchant Modifier"),
    ("Parçalanmış Değiştirici", "Fractured Modifier"),
    ("Üretilmiş Değiştirici", "Crafted Modifier"),
    ("Rün Değiştirici", "Rune Modifier"),
    ("Eşsiz Değiştirici", "Unique Modifier"),
    ("Benzersiz Değiştirici", "Unique Modifier"),
    ("Bozulmuş Değiştirici", "Corrupted Modifier"),
    ("Ön Ek", "Prefix"),
    ("Son Ek", "Suffix"),
    ("Yerleşik", "Implicit"),
    ("Kirletilmiş", "Desecrated"),
    ("Parçalanmış", "Fractured"),
    ("Efsun", "Enchant"),
    ("Üretilmiş", "Crafted"),
    ("Kademe:", "Tier:"),
)

_MOD_TAG_WORD_MAP: dict[str, str] = {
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
_TRAILING_TAG_RE = re.compile(r"\s*\(([^)]+)\)\s*$")
# Matches a number with optional inline roll range, e.g. 74(68-79), 26(26-30), 12.5(10-15), 26
_NUM_WITH_ROLL_RE = re.compile(r"\d+(?:\.\d+)?(?:\(\s*-?\d+(?:\.\d+)?\s*(?:[-–—]\s*-?\d+(?:\.\d+)?)?\s*\))?")
_REQ_TOKEN_MAP: tuple[tuple[str, str], ...] = (
    (r"\bSeviye\b", "Level"),
    (r"\bKuv(?:vet)?\b", "Str"),
    (r"\bÇvk\b", "Dex"),
    (r"\bÇev(?:iklik)?\b", "Dex"),
    (r"\bZek(?:a|â)?\b", "Int"),
)
_FALLBACK_MODS: dict[str, str] = {
    "%# zırh artışı": "#% increased Armour",
    "soğuk direncine %+#": "+#% to Cold Resistance",
    "ateş direncine %+#": "+#% to Fire Resistance",
    "yıldırım direncine %+#": "+#% to Lightning Resistance",
    "kaos direncine %+#": "+#% to Chaos Resistance",
}


def tr_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _data_file_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return base / "poe2_exalt_overlay" / "data" / "tr_client_map.json"
    return Path(__file__).resolve().parent / "data" / "tr_client_map.json"


@lru_cache(maxsize=1)
def load_tr_client_map() -> dict[str, Any]:
    path = _data_file_path()
    classes: dict[str, str] = {}
    bases: dict[str, str] = {}
    uniques: dict[str, str] = {}
    mods: dict[str, str] = dict(_FALLBACK_MODS)

    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                classes.update(raw.get("classes") or {})
                bases.update(raw.get("bases") or {})
                uniques.update(raw.get("uniques") or {})
                for k, v in (raw.get("mods") or {}).items():
                    mods[k] = v
        except Exception:
            pass

    # Pre-index lowercase lookup tables for Turkish-safe matching
    bases_low = {tr_lower(k): v for k, v in bases.items()}
    bases_sorted = sorted(bases_low.items(), key=lambda kv: len(kv[0]), reverse=True)
    classes_low = {tr_lower(k): v for k, v in classes.items()}
    uniques_low = {tr_lower(k): v for k, v in uniques.items()}
    return {
        "classes": classes,
        "classes_low": classes_low,
        "bases": bases,
        "bases_low": bases_low,
        "bases_sorted": bases_sorted,
        "uniques_low": uniques_low,
        "mods": mods,
    }


def is_poe2_item_text(text: str) -> bool:
    """Panodaki metnin İngilizce veya Türkçe Path of Exile 2 eşya metni olup olmadığını kontrol eder."""
    if not text:
        return False
    return any(m in text for m in _EN_HEADER_MARKERS) or any(m in text for m in _TR_HEADER_MARKERS)


def is_turkish_poe2_item_text(text: str) -> bool:
    if not text or "Item Class:" in text:
        return False
    return any(m in text for m in _TR_HEADER_MARKERS)


def _translate_class(value: str, data: dict[str, Any]) -> str:
    cleaned = value.strip()
    if cleaned in data["classes"]:
        return data["classes"][cleaned]
    low = tr_lower(cleaned)
    return data["classes_low"].get(low, cleaned)


def _translate_base_or_magic_name(line: str, rarity: str, data: dict[str, Any]) -> str:
    cleaned = line.strip()
    low = tr_lower(cleaned)
    if low in data["bases_low"]:
        return data["bases_low"][low]
    if rarity == "Magic":
        # Magic Turkish names look like "Mors Kalınlaştırılmış Kolezyum Zırhı"
        for tr_base_low, en_base in data["bases_sorted"]:
            if len(tr_base_low) >= 4 and (low == tr_base_low or low.endswith(" " + tr_base_low)):
                return en_base
    return cleaned


def _translate_mod_header(line: str) -> str:
    m = _MOD_HEADER_RE.match(line.strip())
    if not m:
        return line
    inner = m.group(1)
    for tr_word, en_word in _MOD_HEADER_WORD_MAP:
        inner = inner.replace(tr_word, en_word)
    # Translate tag list after " — " or " - " if present
    for sep in (" — ", " - "):
        if sep in inner:
            head, tail = inner.split(sep, 1)
            tags = [t.strip() for t in tail.split(",")]
            mapped_tags = [_MOD_TAG_WORD_MAP.get(tr_lower(t), t) for t in tags]
            inner = f"{head}{sep}{', '.join(mapped_tags)}"
            break
    return f"{{ {inner} }}"


def _translate_requirements(value: str) -> str:
    out = value
    for pat, repl in _REQ_TOKEN_MAP:
        out = re.sub(pat, repl, out, flags=re.IGNORECASE)
    return out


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

    # Separate trailing tag like (augmented) / (implicit) / (artırılmış)
    tag_suffix = ""
    m_tag = _TRAILING_TAG_RE.search(stripped)
    body = stripped
    if m_tag:
        raw_tag = m_tag.group(1).strip()
        mapped_tag = _ORIGIN_TAG_MAP.get(tr_lower(raw_tag))
        if mapped_tag:
            tag_suffix = f" ({mapped_tag})"
            body = stripped[: m_tag.start()].strip()

    # Fast path: extract numbers (keeping inline roll ranges like 74(68-79))
    values: list[str] = []

    def _capture(m: re.Match[str]) -> str:
        values.append(m.group(0))
        return "#"

    tpl = _NUM_WITH_ROLL_RE.sub(_capture, body)
    key = tr_lower(re.sub(r"\s+", " ", tpl).strip())
    mods = data["mods"]

    en_tpl = mods.get(key)
    if en_tpl is None:
        # Try normalizing "+#%" / "%+#" / "+#" / "-#" variants
        alt_keys = [
            key.replace("%+#", "%#").replace("%-#", "%#"),
            key.replace("%+#", "+%#").replace("%-#", "-%#"),
            key.replace("%# ", "#% "),
        ]
        for ak in alt_keys:
            if ak in mods:
                en_tpl = mods[ak]
                break
    if en_tpl is None:
        # If line had a Turkish trailing tag we mapped, keep body + mapped tag
        return f"{body}{tag_suffix}" if tag_suffix else line

    rendered = _apply_template_values(en_tpl, values)
    return f"{rendered}{tag_suffix}"


def _normalize_property_or_line(line: str, data: dict[str, Any]) -> str:
    stripped = line.strip()
    low = tr_lower(stripped)
    if low in _FLAG_MAP:
        return _FLAG_MAP[low]

    if stripped.startswith("{") and stripped.endswith("}"):
        return _translate_mod_header(stripped)

    if ":" in stripped:
        key, val = stripped.split(":", 1)
        key_clean = key.strip()
        if key_clean in _HEADER_KEY_MAP:
            en_key = _HEADER_KEY_MAP[key_clean]
            en_val = val.strip()
            if en_key == "Requirements":
                en_val = _translate_requirements(en_val)
            else:
                # Translate trailing tag like "(artırılmış)" while keeping "(augmented)"
                m_tag = _TRAILING_TAG_RE.search(en_val)
                if m_tag:
                    raw_tag = m_tag.group(1).strip()
                    mapped_tag = _ORIGIN_TAG_MAP.get(tr_lower(raw_tag))
                    if mapped_tag:
                        en_val = f"{en_val[:m_tag.start()].strip()} ({mapped_tag})"
            return f"{en_key}: {en_val}"

    return _translate_stat_line(stripped, data)


def normalize_poe2_clipboard_text(raw_text: str) -> str:
    """Türkçe PoE 2 eşya metnini standart İngilizce PoE 2 formatına çevirir; İngilizce metni değiştirmez."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not is_turkish_poe2_item_text(normalized):
        return raw_text

    data = load_tr_client_map()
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
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    k_clean = k.strip()
                    v_clean = v.strip()
                    if k_clean in ("Eşya Sınıfı", "Öğe Sınıfı"):
                        out_lines.append(f"Item Class: {_translate_class(v_clean, data)}")
                        continue
                    if k_clean == "Nadirlik":
                        rarity = _RARITY_MAP.get(tr_lower(v_clean), v_clean)
                        out_lines.append(f"Rarity: {rarity}")
                        continue
                header_name_lines.append(ln)

            if rarity == "Unique" and len(header_name_lines) >= 2:
                uniq_tr = header_name_lines[0]
                base_tr = header_name_lines[1]
                out_lines.append(data["uniques_low"].get(tr_lower(uniq_tr), uniq_tr))
                out_lines.append(_translate_base_or_magic_name(base_tr, rarity, data))
            elif rarity == "Rare" and len(header_name_lines) >= 2:
                out_lines.append(header_name_lines[0])
                out_lines.append(_translate_base_or_magic_name(header_name_lines[1], rarity, data))
            else:
                for nl in header_name_lines:
                    out_lines.append(_translate_base_or_magic_name(nl, rarity, data))
            out_blocks.append("\n".join(out_lines))
        else:
            out_lines = [_normalize_property_or_line(ln, data) for ln in lines]
            out_blocks.append("\n".join(out_lines))

    return "\n--------\n".join(out_blocks)

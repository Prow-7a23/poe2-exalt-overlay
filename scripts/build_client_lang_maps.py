#!/usr/bin/env python3
"""Tüm 10 İngilizce dışı Path of Exile 2 oyun istemcisi dili için çevrimdışı sözlük üretir.

Kaynaklar:
- fr, de, pt, ru, th, tw (cmn-Hant), es, kr (ko), jp (ja): Exiled-Exchange-2 (MIT) + poe2db.tw
- tr: poe2db.tw/tr + poe2db.tw/us + doğrulanmış Türkçe istemci başlıkları
"""

from __future__ import annotations

import html as htmllib
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "poe2_exalt_overlay" / "data" / "client_maps"
TR_EXISTING_PATH = ROOT / "poe2_exalt_overlay" / "data" / "tr_client_map.json"
UA = "Mozilla/5.0 (compatible; PoE2ExaltOverlay/1.9.2)"
EE2_RAW = "https://raw.githubusercontent.com/Kvan7/Exiled-Exchange-2/master/renderer/public/data"

# (app_code, ee2_dir, poe2db_code, is_cjk_or_nospace)
EE2_LANGS: list[tuple[str, str, str, bool]] = [
    ("fr", "fr", "fr", False),
    ("de", "de", "de", False),
    ("pt", "pt", "pt", False),
    ("ru", "ru", "ru", False),
    ("th", "th", "th", True),
    ("tw", "cmn-Hant", "tw", True),
    ("es", "es", "sp", False),
    ("kr", "ko", "kr", False),
    ("jp", "ja", "jp", True),
]

BASE_CATEGORIES = [
    "Claws", "Daggers", "Wands", "One_Hand_Swords", "One_Hand_Axes",
    "One_Hand_Maces", "Sceptres", "Spears", "Flails", "Bows", "Staves",
    "Two_Hand_Swords", "Two_Hand_Axes", "Two_Hand_Maces", "Quarterstaves",
    "Crossbows", "Traps", "Talismans", "Quivers", "Tower_Shields",
    "Targes", "Bucklers", "Crest_Shields", "Foci", "Gloves", "Boots",
    "Body_Armours", "Helmets", "Amulets", "Rings", "Belts", "Life_Flasks",
    "Mana_Flasks", "Charms", "Stackable_Currency", "Augment", "Omen",
    "Liquid_Emotions", "Waystones", "Map_Fragments", "Inscribed_Ultimatum",
    "Tablet", "Trial_Coins", "Pinnacle_Keys", "Jewels", "Vault_Keys", "Relics",
]

# Maps EE2 client_strings.js keys -> English PoE 2 header names
HEADER_KEY_TO_EN: dict[str, str] = {
    "ITEM_CLASS": "Item Class",
    "RARITY": "Rarity",
    "ITEM_LEVEL": "Item Level",
    "MAP_TIER": "Waystone Tier",
    "WAYSTONE_TIER": "Waystone Tier",
    "AREA_LEVEL": "Area Level",
    "STACK_SIZE": "Stack Size",
    "SOCKETS": "Sockets",
    "QUALITY": "Quality",
    "PHYSICAL_DAMAGE": "Physical Damage",
    "ELEMENTAL_DAMAGE": "Elemental Damage",
    "FIRE_DAMAGE": "Fire Damage",
    "COLD_DAMAGE": "Cold Damage",
    "LIGHTNING_DAMAGE": "Lightning Damage",
    "CRIT_CHANCE": "Critical Hit Chance",
    "ATTACK_SPEED": "Attacks per Second",
    "ARMOUR": "Armour",
    "EVASION": "Evasion Rating",
    "ENERGY_SHIELD": "Energy Shield",
    "RUNIC_WARD": "Runic Ward",
    "BLOCK_CHANCE": "Block chance",
    "BASE_SPIRIT": "Spirit",
    "REQUIREMENTS": "Requirements",
    "REQUIRES": "Requirements",
    "PRICE_NOTE": "Note",
    "GRANTS_SKILL": "Grants Skill",
    "RELOAD_SPEED": "Reload Time",
}

RARITY_KEY_TO_EN: dict[str, str] = {
    "RARITY_NORMAL": "Normal",
    "RARITY_MAGIC": "Magic",
    "RARITY_RARE": "Rare",
    "RARITY_UNIQUE": "Unique",
    "RARITY_CURRENCY": "Currency",
    "RARITY_GEM": "Gem",
}

FLAG_KEY_TO_EN: dict[str, str] = {
    "CORRUPTED": "Corrupted",
    "MIRRORED": "Mirrored",
    "SANCTIFIED": "Sanctified",
}

MOD_HEADER_KEY_TO_EN: dict[str, str] = {
    "PREFIX_MODIFIER": "Prefix Modifier",
    "SUFFIX_MODIFIER": "Suffix Modifier",
    "IMPLICIT_MODIFIER": "Implicit Modifier",
    "ENCHANT_MODIFIER": "Enchant Modifier",
    "CORRUPTED_MODIFIER": "Corrupted Modifier",
    "CRAFTED_MODIFIER": "Crafted Modifier",
    "FRACTURED_MODIFIER": "Fractured Modifier",
    "DESECRATED_MODIFIER": "Desecrated Modifier",
}

# Verified extra requirement/tier/property tokens per language
EXTRA_LANG_DATA: dict[str, dict[str, Any]] = {
    "fr": {
        "headers": {"Allonge": "Weapon Range", "Dégâts de chaos": "Chaos Damage", "Rareté de l'objet": "Item Rarity"},
        "tier_words": ["Palier:", "Niveau:", "Rang:"],
        "req_tokens": [
            [r"\bNiveau\b", "Level"],
            [r"\bFor(?:ce)?\b", "Str"],
            [r"\bDex(?:térité)?\b", "Dex"],
            [r"\bInt(?:elligence)?\b", "Int"],
        ],
        "unidentified": ["Non identifié", "Non identifiée"],
        "origin_tags": {"augmenté": "augmented", "implicite": "implicit", "rune": "rune", "enchanté": "enchant"},
    },
    "de": {
        "headers": {"Waffenreichweite": "Weapon Range", "Chaosschaden": "Chaos Damage", "Gegenstandsseltenheit": "Item Rarity"},
        "tier_words": ["Stufe:", "Rang:", "Level:"],
        "req_tokens": [
            [r"\bStufe\b", "Level"],
            [r"\bStärke\b", "Str"],
            [r"\bStr\b", "Str"],
            [r"\bGeschick(?:lichkeit)?\b", "Dex"],
            [r"\bGes\b", "Dex"],
            [r"\bIntelligenz\b", "Int"],
        ],
        "unidentified": ["Nicht identifiziert"],
        "origin_tags": {"erhöht": "augmented", "implizit": "implicit", "rune": "rune"},
    },
    "pt": {
        "headers": {"Alcance da Arma": "Weapon Range", "Dano de Caos": "Chaos Damage", "Raridade de Itens": "Item Rarity"},
        "tier_words": ["Tier:", "Grau:", "Nível:"],
        "req_tokens": [
            [r"\bNível\b", "Level"],
            [r"\bFor(?:ça)?\b", "Str"],
            [r"\bDes(?:treza)?\b", "Dex"],
            [r"\bInt(?:eligência)?\b", "Int"],
        ],
        "unidentified": ["Não Identificado", "Não identificado"],
        "origin_tags": {"aumentado": "augmented", "implícito": "implicit", "runa": "rune"},
    },
    "ru": {
        "headers": {"Дальность оружия": "Weapon Range", "Урон хаосом": "Chaos Damage", "Редкость предметов": "Item Rarity"},
        "tier_words": ["Уровень:", "Ранг:", "Тир:"],
        "req_tokens": [
            [r"Уровень", "Level"],
            [r"Сила|Сил\.", "Str"],
            [r"Ловкость|Лов\.", "Dex"],
            [r"Интеллект|Инт\.", "Int"],
        ],
        "unidentified": ["Неопознано"],
        "origin_tags": {"увеличен": "augmented", "собственное": "implicit", "руна": "rune"},
    },
    "th": {
        "headers": {"ระยะของอาวุธ": "Weapon Range", "ความเสียหายเคออส": "Chaos Damage", "ความหายากของไอเท็ม": "Item Rarity"},
        "tier_words": ["ระดับ:", "เทียร์:", "ขั้น:"],
        "req_tokens": [
            [r"เลเวล", "Level"],
            [r"ความแข็งแกร่ง|Str", "Str"],
            [r"ความว่องไว|Dex", "Dex"],
            [r"ปัญญา|Int", "Int"],
        ],
        "unidentified": ["ยังไม่ตรวจสอบ"],
        "origin_tags": {
            "ม็อดแฝง": "implicit",
            "อักขระ": "rune",
            "เอนแชนท์": "enchant",
            "แตกร้าว": "fractured",
            "สามานย์": "desecrated",
            "ที่ถูกคราฟท์": "crafted",
        },
    },
    "tw": {
        "headers": {"武器範圍": "Weapon Range", "混沌傷害": "Chaos Damage", "物品稀有度": "Item Rarity", "保護": "Runic Ward"},
        "rarities": {"普通": "Normal", "一般": "Normal", "魔法": "Magic", "稀有": "Rare", "傳奇": "Unique", "通貨": "Currency", "寶石": "Gem"},
        "tier_words": ["階級:", "階級：", "等級:", "等級："],
        "req_tokens": [
            [r"等級", "Level"],
            [r"力量", "Str"],
            [r"敏捷", "Dex"],
            [r"智慧", "Int"],
        ],
        "unidentified": ["未鑑定"],
        "origin_tags": {
            "固定詞綴": "implicit",
            "固定": "implicit",
            "符文": "rune",
            "附魔": "enchant",
            "已破裂": "fractured",
            "破裂": "fractured",
            "已褻瀆": "desecrated",
            "褻瀆": "desecrated",
            "已工藝": "crafted",
            "工藝": "crafted",
        },
    },
    "es": {
        "headers": {"Alcance de arma": "Weapon Range", "Daño de caos": "Chaos Damage", "Rareza de objetos": "Item Rarity"},
        "tier_words": ["Grado:", "Nivel:", "Rango:"],
        "req_tokens": [
            [r"\bNivel\b", "Level"],
            [r"\bFue(?:rza)?\b", "Str"],
            [r"\bDes(?:treza)?\b", "Dex"],
            [r"\bInt(?:eligencia)?\b", "Int"],
        ],
        "unidentified": ["Sin identificar"],
        "origin_tags": {"aumentado": "augmented", "implícito": "implicit", "runa": "rune"},
    },
    "kr": {
        "headers": {"무기 범위": "Weapon Range", "카오스 피해": "Chaos Damage"},
        "tier_words": ["등급:", "티어:", "레벨:"],
        "req_tokens": [
            [r"레벨", "Level"],
            [r"힘", "Str"],
            [r"민첩", "Dex"],
            [r"지능", "Int"],
        ],
        "unidentified": ["미확인"],
        "origin_tags": {
            "고정 속성 부여": "implicit",
            "고정": "implicit",
            "룬": "rune",
            "향상": "enchant",
            "분열된": "fractured",
            "훼손된": "desecrated",
            "제작된": "crafted",
        },
    },
    "jp": {
        "headers": {"武器攻撃距離": "Weapon Range", "混沌ダメージ": "Chaos Damage", "アイテムレアリティ": "Item Rarity"},
        "tier_words": ["ティア:", "ティア：", "ランク:", "ランク："],
        "req_tokens": [
            [r"レベル", "Level"],
            [r"筋力", "Str"],
            [r"器用さ", "Dex"],
            [r"知性", "Int"],
        ],
        "unidentified": ["未鑑定"],
        "origin_tags": {
            "暗黙モッド": "implicit",
            "暗黙": "implicit",
            "ルーン": "rune",
            "エンハンス": "enchant",
            "フラクチャー": "fractured",
            "冒涜": "desecrated",
            "クラフト": "crafted",
        },
    },
}

_WS_RE = re.compile(r"\s+")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_JS_STR_RE = re.compile(r"^\s*([A-Z0-9_]+)\s*:\s*'((?:\\'|[^'])*)'", re.MULTILINE)
_JS_DSTR_RE = re.compile(r'^\s*([A-Z0-9_]+)\s*:\s*"((?:\\"|[^"])*)"', re.MULTILINE)


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "ignore")


def parse_client_strings_js(js: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in _JS_STR_RE.findall(js):
        out[k] = v.replace("\\'", "'")
    for k, v in _JS_DSTR_RE.findall(js):
        out[k] = v.replace('\\"', '"')
    return out


def clean_label(val: str) -> str:
    return val.strip().rstrip(":：").strip()


def norm_template(s: str) -> str:
    # Strip trailing EE2 matchers whitespace and collapse spaces
    return _WS_RE.sub(" ", s.replace("\u3000", " ")).strip()


def fetch_poe2db_classes(p2db_code: str, us_links: dict[str, str]) -> dict[str, str]:
    classes: dict[str, str] = {}
    try:
        html = fetch_text(f"https://poe2db.tw/{p2db_code}/Items")
        link_re = re.compile(r'href="([A-Za-z0-9_]+)"[^>]*>([^<]{1,60})</a>')
        links = {h: htmllib.unescape(t).strip() for h, t in link_re.findall(html)}
        for slug in BASE_CATEGORIES:
            loc = links.get(slug, "").strip()
            en = us_links.get(slug, "").strip()
            if loc and en and loc != en:
                classes[loc] = en
    except Exception as exc:
        print(f"  [warn] poe2db classes {p2db_code}: {exc}", file=sys.stderr)
    return classes


def build_ee2_lang(app_code: str, ee2_dir: str, p2db_code: str, is_cjk: bool, us_links: dict[str, str]) -> dict[str, Any]:
    print(f"[{app_code}] Fetching {ee2_dir} from Exiled-Exchange-2 + poe2db.tw/{p2db_code}...")
    cs_js = fetch_text(f"{EE2_RAW}/{ee2_dir}/client_strings.js")
    cs = parse_client_strings_js(cs_js)

    extra = EXTRA_LANG_DATA[app_code]
    headers: dict[str, str] = {}
    for k, en in HEADER_KEY_TO_EN.items():
        if k in cs:
            cl = clean_label(cs[k])
            if cl and cl != en:
                headers.setdefault(cl, en)
    for k, en in extra["headers"].items():
        headers.setdefault(k, en)

    rarities: dict[str, str] = {}
    for k, en in RARITY_KEY_TO_EN.items():
        if k in cs:
            cl = cs[k].strip()
            if cl:
                rarities[cl.lower()] = en
    if "rarities" in extra:
        rarities = {k.lower(): v for k, v in extra["rarities"].items()}

    flags: dict[str, str] = {}
    for k, en in FLAG_KEY_TO_EN.items():
        if k in cs:
            cl = cs[k].strip()
            if cl:
                flags[cl.lower()] = en
    for u in extra["unidentified"]:
        flags[u.lower()] = "Unidentified"

    mod_headers: dict[str, str] = {}
    for k, en in MOD_HEADER_KEY_TO_EN.items():
        if k in cs:
            cl = cs[k].strip()
            if cl and cl != en:
                mod_headers[cl] = en
    for tw in extra["tier_words"]:
        mod_headers[tw] = "Tier:"

    # Fetch items.ndjson (bases + uniques)
    items_raw = fetch_text(f"{EE2_RAW}/{ee2_dir}/items.ndjson")
    bases: dict[str, str] = {}
    uniques: dict[str, str] = {}
    for line in items_raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        loc = (obj.get("name") or "").strip()
        ref = (obj.get("refName") or "").strip()
        ns = (obj.get("namespace") or "").upper()
        if not loc or not ref or loc == ref or ns == "GEM":
            continue
        if ns == "UNIQUE":
            uniques.setdefault(loc, ref)
        else:
            bases.setdefault(loc, ref)

    # Fetch stats.ndjson (mod templates — prefer real explicit/implicit stats over pseudo totals)
    stats_raw = fetch_text(f"{EE2_RAW}/{ee2_dir}/stats.ndjson")
    mods: dict[str, str] = {}
    pseudo_mods: dict[str, str] = {}
    for line in stats_raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        ref = norm_template(obj.get("ref") or "")
        if not ref or "\n" in ref:
            continue
        trade_ids = (obj.get("trade") or {}).get("ids") or {}
        is_pseudo_only = bool(trade_ids) and set(trade_ids.keys()) == {"pseudo"}
        target = pseudo_mods if is_pseudo_only else mods
        ref_hashes = ref.count("#")
        for m in obj.get("matchers") or []:
            if not isinstance(m, dict):
                continue
            s = norm_template(m.get("string") or "")
            if not s or "\n" in s or s == ref:
                continue
            if "value" in m and m.get("value") is not None:
                continue
            if s.count("#") != ref_hashes:
                continue
            key = s.lower()
            target.setdefault(key, ref)
    # Only add pseudo entries where no real explicit/implicit template exists
    for k, v in pseudo_mods.items():
        mods.setdefault(k, v)

    classes = fetch_poe2db_classes(p2db_code, us_links)

    # Extract marker headers that uniquely identify this language's Item Class line
    item_class_markers = []
    if "ITEM_CLASS" in cs:
        m = clean_label(cs["ITEM_CLASS"])
        if m:
            item_class_markers.append(m)

    payload = {
        "lang": app_code,
        "source": f"Exiled-Exchange-2 (MIT, {ee2_dir}) + poe2db.tw/{p2db_code}",
        "cjk": is_cjk,
        "item_class_markers": item_class_markers,
        "headers": dict(sorted(headers.items())),
        "rarities": dict(sorted(rarities.items())),
        "flags": dict(sorted(flags.items())),
        "mod_headers": dict(sorted(mod_headers.items())),
        "origin_tags": extra["origin_tags"],
        "req_tokens": extra["req_tokens"],
        "classes": dict(sorted(classes.items())),
        "bases": dict(sorted(bases.items())),
        "uniques": dict(sorted(uniques.items())),
        "mods": dict(sorted(mods.items())),
    }
    print(
        f"  [{app_code}] classes={len(classes)}, bases={len(bases)}, "
        f"uniques={len(uniques)}, mods={len(mods)}, headers={len(headers)}"
    )
    return payload


TR_BAD_MOD_KEYS: frozenset[str] = frozenset({
    "gain #% of elemental damage as extra cold damage",
    "#% increased movement speed penalty while readied",
    "#% increased duration of ıgnite, shock and chill on enemies",
    "#% increased ıgnite magnitude",
})

TR_MOD_VIEW_PAGES: tuple[str, ...] = (
    "Rings", "Amulets", "Belts", "Quivers", "Foci", "Bucklers", "Targes", "Tower_Shields", "Crest_Shields",
    "One_Hand_Swords", "Two_Hand_Swords", "One_Hand_Axes", "Two_Hand_Axes", "One_Hand_Maces", "Two_Hand_Maces",
    "Quarterstaves", "Bows", "Crossbows", "Wands", "Staves", "Sceptres", "Spears", "Flails", "Daggers", "Claws",
    "Talismans", "Ruby", "Emerald", "Sapphire", "Life_Flasks", "Mana_Flasks", "Charms", "Waystones", "Tablet",
    "Body_Armours_str", "Body_Armours_dex", "Body_Armours_int", "Body_Armours_str_dex", "Body_Armours_str_int", "Body_Armours_dex_int",
    "Helmets_str", "Helmets_dex", "Helmets_int", "Gloves_str", "Gloves_dex", "Gloves_int",
    "Boots_str", "Boots_dex", "Boots_int",
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_PLAIN_NUM_RE = re.compile(r"\(\s*\d+(?:\.\d+)?\s*[—–-]\s*\d+(?:\.\d+)?\s*\)|\d+(?:\.\d+)?")


def _tr_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _clean_html_lines(raw: str) -> list[str]:
    text = raw.replace("<br/>", "\n").replace("<br>", "\n").replace("<br />", "\n")
    text = htmllib.unescape(_HTML_TAG_RE.sub("", text))
    return [_WS_RE.sub(" ", ln).strip() for ln in text.splitlines() if ln.strip()]


def _extract_modsview(page_html: str) -> dict[str, Any]:
    m = re.search(r"new ModsView\((\{.*?\})\);", page_html, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(1))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def fetch_tr_extra_mods(existing_mods: dict[str, str]) -> dict[str, str]:
    """Fetches verified Turkish mod templates across all matching poe2db.tw ModsView sections."""
    def _fetch_page(page: str) -> dict[str, str]:
        out: dict[str, str] = {}
        try:
            tr_mv = _extract_modsview(fetch_text(f"https://poe2db.tw/tr/{page}"))
            us_mv = _extract_modsview(fetch_text(f"https://poe2db.tw/us/{page}"))
        except Exception:
            return out
        for sec, tr_rows in tr_mv.items():
            us_rows = us_mv.get(sec)
            if not isinstance(tr_rows, list) or not isinstance(us_rows, list):
                continue
            if len(tr_rows) != len(us_rows) or not tr_rows:
                continue
            for tr_r, us_r in zip(tr_rows, us_rows):
                if not isinstance(tr_r, dict) or not isinstance(us_r, dict):
                    continue
                if (
                    tr_r.get("Level") != us_r.get("Level")
                    or tr_r.get("ModGenerationTypeID") != us_r.get("ModGenerationTypeID")
                    or tr_r.get("ModFamilyList") != us_r.get("ModFamilyList")
                ):
                    continue
                tr_lines = _clean_html_lines(tr_r.get("str") or "")
                us_lines = _clean_html_lines(us_r.get("str") or "")
                if len(tr_lines) != len(us_lines):
                    continue
                for tl, ul in zip(tr_lines, us_lines):
                    if not tl or not ul or tl == ul:
                        continue
                    t_tpl = _WS_RE.sub(" ", _PLAIN_NUM_RE.sub("#", tl)).strip()
                    u_tpl = _WS_RE.sub(" ", _PLAIN_NUM_RE.sub("#", ul)).strip()
                    if t_tpl.count("#") != u_tpl.count("#"):
                        continue
                    key = _tr_lower(t_tpl)
                    if key in TR_BAD_MOD_KEYS or key.isascii():
                        continue
                    if key not in existing_mods and key not in out:
                        out[key] = u_tpl
        return out

    added: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(_fetch_page, TR_MOD_VIEW_PAGES):
            for k, v in res.items():
                added.setdefault(k, v)
    return added


def build_tr_payload(*, fetch_extra: bool = False) -> dict[str, Any]:
    existing: dict[str, Any] = {}
    tr_out = OUT_DIR / "tr.json"
    if tr_out.exists():
        existing = json.loads(tr_out.read_text(encoding="utf-8"))
    elif TR_EXISTING_PATH.exists():
        existing = json.loads(TR_EXISTING_PATH.read_text(encoding="utf-8"))

    headers = {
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
        "Canavar Seviyesi": "Monster Level",
        "Kalan Dirilme": "Revives Available",
        "Paket Boyutu": "Pack Size",
        "Sınırlı": "Limited to",
        "Yetenek Verir": "Grants Skill",
        "Beceri Verir": "Grants Skill",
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
    for k, v in (existing.get("headers") or {}).items():
        headers.setdefault(k, v)

    classes = dict(existing.get("classes") or {})
    for ck in ("Emerald", "Ruby", "Sapphire"):
        classes.setdefault(ck, "Jewels")

    mods = {
        k: v for k, v in (existing.get("mods") or {}).items()
        if k not in TR_BAD_MOD_KEYS
    }
    if fetch_extra:
        extra = fetch_tr_extra_mods(mods)
        mods.update(extra)

    return {
        "lang": "tr",
        "source": "poe2db.tw/tr + poe2db.tw/us",
        "cjk": False,
        "item_class_markers": ["Eşya Sınıfı", "Öğe Sınıfı"],
        "headers": headers,
        "rarities": {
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
        },
        "flags": {
            "bozulmuş": "Corrupted",
            "tanımlanmamış": "Unidentified",
            "tanımlanmadı": "Unidentified",
            "aynalanmış": "Mirrored",
            "kutsanmış": "Sanctified",
        },
        "mod_headers": {
            "Ön Ek Değiştirici": "Prefix Modifier",
            "Son Ek Değiştirici": "Suffix Modifier",
            "Yerleşik Değiştirici": "Implicit Modifier",
            "Kirletilmiş Değiştirici": "Desecrated Modifier",
            "Efsun Değiştirici": "Enchant Modifier",
            "Parçalanmış Değiştirici": "Fractured Modifier",
            "Üretilmiş Değiştirici": "Crafted Modifier",
            "Rün Değiştirici": "Rune Modifier",
            "Eşsiz Değiştirici": "Unique Modifier",
            "Benzersiz Değiştirici": "Unique Modifier",
            "Bozulmuş Değiştirici": "Corrupted Modifier",
            "Ön Ek": "Prefix",
            "Son Ek": "Suffix",
            "Yerleşik": "Implicit",
            "Kirletilmiş": "Desecrated",
            "Parçalanmış": "Fractured",
            "Efsun": "Enchant",
            "Üretilmiş": "Crafted",
            "Kademe:": "Tier:",
        },
        "origin_tags": {
            "artırılmış": "augmented",
            "yerleşik": "implicit",
            "rün": "rune",
            "efsun": "enchant",
            "parçalanmış": "fractured",
            "kirletilmiş": "desecrated",
            "üretilmiş": "crafted",
            "takviye": "augment",
        },
        "req_tokens": [
            [r"\bSeviye\b", "Level"],
            [r"\bKuv(?:vet)?\b", "Str"],
            [r"\bÇvk\b", "Dex"],
            [r"\bÇev(?:iklik)?\b", "Dex"],
            [r"\bZek(?:a|â)?\b", "Int"],
        ],
        "classes": dict(sorted(classes.items())),
        "bases": {
            k: v.removeprefix("/tr/").strip()
            for k, v in (existing.get("bases") or {}).items()
            if not v.startswith("/tr/") or len(v) > 4
        },
        "uniques": {
            k: v.removeprefix("/tr/").strip()
            for k, v in (existing.get("uniques") or {}).items()
            if not v.startswith("/tr/") or len(v) > 4
        },
        "mods": dict(sorted(mods.items())),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("Fetching poe2db.tw/us/Items for English class reference...")
    us_html = fetch_text("https://poe2db.tw/us/Items")
    link_re = re.compile(r'href="([A-Za-z0-9_]+)"[^>]*>([^<]{1,60})</a>')
    us_links = {h: htmllib.unescape(t).strip() for h, t in link_re.findall(us_html)}

    # 1. Turkish map (preserved from verified poe2db.tw/tr build + extra ModsView sections)
    tr_payload = build_tr_payload(fetch_extra=True)
    (OUT_DIR / "tr.json").write_text(json.dumps(tr_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[tr] wrote client_maps/tr.json ({(OUT_DIR / 'tr.json').stat().st_size / 1024:.1f} KB, mods={len(tr_payload['mods'])})")

    # 2. All 9 other official PoE 2 languages
    with ThreadPoolExecutor(max_workers=5) as ex:
        futs = {
            ex.submit(build_ee2_lang, app_code, ee2_dir, p2db_code, is_cjk, us_links): app_code
            for app_code, ee2_dir, p2db_code, is_cjk in EE2_LANGS
        }
        for fut in as_completed(futs):
            app_code = futs[fut]
            payload = fut.result()
            out_path = OUT_DIR / f"{app_code}.json"
            out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"  -> wrote {out_path.name} ({out_path.stat().st_size / 1024:.1f} KB)")

    total_kb = sum(p.stat().st_size for p in OUT_DIR.glob("*.json")) / 1024
    print(f"\nDone! Total client_maps size: {total_kb / 1024:.2f} MB across {len(list(OUT_DIR.glob('*.json')))} languages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

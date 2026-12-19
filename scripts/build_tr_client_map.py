#!/usr/bin/env python3
"""poe2db.tw/tr ve poe2db.tw/us üzerinden resmi PoE 2 Türkçe↔İngilizce sözlüğü üretir."""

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
OUT_PATH = ROOT / "poe2_exalt_overlay" / "data" / "tr_client_map.json"
UA = "Mozilla/5.0 (compatible; PoE2ExaltOverlay/1.9.1)"

BASE_CATEGORIES = [
    "Claws",
    "Daggers",
    "Wands",
    "One_Hand_Swords",
    "One_Hand_Axes",
    "One_Hand_Maces",
    "Sceptres",
    "Spears",
    "Flails",
    "Bows",
    "Staves",
    "Two_Hand_Swords",
    "Two_Hand_Axes",
    "Two_Hand_Maces",
    "Quarterstaves",
    "Crossbows",
    "Traps",
    "Talismans",
    "Quivers",
    "Tower_Shields",
    "Targes",
    "Bucklers",
    "Crest_Shields",
    "Foci",
    "Gloves",
    "Boots",
    "Body_Armours",
    "Helmets",
    "Amulets",
    "Rings",
    "Belts",
    "Life_Flasks",
    "Mana_Flasks",
    "Charms",
    "Stackable_Currency",
    "Augment",
    "Omen",
    "Liquid_Emotions",
    "Waystones",
    "Map_Fragments",
    "Inscribed_Ultimatum",
    "Tablet",
    "Trial_Coins",
    "Pinnacle_Keys",
    "Jewels",
    "Vault_Keys",
    "Relics",
    "Unique_item",
]

MOD_VIEW_PAGES = [
    "Body_Armours_str",
    "Body_Armours_dex",
    "Body_Armours_int",
    "Body_Armours_str_dex",
    "Body_Armours_str_int",
    "Body_Armours_dex_int",
    "Helmets_str",
    "Helmets_dex",
    "Helmets_int",
    "Helmets_str_dex",
    "Helmets_str_int",
    "Helmets_dex_int",
    "Gloves_str",
    "Gloves_dex",
    "Gloves_int",
    "Gloves_str_dex",
    "Gloves_str_int",
    "Gloves_dex_int",
    "Boots_str",
    "Boots_dex",
    "Boots_int",
    "Boots_str_dex",
    "Boots_str_int",
    "Boots_dex_int",
    "Tower_Shields",
    "Crest_Shields",
    "Targes",
    "Bucklers",
    "Foci",
    "Quivers",
    "One_Hand_Swords",
    "Two_Hand_Swords",
    "One_Hand_Axes",
    "Two_Hand_Axes",
    "One_Hand_Maces",
    "Two_Hand_Maces",
    "Quarterstaves",
    "Bows",
    "Crossbows",
    "Wands",
    "Staves",
    "Sceptres",
    "Spears",
    "Flails",
    "Daggers",
    "Claws",
    "Talismans",
    "Rings",
    "Amulets",
    "Belts",
    "Ruby",
    "Emerald",
    "Sapphire",
    "Life_Flasks",
    "Mana_Flasks",
    "Charms",
    "Waystones",
]

MOD_SECTIONS = [
    "normal",
    "corrupted",
    "desecrated",
    "essence",
    "perfect_essence",
    "enchant",
    "liquid",
    "socketable",
]

# Turkish-aware lowercase helper
def tr_lower(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def fetch_url(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read().decode("utf-8", "ignore")


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_NUM_RANGE_RE = re.compile(r"[+-]?\(\s*\d+(?:\.\d+)?\s*[—–-]\s*\d+(?:\.\d+)?\s*\)|[+-]?\d+(?:\.\d+)?")
_PLAIN_NUM_RE = re.compile(r"\(\s*\d+(?:\.\d+)?\s*[—–-]\s*\d+(?:\.\d+)?\s*\)|\d+(?:\.\d+)?")


def clean_html_text(raw: str) -> str:
    text = raw.replace("<br/>", "\n").replace("<br>", "\n").replace("<br />", "\n")
    text = htmllib.unescape(_TAG_RE.sub("", text))
    lines = [_WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def slug_to_en_name(slug: str) -> str:
    return htmllib.unescape(slug.split("#")[0].split("?")[0]).replace("_", " ").strip()


def templatize_stat(line: str) -> tuple[str, int]:
    """Replaces numeric values/ranges with '#', preserving signs/+/-/% around numbers."""
    count = 0

    def _repl(_m: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return "#"

    tpl = _PLAIN_NUM_RE.sub(_repl, line)
    return _WS_RE.sub(" ", tpl).strip(), count


def fetch_items_index() -> tuple[dict[str, str], dict[str, str]]:
    """Returns (tr_class_to_en, category_slug_to_tr_class)."""
    tr_html = fetch_url("https://poe2db.tw/tr/Items")
    us_html = fetch_url("https://poe2db.tw/us/Items")
    link_re = re.compile(r'href="([A-Za-z0-9_]+)"[^>]*>([^<]{2,50})</a>')
    tr_links = {h: htmllib.unescape(t).strip() for h, t in link_re.findall(tr_html)}
    us_links = {h: htmllib.unescape(t).strip() for h, t in link_re.findall(us_html)}

    classes: dict[str, str] = {}
    for slug in BASE_CATEGORIES:
        tr_name = tr_links.get(slug, "").strip()
        us_name = us_links.get(slug, "").strip()
        if tr_name and us_name and tr_name != us_name:
            classes[tr_name] = us_name
    # Common PoE 2 Turkish class aliases seen in client tooltips
    classes.update({
        "Gövde Zırhı": "Body Armours",
        "Tek Elli Kılıç": "One Hand Swords",
        "Çift Elli Kılıç": "Two Hand Swords",
        "İki Elli Kılıç": "Two Hand Swords",
        "Tek Elli Balta": "One Hand Axes",
        "Çift Elli Balta": "Two Hand Axes",
        "İki Elli Balta": "Two Hand Axes",
        "Tek Elli Topuz": "One Hand Maces",
        "Çift Elli Topuz": "Two Hand Maces",
        "İki Elli Topuz": "Two Hand Maces",
        "Dövüş Sopası": "Quarterstaves",
        "Pençe": "Claws",
        "Hançer": "Daggers",
        "Değnek": "Wands",
        "Septer": "Sceptres",
        "Asa": "Staves",
        "Mızrak": "Spears",
        "Gürz": "Flails",
        "Yay": "Bows",
        "Arbalet": "Crossbows",
        "Talisman": "Talismans",
        "Sadak": "Quivers",
        "Kule Kalkanı": "Shields",
        "Armalı Kalkan": "Shields",
        "Targe": "Targes",
        "Küçük Kalkan": "Bucklers",
        "Odak": "Foci",
        "Eldiven": "Gloves",
        "Ayakkabı": "Boots",
        "Başlık": "Helmets",
        "Kask": "Helmets",
        "Kolye": "Amulets",
        "Yüzük": "Rings",
        "Kemer": "Belts",
        "Can Şişesi": "Life Flasks",
        "Mana Şişesi": "Mana Flasks",
        "Tılsım": "Charms",
        "Biriktirilebilir Para": "Stackable Currency",
        "Para Birimi": "Stackable Currency",
        "Takviye": "Socketable",
        "Soketlenebilir": "Socketable",
        "Yoltaşı": "Waystones",
        "Mücevher": "Jewels",
        "Yadigâr": "Relics",
        "Alamet": "Omen",
        "Sıvı Duygular": "Liquid Emotions",
        "Tablet": "Tablet",
        "Yetenek Taşı": "Skill Gems",
        "Destek Taşı": "Support Gems",
    })
    return classes, tr_links


def fetch_category_bases(slug: str) -> tuple[dict[str, str], dict[str, str]]:
    """Pairs Turkish anchor names with English anchor names via href slug on poe2db.tw."""
    bases: dict[str, str] = {}
    uniques: dict[str, str] = {}
    try:
        tr_html = fetch_url(f"https://poe2db.tw/tr/{slug}")
        us_html = fetch_url(f"https://poe2db.tw/us/{slug}")
    except Exception as exc:
        print(f"  [warn] category {slug} failed: {exc}", file=sys.stderr)
        return bases, uniques

    white_re = re.compile(
        r'class="(whiteitem|uniqueitem|currency|gemitem)[^"]*"[^>]*href="([^"]+)"[^>]*>([^<]+)</a>',
        re.IGNORECASE,
    )
    us_map: dict[str, str] = {}
    for _cls, href, text in white_re.findall(us_html):
        name = htmllib.unescape(text).strip()
        if name:
            us_map[href] = name

    for cls, href, text in white_re.findall(tr_html):
        tr_name = htmllib.unescape(text).strip()
        en_name = us_map.get(href) or slug_to_en_name(href)
        if not tr_name or not en_name or tr_name == en_name:
            continue
        if cls.lower() == "uniqueitem":
            uniques[tr_name] = en_name
        else:
            bases[tr_name] = en_name
    return bases, uniques


def extract_modsview(page_html: str) -> dict[str, Any] | None:
    m = re.search(r"new ModsView\((\{.*?\})\);", page_html, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except Exception:
        return None


def fetch_mod_page_pairs(page: str) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Returns (mod_templates_tr_lower_to_en, affix_names_tr_to_en, extra_classes)."""
    mods: dict[str, str] = {}
    affixes: dict[str, str] = {}
    extra_classes: dict[str, str] = {}
    try:
        tr_mv = extract_modsview(fetch_url(f"https://poe2db.tw/tr/{page}"))
        us_mv = extract_modsview(fetch_url(f"https://poe2db.tw/us/{page}"))
    except Exception as exc:
        print(f"  [warn] mod page {page} failed: {exc}", file=sys.stderr)
        return mods, affixes, extra_classes
    if not tr_mv or not us_mv:
        return mods, affixes, extra_classes

    # Grab baseitem class mapping
    bi = tr_mv.get("baseitem") or {}
    cn = bi.get("cn", "").strip()
    ln = clean_html_text(bi.get("link_name", ""))
    if cn and ln and cn != ln:
        extra_classes[ln] = cn

    for section in MOD_SECTIONS:
        tr_rows = tr_mv.get(section) or []
        us_rows = us_mv.get(section) or []
        if not isinstance(tr_rows, list) or not isinstance(us_rows, list):
            continue
        if len(tr_rows) != len(us_rows) or not tr_rows:
            continue
        for tr_r, us_r in zip(tr_rows, us_rows):
            # Strict safety match so rows can never silently drift
            if (
                tr_r.get("Level") != us_r.get("Level")
                or tr_r.get("ModGenerationTypeID") != us_r.get("ModGenerationTypeID")
                or tr_r.get("ModFamilyList") != us_r.get("ModFamilyList")
            ):
                continue
            tr_name = (tr_r.get("Name") or "").strip()
            us_name = (us_r.get("Name") or "").strip()
            if tr_name and us_name and tr_name != us_name:
                affixes[tr_name] = us_name

            tr_lines = clean_html_text(tr_r.get("str") or "").splitlines()
            us_lines = clean_html_text(us_r.get("str") or "").splitlines()
            if len(tr_lines) != len(us_lines):
                continue
            for tl, ul in zip(tr_lines, us_lines):
                if not tl or not ul or tl == ul:
                    continue
                t_tpl, t_cnt = templatize_stat(tl)
                u_tpl, u_cnt = templatize_stat(ul)
                if t_cnt != u_cnt:
                    continue
                key = tr_lower(t_tpl)
                # Prefer cleaner canonical phrasing when multiple identical keys exist
                if key not in mods:
                    mods[key] = u_tpl
    return mods, affixes, extra_classes


def main() -> int:
    print("Fetching Turkish/English item classes from poe2db.tw...")
    classes, _ = fetch_items_index()
    print(f"  -> {len(classes)} item class mappings")

    print(f"Fetching {len(BASE_CATEGORIES)} item category pages...")
    bases: dict[str, str] = {}
    uniques: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_category_bases, slug): slug for slug in BASE_CATEGORIES}
        for fut in as_completed(futs):
            b, u = fut.result()
            bases.update(b)
            uniques.update(u)
    print(f"  -> {len(bases)} bases/currencies/runes, {len(uniques)} uniques")

    print(f"Fetching {len(MOD_VIEW_PAGES)} modifier view pages...")
    mods: dict[str, str] = {}
    affixes: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_mod_page_pairs, page): page for page in MOD_VIEW_PAGES}
        for fut in as_completed(futs):
            m, a, ec = fut.result()
            for k, v in m.items():
                mods.setdefault(k, v)
            for k, v in a.items():
                affixes.setdefault(k, v)
            for k, v in ec.items():
                classes.setdefault(k, v)
    print(f"  -> {len(mods)} mod templates, {len(affixes)} affix names")

    # Sanity checks against real user-reported Turkish PoE 2 tooltip lines
    for test_k in ("%# zırh artışı", "soğuk direncine %+#"):
        print(f"  CHECK mod {test_k!r} -> {mods.get(test_k)!r}")
    for test_b in ("Kolezyum Zırhı", "Ründövümlü Kolezyum Zırhı"):
        print(f"  CHECK base {test_b!r} -> {bases.get(test_b)!r}")
    print(f"  CHECK class 'Gövde Zırhı' -> {classes.get('Gövde Zırhı')!r}")

    payload = {
        "source": "poe2db.tw/tr + poe2db.tw/us",
        "classes": dict(sorted(classes.items())),
        "bases": dict(sorted(bases.items())),
        "uniques": dict(sorted(uniques.items())),
        "mods": dict(sorted(mods.items())),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = OUT_PATH.stat().st_size / 1024
    print(f"Wrote {OUT_PATH} ({size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

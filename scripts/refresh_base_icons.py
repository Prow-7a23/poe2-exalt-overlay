"""Fetch and build poe2_exalt_overlay/data/base_icons.json from poe2db.tw.

Maps normalized PoE 2 base item names and unique item names to official
https://cdn.poe2db.tw/image/Art/2DItems/...webp artwork URLs so clipboard-pasted
items display real PoE 2 art immediately on first launch (no Trade2 search required).
"""

from __future__ import annotations

import html
import json
import re
import time
from pathlib import Path

import httpx

BASE_URL = "https://poe2db.tw/us"
OUT_PATH = Path(__file__).resolve().parent.parent / "poe2_exalt_overlay" / "data" / "base_icons.json"

CATEGORY_SLUGS: tuple[str, ...] = (
    # Weapons
    "One_Hand_Swords",
    "Two_Hand_Swords",
    "One_Hand_Axes",
    "Two_Hand_Axes",
    "One_Hand_Maces",
    "Two_Hand_Maces",
    "Bows",
    "Crossbows",
    "Quarterstaves",
    "Staves",
    "Wands",
    "Sceptres",
    "Spears",
    "Flails",
    "Daggers",
    "Claws",
    "Talismans",
    # Offhands
    "Shields",
    "Tower_Shields",
    "Crest_Shields",
    "Targes",
    "Bucklers",
    "Quivers",
    "Foci",
    # Armour
    "Helmets",
    "Body_Armours",
    "Gloves",
    "Boots",
    # Accessories & Flasks/Charms/Jewels
    "Amulets",
    "Rings",
    "Belts",
    "Life_Flasks",
    "Mana_Flasks",
    "Charms",
    "Jewels",
)

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"['’`]+")
# Matches an <img> pointing to Art/2DItems followed shortly by its item anchor
_UNIQUE_PAIR_RE = re.compile(
    r'<img[^>]+src="(https://cdn\.poe2db\.tw/image/Art/2DItems/[^"]+)"[^>]*>'
    r'.{0,260}?<a[^>]+class="[^"]*UniqueItem[^"]*"[^>]*>'
    r'\s*<span[^>]*class="uniqueName"[^>]*>([^<]+)</span>',
    re.S | re.I,
)
_BASE_PAIR_RE = re.compile(
    r'<img[^>]+src="(https://cdn\.poe2db\.tw/image/Art/2DItems/[^"]+)"[^>]*>'
    r'.{0,260}?<a[^>]+class="[^"]*whiteitem[^"]*"[^>]*>([^<]+)</a>',
    re.S | re.I,
)


def norm_key(text: str) -> str:
    s = html.unescape(str(text or "")).strip().lower()
    s = _PUNCT_RE.sub("", s)
    s = _WS_RE.sub(" ", s)
    return s


def parse_page(page_html: str) -> tuple[dict[str, str], dict[str, str]]:
    uniques: dict[str, str] = {}
    bases: dict[str, str] = {}

    for m in _UNIQUE_PAIR_RE.finditer(page_html):
        url, name = m.group(1).strip(), m.group(2).strip()
        if "/SkillIcons/" in url:
            continue
        k = norm_key(name)
        if k and k not in uniques:
            uniques[k] = url

    for m in _BASE_PAIR_RE.finditer(page_html):
        url, name = m.group(1).strip(), m.group(2).strip()
        if "/SkillIcons/" in url or "/Unique/" in url or "/Uniques/" in url:
            continue
        k = norm_key(name)
        if k and k not in bases:
            bases[k] = url

    return bases, uniques


def main() -> None:
    all_bases: dict[str, str] = {}
    all_uniques: dict[str, str] = {}

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; PoE2-Exalt-Overlay-IconBuilder/1.0)",
        "Accept-Language": "en-US,en;q=0.9",
    }
    with httpx.Client(timeout=20.0, follow_redirects=True, headers=headers) as client:
        for slug in CATEGORY_SLUGS:
            url = f"{BASE_URL}/{slug}"
            try:
                resp = client.get(url)
                if resp.status_code != 200:
                    print(f"[SKIP] {slug}: HTTP {resp.status_code}")
                    continue
                b, u = parse_page(resp.text)
                for k, v in b.items():
                    all_bases.setdefault(k, v)
                for k, v in u.items():
                    all_uniques.setdefault(k, v)
                print(f"[OK]   {slug:18s} -> +{len(b):3d} bases, +{len(u):3d} uniques")
            except Exception as exc:
                print(f"[ERR]  {slug}: {exc}")
            time.sleep(0.15)

    payload = {
        "version": 1,
        "source": "poe2db.tw",
        "bases": dict(sorted(all_bases.items())),
        "uniques": dict(sorted(all_uniques.items())),
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = OUT_PATH.stat().st_size / 1024.0
    print(f"\nWrote {OUT_PATH}: {len(all_bases)} bases, {len(all_uniques)} uniques ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()

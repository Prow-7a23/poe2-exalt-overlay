"""Tests for PoE 2 1.0 BaseIconResolver prefix stripping, bundled class fallbacks, and Paperdoll wiring."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.icon_resolver import (
    _BUNDLED_CATALOG_PATH,
    _CLASS_FALLBACK_BASES,
    BaseIconResolver,
)
from poe2_exalt_overlay.models import ParsedItem
from poe2_exalt_overlay.ui.paperdoll_widget import EquipmentPaperdollWidget


def _get_app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_every_class_fallback_candidate_exists_in_bundled_catalog() -> None:
    data = json.loads(_BUNDLED_CATALOG_PATH.read_text(encoding="utf-8"))
    bases = data["bases"]
    assert len(bases) >= 1810
    assert len(data["uniques"]) >= 512

    missing = [
        (cls_key, cand)
        for cls_key, cands in _CLASS_FALLBACK_BASES.items()
        for cand in cands
        if cand not in bases
    ]
    assert missing == []


def test_poe2_10_prefixed_bases_resolve_to_exact_base_art(tmp_path: Path) -> None:
    resolver = BaseIconResolver(cache_path=tmp_path / "dyn.json", load_bundled=True)

    # Exact & prefixed PoE 2 1.0 base types
    runemastered_mask = ParsedItem(
        raw_text="", item_class="Helmets", rarity="Rare", base_type="Runemastered Shaded Mask"
    )
    shaded_mask = ParsedItem(
        raw_text="", item_class="Helmets", rarity="Rare", base_type="Shaded Mask"
    )
    enriched_amulet = ParsedItem(
        raw_text="", item_class="Amulets", rarity="Rare", base_type="Enriched Crimson Amulet"
    )
    exceptional_sword = ParsedItem(
        raw_text="", item_class="Two Hand Swords", rarity="Rare", base_type="Exceptional Balanced Longsword"
    )
    balanced_longsword = ParsedItem(
        raw_text="", item_class="Two Hand Swords", rarity="Rare", base_type="Balanced Longsword"
    )

    assert resolver.resolve(runemastered_mask).startswith("https://cdn.poe2db.tw/")
    assert resolver.resolve(runemastered_mask) == resolver.resolve(shaded_mask)
    assert resolver.resolve(enriched_amulet).startswith("https://cdn.poe2db.tw/")
    assert resolver.resolve(exceptional_sword) == resolver.resolve(balanced_longsword)
    assert resolver.resolve(exceptional_sword).startswith("https://cdn.poe2db.tw/")

    # Multi-prefix & apostrophe-stripped prefix stripping
    multi_prefixed = [
        ("Superior Exceptional Balanced Longsword", "Two Hand Swords", "Balanced Longsword"),
        ("Runefather's Shaded Mask", "Helmets", "Shaded Mask"),
        ("Advanced Hardwood Spear", "Spears", "Hardwood Spear"),
        ("Expert Hooded Mask", "Helmets", "Hooded Mask"),
        ("Refined Topaz Ring", "Rings", "Topaz Ring"),
        ("Corrupted Gold Amulet", "Amulets", "Gold Amulet"),
        ("Vaal Balanced Longsword", "Two Hand Swords", "Balanced Longsword"),
    ]
    for prefixed_base, item_cls, underlying_base in multi_prefixed:
        item = ParsedItem(raw_text="", item_class=item_cls, rarity="Rare", base_type=prefixed_base)
        base_item = ParsedItem(raw_text="", item_class=item_cls, rarity="Rare", base_type=underlying_base)
        resolved = resolver.resolve(item)
        assert resolved.startswith("https://"), f"Failed for {prefixed_base}"
        assert resolved == resolver.resolve(base_item)


def test_prefix_stripping_works_with_dynamic_cache_without_bundled(tmp_path: Path) -> None:
    resolver = BaseIconResolver(cache_path=tmp_path / "isolated.json", load_bundled=False)
    resolver.record(
        icon_url="https://web.poecdn.com/gen/image/shaded_mask/Item.png",
        base_type="Shaded Mask",
        item_class="Helmets",
        rarity="Rare",
    )

    prefixed = ParsedItem(
        raw_text="", item_class="Helmets", rarity="Rare", base_type="Superior Runemastered Shaded Mask"
    )
    assert resolver.resolve(prefixed) == "https://web.poecdn.com/gen/image/shaded_mask/Item.png"


@pytest.mark.parametrize(
    "item_class",
    [
        "Two Hand Swords",
        "One Hand Swords",
        "Helmets",
        "Body Armours",
        "Gloves",
        "Boots",
        "Rings",
        "Amulets",
        "Belts",
        "Spears",
        "Bows",
        "Crossbows",
        "Quarterstaves",
        "Staves",
        "Wands",
        "Sceptres",
        "Daggers",
        "Claws",
        "Flails",
        "One Hand Maces",
        "Two Hand Maces",
        "One Hand Axes",
        "Two Hand Axes",
        "Shields",
        "Tower Shields",
        "Crest Shields",
        "Targes",
        "Bucklers",
        "Foci",
        "Quivers",
        "Life Flasks",
        "Mana Flasks",
        "Charms",
        "Jewels",
        "Talismans",
    ],
)
def test_bundled_class_fallback_only_when_enabled(tmp_path: Path, item_class: str) -> None:
    resolver = BaseIconResolver(cache_path=tmp_path / "dyn.json", load_bundled=True)
    unknown = ParsedItem(
        raw_text="",
        item_class=item_class,
        rarity="Rare",
        base_type=f"Unseen PoE2 1.0 {item_class} Base",
    )

    # Default (allow_class_fallback=False) keeps returning empty string for unknown bases
    assert resolver.resolve(unknown) == ""

    # Opt-in class fallback returns genuine bundled PoE 2 artwork
    fallback_url = resolver.resolve(unknown, allow_class_fallback=True)
    assert fallback_url.startswith("https://")


def test_dynamic_class_cache_overrides_bundled_class_fallback(tmp_path: Path) -> None:
    resolver = BaseIconResolver(cache_path=tmp_path / "dyn.json", load_bundled=True)
    assert resolver.stats()["bundled_classes"] >= 30

    unknown_ring = ParsedItem(
        raw_text="", item_class="Rings", rarity="Rare", base_type="Brand New Unknown Ring"
    )
    bundled_url = resolver.resolve(unknown_ring, allow_class_fallback=True)
    assert bundled_url.startswith("https://cdn.poe2db.tw/")

    resolver.record(
        icon_url="https://web.poecdn.com/gen/image/dynamic_ring/Item.png",
        base_type="Some Observed Ring",
        item_class="Rings",
        rarity="Rare",
    )
    assert (
        resolver.resolve(unknown_ring, allow_class_fallback=True)
        == "https://web.poecdn.com/gen/image/dynamic_ring/Item.png"
    )


def test_paperdoll_resolves_prefixed_and_unseen_poe2_10_items() -> None:
    _get_app()
    w = EquipmentPaperdollWidget()
    w.set_equipped_items(
        {
            "Silah (Ana El)": ParsedItem(
                raw_text="",
                item_class="Two Hand Swords",
                rarity="Rare",
                base_type="Unseen Mythic Greatsword",
            ),
            "Kask": ParsedItem(
                raw_text="",
                item_class="Helmets",
                rarity="Rare",
                base_type="Runemastered Shaded Mask",
            ),
            "Kolye": ParsedItem(
                raw_text="",
                item_class="Amulets",
                rarity="Rare",
                base_type="Enriched Crimson Amulet",
            ),
            "Yüzük 1": ParsedItem(
                raw_text="",
                item_class="Rings",
                rarity="Rare",
                base_type="Unseen Astral Loop Ring",
            ),
            "Zırh": ParsedItem(
                raw_text="",
                item_class="Body Armours",
                rarity="Rare",
                base_type="Unseen Celestial Cuirass",
            ),
            "Eldiven": ParsedItem(
                raw_text="",
                item_class="Gloves",
                rarity="Rare",
                base_type="Unseen Runic Grips",
            ),
            "Çizme": ParsedItem(
                raw_text="",
                item_class="Boots",
                rarity="Rare",
                base_type="Unseen Void Treads",
            ),
            "Silah II (Ana El)": ParsedItem(
                raw_text="",
                item_class="Bows",
                rarity="Unique",
                name="Widowhail",
                base_type="Crude Bow",
            ),
        }
    )

    for slot_key in (
        "Silah (Ana El)",
        "Kask",
        "Kolye",
        "Yüzük 1",
        "Zırh",
        "Eldiven",
        "Çizme",
        "Silah II (Ana El)",
    ):
        url = w._resolved_icons.get(slot_key, "")
        assert url.startswith("https://"), f"Expected real icon URL for {slot_key}, got {url!r}"

    # Unique priority #1/#2 still preserved over class fallback
    assert "Widowhail" in w._resolved_icons["Silah II (Ana El)"]

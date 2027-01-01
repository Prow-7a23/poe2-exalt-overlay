"""Unit tests for the PoE 2 EquipmentPaperdollWidget overhaul and BaseIconResolver."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication

from poe2_exalt_overlay.icon_resolver import BaseIconResolver, normalize_icon_key, normalize_icon_url
from poe2_exalt_overlay.models import ArmourStats, ItemMod, ModOrigin, ParsedItem, WeaponStats
from poe2_exalt_overlay.ui.paperdoll_widget import (
    EquipmentPaperdollWidget,
    PAPERDOLL_SLOTS,
    RARITY_COLORS,
    RARITY_STYLES,
    SlotSpec,
)


def _get_app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _slot(kind: str) -> SlotSpec:
    for s in PAPERDOLL_SLOTS:
        if s.kind == kind:
            return s
    raise AssertionError(f"Slot not found: {kind}")


def test_icon_resolver_roundtrip_and_isolation(tmp_path: Path) -> None:
    idx = tmp_path / "base_icons_index.json"
    resolver = BaseIconResolver(cache_path=idx)

    assert normalize_icon_url("//web.poecdn.com/gen/image/abc/Item.png") == "https://web.poecdn.com/gen/image/abc/Item.png"
    assert normalize_icon_url("/gen/image/def/Item.png") == "https://web.poecdn.com/gen/image/def/Item.png"
    assert normalize_icon_url("javascript:alert(1)") == ""
    assert normalize_icon_key("  King's   Broadhead  Quiver ") == "kings broadhead quiver"

    # Non-unique base recorded into bases bucket
    assert resolver.record(
        icon_url="/gen/image/base_quiver/Item.png",
        name="Storm Feather",
        base_type="Broadhead Quiver",
        item_class="Quivers",
        rarity="Rare",
    )
    # Unique skin must NOT overwrite the non-unique base art
    assert resolver.record(
        icon_url="https://web.poecdn.com/gen/image/uniq_quiver/Item.png",
        name="Asphyxia's Wrath",
        base_type="Broadhead Quiver",
        item_class="Quivers",
        rarity="Unique",
    )
    assert resolver.flush() is True
    assert idx.is_file()

    # Reload from disk
    reloaded = BaseIconResolver(cache_path=idx)
    rare_q = ParsedItem(raw_text="", item_class="Quivers", rarity="Rare", base_type="Broadhead Quiver")
    uniq_q = ParsedItem(raw_text="", item_class="Quivers", rarity="Unique", name="Asphyxia's Wrath", base_type="Broadhead Quiver")
    unknown = ParsedItem(raw_text="", item_class="Quivers", rarity="Rare", base_type="Nonexistent Quiver")

    assert reloaded.resolve(rare_q) == "https://web.poecdn.com/gen/image/base_quiver/Item.png"
    assert reloaded.resolve(uniq_q) == "https://web.poecdn.com/gen/image/uniq_quiver/Item.png"
    assert reloaded.resolve(unknown) == ""
    assert reloaded.resolve(unknown, allow_class_fallback=True) == "https://web.poecdn.com/gen/image/base_quiver/Item.png"

    # Non-item economy categories are ignored
    assert not reloaded.record_economy_quote(
        name="Exalted Orb",
        base_type="Exalted Orb",
        category="Currency",
        icon_url="https://web.poecdn.com/gen/image/ex/Item.png",
    )


@pytest.mark.parametrize(
    ("slot_kind", "item_class", "base_type", "expected"),
    [
        ("mainhand", "Two Hand Swords", "Iron Greatsword", "sword_2h"),
        ("mainhand", "One Hand Swords", "Longsword", "sword_1h"),
        ("mainhand", "Bows", "Dualstring Bow", "bow"),
        ("mainhand", "Crossbows", "Sturdy Crossbow", "crossbow"),
        ("mainhand", "Quarterstaves", "Gothic Quarterstaff", "staff"),
        ("mainhand", "Staves", "Gelid Staff", "staff"),
        ("mainhand", "Wands", "Withered Wand", "wand"),
        ("mainhand", "Sceptres", "Omen Sceptre", "sceptre"),
        ("mainhand", "Spears", "War Spear", "spear"),
        ("mainhand", "Flails", "Spiked Flail", "flail"),
        ("mainhand", "Two Hand Axes", "Rending Greataxe", "axe_2h"),
        ("mainhand", "One Hand Axes", "Battle Axe", "axe_1h"),
        ("mainhand", "Two Hand Maces", "Temple Maul", "mace_2h"),
        ("mainhand", "One Hand Maces", "Morningstar", "mace_1h"),
        ("mainhand", "Daggers", "Crescent Dagger", "dagger"),
        ("mainhand", "Claws", "Terror Claw", "claw"),
        ("mainhand", "Talismans", "Bone Talisman", "talisman"),
        ("mainhand", "Traps", "Rune Trap", "trap"),
        ("offhand", "Tower Shields", "Blacksteel Tower Shield", "shield_tower"),
        ("offhand", "Bucklers", "Wooden Buckler", "shield_buckler"),
        ("offhand", "Shields", "Braced Crest Shield", "shield_kite"),
        ("offhand", "Quivers", "Broadhead Quiver", "quiver"),
        ("offhand", "Foci", "Voodoo Focus", "focus"),
        ("offhand", "One Hand Swords", "Short Sword", "sword_1h"),
        ("Kask", "Helmets", "Sentinel Greathelm", "helmet"),
        ("Kask", "Helmets", "Solaris Circlet", "helmet_circlet"),
        ("Kask", "Helmets", "Silk Hood", "helmet_hood"),
        ("Zırh", "Body Armours", "Colosseum Plate", "body"),
        ("Zırh", "Body Armours", "Vile Robe", "body_robe"),
    ],
)
def test_effective_silhouette_mapping(slot_kind: str, item_class: str, base_type: str, expected: str) -> None:
    _get_app()
    w = EquipmentPaperdollWidget()
    spec = _slot(slot_kind)
    item = ParsedItem(raw_text="", item_class=item_class, base_type=base_type, rarity="Rare")
    assert w._effective_silhouette(spec, item) == expected


def test_rarity_styles_and_backwards_compat() -> None:
    for r in ("Unique", "Rare", "Magic", "Normal"):
        assert len(RARITY_STYLES[r]) == 5
        assert RARITY_COLORS[r] == RARITY_STYLES[r][:3]


def test_paperdoll_renders_cleanly_all_states_and_weapons() -> None:
    app = _get_app()
    w = EquipmentPaperdollWidget()
    w.resize(420, 480)

    gear = {
        "Silah (Ana El)": ParsedItem(
            raw_text="",
            item_class="Two Hand Swords",
            rarity="Rare",
            name="Doom Edge",
            base_type="Vaal Greatsword",
            item_level=65,
            quality=20,
            rune_sockets=2,
            weapon=WeaponStats(total_dps=240.0, phys_dps=240.0),
            mods=[
                ItemMod(raw_text="Adds 12 to 24 Physical Damage", clean_text="Adds 12 to 24 Physical Damage", origin=ModOrigin.RUNE),
                ItemMod(raw_text="+20% to Critical Damage Bonus", clean_text="+20% to Critical Damage Bonus", origin=ModOrigin.RUNE),
            ],
        ),
        "Silah II (Ana El)": ParsedItem(
            raw_text="",
            item_class="Bows",
            rarity="Unique",
            name="Widowhail",
            base_type="Crude Bow",
            item_level=54,
            weapon=WeaponStats(total_dps=142.0),
            corrupted=True,
        ),
        "İkinci El II": ParsedItem(
            raw_text="",
            item_class="Quivers",
            rarity="Rare",
            name="Storm Bite",
            base_type="Broadhead Quiver",
            item_level=60,
        ),
        "Kask": ParsedItem(
            raw_text="",
            item_class="Helmets",
            rarity="Rare",
            name="Damnation Shelter",
            base_type="Sentinel Greathelm",
            item_level=58,
            armour=ArmourStats(armour=282),
            corrupted=True,
        ),
        "Zırh": ParsedItem(
            raw_text="",
            item_class="Body Armours",
            rarity="Rare",
            name="Iron Bastion",
            base_type="Colosseum Plate",
            item_level=62,
            quality=20,
            rune_sockets=2,
            armour=ArmourStats(armour=1335),
            mods=[ItemMod(raw_text="Soul Core of Azcapa", clean_text="Soul Core of Azcapa", origin=ModOrigin.RUNE)],
        ),
        "Kolye": ParsedItem(
            raw_text="",
            item_class="Amulets",
            rarity="Rare",
            base_type="Gold Amulet",
            item_level=50,
            pseudo_totals={"life": 31.0},
            sanctified=True,
        ),
        "Yüzük 1": ParsedItem(
            raw_text="",
            item_class="Rings",
            rarity="Magic",
            base_type="Ruby Ring",
            item_level=44,
            pseudo_totals={"life": 25.0},
        ),
        "Yüzük 2": ParsedItem(
            raw_text="",
            item_class="Rings",
            rarity="Rare",
            base_type="Emerald Ring",
            item_level=47,
            mirrored=True,
        ),
        "Eldiven": ParsedItem(
            raw_text="",
            item_class="Gloves",
            rarity="Rare",
            base_type="Titan Mitts",
            item_level=52,
            armour=ArmourStats(armour=129),
        ),
        "Kemer": ParsedItem(
            raw_text="",
            item_class="Belts",
            rarity="Unique",
            name="Headhunter",
            base_type="Heavy Belt",
            item_level=64,
            pseudo_totals={"life": 163.0},
        ),
        "Çizme": ParsedItem(
            raw_text="",
            item_class="Boots",
            rarity="Rare",
            base_type="Steel Greaves",
            item_level=55,
            armour=ArmourStats(armour=319),
        ),
        "Can Şişesi": ParsedItem(
            raw_text="",
            item_class="Life Flasks",
            rarity="Magic",
            base_type="Ultimate Life Flask",
            item_level=60,
        ),
        "Mana Şişesi": ParsedItem(
            raw_text="",
            item_class="Mana Flasks",
            rarity="Magic",
            base_type="Ultimate Mana Flask",
            item_level=60,
        ),
        "Tılsım 1": ParsedItem(
            raw_text="",
            item_class="Charms",
            rarity="Magic",
            base_type="Thawing Charm",
            item_level=45,
        ),
        "Tılsım 2": ParsedItem(
            raw_text="",
            item_class="Charms",
            rarity="Unique",
            base_type="Stone Charm",
            item_level=55,
        ),
        "Tılsım 3": ParsedItem(
            raw_text="",
            item_class="Charms",
            rarity="Rare",
            base_type="Ruby Charm",
            item_level=58,
        ),
    }

    w.set_equipped_items(gear)
    pm1 = w.grab()
    assert not pm1.isNull()
    assert pm1.width() == 420

    # Weapon Set II should render bow + quiver cleanly
    w.set_weapon_set(2)
    app.processEvents()
    pm2 = w.grab()
    assert not pm2.isNull()

    # Check direct silhouette rendering across all kinds
    from PySide6.QtGui import QImage

    img = QImage(500, 400, QImage.Format.Format_ARGB32)
    img.fill(QColor("#0E0C0A"))
    painter = QPainter(img)
    kinds = [
        "sword_2h", "sword_1h", "axe_2h", "axe_1h", "mace_2h", "mace_1h",
        "dagger", "claw", "spear", "flail", "bow", "crossbow", "staff",
        "wand", "sceptre", "talisman", "trap", "shield_kite", "shield_tower",
        "shield_buckler", "quiver", "focus", "helmet", "helmet_circlet",
        "helmet_hood", "body", "body_robe", "gloves", "boots", "belt",
        "amulet", "ring", "charm", "life_flask", "mana_flask",
    ]
    sample_item = ParsedItem(raw_text="", item_class="Two Hand Swords", rarity="Rare")
    cols = 7
    cw, ch = 500 / cols, 400 / 5
    for idx, kind in enumerate(kinds):
        r = idx // cols
        c = idx % cols
        cell = QRectF(c * cw + 6, r * ch + 6, cw - 12, ch - 12)
        w._paint_silhouette(painter, cell, kind, "Tılsım 1", sample_item, False)
    painter.end()
    assert not img.isNull()


def test_bundled_catalog_and_dynamic_override(tmp_path: Path) -> None:
    # Default singleton loads bundled data/base_icons.json
    prod = BaseIconResolver(cache_path=tmp_path / "dyn.json", load_bundled=True)
    st = prod.stats()
    assert st["bundled_bases"] >= 1500
    assert st["bundled_uniques"] >= 450

    helm = ParsedItem(raw_text="", item_class="Helmets", rarity="Rare", base_type="Commander Greathelm")
    plate = ParsedItem(raw_text="", item_class="Body Armours", rarity="Rare", base_type="Colosseum Plate")
    sword = ParsedItem(raw_text="", item_class="Two Hand Swords", rarity="Rare", base_type="Flourished Longsword")
    gloves = ParsedItem(raw_text="", item_class="Gloves", rarity="Rare", base_type="Titan Mitts")
    uniq = ParsedItem(raw_text="", item_class="Bows", rarity="Unique", name="Widowhail", base_type="Crude Bow")

    assert prod.resolve(helm).startswith("https://cdn.poe2db.tw/")
    assert prod.resolve(plate).startswith("https://cdn.poe2db.tw/")
    assert prod.resolve(sword).startswith("https://cdn.poe2db.tw/")
    assert prod.resolve(gloves).startswith("https://cdn.poe2db.tw/")
    assert "Widowhail" in prod.resolve(uniq)

    # Dynamic API cache overrides bundled catalog
    prod.record(
        icon_url="https://web.poecdn.com/gen/image/override/Item.png",
        base_type="Commander Greathelm",
        item_class="Helmets",
        rarity="Rare",
    )
    assert prod.resolve(helm) == "https://web.poecdn.com/gen/image/override/Item.png"


def test_is_two_handed_weapon_and_offhand_ghost_render() -> None:
    app = _get_app()
    fn = EquipmentPaperdollWidget._is_two_handed_weapon

    assert fn(ParsedItem(raw_text="", item_class="Two Hand Swords", base_type="Flourished Longsword")) is True
    assert fn(ParsedItem(raw_text="", item_class="Two Hand Axes", base_type="Greataxe")) is True
    assert fn(ParsedItem(raw_text="", item_class="Two Hand Maces", base_type="Maul")) is True
    assert fn(ParsedItem(raw_text="", item_class="Bows", base_type="Dualstring Bow")) is True
    assert fn(ParsedItem(raw_text="", item_class="Crossbows", base_type="Sturdy Crossbow")) is True
    assert fn(ParsedItem(raw_text="", item_class="Quarterstaves", base_type="Gothic Quarterstaff")) is True
    assert fn(ParsedItem(raw_text="", item_class="Staves", base_type="Gelid Staff")) is True

    assert fn(ParsedItem(raw_text="", item_class="One Hand Swords", base_type="Longsword")) is False
    assert fn(ParsedItem(raw_text="", item_class="Spears", base_type="War Spear")) is False
    assert fn(ParsedItem(raw_text="", item_class="Wands", base_type="Withered Wand")) is False
    assert fn(ParsedItem(raw_text="", item_class="Daggers", base_type="Crescent Dagger")) is False
    assert fn(ParsedItem(raw_text="", item_class="Shields", base_type="Tower Shield")) is False
    assert fn(None) is False

    # Offhand renders cleanly with 2H ghost copy when empty
    w = EquipmentPaperdollWidget()
    w.resize(360, 400)
    w.set_equipped_items({
        "Silah (Ana El)": ParsedItem(
            raw_text="",
            item_class="Two Hand Swords",
            rarity="Rare",
            base_type="Flourished Longsword",
            weapon=WeaponStats(total_dps=240.0),
        )
    })
    pm_2h = w.grab()
    assert not pm_2h.isNull()
    app.processEvents()


def test_unique_url_guard_and_auto_heal(tmp_path: Path) -> None:
    import json

    idx = tmp_path / "polluted.json"
    # Pre-seed a polluted bases entry matching the v1.20.0 poe.ninja UniqueArmour bug
    polluted_poecdn = "https://web.poecdn.com/gen/image/WzI1LDE0LHsiZiI6IjJESXRlbXMvQXJtb3Vycy9HbG92ZXMvVW5pcXVlcy9FbXBpcmVzR3Jhc3AiLCJ3IjoyLCJoIjoyLCJzY2FsZSI6MSwicmVhbG0iOiJwb2UyIn1d/2a69a7e055/EmpiresGrasp.png"
    idx.write_text(
        json.dumps({"version": 1, "uniques": {}, "bases": {"titan mitts": polluted_poecdn}, "classes": {}}),
        encoding="utf-8",
    )

    r = BaseIconResolver(cache_path=idx, load_bundled=True)
    # Self-heal strips polluted Unique art and falls back to bundled real base art!
    mits = ParsedItem(raw_text="", item_class="Gloves", rarity="Rare", base_type="Titan Mitts")
    resolved = r.resolve(mits)
    assert "GlovesStr07.webp" in resolved
    assert "EmpiresGrasp" not in resolved

    # Recording a UniqueArmour economy quote never pollutes bases
    assert not r.record_economy_quote(
        name="Some Unique",
        base_type="Gold Amulet",
        category="UniqueAccessory",
        icon_url="https://cdn.poe2db.tw/image/Art/2DItems/Amulets/Uniques/SomeUnique.webp",
    ) or "GoldAmulet.webp" in r.resolve(ParsedItem(raw_text="", item_class="Amulets", rarity="Rare", base_type="Gold Amulet"))


def test_paperdoll_weapon_set_three_tabs_and_selection() -> None:
    app = _get_app()
    w = EquipmentPaperdollWidget()
    w.resize(360, 400)

    tabs = w._weapon_tab_rects()
    assert len(tabs) == 6
    assert [t[1] for t in tabs if t[0] == "left"] == [1, 2, 3]
    assert [t[1] for t in tabs if t[0] == "right"] == [1, 2, 3]

    w.set_equipped_items({
        "Silah (Ana El)": ParsedItem(raw_text="", item_class="Two Hand Swords", rarity="Rare", base_type="Flourished Longsword", weapon=WeaponStats(total_dps=210.0)),
        "Silah II (Ana El)": ParsedItem(raw_text="", item_class="Bows", rarity="Unique", name="Widowhail", base_type="Crude Bow", weapon=WeaponStats(total_dps=140.0)),
        "Silah III (Ana El)": ParsedItem(raw_text="", item_class="Wands", rarity="Rare", name="Grim Spire", base_type="Bone Wand", weapon=WeaponStats(total_dps=95.0)),
        "İkinci El III": ParsedItem(raw_text="", item_class="Foci", rarity="Magic", base_type="Crystal Focus"),
    })

    emitted_sets: list[int] = []
    w.weapon_set_changed.connect(emitted_sets.append)

    w.set_weapon_set(3)
    assert w.weapon_set() == 3
    assert w.selected_slot() == "Silah III (Ana El)"
    assert emitted_sets == [3]
    assert w.slot_rect("Silah III (Ana El)").isValid()
    assert w.slot_rect("İkinci El III").isValid()

    w.set_selected_slot("İkinci El II")
    assert w.weapon_set() == 2
    w.set_weapon_set(3)
    assert w.selected_slot() == "İkinci El III"

    w.set_selected_slot("Silah (Ana El)")
    assert w.weapon_set() == 1

    # Render Set III cleanly
    w.set_weapon_set(3)
    app.processEvents()
    pm3 = w.grab()
    assert not pm3.isNull()


def test_ritualist_third_ring_and_six_charm_slots() -> None:
    from poe2_exalt_overlay.poe_oauth import _EQUIP_SLOT_MAP, _POB_SLOT_MAP, _map_pob_slot_name
    from poe2_exalt_overlay.upgrade_finder import infer_gear_slot, is_slot_compatible

    app = _get_app()
    w = EquipmentPaperdollWidget()
    w.resize(400, 440)

    # Paperdoll exposes Ring 3 directly above Ring 1 + 6 Charm slots (3x2 grid)
    r3 = w.slot_rect("Yüzük 3")
    r1 = w.slot_rect("Yüzük 1")
    amu = w.slot_rect("Kolye")
    assert r3.isValid() and r1.isValid() and amu.isValid()
    assert r3.y() == amu.y() and r3.y() < r1.y()
    assert r3.x() == r1.x()

    charm_rects = [w.slot_rect(f"Tılsım {i}") for i in range(1, 7)]
    assert all(rc.isValid() for rc in charm_rects)
    # 3x2 grid: top row (1..3) above bottom row (4..6) with no overlap
    assert charm_rects[0].y() == charm_rects[1].y() == charm_rects[2].y()
    assert charm_rects[3].y() == charm_rects[4].y() == charm_rects[5].y()
    assert charm_rects[0].bottom() < charm_rects[3].top()

    # Slot compatibility and inference for 3rd Ring & 4th..6th Charms
    ring_item = ParsedItem(raw_text="", item_class="Rings", rarity="Unique", name="Dream Fragments", base_type="Sapphire Ring")
    assert is_slot_compatible(ring_item, "Yüzük 3")
    existing_rings = {
        "Yüzük 1": ParsedItem(raw_text="", item_class="Rings", name="Ring A", base_type="Ruby Ring"),
        "Yüzük 2": ParsedItem(raw_text="", item_class="Rings", name="Ring B", base_type="Topaz Ring"),
    }
    assert infer_gear_slot(ring_item, existing_rings) == "Yüzük 3"

    charm_item = ParsedItem(raw_text="", item_class="Charms", rarity="Unique", name="Golden Charm", base_type="Golden Charm")
    existing_charms = {
        f"Tılsım {i}": ParsedItem(raw_text="", item_class="Charms", name=f"Charm {i}", base_type="Thawing Charm")
        for i in range(1, 6)
    }
    assert is_slot_compatible(charm_item, "Tılsım 6")
    assert infer_gear_slot(charm_item, existing_charms) == "Tılsım 6"

    # GGG OAuth & PoB2 slot mappings
    assert _EQUIP_SLOT_MAP["Ring3"] == "Yüzük 3"
    assert _POB_SLOT_MAP["ring 3"] == "Yüzük 3"
    assert _map_pob_slot_name("Charm 4") == "Tılsım 4"
    assert _map_pob_slot_name("Charm 5") == "Tılsım 5"
    assert _map_pob_slot_name("Charm 6") == "Tılsım 6"

    w.set_equipped_items({**existing_rings, "Yüzük 3": ring_item, **existing_charms, "Tılsım 6": charm_item})
    app.processEvents()
    assert not w.grab().isNull()


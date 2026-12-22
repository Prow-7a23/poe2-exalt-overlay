"""Akıllı PoE 2 arama önerileri, yazım hatası düzeltme ve nadirliğe göre hazır stat şablonları."""

from __future__ import annotations

import difflib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from .i18n import t

_DATA_PATH = Path(__file__).resolve().parent / "data" / "item_names.json"

# item_names.json base class -> stat_matcher.CATEGORIES canonical class key
_BASE_CLASS_TO_CATEGORY: dict[str, str] = {
    "Two Hand Sword": "Two Hand Swords",
    "One Hand Sword": "One Hand Swords",
    "Two Hand Axe": "Two Hand Axes",
    "One Hand Axe": "One Hand Axes",
    "Two Hand Mace": "Two Hand Maces",
    "One Hand Mace": "One Hand Maces",
    "Warstaff": "Quarterstaves",
    "Quarterstaff": "Quarterstaves",
    "Staff": "Staves",
    "Bow": "Bows",
    "Crossbow": "Crossbows",
    "Wand": "Wands",
    "Sceptre": "Sceptres",
    "Spear": "Spears",
    "Dagger": "Daggers",
    "Claw": "Claws",
    "Flail": "Flails",
    "TrapTool": "Traps",
    "Talisman": "Talismans",
    "Helmet": "Helmets",
    "Body Armour": "Body Armours",
    "Gloves": "Gloves",
    "Boots": "Boots",
    "Shield": "Shields",
    "Buckler": "Bucklers",
    "Targe": "Targes",
    "Focus": "Foci",
    "Quiver": "Quivers",
    "Ring": "Rings",
    "Amulet": "Amulets",
    "Belt": "Belts",
    "Jewel": "Jewels",
    "Life Flask": "Life Flasks",
    "Mana Flask": "Mana Flasks",
    "Charm": "Charms",
    "Waystone": "Waystones",
    "TowerAugment": "Precursor Tablets",
    "Relic": "Sanctum Relics",
}

_WEAPON_CLASSES: frozenset[str] = frozenset({
    "All Weapons", "One Hand Weapons", "One Hand Melee", "Two Hand Melee",
    "Two Hand Swords", "One Hand Swords", "Two Hand Axes", "One Hand Axes",
    "Two Hand Maces", "One Hand Maces", "Bows", "Crossbows", "Quarterstaves",
    "Staves", "Wands", "Sceptres", "Spears", "Daggers", "Claws", "Flails",
    "Talismans", "Traps",
})
_CASTER_WEAPONS: frozenset[str] = frozenset({"Wands", "Sceptres", "Staves", "Foci"})
_ARMOUR_CLASSES: frozenset[str] = frozenset({
    "All Armour", "Helmets", "Body Armours", "Gloves", "Boots",
    "Shields", "Bucklers", "Targes", "Crest Shields", "Tower Shields", "Foci",
})


@dataclass(frozen=True)
class ItemSuggestion:
    kind: str  # "unique" | "base"
    name: str
    base_type: str
    item_class: str

    @property
    def display(self) -> str:
        if self.kind == "unique":
            base_part = f" ({self.base_type})" if self.base_type else ""
            cls_part = f" · {self.item_class}" if self.item_class else ""
            return f"{self.name}{base_part} [Unique{cls_part}]"
        cls_part = f" · {self.item_class}" if self.item_class else ""
        return f"{self.name} [Base{cls_part}]"

    @property
    def query_text(self) -> str:
        return self.name


@dataclass(frozen=True)
class SmartPresetChip:
    key: str
    label_key: str
    fallback_label: str
    tip_key: str = ""
    fallback_tip: str = ""
    group_tag: str = "RARE"  # "VAAL" | "UNIQUE" | "MAGIC" | "RARE" | "META"
    kind: str = "stat"  # "stat" | "equipment" | "corrupt" | "ilvl" | "quality" | "sockets"
    stat_id: str = ""
    filter_kind: str = ""
    min_val: float | None = None
    max_val: float | None = None
    corrupt_opt: str = ""  # "" | "true" | "false"

    def label(self) -> str:
        val = t(self.label_key)
        return self.fallback_label if val == self.label_key else val

    def tooltip(self) -> str:
        if not self.tip_key:
            return self.fallback_tip
        val = t(self.tip_key)
        return self.fallback_tip if val == self.tip_key else val


@lru_cache(maxsize=1)
def load_item_catalog_suggester() -> "ItemCatalogSuggester":
    return ItemCatalogSuggester.from_file(_DATA_PATH)


class ItemCatalogSuggester:
    """525 Unique + 2.516 taban eşya için hızlı otomatik tamamlama ve yazım hatası düzeltici."""

    def __init__(self, uniques: dict[str, str], bases: dict[str, str]) -> None:
        self._uniques = dict(uniques)
        self._bases = dict(bases)
        self._all_items: list[ItemSuggestion] = []
        self._by_lower: dict[str, ItemSuggestion] = {}
        self._unique_lower_names: list[str] = []
        self._base_lower_names: list[str] = []

        for u_name, b_name in sorted(self._uniques.items()):
            raw_cls = self._bases.get(b_name, "")
            item_cls = _BASE_CLASS_TO_CATEGORY.get(raw_cls, "")
            sug = ItemSuggestion(kind="unique", name=u_name, base_type=b_name, item_class=item_cls)
            self._all_items.append(sug)
            low = u_name.lower()
            self._by_lower[low] = sug
            self._unique_lower_names.append(low)

        for b_name, raw_cls in sorted(self._bases.items()):
            item_cls = _BASE_CLASS_TO_CATEGORY.get(raw_cls, "")
            sug = ItemSuggestion(kind="base", name=b_name, base_type=b_name, item_class=item_cls)
            self._all_items.append(sug)
            low = b_name.lower()
            self._by_lower.setdefault(low, sug)
            self._base_lower_names.append(low)

    @classmethod
    def from_file(cls, path: Path) -> "ItemCatalogSuggester":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        return cls(
            uniques=data.get("uniques") or {},
            bases=data.get("bases") or {},
        )

    def _matches_scope(self, sug: ItemSuggestion, item_class: str, rarity: str) -> bool:
        rar = (rarity or "any").strip().lower()
        if rar == "unique" and sug.kind != "unique":
            return False
        if rar in ("normal", "magic", "rare", "nonunique") and sug.kind == "unique":
            return False
        cls = (item_class or "").strip()
        if cls and cls != "ALL":
            if cls == "All Weapons":
                return sug.item_class in _WEAPON_CLASSES
            if cls == "All Armour":
                return sug.item_class in _ARMOUR_CLASSES
            if cls == "One Hand Melee":
                return sug.item_class in ("One Hand Swords", "One Hand Axes", "One Hand Maces", "Daggers", "Claws", "Flails", "Spears")
            if cls == "Two Hand Melee":
                return sug.item_class in ("Two Hand Swords", "Two Hand Axes", "Two Hand Maces", "Quarterstaves")
            if cls == "One Hand Weapons":
                return sug.item_class in ("One Hand Swords", "One Hand Axes", "One Hand Maces", "Daggers", "Claws", "Flails", "Spears", "Wands", "Sceptres")
            return sug.item_class == cls
        return True

    def is_known_name(self, query: str) -> bool:
        q = (query or "").strip().lower()
        if not q:
            return True
        for prefix in ("superior ", "exceptional ", "runemastered ", "runeforged "):
            if q.startswith(prefix):
                q = q[len(prefix):].strip()
        if q in self._by_lower:
            return True
        # "Agnar Runemastered Vampiric Longsword" / "Painter's Servant (Torn Gloves)" kalıbı
        for u_low in self._unique_lower_names:
            if q.startswith(u_low + " ") or q.startswith(u_low + "("):
                return True
        return False

    def lookup(self, query: str) -> ItemSuggestion | None:
        q = (query or "").strip().lower()
        if not q:
            return None
        if q in self._by_lower:
            return self._by_lower[q]
        for u_low in self._unique_lower_names:
            if q.startswith(u_low + " ") or q.startswith(u_low + "("):
                return self._by_lower[u_low]
        for prefix in ("superior ", "exceptional ", "runemastered ", "runeforged "):
            if q.startswith(prefix):
                stripped = q[len(prefix):].strip()
                if stripped in self._by_lower:
                    return self._by_lower[stripped]
        return None

    def suggest(
        self,
        query: str,
        *,
        item_class: str = "",
        rarity: str = "any",
        limit: int = 18,
    ) -> list[ItemSuggestion]:
        q = (query or "").strip().lower()
        pool = [s for s in self._all_items if self._matches_scope(s, item_class, rarity)]
        if not q:
            return pool[:limit]

        tokens = [tok for tok in q.replace("(", " ").replace(")", " ").split() if tok]
        prefix_hits: list[ItemSuggestion] = []
        sub_hits: list[ItemSuggestion] = []
        for s in pool:
            hay = f"{s.name} {s.base_type}".lower()
            if s.name.lower().startswith(q):
                prefix_hits.append(s)
            elif all(tok in hay for tok in tokens):
                sub_hits.append(s)

        results = prefix_hits + sub_hits
        if len(results) >= limit:
            return results[:limit]

        seen = {(s.kind, s.name) for s in results}
        fuzzy = self._fuzzy_candidates(q, pool, limit=limit - len(results))
        for s in fuzzy:
            key = (s.kind, s.name)
            if key not in seen:
                seen.add(key)
                results.append(s)
        return results[:limit]

    def _fuzzy_candidates(
        self,
        q_low: str,
        pool: list[ItemSuggestion],
        *,
        limit: int = 8,
    ) -> list[ItemSuggestion]:
        if len(q_low) < 3:
            return []
        name_map: dict[str, ItemSuggestion] = {}
        for s in pool:
            name_map.setdefault(s.name.lower(), s)
        # Önce tam isim benzerliği, sonra ilk kelime benzerliği (örn. "agnor" -> "agnar")
        close = difflib.get_close_matches(q_low, list(name_map.keys()), n=limit, cutoff=0.62)
        out: list[ItemSuggestion] = [name_map[c] for c in close]
        seen = {(s.kind, s.name) for s in out}
        if len(out) < limit and " " not in q_low:
            first_word_map: dict[str, list[ItemSuggestion]] = {}
            for s in pool:
                fw = s.name.lower().split()[0]
                if fw:
                    first_word_map.setdefault(fw, []).append(s)
            fw_close = difflib.get_close_matches(q_low, list(first_word_map.keys()), n=limit, cutoff=0.68)
            for fw in fw_close:
                for s in first_word_map[fw]:
                    key = (s.kind, s.name)
                    if key not in seen:
                        seen.add(key)
                        out.append(s)
                        if len(out) >= limit:
                            return out
        return out

    def best_typo_match(
        self,
        query: str,
        *,
        item_class: str = "",
        rarity: str = "any",
    ) -> ItemSuggestion | None:
        q = (query or "").strip()
        if len(q) < 3 or self.is_known_name(q):
            return None
        pool = [s for s in self._all_items if self._matches_scope(s, item_class, rarity)]
        if not pool:
            pool = self._all_items
        hits = self._fuzzy_candidates(q.lower(), pool, limit=3)
        if not hits and pool is not self._all_items:
            hits = self._fuzzy_candidates(q.lower(), self._all_items, limit=3)
        return hits[0] if hits else None


# core_stats.json ile %100 doğrulanmış PoE 2 stat ID'leri
_VERIFIED_CHIPS: dict[str, SmartPresetChip] = {
    "corrupt_yes": SmartPresetChip(
        key="corrupt_yes",
        label_key="studio.chip.corrupt_yes",
        fallback_label="Vaal / Corrupted",
        tip_key="studio.chip.corrupt_yes_tip",
        fallback_tip="Sadece Vaal Orb atılmış (Corrupted) eşyaları ara",
        group_tag="VAAL",
        kind="corrupt",
        corrupt_opt="true",
    ),
    "corrupt_no": SmartPresetChip(
        key="corrupt_no",
        label_key="studio.chip.corrupt_no",
        fallback_label="Temiz (Vaal Adayı)",
        tip_key="studio.chip.corrupt_no_tip",
        fallback_tip="Henüz Vaal atılmamış temiz eşyaları ara (craft / Vaal denemesi için)",
        group_tag="VAAL",
        kind="corrupt",
        corrupt_opt="false",
    ),
    "quality_20": SmartPresetChip(
        key="quality_20",
        label_key="studio.chip.quality_20",
        fallback_label="Kalite ≥20%",
        tip_key="studio.chip.quality_20_tip",
        fallback_tip="Yüksek kaliteli (veya Vaal ile +% kalite almış) eşyalar",
        group_tag="VAAL",
        kind="quality",
        min_val=20.0,
    ),
    "sockets_2": SmartPresetChip(
        key="sockets_2",
        label_key="studio.chip.sockets_2",
        fallback_label="2+ Soket",
        tip_key="studio.chip.sockets_2_tip",
        fallback_tip="Ekstra soketli (Vaal / yüksek değer) eşyalar",
        group_tag="VAAL",
        kind="sockets",
        filter_kind="sockets",
        min_val=2.0,
    ),
    "enchant_hit": SmartPresetChip(
        key="enchant_hit",
        label_key="studio.chip.enchant_hit",
        fallback_label="Vaal Enchant",
        tip_key="studio.chip.enchant_hit_tip",
        fallback_tip="Üzerinde ekstra Enchant / Vaal değiştiricisi olan eşyalar",
        group_tag="VAAL",
        kind="stat",
        stat_id="pseudo.pseudo_number_of_enchant_mods",
        min_val=1.0,
    ),
    "open_prefix": SmartPresetChip(
        key="open_prefix",
        label_key="studio.chip.open_prefix",
        fallback_label="Açık Prefix",
        tip_key="studio.chip.open_prefix_tip",
        fallback_tip="Craft yapmaya uygun en az 1 boş ön eki olan eşyalar",
        group_tag="MAGIC",
        kind="stat",
        stat_id="pseudo.pseudo_number_of_empty_prefix_mods",
        min_val=1.0,
    ),
    "open_suffix": SmartPresetChip(
        key="open_suffix",
        label_key="studio.chip.open_suffix",
        fallback_label="Açık Suffix",
        tip_key="studio.chip.open_suffix_tip",
        fallback_tip="Craft yapmaya uygun en az 1 boş son eki olan eşyalar",
        group_tag="MAGIC",
        kind="stat",
        stat_id="pseudo.pseudo_number_of_empty_suffix_mods",
        min_val=1.0,
    ),
    "ilvl_81": SmartPresetChip(
        key="ilvl_81",
        label_key="studio.chip.ilvl_81",
        fallback_label="iLvl ≥81",
        tip_key="studio.chip.ilvl_81_tip",
        fallback_tip="Üst kademe (T1) mod gelebilen yüksek seviye craft tabanı",
        group_tag="MAGIC",
        kind="ilvl",
        filter_kind="ilvl",
        min_val=81.0,
    ),
    "pdps": SmartPresetChip(
        key="pdps",
        label_key="studio.chip.pdps",
        fallback_label="pDPS ≥",
        group_tag="RARE",
        kind="equipment",
        filter_kind="pdps",
        min_val=300.0,
    ),
    "dps": SmartPresetChip(
        key="dps",
        label_key="studio.chip.dps",
        fallback_label="DPS ≥",
        group_tag="RARE",
        kind="equipment",
        filter_kind="dps",
        min_val=350.0,
    ),
    "phys_pct": SmartPresetChip(
        key="phys_pct",
        label_key="studio.chip.phys_pct",
        fallback_label="% Fiziksel",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_1509134228",
        min_val=100.0,
    ),
    "flat_phys": SmartPresetChip(
        key="flat_phys",
        label_key="studio.chip.flat_phys",
        fallback_label="+Fiziksel",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_1940865751",
    ),
    "aps": SmartPresetChip(
        key="aps",
        label_key="studio.chip.aps",
        fallback_label="Saldırı Hızı",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_210067635",
        min_val=15.0,
    ),
    "crit_chance": SmartPresetChip(
        key="crit_chance",
        label_key="studio.chip.crit_chance",
        fallback_label="Krit Şans",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_587431675",
        min_val=15.0,
    ),
    "crit_dmg": SmartPresetChip(
        key="crit_dmg",
        label_key="studio.chip.crit_dmg",
        fallback_label="Krit Hasar",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_3556824919",
        min_val=20.0,
    ),
    "plus_melee": SmartPresetChip(
        key="plus_melee",
        label_key="studio.chip.plus_melee",
        fallback_label="+Melee Skill",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_9187492",
        min_val=2.0,
    ),
    "plus_proj": SmartPresetChip(
        key="plus_proj",
        label_key="studio.chip.plus_proj",
        fallback_label="+Proj Skill",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_1202301673",
        min_val=2.0,
    ),
    "plus_spell": SmartPresetChip(
        key="plus_spell",
        label_key="studio.chip.plus_spell",
        fallback_label="+Spell Skill",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_124131830",
        min_val=2.0,
    ),
    "plus_minion": SmartPresetChip(
        key="plus_minion",
        label_key="studio.chip.plus_minion",
        fallback_label="+Minion Skill",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_2162097452",
        min_val=2.0,
    ),
    "spell_dmg": SmartPresetChip(
        key="spell_dmg",
        label_key="studio.chip.spell_dmg",
        fallback_label="% Büyü Hasar",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_2974417149",
        min_val=60.0,
    ),
    "cast_speed": SmartPresetChip(
        key="cast_speed",
        label_key="studio.chip.cast_speed",
        fallback_label="Büyü Hızı",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_2891184298",
        min_val=15.0,
    ),
    "life": SmartPresetChip(
        key="life",
        label_key="studio.chip.life",
        fallback_label="Toplam Can",
        group_tag="RARE",
        kind="stat",
        stat_id="pseudo.pseudo_total_life",
        min_val=60.0,
    ),
    "ele_res": SmartPresetChip(
        key="ele_res",
        label_key="studio.chip.ele_res",
        fallback_label="Toplam Ele Res",
        group_tag="RARE",
        kind="stat",
        stat_id="pseudo.pseudo_total_elemental_resistance",
        min_val=50.0,
    ),
    "all_res": SmartPresetChip(
        key="all_res",
        label_key="studio.chip.all_res",
        fallback_label="All Ele Res",
        group_tag="UNIQUE",
        kind="stat",
        stat_id="explicit.stat_2901986750",
        min_val=10.0,
    ),
    "chaos_res": SmartPresetChip(
        key="chaos_res",
        label_key="studio.chip.chaos_res",
        fallback_label="Chaos Res",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_2923486259",
        min_val=15.0,
    ),
    "move_speed": SmartPresetChip(
        key="move_speed",
        label_key="studio.chip.move_speed",
        fallback_label="Hareket Hızı",
        group_tag="RARE",
        kind="stat",
        stat_id="pseudo.pseudo_increased_movement_speed",
        min_val=25.0,
    ),
    "spirit": SmartPresetChip(
        key="spirit",
        label_key="studio.chip.spirit",
        fallback_label="+Spirit",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_2704225257",
        min_val=30.0,
    ),
    "total_es": SmartPresetChip(
        key="total_es",
        label_key="studio.chip.total_es",
        fallback_label="Toplam ES",
        group_tag="RARE",
        kind="stat",
        stat_id="pseudo.pseudo_total_energy_shield",
        min_val=150.0,
    ),
    "rarity_mf": SmartPresetChip(
        key="rarity_mf",
        label_key="studio.chip.rarity_mf",
        fallback_label="Eşya Nadirliği",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_3917489142",
        min_val=15.0,
    ),
    "all_attr": SmartPresetChip(
        key="all_attr",
        label_key="studio.chip.all_attr",
        fallback_label="All Attributes",
        group_tag="UNIQUE",
        kind="stat",
        stat_id="explicit.stat_2897413282",
    ),
    "strength": SmartPresetChip(
        key="strength",
        label_key="studio.chip.strength",
        fallback_label="+Güç (Str)",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_4080418644",
        min_val=20.0,
    ),
    "dexterity": SmartPresetChip(
        key="dexterity",
        label_key="studio.chip.dexterity",
        fallback_label="+Çeviklik (Dex)",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_3261801346",
        min_val=20.0,
    ),
    "intelligence": SmartPresetChip(
        key="intelligence",
        label_key="studio.chip.intelligence",
        fallback_label="+Zeka (Int)",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_328541901",
        min_val=20.0,
    ),
    "charm_slot": SmartPresetChip(
        key="charm_slot",
        label_key="studio.chip.charm_slot",
        fallback_label="+Charm Slot",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_554899692",
        min_val=2.0,
    ),
    "ele_dmg_atk": SmartPresetChip(
        key="ele_dmg_atk",
        label_key="studio.chip.ele_dmg_atk",
        fallback_label="% Ele Atak",
        group_tag="RARE",
        kind="stat",
        stat_id="explicit.stat_387439868",
        min_val=25.0,
    ),
}

# Popüler yüksek varyanslı Unique eşyalar için doğrudan roll kısayolları
_UNIQUE_ROLL_KEYS: dict[str, tuple[str, ...]] = {
    "agnar": ("phys_pct", "aps", "crit_chance", "sockets_2", "corrupt_yes"),
    "painter's servant": ("ele_res", "sockets_2", "enchant_hit", "corrupt_yes"),
    "headhunter": ("life", "strength", "dexterity", "corrupt_yes"),
    "astramentis": ("all_attr", "enchant_hit", "corrupt_yes"),
    "morior invictus": ("all_res", "all_attr", "sockets_2", "corrupt_yes"),
    "ingenuity": ("charm_slot", "corrupt_yes"),
    "hand of wisdom and action": ("intelligence", "dexterity", "sockets_2", "corrupt_yes"),
    "pillar of the caged god": ("all_attr", "strength", "sockets_2", "corrupt_yes"),
    "widowhail": ("sockets_2", "quality_20", "corrupt_yes"),
    "temporalis": ("all_res", "sockets_2", "corrupt_yes"),
}


def get_smart_presets(
    item_class: str = "",
    rarity: str = "any",
    unique_name: str = "",
) -> list[SmartPresetChip]:
    """(Kategori, Nadirlik, Unique Adı) bağlamına göre tek tık en çok aranan stat & Vaal kısayolları."""
    cls = (item_class or "").strip()
    rar = (rarity or "any").strip().lower()
    u_low = (unique_name or "").strip().lower()

    keys: list[str] = []

    # 1. Bilinen Unique eşya ise doğrudan imza roll + Vaal kısayolları
    if u_low:
        for known_name, r_keys in _UNIQUE_ROLL_KEYS.items():
            if u_low == known_name or u_low.startswith(known_name + " ") or u_low.startswith(known_name + "("):
                keys.extend(r_keys)
                break

    # 2. Genel Unique modu -> sabit statlar yerine yüksek değer getiren Vaal / Soket / Kalite avı!
    if rar == "unique":
        for k in ("corrupt_yes", "corrupt_no", "enchant_hit", "sockets_2", "quality_20"):
            if k not in keys:
                keys.append(k)
        return [_VERIFIED_CHIPS[k] for k in keys if k in _VERIFIED_CHIPS][:8]

    # 3. Magic (Craft Tabanı) -> açık prefix/suffix, iLvl≥81 ve o sınıfın en değerli magic modları
    if rar in ("magic", "normal"):
        keys.extend(["ilvl_81", "open_prefix", "open_suffix", "corrupt_no"])
        if cls in _CASTER_WEAPONS:
            keys.extend(["plus_spell", "spell_dmg", "cast_speed", "spirit"])
        elif cls in _WEAPON_CLASSES:
            keys.extend(["phys_pct", "flat_phys", "aps", "plus_melee" if "Bow" not in cls and "Crossbow" not in cls else "plus_proj"])
        elif cls == "Boots":
            keys.extend(["move_speed", "life", "ele_res"])
        elif cls == "Amulets":
            keys.extend(["spirit", "plus_spell", "all_attr", "rarity_mf"])
        elif cls == "Belts":
            keys.extend(["charm_slot", "life", "ele_res"])
        else:
            keys.extend(["life", "ele_res", "rarity_mf"])
        return [_VERIFIED_CHIPS[k] for k in dict.fromkeys(keys) if k in _VERIFIED_CHIPS][:8]

    # 4. Flask / Charm -> sadece geçerli Vaal / Kalite çipleri (soket / zırh / hareket hızı ekleme!)
    if cls in ("Life Flasks", "Mana Flasks", "Flasks"):
        return [_VERIFIED_CHIPS[k] for k in ("quality_20", "corrupt_yes", "corrupt_no")]
    if cls == "Charms":
        return [_VERIFIED_CHIPS[k] for k in ("corrupt_yes", "corrupt_no")]

    # 5. Rare / Any -> sınıfa göre en çok aranan endgame meta modlar + Vaal / Craft kısayolu
    if cls in _CASTER_WEAPONS:
        keys.extend(["plus_spell", "spell_dmg", "cast_speed", "crit_dmg", "spirit", "plus_minion", "corrupt_yes", "open_suffix"])
    elif cls in _WEAPON_CLASSES:
        proj_or_melee = "plus_proj" if cls in ("Bows", "Crossbows") else "plus_melee"
        keys.extend(["pdps", "dps", "phys_pct", "aps", "crit_chance", proj_or_melee, "sockets_2", "corrupt_yes"])
    elif cls == "Boots":
        keys.extend(["move_speed", "life", "ele_res", "chaos_res", "total_es", "rarity_mf", "corrupt_yes", "open_suffix"])
    elif cls == "Gloves":
        keys.extend(["aps", "life", "ele_res", "plus_melee", "rarity_mf", "crit_dmg", "sockets_2", "corrupt_yes"])
    elif cls == "Helmets":
        keys.extend(["life", "ele_res", "total_es", "rarity_mf", "plus_minion", "crit_chance", "sockets_2", "corrupt_yes"])
    elif cls == "Body Armours":
        keys.extend(["life", "ele_res", "spirit", "total_es", "chaos_res", "sockets_2", "corrupt_yes", "open_prefix"])
    elif cls == "Amulets":
        keys.extend(["spirit", "life", "ele_res", "plus_spell", "plus_melee", "rarity_mf", "all_attr", "corrupt_yes"])
    elif cls == "Rings":
        keys.extend(["life", "ele_res", "chaos_res", "ele_dmg_atk", "rarity_mf", "all_attr", "open_suffix", "corrupt_yes"])
    elif cls == "Belts":
        keys.extend(["life", "ele_res", "charm_slot", "strength", "chaos_res", "corrupt_yes", "corrupt_no"])
    elif cls == "Jewels":
        keys.extend(["crit_chance", "crit_dmg", "aps", "spell_dmg", "corrupt_yes", "corrupt_no"])
    else:
        keys.extend(["life", "ele_res", "move_speed", "spirit", "rarity_mf", "sockets_2", "corrupt_yes", "corrupt_no"])

    return [_VERIFIED_CHIPS[k] for k in dict.fromkeys(keys) if k in _VERIFIED_CHIPS][:8]


def format_human_query_summary(
    payload: dict[str, Any] | None,
    *,
    conditions: list[str] | None = None,
    corrupt_state: str = "",
) -> str:
    """Kullanıcının tam olarak neyi aradığını 1 bakışta doğrulayan okunabilir özet satırı."""
    if not isinstance(payload, dict):
        return ""
    q_obj = payload.get("query") or {}
    if not isinstance(q_obj, dict):
        return ""

    parts: list[str] = []
    name = str(q_obj.get("name") or "").strip()
    q_type = str(q_obj.get("type") or "").strip()
    term = str(q_obj.get("term") or "").strip()

    if name and q_type and q_type.lower() != name.lower():
        parts.append(f"{name} ({q_type})")
    elif name:
        parts.append(name)
    elif q_type:
        parts.append(q_type)
    elif term:
        parts.append(f'"{term}"')

    if conditions:
        parts.extend(conditions)

    mf = (((q_obj.get("filters") or {}).get("misc_filters") or {}).get("filters")) or {}
    corr_obj = mf.get("corrupted")
    corr_opt = str(corr_obj.get("option") or "").lower() if isinstance(corr_obj, dict) else corrupt_state
    if corr_opt == "true":
        c_txt = "Corrupted (Vaal)"
        if c_txt not in parts:
            parts.append(c_txt)
    elif corr_opt == "false":
        c_txt = "Uncorrupted"
        if c_txt not in parts:
            parts.append(c_txt)

    return "  ·  ".join(parts)

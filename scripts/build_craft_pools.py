"""Generate honest, versioned PoE 2 1.0 estimated crafting mod-pool metadata.

Run:
    .venv/bin/python scripts/build_craft_pools.py
"""

from __future__ import annotations

import json
from pathlib import Path

OUT_PATH = Path(__file__).resolve().parent.parent / "poe2_exalt_overlay" / "data" / "craft_pools.json"


def _mod(
    tag: str,
    side: str,
    est_weight: int,
    tiers: list[int],
    desired_for: list[str] | None = None,
    *,
    estimated: bool = True,
) -> dict:
    return {
        "tag": tag,
        "side": side,
        "est_weight": est_weight,
        "min_ilvl_tiers": tiers,
        "desired_for": desired_for or [],
        "estimated": estimated,
    }


def build_payload() -> dict:
    return {
        "schema_version": 1,
        "game_version": "1.0",
        "estimated": True,
        "methodology_note": (
            "Path of Exile 2 does not publish official exact modifier weights or "
            "Desecrated reveal odds. All pool weights and hit estimates below are "
            "community-informed approximations and must be displayed with Est./? markers."
        ),
        "currency_rules": {
            "Exalted Orb": {
                "kind": "exalt",
                "min_mod_level": 0,
                "adds_count": 1,
                "side": "any",
                "risk": "safe",
                "estimated": True,
                "note": "Adds 1 random modifier with no tier floor.",
            },
            "Greater Exalted Orb": {
                "kind": "exalt",
                "min_mod_level": 35,
                "adds_count": 1,
                "side": "any",
                "risk": "safe",
                "estimated": True,
                "note": "Adds 1 random modifier with minimum modifier level 35.",
            },
            "Perfect Exalted Orb": {
                "kind": "exalt",
                "min_mod_level": 50,
                "adds_count": 1,
                "side": "any",
                "risk": "safe",
                "estimated": True,
                "note": "Adds 1 random modifier with minimum modifier level 50.",
            },
            "Omen of Sinistral Exaltation": {
                "kind": "omen",
                "modifier_for": "exalt",
                "side": "prefix",
                "adds_count": 1,
                "risk": "safe",
                "estimated": True,
                "note": "Next Exalted Orb adds a Prefix only.",
            },
            "Omen of Dextral Exaltation": {
                "kind": "omen",
                "modifier_for": "exalt",
                "side": "suffix",
                "adds_count": 1,
                "risk": "safe",
                "estimated": True,
                "note": "Next Exalted Orb adds a Suffix only.",
            },
            "Omen of Greater Exaltation": {
                "kind": "omen",
                "modifier_for": "exalt",
                "side": "any",
                "adds_count": 2,
                "risk": "safe",
                "estimated": True,
                "note": "Next Exalted Orb adds 2 modifiers (when 2+ open slots exist).",
            },
            "Omen of Catalysing Exaltation": {
                "kind": "omen",
                "modifier_for": "exalt",
                "side": "any",
                "consumes_catalyst": True,
                "eligible_classes": ["Rings", "Amulets"],
                "risk": "safe",
                "estimated": True,
                "note": "Consumes Catalyst quality on Rings/Amulets to bias the next Exalt toward matching tags.",
            },
            "Omen of Whittling": {
                "kind": "omen",
                "modifier_for": "chaos",
                "removes": "lowest_ilvl_mod",
                "risk": "medium",
                "estimated": True,
                "note": "Next Chaos Orb removes the lowest item-level modifier before adding a new one.",
            },
            "Omen of Light": {
                "kind": "omen",
                "modifier_for": "annul",
                "removes": "desecrated",
                "risk": "safe",
                "estimated": True,
                "note": "Next Orb of Annulment removes only a Desecrated modifier.",
            },
            "Omen of Abyssal Echoes": {
                "kind": "omen",
                "modifier_for": "well_of_souls",
                "reroll_well_choices": 1,
                "risk": "safe",
                "estimated": True,
                "note": "Allows rerolling Desecrated modifier choices once at the Well of Souls.",
            },
            "Omen of Putrefaction": {
                "kind": "omen",
                "modifier_for": "chaos",
                "forces_desecrated_outcome": True,
                "risk": "high",
                "estimated": True,
                "note": "Desecrated chaos outcome — destructive risk; unpublished odds.",
            },
        },
        "item_pools": {
            "Weapons": {
                "classes": [
                    "Two Hand Swords", "One Hand Swords", "Two Hand Axes", "One Hand Axes",
                    "Two Hand Maces", "One Hand Maces", "Bows", "Crossbows", "Quarterstaves",
                    "Spears", "Claws", "Daggers", "Flails", "Talismans",
                    "Wands", "Staves", "Sceptres",
                ],
                "estimated": True,
                "mods": [
                    _mod("phys_pct", "prefix", 1200, [1, 11, 23, 35, 46, 60, 73, 83], ["phys_dps"]),
                    _mod("phys_flat", "prefix", 1100, [2, 13, 25, 36, 48, 60, 75], ["phys_dps"]),
                    _mod("phys_acc_hybrid", "prefix", 900, [1, 15, 29, 44, 58, 72, 82], ["phys_dps"]),
                    _mod("ele_flat_fire", "prefix", 1000, [3, 16, 28, 40, 54, 68, 80], ["ele_dps"]),
                    _mod("ele_flat_cold", "prefix", 1000, [3, 16, 28, 40, 54, 68, 80], ["ele_dps"]),
                    _mod("ele_flat_lightning", "prefix", 1000, [3, 16, 28, 40, 54, 68, 80], ["ele_dps"]),
                    _mod("ele_dmg_attacks", "prefix", 850, [4, 18, 35, 50, 64, 78], ["ele_dps"]),
                    _mod("spell_pct", "prefix", 950, [1, 14, 30, 46, 60, 74, 82], ["caster"]),
                    _mod("mana_flat", "prefix", 900, [1, 12, 24, 36, 50, 64, 76], ["caster"]),
                    _mod("attack_speed", "suffix", 950, [1, 16, 30, 44, 58, 72, 80], ["phys_dps", "ele_dps"]),
                    _mod("cast_speed", "suffix", 900, [1, 18, 34, 50, 65, 78], ["caster"]),
                    _mod("crit_chance", "suffix", 850, [1, 20, 36, 52, 68, 78], ["phys_dps", "ele_dps", "caster"]),
                    _mod("crit_damage", "suffix", 750, [12, 28, 44, 60, 74], ["phys_dps", "ele_dps", "caster"]),
                    _mod("gem_level", "suffix", 220, [10, 35, 55, 72, 81], ["phys_dps", "ele_dps", "caster"]),
                    _mod("accuracy", "suffix", 1100, [1, 14, 28, 42, 56, 70], []),
                    _mod("attributes", "suffix", 1050, [1, 18, 34, 50, 66, 76], []),
                    _mod("life_mana_on_kill", "suffix", 950, [1, 15, 30, 45, 60], []),
                    _mod("reduced_req", "suffix", 600, [1, 22, 42, 60], []),
                ],
            },
            "Body Armour": {
                "classes": ["Body Armours"],
                "estimated": True,
                "mods": [
                    _mod("life_flat", "prefix", 1100, [1, 11, 24, 36, 48, 60, 73, 81], ["life_res", "defence"]),
                    _mod("def_flat", "prefix", 1100, [1, 14, 28, 42, 56, 70, 80], ["defence"]),
                    _mod("def_pct", "prefix", 1050, [1, 16, 30, 44, 58, 72, 82], ["defence"]),
                    _mod("def_hybrid_stun", "prefix", 850, [1, 18, 35, 50, 65, 78], ["defence"]),
                    _mod("spirit_flat", "prefix", 320, [16, 35, 52, 68, 80], ["defence", "life_res", "caster"]),
                    _mod("res_fire", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72, 82], ["life_res"]),
                    _mod("res_cold", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72, 82], ["life_res"]),
                    _mod("res_lightning", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72, 82], ["life_res"]),
                    _mod("res_chaos", "suffix", 520, [16, 30, 46, 62, 76, 81], ["life_res"]),
                    _mod("attributes", "suffix", 950, [1, 16, 32, 48, 64, 76], []),
                    _mod("life_regen", "suffix", 900, [1, 18, 34, 50, 66], []),
                    _mod("ailment_stun_thresh", "suffix", 850, [1, 20, 38, 56, 72], []),
                ],
            },
            "Boots": {
                "classes": ["Boots"],
                "estimated": True,
                "mods": [
                    _mod("movement_speed", "prefix", 650, [1, 16, 30, 48, 65, 82], ["defence", "life_res"]),
                    _mod("life_flat", "prefix", 1100, [1, 12, 24, 36, 48, 60, 73], ["life_res", "defence"]),
                    _mod("def_flat", "prefix", 1050, [1, 14, 28, 42, 56, 70], ["defence"]),
                    _mod("def_pct", "prefix", 1000, [1, 16, 30, 44, 58, 72], ["defence"]),
                    _mod("mana_flat", "prefix", 850, [1, 14, 28, 44, 60], ["caster"]),
                    _mod("res_fire", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_cold", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_lightning", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_chaos", "suffix", 480, [16, 30, 46, 62, 76], ["life_res"]),
                    _mod("rarity", "suffix", 620, [1, 20, 38, 56, 72], []),
                    _mod("attributes", "suffix", 900, [1, 16, 32, 48, 64], []),
                    _mod("reduced_req", "suffix", 600, [1, 22, 42, 60], []),
                ],
            },
            "Helmets": {
                "classes": ["Helmets"],
                "estimated": True,
                "mods": [
                    _mod("life_flat", "prefix", 1100, [1, 12, 24, 36, 48, 60, 73], ["life_res", "defence"]),
                    _mod("def_flat", "prefix", 1050, [1, 14, 28, 42, 56, 70], ["defence"]),
                    _mod("def_pct", "prefix", 1000, [1, 16, 30, 44, 58, 72], ["defence"]),
                    _mod("mana_flat", "prefix", 900, [1, 14, 28, 44, 60], ["caster"]),
                    _mod("rarity_prefix", "prefix", 650, [1, 20, 38, 56, 72], []),
                    _mod("res_fire", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_cold", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_lightning", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_chaos", "suffix", 480, [16, 30, 46, 62, 76], ["life_res"]),
                    _mod("crit_chance", "suffix", 580, [18, 36, 54, 70], ["phys_dps", "ele_dps", "caster"]),
                    _mod("minion_level", "suffix", 240, [20, 42, 65, 78], ["caster"]),
                    _mod("attributes", "suffix", 900, [1, 16, 32, 48, 64], []),
                ],
            },
            "Gloves": {
                "classes": ["Gloves"],
                "estimated": True,
                "mods": [
                    _mod("life_flat", "prefix", 1100, [1, 12, 24, 36, 48, 60, 73], ["life_res", "defence"]),
                    _mod("def_flat", "prefix", 1050, [1, 14, 28, 42, 56, 70], ["defence"]),
                    _mod("def_pct", "prefix", 950, [1, 16, 30, 44, 58, 72], ["defence"]),
                    _mod("adds_damage", "prefix", 950, [4, 18, 35, 50, 66, 78], ["phys_dps", "ele_dps"]),
                    _mod("attack_speed", "suffix", 680, [12, 28, 44, 60, 76], ["phys_dps", "ele_dps"]),
                    _mod("gem_melee_level", "suffix", 220, [24, 48, 70, 81], ["phys_dps"]),
                    _mod("res_fire", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_cold", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_lightning", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_chaos", "suffix", 480, [16, 30, 46, 62, 76], ["life_res"]),
                    _mod("accuracy", "suffix", 850, [1, 16, 32, 48, 64], []),
                    _mod("attributes", "suffix", 900, [1, 16, 32, 48, 64], []),
                ],
            },
            "Rings": {
                "classes": ["Rings"],
                "estimated": True,
                "mods": [
                    _mod("life_flat", "prefix", 1100, [1, 12, 24, 36, 48, 60, 73], ["life_res", "defence"]),
                    _mod("mana_flat", "prefix", 950, [1, 12, 24, 36, 48, 60, 73], ["caster"]),
                    _mod("ev_es_flat", "prefix", 850, [1, 16, 32, 48, 64], ["defence"]),
                    _mod("adds_damage", "prefix", 1100, [4, 18, 35, 50, 66, 78], ["phys_dps", "ele_dps"]),
                    _mod("rarity", "prefix", 650, [1, 20, 38, 56, 72], []),
                    _mod("res_fire", "suffix", 1050, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_cold", "suffix", 1050, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_lightning", "suffix", 1050, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_chaos", "suffix", 520, [16, 30, 46, 62, 76], ["life_res"]),
                    _mod("res_all_ele", "suffix", 420, [18, 38, 58, 76], ["life_res"]),
                    _mod("attributes", "suffix", 1000, [1, 16, 32, 48, 64], []),
                    _mod("cast_speed", "suffix", 550, [12, 30, 50, 68], ["caster"]),
                ],
            },
            "Amulets": {
                "classes": ["Amulets"],
                "estimated": True,
                "mods": [
                    _mod("life_flat", "prefix", 1100, [1, 12, 24, 36, 48, 60, 73], ["life_res", "defence"]),
                    _mod("spirit_flat", "prefix", 420, [16, 35, 52, 68, 80], ["life_res", "defence", "caster"]),
                    _mod("spell_pct", "prefix", 800, [1, 18, 36, 54, 70], ["caster"]),
                    _mod("def_pct", "prefix", 850, [1, 18, 36, 54, 70], ["defence"]),
                    _mod("mana_flat", "prefix", 950, [1, 14, 28, 44, 60], ["caster"]),
                    _mod("rarity", "prefix", 650, [1, 20, 38, 56, 72], []),
                    _mod("gem_level", "suffix", 200, [16, 35, 58, 75], ["phys_dps", "ele_dps", "caster"]),
                    _mod("crit_chance", "suffix", 680, [12, 30, 48, 66], ["phys_dps", "ele_dps", "caster"]),
                    _mod("crit_damage", "suffix", 620, [16, 34, 52, 70], ["phys_dps", "ele_dps", "caster"]),
                    _mod("res_all_ele", "suffix", 450, [18, 38, 58, 76], ["life_res"]),
                    _mod("attributes", "suffix", 1050, [1, 16, 32, 48, 64], []),
                    _mod("res_single", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                ],
            },
            "Belts": {
                "classes": ["Belts"],
                "estimated": True,
                "mods": [
                    _mod("life_flat", "prefix", 1100, [1, 12, 24, 36, 48, 60, 73], ["life_res", "defence"]),
                    _mod("armour_flat", "prefix", 950, [1, 16, 32, 48, 64], ["defence"]),
                    _mod("mana_flat", "prefix", 900, [1, 14, 28, 44, 60], ["caster"]),
                    _mod("flask_charges", "prefix", 800, [1, 20, 40, 60], ["life_res"]),
                    _mod("res_fire", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_cold", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_lightning", "suffix", 1000, [1, 12, 24, 36, 48, 60, 72], ["life_res"]),
                    _mod("res_chaos", "suffix", 480, [16, 30, 46, 62, 76], ["life_res"]),
                    _mod("attributes", "suffix", 950, [1, 16, 32, 48, 64], []),
                    _mod("charm_slot", "suffix", 180, [40, 68], ["life_res", "defence"]),
                    _mod("stun_threshold", "suffix", 850, [1, 18, 36, 54], []),
                ],
            },
            "Waystones": {
                "classes": ["Waystones"],
                "estimated": True,
                "min_mods_nexus": 4,
                "mods": [
                    _mod("item_rarity", "prefix", 1000, [1, 65], ["juice"]),
                    _mod("pack_size", "prefix", 950, [1, 65], ["juice"]),
                    _mod("rare_monsters", "prefix", 900, [1, 65], ["juice"]),
                    _mod("magic_monsters", "prefix", 950, [1, 65], ["juice"]),
                    _mod("waystones_found", "prefix", 950, [1, 65], ["juice"]),
                    _mod("monster_crit_dmg", "suffix", 750, [1, 65], []),
                    _mod("ele_weakness_curse", "suffix", 700, [1, 65], []),
                    _mod("penetration", "suffix", 650, [1, 65], []),
                    _mod("minus_max_res", "suffix", 450, [1, 70], []),
                    _mod("no_regen", "suffix", 500, [1, 70], []),
                    _mod("temporal_chains", "suffix", 650, [1, 65], []),
                ],
            },
            "Tablets": {
                "classes": ["Precursor Tablets"],
                "estimated": True,
                "mods": [
                    _mod("item_quantity", "prefix", 800, [1, 65], ["juice"]),
                    _mod("item_rarity", "prefix", 900, [1, 65], ["juice"]),
                    _mod("pack_size", "prefix", 850, [1, 65], ["juice"]),
                    _mod("rare_monsters", "prefix", 900, [1, 65], ["juice"]),
                    _mod("additional_content", "suffix", 750, [1, 65], ["juice"]),
                    _mod("experience_gain", "suffix", 900, [1, 65], []),
                    _mod("gold_found", "suffix", 950, [1, 65], []),
                    _mod("waystones_found", "suffix", 900, [1, 65], ["juice"]),
                ],
            },
        },
        "desecrated_pools": {
            "estimated": True,
            "odds_known": False,
            "note": (
                "Desecrated modifier reveal weights are unpublished by GGG. "
                "Estimates are qualitative only and never claim exact probabilities."
            ),
            "families": {
                "Weapons": "Preserved Jawbone",
                "Body Armour": "Preserved Rib",
                "Boots": "Preserved Rib",
                "Helmets": "Preserved Rib",
                "Gloves": "Preserved Rib",
                "Rings": "Preserved Collarbone",
                "Amulets": "Preserved Collarbone",
                "Belts": "Preserved Collarbone",
                "Waystones": "Preserved Vertebrae",
                "Tablets": "Preserved Vertebrae",
                "Jewels": "Preserved Cranium",
            },
        },
    }


def main() -> None:
    payload = build_payload()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({OUT_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()

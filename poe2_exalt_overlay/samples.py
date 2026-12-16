"""Test ve Demo modu için gerçekçi Path of Exile 2 eşya metin örnekleri."""

SAMPLE_RARE_BOW = """Item Class: Bows
Rarity: Rare
Vortex Song
Gemini Bow
--------
Quality: +14% (augmented)
Physical Damage: 88-165 (augmented)
Elemental Damage: 24-48 (augmented), 14-82 (augmented)
Critical Hit Chance: 7.40% (augmented)
Attacks per Second: 1.38 (augmented)
--------
Requirements:
Level: 78
Dex: 194
--------
Sockets: S S
--------
Item Level: 81
--------
Bow Attacks fire an additional Arrow (implicit)
--------
{ Prefix Modifier "Cruel" (Tier: 2) — Damage, Physical, Attack }
142(135-154)% increased Physical Damage
{ Prefix Modifier "Glaciating" (Tier: 2) — Damage, Elemental, Cold, Attack }
Adds 24(21-28) to 48(42-55) Cold Damage
{ Prefix Modifier "Shocking" (Tier: 1) — Damage, Elemental, Lightning, Attack }
Adds 14(10-18) to 82(74-95) Lightning Damage
{ Suffix Modifier "of Skill" (Tier: 1) — Attack }
+4 to Level of all Projectile Skills
{ Suffix Modifier "of Precision" (Tier: 2) — Critical }
+2.40(2.00-2.60)% to Critical Hit Chance
{ Suffix Modifier "of Celebration" (Tier: 2) — Attack, Speed }
19(17-21)% increased Attack Speed
"""

SAMPLE_RARE_BODY_ARMOUR = """Item Class: Body Armours
Rarity: Rare
Bramble Coat
Vaal Regalia
--------
Quality: +20% (augmented)
Energy Shield: 386 (augmented)
--------
Requirements:
Level: 72
Int: 148
--------
Sockets: S S
--------
Item Level: 80
--------
36% increased Energy Shield (rune)
--------
{ Prefix Modifier "Unassailable" (Tier: 1) — Defences, Energy Shield }
112(101-120)% increased Energy Shield
{ Prefix Modifier "Resplendent" (Tier: 2) — Defences, Energy Shield }
+84(72-90) to maximum Energy Shield
{ Prefix Modifier "Vigorous" (Tier: 2) — Life }
+118(105-124) to maximum Life
{ Suffix Modifier "of the Phoenix" (Tier: 2) — Elemental, Fire, Resistance }
+41(36-45)% to Fire Resistance
{ Suffix Modifier "of the Tempest" (Tier: 2) — Elemental, Lightning, Resistance }
+38(36-45)% to Lightning Resistance
{ Suffix Modifier "of Light" (Tier: 5) }
15% increased Light Radius
"""

SAMPLE_UNIQUE_WEAPON = """Item Class: Staves
Rarity: Unique
Runeseeker's Call
Runemastered Runic Fork
--------
Physical Damage: 45-78
Critical Hit Chance: 7.00%
Attacks per Second: 1.25
--------
Requirements:
Level: 84
Int: 180
--------
Item Level: 84
--------
+4 to Level of all Spell Skills
118(100-140)% increased Spell Damage
24(15-30)% increased Cast Speed
Gain 20% of Damage as Extra Lightning Damage
--------
Smithed from ancient metal
wrought from the very stars.
"""

SAMPLE_UNIDENTIFIED_UNIQUE = """Item Class: Body Armours
Rarity: Unique
Expert Hexer's Robe
--------
Energy Shield: 145
--------
Requirements:
Level: 75
Int: 162
--------
Item Level: 79
--------
Unidentified
"""

SAMPLE_ADEPT_RUNE = """Item Class: Socketable
Rarity: Currency
Adept Rune
--------
Stack Size: 5/10
--------
Place into an empty Rune Socket on a Martial Weapon or Armour to apply its effect.
"""

SAMPLE_DIVINE_ORB = """Item Class: Stackable Currency
Rarity: Currency
Divine Orb
--------
Stack Size: 3/20
--------
Randomises the numeric values of the random modifiers on an item
--------
Right click this item then left click an item to apply it.
"""

SAMPLE_LEVELING_SWORD = """Item Class: Two Hand Swords
Rarity: Rare
Eagle Skewer
Flourished Longsword
--------
Physical Damage: 85-113 (augmented)
Elemental Damage: 15-26 (fire)
Critical Hit Chance: 5.00%
Attacks per Second: 1.42 (augmented)
--------
Requirements:
Level: 33
Str: 39
Dex: 29
--------
Sockets: S S
--------
Item Level: 35
--------
16% increased Physical Damage (rune)
Leeches 5% of Physical Damage as Life (rune)
--------
Grants Skill: Parry (implicit)
--------
22% increased Physical Damage (fractured)
+28 to Accuracy Rating (fractured)
51% increased Physical Damage
Adds 15 to 26 Fire Damage
18% increased Attack Speed
Gain 26 Life per enemy killed
Leeches 5.03% of Physical Damage as Mana (desecrated)
"""

SAMPLE_MAGIC_WAYSTONE = """Item Class: Waystones
Rarity: Magic
Waystone (Tier 1) of Drought
--------
Monster Level: 65
Revives Available: 5
Pack Size: +7% (augmented)
Waystone Drop Chance: +15% (augmented)
--------
Item Level: 60
--------
{ Suffix Modifier "of Drought" (Tier: 1) }
Players gain 21% reduced Flask Charges
--------
Can be used in a Map Device, allowing you to enter a Map. Waystones can only be used once.
"""

SAMPLE_DESECRATED_SWORD = """Item Class: Two Hand Swords
Rarity: Rare
Foe Razor
Flourished Longsword
--------
Physical Damage: 109-162
Critical Hit Chance: 5.00%
Attacks per Second: 1.20
--------
Requirements:
Level: 48
Str: 39
Dex: 29
--------
Item Level: 50
--------
Grants Skill: Parry (implicit)
--------
49% increased Physical Damage
+2 to Level of all Melee Skills
Adds 28 to 49 Physical Damage
Take this item to the Well of Souls to reveal the Desecrated Modifier
"""

SAMPLES: dict[str, tuple[str, str]] = {
    "Rare Yay (Q14 + Tiers)": ("rare_bow", SAMPLE_RARE_BOW),
    "Rare Zırh (Rune + Life/Res)": ("rare_armour", SAMPLE_RARE_BODY_ARMOUR),
    "Unique Silah (Runeseeker's Call)": ("unique_weapon", SAMPLE_UNIQUE_WEAPON),
    "Tanımsız Unique (Expert Hexer's Robe)": ("unid_unique", SAMPLE_UNIDENTIFIED_UNIQUE),
    "Adept Rune (x5)": ("adept_rune", SAMPLE_ADEPT_RUNE),
    "Rare Kılıç (Lv 33 · 170 DPS)": ("leveling_sword", SAMPLE_LEVELING_SWORD),
    "Rare Kılıç (Desecrated · Lv 48)": ("desecrated_sword", SAMPLE_DESECRATED_SWORD),
    "Magic Waystone (Tier 1)": ("magic_waystone", SAMPLE_MAGIC_WAYSTONE),
}

#!/usr/bin/env python3
"""Fetch and convert official Path of Exile 2 endgame item & currency icons.

Downloads authentic PoE 2 2DItem artwork from local repo metadata
(`poe2_exalt_overlay/data/base_icons.json`, etc.) and official PoE2DB / GGG CDNs
(`https://cdn.poe2db.tw`, `https://poe2db.tw`, `https://web.poecdn.com`), then
converts every icon via Pillow (`PIL.Image`) into a crisp lossless 64x64 RGBA
`.png` (preserving aspect ratio on a transparent 64x64 canvas with Lanczos
resampling — zero runtime `.webp` dependency for Windows PyInstaller builds).

Outputs:
- `poe2_exalt_overlay/assets/endgame_items/<icon_id>.png`
- `poe2_exalt_overlay/assets/endgame_items/manifest.json`
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import html
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "poe2_exalt_overlay" / "data"
DEFAULT_OUT_DIR = REPO_ROOT / "poe2_exalt_overlay" / "assets" / "endgame_items"

CANVAS_SIZE = 64
MAX_TOTAL_BYTES = 2 * 1024 * 1024  # 2.0 MB budget
POE2DB_US_BASE = "https://poe2db.tw/us"
USER_AGENT = "Mozilla/5.0 (compatible; PoE2-Exalt-Overlay-EndgameIconBuilder/1.0)"

_WS_RE = re.compile(r"\s+")
_PUNCT_RE = re.compile(r"['’`]+")
_IMG_2DITEMS_RE = re.compile(
    r"https://(?:cdn\.poe2db\.tw|web\.poecdn\.com)/image/Art/2DItems/[^\"' >]+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EndgameIconSpec:
    icon_id: str
    mechanic: str
    name: str
    cdn_url: str
    poe2db_slug: str = ""
    fallback_cdn_url: str = ""


ENDGAME_ICON_SPECS: tuple[EndgameIconSpec, ...] = (
    # Core (9)
    EndgameIconSpec(
        "waystone_t15",
        "core",
        "Waystone (Tier 15)",
        "https://cdn.poe2db.tw/image/Art/2DItems/Maps/EndgameMaps/EndgameMap15.webp",
        "Waystone_%28Tier_15%29",
    ),
    EndgameIconSpec(
        "precursor_tablet",
        "core",
        "Precursor Tablet",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/PrecursorTablets/PrecursorTabletGeneric.webp",
        "Irradiated_Tablet",
    ),
    EndgameIconSpec(
        "overseer_precursor_tablet",
        "core",
        "Overseer Precursor Tablet",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/PrecursorTablets/PrecursorTabletBoss.webp",
        "Overseer_Tablet",
    ),
    EndgameIconSpec(
        "ancient_crisis_fragment",
        "core",
        "Ancient Crisis Fragment",
        "https://cdn.poe2db.tw/image/Art/2DItems/QuestItems/PinnacleKey1.webp",
        "Ancient_Crisis_Fragment",
    ),
    EndgameIconSpec(
        "faded_crisis_fragment",
        "core",
        "Faded Crisis Fragment",
        "https://cdn.poe2db.tw/image/Art/2DItems/QuestItems/PinnacleKey2.webp",
        "Faded_Crisis_Fragment",
    ),
    EndgameIconSpec(
        "weathered_crisis_fragment",
        "core",
        "Weathered Crisis Fragment",
        "https://cdn.poe2db.tw/image/Art/2DItems/QuestItems/PinnacleKey3.webp",
        "Weathered_Crisis_Fragment",
    ),
    EndgameIconSpec(
        "morior_invictus",
        "core",
        "Morior Invictus",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/BodyArmours/Uniques/MoriorInvictus_M.webp",
        "Morior_Invictus",
    ),
    EndgameIconSpec(
        "sacred_flame",
        "core",
        "Sacred Flame",
        "https://cdn.poe2db.tw/image/Art/2DItems/Weapons/OneHandWeapons/Scepters/Uniques/SacredFlame.webp",
        "Sacred_Flame",
    ),
    EndgameIconSpec(
        "prism_of_belief",
        "core",
        "Prism of Belief",
        "https://cdn.poe2db.tw/image/Art/2DItems/Jewels/SacredFlameJewel.webp",
        "Prism_of_Belief",
    ),
    # Abyss (13)
    EndgameIconSpec(
        "abyss_precursor_tablet",
        "abyss",
        "Abyss Precursor Tablet",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/PrecursorTablets/PrecursorTabletAbyss.webp",
        "Abyss_Tablet",
    ),
    EndgameIconSpec(
        "preserved_jawbone",
        "abyss",
        "Preserved Jawbone",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Abyss/PreservedJawbone.webp",
        "Preserved_Jawbone",
    ),
    EndgameIconSpec(
        "preserved_rib",
        "abyss",
        "Preserved Rib",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Abyss/PreservedRibs.webp",
        "Preserved_Rib",
    ),
    EndgameIconSpec(
        "preserved_collarbone",
        "abyss",
        "Preserved Collarbone",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Abyss/PreservedCalvicle.webp",
        "Preserved_Collarbone",
    ),
    EndgameIconSpec(
        "preserved_cranium",
        "abyss",
        "Preserved Cranium",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Abyss/PreservedCranium.webp",
        "Preserved_Cranium",
    ),
    EndgameIconSpec(
        "omen_of_the_liege",
        "abyss",
        "Omen of the Liege",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/OmenOnAbyssGuarenteedLichTypeMod2.webp",
        "Omen_of_the_Liege",
    ),
    EndgameIconSpec(
        "omen_of_the_blackblooded",
        "abyss",
        "Omen of the Blackblooded",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/OmenOnAbyssGuarenteedLichTypeMod3.webp",
        "Omen_of_the_Blackblooded",
    ),
    EndgameIconSpec(
        "omen_of_the_sovereign",
        "abyss",
        "Omen of the Sovereign",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/OmenOnAbyssGuarenteedLichTypeMod1.webp",
        "Omen_of_the_Sovereign",
    ),
    EndgameIconSpec(
        "omen_of_light",
        "abyss",
        "Omen of Light",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/OmenOnAnnulRemoveAbyssMod.webp",
        "Omen_of_Light",
    ),
    EndgameIconSpec(
        "omen_of_abyssal_echoes",
        "abyss",
        "Omen of Abyssal Echoes",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/OmenOnAbyssRerollOptions.webp",
        "Omen_of_Abyssal_Echoes",
    ),
    EndgameIconSpec(
        "amanamus_gaze",
        "abyss",
        "Amanamu's Gaze",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/AbyssalEyeSocketables/AmanamusGaze.webp",
        "Amanamus_Gaze",
    ),
    EndgameIconSpec(
        "kurgals_gaze",
        "abyss",
        "Kurgal's Gaze",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/AbyssalEyeSocketables/KurgalsGaze.webp",
        "Kurgals_Gaze",
    ),
    EndgameIconSpec(
        "ulamans_gaze",
        "abyss",
        "Ulaman's Gaze",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/AbyssalEyeSocketables/UlamansGaze.webp",
        "Ulamans_Gaze",
    ),
    # Breach (10)
    EndgameIconSpec(
        "breach_precursor_tablet",
        "breach",
        "Breach Precursor Tablet",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/PrecursorTablets/PrecursorTabletBreach.webp",
        "Breach_Tablet",
    ),
    EndgameIconSpec(
        "breach_splinter",
        "breach",
        "Breach Splinter",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Breach/BreachstoneSplinter.webp",
        "Breach_Splinter",
    ),
    EndgameIconSpec(
        "breachstone",
        "breach",
        "Breachstone",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Breach/Breachstone.webp",
        "Breachstone",
    ),
    EndgameIconSpec(
        "breach_ring",
        "breach",
        "Breach Ring",
        "https://cdn.poe2db.tw/image/Art/2DItems/Rings/Basetypes/BreachRing.webp",
        "Breach_Ring",
    ),
    EndgameIconSpec(
        "flesh_catalyst",
        "breach",
        "Flesh Catalyst",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Breach/BreachCatalystLife.webp",
        "Flesh_Catalyst",
    ),
    EndgameIconSpec(
        "neural_catalyst",
        "breach",
        "Neural Catalyst",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Breach/BreachCatalystMana.webp",
        "Neural_Catalyst",
    ),
    EndgameIconSpec(
        "adaptive_catalyst",
        "breach",
        "Adaptive Catalyst",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Breach/BreachCatalystAttribute.webp",
        "Adaptive_Catalyst",
    ),
    EndgameIconSpec(
        "hand_of_wisdom_and_action",
        "breach",
        "Hand of Wisdom and Action",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/Gloves/Uniques/HandOfWisdomAndAction.webp",
        "Hand_of_Wisdom_and_Action",
    ),
    EndgameIconSpec(
        "pandemonius",
        "breach",
        "The Pandemonius",
        "https://cdn.poe2db.tw/image/Art/2DItems/Amulets/Uniques/ThePandemonius.webp",
        "The_Pandemonius",
    ),
    EndgameIconSpec(
        "skin_of_the_loyal",
        "breach",
        "Skin of the Loyal",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/BodyArmours/Uniques/SkinOfTheLoyal.webp",
        "Skin_of_the_Loyal",
    ),
    # Delirium (12)
    EndgameIconSpec(
        "delirium_precursor_tablet",
        "delirium",
        "Delirium Precursor Tablet",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/PrecursorTablets/PrecursorTabletDelirium.webp",
        "Delirium_Tablet",
    ),
    EndgameIconSpec(
        "simulacrum_splinter",
        "delirium",
        "Simulacrum Splinter",
        "https://cdn.poe2db.tw/image/Art/2DItems/Maps/DeliriumSplinter.webp",
        "Simulacrum_Splinter",
    ),
    EndgameIconSpec(
        "simulacrum",
        "delirium",
        "Simulacrum",
        "https://cdn.poe2db.tw/image/Art/2DItems/Maps/DeliriumFragment.webp",
        "Simulacrum",
    ),
    EndgameIconSpec(
        "distilled_ire",
        "delirium",
        "Distilled Ire",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/DistilledEmotions/DilutedDistilledIre.webp",
        "Diluted_Distilled_Ire",
    ),
    EndgameIconSpec(
        "distilled_greed",
        "delirium",
        "Distilled Greed",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/DistilledEmotions/DilutedDistilledGreed.webp",
        "Diluted_Distilled_Greed",
    ),
    EndgameIconSpec(
        "distilled_paranoia",
        "delirium",
        "Distilled Paranoia",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/DistilledEmotions/DistilledParanoia.webp",
        "Distilled_Paranoia",
    ),
    EndgameIconSpec(
        "distilled_fear",
        "delirium",
        "Distilled Fear",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/DistilledEmotions/ConcentratedDistilledFear.webp",
        "Concentrated_Distilled_Fear",
    ),
    EndgameIconSpec(
        "distilled_suffering",
        "delirium",
        "Distilled Suffering",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/DistilledEmotions/ConcentratedDistilledSuffering.webp",
        "Concentrated_Distilled_Suffering",
    ),
    EndgameIconSpec(
        "distilled_isolation",
        "delirium",
        "Distilled Isolation",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/DistilledEmotions/ConcentratedDistilledIsolation.webp",
        "Concentrated_Distilled_Isolation",
    ),
    EndgameIconSpec(
        "megalomaniac",
        "delirium",
        "Megalomaniac",
        "https://cdn.poe2db.tw/image/Art/2DItems/Jewels/DeliriumJewel.webp",
        "Megalomaniac",
    ),
    EndgameIconSpec(
        "melting_maelstrom",
        "delirium",
        "Melting Maelstrom",
        "https://cdn.poe2db.tw/image/Art/2DItems/Flasks/Uniques/MeltingMaelstrom.webp",
        "Melting_Maelstrom",
    ),
    EndgameIconSpec(
        "assailum",
        "delirium",
        "Assailum",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/Helmets/Uniques/Assailum.webp",
        "Assailum",
    ),
    # Expedition (9)
    EndgameIconSpec(
        "expedition_precursor_tablet",
        "expedition",
        "Expedition Precursor Tablet",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/PrecursorTablets/PrecursorTabletExpedition.webp",
        "Expedition_Tablet",
    ),
    EndgameIconSpec(
        "expedition_logbook",
        "expedition",
        "Expedition Logbook",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Expedition2/ExpeditionLogbook5.webp",
        "Expedition_Logbook",
    ),
    EndgameIconSpec(
        "exotic_coinage",
        "expedition",
        "Exotic Coinage",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Expedition/BarterRefreshCurrency.webp",
        "Exotic_Coinage",
    ),
    EndgameIconSpec(
        "astragali",
        "expedition",
        "Astragali",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Expedition/GamblerRefreshCurrency.webp",
        "Astragali",
        "https://web.poecdn.com/image/Art/2DItems/Currency/Expedition/GamblerRefreshCurrency.png",
    ),
    EndgameIconSpec(
        "scrap_metal",
        "expedition",
        "Scrap Metal",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Expedition/DealerRefreshCurrency.webp",
        "Scrap_Metal",
        "https://web.poecdn.com/image/Art/2DItems/Currency/Expedition/DealerRefreshCurrency.png",
    ),
    EndgameIconSpec(
        "burial_medallion",
        "expedition",
        "Burial Medallion",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Expedition/DannigRerollCurrency.webp",
        "Burial_Medallion",
        "https://web.poecdn.com/image/Art/2DItems/Currency/Expedition/DannigRerollCurrency.png",
    ),
    EndgameIconSpec(
        "olroths_resolve",
        "expedition",
        "Olroth's Resolve",
        "https://cdn.poe2db.tw/image/Art/2DItems/Flasks/Uniques/OlrothsResolve.webp",
        "Olroths_Resolve",
    ),
    EndgameIconSpec(
        "svalinn",
        "expedition",
        "Svalinn",
        "https://cdn.poe2db.tw/image/Art/2DItems/Offhand/Shields/Uniques/Svalinn.webp",
        "Svalinn",
    ),
    EndgameIconSpec(
        "heroic_tragedy",
        "expedition",
        "Heroic Tragedy",
        "https://cdn.poe2db.tw/image/Art/2DItems/Jewels/ExpeditionJewel.webp",
        "Heroic_Tragedy",
    ),
    # Ritual (10)
    EndgameIconSpec(
        "ritual_precursor_tablet",
        "ritual",
        "Ritual Precursor Tablet",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/PrecursorTablets/PrecursorTabletRitual.webp",
        "Ritual_Tablet",
    ),
    EndgameIconSpec(
        "an_audience_with_the_king",
        "ritual",
        "An Audience with the King",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Ritual/VoodooKingEffigy.webp",
        "An_Audience_with_the_King",
    ),
    EndgameIconSpec(
        "omen_of_whittling",
        "ritual",
        "Omen of Whittling",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/VoodooOmens1Dark.webp",
        "Omen_of_Whittling",
    ),
    EndgameIconSpec(
        "omen_of_dextral_erasure",
        "ritual",
        "Omen of Dextral Erasure",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/VoodooOmens3Dark.webp",
        "Omen_of_Dextral_Erasure",
    ),
    EndgameIconSpec(
        "omen_of_sinistral_annulment",
        "ritual",
        "Omen of Sinistral Annulment",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/VoodooOmens2Purple.webp",
        "Omen_of_Sinistral_Annulment",
    ),
    EndgameIconSpec(
        "omen_of_amelioration",
        "ritual",
        "Omen of Amelioration",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/VoodooOmens3Blue.webp",
        "Omen_of_Amelioration",
    ),
    EndgameIconSpec(
        "omen_of_corruption",
        "ritual",
        "Omen of Corruption",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/Omens/VoodooOmens3Red.webp",
        "Omen_of_Corruption",
    ),
    EndgameIconSpec(
        "ingenuity",
        "ritual",
        "Ingenuity",
        "https://cdn.poe2db.tw/image/Art/2DItems/Belts/Uniques/Widowmaker.webp",
        "Ingenuity",
    ),
    EndgameIconSpec(
        "from_nothing",
        "ritual",
        "From Nothing",
        "https://cdn.poe2db.tw/image/Art/2DItems/Jewels/RitualJewel.webp",
        "From_Nothing",
    ),
    EndgameIconSpec(
        "pragmatism",
        "ritual",
        "Pragmatism",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/BodyArmours/Uniques/Pragmatism.webp",
        "Pragmatism",
    ),
    # Vaal Temple (9)
    EndgameIconSpec(
        "vaal_orb",
        "temple",
        "Vaal Orb",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/CurrencyVaal.webp",
        "Vaal_Orb",
    ),
    EndgameIconSpec(
        "greater_jewellers_orb",
        "temple",
        "Greater Jeweller's Orb",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/CurrencyRerollSocketNumbers02.webp",
        "Greater_Jewellers_Orb",
    ),
    EndgameIconSpec(
        "perfect_jewellers_orb",
        "temple",
        "Perfect Jeweller's Orb",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/CurrencyRerollSocketNumbers03.webp",
        "Perfect_Jewellers_Orb",
    ),
    EndgameIconSpec(
        "soul_core_of_azcapa",
        "temple",
        "Soul Core of Azcapa",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/SoulCores/GreaterSoulCoreWealthRarity.webp",
        "Soul_Core_of_Azcapa",
    ),
    EndgameIconSpec(
        "soul_core_of_citaqualotl",
        "temple",
        "Soul Core of Citaqualotl",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/SoulCores/GreaterSoulCoreElementalResist.webp",
        "Soul_Core_of_Citaqualotl",
    ),
    EndgameIconSpec(
        "soul_core_of_tacati",
        "temple",
        "Soul Core of Tacati",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/SoulCores/GreaterSoulCoreChaos.webp",
        "Soul_Core_of_Tacati",
    ),
    EndgameIconSpec(
        "atziris_acuity",
        "temple",
        "Atziri's Acuity",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/Gloves/Uniques/AtzirisAcuity.webp",
        "Atziris_Acuity",
    ),
    EndgameIconSpec(
        "queens_hunger",
        "temple",
        "The Queen's Hunger",
        "https://web.poecdn.com/image/Art/2DItems/Armours/BodyArmours/TheQueensHunger.png",
        "The_Queens_Hunger",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/BodyArmours/Uniques/AtzirisSplendour.webp",
    ),
    EndgameIconSpec(
        "zerphis_genesis",
        "temple",
        "Zerphi's Genesis",
        "https://cdn.poe2db.tw/image/Art/2DItems/Belts/Uniques/ZerphisGenesis.webp",
        "Zerphis_Genesis",
    ),
    # Conquerors & General (7)
    EndgameIconSpec(
        "divine_orb",
        "conquerors",
        "Divine Orb",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/CurrencyModValues.webp",
        "Divine_Orb",
    ),
    EndgameIconSpec(
        "exalted_orb",
        "conquerors",
        "Exalted Orb",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/CurrencyAddModToRare.webp",
        "Exalted_Orb",
    ),
    EndgameIconSpec(
        "orb_of_chance",
        "conquerors",
        "Orb of Chance",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/CurrencyUpgradeToUnique.webp",
        "Orb_of_Chance",
    ),
    EndgameIconSpec(
        "mirror_of_kalandra",
        "conquerors",
        "Mirror of Kalandra",
        "https://cdn.poe2db.tw/image/Art/2DItems/Currency/CurrencyDuplicate.webp",
        "Mirror_of_Kalandra",
    ),
    EndgameIconSpec(
        "headhunter",
        "conquerors",
        "Headhunter",
        "https://cdn.poe2db.tw/image/Art/2DItems/Belts/Uniques/Headhunter.webp",
        "Headhunter",
    ),
    EndgameIconSpec(
        "astramentis",
        "conquerors",
        "Astramentis",
        "https://cdn.poe2db.tw/image/Art/2DItems/Amulets/Uniques/Astramentis.webp",
        "Astramentis",
    ),
    EndgameIconSpec(
        "temporalis",
        "conquerors",
        "Temporalis",
        "https://cdn.poe2db.tw/image/Art/2DItems/Armours/BodyArmours/Uniques/PilgrimsImage.webp",
        "Temporalis",
    ),
)


def _norm_key(text: str) -> str:
    s = html.unescape(str(text or "")).strip().lower()
    s = _PUNCT_RE.sub("", s)
    return _WS_RE.sub(" ", s)


def _load_local_repo_icon_urls(data_dir: Path) -> dict[str, str]:
    """Extract normalized item-name -> CDN icon URL mappings from local repo JSONs."""
    mapping: dict[str, str] = {}
    base_icons_path = data_dir / "base_icons.json"
    if base_icons_path.is_file():
        payload = json.loads(base_icons_path.read_text(encoding="utf-8"))
        for section in ("uniques", "bases"):
            entries = payload.get(section)
            if isinstance(entries, dict):
                for name, url in entries.items():
                    if isinstance(name, str) and isinstance(url, str) and url.startswith("https://"):
                        mapping.setdefault(_norm_key(name), url)

    for extra_name in ("exchange_items.json", "unique_items.json", "socketables.json"):
        p = data_dir / extra_name
        if not p.is_file():
            continue
        try:
            payload = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        items = payload.get("items") if isinstance(payload, dict) else payload
        if isinstance(items, list):
            for entry in items:
                if isinstance(entry, dict):
                    nm = entry.get("name") or entry.get("text") or entry.get("id")
                    icon = entry.get("icon") or entry.get("image")
                    if isinstance(nm, str) and isinstance(icon, str) and icon:
                        url = icon if icon.startswith("https://") else f"https://web.poecdn.com{icon}"
                        mapping.setdefault(_norm_key(nm), url)
        elif isinstance(items, dict):
            for nm, entry in items.items():
                if isinstance(entry, dict):
                    icon = entry.get("icon") or entry.get("image")
                    if isinstance(nm, str) and isinstance(icon, str) and icon:
                        url = icon if icon.startswith("https://") else f"https://web.poecdn.com{icon}"
                        mapping.setdefault(_norm_key(nm), url)
    return mapping


def _http_get_bytes(url: str, timeout: float = 20.0, retries: int = 3) -> bytes:
    last_err: Exception | None = None
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "image/webp,image/png,image/*,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    data = resp.read()
                    if data:
                        return data
                raise RuntimeError(f"HTTP {resp.status} for {url}")
        except Exception as exc:
            last_err = exc
            if attempt + 1 < retries:
                time.sleep(0.35 * (attempt + 1))
    raise RuntimeError(f"Failed to download {url}: {last_err}")


def _scrape_poe2db_item_icon(slug: str) -> str | None:
    if not slug:
        return None
    page_url = f"{POE2DB_US_BASE}/{slug}"
    try:
        raw_html = _http_get_bytes(page_url, timeout=15.0, retries=2).decode("utf-8", errors="replace")
    except Exception:
        return None
    for match in _IMG_2DITEMS_RE.finditer(raw_html):
        candidate = match.group(0)
        if "/SkillIcons/" not in candidate and "/Effects/" not in candidate:
            return candidate
    return None


def convert_to_rgba_canvas_png(
    raw_bytes: bytes,
    canvas_size: int = CANVAS_SIZE,
) -> tuple[bytes, tuple[int, int]]:
    """Convert raw WebP/PNG bytes into an optimized lossless 64x64 RGBA PNG."""
    with Image.open(io.BytesIO(raw_bytes)) as opened:
        src = opened.convert("RGBA")
        src_w, src_h = src.size
        if src_w <= 0 or src_h <= 0:
            raise ValueError(f"Invalid source image dimensions: {src.size}")

        scale = min(canvas_size / src_w, canvas_size / src_h)
        dst_w = max(1, int(round(src_w * scale)))
        dst_h = max(1, int(round(src_h * scale)))
        resized = src.resize((dst_w, dst_h), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    offset_x = (canvas_size - dst_w) // 2
    offset_y = (canvas_size - dst_h) // 2
    canvas.paste(resized, (offset_x, offset_y), resized)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True, compress_level=9)
    png_bytes = buf.getvalue()

    # Verify round-trip lossless RGBA PNG integrity
    with Image.open(io.BytesIO(png_bytes)) as verify_im:
        verify_im.load()
        if verify_im.format != "PNG":
            raise RuntimeError(f"Expected PNG format, got {verify_im.format}")
        if verify_im.mode != "RGBA":
            raise RuntimeError(f"Expected RGBA mode, got {verify_im.mode}")
        if verify_im.size != (canvas_size, canvas_size):
            raise RuntimeError(f"Expected {(canvas_size, canvas_size)}, got {verify_im.size}")
        if verify_im.getbbox() is None:
            raise RuntimeError("Rendered PNG canvas is completely transparent/empty")

    return png_bytes, (src_w, src_h)


def _fetch_one(
    spec: EndgameIconSpec,
    local_urls: dict[str, str],
    out_dir: Path,
) -> tuple[str, dict[str, Any]]:
    norm = _norm_key(spec.name)
    candidates: list[str] = []

    local_hit = local_urls.get(norm)
    if not local_hit and norm.startswith("the "):
        local_hit = local_urls.get(norm[4:])
    if local_hit:
        candidates.append(local_hit)

    if spec.cdn_url and spec.cdn_url not in candidates:
        candidates.append(spec.cdn_url)

    if spec.poe2db_slug:
        scraped = None
        # Only hit HTML page if direct candidates fail
        raw_bytes: bytes | None = None
        used_url = ""
        for url in candidates:
            try:
                raw_bytes = _http_get_bytes(url)
                used_url = url
                break
            except Exception:
                continue
        if raw_bytes is None:
            scraped = _scrape_poe2db_item_icon(spec.poe2db_slug)
            if scraped:
                try:
                    raw_bytes = _http_get_bytes(scraped)
                    used_url = scraped
                except Exception:
                    raw_bytes = None
        if raw_bytes is None and spec.fallback_cdn_url:
            raw_bytes = _http_get_bytes(spec.fallback_cdn_url)
            used_url = spec.fallback_cdn_url
        if raw_bytes is None:
            raise RuntimeError(f"Could not download icon for {spec.icon_id} ({spec.name})")
    else:
        raw_bytes = _http_get_bytes(candidates[0])
        used_url = candidates[0]

    png_bytes, src_size = convert_to_rgba_canvas_png(raw_bytes, CANVAS_SIZE)
    out_path = out_dir / f"{spec.icon_id}.png"
    out_path.write_bytes(png_bytes)

    meta = {
        "file": out_path.name,
        "name": spec.name,
        "mechanic": spec.mechanic,
        "source_url": used_url,
        "source_size": [src_size[0], src_size[1]],
        "size": [CANVAS_SIZE, CANVAS_SIZE],
        "bytes": len(png_bytes),
        "sha256": hashlib.sha256(png_bytes).hexdigest(),
    }
    return spec.icon_id, meta


def build_endgame_item_icons(out_dir: Path = DEFAULT_OUT_DIR, workers: int = 8) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove any stray .webp files so Windows PyInstaller bundles remain pure PNG
    for stray_webp in out_dir.glob("*.webp"):
        stray_webp.unlink()

    local_urls = _load_local_repo_icon_urls(DATA_DIR)
    results_by_id: dict[str, dict[str, Any]] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        future_map = {
            pool.submit(_fetch_one, spec, local_urls, out_dir): spec
            for spec in ENDGAME_ICON_SPECS
        }
        for fut in concurrent.futures.as_completed(future_map):
            spec = future_map[fut]
            icon_id, meta = fut.result()
            results_by_id[icon_id] = meta
            print(
                f"[OK] {icon_id:30s} ({spec.mechanic:10s}) "
                f"{meta['bytes'] / 1024:5.1f} KB <- {meta['source_url']}"
            )

    ordered_icons = {
        spec.icon_id: results_by_id[spec.icon_id]
        for spec in ENDGAME_ICON_SPECS
    }
    total_png_bytes = sum(entry["bytes"] for entry in ordered_icons.values())

    manifest: dict[str, Any] = {
        "version": 1,
        "canvas_size": [CANVAS_SIZE, CANVAS_SIZE],
        "format": "PNG",
        "mode": "RGBA",
        "count": len(ordered_icons),
        "total_png_bytes": total_png_bytes,
        "icons": ordered_icons,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)

    total_dir_bytes = sum(p.stat().st_size for p in out_dir.iterdir() if p.is_file())
    if total_dir_bytes >= MAX_TOTAL_BYTES:
        raise RuntimeError(
            f"Asset directory {out_dir} exceeds 2.0 MB budget: "
            f"{total_dir_bytes / (1024 * 1024):.2f} MB"
        )

    print(
        f"\nCompleted {len(ordered_icons)} lossless 64x64 RGBA PNG icons in {out_dir} "
        f"(PNGs: {total_png_bytes / 1024:.1f} KB, total with manifest: {total_dir_bytes / 1024:.1f} KB)"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Output directory for 64x64 RGBA PNG icons and manifest.json",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=8,
        help="Concurrent download workers (default: 8)",
    )
    args = parser.parse_args()
    build_endgame_item_icons(out_dir=args.out_dir, workers=args.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())

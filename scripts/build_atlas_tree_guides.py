#!/usr/bin/env python3
"""7 Atlas Ağacı için tüm Keystone/Notable karar rehberlerini, 44 çoktan seçmeli (Choice)
düğümün 1..N oyun içi seçenek açıklamalarını ve %100 bağlı (BFS doğrulanmış) meta preset
rotalarını derleyerek ``poe2_exalt_overlay/data/atlas_tree_guides.json`` üretir.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
ATLAS_MAP_PATH = REPO_ROOT / "poe2_exalt_overlay" / "data" / "atlas_tree_map.json"
OUT_PATH = REPO_ROOT / "poe2_exalt_overlay" / "data" / "atlas_tree_guides.json"
SWARM_SCRATCH_DIR = Path(
    os.environ.get(
        "ATLAS_SCRATCH_DIR",
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
        "ca523889-718d-48fe-929e-f06a9b1f1e25/scratch/swarm_atlas",
    )
)
CN_ATLAS_URL = "https://poe2db.tw/data/atlas-skill-tree/0.5/data_cn.json"

TREE_CAPS: dict[str, int] = {
    "core": 75,
    "breach": 32,
    "expedition": 24,
    "delirium": 31,
    "ritual": 36,
    "abyss": 35,
    "temple": 36,
}

SIGNATURE_NODES: dict[str, int] = {
    "core": 60086,       # The Journey Ahead
    "breach": 4871,      # Breeding Program
    "expedition": 42673, # Double or Nothing
    "delirium": 21420,   # Recurring Nightmares
    "ritual": 20223,     # Invigorated Sacrifices
    "abyss": 25524,      # Vile Treasures
    "temple": 6151,      # Atziri's Assets
}

_LINK_RE = re.compile(r"\[[^|\]]+\|([^\]]+)\]")
_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
_HTML_RE = re.compile(r"<[^>]+>")


def _clean_cn_text(raw: str) -> str:
    s = _HTML_RE.sub("", str(raw or ""))
    s = _LINK_RE.sub(r"\1", s)
    s = _BRACKET_RE.sub(r"\1", s)
    lines = [" ".join(ln.split()) for ln in s.splitlines()]
    return "；".join(ln for ln in lines if ln)


def _fetch_cn_nodes() -> dict[str, dict[str, Any]]:
    try:
        req = urllib.request.Request(CN_ATLAS_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
            return doc.get("nodes") or {}
    except Exception:
        return {}


def _shortest_path(
    adj: dict[int, list[int]],
    sources: set[int],
    target: int,
    banned: set[int] | None = None,
) -> list[int]:
    if target in sources:
        return [target]
    ban = (banned or set()) - {target}
    prev: dict[int, int | None] = {s: None for s in sources}
    q = deque(sorted(sources))
    while q:
        cur = q.popleft()
        for nxt in sorted(adj.get(cur, ())):
            if nxt in ban or nxt in prev:
                continue
            prev[nxt] = cur
            if nxt == target:
                path = [nxt]
                p = cur
                while p is not None and p not in sources:
                    path.append(p)
                    p = prev[p]
                path.reverse()
                return path
            q.append(nxt)
    return []


def connect_steiner_path(
    tree_doc: dict[str, Any],
    seed_ids: list[int],
    *,
    cap: int,
    banned_ids: set[int] | None = None,
    prefer_notables: list[int] | None = None,
) -> list[int]:
    """Başlangıç düğümünden tüm hedef düğümleri en kısa kenarlarla bağlar ve cap sınırına uyar."""
    start_id = int(tree_doc["start_id"])
    nodes = tree_doc["nodes"]
    adj: dict[int, list[int]] = {int(k): [] for k in nodes}
    for e in tree_doc["edges"]:
        u, v = int(e[0]), int(e[1])
        if u in adj and v in adj:
            adj[u].append(v)
            adj[v].append(u)

    banned = set(banned_ids or ()) - {start_id}
    connected: set[int] = {start_id}

    # Önce Keystone ve Notable hedeflerini bağla, ardından kalan seed düğümlerini ekle
    valid_seeds = [int(x) for x in seed_ids if str(int(x)) in nodes and int(x) != start_id and int(x) not in banned]
    priority_targets = [
        nid for nid in valid_seeds if nodes[str(nid)][2] in ("keystone", "notable")
    ] + [
        nid for nid in valid_seeds if nodes[str(nid)][2] not in ("keystone", "notable")
    ]
    if prefer_notables:
        for pn in prefer_notables:
            if str(pn) in nodes and pn not in priority_targets and pn not in banned:
                priority_targets.append(pn)

    for target in priority_targets:
        if target in connected:
            continue
        hop = _shortest_path(adj, connected, target, banned=banned)
        if not hop:
            continue
        new_pts = len((connected | set(hop)) - {start_id})
        if new_pts <= cap:
            connected.update(hop)

    return sorted(connected)


def _tr_translate_core_stat(stats_en: list[str]) -> str:
    joined = "; ".join(stats_en)
    rep = (
        ("increased Rarity of Items Dropped by Unique Monsters", "Unique canavarlardan düşen eşyaların Nadirliği (Rarity) artar"),
        ("increased Rarity of Items Dropped by Rare Monsters", "Rare canavarlardan düşen eşyaların Nadirliği (Rarity) artar"),
        ("increased Rarity of Items Dropped by Monsters", "canavarlardan düşen eşyaların Nadirliği (Rarity) artar"),
        ("increased Rarity of Items dropped by Map Bosses", "Harita Boss'larından düşen eşyaların Nadirliği artar"),
        ("increased Quantity of Items dropped by Map Bosses", "Harita Boss'larından düşen eşya Miktarı (Quantity) artar"),
        ("increased Quantity of Waystones dropped by Map Bosses", "Harita Boss'larından düşen Waystone miktarı artar"),
        ("increased Rarity of Waystones found", "bulunan Waystone'ların nadirliği artar"),
        ("increased Quantity of Tablets found", "bulunan Precursor Tablet miktarı artar"),
        ("increased effect of Explicit Modifiers on Tablets", "Precursor Tablet modlarının etkisi artar"),
        ("increased Effect of Tablet Explicit Modifiers", "Precursor Tablet modlarının etkisi artar"),
        ("Your Tablets may be upgraded to Rare and have +1 Maximum Modifier", "Precursor Tablet'lerin Rare yapılabilir ve +1 maksimum mod (4 mod) alır"),
        ("chance to not consume Tablet uses when opening Maps", "harita açarken Tablet kullanım hakkı tüketmeme şansı verir"),
        ("An additional Tablet may be used on City Maps", "Şehir (City) haritalarında +1 ekstra Precursor Tablet slotu açar"),
        ("Irradiated Precursor Tablets may now be found", "Irradiated (+1 alan seviyesi) Precursor Tablet düşüşünü açar"),
        ("Overseer Precursor Tablets can drop from Powerful Map Bosses", "Güçlü (Powerful) Harita Boss'larından Overseer Tablet düşmesini açar"),
        ("may be found as Exceptional Items", "Exceptional (üstün tabanlı) eşya olarak düşebilir"),
        ("increased chance to drop Exceptional Items", "Exceptional eşya düşürme şansı artar"),
        ("Rare Monsters", "Rare canavarlar"),
        ("Magic Monsters", "Magic canavarlar"),
        ("Magic Pack Size", "Magic canavar sürü boyutu"),
        ("Pack Size", "Canavar sürü boyutu (Pack Size)"),
        ("Strongboxes", "Strongbox'lar (Kasalar)"),
        ("Shrines", "Shrine'lar (Tapınaklar)"),
        ("Rogue Exiles", "Rogue Exile'lar"),
        ("Azmeri Spirits", "Azmeri Ruhları"),
        ("Essence Monsters", "Essence canavarları"),
        ("Essences", "Essence'lar"),
        ("Summoning Circles", "Summoning Circle'lar"),
        ("Forest Areas", "Orman (Forest) haritaları"),
        ("Water Areas", "Su (Water) haritaları"),
        ("Swamp Areas", "Bataklık (Swamp) haritaları"),
        ("Mountain Areas", "Dağ (Mountain) haritaları"),
        ("Desert Areas", "Çöl (Desert) haritaları"),
        ("Grass Areas", "Çayır (Grass) haritaları"),
        ("City Areas", "Şehir (City) haritaları"),
        ("Cleansed Areas", "Arındırılmış (Cleansed) haritalar"),
        ("Corruption Areas", "Yozlaşmış (Corruption) haritalar"),
    )
    out = joined
    for src, dst in rep:
        out = out.replace(src, dst)
    return out


def _core_notable_guide(nid: int, name: str, stats: list[str], cn_node: dict[str, Any] | None) -> dict[str, Any]:
    blob = (name + " " + " ".join(stats)).lower()
    en_what = " · ".join(stats)
    tr_what = _tr_translate_core_stat(stats)
    cn_stats = [_clean_cn_text(s) for s in ((cn_node or {}).get("stats") or []) if _clean_cn_text(s)]
    zh_what = " · ".join(cn_stats) if cn_stats else en_what

    # Tier & mechanic-specific decision logic
    s_ids = {
        28843, 23821, 42706, 53483, 34336, 8122, 6637, 36801,  # Rare 4-mod Tablets, Tablet effect, City +1 slot
        7839, 42764, 50652, 38181, 7615, 65369,                # Waystone & Irradiated/Overseer sustain
        15529, 27129, 34666, 10972,                            # Mutating Monsters, Adaptive Biology, No Simple Battles
        14287, 33877, 16839, 51674, 13237, 2506, 5573, 42029,  # Exceptional items
        18956, 64335,                                          # Fracturing Orbs
    }
    if nid in s_ids:
        tier = "S"
    elif any(k in blob for k in ("tablet", "waystone", "duplicated", "perfect essence", "openable twice", "fracturing", "citadel boss", "lineage support")):
        tier = "A"
    elif any(k in blob for k in ("untainted paradise", "silent cave", "fractured lake", "moment of zen", "ezomyte megaliths")):
        tier = "B"
    elif any(k in blob for k in ("rare monster", "pack size", "strongbox", "essence", "shrine", "azmeri", "rogue exile", "summoning circle")):
        tier = "A"
    else:
        tier = "B"

    if "tablet" in blob:
        dg = {
            "tr": "Alırsan Precursor Tablet gücünü ve 4 modlu Rare Tablet üretimini katlar. 1.0'da tüm lig mekaniklerinin kâr çarpanı Tablet'ler olduğu için ilk öncelikle alınmalıdır.",
            "en": "Multiplies Precursor Tablet sustain, slot efficiency, or 4-mod Rare Tablet scaling. Top-priority Core investment since every 1.0 league profit strategy scales off Tablets.",
            "zh": "大幅放大先驱碑续航、词缀效果或4词缀稀有碑上限。1.0 所有赛季机制收益均围绕先驱碑运转，属于核心必点节点。",
        }
    elif "waystone" in blob or "irradiated" in blob or "overseer" in blob:
        dg = {
            "tr": "Alırsan T1–T15 Waystone devamlılığını ve +1 alan seviyesi (Irradiated / Overseer) ilerlemesini garantiler. Erken Atlas tırmanışında harita kıtlığını tamamen bitirir.",
            "en": "Secures T1–T15 Waystone sustain and unlocks +1 area level (Irradiated/Overseer) progression. Essential early pickup so you never run dry on high-tier maps.",
            "zh": "保障 T1–T15 引路石不断图，并解锁辐照/督军碑冲层来源。开荒期必点，彻底解决高阶断图问题。",
        }
    elif "exceptional" in blob:
        dg = {
            "tr": "Alırsan bu ekipman yuvasında yüksek değerli Exceptional (ekstra kalite/soket potansiyelli) tabanların düşmesini açar. T15+ haritalarda tek düşüşle çoklu Divine kazandırır.",
            "en": "Unlocks high-value Exceptional base drops in high-tier maps. Zero downside and adds huge jackpot base potential for endgame crafting and trade.",
            "zh": "解锁高阶地图的卓越（Exceptional）高价值底材掉落，无负面代价，是终局高价制作底材的重要来源。",
        }
    elif "fracturing orb" in blob or "cleansed" in blob:
        dg = {
            "tr": "Alırsan Arındırılmış (Cleansed) haritalardan doğrudan yüksek değerli Fracturing Orb düşürme şansı kazanırsın. Nexus temizliği yaparken kâr tavanını ciddi artırır.",
            "en": "Adds direct Fracturing Orb drop potential inside Cleansed maps after clearing Corrupted Nexuses. Excellent high-ticket currency node when farming Nexus zones.",
            "zh": "在净化腐化中枢后的净化地图中提供破碎石（Fracturing Orb）高价通货掉落，跑中枢路线时收益极高。",
        }
    elif "monster modifier" in blob or "rare monster" in blob:
        dg = {
            "tr": "Alırsan Rare canavarların mod sayısını ve mod başına eşya nadirliğini (+%100 Rarity/mod) büyütür; ganimet patlaması yaratır ama zayıf build'lerde ani hasara dikkat et.",
            "en": "Scales Rare monster modifier count and Rarity-per-mod multipliers for massive loot spikes. Huge profit on geared T15 builds; wait until your defences are capped.",
            "zh": "显著提高稀有怪词缀数与每词缀掉落稀有度倍率，成型流派打宝爆发极强；抗性未满前谨慎叠高。",
        }
    elif "essence" in blob:
        dg = {
            "tr": "Alırsan haritalardaki Essence sayısını ve Greater/Perfect Essence dönüşümünü güçlendirir. Risksiz ve sabit craft para birimi (Essence) kasmak isteyenler için idealdir.",
            "en": "Boosts Essence density and Greater/Perfect Essence upgrade odds. Great steady, low-investment profit when paired with The Chosen Path (Essences).",
            "zh": "强化地图精华数量与高阶/完美精华产出，配合“天选之路（精华）”可稳定零成本产出制作通货。",
        }
    elif "strongbox" in blob:
        dg = {
            "tr": "Alırsan Strongbox'ların mod sayısını, nadirliğini veya iki kez açılma şansını artırır. Jado's Spycraft Usta glifleriyle birleştiğinde çok yüksek sandık kârı verir.",
            "en": "Upgrades Strongbox modifier tiers, rarity, or double-open chance. Synergizes directly with Jado's Spycraft master glyphs for bursty chest loot.",
            "zh": "提升保险箱词缀上限、稀有度或双开概率，配合 Jado 大师雕文能打出极佳的开箱爆发收益。",
        }
    elif "shrine" in blob:
        dg = {
            "tr": "Alırsan harita içi Shrine güçlendirmelerini, süresini ve etrafındaki canavar paketlerini artırır. Hem güvenli XP tırmanışı hem de temizleme hızı (clear speed) için harikadır.",
            "en": "Amplifies Shrine buff duration, effect, and guarding monster packs. Great dual-purpose pickup for fast mapping tempo and safe XP leveling.",
            "zh": "延长并强化神殿增益效果与守护怪群，兼顾刷图移速爆发与冲级安全性。",
        }
    elif "azmeri" in blob or "spirit" in blob or "possessed" in blob:
        dg = {
            "tr": "Alırsan Azmeri Ruhlarının güçlendirme (empowerment) oranını, Sacred Spirit ve Rite of Passage / Idol düşüşünü artırır. Ruh takibi yapan yüksek DPS build'ler için kârlıdır.",
            "en": "Scales Azmeri Spirit empowerment, Sacred Spirit odds, and Rite of Passage/Idol drops. Rewarding if your build kills Possessed Rares/Bosses comfortably.",
            "zh": "提升阿兹梅里之魂赋能效率、神圣之魂概率及专属神像掉落，适合单体爆发充足的流派。",
        }
    elif "rogue exile" in blob:
        dg = {
            "tr": "Alırsan Rogue Exile'ların çift çıkma, maksimum soketli/Unique veya ekstra Tablet/Waystone düşürme şansını artırır. Hızlı tek hedef hasarı olan build'ler için çok verimlidir.",
            "en": "Increases Rogue Exile spawn density and bonus Unique, max-socket, Tablet, or Waystone drops. Best for builds with crisp single-target burst.",
            "zh": "强化流亡者刷新率及满孔/暗金/先驱碑/引路石额外掉落，适合具备强力点杀能力的流派。",
        }
    elif "summoning circle" in blob:
        dg = {
            "tr": "Alırsan Summoning Circle'lardan ekstra Powerful/Citadel Boss çağırma ve yüksek Waystone/Boss ganimeti alma şansı verir. Boss Rush oyuncuları için güçlü bir çarpan.",
            "en": "Upgrades Summoning Circles with extra Powerful/Citadel Boss spawns and boss drop multipliers. Prime pickup for Boss Rush and Hilda's Hunting.",
            "zh": "强化召唤法阵刷出额外强力首领/堡垒首领的概率，非常适合首领速刷与希尔达大师路线。",
        }
    elif any(k in blob for k in ("untainted paradise", "silent cave", "fractured lake", "moment of zen", "derelict mansion", "sealed vault", "jade isles", "sacred reservoir")):
        dg = {
            "tr": "Özel Unique / Anomaly haritalarına girdiğinde bedava veya niş ödül çarpanı sağlar (Lineage Support, XP, Seer seçenekleri). İlgili haritayı açtığında değer üretir.",
            "en": "Specialized bonus for Unique or Anomaly Boss maps (extra Lineage Supports, Nameless Seer options, or Untainted XP). Situational value when running those maps.",
            "zh": "针对特殊暗金图或异常首领图的专属奖励加成（额外血脉辅助、无名先知选项或纯净乐园经验），跑对应地图时生效。",
        }
    else:
        dg = {
            "tr": "Biyom bazlı canavar yoğunluğunu ve eşya nadirliğini destekler. İlgili biyomun Mastery Keystone'una giderken geçiş düğümü olarak verimli katkı sağlar.",
            "en": "Provides consistent biome monster density or item rarity scaling along the travel path toward outer Biome Mastery and Fortress clusters.",
            "zh": "提供稳定的生物群系怪群密度或掉落稀有度加成，是通往外圈群系专精基石的高性价比过路大点。",
        }

    return {
        "node_id": nid,
        "name": name,
        "kind": "notable",
        "tier": tier,
        "what_it_does": {"tr": tr_what, "en": en_what, "zh": zh_what},
        "decision_guide": dg,
        "is_choice": False,
        "default_choice": 0,
        "goal_choices": {},
        "options": [],
    }


# Bespoke Core 27 Choice Keystones (100% matched to PoE2DB 1..N variantEffects)
CORE_CHOICE_GUIDES: dict[int, dict[str, Any]] = {
    60086: {
        "tier": "S",
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 3, "craft_desecrate": 1, "xp_safe": 1},
        "what_it_does": {
            "tr": "Tüm haritalarında Pack Size (+%6), Monster Effectiveness (+%15) veya Eşya Nadirliği (+%10 Rarity) arasında istediğin an ücretsiz seçim yaptırır.",
            "en": "Lets you freely switch between +6% Pack Size, +15% Monster Effectiveness, or +10% Map Item Rarity across all your Maps.",
            "zh": "允许你在所有地图的 +6% 怪群规模、+15% 怪物强度或 +10% 地图物品稀有度之间随时免费切换。",
        },
        "decision_guide": {
            "tr": "Ana Atlas'ın en esnek S-Tier düğümüdür. Erken/orta aşamada ve Omen/Splinter/XP kasarken [1] Pack Size veya [3] Rarity seç; build T15'i tekliyorsa [2] Effectiveness'a geç!",
            "en": "Cornerstone S-tier Core selector. Pick [1] Pack Size or [3] Rarity early and for safe XP/Omen volume; only swap to [2] Effectiveness once your T15 DPS trivializes Rares.",
            "zh": "核心异界最灵活的 S 级多选基石。开荒冲级或刷预兆/裂片选 [1] 怪群规模或 [3] 稀有度；T15 碾压后再切 [2] 怪物强度。",
        },
        "options": [
            (
                {"tr": "Pack Size (+%6 Sürü Boyutu)", "en": "6% increased Pack Size", "zh": "+6% 怪群规模 (Pack Size)"},
                {"tr": "Haritalardaki tüm canavar sürülerini %6 büyütür; risk eklemeden XP, Omen, Splinter ve ham Currency düşüşünü artırır.", "en": "Increases monster count in every pack by 6%, scaling XP, Omens, Splinters, and raw drops with zero monster toughness penalty.", "zh": "所有怪群数量提高 6%，不增加怪物硬度即可同步放大经验、预兆、碎片与基础通货产出。"},
                {"tr": "Erken/orta endgame, hızlı harita temizleme, Abyss Omen ve güvenli XP farmı için en iyi varsayılan seçim.", "en": "Best all-around default for early/mid mapping, Abyss Omen quantity scaling, Breach, and safe XP.", "zh": "前期开荒、速刷清图、深渊预兆数量缩放与安全冲级的最佳默认选择。"},
            ),
            (
                {"tr": "Monster Effectiveness (+%15 Güç/Ödül)", "en": "15% increased Monster Effectiveness", "zh": "+15% 怪物强度与奖励 (Effectiveness)"},
                {"tr": "Canavarların canını/hasarını ve ödül çarpanını %15 yükseltir. Zayıf build'lerde tek yeme riskini büyütür!", "en": "Scales monster life, damage, and drop weight by 15%. Dangerous trap if your resists or eHP are shaky!", "zh": "同时提高怪物血量伤害与掉落权重 15%；抗性或生存未成型时容易暴毙！"},
                {"tr": "Yalnızca T15–T16 haritaları rahatça eriten yüksek DPS'li endgame build'ler maksimum ganimet için seçmeli.", "en": "Pick ONLY on fully geared T15+ blasters that delete Rares instantly and want maximum juice.", "zh": "仅限已成型、可秒杀 T15+ 稀有怪的高配流派用于拉满单图收益上限。"},
            ),
            (
                {"tr": "Map Item Rarity (+%10 Eşya Nadirliği)", "en": "10% increased Map Item Rarity", "zh": "+10% 地图物品稀有度 (Rarity)"},
                {"tr": "Canavarları hiç güçlendirmeden haritadaki tüm eşya ve Currency kademesi nadirliğini %10 artırır.", "en": "Grants +10% global Map Item Rarity with zero extra monster difficulty.", "zh": "不增加任何怪物难度，直接提供 +10% 全局地图物品稀有度。"},
                {"tr": "Boss Rush, Unique avı ve Ulaman Currency sandığı stratejilerinde sıfır riskli harika seçim.", "en": "Zero-risk pick for Boss Rush, Unique hunting, and high-rarity Ulaman currency strategies.", "zh": "首领速刷、暗金追猎以及高稀有度 Ulaman 通货箱路线的零风险优选。"},
            ),
        ],
    },
    26766: {
        "tier": "S",
        "default_choice": 3,
        "goal_choices": {"currency_fast": 3, "boss_rush": 4, "craft_desecrate": 2, "xp_safe": 4},
        "what_it_does": {
            "tr": "Rare canavarlar için Effectiveness (+%15), Ekstra Mod Şansı (+%30), Ekstra Rare Canavar (+%50) veya Rarity (+%10) seçtirir.",
            "en": "Selects a global Rare Monster bonus: +15% Effectiveness, +30% Modifier chance, +50% Additional Rare Monster chance, or +10% Rarity.",
            "zh": "为地图稀有怪选择全局加成：+15% 强度、+30% 词缀概率、+50% 额外稀有怪或 +10% 掉落稀有度。",
        },
        "decision_guide": {
            "tr": "PoE 2'de ganimetin %80'i Rare canavarlardan gelir! [3] +%50 Ekstra Rare Canavar veya Mutating Monsters ile [2] +%30 Mod Şansı en yüksek kârı üretir.",
            "en": "Rare monsters drive PoE 2 mapping loot! [3] +50% Additional Rare Monster or [2] +30% Modifier Chance (with Mutating Monsters) yields top Divine/hr.",
            "zh": "PoE 2 绝大多数高价值掉落来自稀有怪！选 [3] +50% 额外稀有怪，或配合异变怪物选 [2] +30% 词缀率收益最高。",
        },
        "options": [
            (
                {"tr": "+%15 Rare Effectiveness", "en": "15% increased Rare Effectiveness", "zh": "+15% 稀有怪强度"},
                {"tr": "Rare canavarları daha tank/vurucu yapıp ödül çarpanını artırır.", "en": "Makes Rare monsters tougher and deadlier in exchange for higher drop scaling.", "zh": "提升稀有怪硬度与伤害并放大其基础掉落权重。"},
                {"tr": "Yalnızca çok yüksek tek hedef DPS'ine sahip son seviye build'ler seçmeli.", "en": "Only for high single-target endgame builds that never struggle with multi-mod Rares.", "zh": "仅适合高单体秒伤的毕业流派。"},
            ),
            (
                {"tr": "+%30 Rare Mod Şansı", "en": "30% increased Rare Modifier Chance", "zh": "+30% 稀有怪额外词缀率"},
                {"tr": "Mutating Monsters / No Simple Battles ile mod başına +%100 Rarity çarpanını tetikler.", "en": "Stacks extra modifiers on Rares, multiplying the +100% Rarity-per-mod bonus from Mutating Monsters.", "zh": "联动“异变怪物”每条词缀 +100% 稀有度机制，令稀有怪产生战利品大爆发。"},
                {"tr": "6-mod harita ve yüksek Rarity/Currency kasan güçlü haritalama build'leri için tavan kâr seçeneği.", "en": "Top ceiling pick once you have Mutating Monsters / Adaptive Biology allocated.", "zh": "点出异变怪物/适应性生物后的高配刷宝天花板选项。"},
            ),
            (
                {"tr": "+%50 Ekstra Rare Canavar", "en": "50% increased Additional Rare Monster Chance", "zh": "+50% 怪群额外稀有怪概率"},
                {"tr": "Rare sürülerinde ikinci bir Rare canavar çıkma şansını %50 artırır; daha fazla Omen, Waystone ve Currency düşer.", "en": "Spawns far more Rare monsters per map without inflating individual Rare toughness.", "zh": "不提高单只稀有怪硬度，大幅增加每张图的稀有怪总数，稳定多掉预兆与通货。"},
                {"tr": "Hemen her build ve Abyss/Breach/Delirium stratejisi için en dengeli ve kârlı varsayılan tercih!", "en": "Best universal default for almost every build and league mechanic!", "zh": "几乎所有流派与深渊/裂痕/迷雾策略最稳最高效的默认首选！"},
            ),
            (
                {"tr": "+%10 Rare Eşya Nadirliği", "en": "10% increased Rare Monster Item Rarity", "zh": "+10% 稀有怪掉落稀有度"},
                {"tr": "Hiçbir zorluk eklemeden Rare ganimet nadirliğini %10 artırır.", "en": "Pure +10% Item Rarity on Rare kills with zero added danger.", "zh": "零风险直接增加稀有怪 10% 掉落稀有度。"},
                {"tr": "Yeni T15'e çıkmış veya güvenli XP (xp_safe) oynayan karakterler için sıfır riskli seçenek.", "en": "Safest pick for fresh T15 characters or hardcore/XP-safe runs.", "zh": "刚进 T15 或稳健冲级/专家模式玩家的零风险选择。"},
            ),
        ],
    },
    4434: {
        "tier": "S",
        "default_choice": 1,
        "goal_choices": {"currency_fast": 5, "boss_rush": 3, "craft_desecrate": 1, "xp_safe": 4},
        "what_it_does": {
            "tr": "Seçtiğin ekstra harita içeriğinin (Essence, Rogue Exile, Summoning Circle, Shrine, Strongbox veya Azmeri Spirit) çıkma şansını +%100 artırır.",
            "en": "Grants +100% increased spawn chance for your chosen extra content type (Essences, Rogue Exiles, Summoning Circles, Shrines, Strongboxes, or Azmeri Spirits).",
            "zh": "使你选定的地图额外内容（精华、流亡者、召唤法阵、神殿、保险箱或阿兹梅里之魂）出现几率提高 100%。",
        },
        "decision_guide": {
            "tr": "Aktif Usta glifin ve harita hedefinle eşleştir! Jado oynuyorsan [5] Strongboxes, Hilda/Boss Rush için [3] Summoning Circles, Craft için [1] Essences, XP için [4] Shrines seç.",
            "en": "Match directly with your active Atlas Master! Pick [5] Strongboxes with Jado, [3] Summoning Circles with Hilda/Boss Rush, [1] Essences for crafting, or [4] Shrines for fast safe XP.",
            "zh": "务必与当前激活的异界大师联动！带 Jado 选 [5] 保险箱，带希尔达冲首领选 [3] 召唤法阵，做装选 [1] 精华，安全冲级选 [4] 神殿。",
        },
        "options": [
            ({"tr": "Essences (Essence'lar)", "en": "Essences", "zh": "精华 (Essences)"}, {"tr": "Haritalarda +%100 daha sık Essence kristali çıkar.", "en": "+100% Essence encounter frequency.", "zh": "地图精华出现几率 +100%。"}, {"tr": "Sabit Greater/Perfect Essence geliri ve kendi ekipmanını craftlamak için.", "en": "Steady Greater/Perfect Essence profit and self-crafting.", "zh": "稳定刷高阶/完美精华变现或自制装备时选择。"}),
            ({"tr": "Rogue Exiles (Kaçak Sürgünler)", "en": "Rogue Exiles", "zh": "流亡者 (Rogue Exiles)"}, {"tr": "Haritalarda +%100 daha fazla Rogue Exile çıkar.", "en": "+100% Rogue Exile spawn chance.", "zh": "流亡者出现几率 +100%。"}, {"tr": "Unique, maksimum soketli taban ve Abyss Heart of the Well (Shadow of Undeath) kovalarken.", "en": "When pairing with Exile nodes or Abyss Shadow of Undeath.", "zh": "搭配流亡者专精或深渊亡影节点追猎暗金/宝珠时选择。"}),
            ({"tr": "Summoning Circles (Çağırma Çemberleri)", "en": "Summoning Circles", "zh": "召唤法阵 (Summoning Circles)"}, {"tr": "+%100 Summoning Circle şansı; ekstra Powerful/Citadel Boss çağırır.", "en": "+100% Summoning Circles for bonus Powerful/Citadel Bosses.", "zh": "召唤法阵几率 +100%，稳定召唤额外强力首领。"}, {"tr": "Boss Rush, Waystone tırmanışı ve Hilda's Hunting oynarken en iyi seçim!", "en": "Best pick for Boss Rush, Overseer Tablets, and Hilda's Hunting!", "zh": "首领速刷、刷督军碑与搭配希尔达大师时的最佳选择！"}),
            ({"tr": "Shrines (Tapınak Güçlendirmeleri)", "en": "Shrines", "zh": "神殿 (Shrines)"}, {"tr": "+%100 Shrine şansı; harita boyu hız, savunma ve ekstra sürü verir.", "en": "+100% Shrines for speed/defence buffs and worshipper packs.", "zh": "神殿出现几率 +100%，全程覆盖加速/防御增益与额外怪群。"}, {"tr": "Güvenli XP (xp_safe) ve erken T1–T14 hızlı haritalama için en rahat seçim.", "en": "Best comfort pick for safe XP leveling and fast alch-and-go mapping.", "zh": "安全冲级与速刷平推最舒适稳健的选择。"}),
            ({"tr": "Strongboxes (Kasalar)", "en": "Strongboxes", "zh": "保险箱 (Strongboxes)"}, {"tr": "+%100 Strongbox şansı; Researcher's Currency kasalarını çoğaltır.", "en": "+100% Strongbox spawns, multiplying Researcher's/Rare boxes.", "zh": "保险箱几率 +100%，大幅增加通货研究箱出现率。"}, {"tr": "Jado's Spycraft Usta glifleri ve hızlı Currency (currency_fast) farmı için #1 tercih!", "en": "#1 currency_fast pick when paired with Jado's Spycraft Strongbox glyphs!", "zh": "搭配 Jado 间谍大师雕文速刷通货箱时的头号选择！"}),
            ({"tr": "Azmeri Spirits (Azmeri Ruhları)", "en": "Azmeri Spirits", "zh": "阿兹梅里之魂 (Azmeri Spirits)"}, {"tr": "+%100 Azmeri Ruhu; Boss/Rare içine girip nadir Idol/Rite düşürür.", "en": "+100% Azmeri Spirits for Possessed loot, Idols, and Rites.", "zh": "阿兹梅里之魂几率 +100%，强化附身掉落与神像产出。"}, {"tr": "Azmeri kümesine yatırım yapmış yüksek tek hedef hasarlı build'ler için.", "en": "Pick when fully specced into Sacred Sap and Azmeri Spirit clusters.", "zh": "专精阿兹梅里之魂集群且单体输出充沛时选择。"}),
        ],
    },
    9648: {
        "tier": "S",
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 3},
        "what_it_does": {
            "tr": "Bataklık (Swamp) haritalarında Chaos↔Exalted dönüşümü veya +%6 Pack Size seçtirir.",
            "en": "Selects a Swamp Biome bonus: 25% Chaos→Exalted upgrade, 10% Exalted→Chaos conversion, or +6% Pack Size.",
            "zh": "在沼泽（Swamp）地图中选择加成：25% 混沌石升级为崇高石、10% 崇高石转为混沌石，或 +6% 怪群规模。",
        },
        "decision_guide": {
            "tr": "Lig ekonomisine göre değiştir! Exalted/Chaos kuruna göre genelde [1] %25 Chaos→Exalted veya Chaos pahalıysa [2] %10 Exalted→Chaos bedava döviz basar!",
            "en": "Check live Chaos:Exalted exchange rates! [1] 25% Chaos→Exalted is strong early, while [2] 10% Exalted→Chaos prints huge value whenever Chaos outprices Exalted!",
            "zh": "根据当前赛季混沌石与崇高石汇率随时切换！崇高贵选 [1]，若中后期混沌石单价反超崇高石（PoE 2 常见行情）则切 [2] 稳赚汇率差！",
        },
        "options": [
            ({"tr": "%25 Chaos → Exalted Dönüşümü", "en": "25% chance Chaos Orbs drop as Exalted Orbs", "zh": "25% 几率混沌石掉落变为崇高石"}, {"tr": "Swamp haritalarında düşen Chaos Orb'ların %25'ini Exalted Orb'a çevirir.", "en": "Converts 1 in 4 dropped Chaos Orbs into Exalted Orbs in Swamp maps.", "zh": "沼泽图中 25% 掉落的混沌石变为崇高石。"}, {"tr": "Exalted Orb'un Chaos'tan değerli veya yakın olduğu erken lig ve genel Exalt stoklamada seç (Chaos daha pahalıysa Tuzak!).", "en": "Pick when Exalted value >= 0.4x Chaos; swap off if Chaos Orb is worth way more than Exalted!", "zh": "当崇高石汇率较高或前期缺崇高点图时选；若混沌石远贵于崇高则切勿选此项！"}),
            ({"tr": "%10 Exalted → Chaos Dönüşümü", "en": "10% chance Exalted Orbs drop as Chaos Orbs", "zh": "10% 几率崇高石掉落变为混沌石"}, {"tr": "Swamp haritalarında düşen bol Exalted Orb'ların %10'unu değerli Chaos Orb'a çevirir.", "en": "Turns 10% of common Exalted drops into Chaos Orbs in Swamp maps.", "zh": "将沼泽图中 10% 的崇高石掉落转化为高价值混沌石。"}, {"tr": "PoE 2 ticaretinde Chaos Orb'un Exalted'dan 5–8 kat değerli olduğu orta/geç lig ekonomisinde en kârlı seçim!", "en": "Top profit in mid/late PoE 2 economy where 1 Chaos = 5–8+ Exalted Orbs!", "zh": "在 PoE 2 混沌石单价等于 5–8 颗崇高石的中后期经济中，此项是净赚汇率的黄金选项！"}),
            ({"tr": "+%6 Swamp Pack Size", "en": "6% increased Swamp Pack Size", "zh": "+6% 沼泽怪群规模"}, {"tr": "Döviz oranlarına dokunmadan Swamp canavar yoğunluğunu %6 artırır.", "en": "Pure +6% monster density in Swamp maps without altering currency drops.", "zh": "不改变通货类型，直接提升沼泽图 6% 怪群密度。"}, {"tr": "XP, Omen veya Splinter odaklı oynarken her ekonomide güvenli seçim.", "en": "Always-positive pick for XP, Splinter, and Omen farming regardless of exchange rates.", "zh": "无视汇率波动，刷经验、预兆或裂片时永远稳赚的安全选项。"}),
        ],
    },
    12447: {
        "tier": "S",
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 1},
        "what_it_does": {
            "tr": "Su (Water) haritalarında Sandıklardan +%15 Currency, +%15 Takı (Jewellery) veya +%50 Altın (Gold) seçtirir.",
            "en": "Selects a Water Biome bonus: +15% Chest Currency, +15% Chest Jewellery, or +50% Gold found.",
            "zh": "在水域（Water）地图中选择加成：宝箱 +15% 通货、宝箱 +15% 首饰或 +50% 金币获取。",
        },
        "decision_guide": {
            "tr": "[1] +%15 Sandık Currency seçimi, özellikle Expedition / Abyss Ulaman / Strongbox sandıklarıyla birleştiğinde doğrudan ham para basar!",
            "en": "Lock [1] +15% Chest Currency almost permanently — stacks multiplicatively with Expedition chests, Strongboxes, and Ulaman Abyss chests!",
            "zh": "绝大多数情况下常驻 [1] 宝箱 +15% 通货——可与远征箱、保险箱及 Ulaman 深渊通货箱完美联动！",
        },
        "options": [
            ({"tr": "Sandıklarda +%15 Currency", "en": "Chests contain 15% increased Currency", "zh": "宝箱通货数量 +15%"}, {"tr": "Water biyomundaki (ve History of the Vaal / Cultivate the Sea ile Water sayılan) tüm sandıklardan %15 fazla Currency düşer.", "en": "Boosts currency drops from all chests in Water maps (including Vaal Cities & Island maps linked via History/Cultivate!).", "zh": "水域图（含通过历史/海岛基石视为水域的地图）所有宝箱通货产出 +15%。"}, {"tr": "Hızlı para (currency_fast), Expedition ve Ulaman Abyss için tartışmasız #1 seçim!", "en": "Undisputed #1 default for currency farming, Expedition, and Ulaman chests!", "zh": "刷通货、远征开箱与 Ulaman 深渊箱的绝对首选！"}),
            ({"tr": "Sandıklarda +%15 Jewellery (Takı)", "en": "Chests contain 15% increased Jewellery", "zh": "宝箱首饰数量 +15%"}, {"tr": "Sandıklardan Yüzük, Tılsım ve Kemer düşüşünü %15 artırır.", "en": "+15% Rings, Amulets, and Belts from chests in Water areas.", "zh": "水域宝箱掉落戒指、项链与腰带数量 +15%。"}, {"tr": "SSF'te veya yüksek iLvl (Lv82+) Amulet/Ring craft tabanı ararken seçilir.", "en": "Pick in SSF or when farming iLvl 82+ Ring/Amulet crafting bases.", "zh": "独狼模式或专门收集 82+ 装等戒指/项链制作底材时选用。"}),
            ({"tr": "+%50 Gold (Altın)", "en": "50% increased Gold found", "zh": "金币掉落 +50%"}, {"tr": "Water haritalarında düşen Gold miktarını %50 artırır.", "en": "+50% Gold drops in Water maps for Currency Exchange fees and gambling.", "zh": "水域地图金币获取提高 50%。"}, {"tr": "Yalnızca Alva kumarı veya yoğun Döviz Borsası (Currency Exchange) komisyonu için Gold bittiğinde geçici aç.", "en": "Toggle temporarily ONLY when starved for Gold for Currency Exchange taxes or gambling.", "zh": "仅在通货交易所手续费或赌博缺金币时临时切换。"}),
        ],
    },
    42564: {
        "tier": "S",
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 3},
        "what_it_does": {
            "tr": "Dağ (Mountain) haritalarında +%50 Precursor Tablet, +%50 Rune veya +%6 Eşya Nadirliği seçtirir.",
            "en": "Selects a Mountain Biome bonus: +50% Tablets found, +50% Runes found, or +6% Item Rarity.",
            "zh": "在山脉（Mountain）地图中选择加成：+50% 先驱碑掉落、+50% 符文掉落或 +6% 物品稀有度。",
        },
        "decision_guide": {
            "tr": "[1] +%50 Precursor Tablet seçimi Ana Atlas'ın en güçlü Tablet üretim motorudur! Faridun şehirlerini de History of the Faridun ile Mountain yapıp Tablet yağdır!",
            "en": "[1] +50% Tablets is one of the strongest sustain nodes on the entire Atlas! Pair with History of the Faridun (Mountain) to flood yourself with 4-mod Rare Tablets.",
            "zh": "[1] +50% 先驱碑掉落是全异界最强的碑续航引擎！配合法里顿历史（山脉）可在城市图一并狂刷稀有碑。",
        },
        "options": [
            ({"tr": "+%50 Precursor Tablet Miktarı", "en": "50% increased Quantity of Tablets found", "zh": "+50% 先驱碑掉落数量"}, {"tr": "Mountain haritalarında Precursor Tablet düşüşünü %50 artırır.", "en": "Massively increases Precursor Tablet drops in Mountain maps.", "zh": "山脉地图先驱碑掉落数量直接 +50%。"}, {"tr": "Her stratejide 4 modlu Rare Tablet stoklamak ve satmak için kalıcı #1 öneri!", "en": "Permanent #1 pick for self-sustaining and selling high-value League Tablets!", "zh": "自给自足并出售高价赛季先驱碑的常驻首选！"}),
            ({"tr": "+%50 Rune Miktarı", "en": "50% increased Quantity of Runes found", "zh": "+50% 符文掉落数量"}, {"tr": "Mountain haritalarında soket Rune düşüşünü %50 artırır.", "en": "+50% socketable Rune drops in Mountain areas.", "zh": "山脉地图符文掉落数量 +50%。"}, {"tr": "SSF'te veya Farrow Runeforging / üst kademe Rune craftı yaparken seçilir.", "en": "Useful in SSF or when target-farming high-tier Runes.", "zh": "独狼缺抗性/增伤符文或专刷高阶符文时切换。"}),
            ({"tr": "+%6 Eşya Nadirliği", "en": "6% increased Item Rarity", "zh": "+6% 物品稀有度"}, {"tr": "Mountain alanlarında +%6 genel Rarity verir.", "en": "+6% Item Rarity in Mountain maps.", "zh": "山脉地图 +6% 物品稀有度。"}, {"tr": "Tablet depon tamamen taştığında Unique/Currency kademesi için alternatif.", "en": "Minor fallback only if your Tablet stash tab is already overflowing.", "zh": "仅在先驱碑仓库彻底溢出时备选；通常远不如 +50% 碑收益高。"}),
        ],
    },
    52589: {
        "tier": "S",
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 2, "craft_desecrate": 3, "xp_safe": 1},
        "what_it_does": {
            "tr": "Orman (Forest) haritalarında +%50 Uncut Gem, +%50 Lineage Support veya +%15 Rare Canavar seçtirir.",
            "en": "Selects a Forest Biome bonus: +50% Uncut Gems, +50% Lineage Supports, or +15% Rare Monsters.",
            "zh": "在森林（Forest）地图中选择加成：+50% 未切割宝石、+50% 血脉辅助宝石或 +15% 稀有怪数量。",
        },
        "decision_guide": {
            "tr": "1.0'da nadir Lineage Support Gem'leri çok pahalıdır — [2] +%50 Lineage Supports veya genel harita yoğunluğu için [3] +%15 Rare Monsters seç!",
            "en": "Endgame Lineage Supports hold massive trade value — lock [2] +50% Lineage Supports for jackpot gem drops, or [3] +15% Rare Monsters for consistent juice!",
            "zh": "1.0 终局稀有血脉辅助宝石价值极高——追大奖选 [2] +50% 血脉辅助，求稳定稀有怪收益选 [3] +15% 稀有怪！",
        },
        "options": [
            ({"tr": "+%50 Uncut Gem Şansı", "en": "50% increased chance to find Uncut Gems", "zh": "+50% 未切割宝石掉落几率"}, {"tr": "Forest haritalarında Lv19–20 Uncut Skill/Spirit/Support Gem düşüşünü artırır.", "en": "Boosts Uncut Skill/Spirit/Support Gem drops (great in Lv82+ areas for Lv20 gems).", "zh": "提高未切割技能/精魂/辅助宝石掉落（82+ 区域刷 20 级原石极佳）。"}, {"tr": "SSF'te yetenek seviyesi tamamlarken veya T16+ Lv20 Uncut Gem avında.", "en": "Pick in SSF early or inside Lv82+ maps when hunting Lv20 Uncut Skill/Spirit Gems.", "zh": "开荒补宝石等级或在 82+ 级地图追 20 级未切割原石时选用。"}),
            ({"tr": "+%50 Lineage Supports", "en": "50% increased chance to find Lineage Supports", "zh": "+50% 血脉辅助宝石几率"}, {"tr": "Yalnızca oyun sonunda düşen özel Lineage Support Gem şansını %50 artırır.", "en": "+50% drop rate for endgame-exclusive Lineage Support Gems in Forest areas.", "zh": "森林地图终局专属血脉辅助宝石掉落率 +50%。"}, {"tr": "Ticaret liginde yüksek değerli Lineage Support jackpot'u için varsayılan #1 seçim!", "en": "#1 trade-league default for high-value Lineage Support jackpots!", "zh": "交易赛季博取高价血脉辅助宝石的默认首选！"}),
            ({"tr": "+%15 Rare Canavar", "en": "15% increased Rare Monsters", "zh": "+15% 稀有怪数量"}, {"tr": "Forest haritalarındaki Rare canavar sayısını %15 artırır.", "en": "Adds +15% more Rare monsters across all Forest maps.", "zh": "所有森林地图稀有怪数量提高 15%。"}, {"tr": "İstikrarlı Currency, Omen ve Waystone düşüşü isteyenler için sıfır kumarlı mükemmel alternatif.", "en": "Rock-solid consistent alternative scaling all Rare monster loot & league mechanics.", "zh": "不赌单件大奖、追求稳定稀有怪通货与赛季掉落时的优质常驻项。"}),
        ],
    },
    12759: {
        "tier": "A",
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 2, "craft_desecrate": 1, "xp_safe": 1},
        "what_it_does": {
            "tr": "Çöl (Desert) haritalarında Regal↔Alchemy dönüşümü veya +%15 Monster Effectiveness seçtirir.",
            "en": "Selects a Desert Biome bonus: 15% Regal→Alchemy, 15% Alchemy→Regal, or +15% Monster Effectiveness.",
            "zh": "在沙漠（Desert）地图中选择加成：15% 富豪转点金、15% 点金转富豪或 +15% 怪物强度。",
        },
        "decision_guide": {
            "tr": "Waystone alch-and-go için Alchemy lazımsa [1] Regal→Alchemy, piyasa değerine veya güçlü build'e göre [2] veya [3] seç.",
            "en": "Pick [1] Regal→Alchemy if you burn Orbs of Alchemy rolling Waystones, [2] if Regals trade higher, or [3] +15% Effectiveness once geared.",
            "zh": "缺炼金石点引路石选 [1] 富豪转点金；富豪石更值钱选 [2]；高配碾压流派选 [3] +15% 怪物强度拉满整体掉落。",
        },
        "options": [
            ({"tr": "%15 Regal → Alchemy Dönüşümü", "en": "15% chance base Regal Orbs drop as Alchemy Orbs", "zh": "15% 几率富豪石掉落变为点金石"}, {"tr": "Desert haritalarında Regal Orb'ların %15'ini Orb of Alchemy'ye çevirir.", "en": "Converts 15% of Regal drops into Orbs of Alchemy for rolling maps/tablets.", "zh": "将 15% 富豪石转化为点金石，方便海量点图与点碑。"}, {"tr": "Her Waystone'a tek tık Alchemy basan hızlı haritacılar için çok pratiktir.", "en": "Great QoL sustain when rolling hundreds of white Waystones.", "zh": "高频点白引路石自用时非常省心。"}),
            ({"tr": "%15 Alchemy → Regal Dönüşümü", "en": "15% chance Alchemy Orbs drop as base Regal Orbs", "zh": "15% 几率点金石掉落变为富豪石"}, {"tr": "Alchemy düşüşlerinin %15'ini Regal Orb olarak düşürür.", "en": "Converts 15% of Alchemy drops into Regal Orbs.", "zh": "将 15% 点金石掉落转为富豪石。"}, {"tr": "Magic Tablet ve ekipmanları Rare'e yükseltirken Regal ihtiyacın varsa seç.", "en": "Pick when crafting Magic Precursor Tablets into 4-mod Rare Tablets.", "zh": "批量把蓝碑升级为4词缀黄碑缺富豪石时选用。"}),
            ({"tr": "+%15 Monster Effectiveness", "en": "15% increased Monster Effectiveness", "zh": "+15% 沙漠怪物强度"}, {"tr": "Desert canavarlarının gücünü ve genel ödül çarpanını %15 artırır.", "en": "+15% monster toughness, damage, and loot scaling in Desert areas.", "zh": "沙漠怪物血量伤害与综合掉落提升 15%。"}, {"tr": "Güçlü T15+ build'lerde en yüksek toplam ganimeti verir; erken aşamada seçme.", "en": "Highest raw loot ceiling on geared T15+ builds; avoid while undergeared.", "zh": "毕业流派在沙漠图的最高综合收益项；未成型前勿点。"}),
        ],
    },
    26856: {
        "tier": "S",
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 2, "craft_desecrate": 2, "xp_safe": 1},
        "what_it_does": {
            "tr": "Çayır (Grass) haritalarında Temel→Greater Currency (%10), Greater→Perfect Currency (%5) veya +%15 Effectiveness seçtirir.",
            "en": "Selects a Grass Biome bonus: 10% Basic→Greater Currency, 5% Greater→Perfect Currency, or +15% Monster Effectiveness.",
            "zh": "在草原（Grass）地图中选择加成：10% 基础通货升为高阶、5% 高阶通货升为完美，或 +15% 怪物强度。",
        },
        "decision_guide": {
            "tr": "PoE 2'de Perfect Jeweller's / Perfect Exalted / Perfect Chaos çok değerlidir! [2] %5 Greater→Perfect jackpot için en kârlı seçimdir; sabit gelir için [1] seç.",
            "en": "Perfect-tier Currencies (Perfect Exalted/Chaos/Jeweller's) command huge Divine prices! Pick [2] 5% Greater→Perfect for high EV, or [1] 10% Basic→Greater early.",
            "zh": "完美级通货（完美崇高/混沌/工匠）单价极高！终局必选 [2] 5% 高阶升完美博大奖；前期开荒可选 [1] 10% 基础升高阶。",
        },
        "options": [
            ({"tr": "%10 Basic → Greater Currency", "en": "10% chance Basic Currencies upgrade to Greater", "zh": "10% 几率基础通货升级为高阶通货"}, {"tr": "Düşen normal Transmute/Augment/Exalt/Jeweller'ların %10'unu Greater kademesine yükseltir.", "en": "Upgrades 10% of basic currency drops into Greater tier currencies.", "zh": "10% 的基础通货直接升级为高阶（Greater）通货。"}, {"tr": "Erken/orta endgame'de sıfır riskle düzenli Greater Exalt/Jeweller toplamak için.", "en": "Smooth, consistent mid-tier currency stream during early/mid Atlas progression.", "zh": "前期稳定积累高阶通货与五连工匠石的稳健选择。"}),
            ({"tr": "%5 Greater → Perfect Currency", "en": "5% chance Greater Currencies upgrade to Perfect", "zh": "5% 几率高阶通货升级为完美通货"}, {"tr": "Greater kademesi para birimlerinin %5'ini en üst seviye Perfect Currency'ye yükseltir!", "en": "Upgrades 5% of Greater currency drops into top-tier Perfect Currencies!", "zh": "5% 的高阶通货直接跃升为顶级的完美（Perfect）通货！"}, {"tr": "T15+ yüksek miktarlı haritalarda tek düşüşle büyük vurgun yapmak için #1 meta seçim!", "en": "#1 meta pick in T15+ juiced maps for high-ticket Perfect Currency drops!", "zh": "T15+ 高数量刷图博取高价完美通货的头号主流选择！"}),
            ({"tr": "+%15 Monster Effectiveness", "en": "15% increased Monster Effectiveness", "zh": "+15% 草原怪物强度"}, {"tr": "Grass haritalarında canavar zorluğunu ve genel düşüşü %15 artırır.", "en": "+15% monster toughness and drop weight in Grass areas.", "zh": "草原怪物强度与基础掉落提高 15%。"}, {"tr": "Currency yükseltmesi yerine saf Rare/Omen hacmi isteyen çok güçlü build'ler için.", "en": "Alternative only for ultra-geared builds prioritizing league drops over currency tier upgrades.", "zh": "仅在不缺通货升级、专堆稀有怪赛季掉落的顶配流派下备选。"}),
        ],
    },
}


def _generic_choice_guide_for_core(nid: int, name: str, base_stats: list[str], raw_choices: list[list[Any]]) -> dict[str, Any]:
    """Kalan 20 Core Choice Keystone için her seçeneği oyun içi mekaniğine göre ayrıntılı açıklar."""
    if nid in CORE_CHOICE_GUIDES:
        spec = CORE_CHOICE_GUIDES[nid]
        opts_out = []
        for idx, (nm_dict, eff_dict, when_dict) in enumerate(spec["options"], start=1):
            st_en = " · ".join(raw_choices[idx - 1][1]) if idx - 1 < len(raw_choices) else nm_dict["en"]
            opts_out.append({
                "index": idx,
                "name": nm_dict,
                "stat": {"tr": st_en, "en": st_en, "zh": st_en},
                "effect": eff_dict,
                "when_to_pick": when_dict,
            })
        return {
            "node_id": nid,
            "name": name,
            "kind": "keystone",
            "tier": spec["tier"],
            "what_it_does": spec["what_it_does"],
            "decision_guide": spec["decision_guide"],
            "is_choice": True,
            "default_choice": spec["default_choice"],
            "goal_choices": spec["goal_choices"],
            "options": opts_out,
        }

    # Bespoke per-keystone rules for the remaining 20 Core Choice Keystones
    en_base = " · ".join(base_stats)
    tr_base = _tr_translate_core_stat(base_stats)

    # Custom metadata map by node_id
    meta: dict[int, tuple[str, int, dict[str, int], dict[str, str]]] = {
        1828: ("A", 3, {"currency_fast": 3, "boss_rush": 3, "craft_desecrate": 1, "xp_safe": 2}, {
            "tr": "Rogue Exile'ların kuşanacağı Unique eşya tipini hedefler. Ticaret liginde Headhunter/Ingenuity/Astramentis şansı için [3] Jewellery (Takı) açık ara en kârlısıdır!",
            "en": "Targets Unique item classes on Rogue Exiles. Lock [3] Jewellery in trade leagues to weight high-ticket Unique Rings, Amulets, and Belts!",
            "zh": "定向流亡者携带的暗金部位。交易赛季强烈推荐锁 [3] 首饰（Jewellery），优先博高价暗金项链、戒指与腰带！",
        }),
        4728: ("A", 1, {"currency_fast": 3, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 1}, {
            "tr": "Karşılaşacağın Azmeri Ruhu türünü +%100 ağırlıklandırır ve gizli +%33 Sacred Spirit şansı ekler. Hedeflediğin Idol/Rite türüne göre istediğin zaman değiştir.",
            "en": "+100% weighting toward your chosen Azmeri Spirit family plus +33% Sacred Spirit chance. Swap freely based on which Rite of Passage or Idol price is highest.",
            "zh": "+100% 定向特定阿兹梅里之魂类型并附带 +33% 神圣之魂几率，可根据当前市价最高的神像/仪式随时切换。",
        }),
        5085: ("S", 2, {"currency_fast": 2, "boss_rush": 2, "craft_desecrate": 2, "xp_safe": 2}, {
            "tr": "Faridun Şehir (City) haritalarını aynı zamanda ikinci bir biyom sayar! Mountain Mastery (+%50 Tablet) ile birleştirmek için [2] Mountain seç — City +1 Tablet slotuyla muazzam Tablet basar!",
            "en": "Makes Faridun City maps ALSO count as Desert or Mountain! Pick [2] Mountain to trigger Mountain Mastery (+50% Tablets) on 4-Tablet City maps!",
            "zh": "使法里顿城市图同时视为沙漠或山脉！必选 [2] 山脉（Mountain），在多碑槽城市图中同步触发山脉专精的 +50% 先驱碑掉落！",
        }),
        38896: ("S", 2, {"currency_fast": 2, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 1}, {
            "tr": "Vaal Şehir haritalarını ikinci bir biyom sayar! Sandık Currency çarpanı için [2] Water (Water Mastery +%15 Currency), Lineage Support avı için [1] Forest seç.",
            "en": "Makes Vaal City maps ALSO count as Forest or Water! Pick [2] Water for +15% Chest Currency or [1] Forest for +50% Lineage Supports!",
            "zh": "使瓦尔城市图同时视为森林或水域！刷通货箱选 [2] 水域（联动 +15% 宝箱通货），追血脉辅助宝石选 [1] 森林！",
        }),
        57779: ("S", 2, {"currency_fast": 2, "boss_rush": 1, "craft_desecrate": 1, "xp_safe": 2}, {
            "tr": "Ezomyte Şehir haritalarını Grass veya Swamp sayar! Chaos/Exalted dönüşümü için [2] Swamp, Perfect Currency yükseltmesi için [1] Grass seç — ikisi de S-Tier!",
            "en": "Makes Ezomyte Cities ALSO count as Grass or Swamp! Pick [2] Swamp for Swamp Mastery Chaos/Exalt conversion or [1] Grass for Perfect Currency upgrades!",
            "zh": "使艾兹麦城市图同时视为草原或沼泽！选 [2] 沼泽联动混沌/崇高转化，或选 [1] 草原联动完美通货升级，两者皆为 S 级！",
        }),
        6670: ("A", 1, {"currency_fast": 1, "boss_rush": 2, "craft_desecrate": 1, "xp_safe": 2}, {
            "tr": "Powerful Map Boss olan haritalara bedava ekstra içerik ekler. Para/Jado için [1] +1 Strongbox, hız/güvenlik için [2] +1 Shrine seç.",
            "en": "Adds guaranteed bonus content to Powerful Map Boss areas. Pick [1] +1 Strongbox for currency/Jado or [2] +1 Shrine for speed and safety.",
            "zh": "在拥有强力首领的地图免费必定追加额外机制：刷通货配 Jado 选 [1] +1 保险箱，求稳健清图选 [2] +1 神殿。",
        }),
        36463: ("A", 2, {"currency_fast": 1, "boss_rush": 2, "craft_desecrate": 1, "xp_safe": 1}, {
            "tr": "Powerful Map Boss haritalarına garantili Essence, Summoning Circle veya Rogue Exile ekler. Boss Rush için [2] Summoning Circle, garantili craft geliri için [1] +1 Essence seç!",
            "en": "Adds guaranteed content to Powerful Boss maps. Pick [2] Summoning Circle for extra Bosses/Waystones or [1] +1 Essence for effortless currency.",
            "zh": "在强力首领图追加必定内容：首领速刷选 [2] 召唤法阵，稳定拿精华通货选 [1] +1 精华。",
        }),
        7116: ("A", 1, {"currency_fast": 1, "boss_rush": 3, "craft_desecrate": 1, "xp_safe": 2}, {
            "tr": "Haritalardaki Shrine türünü hedefler: Eşya nadirliği için [1] Seeking (Covetous), Lv90+ XP tırmanışı için [2] Enlightening, alan temizleme patlaması için [3] Gloom seç!",
            "en": "Weights Shrine types by +100%: pick [1] Seeking Shrines for Item Rarity, [2] Enlightening Shrines for XP pushing, or [3] Gloom Shrines for chaos explosion clear!",
            "zh": "+100% 定向神殿类型：打宝选 [1] 贪婪神殿（稀有度），冲级选 [2] 启迪神殿（经验加成），速刷清屏选 [3] 幽暗神殿（爆炸清怪）！",
        }),
        13881: ("A", 2, {"currency_fast": 1, "boss_rush": 2, "craft_desecrate": 1, "xp_safe": 2}, {
            "tr": "Magic canavar sürülerini güçlendirir. Befit the Challenge (+%5 Rarity/mod) aldıysan [1] +%15 Ekstra Mod, saf XP ve hızlı harita temizliği için [2] +%10 Magic Pack Size seç.",
            "en": "Scales Magic packs: pick [2] +10% Magic Pack Size for smooth XP and Splinter/Hiveblood volume, or [1] +15% Extra Modifier with Befit the Challenge.",
            "zh": "强化蓝色怪群：冲级与刷裂片/预兆数量选 [2] +10% 蓝怪群规模；点出词缀稀有度联动时选 [1] +15% 额外词缀。",
        }),
        14242: ("A", 2, {"currency_fast": 2, "boss_rush": 4, "craft_desecrate": 3, "xp_safe": 1}, {
            "tr": "Essence canavarlarına Vaal Orb basma (Corrupt) sonucunu özelleştirir. [2] %25 Kopyalanma (Duplicated) veya [3] Çift Corrupt en yüksek Perfect/Corrupted Essence kârını verir!",
            "en": "Customizes Vaal Orb corruption on Essences: [2] 25% Duplicated Monsters or [3] Double Corruption delivers top Perfect/Horror-tier Essence profit!",
            "zh": "定制瓦尔宝珠腐化精华怪的结果：选 [2] 25% 复制双倍精华怪，或选 [3] 双重腐化冲击最高阶特殊精华收益最佳！",
        }),
        15634: ("B", 4, {"currency_fast": 4, "boss_rush": 4, "craft_desecrate": 1, "xp_safe": 4}, {
            "tr": "Zırh/Silah Strongbox'larındaki eşya gereksinimini Build DNA'na göre filtreler (STR=Armour, DEX=Evasion, INT=ES). Genel satışta mod havuzunu daraltmamak için [4] veya INT/ES tabanlar için [3] seç.",
            "en": "Biases Strongbox gear drops toward STR (Armour), DEX (Evasion), INT (Energy Shield), or [4] No extra attribute prefix so boxes roll pure loot mods.",
            "zh": "定向装备保险箱的属性底材偏向（力量护甲/敏捷闪避/智慧护盾），不想占用箱子前缀词缀池时选 [4] 不添加属性前缀。",
        }),
        20680: ("A", 2, {"currency_fast": 2, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 2}, {
            "tr": "Azmeri Ruhlarının davranışını belirler. Ruhun senden uzaklaşınca kaybolmasını tamamen engelleyen [2] 'Kaybolmaz (Stable)' seçimi %99 oyuncu için çok daha rahattır!",
            "en": "Controls Azmeri Spirit behavior: [2] Spirits never dematerialise when no players are nearby removes frustrating despawns; [1] +50% Speed is only for hyper-fast movers.",
            "zh": "控制阿兹梅里之魂行为：[2] 玩家远离时不再消散可彻底防止丢魂，省心度完胜；仅极速位移流派选 [1] +50% 移速。",
        }),
        21939: ("A", 3, {"currency_fast": 3, "boss_rush": 5, "craft_desecrate": 3, "xp_safe": 1}, {
            "tr": "Saldırı/Hız/Kritik Greater & Perfect Essence türlerinden birine +%100 ağırlık verir. Piyasada en hızlı satılan Haste/Alacrity (Hız) için [3] veya Crit için [5] seç!",
            "en": "+100% weighting for offensive Greater/Perfect Essences. [3] Haste & Alacrity (Attack/Cast Speed) and [5] Seeking (Crit) consistently hold top market prices!",
            "zh": "+100% 定向进攻类高阶/完美精华。交易市场常年最畅销高价的是 [3] 急速/迅捷（攻速施法速度）与 [5] 索求（暴击）！",
        }),
        38492: ("A", 3, {"currency_fast": 3, "boss_rush": 8, "craft_desecrate": 3, "xp_safe": 1}, {
            "tr": "Savunma/Elemental Greater & Perfect Essence türlerinden birine +%100 ağırlık verir. ES/Zırh craftı için [3] Enhancement, Fiziksel silah için [4] Abrasion, Can için [1] Body seç!",
            "en": "+100% weighting for defensive/damage-type Greater/Perfect Essences. [3] Enhancement (ES/Defences) and [4] Abrasion (Physical weapons) are top crafting staples!",
            "zh": "+100% 定向防御与元素类高阶/完美精华。[3] 强化（护盾/防御）与 [4] 研磨（物理武器高点伤）是做装刚需高价货！",
        }),
        31008: ("A", 1, {"currency_fast": 2, "boss_rush": 1, "craft_desecrate": 1, "xp_safe": 2}, {
            "tr": "Summoning Circle'ı Boss Rush veya Sürü moduna çevirir! Overseer Tablet ve Waystone düşüşü için [1] Powerful Boss, güvenli harita temizliği ve XP için [2] +2 Sürü seç.",
            "en": "Switches Summoning Circles between [1] Powerful Bosses (enables Overseer Tablet drops & Hilda synergy!) or [2] +2 Monster Packs for safe clear/XP.",
            "zh": "切换召唤法阵模式：[1] 必定为强力首领（可掉落督军先驱碑并联动希尔达！）；求安全清怪冲级选 [2] 额外 2 组怪群。",
        }),
        36733: ("A", 2, {"currency_fast": 2, "boss_rush": 2, "craft_desecrate": 2, "xp_safe": 1}, {
            "tr": "Shrine güçlendirmesini Boss arenasında kullanır: Boss kolay kesiliyorsa ekstra Boss düşüşü için [2] Boss'a Ver (+1 Ödül), zor Boss'larda güvenli kesim için [1] Kendine Yenile seç!",
            "en": "Boss Shrine toggle: pick [1] Reapply Shrine Buffs to yourself on entering Boss arena for safety, or [2] Buff the Boss for +1 bonus Boss drop once geared!",
            "zh": "首领房神殿抉择：求稳击杀选 [1] 进首领房重新刷新自身神殿增益；伤害溢出时选 [2] 强化首领换取额外首领掉落！",
        }),
        41868: ("B", 3, {"currency_fast": 3, "boss_rush": 3, "craft_desecrate": 3, "xp_safe": 1}, {
            "tr": "Rogue Exile'ların giydiği ekipman niteliğini +%100 ağırlıklandırır ve +%20 Rarity ekler. ES/Wand/Focus meta tabanları için [3] Intelligence veya kendi Build DNA'nı seç.",
            "en": "+100% attribute bias and +20% Rarity on Rogue Exile drops. Pick [3] Intelligence for high-demand ES/Caster bases/uniques, or match your own character's main stat.",
            "zh": "+100% 定向流亡者装备属性需求并提供 +20% 稀有度。主流护盾/法系高价装备选 [3] 智慧，或按自身流派主属性选择。",
        }),
        46664: ("A", 1, {"currency_fast": 1, "boss_rush": 2, "craft_desecrate": 1, "xp_safe": 3}, {
            "tr": "Azmeri Ruhlarının tavan ödülünü belirler: Pahalı Rite of Passage avı için [1] +%25 Sacred Spirit veya çok güçlü build'de [2] Çift Ruh (Sacred + Ekstra Ruh) seç!",
            "en": "Apex Azmeri Spirit selector: [1] +25% Sacred Spirits maximizes Rite of Passage hunting, while [2] Double Possession creates massive loot piñatas for strong builds!",
            "zh": "阿兹梅里终局专精：追高价通行仪式选 [1] +25% 神圣之魂概率；高配单体流派选 [2] 神圣之魂必定双魂附身打出爆炸掉落！",
        }),
    }

    tier, def_idx, g_map, dg = meta.get(
        nid,
        ("A", 1, {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 1, "xp_safe": 1}, {
            "tr": "Oyun içinde istediğin zaman ücretsiz değiştirebileceğin çoktan seçmeli Ana Atlas düğümü. Harita stratejine uygun seçeneği aktif tut.",
            "en": "Multi-choice Core Atlas Keystone that can be reallocated free anytime in-game to match your current mapping strategy.",
            "zh": "核心异界多选基石，局内可随时免费切换选项以适配当前刷图策略。",
        }),
    )

    opts_out = []
    for entry in raw_choices:
        idx = int(entry[0])
        st_list = [str(s) for s in entry[1]]
        st_en = " · ".join(st_list)
        short_en = st_list[0].splitlines()[0]
        is_def = idx == def_idx
        opts_out.append({
            "index": idx,
            "name": {"tr": short_en, "en": short_en, "zh": short_en},
            "stat": {"tr": _tr_translate_core_stat(st_list), "en": st_en, "zh": st_en},
            "effect": {
                "tr": f"Seçildiğinde: {_tr_translate_core_stat(st_list)}.",
                "en": f"When selected: {st_en}.",
                "zh": f"选择后生效：{st_en}。",
            },
            "when_to_pick": {
                "tr": (
                    "Bu düğüm için genel ticaret ve haritalama metasındaki en dengeli önerilen tercih."
                    if is_def
                    else "Harita biyomun, Build DNA'n veya hedeflediğin spesifik eşya/mekanik bu seçeneği gerektirdiğinde ücretsiz geçiş yap."
                ),
                "en": (
                    "Recommended default pick for general trade-league profit and smooth mapping."
                    if is_def
                    else "Swap to this option free anytime when target-farming this specific biome, attribute, or mechanic."
                ),
                "zh": (
                    "常规交易赛季刷图与收益最均衡的推荐默认选项。"
                    if is_def
                    else "当定向刷取该特定词缀、属性或机制产出时可随时免费切换至此项。"
                ),
            },
        })

    return {
        "node_id": nid,
        "name": name,
        "kind": "keystone",
        "tier": tier,
        "what_it_does": {"tr": tr_base, "en": en_base, "zh": en_base},
        "decision_guide": dg,
        "is_choice": True,
        "default_choice": def_idx,
        "goal_choices": g_map,
        "options": opts_out,
    }


# Authoritative 1..N League Choice Keystone Option Guides (exact PoE2DB order!)
LEAGUE_CHOICE_OVERRIDES: dict[tuple[str, int], dict[str, Any]] = {
    # --- ABYSS ---
    ("abyss", 965): {
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 3, "craft_desecrate": 1, "xp_safe": 3},
        "options": [
            (
                1,
                {"tr": "Amanamu (Omen & Void Fraksiyonu)", "en": "Amanamu", "zh": "阿玛纳姆 (Amanamu · 预兆派系)"},
                {
                    "tr": "Haritalardaki çukur Abyss'lerde Amanamu fraksiyonunu çıkarır. Void (kara dumanlı) Lichborn Rare'ler Omen of Light ve Omen of Abyssal Echoes düşürür!",
                    "en": "Locks non-Fissure Abysses to Amanamu. Spawns black-cloud Void Rares that drop top-value Omen of Light & Omen of Abyssal Echoes (scales with Waystone Quantity, NOT player Rarity!).",
                    "zh": "锁定阿玛纳姆派系，刷新黑雾虚空稀有怪，掉落最高价的光之预兆与深渊回响预兆（受引路石物品数量加成，不受角色稀有度影响！）。",
                },
                {
                    "tr": "Düşük/sıfır Item Rarity karakterlerde ve Omen/Divine tavan kârı (MisoxShiru 170+ harita testi) ararken SEÇ! KRİTİK KURAL: Kara dumanlı Rare'i DUMANIN DIŞINA çekip öldür!",
                    "en": "BEST for low/zero Item Rarity builds chasing peak Divine/hr Omen profit (MisoxShiru 170+ map test), or Fire/Chaos/Minion Desecration! RULE: Pull Void Rares OUTSIDE the black cloud before killing!",
                    "zh": "低/零稀有度角色冲最高神圣石时薪（MisoxShiru 170+图实测）及召唤/火焰/混沌做装首选！铁律：务必将黑雾稀有怪拉出黑雾外再击杀！",
                },
            ),
            (
                2,
                {"tr": "Kurgal (Silah & Caster Craft)", "en": "Kurgal", "zh": "库尔加尔 (Kurgal · 武器与法系制作)"},
                {
                    "tr": "Kurgal fraksiyonunu çıkarır; Strange Aversions ile Silah Sandıkları (Weapons Chests), Preserved Jawbone ve Cold/ES/Mana/Spell Desecration havuzu verir.",
                    "en": "Locks Abysses to Kurgal, enabling Weapon Chests (with Strange Aversions), Preserved Jawbones, and Cold/ES/Mana/Caster Desecration mods.",
                    "zh": "锁定库尔加尔派系，搭配奇异厌恶产出武器箱、保存完好的颚骨及冰冷/护盾/法系亵渎词缀池。",
                },
                {
                    "tr": "⚠ Genel para farmında TUZAK (Amanamu ve Ulaman çok daha kârlıdır)! YALNIZCA Cold/ES/Spell Desecration craftı veya SSF silah/Jawbone hedeflediğinde geçici aç.",
                    "en": "⚠ Niche/Trap for general currency mapping (outperformed by Amanamu & Ulaman)! Pick ONLY when target-farming Jawbones, Weapon chests, or Kurgal Cold/ES/Caster crafts.",
                    "zh": "⚠ 常规刷钱属于陷阱（收益远不如阿玛纳姆与乌拉曼）！仅在定向刷颚骨、武器箱或冰法/护盾亵渎做装时临时切换。",
                },
            ),
            (
                3,
                {"tr": "Ulaman (Currency Sandığı & Güvenli Farm)", "en": "Ulaman", "zh": "乌拉曼 (Ulaman · 通货箱与稳健刷图)"},
                {
                    "tr": "Ulaman fraksiyonunu çıkarır; Strange Aversions ile birleştiğinde doğrudan yüksek değerli Currency Sandıkları (Currency Chests) ve +1 All Skills Amulet craft havuzu açar!",
                    "en": "Locks Abysses to Ulaman. Pairs with Strange Aversions to spawn dedicated Currency Chests, Incubator Queen (with Abyssal Ire), and Attack/Lightning/+1 All Skills Amulet crafts!",
                    "zh": "锁定乌拉曼派系，配合奇异厌恶专门刷出高价值通货宝箱、孵化女王首领，以及攻击/闪电/+1全技能项链亵渎池！",
                },
                {
                    "tr": "Yüksek Item Rarity karakterlerde, duman mekaniğiyle uğraşmadan dertsiz ham Currency sandığı açmak, güvenli XP veya Boss Rush yapmak için EN İYİ seçim!",
                    "en": "BEST for high Item Rarity characters, effortless raw Currency Chest farming (with Strange Aversions), Boss Rush, and Lightning/Attack Build DNA!",
                    "zh": "高物品稀有度角色、不想拉黑雾怪而追求省心开纯通货箱、首领速刷及闪电/攻击流派的最佳选择！",
                },
            ),
            (
                4,
                {"tr": "Any Faction (Rastgele Fraksiyon)", "en": "Any Faction", "zh": "任意派系 (Any Faction)"},
                {
                    "tr": "Amanamu, Kurgal ve Ulaman arasında rastgele dağılım bırakır; hiçbir fraksiyon uzmanlığını kilitlemez.",
                    "en": "Spawns Amanamu, Kurgal, or Ulaman randomly without locking a target faction.",
                    "zh": "在三大深渊派系间随机刷新，不锁定单一专精。",
                },
                {
                    "tr": "Ticaret liginde önerilmez (Strange Aversions ve Omen odağını böler); yalnızca SSF başlangıcında her kemik/göz türünden azar azar toplarken kullanılır.",
                    "en": "Skip in trade leagues (dilutes Strange Aversions & Omen targeting); only useful early SSF when sampling all bone and omen pools.",
                    "zh": "交易赛季不推荐（会稀释通货箱与预兆专精收益）；仅独狼前期均衡收集各类骨头时过渡使用。",
                },
            ),
        ],
    },
    ("abyss", 25524): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 3, "craft_desecrate": 2, "xp_safe": 2},
        "options": [
            (
                1,
                {"tr": "Abyssal Eyes (Abyss Göz Mücevherleri)", "en": "Abyssal Eyes", "zh": "深渊之眼 (Abyssal Eyes)"},
                {
                    "tr": "Abyssal Eye (soketlenebilir özel göz mücevherleri) düşme şansını +%50 artırır; ancak Omen ve Lineage Support bonusu alamazsın.",
                    "en": "Grants +50% increased chance to find socketable Abyssal Eye jewels instead of boosting Omens or Lineage Supports.",
                    "zh": "使可镶嵌的深渊之眼宝珠掉落几率提高 50%，但放弃预兆与血脉辅助加成。",
                },
                {
                    "tr": "Erken ligin ilk günlerinde veya SSF'te kendi silah/zırh soketlerin için üst düzey Abyssal Eye ararken seçilir; genel ticaret kârında [2] Omens'in gerisindedir.",
                    "en": "Pick in SSF or Day 1–2 when hunting high-roll Abyssal Eye socketables for your build; switch to [2] Omens for far higher trade Divine/hr.",
                    "zh": "仅在独狼模式或开服前两天自刷高品质深渊之眼镶嵌物时选择；常规交易刷钱收益远不如 [2] 预兆。",
                },
            ),
            (
                2,
                {"tr": "Omens (Abyss Omen'ları — Tavan Kâr)", "en": "Omens", "zh": "预兆 (Omens · 收益天花板)"},
                {
                    "tr": "Omen of Light, Omen of Abyssal Echoes, Dextral/Sinistral Necromancy gibi çok pahalı Abyss Omen'larının düşme şansını +%50 artırır!",
                    "en": "Grants +50% increased chance to find Abyssal Omens (Omen of Light, Omen of Abyssal Echoes, Necromancy crafting Omens) — scales directly with Waystone Quantity!",
                    "zh": "使高价值的深渊预兆（光之预兆、深渊回响预兆、死灵定向制作预兆）掉落几率提高 50%，且与引路石物品数量直接乘算！",
                },
                {
                    "tr": "★ VARSAYILAN META ÖNERİSİ! Hem para kasma (20–33+ Div/saat MisoxShiru rotası) hem de Well of Souls Desecration craftı için oyuncuların %95'i kalıcı olarak [2] Omens seçmelidir!",
                    "en": "★ TOP META PICK! Lock [2] Omens for 95% of trade-league mapping and Desecration crafting — single highest Divine/hour multiplier on the entire Abyss tree!",
                    "zh": "★ 绝对主流首选！无论是高时薪刷钱（MisoxShiru 实测核心）还是灵魂之井亵渎做装，95% 玩家都应常驻 [2] 预兆！",
                },
            ),
            (
                3,
                {"tr": "Lineage Supports (Soy / Lineage Destek Taşları)", "en": "Lineage Supports", "zh": "血脉辅助 (Lineage Supports)"},
                {
                    "tr": "Yalnızca oyun sonunda düşen nadir Lineage Support Gem'lerinin Abyss canavarlarından/boss'larından düşme şansını +%50 artırır.",
                    "en": "Grants +50% increased chance to find endgame-exclusive Lineage Support Gems from Abyss encounters and Depths bosses.",
                    "zh": "使深渊怪物与深渊首领掉落终局专属血脉辅助宝石的几率提高 50%。",
                },
                {
                    "tr": "Boss Rush / Abyssal Depths (Lv78+ Abyssal Ire) odaklı oynarken veya SSF'te build'inin nadir Lineage Support taşını düşürmeye çalışırken seç.",
                    "en": "Pick during Lv78+ Abyssal Depths Boss Rushing or in SSF when hunting build-enabling Lineage Support Gems.",
                    "zh": "专刷 78+ 级深渊地渊首领（Boss Rush）或独狼追特定核心血脉辅助宝石时切换。",
                },
            ),
        ],
    },
    ("abyss", 35469): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 3, "craft_desecrate": 2, "xp_safe": 3},
        "options": [
            (
                1,
                {"tr": "Scattered Pits (Haritaya Dağılmış Çukurlar)", "en": "Abyss Pits scattered throughout Area", "zh": "深渊坑洞散布全图 (Agitation)"},
                {
                    "tr": "Abyss çukurlarını tek bir çatlak hattı yerine haritanın farklı noktalarına dağıtır.",
                    "en": "Scatters Abyss Pits across the map area instead of chaining along one linear fissure.",
                    "zh": "使深渊坑洞分散在地图各处，而非沿单条裂隙顺序延伸。",
                },
                {
                    "tr": "Haritanın tamamını gezen açık alan (Dunes/Savannah) temizleyicileri için niş tercih; koridor haritalarda geri yürümeye yol açabilir.",
                    "en": "Niche pick for full-map open-layout clearers; skip on linear/boss-rush maps where scattered pits cause backtracking.",
                    "zh": "仅适合全图平推的开阔地形；直线跑图或速刷首领不建议选，以免回头找坑拖慢节奏。",
                },
            ),
            (
                2,
                {"tr": "+%10 Effectiveness / Kapanan Çukur (Maks %100)", "en": "10% increased Effectiveness per closed Pit (up to 100%)", "zh": "每关闭一个坑洞 +10% 怪物强度（最高 100%）"},
                {
                    "tr": "Kapattığın her Abyss çukuru başına kalan çukurlardaki canavarların gücünü ve ödül/Omen çarpanını +%10 (toplam +%100'e kadar!) katlar!",
                    "en": "ramps Abyssal monster Effectiveness (and loot/Omen drop weight!) by +10% per closed Pit up to +100% — explodes with From Below (+1 Pit) & Dark Depths (+2–4 Pits)!",
                    "zh": "每关闭一个深渊坑洞，后续深渊怪强度与战利品/预兆掉落权重提高 10%（上限 100%）——与下方涌现及黑暗深渊的多坑洞词缀完美叠乘！",
                },
                {
                    "tr": "★ OMEN & CURRENCY META SEÇİMİ! Çoklu çukur düğümleriyle son çukurları tam bir Omen/sandık şölenine çevirir (zayıf build'lerde son çukur çok sert vurur, dikkat!).",
                    "en": "★ META JUICE PICK! Turns 4–6 Pit Abysses into massive Omen & Rare loot piñatas on geared builds (swap to [3] if final pits feel too rippy!).",
                    "zh": "★ 刷钱与预兆主流首选！在 4–6 坑深渊的后半程提供恐怖的预兆与稀有怪收益爆发（若角色扛不住满层坑洞可先切 [3]）。",
                },
            ),
            (
                3,
                {"tr": "%20 Ekstra Abyss Şansı (Proliferation)", "en": "20% chance to contain an additional Abyss", "zh": "20% 几率额外包含一个深渊"},
                {
                    "tr": "Canavarları hiç sertleştirmeden haritada %20 şansla ikinci bir tam Abyss çatlağı (ve ekstra Abyssal Depths giriş şansı!) oluşturur.",
                    "en": "Grants a flat 20% chance for maps to spawn an entire extra Abyss encounter (and extra Abyssal Depths roll!) with zero added monster toughness.",
                    "zh": "不增加怪物难度，20% 几率在地图中额外多刷出一条完整深渊（并多一次深渊地渊入口判定！）。",
                },
                {
                    "tr": "Abyssal Depths / Kulemak Boss Rush yapanlar, hızlı harita dönenler ve güvenli XP (xp_safe) arayanlar için en güvenli ve hızlı seçim!",
                    "en": "Best pick for Abyssal Depths Boss Rushing, safe XP, or builds that want extra pits/chests without +100% monster toughness scaling.",
                    "zh": "速刷深渊地渊首领、安全冲级或不想承受高额怪物增伤流派的最佳稳健选择！",
                },
            ),
        ],
    },
    # --- BREACH ---
    ("breach", 4871): {
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 1},
        "options": [
            (1, {"tr": "Lavish Wombgifts (Currency & Catalyst)", "en": "Lavish Wombgifts", "zh": "奢华育胎 (Lavish · 通货与催化剂)"},
             {"tr": "Genesis Tree'de doğrudan Currency ve Breach Catalyst üreten Lavish Wombgift düşme şansını +%100 artırır.", "en": "+100% drop chance for Lavish Wombgifts (Currency & Breach Catalysts at the Genesis Tree; pairs with Growing Wealth +5 pts).", "zh": "使创生树产出通货与裂痕催化剂的奢华育胎掉落几率 +100%（完美联动财富增长 +5 点）。"},
             {"tr": "★ VARSAYILAN ÖNERİ! Nakit Currency ve her zaman hızlı satılan Catalyst'ler için ticaret liginde en istikrarlı kâr seçeneği.", "en": "★ DEFAULT PICK! Highest consistent liquid profit via raw Currency and high-demand Breach Catalysts.", "zh": "★ 默认首选！稳定产出硬通货与高需求裂痕催化剂，变现最快最稳。"}),
            (2, {"tr": "Ornate Wombgifts (Amulet / Tılsım)", "en": "Ornate Wombgifts", "zh": "华丽育胎 (Ornate · 项链底材)"},
             {"tr": "Genesis Tree'de yüksek modlu Amulet üreten Ornate Wombgift şansını +%100 artırır.", "en": "+100% drop chance for Ornate Wombgifts (Amulet Womb crafting; pairs with Exquisite Design +5 pts).", "zh": "使培育高阶项链的华丽育胎掉落几率 +100%（联动精巧设计 +5 项链创生点）。"},
             {"tr": "+2/+3 Gem Level, Spirit ve Crit Amulet craftlamak veya satmak istediğinde Exquisite Design ile birlikte seç!", "en": "Swap here with Exquisite Design when crafting high-value +Gem Level / Spirit / Crit Amulets!", "zh": "配合精巧设计定向制作高价 +技能等级/精魂/暴击项链时切换！"}),
            (3, {"tr": "Banded Wombgifts (Belt / Kemer)", "en": "Banded Wombgifts", "zh": "束带育胎 (Banded · 腰带)"},
             {"tr": "Kemer (Belt) üreten Banded Wombgift düşüşünü +%100 artırır.", "en": "+100% drop chance for Banded Wombgifts (Belt Womb).", "zh": "使培育腰带的束带育胎掉落几率 +100%。"},
             {"tr": "Yalnızca SSF'te yüksek dirençli / Charm slotlu kemer eksiğini kapatırken geçici seç.", "en": "SSF/early gearing pick when hunting multi-resist + Charm-slot Belts.", "zh": "仅独狼或开荒期补高抗性多护符槽腰带时临时选用。"}),
            (4, {"tr": "Signet Wombgifts (Ring / Breach Yüzüğü)", "en": "Signet Wombgifts", "zh": "印记育胎 (Signet · 裂痕戒指)"},
             {"tr": "Yüzük (özellikle %50 kaliteye çıkabilen Breach Ring) üreten Signet Wombgift şansını +%100 artırır.", "en": "+100% drop chance for Signet Wombgifts (Ring Womb & 50%-quality Breach Rings).", "zh": "使培育戒指（含最高 50% 品质裂痕戒指）的印记育胎掉落几率 +100%。"},
             {"tr": "%50 Catalyst kaliteli endgame Breach Ring tabanı ve yüksek stat/direnç yüzük craftı kovalarken harika alternatif.", "en": "Strong crafting pick when targeting 50%-quality Breach Rings for attribute/mana/resist stackers.", "zh": "定向制作属性堆叠/高抗性 50% 品质裂痕戒指时的强力做装选项。"}),
        ],
    },
    ("breach", 24620): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 1},
        "options": [
            (1, {"tr": "+%100 Ailith Yetenek Hasarı", "en": "100% increased damage of skills created", "zh": "艾莉丝技能伤害 +100%"},
             {"tr": "Breach Hive içinde Ailith'in oluşturduğu destek becerilerinin hasarını ikiye katlar.", "en": "Doubles the damage dealt by Ailith's skills inside Breach Hives.", "zh": "裂痕蜂巢内艾莉丝生成技能的伤害翻倍。"},
             {"tr": "Alan hasarı düşük build'lerde Hive dalgalarını güvenli temizlemek için seç (Not: Unstable Breach hız farmında Hive dalını tamamen atlayabilirsin).", "en": "Helpful on lower-clear builds running Breach Hives so Ailith helps clear waves.", "zh": "清图能力偏弱且跑蜂巢路线时可选（纯刷不稳定裂痕速刷流可不走蜂巢分支）。"}),
            (2, {"tr": "+%50 Daha Fazla Ailith Yeteneği", "en": "50% increased number of skills created", "zh": "艾莉丝生成技能数量 +50%"},
             {"tr": "Ailith'in Hive içinde %50 daha fazla beceri oluşturmasını sağlar; Provoke the Swarm ile ekstra Breach canavarları çağırır!", "en": "Spawns 50% more Ailith skills in Hives, triggering extra monster spawns with Provoke the Swarm!", "zh": "蜂巢内生成技能数 +50%，配合挑衅虫群可召唤更多额外裂痕怪物！"},
             {"tr": "Hive oynuyorsan Provoke the Swarm sinerjisiyle daha fazla canavar ve Hiveblood almak için önerilen seçenek.", "en": "Recommended Hive pick — pairs with Provoke the Swarm for maximum bonus Breach monster spawns.", "zh": "跑蜂巢路线时的推荐选项，联动挑衅虫群最大化额外刷怪与蜂血产出。"}),
        ],
    },
    ("breach", 57514): {
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 1, "xp_safe": 3},
        "options": [
            (1, {"tr": "+%30 Rare Breach Effectiveness", "en": "30% increased Rare Breach Monster Effectiveness", "zh": "+30% 裂痕稀有怪强度"},
             {"tr": "Yalnızca Rare Breach canavarlarının gücünü ve Splinter/Wombgift/Catalyst ödül çarpanını +%30 artırır.", "en": "Boosts Rare Breach monster toughness and Splinter/Wombgift drop weight by 30% (synergizes with Moment of Risk +2 Rares!).", "zh": "将裂痕稀有怪强度与碎片/育胎掉落权重提高 30%（完美联动风险时刻的额外 +2 稀有怪！）。"},
             {"tr": "★ META ÖNERİSİ! Hızlı ekran temizleyen T15+ build'lerde Unstable Breach ve Vruun ganimetini zirveye taşır.", "en": "★ META PICK for geared clear builds — maximizes Splinter bursts and Wombgifts from Breach Rares!", "zh": "★ 成型清图流首选！最大化裂痕稀有怪与维鲁恩的碎片和育胎爆发！"}),
            (2, {"tr": "-%20 Pack Size / +%20 Effectiveness", "en": "20% reduced Pack Size, 20% increased Effectiveness", "zh": "-20% 怪群规模 / +20% 怪物强度"},
             {"tr": "Breach canavar sayısını %20 azaltıp tekil canavar gücünü %20 artırır.", "en": "Reduces Breach pack density by 20% while increasing monster Effectiveness by 20%.", "zh": "减少 20% 裂痕怪数量，换取 20% 怪物强度。"},
             {"tr": "⚠ TUZAK! Canavar sayısını düşürmek Breach zamanlayıcısını uzatmayı zorlaştırır ve Hiveblood hacmini kırpar — seçme!", "en": "⚠ TRAP for 99% of builds! Losing 20% Pack Size starves Breach timer extensions and cuts total Hiveblood/Splinters.", "zh": "⚠ 陷阱选项！减少 20% 怪群会导致裂痕续秒困难并降低总蜂血与碎片量，切勿选择！"}),
            (3, {"tr": "+%15 Breach Pack Size (Sürü Boyutu)", "en": "15% increased Breach Pack Size", "zh": "+15% 裂痕怪群规模"},
             {"tr": "Hiçbir zorluk eklemeden Breach içindeki canavar yoğunluğunu %15 artırır; kapanma süresini rahatça doldurur.", "en": "Adds +15% pure Breach monster density with zero toughness penalty, making Breach stabilization effortless.", "zh": "零难度代价直接增加 15% 裂痕怪群密度，续秒与清屏极其丝滑。"},
             {"tr": "Erken/orta aşama karakterler, güvenli XP (xp_safe) ve saf Hiveblood miktarı kasanlar için harika ve güvenli tercih!", "en": "Best pick for early/mid mapping, safe XP pushing, and smooth Hiveblood farming!", "zh": "开荒过渡期、安全冲高经验（xp_safe）以及稳刷蜂血数量时的最佳选择！"}),
        ],
    },
    ("breach", 63846): {
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 2, "craft_desecrate": 1, "xp_safe": 2},
        "options": [
            (1, {"tr": "Ekstra Breachstone Tüket → Tüm Stronghold'u Güçlendir", "en": "Consume extra Breachstone to juice ALL Stronghold Maps", "zh": "额外消耗1颗裂痕石强化全部要塞地图"},
             {"tr": "Breach Stronghold açarken 2. bir Breachstone tüketir ve içerideki TÜM haritalara güçlü ödül modları ekler!", "en": "Consumes a 2nd Breachstone on reveal to add lucrative Breach modifiers to EVERY revealed Stronghold map!", "zh": "揭开裂痕要塞时额外消耗第 2 颗裂痕石，为要塞内所有地图全部附加高收益词缀！"},
             {"tr": "★ YÜKSEK KÂR ÖNERİSİ! Elinde ekstra Breachstone varken tüm Stronghold haritalarından katbekat fazla Splinter ve ganimet çıkarır.", "en": "★ HIGH-PROFIT PICK whenever you have spare Breachstones — juices the entire Stronghold cluster!", "zh": "★ 高收益首选！裂痕石充裕时必选，一次投资直接拉满整片要塞所有地图的产出！"}),
            (2, {"tr": "Bedava → Tek Haritaya Mod Ekle", "en": "Add a Modifier to one revealed Map (Free)", "zh": "免费为单张要塞地图附加词缀"},
             {"tr": "Ekstra Breachstone harcamadan açılan Stronghold'daki 1 haritaya bedava mod ekler.", "en": "Adds a bonus modifier to 1 revealed Stronghold map without consuming an extra Breachstone.", "zh": "不额外消耗裂痕石，免费为 1 张揭开的要塞地图增加词缀。"},
             {"tr": "Breachstone sayın azken veya sadece hızlıca Tul/Esh → Xesht (+3 Atlas puanı) Boss Rush yaparken seç!", "en": "Switch here when low on Breachstones or rushing straight through Strongholds for Xesht (+3 pts)!", "zh": "前期裂痕石紧缺或单纯速通要塞直奔 Xesht 拿天赋点时切换此项！"}),
        ],
    },
    # --- EXPEDITION ---
    ("expedition", 182): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 1, "xp_safe": 2},
        "options": [
            (1, {"tr": "Hızlı Patlama (%50 Kesimde Zincirler)", "en": "Explosives wait for only 50% of Monsters slain", "zh": "炸药仅需击杀 50% 怪物即继续引爆"},
             {"tr": "Sonraki patlayıcının ateşlenmesi için önceki dalganın tamamını değil yalnızca %50'sini kesmen yeterlidir.", "en": "Next explosive detonates as soon as 50% of the previous blast's monsters die — cuts encounter wait time in half!", "zh": "上一波怪物击杀一半即立刻引爆下一发炸药，远征开怪等待时间减半！"},
             {"tr": "Ekranı tekleyen hızlı haritalama (currency_fast) build'lerinde saatlik harita ve Logbook sayısını ciddi artırır!", "en": "Best for fast blasters to eliminate Expedition downtime and maximize maps/hour!", "zh": "高配速刷流派首选，大幅压缩等炸药时间，显著提升每小时刷图效率！"}),
            (2, {"tr": "Runic Canavarlar -%20 Canla Doğar (Impact)", "en": "Runic Monsters spawn with 20% Life missing", "zh": "符文怪物出生直接缺失 20% 生命"},
             {"tr": "Tüm Runic Rare canavarlar ve Tomb of the Fallen Knight boss'u doğrudan %80 canla doğar!", "en": "All tanky Runic Monsters spawn at 80% HP — effectively an instant 20% max-life hit!", "zh": "所有高血量符文稀有怪与堕落骑士墓首领出场即少 20% 最大生命！"},
             {"tr": "★ ERKEN LİG & GÜVENLİ FARM ÖNERİSİ! Çoklu Runic mod biriktiğinde Runic Rare'leri çok daha güvenli ve rahat eritir.", "en": "★ STARTER & SAFE-XP PICK! Makes multi-remnant Runic Rares and Grand Expeditions drastically easier to kill.", "zh": "★ 开荒与稳健冲级首选！叠多层符文词缀或打大型远征时大幅降低刮痧与暴毙风险。"}),
        ],
    },
    ("expedition", 379): {
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 2, "craft_desecrate": 5, "xp_safe": 1},
        "options": [
            (1, {"tr": "Water (Su — +%15 Sandık Currency Sinerjisi)", "en": "Water Biome", "zh": "水域 (Water · 联动宝箱+15%通货)"},
             {"tr": "Ocean ve Island (Grand Expedition / Logbook) alanlarını aynı zamanda Water biyomu sayar.", "en": "Ocean and Island areas also count as Water Areas (triggers Core Water Mastery!).", "zh": "海洋与岛屿区域同时视为水域（触发核心异界的水域专精！）。"},
             {"tr": "★ VARSAYILAN ÖNERİ! Core Atlas'ta Water Mastery (+%15 Sandık Currency) açıksa Expedition sarı para sandıklarını doğrudan katlar!", "en": "★ TOP PICK! Triggers Core Water Mastery (+15% Chest Currency) on Island & Ocean Expedition chests!", "zh": "★ 默认首选！直接触发核心异界水域专精的“宝箱 +15% 通货”，完美放大远征黄箱收益！"}),
            (2, {"tr": "Mountain (Dağ — +%50 Tablet Sinerjisi)", "en": "Mountain Biome", "zh": "山脉 (Mountain · 联动+50%先驱碑)"},
             {"tr": "Ocean ve Island alanlarını Mountain biyomu sayar.", "en": "Ocean and Island areas also count as Mountain Areas.", "zh": "海洋与岛屿同时视为山脉区域。"},
             {"tr": "Core Mountain Mastery (+%50 Precursor Tablet) açıksa Island haritalarından bol Tablet düşürmek için harika!", "en": "Pick when pairing with Core Mountain Mastery (+50% Tablets found)!", "zh": "点出核心山脉专精（+50% 先驱碑）急需补碑时切换！"}),
            (3, {"tr": "Grass (Çayır — Perfect Currency Sinerjisi)", "en": "Grass Biome", "zh": "草原 (Grass · 联动完美通货升级)"},
             {"tr": "Ocean ve Island alanlarını Grass biyomu sayar.", "en": "Ocean and Island areas also count as Grass Areas.", "zh": "海洋与岛屿同时视为草原区域。"},
             {"tr": "Core Grass Mastery (%5 Greater→Perfect Currency) ile Perfect Currency kovalamak için.", "en": "Synergizes with Core Grass Mastery (Greater→Perfect Currency upgrades).", "zh": "联动核心草原专精博完美级通货升级时选用。"}),
            (4, {"tr": "Forest (Orman — Lineage Support Sinerjisi)", "en": "Forest Biome", "zh": "森林 (Forest · 联动血脉辅助)"},
             {"tr": "Ocean ve Island alanlarını Forest biyomu sayar.", "en": "Ocean and Island areas also count as Forest Areas.", "zh": "海洋与岛屿同时视为森林区域。"},
             {"tr": "Core Forest Mastery (+%50 Lineage Supports) ile nadir destek taşı ararken.", "en": "Pairs with Core Forest Mastery (+50% Lineage Supports).", "zh": "联动核心森林专精追血脉辅助宝石时切换。"}),
            (5, {"tr": "Swamp (Bataklık — Chaos/Exalt Sinerjisi)", "en": "Swamp Biome", "zh": "沼泽 (Swamp · 联动混沌/崇高转化)"},
             {"tr": "Ocean ve Island alanlarını Swamp biyomu sayar.", "en": "Ocean and Island areas also count as Swamp Areas.", "zh": "海洋与岛屿同时视为沼泽区域。"},
             {"tr": "Core Swamp Mastery (%10 Exalted→Chaos veya %25 Chaos→Exalted) aktifken döviz arbitrajı için çok güçlü!", "en": "Strong currency arbitrage when paired with Core Swamp Mastery!", "zh": "配合核心沼泽专精吃崇高/混沌汇率差时极强！"}),
            (6, {"tr": "Desert (Çöl — Alchemy/Regal Sinerjisi)", "en": "Desert Biome", "zh": "沙漠 (Desert · 联动点金/富豪)"},
             {"tr": "Ocean ve Island alanlarını Desert biyomu sayar.", "en": "Ocean and Island areas also count as Desert Areas.", "zh": "海洋与岛屿同时视为沙漠区域。"},
             {"tr": "Yalnızca Core Desert Mastery kullanıyorsan tercih edilir; genellikle Water veya Mountain daha kârlıdır.", "en": "Niche; Water (+15% Chest Currency) or Mountain (+50% Tablets) usually outperforms.", "zh": "较冷门；通常优先选水域（+15%箱子通货）或山脉（+50%碑）。"}),
        ],
    },
    ("expedition", 12090): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 1, "xp_safe": 2},
        "options": [
            (1, {"tr": "%10 Ekstra Verisium Remnant", "en": "10% chance for an additional Verisium Remnant", "zh": "10% 几率额外出现真银残骸"},
             {"tr": "Expedition alanlarında ekstra Verisium Remnant çıkma şansını artırır (Gaining Traction ve Verisium cevheri ile sinerji).", "en": "10% chance for an extra Verisium Remnant encounter (scales Gaining Traction Rarity & Farrow Liquid Verisium!).", "zh": "10% 几率额外刷出真银残骸（联动渐入佳境的稀有度叠加与真银矿产出！）。"},
             {"tr": "Zaten Expedition Precursor Tablet kullanıp her haritada garantili Expedition açıyorsan [1] seç!", "en": "Pick [1] whenever you slot Expedition Tablets (since Tablet maps already guarantee Expedition spawns!).", "zh": "插了远征先驱碑（已必定出远征）时必选 [1] 白拿额外真银残骸！"}),
            (2, {"tr": "+%25 Expedition Çıkma Şansı", "en": "25% increased chance of Expedition Encounters", "zh": "地图出现远征机制几率 +25%"},
             {"tr": "Tablet takmadığın normal haritalarda doğal Expedition çıkma sıklığını +%25 artırır.", "en": "+25% natural Expedition spawn rate in maps without Expedition Tablets.", "zh": "未插远征碑的普通地图中自然遇到远征的几率 +25%。"},
             {"tr": "★ TABLETSİZ BAŞLANGIÇ ÖNERİSİ! Sıfır bütçe / alch-and-go oynarken daha sık Expedition görmek için seç.", "en": "★ ZERO-TABLET STARTER PICK! Great early league before you sustain Expedition Tablets.", "zh": "★ 零成本开荒首选！不插远征碑裸刷地图时优先点此项。"}),
        ],
    },
    ("expedition", 42673): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 1, "boss_rush": 3, "craft_desecrate": 1, "xp_safe": 2},
        "options": [
            (1, {"tr": "Double (%25 Şansla +1 Ekstra Runic Mod)", "en": "25% chance to add an additional Runic Modifier", "zh": "25% 几率额外多加 1 条符文词缀 (Double)"},
             {"tr": "Patlattığın Remnant'lar %25 şansla sonraki tüm patlamalara 2 Runic mod birden aktarır; Sown Seeds (+%50 Logbook/mod) tavan yapar ama tehlike katlanır!", "en": "25% chance per Remnant to stack an EXTRA Runic Modifier onto future blasts — supercharges Sown Seeds (+50% Logbooks/mod) & Calculated Investment, but watch Damage Immunities!", "zh": "残骸有 25% 几率向后续爆炸传递双倍符文词缀——令播撒种子（每词缀 +50% 日志率）收益拉满，但务必小心免疫本系伤害词缀！"},
             {"tr": "★ LOGBOOK TAVAN KÂR! T15+ güçlü build'lerde Sown Seeds ile Logbook yağdırmak için seç (Damage Immunity metinlerini mutlaka oku!).", "en": "★ TOP LOGBOOK PROFIT on geared T15+ builds with Sown Seeds (read Remnant immunities carefully!).", "zh": "★ 刷远征日志收益上限！高配流派点出播撒种子后选此项狂掉日志（注意避开本系伤害免疫残骸！）。"}),
            (2, {"tr": "Nothing (Hiç Runic Mod Eklenmez — %100 Güvenli!)", "en": "Will not add Runic Modifiers (100% Safe)", "zh": "完全不附加符文怪物强化词缀（100% 安全！）"},
             {"tr": "Verisium Remnant patlatsan bile canavarlara tehlikeli Runic Mod (bağışıklık/hasar katlama) EKLENMEZ; sandık ödüllerini risksiz açarsın!", "en": "Verisium Remnants add ZERO Runic Monster Modifiers to future blasts — eliminates cascading monster buffs & immunities while keeping yellow Currency Chest loot!", "zh": "引爆真银残骸完全不会给后续怪物叠加高危符文词缀——彻底告别怪物暴走，无脑安全开黄色通货箱！"},
             {"tr": "★ GÜVENLİ SANDIK & XP ÖNERİSİ! Erken ligde, Hardcore/XP kasarken veya sadece sarı Currency sandıklarını dertsiz açarken muazzamdır (Not: Sown Seeds ile Logbook kasıyorsan [1] veya [3]'e geç!).", "en": "★ SAFEST CHEST & XP PICK! Incredible for starter builds, XP pushing, and Grand Expedition chest runs (swap to [1]/[3] when farming Logbooks via Sown Seeds!).", "zh": "★ 开荒与安全开箱神技！零风险平推大型远征通货箱（注：若靠播撒种子刷日志请切回 [1] 或 [3]，否则无符文词缀不触发加成！）。"}),
            (3, {"tr": "Standart (Her Remnant Tek Runic Mod Ekler)", "en": "Adds a single Runic Modifier (no change)", "zh": "保持默认（每个残骸传递 1 条符文词缀）"},
             {"tr": "Varsayılan Expedition kuralını korur: her Remnant sonraki patlamalara öngörülebilir 1 Runic Mod ekler.", "en": "Keeps standard Expedition scaling: exactly 1 predictable Runic Modifier per Remnant for Sown Seeds without double-mod spikes.", "zh": "维持标准规则：每个残骸稳定传递 1 条符文词缀，既能吃播撒种子日志加成又不会突然叠出双倍高危词缀。"},
             {"tr": "Logbook düşürmek (Sown Seeds) istiyor ama [1] Double seçeneğindeki ani zorluk patlamasını istemiyorsan en dengeli orta yol.", "en": "Balanced middle ground when farming Sown Seeds Logbooks on mid-geared builds.", "zh": "中等装备强度下兼顾播撒种子刷日志与战斗稳定性的均衡之选。"}),
        ],
    },
    ("expedition", 51877): {
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 3, "xp_safe": 2},
        "options": [
            (1, {"tr": "%25 Bedava Power Rune Etkisi", "en": "25% chance Verisium Remnants count as Power Rune", "zh": "25% 几率真银残骸视为受力量符文强化"},
             {"tr": "Verisium Remnant'ların %25 şansla kendiliğinden Power Rune ile güçlendirilmiş sayılarak ödüllerini katlar (Double or Nothing: Nothing ile bile çalışır!).", "en": "1 in 4 Verisium Remnants automatically gains Power Rune reward scaling — works even if Runic Modifiers are disabled!", "zh": "25% 的真银残骸自动获得力量符文奖励增幅——即使选了不加符文词缀也依然生效！"},
             {"tr": "★ VARSAYILAN ÖNERİ! Hem güvenli sandık farmında hem genel haritalamada her zaman bedava ekstra ödül üretir.", "en": "★ BEST DEFAULT! Works unconditionally across both safe chest runs and Logbook strategies.", "zh": "★ 默认首选！无论安全开箱流还是刷日志流都能稳定白嫖力量符文奖励。"}),
            (2, {"tr": "Runic Mod Başına +%5 Deneyim (XP)", "en": "5% increased Experience per Runic Modifier", "zh": "每条符文词缀提供 +5% 怪物经验"},
             {"tr": "Biriken her Runic Mod başına Runic sürülerden +%5 ekstra XP verir.", "en": "Grants +5% monster XP per stacked Runic Modifier on long explosive chains.", "zh": "长炸药链上每层符文词缀使怪物经验提高 5%。"},
             {"tr": "Lv90–98 XP tırmanışında (Double or Nothing: [3] veya [1] açıkken!) yoğun Runic sürülerden hızlı seviye almak için.", "en": "Pick for Lv90+ XP pushing when stacking Runic Modifiers (do NOT pair with Double or Nothing [2]!).", "zh": "90+ 级冲经验且开启符文词缀叠加时选用（切勿与“不加符文词缀”同用！）。"}),
            (3, {"tr": "Runic Mod Başına +%1 Eşya Miktarı (Quantity)", "en": "1% increased Item Quantity per Runic Modifier", "zh": "每条符文词缀提供 +1% 物品掉落数量"},
             {"tr": "Uzun patlayıcı zincirlerinde biriken her Runic Mod başına canavar düşüş miktarını +%1 artırır.", "en": "Scales monster Item Quantity by +1% per active Runic Modifier across the chain.", "zh": "每条激活的符文词缀使怪物掉落物品数量 +1%。"},
             {"tr": "Double or Nothing [1] + Steady Development ile 6–8+ Runic Mod biriktiren yüksek bütçeli Logbook/Runic avcıları için.", "en": "Pick on high-end Double or Nothing [1] chains stacking 6–10+ Runic Modifiers.", "zh": "配合双倍或归零 [1] 叠 6–10 层符文词缀的高配刷怪流派选用。"}),
        ],
    },
    ("expedition", 52933): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 2, "craft_desecrate": 1, "xp_safe": 2},
        "options": [
            (1, {"tr": "+1 Verisium Remnant", "en": "+1 Verisium Remnant", "zh": "+1 真银残骸 (Remnant)"},
             {"tr": "Her Expedition alanına 1 ekstra Verisium Remnant dikili taşı ekler.", "en": "Adds +1 extra Verisium Remnant to every Expedition encounter.", "zh": "每次远征额外生成 1 个真银残骸。"},
             {"tr": "Gaining Traction (+%50 Rarity/Remnant) ve Farrow Verisium/Runeforging materyali biriktirirken seçilir.", "en": "Pick when stacking Gaining Traction (+50% Monster Rarity per Remnant) or farming Verisium for Farrow.", "zh": "专叠“渐入佳境”（每完成残骸 +50% 稀有度）或收集真银找法罗换液态真银时选。"}),
            (2, {"tr": "+1 Explosive (Ekstra Patlayıcı!)", "en": "+1 Explosive", "zh": "+1 炸药数量 (Explosive)"},
             {"tr": "Her harita Expedition'ında sana +1 ekstra patlayıcı hakkı verir; uzaktaki ekstra sarı Currency sandığı ve Runic kuru kafa kümesine yetişmeni sağlar!", "en": "Grants +1 additional Explosive charge in every Map Expedition — reaches an entire extra cluster of yellow Currency Chests and Runic skulls!", "zh": "每次地图远征额外多给 1 发炸药——能多炸开一整片远处的黄色通货箱与大骷髅符文怪！"},
             {"tr": "★ VARSAYILAN META ÖNERİSİ! +1 Patlayıcı neredeyse her haritada +%20–25 daha fazla sandık ve Runic canavar demektir!", "en": "★ TOP META PICK! +1 Explosive translates directly to ~20–25% more chests and Runic monsters every single map!", "zh": "★ 绝对主流首选！多一发炸药几乎等于每把多拿 20%–25% 的黄色通货箱与符文怪！"}),
        ],
    },
    # --- DELIRIUM ---
    ("delirium", 21420): {
        "default_choice": 1,
        "goal_choices": {"currency_fast": 1, "boss_rush": 1, "craft_desecrate": 1, "xp_safe": 2},
        "options": [
            (1, {"tr": "Sis Haritalarında +%30 Ekstra Deliriousness", "en": "+30% additional Deliriousness in Fog Maps", "zh": "迷雾覆盖地图额外 +30% 谵妄度"},
             {"tr": "Grand Mirror'dan yayılan sisin içindeki tüm haritalara +%30 ekstra Deliriousness ekler; Liquid Emotion kademesini ve %100 Delirious Simulacrum dönüşüm şansını uçurur!", "en": "Adds +30% flat Deliriousness to Fog-covered maps — skyrockets Distilled/Liquid Emotion tiers, Splinters, and 100% Delirious Simulacrum spawns (tougher monsters!).", "zh": "迷雾覆盖地图直接额外 +30% 谵妄度——大幅提高高阶液态情感涂油、裂片及 100% 谵妄幻影化几率（怪物减伤与伤害同步提高！）。"},
             {"tr": "★ YÜKSEK KÂR ÖNERİSİ! Yüksek DPS'li build'lerde pahalı Amulet Anoint yağları (Isolation/Suffering/Fear) ve Simulacrum kasmak için #1 seçim!", "en": "★ HIGH-PROFIT PICK for strong DPS builds farming high-tier Liquid Emotions and Simulacrums!", "zh": "★ 高收益首选！输出充沛的流派刷高价涂油情感与幻影门票时必选！"}),
            (2, {"tr": "Delirium Sisi +4 Ekstra Haritaya Yayılır", "en": "Delirium Fog spreads to +4 additional Maps", "zh": "谵妄迷雾额外向 +4 张周围地图扩散"},
             {"tr": "Grand Mirror kırdığında sisin Atlas üzerinde +4 ek komşu haritaya daha yayılmasını sağlar; canavar hasar azaltmasını şişirmeden uzun sis zinciri kurar.", "en": "Spreads Delirium Fog to +4 extra Atlas maps per Grand Mirror without inflating Deliriousness monster damage reduction.", "zh": "大型镜子破碎后迷雾额外多覆盖 +4 张异界地图，不额外提高怪物减伤即可连续长线刷雾图。"},
             {"tr": "Orta bütçeli build'lerde, güvenli XP (xp_safe) kasarken veya sürekli sisli harita zinciri (Fog Bank Chain) sürdürmek istediğinde seç.", "en": "Best for moderate-DPS builds, safe XP mapping, and sustaining permanent Fog across adjacent Atlas nodes.", "zh": "中等配置流派、安全冲经验以及追求大范围持续迷雾覆盖时的最佳选择。"}),
        ],
    },
    # --- RITUAL ---
    ("ritual", 20223): {
        "default_choice": 2,
        "goal_choices": {"currency_fast": 2, "boss_rush": 1, "craft_desecrate": 2, "xp_safe": 1},
        "options": [
            (1, {"tr": "Canlanan Canavarlarda -%5 Tribute Cezası (Güvenli)", "en": "5% reduced Tribute penalty on Revived Monsters", "zh": "复活怪物贡品衰减惩罚降低 5%（零风险）"},
             {"tr": "Ritual sunaklarında yeniden canlanan canavarların verdiği Tribute kesintisini azaltır; HİÇBİR ekstra hasar tehlikesi eklemez.", "en": "Reduces the Tribute diminishing-return penalty on revived Ritual monsters with ZERO extra monster or altar damage.", "zh": "降低后续祭坛复活怪物的贡品衰减，且完全不增加任何祭坛或怪物伤害。"},
             {"tr": "Güvenli XP (xp_safe), Hardcore veya dar Ritual çemberlerinde ani hasardan çekinen build'ler için sıfır riskli başlangıç tercihi.", "en": "Zero-risk starter/HC/XP-safe option before your defences easily shrug off Altar hazards.", "zh": "开荒期、安全冲级或生存偏脆流派在狭窄祭坛圈内的零风险稳健选择。"}),
            (2, {"tr": "+%10 Daha Fazla Favour Ödülü (+%50 Altar Hasarı)", "en": "+10% number of Favours offered (+50% Altar Skill Damage)", "zh": "祭坛展示恩惠物品数量 +10%（祭坛技能伤害 +50%）"},
             {"tr": "Her Ritual vitrininde ve her Reroll'da %10 daha fazla ödül kutucuğu gösterir! Karşılığında sunak efektleri (kasırga/kaos küresi) %50 fazla vurur.", "en": "Expands the Ritual Favour window by +10% more items on initial open AND every reroll (Tempting Offers / Magnanimous Offerings!) in exchange for +50% Altar hazard damage.", "zh": "初始及每次重洗（Reroll）时祭坛商店多展示 10% 奖励格子！代价是祭坛环境技能伤害 +50%。"},
             {"tr": "★ OMEN JACKPOT ÖNERİSİ! Omen of Whittling, Sinistral/Dextral Erasure ve Audience with the King yakalama şansını her reroll'da büyüttüğü için #1 ticaret seçimi!", "en": "★ #1 OMEN & AUDIENCE PICK! More Favour slots multiplied across 3–4 rerolls per map directly increases jackpot Omen sightings!", "zh": "★ 刷高价预兆与国王门票头号选择！每次重洗都多看 10% 商品，显著提高削切预兆与觐见国王出现率！"}),
            (3, {"tr": "-%50 Tribute Cezası (+%20 Toughness & +%10 Hasar/Canlanma)", "en": "50% reduced Tribute penalty (+20% Toughness & +10% Damage per Revive)", "zh": "复活怪贡品惩罚大减 50%（每次复活 +20% 坚韧与 +10% 伤害）"},
             {"tr": "3. ve 4. sunakta devasa Tribute puanı üretir; ancak her sunakta tekrar dirilen Rare/Boss canavarlar katlanarak tanklaşır ve çok sert vurur!", "en": "Generates massive Tribute pools by Altar 3–4, but multi-revived Rares & Summoning Circle bosses gain stacking Toughness and +10% Damage per altar!", "zh": "第 3、4 座祭坛可产出海量贡品，但多次复活的稀有怪与首领会叠加高额减伤与增伤，极其凶险！"},
             {"tr": "Yalnızca çok tank ve yüksek DPS'li son seviye build'lerde yüksek reroll/defer Tribute havuzu gerektiğinde seç; zayıf build'de 4. sunak tuzağıdır!", "en": "Pick ONLY on tanky endgame blasters that need huge Tribute for 4+ rerolls + Audience progress; lethal trap on squishy builds!", "zh": "仅限毕业高坦度高输出流派用于支撑多次重洗高额贡品消耗；脆皮流派在第四祭坛极易暴毙！"}),
        ],
    },
    ("ritual", 39561): {
        "default_choice": 3,
        "goal_choices": {"currency_fast": 3, "boss_rush": 4, "craft_desecrate": 3, "xp_safe": 2},
        "options": [
            (1, {"tr": "Contaminated (Silah & Offhand + +%20 Queen's Ritual)", "en": "Contaminated (Weapons/Offhands + 20% Queen's Ritual)", "zh": "污染仪式（武器/副手 + 20% 女王仪式几率）"},
             {"tr": "Contaminated Ritual şansını +%100, 10 ekstra Omen veren Queen's Ritual şansını +%20 artırır (Spreading Darkness ile Silah/Offhand Unique hedefler).", "en": "+100% Contaminated Rituals & +20% Queen's Ritual chance (weights Unique Weapons & Offhands via Spreading Darkness).", "zh": "+100% 污染仪式与 +20% 女王仪式几率（配合蔓延黑暗定向暗金武器与副手）。"},
             {"tr": "Yalnızca SSF veya ticarette spesifik değerli Unique Silah/Asa/Kalkan kovalarken seç.", "en": "Pick when target-farming Unique Weapons, Wands, Sceptres, or Shields with Spreading Darkness.", "zh": "配合蔓延黑暗定向追猎特定高价暗金武器、法杖或盾牌时选用。"}),
            (2, {"tr": "Infested (Zırh & Bot + +%20 Queen's Ritual)", "en": "Infested (Body/Boots + 20% Queen's Ritual)", "zh": "感染仪式（胸甲/鞋子 + 20% 女王仪式几率）"},
             {"tr": "Infested Ritual şansını +%100 ve Queen's Ritual şansını +%20 artırır (Spreading Darkness ile Body Armour & Boots Unique hedefler).", "en": "+100% Infested Rituals & +20% Queen's Ritual chance (weights Unique Body Armours & Boots).", "zh": "+100% 感染仪式与 +20% 女王仪式几率（定向暗金胸甲与鞋子）。"},
             {"tr": "Temporalis/Morior benzeri yüksek değerli Unique Göğüslük veya Hız Botu hedeflerken seçilir.", "en": "Pick when chasing chase Unique Body Armours or Movement Speed Unique Boots.", "zh": "追猎高价值暗金胸甲或高移速暗金鞋时选用。"}),
            (3, {"tr": "Tainted (Kemer, Charm & Şişe + +%20 Queen's Ritual)", "en": "Tainted (Belts/Charms/Flasks + 20% Queen's Ritual)", "zh": "秽染仪式（腰带/护符/药剂 + 20% 女王仪式几率）"},
             {"tr": "Tainted Ritual şansını +%100 ve 10 ekstra Omen sunan Queen's Ritual şansını +%20 artırır! Spreading Darkness ile Unique Kemer (Headhunter / Ingenuity!), Charm ve Flask ağırlıklandırır!", "en": "+100% Tainted Rituals & +20% Queen's Ritual (+10 Omens!) — pairs with Spreading Darkness for 50% Unique Belt / Charm / Flask targeting (Headhunter, Ingenuity, Melting Maelstrom)!", "zh": "+100% 秽染仪式与 +20% 女王仪式（额外+10个预兆！）——联动蔓延黑暗 50% 定向暗金腰带、护符与药剂（猎首、独创腰带大奖池）！"},
             {"tr": "★ JACKPOT META ÖNERİSİ! Hem +%20 Queen's Ritual (10 Omen!) verir hem de oyunun en pahalı Unique Kemer/Şişe havuzunu hedefler!", "en": "★ #1 JACKPOT META PICK! Boosts Queen's Ritual (+10 Omens) while targeting PoE 2's highest-value Unique Belt & Flask slot!", "zh": "★ 头号大奖首选！在提升女王仪式（+10预兆）概率的同时，精准锁定全游戏最高价值的暗金腰带与药剂池！"}),
            (4, {"tr": "Smothered (Kask & Tılsım + +%20 Queen's Ritual)", "en": "Smothered (Helmets/Amulets + 20% Queen's Ritual)", "zh": "窒息仪式（头盔/项链 + 20% 女王仪式几率）"},
             {"tr": "Smothered Ritual şansını +%100 ve Queen's Ritual şansını +%20 artırır (Spreading Darkness ile Unique Helmet & Amulet hedefler).", "en": "+100% Smothered Rituals & +20% Queen's Ritual chance (weights Unique Helmets & Amulets like Astramentis!).", "zh": "+100% 窒息仪式与 +20% 女王仪式几率（定向暗金头盔与星盘等高价暗金项链！）。"},
             {"tr": "Astramentis gibi ultra pahalı Unique Tılsım (Amulet) avlamak istediğinde [3] Tainted'a en güçlü alternatiftir!", "en": "Top alternative to [3] Tainted when hunting chase Unique Amulets (e.g. Astramentis) and Helmets!", "zh": "专门追猎星盘（Astramentis）等天价暗金项链时，是仅次于 [3] 腰带池的强力大奖选项！"}),
            (5, {"tr": "Sapping (Eldiven & Yüzük + +%20 Queen's Ritual)", "en": "Sapping (Gloves/Rings + 20% Queen's Ritual)", "zh": "侵蚀仪式（手套/戒指 + 20% 女王仪式几率）"},
             {"tr": "Sapping Ritual şansını +%100 ve Queen's Ritual şansını +%20 artırır (Spreading Darkness ile Unique Gloves & Rings hedefler).", "en": "+100% Sapping Rituals & +20% Queen's Ritual chance (weights Unique Gloves & Rings).", "zh": "+100% 侵蚀仪式与 +20% 女王仪式几率（定向暗金手套与戒指）。"},
             {"tr": "Kalandra's Touch / Ventor's Gamble / Hand of Wisdom and Action gibi Unique Yüzük & Eldiven hedeflerken seç.", "en": "Pick when targeting chase Unique Rings or Gloves.", "zh": "定向追猎高价暗金戒指或暗金手套时切换。"}),
        ],
    },
    # --- TEMPLE ---
    ("temple", 6151): {
        "default_choice": 3,
        "goal_choices": {"currency_fast": 3, "boss_rush": 4, "craft_desecrate": 3, "xp_safe": 3},
        "options": [
            (1, {"tr": "Vaal Unique Item (Vaal Unique Eşya)", "en": "Vaal Unique Item", "zh": "瓦尔暗金物品 (Vaal Unique Item)"},
             {"tr": "Atziri's Vault kasasına garantili ekstra bir Vaal kültür Unique eşyası ekler.", "en": "Adds an extra Vaal Unique item reward inside Atziri's Vault.", "zh": "在阿兹里金库中额外保底掉落一件瓦尔主题暗金装备。"},
             {"tr": "Yalnızca SSF'te veya ligin ilk 2 gününde Vaal Unique koleksiyonu için; ticaret liginde ortalama değeri düşüktür.", "en": "SSF or Day-1 starter option only; most common Vaal Uniques lose trade value quickly compared to Temple Currency.", "zh": "仅适合独狼或开服首日收集瓦尔暗金；交易赛季普通瓦尔暗金均价较低，远不如选神庙通货。"}),
            (2, {"tr": "Medallion (Ekstra Tapınak Madalyonu)", "en": "Medallion", "zh": "神庙奖章 (Medallion)"},
             {"tr": "Atziri's Vault'tan ekstra Incursion/Temple Medallion düşmesini sağlar; tapınak oda dizilimini hızlandırır.", "en": "Guarantees an additional Temple Medallion in Atziri's Vault to accelerate future Temple layouts and room locking.", "zh": "阿兹里金库额外产出神庙奖章，加快下一轮神庙房间布局与锁定节奏。"},
             {"tr": "Madalyon stokun bittiğinde veya hızlıca T4 Corruption / Gem odalı yeni tapınak inşa ederken geçici seç.", "en": "Toggle when low on Medallions while setting up Tier-4 double-corruption Temples.", "zh": "缺少奖章控图或快速搭建 T4 双瓦房神庙期间可临时切换。"}),
            (3, {"tr": "Temple Currency (Tapınak Para Birimi — Tavan Kâr!)", "en": "Temple Currency", "zh": "神庙专属通货 (Temple Currency · 最稳高收益)"},
             {"tr": "Atziri's Vault kasasına yüksek değerli Vaal Temple Currency ekler ve Riches of the Empire (%15 kopyalanma!) ile çarpılır!", "en": "Adds guaranteed high-demand Vaal Temple Currency to Atziri's Vault — scales directly with Riches of the Empire (15% duplication chance)!", "zh": "阿兹里金库额外产出高价值神庙专属通货，并能直接触发帝国财富的 15% 双倍复制效果！"},
             {"tr": "★ VARSAYILAN META ÖNERİSİ! Lig boyunca likiditesi en yüksek, kumar gerektirmeyen en istikrarlı Divine/Exalt geliri!", "en": "★ #1 CONSISTENT PROFIT PICK! Highest steady liquid return every Temple run, especially paired with Riches of the Empire!", "zh": "★ 默认主流首选！全赛季流通性最好、不看脸的稳定高收益选项，必配帝国财富双倍复制！"}),
            (4, {"tr": "%20 Ekstra Atziri Unique Şansı (Boss Jackpot)", "en": "20% chance of an extra Atziri Unique", "zh": "20% 几率额外掉落阿兹里专属暗金"},
             {"tr": "Vault kasasından %20 şansla doğrudan Pinnacle Atziri'ye özel nadir Unique eşya düşürür!", "en": "Grants a 20% roll at an extra Atziri-exclusive Pinnacle Unique item from the Vault!", "zh": "金库有 20% 几率额外产出一件阿兹里专属终局暗金装备！"},
             {"tr": "Boss Rush (boss_rush) yaparken ve Atziri özel Unique fiyatları yüksekken büyük vurgun (jackpot) kovalamak için seç!", "en": "Best high-roll Boss Rush option whenever Atziri's signature Uniques trade at multi-Divine prices!", "zh": "首领速刷流（boss_rush）在阿兹里专属暗金市价高企时博取多神圣大奖的优选！"}),
        ],
    },
}


def build_guides(
    *,
    scratch_dir: Path | None = None,
    existing_out_path: Path = OUT_PATH,
    fetch_cn: bool = True,
) -> dict[str, Any]:
    amap = json.loads(ATLAS_MAP_PATH.read_text(encoding="utf-8"))
    cn_nodes = _fetch_cn_nodes() if fetch_cn else {}
    eff_scratch = scratch_dir if scratch_dir is not None else SWARM_SCRATCH_DIR

    existing_trees: dict[str, Any] = {}
    if existing_out_path.is_file():
        try:
            existing_doc = json.loads(existing_out_path.read_text(encoding="utf-8"))
            if isinstance(existing_doc, dict) and isinstance(existing_doc.get("trees"), dict):
                existing_trees = existing_doc["trees"]
        except (OSError, json.JSONDecodeError):
            existing_trees = {}

    raw_research: dict[str, dict[str, Any] | None] = {}
    for tid in TREE_CAPS:
        cand = eff_scratch / f"{tid}.json"
        if cand.is_file():
            raw_research[tid] = json.loads(cand.read_text(encoding="utf-8"))
        else:
            raw_research[tid] = None

    out_trees: dict[str, Any] = {}

    for tid, cap in TREE_CAPS.items():
        tdoc = amap["trees"][tid]
        res = raw_research[tid]
        nodes_out: dict[str, dict[str, Any]] = {}

        # Index research node dicts by int node_id (falling back to existing OUT_PATH when scratch dir is absent)
        res_nodes: dict[int, dict[str, Any]] = {}
        existing_tree_nodes = (existing_trees.get(tid) or {}).get("nodes") or {}
        for ex_k, ex_v in existing_tree_nodes.items():
            if isinstance(ex_v, dict):
                res_nodes[int(ex_k)] = ex_v

        if res is not None:
            if tid == "core":
                for k, v in (res.get("nodes_detail") or {}).items():
                    res_nodes[int(k)] = v
            elif tid == "breach":
                for v in (res.get("nodes") or []):
                    res_nodes[int(v["node_id"])] = {
                        "tier": v.get("tier", "A"),
                        "what_it_does": {
                            "tr": v["tr"]["what_it_does"],
                            "en": v["en"]["what_it_does"],
                            "zh": v["zh"]["what_it_does"],
                        },
                        "decision_guide": {
                            "tr": v["tr"]["decision_guide"],
                            "en": v["en"]["decision_guide"],
                            "zh": v["zh"]["decision_guide"],
                        },
                    }
            elif tid == "expedition":
                for v in (res.get("keystones") or []) + (res.get("notables") or []):
                    res_nodes[int(v["node_id"])] = v
            elif tid == "delirium":
                for k, v in (res.get("notables_and_keystones") or {}).items():
                    res_nodes[int(k)] = v
            elif tid == "ritual":
                for k, v in (res.get("nodes_detail") or {}).items():
                    res_nodes[int(k)] = v
            elif tid == "abyss":
                for k, v in (res.get("nodes_metadata") or {}).items():
                    res_nodes[int(k)] = v
            elif tid == "temple":
                for k, v in (res.get("nodes") or {}).items():
                    res_nodes[int(k)] = v

        for raw_nid in sorted(tdoc["nodes"].keys(), key=int):
            nid = int(raw_nid)
            row = tdoc["nodes"][raw_nid]
            kind = str(row[2])
            if kind not in ("keystone", "notable"):
                continue
            name = str(row[3])
            stats = list(row[4] or [])
            raw_choices = row[5] if len(row) >= 6 else []

            if tid == "core":
                if raw_choices:
                    entry = _generic_choice_guide_for_core(nid, name, stats, raw_choices)
                else:
                    cn_fallback = cn_nodes.get(raw_nid)
                    if cn_fallback is None and nid in res_nodes:
                        zh_existing = (res_nodes[nid].get("what_it_does") or {}).get("zh")
                        if zh_existing:
                            cn_fallback = {"stats": [zh_existing]}
                    entry = _core_notable_guide(nid, name, stats, cn_fallback)
                nodes_out[raw_nid] = entry
                continue

            rn = res_nodes.get(nid) or {}
            tier = str(rn.get("tier") or ("S" if kind == "keystone" else "A")).strip()
            if tier.lower() == "trap":
                tier = "Trap"
            elif tier not in ("S", "A", "B", "Trap"):
                tier = "A"

            st_joined = " · ".join(stats) or name
            what = dict(rn.get("what_it_does") or {"tr": st_joined, "en": st_joined, "zh": st_joined})
            dg = dict(
                rn.get("decision_guide")
                or {
                    "tr": f"{name}: Harita stratejin bu mekaniğe odaklandığında öncelikli al.",
                    "en": f"{name}: Allocate when running this league mechanic.",
                    "zh": f"{name}：专刷该赛季机制时优先点出。",
                }
            )

            # Delirium notable 55251 Simulacrum wave-choice guide enrichment
            if tid == "delirium" and nid == 55251:
                opts_55251 = [
                    {
                        "index": 1,
                        "name": {"tr": "Escalating Threats (Dalga Yoğunluğu)", "en": "Escalating Threats", "zh": "不断升级的威胁 (Escalating Threats)"},
                        "stat": {"tr": "Simulacrum dalgaları arasında canavar yoğunluğu ve genel Splinter/ganimet Shard'ı", "en": "Simulacrum between-wave Shard scaling monster escalation & pack volume", "zh": "幻影波次间选择强化怪物规模与整体掉落碎片"},
                        "effect": {"tr": "Simulacrum dalgalarına ekstra canavar yoğunluğu ve genel ganimet çarpanı ekler.", "en": "Scales wave density and overall Simulacrum reward volume.", "zh": "提高后续幻影波次的怪物数量与基础奖励总量。"},
                        "when_to_pick": {"tr": "Güçlü alan temizleme (AoE clear) build'lerinde genel Simulacrum farmı için dengeli seçim.", "en": "Balanced pick inside Simulacrum for screen-wide clear builds.", "zh": "大范围清图流派打幻影时的均衡稳健选择。"},
                    },
                    {
                        "index": 2,
                        "name": {"tr": "Apex Predators (Kosis / Omniphobia Boss)", "en": "Apex Predators", "zh": "巅峰掠食者 (Apex Predators)"},
                        "stat": {"tr": "Simulacrum dalgalarında Unique Boss (Kosis/Omniphobia) ve Megalomaniac avı", "en": "Simulacrum Shard empowering Unique Boss spawns & Megalomaniac Jewel rolls", "zh": "幻影波次间强化独特首领（Kosis/Omniphobia）与妄想症宝珠掉落"},
                        "effect": {"tr": "Boss dalgalarını güçlendirerek Unique düşüşlerini ve 3-Notable Megalomaniac şansını destekler.", "en": "Focuses wave rewards on Delirium Bosses and pinnacle Unique/Megalomaniac drops.", "zh": "强化谵妄首领波次，冲击专属暗金与 3 大点妄想症宝珠大奖。"},
                        "when_to_pick": {"tr": "Yüksek tek hedef DPS'li Boss Rush karakterlerinde Kosis/Omniphobia Unique'leri kovalarken seç!", "en": "Pick inside Simulacrum on high single-target boss-killer builds!", "zh": "高单体爆发流派在幻影内追首领专属暗金时选择！"},
                    },
                    {
                        "index": 3,
                        "name": {"tr": "Pure Emotions (Saf Liquid Emotion Kârı)", "en": "Pure Emotions", "zh": "纯净情感 (Pure Emotions)"},
                        "stat": {"tr": "Simulacrum dalgalarında yüksek kademe Distilled / Liquid Emotion ödülü", "en": "Simulacrum Shard focusing rewards on high-tier Liquid Emotions for Amulet Anoints", "zh": "幻影波次间定向产出高阶液态情感（项链涂油通货）"},
                        "effect": {"tr": "Dalga ödüllerini doğrudan Amulet Anoint için kullanılan pahalı Liquid Emotion'lara yönlendirir.", "en": "Concentrates Simulacrum wave drops into high-demand Liquid Emotions.", "zh": "将波次奖励集中转化为高价值的项链涂油液态情感。"},
                        "when_to_pick": {"tr": "★ SIMULACRUM ÖNERİSİ! İstikrarlı nakit/para (currency_fast) ve Anoint yağı kasmak için Simulacrum içinde #1 tercih!", "en": "★ RECOMMENDED inside Simulacrum for steady Liquid Emotion currency profit!", "zh": "★ 幻影内刷钱首选！稳定产出最好变现的高阶涂油情感通货！"},
                    },
                ]
                nodes_out[raw_nid] = {
                    "node_id": nid,
                    "name": name,
                    "kind": kind,
                    "tier": tier,
                    "what_it_does": what,
                    "decision_guide": dg,
                    "is_choice": False,  # Notable on Atlas canvas; wave choice happens inside Simulacrum
                    "choice_context": "simulacrum_wave",
                    "default_choice": 3,
                    "goal_choices": {"currency_fast": 3, "boss_rush": 2, "craft_desecrate": 3, "xp_safe": 1},
                    "options": opts_55251,
                }
                continue

            override = LEAGUE_CHOICE_OVERRIDES.get((tid, nid))
            if raw_choices and override is not None:
                opts_out = []
                for idx, nm_d, eff_d, when_d in override["options"]:
                    st_en = " · ".join(raw_choices[idx - 1][1]) if idx - 1 < len(raw_choices) else nm_d["en"]
                    opts_out.append({
                        "index": idx,
                        "name": nm_d,
                        "stat": {"tr": st_en, "en": st_en, "zh": st_en},
                        "effect": eff_d,
                        "when_to_pick": when_d,
                    })
                nodes_out[raw_nid] = {
                    "node_id": nid,
                    "name": name,
                    "kind": kind,
                    "tier": tier,
                    "what_it_does": what,
                    "decision_guide": dg,
                    "is_choice": True,
                    "default_choice": override["default_choice"],
                    "goal_choices": override["goal_choices"],
                    "options": opts_out,
                }
            else:
                nodes_out[raw_nid] = {
                    "node_id": nid,
                    "name": name,
                    "kind": kind,
                    "tier": tier,
                    "what_it_does": what,
                    "decision_guide": dg,
                    "is_choice": False,
                    "default_choice": 0,
                    "goal_choices": {},
                    "options": [],
                }

        # Build verified 100% connected, cap-compliant presets for each tree
        presets_out = _build_verified_presets(tid, tdoc, nodes_out, cap)

        out_trees[tid] = {
            "tree_id": tid,
            "cap": cap,
            "signature_node_id": SIGNATURE_NODES[tid],
            "nodes": nodes_out,
            "presets": presets_out,
        }

    return {
        "schema_version": 1,
        "game_version": "PoE 2 1.0.1 (Conquerors of Wraeclast)",
        "trees": out_trees,
    }


def _build_verified_presets(
    tid: str,
    tdoc: dict[str, Any],
    nodes_out: dict[str, dict[str, Any]],
    cap: int,
) -> list[dict[str, Any]]:
    """Her ağaç için 3 adet %100 bağlı (BFS doğrulanmış) ve gerçek kaynaklı meta preset üretir."""
    specs: dict[str, list[dict[str, Any]]] = {
        "core": [
            {
                "id": "core_misox_tablet_currency",
                "name": {
                    "tr": "MisoxShiru 1.0 Tablet & Currency Motoru",
                    "en": "MisoxShiru 1.0 Tablet & Currency Engine",
                    "zh": "MisoxShiru 1.0 先驱碑与通货核心引擎",
                },
                "summary": {
                    "tr": "4-mod Rare Tablet (Reverse/Partial Translation + Curiously Durable Stone), City +1 Tablet Slotu, Mountain (+%50 Tablet) ve Water (+%15 Sandık Currency) sinerjisini kurar.",
                    "en": "Unlocks 4-mod Rare Tablets, 8% free Tablet uses, City +1 Tablet Slot, Mountain Mastery (+50% Tablets), and Water Mastery (+15% Chest Currency).",
                    "zh": "打通4词缀稀有先驱碑、8%免耗碑、城市+1碑槽、山脉（+50%碑）与水域（+15%宝箱通货）的完整终局续航闭环。",
                },
                "goal_tags": ["build_auto", "currency_fast", "craft_desecrate"],
                "seeds": [60086, 4434, 50652, 28843, 34336, 8122, 16839, 29173, 14287, 23821, 42706, 5085, 12447, 42564, 38181, 25802, 34666],
                "choices": {60086: 1, 4434: 5, 5085: 2, 12447: 1, 42564: 1},
                "source_credit": "MisoxShiru / ConquestCapped 1.0 Endgame Meta",
                "source_url": "https://mobalytics.gg/poe-2/profile/misoxshiru/atlas-trees/0-5-5-misoxshiru-s-atlas-tree",
                "secondary_url": "https://youtu.be/Euogs6ywvmw",
            },
            {
                "id": "core_rare_mod_juicer",
                "name": {
                    "tr": "T15+ Rare Mod & Exceptional Ganimet Patlaması",
                    "en": "T15+ Rare Mod & Exceptional Loot Blast",
                    "zh": "T15+ 稀有怪多词缀与卓越装备爆发流",
                },
                "summary": {
                    "tr": "Mutating Monsters + Adaptive Biology + No Simple Battles (min 3 modlu Rare, mod başına +%100 Rarity!), Nemesis Rising ve Swamp/Grass Currency dönüşümüne odaklanır.",
                    "en": "Stacks Mutating Monsters, Adaptive Biology, No Simple Battles (min 3 Rare mods at +100% Rarity/mod!), Nemesis Rising, and Swamp/Grass Mastery upgrades.",
                    "zh": "叠加异变怪物、适应性生物与绝无简单战斗（保底3词缀稀有怪，每词缀+100%稀有度！），配合宿敌崛起与沼泽/草原通货升级。",
                },
                "goal_tags": ["currency_fast"],
                "seeds": [60086, 34666, 25802, 38181, 22536, 43231, 27129, 7839, 15529, 42764, 6731, 10972, 26766, 4434, 26856, 9648, 2506],
                "choices": {60086: 1, 26766: 3, 4434: 5, 26856: 2, 9648: 2},
                "source_credit": "ConquestCapped & Maxroll 1.0 High-Juice Mapping",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "core_boss_xp_climb",
                "name": {
                    "tr": "Boss Rush, Waystone Tırmanışı & Güvenli Shrine XP",
                    "en": "Boss Rush, Waystone Climb & Safe Shrine XP",
                    "zh": "首领速刷、引路石冲阶与神殿安全冲级流",
                },
                "summary": {
                    "tr": "Summoning Circle Powerful Boss'ları (Blood on the Stones + Overlord's Domain), Overseer/Irradiated Tablet düşüşü ve uzun süreli Shrine güçlendirmeleriyle güvenli seviye & boss farmı.",
                    "en": "Combines Summoning Circle Powerful Bosses, Overseer & Irradiated Tablet unlocks, Map Boss Waystone sustain, and long-duration Enlightening/Seeking Shrines.",
                    "zh": "融合召唤法阵强力首领、督军/辐照碑解锁、首领引路石续航与长效神殿增益，兼顾冲层速刷首领与稳健升级。",
                },
                "goal_tags": ["boss_rush", "xp_safe"],
                "seeds": [40289, 50591, 31008, 65369, 40491, 15529, 42764, 27129, 7839, 7615, 20288, 54454, 7116, 60086, 4434, 36463, 38181],
                "choices": {31008: 1, 7116: 2, 60086: 3, 4434: 3, 36463: 2},
                "source_credit": "PoE 2 1.0 Boss & Fortress Progression Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
        ],
        "abyss": [
            {
                "id": "abyss_misox_omen_currency",
                "name": {
                    "tr": "MisoxShiru 1.0 Omen & Currency Tavan Ağacı",
                    "en": "MisoxShiru 1.0 Omen & Currency Meta Tree",
                    "zh": "MisoxShiru 1.0 预兆与通货满配主流树",
                },
                "summary": {
                    "tr": "170+ harita testli meta rota: Amanamu (kara duman dışına çek!) + Vile Treasures: [2] Omens + Lord of the Pit: [2] Extension + Sprawling Rupture + Dark Depths ile maksimum Omen & Rare!",
                    "en": "170+ map tested meta: Amanamu (pull Void Rares out of cloud!) + Vile Treasures [2] Omens + Lord of the Pit [2] Extension + Sprawling Rupture + Dark Depths! (Swap 965→[3] Ulaman for high-Rarity builds.)",
                    "zh": "170+图实测主流满配：阿玛纳姆（黑雾怪拉出雾外杀！）+ 污秽宝藏 [2] 预兆 + 深渊领主 [2] 闭坑增幅 + 蔓延裂口 + 黑暗深渊！（高稀有度角色将965切为[3]乌拉曼开箱）。",
                },
                "goal_tags": ["build_auto", "currency_fast"],
                "seeds": [25005, 41515, 25524, 965, 64878, 3570, 48255, 35469, 46056, 26306, 43434, 59874, 6847, 53609, 28712, 25339, 4357],
                "choices": {965: 1, 25524: 2, 35469: 2},
                "source_credit": "MisoxShiru (170+ Abyss Maps Tested in 1.0)",
                "source_url": "https://youtu.be/Euogs6ywvmw",
                "secondary_url": "https://mobalytics.gg/poe-2/profile/misoxshiru/atlas-trees/0-5-5-misoxshiru-s-atlas-tree",
            },
            {
                "id": "abyss_ulaman_chests_craft",
                "name": {
                    "tr": "Ulaman Currency Sandığı & Desecrated Craft",
                    "en": "Ulaman Currency Chests & Desecrated Craft",
                    "zh": "乌拉曼纯通货箱与亵渎制作专精流",
                },
                "summary": {
                    "tr": "Balance of Power: [3] Ulaman + Strange Aversions + Ghastly Relics + Rotting Bones + Armaments of Evil ile dertsiz Currency sandıkları, T5 Desecrated Rare'ler ve Ancient kemikler!",
                    "en": "Locks [3] Ulaman + Strange Aversions + Ghastly Relics + Rotting Bones + Armaments of Evil for effortless Currency Chests, Abyssal Strongboxes, and Ancient Desecration bones.",
                    "zh": "锁定 [3] 乌拉曼 + 奇异厌恶 + 骇人遗物 + 腐朽之骨 + 邪恶军备，无脑开纯通货宝箱与深渊保险箱，稳定产远古亵渎骨头与 T5 亵渎黄装。",
                },
                "goal_tags": ["craft_desecrate", "xp_safe"],
                "seeds": [25005, 41515, 25524, 965, 48255, 35469, 46056, 26306, 43434, 59874, 6847, 53609],
                "choices": {965: 3, 25524: 2, 35469: 3},
                "source_credit": "ConquestCapped & MisoxShiru High-Rarity Ulaman Guide",
                "source_url": "https://conquestcapped.com/guides/path-of-exile-2/abyss-farming/",
                "secondary_url": "https://youtu.be/Euogs6ywvmw",
            },
            {
                "id": "abyss_depths_boss_rush",
                "name": {
                    "tr": "Abyssal Depths, Kulemak & Heart of the Well Rush",
                    "en": "Abyssal Depths, Kulemak & Heart of the Well Rush",
                    "zh": "深渊地渊首领、Kulemak 与源泉之心速刷流",
                },
                "summary": {
                    "tr": "Close to the Surface (Waystone & Tablet modları Depths içinde işler!), Abyssal Ire (%25 Lv78+ Boss & Incubator Queen), Blessing of the Source ve Vile Treasures: [3] Lineage Supports.",
                    "en": "Maximizes Depths chance, Close to the Surface (Waystone/Tablet mods apply inside Depths!), Abyssal Ire (+25% Lv78+ Boss), and Blessing of the Source 5-mod Heart of the Well jewels.",
                    "zh": "拉满地渊入口率、贴近地表（引路石与碑词缀在地渊内生效！）、深渊之怒（78+地渊首领与孵化女王）及源泉祝福满词缀宝珠。",
                },
                "goal_tags": ["boss_rush"],
                "seeds": [25005, 41515, 25524, 965, 64878, 3570, 6847, 53609, 4357, 43912, 28712, 25339],
                "choices": {965: 3, 25524: 3, 35469: 3},
                "source_credit": "ConquestCapped PoE 2 1.0 Abyssal Depths Boss Guide",
                "source_url": "https://conquestcapped.com/guides/path-of-exile-2/abyss-farming/",
                "secondary_url": "",
            },
        ],
        "breach": [
            {
                "id": "breach_unstable_catalyst_blast",
                "name": {
                    "tr": "Unstable Breach · Catalyst & Currency Hız Rotası",
                    "en": "Unstable Breach · Catalyst & Currency Speed Loop",
                    "zh": "不稳定裂痕 · 催化剂与通货极速刷图流",
                },
                "summary": {
                    "tr": "Reactive Hiveseeding TUZAĞINI atlar! Breeding Program: [1] Lavish + Shape the Chains: [1] Empower Rares + Reality Wound (+10 sn) + Growing Wealth (+5 Currency Womb) ile saf hız ve kâr.",
                    "en": "Strictly SKIPS Reactive Hiveseeding trap! Pairs Breeding Program [1] Lavish + Shape the Chains [1] Rare Effectiveness + Reality Wound (+10s) + Growing Wealth (+5 Currency Womb).",
                    "zh": "严格避开“反应性蜂巢播种”降速陷阱！组合繁育计划 [1] 奢华育胎 + 塑链 [1] 强化稀有 + 现实创口（+10秒）+ 财富增长（+5通货胎点）。",
                },
                "goal_tags": ["build_auto", "currency_fast"],
                "seeds": [4871, 63809, 53394, 57514, 21252, 29245, 48183, 16962],
                "banned": {7110},
                "choices": {4871: 1, 57514: 1},
                "source_credit": "ConquestCapped & Mobalytics 1.0 Breach Meta",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "breach_genesis_amulet_craft",
                "name": {
                    "tr": "Genesis Tree · +Skill Amulet & Breach Ring Craft",
                    "en": "Genesis Tree · +Skill Amulet & Breach Ring Craft",
                    "zh": "创生树 · 高阶项链与50%品质裂痕戒制作流",
                },
                "summary": {
                    "tr": "Diverse Control (her Womb +2 puan) + Exquisite Design (Amulet Womb +5) + Growing Wealth (Currency Womb +5) + Moment of Risk (+1 Lv Wombgift) ile üst düzey takı üretimi!",
                    "en": "Stacks Diverse Control (+2 all Wombs), Exquisite Design (+5 Amulet Womb), Growing Wealth (+5 Currency Womb), and Moment of Risk (+1 Wombgift level scaling) for elite jewellery.",
                    "zh": "叠满多元控制（全育胎+2点）、精巧设计（项链胎+5点）、财富增长（通货胎+5点）与风险时刻（育胎+1等级），专攻毕业项链与裂痕戒指。",
                },
                "goal_tags": ["craft_desecrate", "xp_safe"],
                "seeds": [4871, 21252, 53248, 29245, 63809, 53394, 57514, 36793],
                "banned": {7110},
                "choices": {4871: 2, 57514: 3},
                "source_credit": "Maxroll PoE 2 1.0 Genesis Tree Crafting Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "breach_xesht_vruun_stronghold",
                "name": {
                    "tr": "Xesht Stronghold, Vruun & Lineage Support Avı",
                    "en": "Xesht Stronghold, Vruun & Lineage Support Hunt",
                    "zh": "Xesht 要塞、维鲁恩首领与血脉辅助追猎流",
                },
                "summary": {
                    "tr": "Frantic Invasion (+%100 Vruun) + Study the Chains (+%50 Lineage Support) + Flesh Flower (Grasping Orchid/Mail) + Tear Open the Rift ile Stronghold ve boss ödüllerini katlar.",
                    "en": "Targets Vruun spawns (+100%), Study the Chains (+50% Lineage Supports), Flesh Flower (Grasping Mail unlock), and Tear Open the Rift Stronghold map juicing.",
                    "zh": "拉满维鲁恩刷新率（+100%）、研究锁链（+50%血脉辅助）、血肉之花（解锁紧握胸甲）与撕裂裂隙要塞强化。",
                },
                "goal_tags": ["boss_rush"],
                "seeds": [48183, 16962, 52868, 4871, 63809, 63846, 53394, 57514],
                "banned": {7110},
                "choices": {4871: 1, 57514: 1, 63846: 1},
                "source_credit": "ConquestCapped 1.0 Breach Stronghold & Boss Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
        ],
        "expedition": [
            {
                "id": "expedition_safe_grand_currency",
                "name": {
                    "tr": "Sıfır Riskli Grand Expedition & Sarı Currency Sandığı",
                    "en": "Zero-Risk Grand Expedition & Currency Chests",
                    "zh": "零风险大型远征与黄色通货箱稳刷流",
                },
                "summary": {
                    "tr": "Double or Nothing: [2] Nothing (0 tehlikeli Runic mod!) + Strategic Advantage: [2] -%20 Can + Steady Development: [2] +1 Patlayıcı + Cultivate the Sea: [1] Water (+%15 Sandık Currency)!",
                    "en": "Double or Nothing [2] (ZERO dangerous Runic mods!) + Strategic Advantage [2] (-20% HP) + Steady Development [2] (+1 Explosive) + Cultivate the Sea [1] Water (+15% Chest Currency)!",
                    "zh": "双倍或归零 [2]（完全不加危险符文词缀！）+ 战略优势 [2]（怪物少20%血）+ 稳步发展 [2]（+1炸药）+ 耕耘海洋 [1] 水域（联动+15%箱子通货）！",
                },
                "goal_tags": ["build_auto", "xp_safe"],
                "seeds": [182, 52933, 11295, 42673, 379, 12090, 33248],
                "choices": {182: 2, 52933: 2, 42673: 2, 379: 1, 12090: 2},
                "source_credit": "PoE 2 1.0 Safe Starter & Grand Expedition Meta",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "expedition_logbook_sown_seeds",
                "name": {
                    "tr": "Maksimum Logbook & Runic Mod Çarpanı (T15+)",
                    "en": "Max Logbook Rush & Runic Multiplier (T15+)",
                    "zh": "最大化远征日志与符文词缀叠乘流 (T15+)",
                },
                "summary": {
                    "tr": "Sown Seeds (Runic mod başına +%50 Logbook!) + Double or Nothing: [1] %25 Çift Mod + Gaining Traction (+%50 Rarity/Remnant) + Calculated Investment: [1] Power Rune ile Logbook yağmuru!",
                    "en": "Combines Sown Seeds (+50% Logbooks per Runic Mod!), Double or Nothing [1], Gaining Traction (+50% Rarity/Remnant), Steady Development (+1 Explosive), and Face the Past.",
                    "zh": "播撒种子（每条符文词缀+50%日志掉落！）+ 双倍或归零 [1] + 渐入佳境（每残骸+50%稀有度）+ 稳步发展（+1炸药），高配狂刷远征日志！",
                },
                "goal_tags": ["currency_fast", "boss_rush"],
                "seeds": [52933, 11918, 41292, 12090, 2098, 51877, 11295, 42673, 182],
                "choices": {52933: 2, 12090: 1, 51877: 1, 42673: 1, 182: 1},
                "source_credit": "Maxroll & Mobalytics 1.0 Expedition Logbook Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "expedition_verisium_runeforge",
                "name": {
                    "tr": "Farrow Liquid Verisium & Runeforging Craft",
                    "en": "Farrow Liquid Verisium & Runeforging Craft",
                    "zh": "法罗液态真银与符文锻造制作专精流",
                },
                "summary": {
                    "tr": "Feeling Lucky? (Farrow Liquid Verisium dükkanı) + Buried Ambition (Verisium Sentries) + Steady Development: [1] +1 Remnant + Gaining Traction ile maksimum Verisium cevheri.",
                    "en": "Targets Feeling Lucky? (unlocks Farrow's Liquid Verisium exchange), Buried Ambition (Verisium Sentries), +1 Verisium Remnant, and Calculated Investment [1] Power Rune.",
                    "zh": "点出试试手气（解锁法罗液态真银兑换）、埋藏野心（真银哨卫）、稳步发展 [1]（+1真银残骸）与精算投资，专刷符文锻造材料。",
                },
                "goal_tags": ["craft_desecrate"],
                "seeds": [33248, 16035, 52933, 12090, 2098, 51877, 11295],
                "choices": {52933: 1, 12090: 1, 51877: 1},
                "source_credit": "PoE 2 1.0 Farrow Runeforging & Verisium Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
        ],
        "delirium": [
            {
                "id": "delirium_liquid_emotions_anoint",
                "name": {
                    "tr": "Liquid Emotions & Pahalı Amulet Anoint Farmı",
                    "en": "Liquid Emotions & High-Tier Anoint Farm",
                    "zh": "高阶液态情感与项链涂油通货速刷流",
                },
                "summary": {
                    "tr": "I know your childhood fears (+%25 Liquid Emotion & %20 Ancient!) + You can't scare me anymore (Potent Emotions) + Recurring Nightmares: [1] +%30 Deliriousness ile en kârlı Anoint yağı rotası!",
                    "en": "Stacks I know your childhood fears (+25% Liquid Emotions & 20% Ancient!), Potent Boss Emotions, slower fog dissipation, and Recurring Nightmares [1] (+30% Deliriousness).",
                    "zh": "集齐童年恐惧（+25%液态情感且20%升远古！）、首领强效情感、迷雾缓散与重现噩梦 [1]（+30%谵妄度），专产高价项链涂油。",
                },
                "goal_tags": ["build_auto", "currency_fast", "craft_desecrate"],
                "seeds": [39508, 25235, 55251, 21420, 35968, 2311, 25571, 55418],
                "choices": {21420: 1, 55251: 3},
                "source_credit": "Maxroll & Mobalytics PoE 2 1.0 Delirium Emotion Meta",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "delirium_simulacrum_megalomaniac",
                "name": {
                    "tr": "Simulacrum Splinter, Kosis & 3-Mod Megalomaniac",
                    "en": "Simulacrum Splinters, Kosis & 3-Mod Megalomaniac",
                    "zh": "幻影门票碎片、Kosis 首领与3词缀妄想症宝珠流",
                },
                "summary": {
                    "tr": "Is this about me... or you? (Lv75+ Simulacrum Splinter & %10 3-Notable Megalomaniac!) + You thought you were free? (%100 Delirious ekstra Simulacrum) + Boss zaman durdurma (+10 sn).",
                    "en": "Unlocks Lv75+ Simulacrum Splinters & 10% 3-Notable Megalomaniac Jewels, extra Simulacrum transformations at 100% Deliriousness, and +10s Mirror timer pause on Unique kills.",
                    "zh": "解锁75+地图幻影碎片与10%三天赋妄想症宝珠、100%谵妄额外转化幻影，以及击杀暗金怪暂停镜子计时10秒。",
                },
                "goal_tags": ["boss_rush"],
                "seeds": [39508, 11083, 43672, 25235, 55251, 21420, 2311, 58666, 41958, 62042],
                "choices": {21420: 1, 55251: 2},
                "source_credit": "ConquestCapped 1.0 Simulacrum & Boss Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "delirium_wide_fog_chain",
                "name": {
                    "tr": "Geniş Sis Zinciri (+4 Harita) & Fracturing Mirror XP",
                    "en": "Wide Fog Chain (+4 Maps) & Fracturing Mirror XP",
                    "zh": "大范围迷雾连环扩散（+4图）与安全刷怪流",
                },
                "summary": {
                    "tr": "Recurring Nightmares: [2] +4 Harita Sis Yayılımı + There's nowhere to hide + +%50 Fracturing Mirrors ile aşırı hasar azaltması olmadan kesintisiz yoğun sis haritalaması.",
                    "en": "Uses Recurring Nightmares [2] (+4 Map Fog Spread), full Simulacrum ring spread, and +50% Fracturing Mirrors for dense, smooth continuous Fog mapping.",
                    "zh": "利用重现噩梦 [2]（迷雾多扩散+4张图）、幻影周边全扩散与 +50% 碎裂之镜，在不堆过高怪物减伤的前提下无限连刷高密度雾图。",
                },
                "goal_tags": ["xp_safe"],
                "seeds": [55251, 21420, 39508, 58666, 41113, 55418, 2311, 35968],
                "choices": {21420: 2, 55251: 1},
                "source_credit": "Mobalytics PoE 2 1.0 Continuous Fog Mapping",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
        ],
        "ritual": [
            {
                "id": "ritual_omen_reroll_jackpot",
                "name": {
                    "tr": "Omen Jackpot, Queen's Ritual & Reroll Motoru",
                    "en": "Omen Jackpot, Queen's Ritual & Reroll Engine",
                    "zh": "高价预兆大奖、女王仪式与重洗引擎流",
                },
                "summary": {
                    "tr": "Tempting Offers (+1 Reroll) + Magnanimous Offerings (%20 Bedava Reroll) + Patient Devotion (-%50 Defer ücreti!) + Mysterious Rites (Queen's Ritual +10 Omen!) + Traveller's Woe: [3] Tainted!",
                    "en": "Stacks Tempting Offers (+1 Reroll), Magnanimous Offerings (20% Free Reroll), Patient Devotion (-50% Defer cost & 50% faster return!), Mysterious Rites (+10 Omens!), and [3] Tainted Belts!",
                    "zh": "集齐诱人提议（+1重洗）、慷慨供奉（20%免费重洗）、虔诚耐心（延后费用减半且更快重现！）、神秘仪式（女王仪式+10预兆！）与 [3] 秽染腰带大奖池！",
                },
                "goal_tags": ["build_auto", "currency_fast", "craft_desecrate"],
                "seeds": [62548, 50899, 15208, 41045, 57558, 20223, 39561, 62860, 58867],
                "choices": {20223: 2, 39561: 3},
                "source_credit": "Maxroll & MisoxShiru 1.0 Ritual Omen Meta",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "ritual_king_audience_rush",
                "name": {
                    "tr": "King in the Mists & Audience with the King Rush",
                    "en": "King in the Mists & Audience with the King Rush",
                    "zh": "迷雾之王门票（觐见国王）与无名仪式速刷流",
                },
                "summary": {
                    "tr": "Royal Tithe (+%15 Audience ilerlemesi) + Prayer and Pledge (harcanan Tribute'un %10'u Audience barına!) + Hour of the Nameless + Ongoing Chants ile en hızlı King in the Mists bileti!",
                    "en": "Combines Royal Tithe (+15% Audience progress), Prayer and Pledge (10% of spent Tribute fuels Audience!), Hour of the Nameless chase Uniques, and +1 Rite map duration.",
                    "zh": "皇家什一税（+15%觐见进度）+ 祈祷与誓言（消费贡品的10%同步充能觐见进度！）+ 无名时刻珍贵暗金 + 仪式持续场次+1，极速产出迷雾之王门票！",
                },
                "goal_tags": ["boss_rush"],
                "seeds": [50796, 62996, 58461, 17452, 62548, 64959, 15208, 41045, 26375],
                "choices": {20223: 2, 39561: 4},
                "source_credit": "Mobalytics PoE 2 1.0 Pinnacle King in the Mists Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "ritual_safe_tribute_spirits",
                "name": {
                    "tr": "Güvenli Yüksek Tribute & Wildwood/Azmeri Sinerjisi",
                    "en": "Safe High-Tribute & Wildwood/Azmeri Synergy",
                    "zh": "稳健高贡品池与荒林/阿兹梅里联动流",
                },
                "summary": {
                    "tr": "Invigorated Sacrifices: [1] Güvenli Tribute + Reborn in Shadow (+%40 Magic/Rare) + From the Mists + Between Two Worlds + Ancient Enmities (+%25 Possessed Tribute) ile risksiz dev Tribute.",
                    "en": "Uses Invigorated Sacrifices [1] (zero extra hazard damage!), Reborn in Shadow, Wildwood monsters/wisps, Patient Devotion, and +1 Reroll for safe, huge Tribute every map.",
                    "zh": "选用振奋献祭 [1]（零额外祭坛伤害！）、暗影重生、迷雾荒林怪群与妖精赋能、延后半价及+1重洗，稳健无痛拉满每图贡品总量。",
                },
                "goal_tags": ["xp_safe"],
                "seeds": [41045, 57558, 20223, 62548, 15208, 27588, 33554, 50899],
                "choices": {20223: 1},
                "source_credit": "PoE 2 1.0 Safe Ritual & Azmeri Synergy Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
        ],
        "temple": [
            {
                "id": "temple_t4_vault_currency",
                "name": {
                    "tr": "Tier-4 Oda, Double Corrupt & Vault Currency Rush",
                    "en": "Tier-4 Rooms, Double Corrupt & Vault Currency Rush",
                    "zh": "T4双瓦神庙房与金库通货复制速刷流",
                },
                "summary": {
                    "tr": "Transcendent Progress (Tier 4 odaları açar!) + Training and Preparation (+1 Alan Lv) + Riches of the Empire (%15 Currency kopyalama!) + Atziri's Assets: [3] Temple Currency!",
                    "en": "Unlocks Tier-4 Temple Rooms (Transcendent Progress), +1 Temple Area Level, Efficient Arteries (+15% 4-link room effect), Riches of the Empire (15% currency dupe!), and [3] Temple Currency!",
                    "zh": "解锁 T4 顶级神庙房间（超凡进程）、神庙区域等级+1、高效动脉、帝国财富（15%神庙通货双倍复制！）与阿兹里资产 [3] 神庙通货！",
                },
                "goal_tags": ["build_auto", "currency_fast", "craft_desecrate"],
                "seeds": [63159, 62606, 9471, 2270, 20973, 13222, 6151, 14731],
                "choices": {6151: 3},
                "source_credit": "Maxroll & Mobalytics 1.0 Vaal Temple T4 Meta",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "temple_architect_atziri_boss",
                "name": {
                    "tr": "Atziri Pinnacle Boss, Medallion & Architect Rush",
                    "en": "Atziri Pinnacle Boss, Medallion & Architect Rush",
                    "zh": "阿兹里终局首领、奖章续航与建筑师速刷流",
                },
                "summary": {
                    "tr": "Stolen Authority (+%35 Medallion) + The Lost Architect (Zantipi's Medallion) + Bloodrite Vestments (Sacrificial Regalia) + Atziri's Assets: [4] %20 Ekstra Atziri Unique!",
                    "en": "Stacks Stolen Authority (+35% Medallions), The Lost Architect (Zantipi's Medallion), +1 Temple Level, Bloodrite Vestments, and Atziri's Assets [4] (20% extra Atziri Unique!).",
                    "zh": "窃取权威（+35%奖章）+ 迷失建筑师（赞提皮奖章）+ 神庙+1等级 + 血祭华服 + 阿兹里资产 [4]（20%额外阿兹里专属暗金）！",
                },
                "goal_tags": ["boss_rush"],
                "seeds": [50623, 1126, 63159, 20973, 6151, 13222, 62606, 9471],
                "choices": {6151: 4},
                "source_credit": "PoE 2 1.0 Atziri & Xipocado Boss Rush Guide",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
            {
                "id": "temple_restricted_beacon_farm",
                "name": {
                    "tr": "Restricted Rooms & Vaal Beacon Harita Yoğunluğu",
                    "en": "Restricted Rooms & Vaal Beacon Map Juicer",
                    "zh": "受限特殊房间保护与地图瓦尔信标刷怪流",
                },
                "summary": {
                    "tr": "Protected Treasures + Expanded Designs (+1 Restricted Room) + Royal Prerogative (%15 yıkılma koruması) + Patrolling Legions & Loyal Gatekeepers ile harita içi Vaal Beacon ganimeti.",
                    "en": "Combines Expanded Designs (+1 Restricted Room), Protected Treasures (+50% chests), Royal Prerogative (destabilisation protection), and Vaal Beacon Unique/Essence monsters in maps.",
                    "zh": "扩展设计（建筑师后多放1个受限房间）+ 守护宝藏 + 皇家特权（防坍塌）+ 地图内瓦尔信标额外暗金/精华怪，兼顾跑图经验与神庙建设。",
                },
                "goal_tags": ["xp_safe"],
                "seeds": [40651, 56804, 32210, 48293, 16211, 18154, 20160, 20479],
                "choices": {},
                "source_credit": "PoE 2 1.0 Vaal Beacon & Restricted Room Strategy",
                "source_url": "https://poe2db.tw/atlas-skill-tree/",
                "secondary_url": "",
            },
        ],
    }

    start_id = int(tdoc["start_id"])
    presets_out: list[dict[str, Any]] = []
    for sp in specs[tid]:
        alloc = connect_steiner_path(
            tdoc,
            sp["seeds"],
            cap=cap,
            banned_ids=set(sp.get("banned") or ()),
        )
        pts = len(set(alloc) - {start_id})
        assert 0 < pts <= cap, f"{tid}/{sp['id']} invalid pts={pts} (cap={cap})"

        # Keep selected_choices for all choice nodes included in alloc (plus explicit choices)
        raw_ch: dict[int, int] = {int(k): int(v) for k, v in (sp.get("choices") or {}).items()}
        for nid in alloc:
            nd_guide = nodes_out.get(str(nid))
            if nd_guide and nd_guide.get("is_choice") and nid not in raw_ch:
                raw_ch[nid] = int(nd_guide.get("default_choice") or 1)

        presets_out.append({
            "id": sp["id"],
            "name": sp["name"],
            "summary": sp["summary"],
            "goal_tags": list(sp["goal_tags"]),
            "points": pts,
            "cap": cap,
            "allocated_node_ids": alloc,
            "selected_choices": {str(k): v for k, v in sorted(raw_ch.items())},
            "source_credit": sp["source_credit"],
            "source_url": sp["source_url"],
            "secondary_url": sp.get("secondary_url", ""),
        })
    return presets_out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build offline atlas_tree_guides.json.")
    parser.add_argument(
        "--scratch-dir",
        type=Path,
        default=SWARM_SCRATCH_DIR,
        help="Optional directory with per-tree research JSON files (falls back to existing --out file).",
    )
    parser.add_argument("--out", type=Path, default=OUT_PATH, help="Output atlas_tree_guides.json path.")
    parser.add_argument("--no-cn-fetch", action="store_true", help="Skip live PoE2DB data_cn.json fetch.")
    args = parser.parse_args(argv)

    doc = build_guides(
        scratch_dir=args.scratch_dir,
        existing_out_path=args.out if args.out.is_file() else OUT_PATH,
        fetch_cn=not args.no_cn_fetch,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total_nodes = sum(len(t["nodes"]) for t in doc["trees"].values())
    total_choices = sum(
        sum(1 for n in t["nodes"].values() if n["is_choice"])
        for t in doc["trees"].values()
    )
    total_presets = sum(len(t["presets"]) for t in doc["trees"].values())
    print(
        f"Wrote {args.out} ({args.out.stat().st_size} bytes): "
        f"{total_nodes} Keystone/Notable guides, {total_choices} Choice Keystones, {total_presets} connected presets."
    )
    for tid, tdata in doc["trees"].items():
        pts_str = ", ".join(f"{p['id']}={p['points']}/{p['cap']}" for p in tdata["presets"])
        print(f"  - {tid:10s}: {len(tdata['nodes']):3d} guides | presets: {pts_str}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

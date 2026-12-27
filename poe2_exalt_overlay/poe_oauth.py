"""Official GGG OAuth 2.1 (PKCE Public Client) & Path of Exile 2 Character Sync Engine.

Implements Grinding Gear Games' official OAuth 2.1 Public Client specification:
- Authorization endpoint: https://www.pathofexile.com/oauth/authorize (PKCE S256)
- Token endpoint:         https://www.pathofexile.com/oauth/token (authorization_code & refresh_token)
- API server:             https://api.pathofexile.com
  - GET /profile
  - GET /account/leagues/poe2
  - GET /character/poe2
  - GET /character/poe2/{name}

Strictly follows GGG Developer Guidelines:
- Public desktop client with PKCE (S256) and local loopback redirect URI (127.0.0.1 / localhost).
- Never embeds or spoofs third-party client IDs; uses the user-configured GGG OAuth Client ID.
- Identifiable User-Agent: ``OAuth {client_id}/{version} (contact: ...)``.
- Dynamic ``X-Rate-Limit-*`` and ``Retry-After`` compliance + 4xx halt guard.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import secrets
import struct
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urlencode, urlparse

import httpx

from . import __version__
from .build_profile import (
    BUILD_PRESETS,
    DAMAGE_TYPE_KEYS,
    BuildProfile,
    aggregate_equipped_profile,
)
from .config import get_config_dir
from .item_parser import clean_trade_markup, parse_item_text, parse_trade_api_item
from .models import ParsedItem
from .notable_passives import all_notables
from .trade_client import RateLimiter, RateLimitWaitError

OAUTH_AUTHORIZE_URL = "https://www.pathofexile.com/oauth/authorize"
OAUTH_TOKEN_URL = "https://www.pathofexile.com/oauth/token"
POE_API_BASE_URL = "https://api.pathofexile.com"
DEFAULT_OAUTH_REDIRECT_URI = "http://127.0.0.1:45678/callback"
OAUTH_SCOPES: tuple[str, ...] = (
    "account:profile",
    "account:leagues",
    "account:characters",
)

# GGG PoE 2 equipment inventoryId -> internal SLOT_ORDER key
_EQUIP_SLOT_MAP: dict[str, str] = {
    "Weapon": "Silah (Ana El)",
    "Offhand": "İkinci El",
    "Weapon2": "Silah II (Ana El)",
    "Offhand2": "İkinci El II",
    "Weapon3": "Silah III (Ana El)",
    "Offhand3": "İkinci El III",
    "Helm": "Kask",
    "BodyArmour": "Zırh",
    "Gloves": "Eldiven",
    "Boots": "Çizme",
    "Amulet": "Kolye",
    "Ring": "Yüzük 1",
    "Ring2": "Yüzük 2",
    "Ring3": "Diğer Ekipman",
    "Belt": "Kemer",
}

# PoE 2 1.0 base classes & ascendancies -> (base_class_name, class_byte, ascendancy_byte, preset_hint)
_POE2_CLASS_META: dict[str, tuple[str, int, int, str]] = {
    "ranger": ("Ranger", 2, 0, "deadeye_lightning"),
    "deadeye": ("Ranger", 2, 1, "deadeye_lightning"),
    "pathfinder": ("Ranger", 2, 2, "custom"),
    "warrior": ("Warrior", 1, 0, "titan_slam"),
    "titan": ("Warrior", 1, 1, "titan_slam"),
    "warbringer": ("Warrior", 1, 2, "titan_slam"),
    "smith of kitava": ("Warrior", 1, 3, "titan_slam"),
    "witch": ("Witch", 3, 0, "witch_minions"),
    "infernalist": ("Witch", 3, 1, "witch_minions"),
    "blood mage": ("Witch", 3, 2, "custom"),
    "lich": ("Witch", 3, 3, "witch_minions"),
    "sorceress": ("Sorceress", 4, 0, "stormweaver_es"),
    "stormweaver": ("Sorceress", 4, 1, "stormweaver_es"),
    "chronomancer": ("Sorceress", 4, 2, "stormweaver_es"),
    "mercenary": ("Mercenary", 5, 0, "custom"),
    "witchhunter": ("Mercenary", 5, 1, "custom"),
    "gemling legionnaire": ("Mercenary", 5, 2, "custom"),
    "tactician": ("Mercenary", 5, 3, "custom"),
    "monk": ("Monk", 6, 0, "invoker_crit"),
    "invoker": ("Monk", 6, 1, "invoker_crit"),
    "acolyte of chayula": ("Monk", 6, 2, "invoker_crit"),
    "huntress": ("Huntress", 7, 0, "deadeye_lightning"),
    "amazon": ("Huntress", 7, 1, "deadeye_lightning"),
    "ritualist": ("Huntress", 7, 2, "custom"),
    "duelist": ("Duelist", 8, 0, "custom"),
    "master at arms": ("Duelist", 8, 1, "custom"),
    "gladiator": ("Duelist", 8, 2, "custom"),
    "druid": ("Druid", 9, 0, "custom"),
    "shaman": ("Druid", 9, 1, "custom"),
    "oracle": ("Druid", 9, 2, "custom"),
    "shadow": ("Shadow", 10, 0, "invoker_crit"),
    "assassin": ("Shadow", 10, 1, "invoker_crit"),
    "templar": ("Templar", 11, 0, "custom"),
    "marauder": ("Marauder", 12, 0, "titan_slam"),
}

_ALLOCATES_RE = re.compile(r"Allocates\s+(.+)$", re.IGNORECASE)


class PoEOAuthError(RuntimeError):
    """Raised on OAuth 2.1 authorization, token, or PoE 2 Character API failures."""

    def __init__(self, message: str, *, status_code: int = 0, auth_expired: bool = False) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.auth_expired = auth_expired


def _b64url_nopad(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE (code_verifier, code_challenge) using S256."""
    verifier = _b64url_nopad(secrets.token_bytes(32))
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = _b64url_nopad(digest)
    return verifier, challenge


def normalize_redirect_uri(raw_uri: str) -> tuple[str, str, int, str]:
    """Validate and parse a local loopback redirect URI -> (clean_uri, host, port, path)."""
    text = (raw_uri or "").strip() or DEFAULT_OAUTH_REDIRECT_URI
    parsed = urlparse(text)
    scheme = (parsed.scheme or "http").lower()
    host = (parsed.hostname or "127.0.0.1").lower()
    if scheme != "http" or host not in ("127.0.0.1", "localhost"):
        raise PoEOAuthError(
            "GGG Public OAuth istemcisi için Redirect URI yalnızca http://127.0.0.1:<port>/... veya http://localhost:<port>/... olmalıdır."
        )
    port = parsed.port or 45678
    if not (1024 <= int(port) <= 65535):
        raise PoEOAuthError("OAuth Redirect URI portu 1024–65535 aralığında olmalıdır.")
    path = parsed.path or "/callback"
    if not path.startswith("/"):
        path = f"/{path}"
    clean_uri = f"http://{host}:{int(port)}{path}"
    return clean_uri, host, int(port), path


def build_authorize_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: tuple[str, ...] = OAUTH_SCOPES,
) -> str:
    cid = (client_id or "").strip()
    if not cid:
        raise PoEOAuthError("GGG OAuth Client ID boş olamaz.")
    clean_redirect, _h, _p, _path = normalize_redirect_uri(redirect_uri)
    params = {
        "client_id": cid,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": state,
        "redirect_uri": clean_redirect,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{OAUTH_AUTHORIZE_URL}?{urlencode(params, quote_via=quote)}"


def encode_poe2_passive_tree_url(
    passive_hashes: list[int],
    *,
    char_class: str = "",
    weapon_set_passives: dict[int, list[int]] | None = None,
) -> str:
    """Encode allocated PoE 2 passive hashes into an official Version 7 passive-skill-tree URL."""
    meta = _POE2_CLASS_META.get((char_class or "").strip().lower())
    cls_byte = meta[1] if meta else 0
    asc_byte = meta[2] if meta else 0

    ws_map: dict[int, int] = {}
    if weapon_set_passives:
        for set_idx, nodes in weapon_set_passives.items():
            if set_idx in (1, 2, 3):
                for nid in nodes:
                    if 0 <= int(nid) <= 65535:
                        ws_map[int(nid)] = int(set_idx)

    ordered: list[int] = []
    seen: set[int] = set()
    for raw_h in passive_hashes:
        try:
            nid = int(raw_h)
        except (TypeError, ValueError):
            continue
        if 0 <= nid <= 65535 and nid not in seen:
            seen.add(nid)
            ordered.append(nid)
    for nid in ws_map:
        if nid not in seen:
            seen.add(nid)
            ordered.append(nid)

    buf = bytearray(struct.pack(">IBBH", 7, cls_byte, asc_byte, len(ordered)))
    for nid in ordered:
        wset = ws_map.get(nid, 0)
        if wset in (1, 2, 3):
            buf.extend(struct.pack(">HHB", nid, 0x0001, wset))
        else:
            buf.extend(struct.pack(">HH", nid, 0x0000))
    slug = base64.urlsafe_b64encode(bytes(buf)).decode("ascii")
    return f"https://pathofexile2.com/game/passive-skill-tree/{slug}"


@dataclass
class OAuthTokenState:
    client_id: str = ""
    access_token: str = ""
    refresh_token: str = ""
    token_type: str = "bearer"
    scope: str = ""
    username: str = ""
    sub: str = ""
    expires_at: float = 0.0
    obtained_at: float = 0.0

    def is_authenticated(self) -> bool:
        return bool(self.access_token and self.client_id)

    def needs_refresh(self, now: float | None = None) -> bool:
        if not self.access_token:
            return True
        if self.expires_at <= 0:
            return False
        ts = time.time() if now is None else now
        return ts >= (self.expires_at - 120.0)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OAuthTokenState:
        if not isinstance(data, dict):
            return cls()
        return cls(
            client_id=str(data.get("client_id") or "").strip(),
            access_token=str(data.get("access_token") or "").strip(),
            refresh_token=str(data.get("refresh_token") or "").strip(),
            token_type=str(data.get("token_type") or "bearer").strip(),
            scope=str(data.get("scope") or "").strip(),
            username=str(data.get("username") or "").strip(),
            sub=str(data.get("sub") or "").strip(),
            expires_at=float(data.get("expires_at") or 0.0),
            obtained_at=float(data.get("obtained_at") or 0.0),
        )


@dataclass
class PoECharacterSummary:
    id: str = ""
    name: str = ""
    char_class: str = ""
    league: str = "Standard"
    level: int = 1
    experience: int = 0
    current: bool = False
    expired: bool = False
    deleted: bool = False

    def display_label(self) -> str:
        cls = self.char_class or "?"
        return f"{self.name} · {cls} (Lv {self.level})"

    def compact_dock_label(self) -> str:
        return f"{self.name} ({self.level})"

    @classmethod
    def from_api(cls, obj: dict[str, Any]) -> PoECharacterSummary:
        return cls(
            id=str(obj.get("id") or "").strip(),
            name=str(obj.get("name") or "").strip(),
            char_class=str(obj.get("class") or "").strip(),
            league=str(obj.get("league") or "Standard").strip() or "Standard",
            level=max(1, int(obj.get("level") or 1)),
            experience=max(0, int(obj.get("experience") or 0)),
            current=bool(obj.get("current", False)),
            expired=bool(obj.get("expired", False)),
            deleted=bool(obj.get("deleted", False)),
        )


@dataclass
class SyncedSkillGroup:
    name: str
    level: int = 0
    quality: int = 0
    spirit_reservation: str = ""
    supports: list[str] = field(default_factory=list)
    icon_url: str = ""

    def summary_text(self) -> str:
        lv = f" Lv{self.level}" if self.level > 0 else ""
        sup = f" [{', '.join(self.supports)}]" if self.supports else ""
        return f"{self.name}{lv}{sup}"


@dataclass
class SyncedCharacter:
    name: str = ""
    char_class: str = ""
    base_class: str = ""
    ascendancy_class: str = ""
    league: str = ""
    level: int = 1
    experience: int = 0
    account_name: str = ""
    synced_at: str = ""
    equipped_by_slot: dict[str, ParsedItem] = field(default_factory=dict)
    jewels: list[ParsedItem] = field(default_factory=list)
    skills: list[SyncedSkillGroup] = field(default_factory=list)
    passive_hashes: list[int] = field(default_factory=list)
    weapon_set_passives: dict[int, list[int]] = field(default_factory=dict)
    quest_stats: list[str] = field(default_factory=list)
    anoint_notable_id: int | None = None
    anoint_notable_name: str = ""

    def compact_dock_label(self) -> str:
        if not self.name:
            return ""
        return f"{self.name} ({self.level})"

    def header_label(self) -> str:
        if not self.name:
            return ""
        cls = self.ascendancy_class or self.char_class or self.base_class
        return f"{self.name} · {cls} (Lv {self.level})" if cls else f"{self.name} (Lv {self.level})"

    def allocated_passive_set(self) -> set[int]:
        out = set(self.passive_hashes)
        for nodes in self.weapon_set_passives.values():
            out.update(nodes)
        return out

    def weapon_set_node_map(self) -> dict[int, int]:
        out: dict[int, int] = {}
        for set_idx, nodes in self.weapon_set_passives.items():
            if set_idx in (1, 2, 3):
                for nid in nodes:
                    out[int(nid)] = int(set_idx)
        return out

    def passive_tree_url(self) -> str:
        return encode_poe2_passive_tree_url(
            self.passive_hashes,
            char_class=self.char_class,
            weapon_set_passives=self.weapon_set_passives,
        )

    def recommended_ascendancy_preset(self) -> str:
        """Recommend next Trial preset based on character level and ascendancy state."""
        if not self.ascendancy_class and self.level < 45:
            return "barya_asc2"
        if self.level >= 75:
            return "barya_asc4"
        if self.level >= 60:
            return "barya_asc3"
        return "barya_asc2"

    def to_build_profile(self, base: BuildProfile | None = None) -> BuildProfile:
        prof = aggregate_equipped_profile(self.equipped_by_slot, base=base)
        meta = _POE2_CLASS_META.get((self.char_class or "").strip().lower())
        preset_hint = meta[3] if meta else "custom"
        prof.name = f"{self.name} ({self.char_class})" if self.char_class else self.name
        prof.char_class = self.char_class or prof.char_class
        prof.level = max(1, min(100, int(self.level or 1)))
        prof.source = "oauth"
        if (not prof.preset_key or prof.preset_key == "custom") and preset_hint in BUILD_PRESETS:
            prof.preset_key = preset_hint

        # Enrich DNA from socketed active skills when gear alone didn't signal spell/minion/totem/element
        skill_blob = " ".join(
            f"{sg.name} {' '.join(sg.supports)}".lower() for sg in self.skills
        )
        dmg = list(prof.damage_types)
        tags = list(prof.playstyle_tags)
        if any(tok in skill_blob for tok in ("skeletal", "zombie", "srs", "raging spirit", "spectre", "companion", "minion")):
            if "minion" not in tags:
                tags.append("minion")
        if any(tok in skill_blob for tok in ("totem", "ballista", "ancestral")):
            if "totem" not in tags:
                tags.append("totem")
        if any(tok in skill_blob for tok in ("spark", "arc", "lightning", "tempest", "electro", "storm", "shock")):
            if "lightning" not in dmg:
                dmg.append("lightning")
        if any(tok in skill_blob for tok in ("frost", "ice", "cold", "comet", "glacial", "freeze")):
            if "cold" not in dmg:
                dmg.append("cold")
        if any(tok in skill_blob for tok in ("flame", "fire", "incinerate", "ember", "infernal", "ignite")):
            if "fire" not in dmg:
                dmg.append("fire")
        if any(tok in skill_blob for tok in ("chaos", "hexblast", "contagion", "essence drain", "poison", "plague")):
            if "chaos" not in dmg:
                dmg.append("chaos")
        if "shaman" in (self.char_class or "").lower() and "shaman_bonded" not in tags:
            tags.append("shaman_bonded")
        prof.damage_types = [k for k in DAMAGE_TYPE_KEYS if k in dmg]
        prof.playstyle_tags = tags
        return prof

    def to_cache_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "char_class": self.char_class,
            "base_class": self.base_class,
            "ascendancy_class": self.ascendancy_class,
            "league": self.league,
            "level": self.level,
            "experience": self.experience,
            "account_name": self.account_name,
            "synced_at": self.synced_at,
            "equipped_raw": {
                slot: item.raw_text
                for slot, item in self.equipped_by_slot.items()
                if item and item.raw_text
            },
            "equipped_icons": {
                slot: item.icon_url
                for slot, item in self.equipped_by_slot.items()
                if item and item.icon_url
            },
            "jewels_raw": [j.raw_text for j in self.jewels if j and j.raw_text],
            "skills": [asdict(s) for s in self.skills],
            "passive_hashes": list(self.passive_hashes),
            "weapon_set_passives": {str(k): list(v) for k, v in self.weapon_set_passives.items()},
            "quest_stats": list(self.quest_stats),
            "anoint_notable_id": self.anoint_notable_id,
            "anoint_notable_name": self.anoint_notable_name,
        }

    @classmethod
    def from_cache_dict(cls, data: dict[str, Any]) -> SyncedCharacter | None:
        if not isinstance(data, dict) or not str(data.get("name") or "").strip():
            return None
        eq_map: dict[str, ParsedItem] = {}
        icons = data.get("equipped_icons") if isinstance(data.get("equipped_icons"), dict) else {}
        raw_eq = data.get("equipped_raw") if isinstance(data.get("equipped_raw"), dict) else {}
        for slot, raw_txt in raw_eq.items():
            if not isinstance(raw_txt, str) or not raw_txt.strip():
                continue
            try:
                parsed = parse_item_text(raw_txt)
                if slot in icons and isinstance(icons[slot], str) and icons[slot]:
                    parsed.icon_url = icons[slot]
                eq_map[str(slot)] = parsed
            except Exception:
                continue
        jewels: list[ParsedItem] = []
        for jtxt in data.get("jewels_raw") or []:
            if isinstance(jtxt, str) and jtxt.strip():
                try:
                    jewels.append(parse_item_text(jtxt))
                except Exception:
                    continue
        skills: list[SyncedSkillGroup] = []
        for s_obj in data.get("skills") or []:
            if isinstance(s_obj, dict) and s_obj.get("name"):
                skills.append(
                    SyncedSkillGroup(
                        name=str(s_obj.get("name") or ""),
                        level=int(s_obj.get("level") or 0),
                        quality=int(s_obj.get("quality") or 0),
                        spirit_reservation=str(s_obj.get("spirit_reservation") or ""),
                        supports=[str(x) for x in (s_obj.get("supports") or []) if str(x)],
                        icon_url=str(s_obj.get("icon_url") or ""),
                    )
                )
        ws_passives: dict[int, list[int]] = {}
        raw_ws = data.get("weapon_set_passives")
        if isinstance(raw_ws, dict):
            for k, v in raw_ws.items():
                try:
                    sk = int(k)
                except (TypeError, ValueError):
                    continue
                if sk in (1, 2, 3) and isinstance(v, list):
                    ws_passives[sk] = [int(n) for n in v if isinstance(n, (int, float))]
        return cls(
            name=str(data.get("name") or "").strip(),
            char_class=str(data.get("char_class") or "").strip(),
            base_class=str(data.get("base_class") or "").strip(),
            ascendancy_class=str(data.get("ascendancy_class") or "").strip(),
            league=str(data.get("league") or "").strip(),
            level=max(1, int(data.get("level") or 1)),
            experience=max(0, int(data.get("experience") or 0)),
            account_name=str(data.get("account_name") or "").strip(),
            synced_at=str(data.get("synced_at") or "").strip(),
            equipped_by_slot=eq_map,
            jewels=jewels,
            skills=skills,
            passive_hashes=[int(n) for n in (data.get("passive_hashes") or []) if isinstance(n, (int, float))],
            weapon_set_passives=ws_passives,
            quest_stats=[str(x) for x in (data.get("quest_stats") or []) if str(x)],
            anoint_notable_id=(int(data["anoint_notable_id"]) if data.get("anoint_notable_id") is not None else None),
            anoint_notable_name=str(data.get("anoint_notable_name") or ""),
        )


def _map_equipment_slot(item_obj: dict[str, Any], parsed: ParsedItem) -> str | None:
    inv_id = str(item_obj.get("inventoryId") or "").strip()
    if inv_id in _EQUIP_SLOT_MAP:
        return _EQUIP_SLOT_MAP[inv_id]
    if inv_id == "Flask":
        try:
            x = int(item_obj.get("x") or 0)
        except (TypeError, ValueError):
            x = 0
        if x == 0:
            return "Mana Şişesi" if parsed.item_class == "Mana Flasks" else "Can Şişesi"
        if x == 1:
            return "Can Şişesi" if parsed.item_class == "Life Flasks" else "Mana Şişesi"
        if 2 <= x <= 4:
            return f"Tılsım {x - 1}"
    if inv_id in ("Brequel", "Charm"):
        try:
            x = int(item_obj.get("x") or 0)
        except (TypeError, ValueError):
            x = 0
        if 0 <= x <= 2:
            return f"Tılsım {x + 1}"
    return None


def _parse_skill_groups(raw_skills: Any) -> list[SyncedSkillGroup]:
    if not isinstance(raw_skills, list):
        return []
    out: list[SyncedSkillGroup] = []
    for sk in raw_skills:
        if not isinstance(sk, dict):
            continue
        active_obj: dict[str, Any] = sk
        raw_supports: list[Any] = []

        if isinstance(sk.get("skill"), dict):
            active_obj = sk["skill"]
            raw_supports = list(sk.get("allSupports") or sk.get("supports") or active_obj.get("socketedItems") or [])
        elif isinstance(sk.get("allGems"), list) and sk["allGems"]:
            gems = [g for g in sk["allGems"] if isinstance(g, dict)]
            if not gems:
                continue
            actives = [g for g in gems if not g.get("support")]
            active_obj = actives[0] if actives else gems[0]
            raw_supports = [g for g in gems if g is not active_obj]
        else:
            raw_supports = list(sk.get("socketedItems") or sk.get("allSupports") or sk.get("supports") or [])

        name = clean_trade_markup(
            str(active_obj.get("typeLine") or active_obj.get("baseType") or active_obj.get("name") or "")
        ).strip()
        if not name:
            continue
        lvl = 0
        qual = 0
        spirit_res = ""
        for prop in active_obj.get("properties") or []:
            if not isinstance(prop, dict):
                continue
            pname = clean_trade_markup(str(prop.get("name") or "")).strip().lower()
            vals = prop.get("values") or []
            v0 = clean_trade_markup(str(vals[0][0])) if (vals and isinstance(vals[0], (list, tuple)) and vals[0]) else ""
            if pname == "level" and v0:
                m = re.search(r"\d+", v0)
                if m:
                    lvl = int(m.group(0))
            elif pname == "quality" and v0:
                m = re.search(r"\d+", v0)
                if m:
                    qual = int(m.group(0))
            elif "reservation" in pname and v0:
                spirit_res = v0
        supports: list[str] = []
        for sup in raw_supports:
            if not isinstance(sup, dict):
                continue
            sname = clean_trade_markup(str(sup.get("typeLine") or sup.get("baseType") or sup.get("name") or "")).strip()
            if sname:
                supports.append(sname)
        icon = str(active_obj.get("icon") or sk.get("icon") or "").strip()
        out.append(
            SyncedSkillGroup(
                name=name,
                level=lvl,
                quality=qual,
                spirit_reservation=spirit_res,
                supports=supports,
                icon_url=icon,
            )
        )
    return out


def _detect_amulet_anoint(amulet: ParsedItem | None) -> tuple[int | None, str]:
    if amulet is None:
        return None, ""
    notable_by_low = {nb.name.lower(): nb for nb in all_notables()}
    for mod in amulet.mods:
        m = _ALLOCATES_RE.search(mod.clean_text.strip())
        if m:
            n_name = m.group(1).strip()
            nb = notable_by_low.get(n_name.lower())
            if nb is not None:
                return nb.option_id, nb.name
            return None, n_name
    return None, ""


def parse_character_api_payload(
    payload: dict[str, Any],
    *,
    account_name: str = "",
) -> SyncedCharacter:
    """Convert official GGG ``GET /character/poe2/{name}`` JSON into ``SyncedCharacter``."""
    char_obj = payload.get("character") if isinstance(payload.get("character"), dict) else payload
    if not isinstance(char_obj, dict) or not str(char_obj.get("name") or "").strip():
        raise PoEOAuthError("GGG API yanıtında geçerli karakter verisi bulunamadı.")

    name = str(char_obj.get("name") or "").strip()
    raw_cls = str(char_obj.get("class") or "").strip()
    meta = _POE2_CLASS_META.get(raw_cls.lower())
    if meta:
        base_cls = meta[0]
        asc_cls = raw_cls if meta[2] > 0 else ""
    else:
        base_cls = raw_cls
        asc_cls = raw_cls

    league = str(char_obj.get("league") or "Standard").strip() or "Standard"
    level = max(1, int(char_obj.get("level") or 1))
    exp = max(0, int(char_obj.get("experience") or 0))

    equipped: dict[str, ParsedItem] = {}
    for item_obj in char_obj.get("equipment") or []:
        if not isinstance(item_obj, dict):
            continue
        inv_id = str(item_obj.get("inventoryId") or "").strip()
        if inv_id == "Chakra":
            continue
        try:
            parsed = parse_trade_api_item(item_obj)
        except Exception:
            continue
        slot = _map_equipment_slot(item_obj, parsed)
        if slot:
            equipped[slot] = parsed

    jewels: list[ParsedItem] = []
    for j_obj in char_obj.get("jewels") or []:
        if not isinstance(j_obj, dict):
            continue
        try:
            jparsed = parse_trade_api_item(j_obj)
            jewels.append(jparsed)
        except Exception:
            continue
    if jewels and "Mücevher" not in equipped:
        equipped["Mücevher"] = jewels[0]

    skills = _parse_skill_groups(char_obj.get("skills"))

    passives_obj = char_obj.get("passives") if isinstance(char_obj.get("passives"), dict) else {}
    hashes: list[int] = []
    for h in passives_obj.get("hashes") or []:
        try:
            hashes.append(int(h))
        except (TypeError, ValueError):
            continue

    ws_passives: dict[int, list[int]] = {}
    specs = passives_obj.get("specialisations")
    if isinstance(specs, dict):
        for set_key, raw_nodes in specs.items():
            m = re.match(r"^set([123])$", str(set_key).strip().lower())
            if m and isinstance(raw_nodes, list):
                s_idx = int(m.group(1))
                nodes_clean: list[int] = []
                for nid in raw_nodes:
                    try:
                        ni = int(nid)
                        nodes_clean.append(ni)
                        if ni not in hashes:
                            hashes.append(ni)
                    except (TypeError, ValueError):
                        continue
                if nodes_clean:
                    ws_passives[s_idx] = nodes_clean

    quest_stats = [
        clean_trade_markup(str(qs)).strip()
        for qs in (passives_obj.get("quest_stats") or [])
        if str(qs).strip()
    ]
    anoint_id, anoint_name = _detect_amulet_anoint(equipped.get("Kolye"))

    return SyncedCharacter(
        name=name,
        char_class=raw_cls,
        base_class=base_cls,
        ascendancy_class=asc_cls,
        league=league,
        level=level,
        experience=exp,
        account_name=(account_name or "").strip(),
        synced_at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        equipped_by_slot=equipped,
        jewels=jewels,
        skills=skills,
        passive_hashes=hashes,
        weapon_set_passives=ws_passives,
        quest_stats=quest_stats,
        anoint_notable_id=anoint_id,
        anoint_notable_name=anoint_name,
    )


def _atomic_write_json(path: Path, data: dict[str, Any], *, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        if private and hasattr(os, "fchmod"):
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                pass
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(encoded)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class PoEOAuthStore:
    """Atomic disk persistence for OAuth 2.1 tokens and last synced character snapshot."""

    def __init__(self, base_dir: Path | None = None) -> None:
        root = base_dir or get_config_dir()
        self.token_path = root / "poe_oauth_tokens.json"
        self.char_cache_path = root / "synced_character.json"
        self.char_list_path = root / "synced_character_list.json"

    def load_tokens(self) -> OAuthTokenState:
        try:
            if not self.token_path.exists():
                return OAuthTokenState()
            raw = json.loads(self.token_path.read_text(encoding="utf-8"))
            return OAuthTokenState.from_dict(raw)
        except Exception:
            return OAuthTokenState()

    def save_tokens(self, state: OAuthTokenState) -> None:
        _atomic_write_json(self.token_path, state.to_dict(), private=True)

    def clear_tokens(self) -> None:
        try:
            if self.token_path.exists():
                self.token_path.unlink()
        except OSError:
            pass

    def load_synced_character(self) -> SyncedCharacter | None:
        try:
            if not self.char_cache_path.exists():
                return None
            raw = json.loads(self.char_cache_path.read_text(encoding="utf-8"))
            return SyncedCharacter.from_cache_dict(raw)
        except Exception:
            return None

    def save_synced_character(self, char: SyncedCharacter) -> None:
        _atomic_write_json(self.char_cache_path, char.to_cache_dict(), private=False)

    def load_character_list(self) -> list[PoECharacterSummary]:
        try:
            if not self.char_list_path.exists():
                return []
            raw = json.loads(self.char_list_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not isinstance(raw.get("characters"), list):
                return []
            return [
                PoECharacterSummary.from_api(c)
                for c in raw["characters"]
                if isinstance(c, dict) and c.get("name")
            ]
        except Exception:
            return []

    def save_character_list(self, chars: list[PoECharacterSummary]) -> None:
        payload = {
            "characters": [
                {
                    "id": c.id,
                    "name": c.name,
                    "class": c.char_class,
                    "league": c.league,
                    "level": c.level,
                    "experience": c.experience,
                    "current": c.current,
                    "expired": c.expired,
                    "deleted": c.deleted,
                }
                for c in chars
            ]
        }
        _atomic_write_json(self.char_list_path, payload, private=False)


class PoEOAuthClient:
    """Official GGG OAuth 2.1 PKCE & PoE 2 Character API client."""

    def __init__(
        self,
        *,
        client_id: str = "",
        redirect_uri: str = DEFAULT_OAUTH_REDIRECT_URI,
        store: PoEOAuthStore | None = None,
        http_client: httpx.Client | None = None,
        contact: str = "https://github.com/akinba/poe2-exalt-overlay",
    ) -> None:
        self.client_id = (client_id or "").strip()
        self.redirect_uri = (redirect_uri or DEFAULT_OAUTH_REDIRECT_URI).strip()
        self.contact = contact
        self.store = store or PoEOAuthStore()
        self.tokens: OAuthTokenState = self.store.load_tokens()
        if self.tokens.client_id and not self.client_id:
            self.client_id = self.tokens.client_id
        self.limiter = RateLimiter()
        self._owns_http = http_client is None
        self.http = http_client or httpx.Client(timeout=20.0, follow_redirects=True)
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()

    def close(self) -> None:
        self._cancel_event.set()
        if self._owns_http:
            self.http.close()

    def configure(self, *, client_id: str, redirect_uri: str = DEFAULT_OAUTH_REDIRECT_URI) -> None:
        cid = (client_id or "").strip()
        r_uri = (redirect_uri or DEFAULT_OAUTH_REDIRECT_URI).strip()
        if self.tokens.client_id and cid and cid != self.tokens.client_id:
            self.logout()
        self.client_id = cid
        self.redirect_uri = r_uri

    @property
    def is_authenticated(self) -> bool:
        return self.tokens.is_authenticated() and bool(self.client_id)

    def logout(self) -> None:
        self.tokens = OAuthTokenState()
        self.store.clear_tokens()

    def _user_agent(self) -> str:
        cid = self.client_id or self.tokens.client_id or "poe2-exalt-overlay"
        return f"OAuth {cid}/{__version__} (contact: {self.contact}) poe2-exalt-overlay/{__version__}"

    def _api_headers(self, access_token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "User-Agent": self._user_agent(),
        }

    def exchange_authorization_code(
        self,
        *,
        code: str,
        code_verifier: str,
        redirect_uri: str | None = None,
    ) -> OAuthTokenState:
        cid = (self.client_id or "").strip()
        if not cid:
            raise PoEOAuthError("GGG OAuth Client ID ayarlanmamış.")
        clean_redirect, _h, _p, _path = normalize_redirect_uri(redirect_uri or self.redirect_uri)
        form = {
            "client_id": cid,
            "grant_type": "authorization_code",
            "code": code.strip(),
            "redirect_uri": clean_redirect,
            "scope": " ".join(OAUTH_SCOPES),
            "code_verifier": code_verifier,
        }
        resp = self.http.post(
            OAUTH_TOKEN_URL,
            data=form,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": self._user_agent(),
            },
        )
        return self._parse_token_response(resp, cid)

    def refresh_access_token(self) -> OAuthTokenState:
        with self._lock:
            cid = (self.client_id or self.tokens.client_id).strip()
            rtok = (self.tokens.refresh_token or "").strip()
            if not cid or not rtok:
                self.logout()
                raise PoEOAuthError("OAuth oturumu sona erdi — yeniden yetkilendirme gerekiyor.", status_code=401, auth_expired=True)
            form = {
                "client_id": cid,
                "grant_type": "refresh_token",
                "refresh_token": rtok,
            }
            resp = self.http.post(
                OAUTH_TOKEN_URL,
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json",
                    "User-Agent": self._user_agent(),
                },
            )
            if resp.status_code in (400, 401):
                self.logout()
                raise PoEOAuthError(
                    "GGG OAuth yenileme anahtarı (refresh_token) süresi dolmuş veya iptal edilmiş. Lütfen yeniden bağlanın.",
                    status_code=resp.status_code,
                    auth_expired=True,
                )
            return self._parse_token_response(resp, cid)

    def _parse_token_response(self, resp: httpx.Response, client_id: str) -> OAuthTokenState:
        try:
            body = resp.json()
        except Exception as exc:
            raise PoEOAuthError(f"GGG OAuth token yanıtı okunamadı (HTTP {resp.status_code}).") from exc
        if resp.status_code != 200 or not isinstance(body, dict) or not body.get("access_token"):
            err_desc = ""
            if isinstance(body, dict):
                err_desc = str(body.get("error_description") or body.get("error") or "").strip()
            msg = f"GGG OAuth hatası (HTTP {resp.status_code})"
            if err_desc:
                msg = f"{msg}: {err_desc}"
            raise PoEOAuthError(msg, status_code=resp.status_code)

        now = time.time()
        expires_in = float(body.get("expires_in") or 36000.0)
        state = OAuthTokenState(
            client_id=client_id,
            access_token=str(body["access_token"]).strip(),
            refresh_token=str(body.get("refresh_token") or self.tokens.refresh_token or "").strip(),
            token_type=str(body.get("token_type") or "bearer").strip(),
            scope=str(body.get("scope") or " ".join(OAUTH_SCOPES)).strip(),
            username=str(body.get("username") or self.tokens.username or "").strip(),
            sub=str(body.get("sub") or self.tokens.sub or "").strip(),
            expires_at=(now + expires_in) if expires_in > 0 else 0.0,
            obtained_at=now,
        )
        self.tokens = state
        self.store.save_tokens(state)
        return state

    def cancel_login(self) -> None:
        """Abort any pending interactive PKCE browser login loop immediately."""
        self._cancel_event.set()

    def run_interactive_pkce_login(
        self,
        open_browser_fn: Callable[[str], Any],
        *,
        timeout_s: float = 180.0,
    ) -> OAuthTokenState:
        """Start temporary local loopback server, open GGG OAuth consent page, and exchange code."""
        cid = (self.client_id or "").strip()
        if not cid:
            raise PoEOAuthError("Lütfen önce Ayarlar'dan GGG OAuth Client ID değerinizi girin.")
        clean_redirect, host, port, expected_path = normalize_redirect_uri(self.redirect_uri)
        verifier, challenge = generate_pkce_pair()
        expected_state = secrets.token_hex(16)
        auth_url = build_authorize_url(
            client_id=cid,
            redirect_uri=clean_redirect,
            state=expected_state,
            code_challenge=challenge,
        )

        result_box: dict[str, str] = {}
        done_evt = threading.Event()
        self._cancel_event.clear()

        class _LoopbackOAuthServer(HTTPServer):
            allow_reuse_address = True

        class _CallbackHandler(BaseHTTPRequestHandler):
            def log_message(self, _format: str, *_args: Any) -> None:
                return

            def do_GET(self) -> None:  # noqa: N802
                parsed_req = urlparse(self.path)
                req_path = parsed_req.path.rstrip("/")
                if req_path == "/favicon.ico":
                    self.send_response(204)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    return
                if req_path != expected_path.rstrip("/"):
                    self.send_response(404)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    return
                qs = parse_qs(parsed_req.query)
                code = (qs.get("code") or [""])[0].strip()
                st = (qs.get("state") or [""])[0].strip()
                err = (qs.get("error_description") or qs.get("error") or [""])[0].strip()
                if err:
                    result_box["error"] = err
                    ok_html = False
                elif not code or st != expected_state:
                    result_box["error"] = "OAuth state doğrulaması başarısız veya kod eksik."
                    ok_html = False
                else:
                    result_box["code"] = code
                    ok_html = True

                title = "PoE2 Exalt Overlay — Bağlandı" if ok_html else "PoE2 Exalt Overlay — Yetkilendirme Hatası"
                heading = "✓ Path of Exile 2 Hesabı Bağlandı" if ok_html else "✕ Yetkilendirme Tamamlanamadı"
                detail = (
                    "Bu tarayıcı sekmesini kapatıp PoE2 Exalt Overlay'e dönebilirsiniz."
                    if ok_html
                    else html.escape(result_box.get("error") or "Bilinmeyen hata")
                )
                accent = "#3DDC84" if ok_html else "#F46060"
                page = (
                    "<!doctype html><html><head><meta charset='utf-8'>"
                    f"<title>{title}</title></head>"
                    "<body style='background:#0C0F16;color:#E7EAF2;font-family:Segoe UI,sans-serif;"
                    "display:flex;align-items:center;justify-content:center;height:92vh;margin:0;'>"
                    f"<div style='background:#141925;border:1.5px solid {accent};border-radius:10px;"
                    "padding:28px 36px;max-width:480px;text-align:center;'>"
                    f"<h2 style='color:{accent};margin:0 0 10px 0;'>{heading}</h2>"
                    f"<p style='color:#B5BED4;font-size:14px;margin:0;'>{detail}</p>"
                    "</div></body></html>"
                ).encode("utf-8")
                self.send_response(200 if ok_html else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(page)
                done_evt.set()

        bind_host = "127.0.0.1" if host == "127.0.0.1" else "localhost"
        try:
            httpd = _LoopbackOAuthServer((bind_host, port), _CallbackHandler)
        except OSError as exc:
            raise PoEOAuthError(
                f"Yerel OAuth geri dönüş portu ({bind_host}:{port}) açılamadı: {exc}"
            ) from exc

        httpd.timeout = 0.2
        try:
            open_browser_fn(auth_url)
            deadline = time.monotonic() + max(15.0, float(timeout_s))
            while not done_evt.is_set() and not self._cancel_event.is_set():
                if time.monotonic() >= deadline:
                    raise PoEOAuthError("GGG OAuth yetkilendirme süresi doldu (tarayıcı onayı alınamadı).")
                httpd.handle_request()
        finally:
            httpd.server_close()

        if self._cancel_event.is_set():
            raise PoEOAuthError("OAuth yetkilendirmesi iptal edildi.")
        if "error" in result_box:
            raise PoEOAuthError(f"GGG OAuth yetkilendirme reddedildi: {result_box['error']}")
        code = result_box.get("code") or ""
        return self.exchange_authorization_code(
            code=code,
            code_verifier=verifier,
            redirect_uri=clean_redirect,
        )

    def _ensure_valid_access_token(self) -> str:
        if not self.tokens.access_token:
            raise PoEOAuthError("GGG OAuth oturumu bağlı değil.", status_code=401, auth_expired=True)
        if self.tokens.needs_refresh():
            if self.tokens.refresh_token:
                self.refresh_access_token()
            elif self.tokens.expires_at > 0 and time.time() >= self.tokens.expires_at:
                self.logout()
                raise PoEOAuthError("GGG OAuth erişim anahtarı süresi doldu. Lütfen yeniden bağlanın.", status_code=401, auth_expired=True)
        return self.tokens.access_token

    def _api_get(self, path: str, *, background: bool = False) -> dict[str, Any]:
        token = self._ensure_valid_access_token()
        url = f"{POE_API_BASE_URL}{path}"
        bucket = "poe_oauth_char"
        for attempt in range(2):
            try:
                with self.limiter.reserve(bucket, background=background):
                    resp = self.http.get(url, headers=self._api_headers(token))
                    self.limiter.update_from_headers(bucket, resp.headers, resp.status_code)
            except RateLimitWaitError as exc:
                raise PoEOAuthError(str(exc), status_code=429) from exc
            except httpx.HTTPError as exc:
                raise PoEOAuthError(f"GGG API bağlantı hatası: {exc}") from exc

            if resp.status_code == 401 and attempt == 0 and self.tokens.refresh_token:
                token = self.refresh_access_token().access_token
                continue

            if resp.status_code == 401:
                self.logout()
                raise PoEOAuthError(
                    "GGG OAuth oturumu geçersiz veya süresi doldu (HTTP 401). Lütfen yeniden bağlanın.",
                    status_code=401,
                    auth_expired=True,
                )
            if resp.status_code == 403:
                raise PoEOAuthError(
                    "GGG API erişimi reddedildi (HTTP 403) — OAuth uygulamanızda 'account:characters' yetkisi (scope) olduğundan emin olun.",
                    status_code=403,
                )
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After") or "60"
                raise PoEOAuthError(
                    f"GGG Karakter API hız sınırına ulaşıldı (HTTP 429 — {retry_after} sn bekleyin).",
                    status_code=429,
                )
            if resp.status_code >= 400:
                detail = ""
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                        detail = str(err_json["error"].get("message") or "")
                except Exception:
                    pass
                suffix = f": {detail}" if detail else ""
                raise PoEOAuthError(f"GGG API hatası (HTTP {resp.status_code}){suffix}", status_code=resp.status_code)

            try:
                data = resp.json()
            except Exception as exc:
                raise PoEOAuthError("GGG API geçersiz JSON döndürdü.") from exc
            if not isinstance(data, dict):
                raise PoEOAuthError("GGG API beklenmeyen veri biçimi döndürdü.")
            return data
        raise PoEOAuthError("GGG API isteği tamamlanamadı.")

    def fetch_profile(self, *, background: bool = False) -> dict[str, Any]:
        data = self._api_get("/profile", background=background)
        uname = str(data.get("name") or "").strip()
        if uname and uname != self.tokens.username:
            self.tokens.username = uname
            self.store.save_tokens(self.tokens)
        return data

    def list_poe2_leagues(self, *, background: bool = False) -> list[str]:
        data = self._api_get("/account/leagues/poe2", background=background)
        out: list[str] = []
        for lg in data.get("leagues") or []:
            if isinstance(lg, dict):
                lid = str(lg.get("id") or lg.get("name") or "").strip()
                if lid and lid not in out:
                    out.append(lid)
        return out

    def list_poe2_characters(self, *, background: bool = False) -> list[PoECharacterSummary]:
        data = self._api_get("/character/poe2", background=background)
        chars: list[PoECharacterSummary] = []
        for entry in data.get("characters") or []:
            if not isinstance(entry, dict) or not entry.get("name"):
                continue
            summary = PoECharacterSummary.from_api(entry)
            if not summary.deleted:
                chars.append(summary)
        chars.sort(key=lambda c: (not c.current, -c.level, c.name.lower()))
        self.store.save_character_list(chars)
        return chars

    def fetch_poe2_character(
        self,
        character_name: str,
        *,
        background: bool = False,
    ) -> SyncedCharacter:
        cname = (character_name or "").strip()
        if not cname:
            raise PoEOAuthError("Senkronize edilecek karakter adı seçilmedi.")
        encoded = quote(cname, safe="")
        data = self._api_get(f"/character/poe2/{encoded}", background=background)
        synced = parse_character_api_payload(data, account_name=self.tokens.username)
        self.store.save_synced_character(synced)
        return synced

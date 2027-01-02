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
import xml.etree.ElementTree as ET
import zlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

import httpx

from . import __version__
from .build_profile import (
    BUILD_PRESETS,
    DAMAGE_TYPE_KEYS,
    DEFENCE_LAYER_KEYS,
    PLAYSTYLE_TAG_KEYS,
    _POE1_ONLY_CLASSES,
    _parse_pob2_xml,
    BuildProfile,
    aggregate_equipped_profile,
    import_build_file,
)
from .config import get_config_dir
from .icon_resolver import get_icon_resolver
from .item_parser import (
    _infer_api_item_class,
    clean_trade_markup,
    parse_item_text,
    parse_trade_api_item,
)
from .models import ParsedItem
from .notable_passives import all_notables
from .trade_client import RateLimiter, RateLimitWaitError

OAUTH_AUTHORIZE_URL = "https://www.pathofexile.com/oauth/authorize"
OAUTH_TOKEN_URL = "https://www.pathofexile.com/oauth/token"
POE_API_BASE_URL = "https://api.pathofexile.com"
POE_NINJA_PROFILE_API_URL = "https://poe.ninja/poe2/api/profile/characters"
DEFAULT_OAUTH_CLIENT_ID = "poe2exaltoverlay"
OAUTH_DEFAULT_CLIENT_APPROVED: bool = False
DEFAULT_OAUTH_REDIRECT_URI = "http://127.0.0.1:45678/callback"
LOCAL_BUILD_LEAGUE_LABEL = "PoB2 / Yerel"
_MAX_LOCAL_BUILD_BYTES = 5 * 1024 * 1024  # 5 MB per build file
_MAX_LOCAL_DISCOVERY_FILES = 50
OAUTH_SCOPES: tuple[str, ...] = (
    "account:profile",
    "account:leagues",
    "account:characters",
)


def is_oauth_client_pending_approval(client_id: str) -> bool:
    """Return True when client_id is the default built-in ID still awaiting GGG OAuth approval."""
    if OAUTH_DEFAULT_CLIENT_APPROVED:
        return False
    return (client_id or "").strip().lower() == DEFAULT_OAUTH_CLIENT_ID.lower()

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
    "Ring3": "Yüzük 3",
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
        if 2 <= x <= 7:
            return f"Tılsım {x - 1}"
    if inv_id in ("Brequel", "Charm"):
        try:
            x = int(item_obj.get("x") or 0)
        except (TypeError, ValueError):
            x = 0
        if 0 <= x <= 5:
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


# ---------------------------------------------------------------------------
# Zero-Client-ID Character & Build Sync (Local PoB2 XML, BuildPlanner .build, poe.ninja)
# ---------------------------------------------------------------------------

_CANONICAL_CLASS_DISPLAY: dict[str, str] = {
    "ranger": "Ranger",
    "deadeye": "Deadeye",
    "pathfinder": "Pathfinder",
    "warrior": "Warrior",
    "titan": "Titan",
    "warbringer": "Warbringer",
    "smith of kitava": "Smith of Kitava",
    "witch": "Witch",
    "infernalist": "Infernalist",
    "blood mage": "Blood Mage",
    "lich": "Lich",
    "sorceress": "Sorceress",
    "stormweaver": "Stormweaver",
    "chronomancer": "Chronomancer",
    "mercenary": "Mercenary",
    "witchhunter": "Witchhunter",
    "gemling legionnaire": "Gemling Legionnaire",
    "tactician": "Tactician",
    "monk": "Monk",
    "invoker": "Invoker",
    "acolyte of chayula": "Acolyte of Chayula",
    "huntress": "Huntress",
    "amazon": "Amazon",
    "ritualist": "Ritualist",
    "duelist": "Duelist",
    "master at arms": "Master at Arms",
    "gladiator": "Gladiator",
    "druid": "Druid",
    "shaman": "Shaman",
    "oracle": "Oracle",
    "shadow": "Shadow",
    "assassin": "Assassin",
    "templar": "Templar",
    "marauder": "Marauder",
}

_ASCENDANCY_SLUG_MAP: dict[str, tuple[str, str]] = {
    f"{meta[0].lower()}{meta[2]}": (
        _CANONICAL_CLASS_DISPLAY.get(cls_key, cls_key.title()),
        meta[0],
    )
    for cls_key, meta in _POE2_CLASS_META.items()
}

_POB_SLOT_MAP: dict[str, str] = {
    "weapon 1": "Silah (Ana El)",
    "weapon": "Silah (Ana El)",
    "offhand 1": "İkinci El",
    "weapon 1 offhand": "İkinci El",
    "offhand": "İkinci El",
    "weapon 2": "Silah II (Ana El)",
    "weapon 1 swap": "Silah II (Ana El)",
    "offhand 2": "İkinci El II",
    "weapon 2 offhand": "İkinci El II",
    "weapon 2 swap": "İkinci El II",
    "weapon 3": "Silah III (Ana El)",
    "weapon 3 swap": "Silah III (Ana El)",
    "weapon 1 set 3": "Silah III (Ana El)",
    "offhand 3": "İkinci El III",
    "weapon 3 offhand": "İkinci El III",
    "weapon 2 set 3": "İkinci El III",
    "helmet": "Kask",
    "helm": "Kask",
    "body armour": "Zırh",
    "bodyarmour": "Zırh",
    "gloves": "Eldiven",
    "boots": "Çizme",
    "amulet": "Kolye",
    "ring 1": "Yüzük 1",
    "ring": "Yüzük 1",
    "ring 2": "Yüzük 2",
    "ring2": "Yüzük 2",
    "ring 3": "Yüzük 3",
    "ring3": "Yüzük 3",
    "extra ring": "Yüzük 3",
    "belt": "Kemer",
}

_BUILD_PLANNER_SLOT_MAP: dict[str, str] = {
    **_POB_SLOT_MAP,
    "weapon1": "Silah (Ana El)",
    "offhand1": "İkinci El",
    "helm1": "Kask",
    "helmet1": "Kask",
    "bodyarmour1": "Zırh",
    "gloves1": "Eldiven",
    "boots1": "Çizme",
    "amulet1": "Kolye",
    "ring1": "Yüzük 1",
    "belt1": "Kemer",
}

_SLOT_DEFAULT_ITEM_CLASS: dict[str, str] = {
    "Kask": "Helmets",
    "Zırh": "Body Armours",
    "Eldiven": "Gloves",
    "Çizme": "Boots",
    "Kolye": "Amulets",
    "Yüzük 1": "Rings",
    "Yüzük 2": "Rings",
    "Yüzük 3": "Rings",
    "Diğer Ekipman": "Rings",
    "Kemer": "Belts",
    "Mücevher": "Jewels",
    "Can Şişesi": "Life Flasks",
    "Mana Şişesi": "Mana Flasks",
    "Tılsım 1": "Charms",
    "Tılsım 2": "Charms",
    "Tılsım 3": "Charms",
    "Tılsım 4": "Charms",
    "Tılsım 5": "Charms",
    "Tılsım 6": "Charms",
}

_POB_STRIP_META_KEYS: frozenset[str] = frozenset({
    "unique id",
    "league",
    "source",
    "variant",
    "selected variant",
    "has alt variant",
    "has alt variant two",
    "has alt variant three",
    "has alt variant four",
    "has alt variant five",
    "selected alt variant",
    "selected alt variant two",
    "selected alt variant three",
    "selected alt variant four",
    "selected alt variant five",
    "crafted",
    "prefix",
    "suffix",
    "catalyst",
    "catalystquality",
    "armourbasepercentile",
    "evasionbasepercentile",
    "energyshieldbasepercentile",
    "wardbasepercentile",
    "talisman tier",
    "charm limit",
    "split",
    "fractured item",
    "synthesised item",
    "shaper item",
    "elder item",
    "crusader item",
    "redeemer item",
    "hunter item",
    "warlord item",
    "foilunique",
    "cluster jewel skill",
    "cluster jewel node count",
})

_POB_KEEP_PROP_KEYS: frozenset[str] = frozenset({
    "quality",
    "item level",
    "sockets",
    "physical damage",
    "elemental damage",
    "fire damage",
    "cold damage",
    "lightning damage",
    "chaos damage",
    "critical hit chance",
    "critical strike chance",
    "attacks per second",
    "weapon range",
    "armour",
    "evasion rating",
    "energy shield",
    "ward",
    "runic ward",
    "block chance",
    "chance to block",
    "spirit",
    "reload time",
    "charges",
    "limited to",
    "radius",
    "stack size",
})

_BASE_TIER_PREFIXES: tuple[str, ...] = (
    "expert ",
    "advanced ",
    "runemastered ",
    "runeforged ",
    "superior ",
    "exceptional ",
)

_POB_LEADING_TAG_RE = re.compile(r"^\{([^{}]*)\}\s*")
_POB_UNROLLED_RANGE_RE = re.compile(r"(?<!\d)(?<!\d\s)\((-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)\)")
_POB_KEY_VAL_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 ]*?):\s*(.*)$")
_ORIGIN_SUFFIX_CHECK_RE = re.compile(
    r"\((?:implicit|rune|augment|enchant|fractured|desecrated|crafted)\)\s*$",
    re.IGNORECASE,
)
_NINJA_URL_PROFILE_RE = re.compile(
    r"poe\.ninja/(?:poe2/)?profile/([^/?#]+)",
    re.IGNORECASE,
)
_NINJA_ACCT_KEY_RE = re.compile(r"^(.+?)[#\-](\d{1,8})$")


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _fallback_stem(raw_name: str) -> str:
    txt = (raw_name or "").strip()
    if not txt:
        return ""
    p = Path(txt)
    if p.suffix.lower() in (".xml", ".build", ".json", ".pob"):
        return p.stem.strip()
    return txt


def _resolve_poe2_class_names(
    raw_base_class: str,
    raw_asc_or_class: str,
    *,
    allow_slug: bool = False,
) -> tuple[str, str, str]:
    """Return ``(char_class, base_class, ascendancy_class)`` for PoE 2 classes & slugs."""
    base_in = (raw_base_class or "").strip()
    asc_in = (raw_asc_or_class or "").strip()
    if asc_in.lower() in ("none", "0", "null"):
        asc_in = ""
    if base_in.lower() in ("none", "0", "null"):
        base_in = ""

    for cand in (asc_in, base_in):
        if not cand:
            continue
        slug_key = re.sub(r"[\s_\-]+", "", cand.lower())
        if allow_slug and slug_key in _ASCENDANCY_SLUG_MAP:
            resolved_cls, resolved_base = _ASCENDANCY_SLUG_MAP[slug_key]
            asc_cls = "" if resolved_cls.lower() == resolved_base.lower() else resolved_cls
            return resolved_cls, resolved_base, asc_cls

    primary = asc_in or base_in
    if not primary:
        return "", "", ""

    meta = _POE2_CLASS_META.get(primary.lower())
    if meta:
        canon = _CANONICAL_CLASS_DISPLAY.get(primary.lower(), primary)
        base_cls = meta[0]
        asc_cls = canon if meta[2] > 0 else ""
        return canon, base_cls, asc_cls

    base_meta = _POE2_CLASS_META.get(base_in.lower()) if base_in else None
    resolved_base = base_meta[0] if base_meta else (base_in or primary)
    resolved_asc = asc_in if (asc_in and asc_in.lower() != resolved_base.lower()) else ""
    return primary, resolved_base, resolved_asc


def default_poe2_build_dirs() -> list[Path]:
    """Return existing default PoB2 & official PoE 2 BuildPlanner folders across platforms."""
    roots: list[Path] = []
    try:
        roots.append(Path.home())
    except Exception:
        pass
    for env_key in ("USERPROFILE", "HOME"):
        env_val = (os.environ.get(env_key) or "").strip()
        if env_val:
            roots.append(Path(env_val))

    candidates: list[Path] = []
    rel_subdirs = (
        Path("Documents") / "Path of Building (PoE2)" / "Builds",
        Path("Documents") / "My Games" / "Path of Exile 2" / "BuildPlanner",
        Path("Documents") / "Path of Building" / "Builds",
        Path("OneDrive") / "Documents" / "Path of Building (PoE2)" / "Builds",
        Path("OneDrive") / "Documents" / "My Games" / "Path of Exile 2" / "BuildPlanner",
        Path("OneDrive") / "Documents" / "Path of Building" / "Builds",
    )
    for r in roots:
        for rel in rel_subdirs:
            candidates.append(r / rel)

    onedrive = (os.environ.get("OneDrive") or os.environ.get("ONEDRIVE") or "").strip()
    if onedrive:
        od_root = Path(onedrive)
        candidates.extend([
            od_root / "Documents" / "Path of Building (PoE2)" / "Builds",
            od_root / "Documents" / "My Games" / "Path of Exile 2" / "BuildPlanner",
            od_root / "Documents" / "Path of Building" / "Builds",
        ])

    # SteamOS / Linux Proton PoE 2 prefix
    for r in roots:
        candidates.append(
            r
            / ".local"
            / "share"
            / "Steam"
            / "steamapps"
            / "compatdata"
            / "2315204395"
            / "pfx"
            / "drive_c"
            / "users"
            / "steamuser"
            / "Documents"
            / "My Games"
            / "Path of Exile 2"
            / "BuildPlanner"
        )

    out: list[Path] = []
    seen: set[Path] = set()
    for cand in candidates:
        try:
            if not cand.exists() or not cand.is_dir():
                continue
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved not in seen:
            seen.add(resolved)
            out.append(cand)
    return out


def _collect_build_files(root: Path, *, max_depth: int = 2) -> list[Path]:
    found: list[Path] = []

    def _walk(cur: Path, depth: int) -> None:
        try:
            entries = list(cur.iterdir())
        except OSError:
            return
        for entry in entries:
            try:
                ename = entry.name
                if ename.startswith("."):
                    continue
                if entry.is_file():
                    if entry.suffix.lower() in (".xml", ".build"):
                        found.append(entry)
                elif depth < max_depth and entry.is_dir():
                    _walk(entry, depth + 1)
            except OSError:
                continue

    _walk(root, 0)
    return found


def _validate_pob2_xml_root(root: ET.Element) -> tuple[ET.Element, str, str]:
    """Validate PoB2 XML root & reject PoE 1 builds; return ``(build_el, class_name, ascend_name)``."""
    if root.tag not in ("PathOfBuilding2", "PathOfBuilding"):
        raise PoEOAuthError(f"Desteklenmeyen PoB XML kök etiketi: <{root.tag}>")
    build_el = root.find("Build")
    if build_el is None:
        raise PoEOAuthError("PoB XML içinde <Build> öğesi bulunamadı.")

    target_ver = str(build_el.attrib.get("targetVersion") or root.attrib.get("targetVersion") or "").strip()
    game_attr = str(build_el.attrib.get("game") or root.attrib.get("game") or "").strip().lower()
    raw_cls = str(build_el.attrib.get("className") or "").strip()
    raw_asc = str(build_el.attrib.get("ascendClassName") or "").strip()

    if game_attr in ("poe1", "poe", "path of exile 1"):
        raise PoEOAuthError("PoE 1 Path of Building dosyası algılandı; lütfen PoE 2 (PoB2) build kullanın.")
    if target_ver.startswith("3_"):
        raise PoEOAuthError(
            f"PoE 1 Path of Building sürümü algılandı (targetVersion={target_ver}); lütfen PoE 2 (PoB2) kullanın."
        )
    if raw_cls.lower() in _POE1_ONLY_CLASSES or raw_asc.lower() in _POE1_ONLY_CLASSES:
        raise PoEOAuthError(
            f"PoE 1 sınıfı algılandı ({raw_asc or raw_cls}); lütfen PoE 2 (PoB2) build kullanın."
        )
    return build_el, raw_cls, raw_asc


def _inspect_local_build_header(file_path: Path) -> tuple[str, str, int] | None:
    """Lightweightly parse `(name, char_class, level)` from `.xml` or `.build`; return None if PoE 1 / invalid."""
    try:
        st = file_path.stat()
        if st.st_size <= 0 or st.st_size > _MAX_LOCAL_BUILD_BYTES:
            return None
        content = file_path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").strip()
    except OSError:
        return None
    if not content:
        return None

    stem = file_path.stem.strip()
    if content.startswith("<"):
        try:
            root = ET.fromstring(content)
            build_el, raw_cls, raw_asc = _validate_pob2_xml_root(root)
        except (ET.ParseError, PoEOAuthError):
            return None
        import_el = root.find("Import")
        imp_char = str(import_el.attrib.get("characterName") or "").strip() if import_el is not None else ""
        char_name = (
            str(build_el.attrib.get("characterName") or "").strip()
            or imp_char
            or stem
            or str(build_el.attrib.get("name") or "").strip()
            or (raw_asc if raw_asc.lower() != "none" else "")
            or raw_cls
            or "PoB2 Build"
        )
        disp_cls, _base_cls, _asc_cls = _resolve_poe2_class_names(raw_cls, raw_asc)
        lvl = max(1, min(100, _safe_int(build_el.attrib.get("level"), 1)))
        return char_name, disp_cls, lvl

    if content.startswith("{"):
        try:
            snap = parse_build_planner_character(content, fallback_name=stem)
        except PoEOAuthError:
            return None
        return snap.name, snap.char_class, snap.level

    return None


def discover_local_poe2_characters(
    custom_dir: str | Path | None = None,
) -> list[tuple[PoECharacterSummary, Path]]:
    """Scan local PoB2 `.xml` and PoE 2 `BuildPlanner/*.build` files up to depth 2 (<=5 MB, max 50)."""
    candidate_files: list[Path] = []
    if custom_dir is not None and str(custom_dir).strip():
        cpath = Path(str(custom_dir).strip()).expanduser()
        try:
            if cpath.is_file():
                candidate_files.append(cpath)
            elif cpath.is_dir():
                candidate_files.extend(_collect_build_files(cpath, max_depth=2))
        except OSError:
            pass

    for def_dir in default_poe2_build_dirs():
        candidate_files.extend(_collect_build_files(def_dir, max_depth=2))

    scored: list[tuple[float, Path]] = []
    seen_paths: set[Path] = set()
    for fpath in candidate_files:
        try:
            resolved = fpath.resolve()
            if resolved in seen_paths:
                continue
            st = fpath.stat()
            if st.st_size <= 0 or st.st_size > _MAX_LOCAL_BUILD_BYTES:
                continue
            seen_paths.add(resolved)
            scored.append((float(st.st_mtime), fpath))
        except OSError:
            continue

    scored.sort(key=lambda pair: (-pair[0], pair[1].name.lower()))

    results: list[tuple[PoECharacterSummary, Path]] = []
    for _mtime, fpath in scored[: _MAX_LOCAL_DISCOVERY_FILES * 3]:
        if len(results) >= _MAX_LOCAL_DISCOVERY_FILES:
            break
        hdr = _inspect_local_build_header(fpath)
        if hdr is None:
            continue
        char_name, char_cls, lvl = hdr
        idx = len(results)
        summary = PoECharacterSummary(
            id=f"local:{fpath}",
            name=char_name,
            char_class=char_cls,
            league=LOCAL_BUILD_LEAGUE_LABEL,
            level=lvl,
            current=(idx == 0),
        )
        results.append((summary, fpath))
    return results


def _infer_pob_item_class(base_type: str, rarity: str, slot_hint: str = "") -> str:
    bt = (base_type or "").strip()
    if bt:
        cls = _infer_api_item_class({}, bt, rarity)
        if cls:
            return cls
        bt_low = bt.lower()
        for pfx in _BASE_TIER_PREFIXES:
            if bt_low.startswith(pfx):
                stripped = bt[len(pfx) :].strip()
                cls = _infer_api_item_class({}, stripped, rarity)
                if cls:
                    return cls
        # Keyword fallbacks for PoE 2 custom/crafted bases not yet in catalog
        for kw, mapped in (
            ("quarterstaff", "Quarterstaves"),
            ("crossbow", "Crossbows"),
            ("greatsword", "Two Hand Swords"),
            ("longsword", "Two Hand Swords"),
            ("greataxe", "Two Hand Axes"),
            ("greatmace", "Two Hand Maces"),
            ("maul", "Two Hand Maces"),
            ("greatclub", "Two Hand Maces"),
            ("sceptre", "Sceptres"),
            ("wand", "Wands"),
            ("spear", "Spears"),
            ("flail", "Flails"),
            ("talisman", "Talismans"),
            ("dagger", "Daggers"),
            ("claw", "Claws"),
            ("bow", "Bows"),
            ("staff", "Staves"),
            ("mace", "One Hand Maces"),
            ("hammer", "One Hand Maces"),
            ("club", "One Hand Maces"),
            ("sword", "One Hand Swords"),
            ("sabre", "One Hand Swords"),
            ("axe", "One Hand Axes"),
            ("quiver", "Quivers"),
            ("buckler", "Bucklers"),
            ("targe", "Targes"),
            ("focus", "Foci"),
            ("shield", "Shields"),
            ("amulet", "Amulets"),
            ("talisman", "Talismans"),
            ("ring", "Rings"),
            ("belt", "Belts"),
            ("sash", "Belts"),
            ("mana flask", "Mana Flasks"),
            ("life flask", "Life Flasks"),
            ("charm", "Charms"),
            ("jewel", "Jewels"),
            ("emerald", "Jewels"),
            ("ruby", "Jewels"),
            ("sapphire", "Jewels"),
            ("diamond", "Jewels"),
            ("tiara", "Helmets"),
            ("crown", "Helmets"),
            ("helm", "Helmets"),
            ("hood", "Helmets"),
            ("mask", "Helmets"),
            ("cap", "Helmets"),
            ("circlet", "Helmets"),
            ("coat", "Body Armours"),
            ("robe", "Body Armours"),
            ("plate", "Body Armours"),
            ("armour", "Body Armours"),
            ("vest", "Body Armours"),
            ("garb", "Body Armours"),
            ("jacket", "Body Armours"),
            ("tunic", "Body Armours"),
            ("brigandine", "Body Armours"),
            ("doublet", "Body Armours"),
            ("raiment", "Body Armours"),
            ("gloves", "Gloves"),
            ("gauntlets", "Gloves"),
            ("mitts", "Gloves"),
            ("wraps", "Gloves"),
            ("bracers", "Gloves"),
            ("boots", "Boots"),
            ("greaves", "Boots"),
            ("shoes", "Boots"),
            ("sandals", "Boots"),
            ("slippers", "Boots"),
            ("leggings", "Boots"),
        ):
            if kw in bt_low:
                return mapped
    if slot_hint in _SLOT_DEFAULT_ITEM_CLASS:
        return _SLOT_DEFAULT_ITEM_CLASS[slot_hint]
    return ""


def _interpolate_pob_range(text: str, range_val: float | None) -> str:
    ratio = 0.5 if range_val is None else max(0.0, min(1.0, float(range_val)))

    def _repl(match: re.Match[str]) -> str:
        lo_s, hi_s = match.group(1), match.group(2)
        try:
            lo = float(lo_s)
            hi = float(hi_s)
        except ValueError:
            return match.group(0)
        val = lo + (hi - lo) * ratio
        if "." not in lo_s and "." not in hi_s:
            return str(int(round(val)))
        return f"{val:.1f}".rstrip("0").rstrip(".")

    return _POB_UNROLLED_RANGE_RE.sub(_repl, text)


def _clean_pob_mod_line(
    line: str,
    active_variants: set[int],
    *,
    is_implicit_section: bool,
) -> tuple[str, str]:
    """Strip PoB `{tags:...}`, `{range:...}`, `{variant:...}`, `{fractured}`, etc. into clipboard mod line."""
    cur = line.strip()
    if not cur:
        return "", "skip"
    # Preserve Ctrl+Alt+C standalone `{ Prefix Modifier ... }` lines intact
    if cur.startswith("{") and cur.endswith("}") and "modifier" in cur.lower():
        return cur, ("implicit" if is_implicit_section else "explicit")

    range_val: float | None = None
    origin_tag = ""
    while cur.startswith("{"):
        m = _POB_LEADING_TAG_RE.match(cur)
        if not m:
            break
        tag_body = m.group(1).strip()
        rest = cur[m.end() :].strip()
        if not rest and "modifier" in tag_body.lower():
            break
        cur = rest
        tl = tag_body.lower()
        if tl.startswith("variant:"):
            v_ids = {
                int(tok.strip())
                for tok in tl.split(":", 1)[1].split(",")
                if tok.strip().isdigit()
            }
            if active_variants and v_ids and not (v_ids & active_variants):
                return "", "skip"
        elif tl.startswith("range:"):
            try:
                range_val = float(tl.split(":", 1)[1].strip())
            except ValueError:
                pass
        elif tl == "enchant":
            origin_tag = "enchant"
        elif tl in ("rune", "augment"):
            origin_tag = "rune"
        elif tl == "fractured":
            origin_tag = "fractured"
        elif tl == "desecrated":
            origin_tag = "desecrated"
        elif tl in ("crafted", "mastercrafted"):
            origin_tag = "crafted"
        elif tl == "implicit":
            origin_tag = "implicit"

    if not cur:
        return "", "skip"

    cur = _interpolate_pob_range(cur, range_val)

    if not origin_tag and is_implicit_section:
        origin_tag = "enchant" if cur.lower().startswith("allocates ") else "implicit"

    if origin_tag and not _ORIGIN_SUFFIX_CHECK_RE.search(cur):
        cur = f"{cur} ({origin_tag})"

    bucket = "implicit" if (is_implicit_section or origin_tag in ("implicit", "enchant", "rune")) else "explicit"
    return cur, bucket


def _normalize_pob2_item_text(
    raw_text: str,
    *,
    slot_hint: str = "",
    variant_attr: str = "",
) -> str:
    """Normalize a PoB2 `<Item>` text body into clean PoE 2 clipboard blocks for `parse_item_text`."""
    cleaned = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return ""

    raw_lines = [ln.strip() for ln in cleaned.split("\n") if ln.strip()]
    if not raw_lines:
        return ""

    active_variants: set[int] = set()
    if str(variant_attr).strip().isdigit():
        active_variants.add(int(str(variant_attr).strip()))
    for ln in raw_lines:
        m_kv = _POB_KEY_VAL_RE.match(ln)
        if m_kv:
            kl = m_kv.group(1).strip().lower()
            vv = m_kv.group(2).strip()
            if kl == "selected variant" and vv.isdigit():
                active_variants.add(int(vv))
            elif kl.startswith("selected alt variant") and vv.isdigit():
                active_variants.add(int(vv))

    item_class = ""
    rarity = "Rare"
    header_lines: list[str] = []
    prop_lines: list[str] = []
    req_parts: dict[str, str] = {}
    implicit_lines: list[str] = []
    explicit_lines: list[str] = []
    flag_lines: list[str] = []
    note_lines: list[str] = []

    has_implicits_marker = any(
        ln.lower().startswith("implicits:") for ln in raw_lines
    )
    implicits_remaining: int | None = None
    header_done = False
    in_requirements_block = False

    for ln in raw_lines:
        if ln == "--------":
            if header_lines:
                header_done = True
            in_requirements_block = False
            continue

        if ln in ("Corrupted", "Unidentified", "Mirrored", "Sanctified"):
            if ln not in flag_lines:
                flag_lines.append(ln)
            header_done = True
            in_requirements_block = False
            continue

        if ln.lower().startswith("note:"):
            note_lines.append(ln)
            header_done = True
            continue

        if implicits_remaining is None:
            m_imp = re.match(r"^Implicits:\s*(\d+)\s*$", ln, re.IGNORECASE)
            if m_imp:
                implicits_remaining = int(m_imp.group(1))
                header_done = True
                in_requirements_block = False
                continue

            m_kv = _POB_KEY_VAL_RE.match(ln)
            if m_kv:
                kl = m_kv.group(1).strip().lower()
                vv = m_kv.group(2).strip()
                if kl == "item class":
                    item_class = vv
                    continue
                if kl == "rarity":
                    r_up = vv.upper()
                    if r_up == "RELIC":
                        rarity = "Unique"
                    elif r_up in ("NORMAL", "MAGIC", "RARE", "UNIQUE", "GEM", "CURRENCY"):
                        rarity = r_up.title()
                    else:
                        rarity = vv.title()
                    continue
                if kl in _POB_STRIP_META_KEYS:
                    header_done = True
                    continue
                if kl in ("requirements", "requires"):
                    header_done = True
                    in_requirements_block = True
                    if vv:
                        for part in vv.split(","):
                            p_s = part.strip()
                            m_rl = re.search(r"Level\s*:?\s*(\d+)", p_s, re.IGNORECASE)
                            if m_rl:
                                req_parts["Level"] = m_rl.group(1)
                            m_rs = re.search(r"(\d+)\s*Str|Str(?:ength)?\s*:?\s*(\d+)", p_s, re.IGNORECASE)
                            if m_rs:
                                req_parts["Str"] = m_rs.group(1) or m_rs.group(2)
                            m_rd = re.search(r"(\d+)\s*Dex|Dex(?:terity)?\s*:?\s*(\d+)", p_s, re.IGNORECASE)
                            if m_rd:
                                req_parts["Dex"] = m_rd.group(1) or m_rd.group(2)
                            m_ri = re.search(r"(\d+)\s*Int|Int(?:elligence)?\s*:?\s*(\d+)", p_s, re.IGNORECASE)
                            if m_ri:
                                req_parts["Int"] = m_ri.group(1) or m_ri.group(2)
                    continue
                if kl == "levelreq" or (kl == "level" and in_requirements_block):
                    m_num = re.search(r"\d+", vv)
                    if m_num and int(m_num.group(0)) > 0:
                        req_parts["Level"] = m_num.group(0)
                    header_done = True
                    continue
                if kl in ("strreq", "str", "strength"):
                    m_num = re.search(r"\d+", vv)
                    if m_num and int(m_num.group(0)) > 0:
                        req_parts["Str"] = m_num.group(0)
                    header_done = True
                    continue
                if kl in ("dexreq", "dex", "dexterity"):
                    m_num = re.search(r"\d+", vv)
                    if m_num and int(m_num.group(0)) > 0:
                        req_parts["Dex"] = m_num.group(0)
                    header_done = True
                    continue
                if kl in ("intreq", "int", "intelligence"):
                    m_num = re.search(r"\d+", vv)
                    if m_num and int(m_num.group(0)) > 0:
                        req_parts["Int"] = m_num.group(0)
                    header_done = True
                    continue
                if kl == "ilvl":
                    prop_lines.append(f"Item Level: {vv}")
                    header_done = True
                    continue
                if kl == "evasion":
                    prop_lines.append(f"Evasion Rating: {vv}")
                    header_done = True
                    continue
                if kl == "weaponrange":
                    prop_lines.append(f"Weapon Range: {vv}")
                    header_done = True
                    continue
                if kl in _POB_KEEP_PROP_KEYS or (kl == "level" and rarity == "Gem"):
                    prop_lines.append(ln)
                    header_done = True
                    continue

            max_hdr = 1 if (rarity in ("Normal", "Magic", "Gem", "Currency") or "Unidentified" in flag_lines) else 2
            if not header_done and len(header_lines) < max_hdr and not ln.startswith("{"):
                header_lines.append(ln)
                if len(header_lines) >= max_hdr and not has_implicits_marker:
                    header_done = True
                continue

            if not has_implicits_marker:
                c_mod, bucket = _clean_pob_mod_line(ln, active_variants, is_implicit_section=False)
                if c_mod:
                    if bucket == "implicit":
                        implicit_lines.append(c_mod)
                    else:
                        explicit_lines.append(c_mod)
            continue

        # Inside post-`Implicits: N` mod section
        if implicits_remaining > 0:
            implicits_remaining -= 1
            c_mod, _ = _clean_pob_mod_line(ln, active_variants, is_implicit_section=True)
            if c_mod:
                implicit_lines.append(c_mod)
        else:
            c_mod, bucket = _clean_pob_mod_line(ln, active_variants, is_implicit_section=False)
            if c_mod:
                if bucket == "implicit":
                    implicit_lines.append(c_mod)
                else:
                    explicit_lines.append(c_mod)

    if not header_lines:
        return ""

    base_candidate = header_lines[-1]
    if not item_class:
        item_class = _infer_pob_item_class(base_candidate, rarity, slot_hint)

    top_block: list[str] = []
    if item_class:
        top_block.append(f"Item Class: {item_class}")
    top_block.append(f"Rarity: {rarity}")
    top_block.extend(header_lines)

    blocks: list[list[str]] = [top_block]
    if prop_lines:
        blocks.append(prop_lines)
    if req_parts:
        req_block = ["Requirements:"]
        for rk in ("Level", "Str", "Dex", "Int"):
            if rk in req_parts:
                req_block.append(f"{rk}: {req_parts[rk]}")
        blocks.append(req_block)
    if implicit_lines:
        blocks.append(implicit_lines)
    if explicit_lines:
        blocks.append(explicit_lines)
    if flag_lines:
        blocks.append(flag_lines)
    if note_lines:
        blocks.append(note_lines)

    return "\n--------\n".join("\n".join(b) for b in blocks if b)


def _parse_pob2_item(
    raw_text: str,
    *,
    slot_hint: str = "",
    variant_attr: str = "",
) -> ParsedItem | None:
    norm = _normalize_pob2_item_text(raw_text, slot_hint=slot_hint, variant_attr=variant_attr)
    if not norm:
        return None
    try:
        parsed = parse_item_text(norm)
    except Exception:
        return None
    if not parsed.item_class and slot_hint in _SLOT_DEFAULT_ITEM_CLASS:
        parsed.item_class = _SLOT_DEFAULT_ITEM_CLASS[slot_hint]
    if not parsed.icon_url:
        try:
            parsed.icon_url = get_icon_resolver().resolve(parsed)
        except Exception:
            pass
    return parsed


def _map_pob_slot_name(slot_name: str, parsed: ParsedItem | None = None) -> str | None:
    key = " ".join((slot_name or "").strip().lower().split())
    if not key:
        return None
    if key in _POB_SLOT_MAP:
        return _POB_SLOT_MAP[key]
    if key == "flask 1":
        if parsed is not None and parsed.item_class == "Mana Flasks":
            return "Mana Şişesi"
        return "Can Şişesi"
    if key == "flask 2":
        if parsed is not None and parsed.item_class == "Life Flasks":
            return "Can Şişesi"
        return "Mana Şişesi"
    if key in ("charm 1", "flask 3"):
        return "Tılsım 1"
    if key in ("charm 2", "flask 4"):
        return "Tılsım 2"
    if key in ("charm 3", "flask 5"):
        return "Tılsım 3"
    if key in ("charm 4", "flask 6"):
        return "Tılsım 4"
    if key in ("charm 5", "flask 7"):
        return "Tılsım 5"
    if key in ("charm 6", "flask 8"):
        return "Tılsım 6"
    return None


def _parse_comma_ints(raw: str | None) -> list[int]:
    if not raw:
        return []
    out: list[int] = []
    seen: set[int] = set()
    for tok in re.split(r"[,\s]+", raw.strip()):
        if not tok:
            continue
        try:
            val = int(tok)
        except ValueError:
            continue
        if val not in seen:
            seen.add(val)
            out.append(val)
    return out


def _is_pob_support_gem(gem_el: ET.Element, name_spec: str) -> bool:
    sup_attr = str(gem_el.attrib.get("support") or "").strip().lower()
    if sup_attr in ("true", "1", "yes"):
        return True
    gem_id = str(gem_el.attrib.get("gemId") or "").strip().lower()
    skill_id = str(gem_el.attrib.get("skillId") or "").strip().lower()
    variant_id = str(gem_el.attrib.get("variantId") or "").strip().lower()
    if "supportgem" in gem_id or "/support" in gem_id:
        return True
    if skill_id.startswith("support") or variant_id.startswith("support"):
        return True
    if name_spec.lower().endswith(" support"):
        return True
    return False


def parse_pob2_xml_character(xml_text: str, *, fallback_name: str = "") -> SyncedCharacter:
    """Parse a full Path of Building 2 (`.xml`) build into a `SyncedCharacter` snapshot."""
    cleaned = (xml_text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise PoEOAuthError("Boş PoB2 XML içeriği.")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        raise PoEOAuthError(f"Geçersiz PoB2 XML biçimi: {exc}") from exc

    build_el, raw_cls, raw_asc = _validate_pob2_xml_root(root)
    import_el = root.find("Import")
    imp_char = str(import_el.attrib.get("characterName") or "").strip() if import_el is not None else ""
    imp_acct = str(import_el.attrib.get("accountName") or "").strip() if import_el is not None else ""
    imp_league = str(import_el.attrib.get("lastLeague") or "").strip() if import_el is not None else ""

    fb_stem = _fallback_stem(fallback_name)
    char_name = (
        str(build_el.attrib.get("characterName") or "").strip()
        or imp_char
        or fb_stem
        or str(build_el.attrib.get("name") or "").strip()
        or (raw_asc if raw_asc.lower() not in ("", "none") else "")
        or raw_cls
        or "PoB2 Build"
    )
    char_class, base_class, ascendancy_class = _resolve_poe2_class_names(raw_cls, raw_asc)
    level = max(1, min(100, _safe_int(build_el.attrib.get("level"), 1)))
    league = (
        str(build_el.attrib.get("league") or "").strip()
        or imp_league
        or LOCAL_BUILD_LEAGUE_LABEL
    )
    acct_norm = _try_normalize_poe_ninja_account_key(imp_acct)
    account_name = acct_norm[0] if acct_norm else imp_acct

    # 1) Passive Tree (<Tree activeSpec="..."> -> <Spec nodes="..."> & <Sockets>)
    passive_hashes: list[int] = []
    ws_passives: dict[int, list[int]] = {}
    tree_jewel_item_ids: list[str] = []

    tree_el = root.find("Tree")
    if tree_el is not None:
        specs = tree_el.findall("Spec")
        if specs:
            active_spec_raw = str(tree_el.attrib.get("activeSpec") or "1").strip()
            active_spec = None
            for sp in specs:
                if str(sp.attrib.get("id") or "").strip() == active_spec_raw:
                    active_spec = sp
                    break
            if active_spec is None:
                idx = _safe_int(active_spec_raw, 1) - 1
                active_spec = specs[idx] if 0 <= idx < len(specs) else specs[0]

            passive_hashes = _parse_comma_ints(active_spec.attrib.get("nodes"))
            for ws_idx in (1, 2, 3):
                ws_raw = (
                    active_spec.attrib.get(f"weaponSet{ws_idx}Nodes")
                    or active_spec.attrib.get(f"nodesWeaponSet{ws_idx}")
                    or active_spec.attrib.get(f"set{ws_idx}Nodes")
                )
                ws_nodes = _parse_comma_ints(ws_raw)
                if ws_nodes:
                    ws_passives[ws_idx] = ws_nodes
                    for nid in ws_nodes:
                        if nid not in passive_hashes:
                            passive_hashes.append(nid)

            for ws_child in active_spec.findall("WeaponSetNodes"):
                ws_idx = _safe_int(ws_child.attrib.get("set") or ws_child.attrib.get("id"), 0)
                if ws_idx in (1, 2, 3):
                    ws_nodes = _parse_comma_ints(ws_child.attrib.get("nodes"))
                    if ws_nodes:
                        ws_passives.setdefault(ws_idx, [])
                        for nid in ws_nodes:
                            if nid not in ws_passives[ws_idx]:
                                ws_passives[ws_idx].append(nid)
                            if nid not in passive_hashes:
                                passive_hashes.append(nid)

            sockets_el = active_spec.find("Sockets")
            socket_iter = sockets_el.findall("Socket") if sockets_el is not None else active_spec.findall("Socket")
            for sock_el in socket_iter:
                iid = str(sock_el.attrib.get("itemId") or "").strip()
                if iid and iid != "0" and iid not in tree_jewel_item_ids:
                    tree_jewel_item_ids.append(iid)

    # 2) Items & Equipment Slots (<Items activeItemSet="...">)
    equipped: dict[str, ParsedItem] = {}
    jewels: list[ParsedItem] = []
    seen_jewel_ids: set[str] = set()

    items_el = root.find("Items")
    if items_el is not None:
        raw_items_by_id: dict[str, tuple[str, str]] = {}
        for item_el in items_el.findall("Item"):
            iid = str(item_el.attrib.get("id") or "").strip()
            body = (item_el.text or "").strip()
            if iid and body:
                raw_items_by_id[iid] = (body, str(item_el.attrib.get("variant") or "").strip())

        slot_containers: list[ET.Element] = []
        item_sets = items_el.findall("ItemSet")
        if item_sets:
            active_set_raw = str(items_el.attrib.get("activeItemSet") or "1").strip()
            chosen_set = None
            for iset in item_sets:
                if str(iset.attrib.get("id") or "").strip() == active_set_raw:
                    chosen_set = iset
                    break
            if chosen_set is None:
                s_idx = _safe_int(active_set_raw, 1) - 1
                chosen_set = item_sets[s_idx] if 0 <= s_idx < len(item_sets) else item_sets[0]
            slot_containers.append(chosen_set)
        slot_containers.append(items_el)

        for container in slot_containers:
            slot_els = container.findall("Slot")
            slot_names_norm = {
                " ".join(str(s.attrib.get("name") or "").strip().lower().split())
                for s in slot_els
            }
            uses_legacy_offhand = any(
                sn.startswith("offhand") or sn in ("weapon 3", "weapon 3 offhand")
                for sn in slot_names_norm
            )
            for slot_el in slot_els:
                sname = str(slot_el.attrib.get("name") or "").strip()
                iid = str(slot_el.attrib.get("itemId") or "").strip()
                if not sname or not iid or iid == "0" or iid not in raw_items_by_id:
                    continue
                raw_txt, var_attr = raw_items_by_id[iid]
                sname_low = " ".join(sname.lower().split())

                if sname_low.startswith("jewel"):
                    if iid not in seen_jewel_ids:
                        jparsed = _parse_pob2_item(raw_txt, slot_hint="Mücevher", variant_attr=var_attr)
                        if jparsed is not None:
                            seen_jewel_ids.add(iid)
                            jewels.append(jparsed)
                    continue

                if " jewel socket " in sname_low:
                    if iid not in seen_jewel_ids:
                        jparsed = _parse_pob2_item(raw_txt, slot_hint="Mücevher", variant_attr=var_attr)
                        if jparsed is not None and jparsed.item_class == "Jewels":
                            seen_jewel_ids.add(iid)
                            jewels.append(jparsed)
                    continue

                if not uses_legacy_offhand and sname_low == "weapon 2":
                    prelim_slot: str | None = "İkinci El"
                else:
                    prelim_slot = _map_pob_slot_name(sname, None)
                parsed = _parse_pob2_item(raw_txt, slot_hint=prelim_slot or "", variant_attr=var_attr)
                if parsed is None:
                    continue
                if not uses_legacy_offhand and sname_low == "weapon 2":
                    target_slot: str | None = "İkinci El"
                else:
                    target_slot = _map_pob_slot_name(sname, parsed)
                if target_slot and target_slot not in equipped:
                    equipped[target_slot] = parsed

            for sock_url_el in container.findall("SocketIdURL"):
                iid = str(sock_url_el.attrib.get("itemId") or "").strip()
                if not iid or iid == "0" or iid in seen_jewel_ids or iid not in raw_items_by_id:
                    continue
                raw_txt, var_attr = raw_items_by_id[iid]
                jparsed = _parse_pob2_item(raw_txt, slot_hint="Mücevher", variant_attr=var_attr)
                if jparsed is not None:
                    seen_jewel_ids.add(iid)
                    jewels.append(jparsed)

        for iid in tree_jewel_item_ids:
            if iid in seen_jewel_ids or iid not in raw_items_by_id:
                continue
            raw_txt, var_attr = raw_items_by_id[iid]
            jparsed = _parse_pob2_item(raw_txt, slot_hint="Mücevher", variant_attr=var_attr)
            if jparsed is not None:
                seen_jewel_ids.add(iid)
                jewels.append(jparsed)

    if jewels and "Mücevher" not in equipped:
        equipped["Mücevher"] = jewels[0]

    # 3) Skills & Support Gems (<Skills activeSkillSet="..."> -> <SkillSet> / <Skill> -> <Gem>)
    skills: list[SyncedSkillGroup] = []
    skills_el = root.find("Skills")
    if skills_el is not None:
        skill_sets = skills_el.findall("SkillSet")
        skill_elements: list[ET.Element] = []
        if skill_sets:
            active_sk_raw = str(skills_el.attrib.get("activeSkillSet") or "1").strip()
            chosen_sk_set = None
            for sk_set in skill_sets:
                if str(sk_set.attrib.get("id") or "").strip() == active_sk_raw:
                    chosen_sk_set = sk_set
                    break
            if chosen_sk_set is None:
                sk_idx = _safe_int(active_sk_raw, 1) - 1
                chosen_sk_set = skill_sets[sk_idx] if 0 <= sk_idx < len(skill_sets) else skill_sets[0]
            skill_elements.extend(chosen_sk_set.findall("Skill"))
        skill_elements.extend(skills_el.findall("Skill"))

        for sk_el in skill_elements:
            if str(sk_el.attrib.get("enabled", "true")).strip().lower() == "false":
                continue
            active_name = ""
            active_lvl = 0
            active_qual = 0
            supports: list[str] = []
            for gem_el in sk_el.findall("Gem"):
                if str(gem_el.attrib.get("enabled", "true")).strip().lower() == "false":
                    continue
                gname = str(
                    gem_el.attrib.get("nameSpec")
                    or gem_el.attrib.get("name")
                    or ""
                ).strip()
                if not gname:
                    raw_gid = str(gem_el.attrib.get("gemId") or gem_el.attrib.get("skillId") or "").strip()
                    gname = _clean_build_planner_gem_id(raw_gid)
                if not gname:
                    continue
                is_sup = _is_pob_support_gem(gem_el, gname)
                if not active_name and not is_sup:
                    active_name = gname
                    active_lvl = max(0, _safe_int(gem_el.attrib.get("level"), 0))
                    active_qual = max(0, _safe_int(gem_el.attrib.get("quality"), 0))
                else:
                    supports.append(gname)
            if active_name:
                skills.append(
                    SyncedSkillGroup(
                        name=active_name,
                        level=active_lvl,
                        quality=active_qual,
                        supports=supports,
                    )
                )

    anoint_id, anoint_name = _detect_amulet_anoint(equipped.get("Kolye"))
    return SyncedCharacter(
        name=char_name,
        char_class=char_class,
        base_class=base_class,
        ascendancy_class=ascendancy_class,
        league=league,
        level=level,
        account_name=account_name,
        synced_at=_utc_now_iso(),
        equipped_by_slot=equipped,
        jewels=jewels,
        skills=skills,
        passive_hashes=passive_hashes,
        weapon_set_passives=ws_passives,
        anoint_notable_id=anoint_id,
        anoint_notable_name=anoint_name,
    )


def _clean_build_planner_gem_id(raw_id: str) -> str:
    txt = (raw_id or "").strip()
    if not txt:
        return ""
    if "/" in txt:
        txt = txt.rsplit("/", 1)[-1].strip()
    for pfx in ("SkillGem", "SupportGem", "SpiritGem", "MetaGem", "Gem"):
        if txt.startswith(pfx) and len(txt) > len(pfx) and (txt[len(pfx)].isupper() or txt[len(pfx)] == "_"):
            txt = txt[len(pfx) :]
            break
    txt = txt.replace("_", " ")
    txt = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", txt)
    txt = " ".join(txt.split())
    return txt


def parse_build_planner_character(json_text: str, *, fallback_name: str = "") -> SyncedCharacter:
    """Parse an official GGG PoE 2 `BuildPlanner/*.build` JSON file into a `SyncedCharacter`."""
    cleaned = (json_text or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise PoEOAuthError("Boş .build JSON içeriği.")
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise PoEOAuthError(f"Geçersiz .build JSON biçimi: {exc}") from exc
    if not isinstance(data, dict):
        raise PoEOAuthError("Geçersiz .build JSON kökü: nesne bekleniyordu.")

    game = str(data.get("game") or "").strip().lower()
    if game in ("poe1", "poe", "path of exile 1"):
        raise PoEOAuthError("PoE 1 .build dosyası algılandı; lütfen PoE 2 build kullanın.")
    target_ver = str(data.get("targetVersion") or "").strip()
    if target_ver.startswith("3_"):
        raise PoEOAuthError(f"PoE 1 .build sürümü algılandı ({target_ver}).")

    build_sec = data.get("build") if isinstance(data.get("build"), dict) else {}
    char_sec = data.get("character") if isinstance(data.get("character"), dict) else {}

    def _pick(key: str) -> Any:
        if key in data and data[key] is not None:
            return data[key]
        if key in char_sec and char_sec[key] is not None:
            return char_sec[key]
        return build_sec.get(key)

    raw_asc = str(_pick("ascendancy") or _pick("ascendClassName") or "").strip()
    raw_cls = str(_pick("class") or _pick("className") or _pick("char_class") or "").strip()

    slug_probe = re.sub(r"[\s_\-]+", "", (raw_asc or raw_cls).lower())
    if slug_probe not in _ASCENDANCY_SLUG_MAP:
        if raw_cls.lower() in _POE1_ONLY_CLASSES or raw_asc.lower() in _POE1_ONLY_CLASSES:
            raise PoEOAuthError(f"PoE 1 sınıfı algılandı ({raw_asc or raw_cls}).")

    char_class, base_class, ascendancy_class = _resolve_poe2_class_names(
        raw_cls,
        raw_asc,
        allow_slug=True,
    )

    fb_stem = _fallback_stem(fallback_name)
    name = (
        str(_pick("name") or "").strip()
        or fb_stem
        or ascendancy_class
        or char_class
        or "BuildPlanner Build"
    )

    # Extract level (explicit `level`, or upper bound from `level_interval`, or 1)
    explicit_lvl = _safe_int(_pick("level"), 0)
    max_interval_lvl = 0

    def _scan_interval(iv: Any) -> None:
        nonlocal max_interval_lvl
        if isinstance(iv, (int, float)):
            v = int(iv)
            if 1 <= v <= 100:
                max_interval_lvl = max(max_interval_lvl, v)
        elif isinstance(iv, list):
            for elem in iv:
                if isinstance(elem, (int, float)):
                    v = int(elem)
                    if 1 <= v <= 100:
                        max_interval_lvl = max(max_interval_lvl, v)

    # Passives
    passive_hashes: list[int] = []
    ws_passives: dict[int, list[int]] = {}
    notable_by_low = {nb.name.lower(): nb for nb in all_notables()}
    raw_passives = _pick("passives")
    if isinstance(raw_passives, list):
        has_zero_ws = any(
            isinstance(p, dict) and p.get("weapon_set") == 0 for p in raw_passives
        )
        for p_entry in raw_passives:
            pid_raw = ""
            ws_val: int | None = None
            if isinstance(p_entry, (int, float)):
                pid_raw = str(int(p_entry))
            elif isinstance(p_entry, str):
                pid_raw = p_entry.strip()
            elif isinstance(p_entry, dict):
                pid_raw = str(p_entry.get("id") or p_entry.get("hash") or "").strip()
                _scan_interval(p_entry.get("level_interval"))
                if p_entry.get("weapon_set") is not None:
                    raw_ws_num = _safe_int(p_entry.get("weapon_set"), -1)
                    if has_zero_ws and 0 <= raw_ws_num <= 2:
                        ws_val = raw_ws_num + 1
                    elif 1 <= raw_ws_num <= 3:
                        ws_val = raw_ws_num
            if not pid_raw:
                continue
            nid: int | None = None
            if pid_raw.isdigit():
                nid = int(pid_raw)
            else:
                nb = notable_by_low.get(pid_raw.replace("_", " ").lower())
                if nb is not None:
                    nid = nb.option_id
            if nid is not None and 0 <= nid <= 65535:
                if nid not in passive_hashes:
                    passive_hashes.append(nid)
                if ws_val in (1, 2, 3):
                    ws_passives.setdefault(ws_val, [])
                    if nid not in ws_passives[ws_val]:
                        ws_passives[ws_val].append(nid)

    # Skills
    skills: list[SyncedSkillGroup] = []
    raw_skills = _pick("skills")
    if isinstance(raw_skills, list):
        for sk_entry in raw_skills:
            if isinstance(sk_entry, str):
                sk_name = _clean_build_planner_gem_id(sk_entry)
                if sk_name:
                    skills.append(SyncedSkillGroup(name=sk_name))
            elif isinstance(sk_entry, dict):
                _scan_interval(sk_entry.get("level_interval"))
                raw_sk_id = str(sk_entry.get("name") or sk_entry.get("id") or "").strip()
                sk_name = _clean_build_planner_gem_id(raw_sk_id)
                if not sk_name:
                    continue
                sup_names: list[str] = []
                for sup_entry in (sk_entry.get("support_skills") or sk_entry.get("supports") or []):
                    if isinstance(sup_entry, str):
                        sname = _clean_build_planner_gem_id(sup_entry)
                    elif isinstance(sup_entry, dict):
                        _scan_interval(sup_entry.get("level_interval"))
                        sname = _clean_build_planner_gem_id(
                            str(sup_entry.get("name") or sup_entry.get("id") or "")
                        )
                    else:
                        sname = ""
                    if sname:
                        sup_names.append(sname)
                skills.append(
                    SyncedSkillGroup(
                        name=sk_name,
                        level=max(0, _safe_int(sk_entry.get("level"), 0)),
                        quality=max(0, _safe_int(sk_entry.get("quality"), 0)),
                        supports=sup_names,
                    )
                )

    # Inventory slots (optional Unique items or raw item pastes)
    equipped: dict[str, ParsedItem] = {}
    raw_inv = _pick("inventory_slots")
    if isinstance(raw_inv, list):
        for inv_entry in raw_inv:
            if not isinstance(inv_entry, dict):
                continue
            _scan_interval(inv_entry.get("level_interval"))
            inv_id = str(inv_entry.get("inventory_id") or inv_entry.get("slot") or "").strip().lower()
            target_slot = _BUILD_PLANNER_SLOT_MAP.get(inv_id)
            if not target_slot or target_slot in equipped:
                continue
            raw_item_txt = str(inv_entry.get("item_text") or inv_entry.get("raw_text") or "").strip()
            unique_name = str(inv_entry.get("unique_name") or "").strip()
            if raw_item_txt:
                parsed = _parse_pob2_item(raw_item_txt, slot_hint=target_slot)
                if parsed is not None:
                    equipped[target_slot] = parsed
            elif unique_name:
                cls_hint = _SLOT_DEFAULT_ITEM_CLASS.get(target_slot, "")
                synth_lines = []
                if cls_hint:
                    synth_lines.append(f"Item Class: {cls_hint}")
                synth_lines.extend(["Rarity: Unique", unique_name, unique_name])
                try:
                    uparsed = parse_item_text("\n".join(synth_lines))
                    uparsed.icon_url = get_icon_resolver().resolve(uparsed)
                    equipped[target_slot] = uparsed
                except Exception:
                    continue

    level = max(1, min(100, explicit_lvl or max_interval_lvl or 1))
    league = str(_pick("league") or LOCAL_BUILD_LEAGUE_LABEL).strip() or LOCAL_BUILD_LEAGUE_LABEL
    anoint_id, anoint_name = _detect_amulet_anoint(equipped.get("Kolye"))

    return SyncedCharacter(
        name=name,
        char_class=char_class,
        base_class=base_class,
        ascendancy_class=ascendancy_class,
        league=league,
        level=level,
        synced_at=_utc_now_iso(),
        equipped_by_slot=equipped,
        skills=skills,
        passive_hashes=passive_hashes,
        weapon_set_passives=ws_passives,
        anoint_notable_id=anoint_id,
        anoint_notable_name=anoint_name,
    )


def _infer_dna_from_class_and_skills(
    char_class: str,
    base_class: str,
    skills: list[SyncedSkillGroup],
) -> tuple[str, list[str], list[str], list[str]]:
    """Infer `(preset_key, damage_types, playstyle_tags, defence_layers)` from class & active skills."""
    meta = _POE2_CLASS_META.get((char_class or "").strip().lower()) or _POE2_CLASS_META.get(
        (base_class or "").strip().lower()
    )
    preset_key = meta[3] if (meta and meta[3] in BUILD_PRESETS) else "custom"
    preset = BUILD_PRESETS.get(preset_key, BUILD_PRESETS["custom"])

    skill_blob = " ".join(
        f"{sg.name} {' '.join(sg.supports)}".lower() for sg in skills
    )
    cls_blob = f"{char_class} {base_class}".lower()

    dmg: list[str] = []
    tags: list[str] = []

    for dt, kws in (
        ("lightning", ("spark", "arc", "lightning", "tempest", "electro", "storm", "shock", "galvanic", "conductivity", "thunder", "plasma")),
        ("cold", ("frost", "ice", "cold", "comet", "glacial", "freeze", "frozen", "arctic", "hypothermia", "winter", "blizzard", "chill")),
        ("fire", ("flame", "fire", "incinerate", "ember", "infernal", "ignite", "fireball", "detonate", "molten", "volcanic", "ash", "solar")),
        ("chaos", ("chaos", "hexblast", "contagion", "essence drain", "poison", "plague", "toxic", "wither", "despair", "effigy", "profane")),
        ("phys", ("slam", "earthquake", "boneshatter", "sunder", "hammer", "mace", "bleed", "rend", "armour breaker", "stampede", "physical", "brutality", "impale")),
    ):
        if any(kw in skill_blob for kw in kws):
            dmg.append(dt)

    for pt, kws in (
        ("minion", ("skeletal", "skeleton", "zombie", "srs", "raging spirit", "spectre", "companion", "minion", "unearth", "offering")),
        ("totem", ("totem", "ballista", "ancestral")),
        ("spell", ("spark", "arc", "comet", "fireball", "flame wall", "frostbolt", "ice nova", "essence drain", "contagion", "hexblast", "bonestorm", "incinerate", "eye of winter", "ball lightning", "orb of storms", "cast on", "arcane", "spell")),
        ("hit", ("arrow", "shot", "strike", "slam", "throw", "slash", "wave", "flurry", "spear", "bolt", "grenade", "earthquake", "boneshatter", "hammer", "bell", "martial")),
        ("crit", ("critical", "crit", "eye of winter")),
        ("shock", ("shock", "lightning", "spark", "arc", "storm", "thunder", "tempest")),
        ("freeze", ("freeze", "frost", "glacial", "ice", "comet", "cold")),
        ("ignite", ("ignite", "flame", "fireball", "incinerate", "infernal")),
        ("poison", ("poison", "plague", "toxic")),
        ("bleed", ("bleed", "bleeding", "rend", "blood")),
    ):
        if any(kw in skill_blob for kw in kws):
            tags.append(pt)

    if not dmg:
        dmg.extend(preset.damage_types)
    if not tags:
        tags.extend(preset.playstyle_tags)
    else:
        for ptag in preset.playstyle_tags:
            if ptag == "crit" and ptag not in tags:
                tags.append(ptag)

    if "shaman" in cls_blob and "shaman_bonded" not in tags:
        tags.append("shaman_bonded")

    defs = list(preset.defence_layers)
    if not defs:
        if any(c in cls_blob for c in ("sorceress", "stormweaver", "chronomancer")):
            defs = ["es"]
        elif any(c in cls_blob for c in ("witch", "infernalist", "lich", "blood mage")):
            defs = ["life", "es"]
        elif any(c in cls_blob for c in ("warrior", "titan", "warbringer", "smith")):
            defs = ["life", "armour"]
        elif any(c in cls_blob for c in ("ranger", "deadeye", "pathfinder", "huntress", "amazon", "ritualist")):
            defs = ["life", "evasion"]
        elif any(c in cls_blob for c in ("monk", "invoker", "chayula", "shadow", "assassin")):
            defs = ["evasion", "es"]
        elif any(c in cls_blob for c in ("druid", "shaman", "oracle")):
            defs = ["life", "armour", "es"]
        else:
            defs = ["life", "armour", "evasion"]

    clean_dmg = [k for k in DAMAGE_TYPE_KEYS if k in dmg]
    clean_tags = [k for k in PLAYSTYLE_TAG_KEYS if k in tags]
    clean_defs = [k for k in DEFENCE_LAYER_KEYS if k in defs]
    return preset_key, clean_dmg, clean_tags, clean_defs


def _build_profile_for_metadata_only(synced: SyncedCharacter, *, source: str = "oauth") -> BuildProfile:
    preset_key, dmg, tags, defs = _infer_dna_from_class_and_skills(
        synced.char_class,
        synced.base_class,
        synced.skills,
    )
    prof_name = f"{synced.name} ({synced.char_class})" if synced.char_class else synced.name
    return BuildProfile(
        name=prof_name,
        preset_key=preset_key,
        char_class=synced.char_class or synced.base_class,
        level=max(1, min(100, int(synced.level or 1))),
        source=source,
        damage_types=dmg,
        playstyle_tags=tags,
        defence_layers=defs,
    )


def load_local_poe2_character(
    file_path: str | Path,
) -> tuple[SyncedCharacter, BuildProfile | None]:
    """Load a local PoB2 `.xml` or PoE 2 `BuildPlanner/*.build` file into `(SyncedCharacter, BuildProfile)`."""
    p = Path(str(file_path).strip()).expanduser()
    if not p.exists() or not p.is_file():
        raise PoEOAuthError(f"Yerel build dosyası bulunamadı: {p}")
    try:
        st = p.stat()
    except OSError as exc:
        raise PoEOAuthError(f"Yerel build dosyası okunamadı: {exc}") from exc
    if st.st_size <= 0:
        raise PoEOAuthError(f"Yerel build dosyası boş: {p.name}")
    if st.st_size > _MAX_LOCAL_BUILD_BYTES:
        raise PoEOAuthError(f"Yerel build dosyası 5 MB sınırını aşıyor: {p.name}")

    content = p.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").strip()
    if not content:
        raise PoEOAuthError(f"Yerel build dosyası boş: {p.name}")

    # Optional raw PoB2 base64+zlib share code saved inside a file
    if not content.startswith(("<", "{")):
        raw_code = content[5:].strip() if content.lower().startswith("pob2:") else content
        compact = "".join(raw_code.split()).replace("-", "+").replace("_", "/")
        pad_len = (-len(compact)) % 4
        if pad_len:
            compact += "=" * pad_len
        try:
            compressed = base64.b64decode(compact, validate=True)
            decomp = zlib.decompressobj()
            xml_bytes = decomp.decompress(compressed, _MAX_LOCAL_BUILD_BYTES + 1)
            if len(xml_bytes) <= _MAX_LOCAL_BUILD_BYTES and not decomp.unconsumed_tail:
                content = xml_bytes.decode("utf-8")
        except Exception as exc:
            raise PoEOAuthError(f"Tanınmayan yerel build dosya biçimi: {p.name}") from exc

    if content.startswith("<"):
        synced = parse_pob2_xml_character(content, fallback_name=p.stem)
        pob_prof, _err = _parse_pob2_xml(content, source="pob2")
        has_player_stats = "<PlayerStat" in content
        if pob_prof is not None and has_player_stats:
            gear_prof = synced.to_build_profile(base=pob_prof)
            pob_prof.name = gear_prof.name
            pob_prof.char_class = synced.char_class or pob_prof.char_class
            pob_prof.level = synced.level
            if pob_prof.preset_key == "custom" and gear_prof.preset_key != "custom":
                pob_prof.preset_key = gear_prof.preset_key
            pob_prof.damage_types = [
                k for k in DAMAGE_TYPE_KEYS if k in set(pob_prof.damage_types) | set(gear_prof.damage_types)
            ]
            pob_prof.playstyle_tags = [
                k for k in PLAYSTYLE_TAG_KEYS if k in set(pob_prof.playstyle_tags) | set(gear_prof.playstyle_tags)
            ]
            pob_prof.defence_layers = [
                k for k in DEFENCE_LAYER_KEYS if k in set(pob_prof.defence_layers) | set(gear_prof.defence_layers)
            ]
            return synced, pob_prof

        if synced.equipped_by_slot:
            prof = synced.to_build_profile(base=pob_prof)
            prof.source = "pob2"
            return synced, prof
        if pob_prof is not None:
            return synced, pob_prof
        return synced, _build_profile_for_metadata_only(synced, source="pob2")

    if content.startswith("{"):
        synced = parse_build_planner_character(content, fallback_name=p.stem)
        try:
            raw_json = json.loads(content)
        except Exception:
            raw_json = {}
        has_explicit_stats = isinstance(raw_json, dict) and any(
            k in raw_json for k in ("resistances", "stats", "fire_res", "spirit", "spirit_total", "attributes")
        )
        if has_explicit_stats:
            dot_prof, _err = import_build_file(content)
            if dot_prof is not None:
                if not dot_prof.has_dna():
                    _pk, dmg, tags, defs = _infer_dna_from_class_and_skills(
                        synced.char_class,
                        synced.base_class,
                        synced.skills,
                    )
                    dot_prof.damage_types = dmg
                    dot_prof.playstyle_tags = tags
                    dot_prof.defence_layers = defs
                return synced, dot_prof
        if synced.equipped_by_slot:
            prof = synced.to_build_profile()
            prof.source = "dotbuild"
            return synced, prof
        return synced, _build_profile_for_metadata_only(synced, source="dotbuild")

    raise PoEOAuthError(f"Desteklenmeyen yerel build dosyası: {p.name}")


_POB2_SHARE_URL_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "pobb.in",
        re.compile(
            r"^(?:https?://(?:www\.)?pobb\.in/(?:u/[^/\s?#]+/)?(?:pob/)?|pob2://pobb\.?in/+)([A-Za-z0-9_-]+)(?:[/?#].*)?$",
            re.IGNORECASE,
        ),
        "https://pobb.in/pob/{id}",
    ),
    (
        "poe.ninja",
        re.compile(
            r"^(?:https?://(?:www\.)?poe2?\.ninja/(?:poe2/)?pob/(?:raw/)?|pob2://poeninja/+)([A-Za-z0-9_-]+)(?:[/?#].*)?$",
            re.IGNORECASE,
        ),
        "https://poe.ninja/poe2/pob/raw/{id}",
    ),
    (
        "Maxroll",
        re.compile(
            r"^(?:https?://(?:www\.)?maxroll\.gg/poe2/(?:api/)?pob/|pob2://maxroll/+)([A-Za-z0-9_-]+)(?:[/?#].*)?$",
            re.IGNORECASE,
        ),
        "https://maxroll.gg/poe2/api/pob/{id}",
    ),
    (
        "PoE2DB",
        re.compile(
            r"^(?:https?://(?:www\.)?poe2db\.tw/pob/|pob2://poe2db/+)([A-Za-z0-9_-]+)(?:/raw)?(?:[/?#].*)?$",
            re.IGNORECASE,
        ),
        "https://poe2db.tw/pob/{id}/raw",
    ),
    (
        "pob.codes",
        re.compile(
            r"^(?:https?://(?:www\.|api\.)?pob\.codes/(?:b/)?|pob2://pobcodes/+)([A-Za-z0-9_-]+)(?:/raw)?(?:[/?#].*)?$",
            re.IGNORECASE,
        ),
        "https://api.pob.codes/{id}/raw",
    ),
)

_GENERIC_POB_PLACEHOLDER_NAMES: frozenset[str] = frozenset(
    {
        "",
        "default",
        "build",
        "new build",
        "unnamed",
        "unnamed build",
        "pob build",
        "pob2 build",
        "poe2 build",
        "yerel build",
        "none",
    }
)


def resolve_pob2_share_url(raw_text: str) -> tuple[str, str] | None:
    """If *raw_text* is a supported PoB2 share URL (`pobb.in`, `poe.ninja/poe2/pob`, `Maxroll`, `PoE2DB`, `pob.codes`), return `(site_label, raw_download_url)`."""
    cand = (raw_text or "").strip()
    if not cand or "\n" in cand or "\r" in cand or " " in cand:
        return None
    for site_label, pattern, url_tmpl in _POB2_SHARE_URL_RULES:
        m = pattern.match(cand)
        if m:
            share_id = m.group(1).strip()
            if share_id:
                return site_label, url_tmpl.format(id=share_id)
    return None


def decode_pob2_code_to_xml(raw_code: str) -> str:
    """Decode a Base64 / URL-safe Base64 + zlib PoB2 export code into UTF-8 XML."""
    cleaned = (raw_code or "").lstrip("\ufeff").strip()
    if not cleaned:
        raise PoEOAuthError("Boş PoB2 kodu.")
    if cleaned.lower().startswith("pob2:"):
        cleaned = cleaned[5:].strip()
    compact = "".join(cleaned.split()).replace("-", "+").replace("_", "/")
    if not compact:
        raise PoEOAuthError("Boş PoB2 kodu.")
    pad_len = (-len(compact)) % 4
    if pad_len:
        compact += "=" * pad_len
    try:
        compressed = base64.b64decode(compact, validate=True)
    except Exception as exc:
        raise PoEOAuthError("Geçersiz PoB2 Base64 kodu.") from exc
    try:
        decomp = zlib.decompressobj()
        xml_bytes = decomp.decompress(compressed, _MAX_LOCAL_BUILD_BYTES + 1)
        if len(xml_bytes) > _MAX_LOCAL_BUILD_BYTES or decomp.unconsumed_tail:
            raise PoEOAuthError("PoB2 verisi 5 MB güvenlik sınırını aşıyor.")
    except PoEOAuthError:
        raise
    except Exception as exc:
        raise PoEOAuthError("PoB2 sıkıştırılmış verisi açılamadı (zlib hatası).") from exc
    try:
        xml_text = xml_bytes.decode("utf-8").lstrip("\ufeff").strip()
    except UnicodeDecodeError as exc:
        raise PoEOAuthError("PoB2 XML içeriği geçerli UTF-8 değil.") from exc
    if not xml_text.startswith("<"):
        raise PoEOAuthError("PoB2 kodu geçerli bir XML yapısı içermiyor.")
    return xml_text


def looks_like_pob2_clipboard(raw_text: str) -> bool:
    """Fast (<1ms, offline) check whether clipboard text is a PoB2 code, XML, or share URL."""
    txt = (raw_text or "").lstrip("\ufeff").strip()
    if not txt or len(txt) > _MAX_LOCAL_BUILD_BYTES:
        return False
    if resolve_pob2_share_url(txt) is not None:
        return True
    if txt.startswith("<"):
        head = txt[:512]
        return "<PathOfBuilding" in head
    if txt.startswith("{"):
        try:
            parse_build_planner_character(txt)
            return True
        except Exception:
            return False
    # Never mistake multi-line in-game item copies ("Item Class: ...", "Rarity: ...") for PoB codes
    if txt.startswith(("Item Class:", "Rarity:")):
        return False
    body = txt[5:].strip() if txt.lower().startswith("pob2:") else txt
    compact = "".join(body.split())
    if len(compact) < 28 or not re.fullmatch(r"[A-Za-z0-9+/_=-]+", compact):
        return False
    try:
        xml_text = decode_pob2_code_to_xml(txt)
    except PoEOAuthError:
        return False
    return "<PathOfBuilding" in xml_text[:512]


@dataclass
class ParsedPoB2Import:
    """Full parsed result from a PoB2 export code, XML, `.build` JSON, or share URL."""

    character: SyncedCharacter
    profile: BuildProfile
    has_explicit_name: bool = False
    source_label: str = "PoB2"


def classes_match_for_pob_character(existing_char_class: str, imported: SyncedCharacter) -> bool:
    """Return True if *imported* matches *existing_char_class* (Ascendancy-exact when both ascended, else base class)."""
    ex_raw = (existing_char_class or "").strip()
    if not ex_raw:
        return False
    ex_disp, ex_base, ex_asc = _resolve_poe2_class_names("", ex_raw, allow_slug=True)
    imp_asc = (imported.ascendancy_class or "").strip()
    imp_base = (imported.base_class or "").strip()
    imp_disp = (imported.char_class or "").strip()
    if not imp_base and imp_disp:
        _d, imp_base, _a = _resolve_poe2_class_names("", imp_disp, allow_slug=True)
        if not imp_asc and _a:
            imp_asc = _a

    if ex_asc and imp_asc:
        return ex_asc.lower() == imp_asc.lower()
    if ex_base and imp_base:
        return ex_base.lower() == imp_base.lower()
    left = (ex_disp or ex_raw).strip().lower()
    right = (imp_disp or imp_asc or imp_base).strip().lower()
    return bool(left and right and left == right)


def _merge_xml_character_and_profile(
    xml_text: str,
    *,
    fallback_name: str = "",
) -> tuple[SyncedCharacter, BuildProfile, bool]:
    root = ET.fromstring(xml_text)
    build_el, raw_cls, raw_asc = _validate_pob2_xml_root(root)
    import_el = root.find("Import")
    build_char_name = str(build_el.attrib.get("characterName") or "").strip()
    imp_char_name = (
        str(import_el.attrib.get("characterName") or "").strip() if import_el is not None else ""
    )
    build_title_name = str(build_el.attrib.get("name") or "").strip()

    cls_names_low = {
        s.strip().lower()
        for s in (raw_cls, raw_asc, *_resolve_poe2_class_names(raw_cls, raw_asc))
        if s and s.strip()
    }
    has_explicit_name = False
    for cand, allow_class_coincidence in (
        (build_char_name, True),
        (imp_char_name, True),
        (build_title_name, False),
    ):
        c_low = cand.strip().lower()
        if not c_low or c_low in _GENERIC_POB_PLACEHOLDER_NAMES:
            continue
        if not allow_class_coincidence and c_low in cls_names_low:
            continue
        has_explicit_name = True
        break

    synced = parse_pob2_xml_character(xml_text, fallback_name=fallback_name)
    pob_prof, _err = _parse_pob2_xml(xml_text, source="pob2")
    has_player_stats = "<PlayerStat" in xml_text
    if pob_prof is not None and has_player_stats:
        gear_prof = synced.to_build_profile(base=pob_prof)
        pob_prof.name = gear_prof.name
        pob_prof.char_class = synced.char_class or pob_prof.char_class
        pob_prof.level = synced.level
        if pob_prof.preset_key == "custom" and gear_prof.preset_key != "custom":
            pob_prof.preset_key = gear_prof.preset_key
        pob_prof.damage_types = [
            k for k in DAMAGE_TYPE_KEYS if k in set(pob_prof.damage_types) | set(gear_prof.damage_types)
        ]
        pob_prof.playstyle_tags = [
            k for k in PLAYSTYLE_TAG_KEYS if k in set(pob_prof.playstyle_tags) | set(gear_prof.playstyle_tags)
        ]
        pob_prof.defence_layers = [
            k for k in DEFENCE_LAYER_KEYS if k in set(pob_prof.defence_layers) | set(gear_prof.defence_layers)
        ]
        return synced, pob_prof, has_explicit_name

    if synced.equipped_by_slot:
        prof = synced.to_build_profile(base=pob_prof)
        prof.source = "pob2"
        return synced, prof, has_explicit_name
    if pob_prof is not None:
        return synced, pob_prof, has_explicit_name
    return synced, _build_profile_for_metadata_only(synced, source="pob2"), has_explicit_name


def parse_pob2_character_input(
    raw_input: str,
    *,
    http_client: httpx.Client | None = None,
    fallback_league: str = "",
    fallback_name: str = "",
    account_name: str = "",
) -> ParsedPoB2Import:
    """Parse a raw PoB2 code (`Copy PoB code`), PoB2 XML, `.build` JSON, or PoB share URL into `ParsedPoB2Import`."""
    content = (raw_input or "").lstrip("\ufeff").strip()
    if not content:
        raise PoEOAuthError("Lütfen geçerli bir PoB2 kodu veya paylaşım linki yapıştırın.")

    source_label = "PoB2"
    share_match = resolve_pob2_share_url(content)
    if share_match is not None:
        site_label, raw_url = share_match
        source_label = site_label
        owns_client = http_client is None
        client = http_client or httpx.Client(timeout=15.0, follow_redirects=True)
        try:
            resp = client.get(
                raw_url,
                headers={
                    "User-Agent": f"PoE2ExaltOverlay/{__version__} (https://github.com/akinba/poe2-exalt-overlay)",
                    "Accept": "text/plain, application/json, application/xml, */*",
                },
            )
        except httpx.HTTPError as exc:
            raise PoEOAuthError(f"{site_label} bağlantısı kurulamadı: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        if resp.status_code == 404:
            raise PoEOAuthError(f"{site_label} üzerindeki PoB kaydı bulunamadı (HTTP 404).")
        if resp.status_code >= 400:
            raise PoEOAuthError(f"{site_label} PoB verisi alınamadı (HTTP {resp.status_code}).")
        if len(resp.content) > _MAX_LOCAL_BUILD_BYTES:
            raise PoEOAuthError(f"{site_label} PoB yanıtı 5 MB sınırını aşıyor.")

        fetched = (resp.text or "").lstrip("\ufeff").strip()
        if not fetched:
            raise PoEOAuthError(f"{site_label} boş PoB yanıtı döndürdü.")
        if fetched.startswith("{"):
            try:
                jbody = json.loads(fetched)
            except Exception:
                jbody = None
            if isinstance(jbody, dict):
                unwrapped = ""
                for k in ("pobCode", "code", "pob", "xml", "data", "content"):
                    val = jbody.get(k)
                    if isinstance(val, str) and val.strip():
                        unwrapped = val.strip()
                        break
                    if isinstance(val, dict):
                        for sk in ("pobCode", "code", "xml"):
                            sval = val.get(sk)
                            if isinstance(sval, str) and sval.strip():
                                unwrapped = sval.strip()
                                break
                        if unwrapped:
                            break
                if unwrapped:
                    fetched = unwrapped
        content = fetched

    if not content.startswith(("<", "{")):
        content = decode_pob2_code_to_xml(content)

    if content.startswith("<"):
        try:
            synced, prof, has_explicit_name = _merge_xml_character_and_profile(
                content,
                fallback_name=fallback_name,
            )
        except ET.ParseError as exc:
            raise PoEOAuthError(f"Geçersiz PoB2 XML biçimi: {exc}") from exc
    elif content.startswith("{"):
        synced = parse_build_planner_character(content, fallback_name=fallback_name)
        try:
            raw_json = json.loads(content)
        except Exception:
            raw_json = {}
        raw_jname = ""
        if isinstance(raw_json, dict):
            raw_jname = str(
                raw_json.get("characterName")
                or raw_json.get("name")
                or (
                    raw_json.get("character", {}).get("name")
                    if isinstance(raw_json.get("character"), dict)
                    else ""
                )
                or ""
            ).strip()
        has_explicit_name = bool(
            raw_jname and raw_jname.lower() not in _GENERIC_POB_PLACEHOLDER_NAMES
        )
        dot_prof, _err = import_build_file(content)
        if dot_prof is not None and synced.equipped_by_slot:
            prof = synced.to_build_profile(base=dot_prof)
            prof.source = "pob2"
        elif synced.equipped_by_slot:
            prof = synced.to_build_profile()
            prof.source = "pob2"
        elif dot_prof is not None:
            prof = dot_prof
        else:
            prof = _build_profile_for_metadata_only(synced, source="pob2")
    else:
        raise PoEOAuthError("Tanınmayan PoB2 veri biçimi.")

    fb_lg = (fallback_league or "").strip()
    if fb_lg and (not synced.league or synced.league == LOCAL_BUILD_LEAGUE_LABEL):
        synced.league = fb_lg

    if not synced.account_name and (account_name or "").strip():
        acct_norm = _try_normalize_poe_ninja_account_key(account_name)
        synced.account_name = acct_norm[0] if acct_norm is not None else account_name.strip()

    synced.synced_at = _utc_now_iso()
    return ParsedPoB2Import(
        character=synced,
        profile=prof,
        has_explicit_name=has_explicit_name,
        source_label=source_label,
    )


def _try_normalize_poe_ninja_account_key(account_or_url: str) -> tuple[str, str] | None:
    raw = (account_or_url or "").strip()
    if not raw:
        return None
    m_url = _NINJA_URL_PROFILE_RE.search(raw)
    if m_url:
        raw = unquote(m_url.group(1)).strip()
    else:
        raw = unquote(raw).strip().strip("/")
    m_acct = _NINJA_ACCT_KEY_RE.match(raw)
    if not m_acct:
        return None
    base_name = m_acct.group(1).strip()
    discrim = m_acct.group(2).strip()
    if not base_name or not discrim or "/" in base_name or ":" in base_name:
        return None
    return f"{base_name}#{discrim}", f"{base_name}-{discrim}"


def normalize_poe_ninja_account_key(account_or_url: str) -> tuple[str, str]:
    """Normalize `'Name#1234'`, `'Name-1234'`, or a `poe.ninja/poe2/profile/...` URL -> `('Name#1234', 'Name-1234')`."""
    res = _try_normalize_poe_ninja_account_key(account_or_url)
    if res is None:
        raise PoEOAuthError(
            "Geçerli bir PoE 2 hesap adı (Ad#1234 / Ad-1234) veya poe.ninja profil adresi girin."
        )
    return res


def _norm_char_key(name: str) -> str:
    """Normalize character name for matching (Unicode/Turkish İ/I/ı-safe)."""
    return (
        (name or "")
        .strip()
        .replace("İ", "i")
        .replace("I", "i")
        .replace("ı", "i")
        .lower()
        .replace("i\u0307", "i")
    )


def _extract_client_char_info(client_log_char: Any | None) -> tuple[str, str, int, str]:
    """Extract ``(name, char_class, level, league)`` from a DetectedClientCharacter or dict."""
    if client_log_char is None:
        return "", "", 0, ""
    if isinstance(client_log_char, dict):
        cname = str(client_log_char.get("name") or "").strip()
        cclass = str(
            client_log_char.get("char_class") or client_log_char.get("class") or ""
        ).strip()
        clevel = max(0, min(100, _safe_int(client_log_char.get("level"), 0)))
        cleague = str(client_log_char.get("league") or "").strip()
        return cname, cclass, clevel, cleague
    cname = str(getattr(client_log_char, "name", "") or "").strip()
    cclass = str(
        getattr(client_log_char, "char_class", "")
        or getattr(client_log_char, "class_name", "")
        or ""
    ).strip()
    clevel = max(0, min(100, _safe_int(getattr(client_log_char, "level", 0), 0)))
    cleague = str(getattr(client_log_char, "league", "") or "").strip()
    return cname, cclass, clevel, cleague


def fetch_poe_ninja_characters(
    account_or_url: str,
    *,
    http_client: httpx.Client | None = None,
    force_refresh: bool = False,
    cache_bucket: int | None = None,
) -> list[dict[str, Any]]:
    """Fetch public PoE 2 character list & skills from `poe.ninja` without any GGG OAuth Client ID."""
    canonical_account, ninja_key = normalize_poe_ninja_account_key(account_or_url)
    if cache_bucket is not None:
        bucket = max(0, int(cache_bucket))
    elif force_refresh:
        bucket = max(1, int(time.time() // 60))
    else:
        bucket = max(1, int(time.time() // 300))
    encoded_key = quote(ninja_key, safe="")
    url = f"{POE_NINJA_PROFILE_API_URL}/{encoded_key}/{bucket}"
    headers = {
        "Accept": "application/json",
        "User-Agent": f"PoE2ExaltOverlay/{__version__}",
    }

    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=10.0, follow_redirects=True)
    try:
        resp = client.get(url, headers=headers, timeout=10.0)
        if bucket != 0 and resp.status_code in (400, 404):
            fallback_url = f"{POE_NINJA_PROFILE_API_URL}/{encoded_key}/0"
            resp = client.get(fallback_url, headers=headers, timeout=10.0)
    except httpx.HTTPError as exc:
        raise PoEOAuthError(f"poe.ninja bağlantı hatası: {exc}") from exc
    finally:
        if owns_client:
            client.close()

    if resp.status_code == 404:
        raise PoEOAuthError(
            f"poe.ninja üzerinde '{canonical_account}' profili bulunamadı (profilinizin poe.ninja ile senkronize olduğundan emin olun).",
            status_code=404,
        )
    if resp.status_code == 429:
        raise PoEOAuthError("poe.ninja hız sınırına ulaşıldı (HTTP 429).", status_code=429)
    if resp.status_code >= 400:
        raise PoEOAuthError(
            f"poe.ninja API hatası (HTTP {resp.status_code}).",
            status_code=resp.status_code,
        )

    try:
        payload = resp.json()
    except Exception as exc:
        raise PoEOAuthError("poe.ninja geçersiz JSON yanıtı döndürdü.") from exc

    raw_list: list[Any]
    if isinstance(payload, list):
        raw_list = payload
    elif isinstance(payload, dict):
        for list_key in ("characters", "entries", "results", "data"):
            if isinstance(payload.get(list_key), list):
                raw_list = payload[list_key]
                break
        else:
            raw_list = [payload] if payload.get("name") else []
    else:
        raise PoEOAuthError("poe.ninja beklenmeyen veri biçimi döndürdü.")

    out: list[dict[str, Any]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        cname = str(item.get("name") or "").strip()
        if not cname:
            continue
        league = str(item.get("league") or item.get("leagueName") or "Standard").strip() or "Standard"
        league_url = str(
            item.get("leagueUrl")
            or item.get("leagueSlug")
            or re.sub(r"[^a-z0-9\-]+", "", league.lower().replace(" ", "-"))
            or "standard"
        ).strip()
        cls_name = str(item.get("className") or item.get("class") or "").strip()
        lvl = max(1, min(100, _safe_int(item.get("level"), 1)))
        is_cur = bool(item.get("isCurrent", item.get("current", False)))
        updated = str(item.get("updated") or item.get("updatedAt") or "").strip()

        norm_skills: list[dict[str, Any]] = []
        for sk in item.get("skills") or []:
            if isinstance(sk, dict):
                sk_name = str(sk.get("name") or sk.get("typeLine") or "").strip()
                if sk_name:
                    sk_copy = dict(sk)
                    sk_copy["name"] = sk_name
                    sk_copy["icon"] = str(sk.get("icon") or sk.get("iconUrl") or sk.get("icon_url") or "").strip()
                    norm_skills.append(sk_copy)
            elif isinstance(sk, str) and sk.strip():
                norm_skills.append({"name": sk.strip(), "icon": ""})

        entry = dict(item)
        entry.update({
            "name": cname,
            "level": lvl,
            "league": league,
            "leagueUrl": league_url,
            "className": cls_name,
            "isCurrent": is_cur,
            "updated": updated,
            "skills": norm_skills,
            "accountName": str(item.get("accountName") or item.get("account") or canonical_account).strip()
            or canonical_account,
        })
        out.append(entry)
    return out


def poe_ninja_entry_to_summary(entry: dict[str, Any]) -> PoECharacterSummary:
    """Build a `PoECharacterSummary(id='ninja:{league_url}:{name}', ...)` from a `poe.ninja` character dict."""
    name = str(entry.get("name") or "").strip()
    league = str(entry.get("league") or entry.get("leagueName") or "Standard").strip() or "Standard"
    league_url = str(
        entry.get("leagueUrl")
        or entry.get("leagueSlug")
        or re.sub(r"[^a-z0-9\-]+", "", league.lower().replace(" ", "-"))
        or "standard"
    ).strip()
    raw_cls = str(entry.get("className") or entry.get("class") or "").strip()
    disp_cls, _base, _asc = _resolve_poe2_class_names("", raw_cls, allow_slug=True)
    lvl = max(1, min(100, _safe_int(entry.get("level"), 1)))
    return PoECharacterSummary(
        id=f"ninja:{league_url}:{name}",
        name=name,
        char_class=disp_cls or raw_cls,
        league=league,
        level=lvl,
        experience=max(0, _safe_int(entry.get("experience"), 0)),
        current=bool(entry.get("isCurrent", entry.get("current", False))),
    )


def synced_character_from_poe_ninja_entry(
    entry: dict[str, Any],
    *,
    local_dir: str | Path | None = None,
) -> tuple[SyncedCharacter, BuildProfile | None]:
    """Convert a `poe.ninja` character entry into `(SyncedCharacter, BuildProfile)` with automatic local PoB2 gear merge."""
    if not isinstance(entry, dict) or not str(entry.get("name") or "").strip():
        raise PoEOAuthError("Geçersiz poe.ninja karakter kaydı.")

    summary = poe_ninja_entry_to_summary(entry)
    raw_cls = str(entry.get("className") or entry.get("class") or "").strip()
    char_class, base_class, ascendancy_class = _resolve_poe2_class_names("", raw_cls, allow_slug=True)

    raw_acct = str(entry.get("accountName") or entry.get("account") or "").strip()
    acct_norm = _try_normalize_poe_ninja_account_key(raw_acct)
    account_name = acct_norm[0] if acct_norm else raw_acct

    ninja_skills: list[SyncedSkillGroup] = []
    ninja_icon_by_low: dict[str, str] = {}
    for sk in entry.get("skills") or []:
        if isinstance(sk, dict):
            sname = str(sk.get("name") or sk.get("typeLine") or "").strip()
            sicon = str(sk.get("icon") or sk.get("iconUrl") or sk.get("icon_url") or "").strip()
            slvl = max(0, _safe_int(sk.get("level"), 0))
            squal = max(0, _safe_int(sk.get("quality"), 0))
            ssups = [
                str(sup.get("name") if isinstance(sup, dict) else sup).strip()
                for sup in (sk.get("supports") or sk.get("supportGems") or [])
                if str(sup.get("name") if isinstance(sup, dict) else sup).strip()
            ]
        elif isinstance(sk, str) and sk.strip():
            sname, sicon, slvl, squal, ssups = sk.strip(), "", 0, 0, []
        else:
            continue
        if not sname:
            continue
        if sicon:
            ninja_icon_by_low[sname.lower()] = sicon
        ninja_skills.append(
            SyncedSkillGroup(
                name=sname,
                level=slvl,
                quality=squal,
                supports=ssups,
                icon_url=sicon,
            )
        )

    synced = SyncedCharacter(
        name=summary.name,
        char_class=char_class or raw_cls,
        base_class=base_class,
        ascendancy_class=ascendancy_class,
        league=summary.league,
        level=summary.level,
        experience=summary.experience,
        account_name=account_name,
        synced_at=_utc_now_iso(),
        skills=ninja_skills,
    )

    # Smart merge: check if a local PoB2 `.xml` (or `.build`) matches this character's name
    target_key = _norm_char_key(summary.name)
    local_candidates = discover_local_poe2_characters(local_dir)
    matched_paths: list[Path] = [
        fpath
        for loc_sum, fpath in local_candidates
        if _norm_char_key(loc_sum.name) == target_key or _norm_char_key(fpath.stem) == target_key
    ]
    # Prefer PoB2 `.xml` over `.build` when both exist
    matched_paths.sort(key=lambda p: (0 if p.suffix.lower() == ".xml" else 1))

    for mpath in matched_paths:
        try:
            local_char, local_prof = load_local_poe2_character(mpath)
        except PoEOAuthError:
            continue

        synced.equipped_by_slot = dict(local_char.equipped_by_slot)
        synced.jewels = list(local_char.jewels)
        synced.passive_hashes = list(local_char.passive_hashes)
        synced.weapon_set_passives = dict(local_char.weapon_set_passives)
        synced.quest_stats = list(local_char.quest_stats)
        synced.anoint_notable_id = local_char.anoint_notable_id
        synced.anoint_notable_name = local_char.anoint_notable_name

        if local_char.skills:
            merged_skills: list[SyncedSkillGroup] = []
            seen_sk_low: set[str] = set()
            for lsk in local_char.skills:
                icon = lsk.icon_url or ninja_icon_by_low.get(lsk.name.lower(), "")
                merged_skills.append(
                    SyncedSkillGroup(
                        name=lsk.name,
                        level=lsk.level,
                        quality=lsk.quality,
                        spirit_reservation=lsk.spirit_reservation,
                        supports=list(lsk.supports),
                        icon_url=icon,
                    )
                )
                seen_sk_low.add(lsk.name.lower())
            for nsk in ninja_skills:
                if nsk.name.lower() not in seen_sk_low:
                    merged_skills.append(nsk)
                    seen_sk_low.add(nsk.name.lower())
            synced.skills = merged_skills

        if local_prof is not None:
            local_prof.name = (
                f"{synced.name} ({synced.char_class})" if synced.char_class else synced.name
            )
            local_prof.level = synced.level
            local_prof.char_class = synced.char_class or local_prof.char_class
            _pk, extra_dmg, extra_tags, extra_defs = _infer_dna_from_class_and_skills(
                synced.char_class,
                synced.base_class,
                synced.skills,
            )
            local_prof.damage_types = [
                k for k in DAMAGE_TYPE_KEYS if k in set(local_prof.damage_types) | set(extra_dmg)
            ]
            local_prof.playstyle_tags = [
                k for k in PLAYSTYLE_TAG_KEYS if k in set(local_prof.playstyle_tags) | set(extra_tags)
            ]
            local_prof.defence_layers = [
                k for k in DEFENCE_LAYER_KEYS if k in set(local_prof.defence_layers) | set(extra_defs)
            ]
            return synced, local_prof

        if synced.equipped_by_slot:
            return synced, synced.to_build_profile()

    return synced, _build_profile_for_metadata_only(synced, source="oauth")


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
        self.pob_chars_path = root / "pob_characters.json"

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

    def clear_synced_character(self) -> None:
        try:
            if self.char_cache_path.exists():
                self.char_cache_path.unlink()
        except OSError:
            pass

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

    @staticmethod
    def _strip_pob_prefix(name_or_id: str) -> str:
        raw = (name_or_id or "").strip()
        if raw.lower().startswith("pob:"):
            return raw[4:].strip()
        return raw

    def load_pob_characters(self) -> list[tuple[SyncedCharacter, BuildProfile | None]]:
        """Load all persisted per-character PoB2 snapshots ordered newest-first."""
        try:
            if not self.pob_chars_path.exists():
                return []
            raw = json.loads(self.pob_chars_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not isinstance(raw.get("characters"), list):
                return []
            out: list[tuple[SyncedCharacter, BuildProfile | None]] = []
            seen_keys: set[str] = set()
            for entry in raw["characters"]:
                if not isinstance(entry, dict):
                    continue
                ch_raw = entry.get("character")
                if not isinstance(ch_raw, dict):
                    continue
                ch = SyncedCharacter.from_cache_dict(ch_raw)
                if not ch.name.strip():
                    continue
                key = _norm_char_key(ch.name)
                if not key or key in seen_keys:
                    continue
                seen_keys.add(key)
                prof_raw = entry.get("profile")
                prof = BuildProfile.from_dict(prof_raw) if isinstance(prof_raw, dict) else None
                out.append((ch, prof))
            return out
        except Exception:
            return []

    def get_pob_character(self, name_or_id: str) -> tuple[SyncedCharacter, BuildProfile | None] | None:
        key = _norm_char_key(self._strip_pob_prefix(name_or_id))
        if not key:
            return None
        for ch, prof in self.load_pob_characters():
            if _norm_char_key(ch.name) == key:
                return ch, prof
        return None

    def save_pob_character(
        self,
        char: SyncedCharacter,
        profile: BuildProfile | None = None,
    ) -> None:
        """Upsert a PoB2 character snapshot by normalized character name (newest first)."""
        clean_name = (char.name or "").strip()
        if not clean_name:
            return
        key = _norm_char_key(clean_name)
        existing = self.load_pob_characters()
        updated: list[tuple[SyncedCharacter, BuildProfile | None]] = [(char, profile)]
        for old_ch, old_prof in existing:
            if _norm_char_key(old_ch.name) != key:
                updated.append((old_ch, old_prof))
        payload = {
            "version": 1,
            "characters": [
                {
                    "character": c.to_cache_dict(),
                    "profile": p.to_dict() if p is not None else None,
                }
                for c, p in updated
            ],
        }
        _atomic_write_json(self.pob_chars_path, payload, private=False)

    def delete_pob_character(self, name_or_id: str) -> bool:
        """Remove a saved PoB2 character snapshot by name or `pob:<Name>` id."""
        key = _norm_char_key(self._strip_pob_prefix(name_or_id))
        if not key:
            return False
        existing = self.load_pob_characters()
        kept = [(c, p) for c, p in existing if _norm_char_key(c.name) != key]
        if len(kept) == len(existing):
            return False
        payload = {
            "version": 1,
            "characters": [
                {
                    "character": c.to_cache_dict(),
                    "profile": p.to_dict() if p is not None else None,
                }
                for c, p in kept
            ],
        }
        _atomic_write_json(self.pob_chars_path, payload, private=False)
        cached = self.load_synced_character()
        if cached is not None and _norm_char_key(cached.name) == key:
            if kept:
                self.save_synced_character(kept[0][0])
            else:
                self.clear_synced_character()
        return True


class PoEOAuthClient:
    """Official GGG OAuth 2.1 PKCE & PoE 2 Character API client."""

    def __init__(
        self,
        *,
        client_id: str = DEFAULT_OAUTH_CLIENT_ID,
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
        self._last_ninja_entries: list[dict[str, Any]] = []
        self._last_local_map: dict[str, Path] = {}
        self._last_client_char: Any | None = None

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

                try:
                    from .i18n import get_language
                    cur_lang = (get_language() or "en").lower()
                except Exception:
                    cur_lang = "en"
                if cur_lang.startswith("tr"):
                    title = "PoE2 Exalt Overlay — Bağlandı" if ok_html else "PoE2 Exalt Overlay — Yetkilendirme Hatası"
                    heading = "✓ Path of Exile 2 Hesabı Bağlandı" if ok_html else "✕ Yetkilendirme Tamamlanamadı"
                    ok_detail = "Bu tarayıcı sekmesini kapatıp PoE2 Exalt Overlay'e dönebilirsiniz."
                    err_fallback = "Bilinmeyen hata"
                    html_lang = "tr"
                elif cur_lang.startswith("zh"):
                    title = "PoE2 Exalt Overlay — 已连接" if ok_html else "PoE2 Exalt Overlay — 授权失败"
                    heading = "✓ Path of Exile 2 账号已连接" if ok_html else "✕ 授权未完成"
                    ok_detail = "您可以关闭此浏览器标签页并返回 PoE2 Exalt Overlay。"
                    err_fallback = "未知错误"
                    html_lang = "zh-CN"
                else:
                    title = "PoE2 Exalt Overlay — Connected" if ok_html else "PoE2 Exalt Overlay — Authorization Error"
                    heading = "✓ Path of Exile 2 Account Connected" if ok_html else "✕ Authorization Failed"
                    ok_detail = "You can close this browser tab and return to PoE2 Exalt Overlay."
                    err_fallback = "Unknown error"
                    html_lang = "en"
                detail = ok_detail if ok_html else html.escape(result_box.get("error") or err_fallback)
                accent = "#3DDC84" if ok_html else "#F46060"
                page = (
                    f"<!doctype html><html lang='{html_lang}'><head><meta charset='utf-8'>"
                    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                    "<meta name='color-scheme' content='dark'>"
                    f"<title>{html.escape(title)}</title></head>"
                    "<body style='background:#0C0F16;color:#E7EAF2;font-family:Segoe UI,system-ui,sans-serif;"
                    "display:flex;align-items:center;justify-content:center;min-height:100dvh;margin:0;padding:16px;box-sizing:border-box;'>"
                    f"<main style='background:#141925;border:1.5px solid {accent};border-radius:10px;"
                    "padding:28px 36px;max-width:480px;width:100%;text-align:center;box-shadow:0 12px 32px rgba(0,0,0,0.45);'>"
                    f"<h1 style='color:{accent};font-size:20px;margin:0 0 10px 0;'>{html.escape(heading)}</h1>"
                    f"<p style='color:#B5BED4;font-size:14px;line-height:1.5;margin:0;'>{detail}</p>"
                    "</main></body></html>"
                ).encode("utf-8")
                self.send_response(200 if ok_html else 400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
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

    def parse_pob_import(
        self,
        raw_input: str,
        *,
        fallback_league: str = "",
        fallback_name: str = "",
        account_name: str = "",
    ) -> ParsedPoB2Import:
        """Parse a raw PoB2 code, XML, `.build` JSON, or PoB share link using this client's HTTP transport."""
        return parse_pob2_character_input(
            raw_input,
            http_client=self.http,
            fallback_league=fallback_league,
            fallback_name=fallback_name,
            account_name=account_name,
        )

    def save_imported_pob_character(
        self,
        parsed: ParsedPoB2Import | SyncedCharacter,
        profile: BuildProfile | None = None,
        *,
        character_name: str = "",
        fallback_league: str = "",
        account_name: str = "",
    ) -> tuple[SyncedCharacter, BuildProfile]:
        """Persist a parsed PoB2 character under *character_name* (or its parsed name) and return `(SyncedCharacter, BuildProfile)`."""
        if isinstance(parsed, ParsedPoB2Import):
            synced = parsed.character
            prof = profile if profile is not None else parsed.profile
        else:
            synced = parsed
            prof = profile if profile is not None else synced.to_build_profile()
        chosen_name = (character_name or synced.name or "").strip() or "PoB2 Build"
        synced.name = chosen_name
        if prof is not None:
            prof.name = f"{synced.name} ({synced.char_class})" if synced.char_class else synced.name
            prof.level = synced.level
            if synced.char_class:
                prof.char_class = synced.char_class
        fb_lg = (fallback_league or "").strip()
        if fb_lg and (not synced.league or synced.league == LOCAL_BUILD_LEAGUE_LABEL):
            synced.league = fb_lg
        if not synced.account_name and (account_name or "").strip():
            acct_norm = _try_normalize_poe_ninja_account_key(account_name)
            synced.account_name = acct_norm[0] if acct_norm is not None else account_name.strip()

        c_name, c_class, c_level, _c_lg = _extract_client_char_info(self._last_client_char)
        if c_name and c_level > synced.level and _norm_char_key(c_name) == _norm_char_key(synced.name):
            synced.level = max(synced.level, c_level)
            if prof is not None:
                prof.level = synced.level
            if not synced.char_class and c_class:
                rc, rb, ra = _resolve_poe2_class_names("", c_class, allow_slug=True)
                synced.char_class = rc or c_class
                if not synced.base_class:
                    synced.base_class = rb
                if not synced.ascendancy_class:
                    synced.ascendancy_class = ra

        synced.synced_at = _utc_now_iso()
        self.store.save_pob_character(synced, prof)
        self.store.save_synced_character(synced)
        return synced, prof

    def delete_pob_character(self, name_or_id: str) -> bool:
        """Delete a saved PoB2 character snapshot and update the cached character list."""
        removed = self.store.delete_pob_character(name_or_id)
        if removed and not self.is_authenticated:
            remaining = self._build_pob_character_summaries()
            self.store.save_character_list(remaining)
        return removed

    def _build_pob_character_summaries(
        self,
        *,
        client_log_char: Any | None = None,
        fallback_league: str = "",
    ) -> list[PoECharacterSummary]:
        pob_entries = self.store.load_pob_characters()
        if not pob_entries:
            return []
        active_client = client_log_char if client_log_char is not None else self._last_client_char
        c_name, c_class, c_level, _c_lg = _extract_client_char_info(active_client)
        c_key = _norm_char_key(c_name) if (c_name and c_level > 0) else ""

        summaries: list[PoECharacterSummary] = []
        matched_current = False
        fb_lg = (fallback_league or "").strip() or "Standard"
        for ch, _prof in pob_entries:
            lvl = max(1, min(100, int(ch.level or 1)))
            disp_cls = ch.char_class
            is_cur = False
            if c_key and _norm_char_key(ch.name) == c_key:
                lvl = max(lvl, c_level)
                if not disp_cls and c_class:
                    rc, _rb, _ra = _resolve_poe2_class_names("", c_class, allow_slug=True)
                    disp_cls = rc or c_class
                is_cur = True
                matched_current = True
            lg = ch.league.strip() if (ch.league and ch.league != LOCAL_BUILD_LEAGUE_LABEL) else fb_lg
            summaries.append(
                PoECharacterSummary(
                    id=f"pob:{ch.name}",
                    name=ch.name,
                    char_class=disp_cls,
                    league=lg,
                    level=lvl,
                    current=is_cur,
                )
            )
        if summaries and not matched_current:
            summaries[0].current = True
        summaries.sort(key=lambda c: (not c.current, -c.level, c.name.lower()))
        return summaries

    def list_characters_auto(
        self,
        *,
        account_name: str = "",
        local_builds_dir: str = "",
        background: bool = False,
        force_refresh: bool = False,
        client_log_char: Any | None = None,
        fallback_league: str = "",
    ) -> list[PoECharacterSummary]:
        """List characters via GGG OAuth 2.1 when authenticated, else saved PoB2 character snapshots only."""
        _ = (account_name, local_builds_dir, force_refresh)
        if client_log_char is not None:
            self._last_client_char = client_log_char

        pob_summaries = self._build_pob_character_summaries(
            client_log_char=client_log_char,
            fallback_league=fallback_league,
        )
        if self.is_authenticated:
            oauth_chars = self.list_poe2_characters(background=background)
            oauth_keys = {_norm_char_key(c.name) for c in oauth_chars}
            extra_pob = [p for p in pob_summaries if _norm_char_key(p.name) not in oauth_keys]
            for p in extra_pob:
                p.current = False
            combined = oauth_chars + extra_pob
            self.store.save_character_list(combined)
            return combined

        self.store.save_character_list(pob_summaries)
        return pob_summaries

    def sync_character_auto(
        self,
        identifier: str,
        *,
        account_name: str = "",
        local_builds_dir: str = "",
        cached_ninja_entries: list[dict[str, Any]] | None = None,
        background: bool = False,
        force_refresh: bool = False,
        client_log_char: Any | None = None,
        fallback_league: str = "",
    ) -> tuple[SyncedCharacter, BuildProfile | None]:
        """Sync character via GGG OAuth 2.1 when authenticated, else from saved PoB2 character snapshots."""
        _ = (account_name, local_builds_dir, cached_ninja_entries, force_refresh)
        if client_log_char is not None:
            self._last_client_char = client_log_char

        ident = (identifier or "").strip()
        if not ident:
            raise PoEOAuthError("Senkronize edilecek karakter seçilmedi.")

        active_client = client_log_char if client_log_char is not None else self._last_client_char
        c_name, c_class, c_level, _c_league = _extract_client_char_info(active_client)
        c_key = _norm_char_key(c_name) if (c_name and c_level > 0) else ""

        def _apply_client_upgrade(
            snap: SyncedCharacter,
            prof: BuildProfile | None,
        ) -> tuple[SyncedCharacter, BuildProfile | None]:
            if c_key and _norm_char_key(snap.name) == c_key:
                if c_level > snap.level:
                    snap.level = max(snap.level, c_level)
                    if prof is not None:
                        prof.level = snap.level
                if not snap.char_class and c_class:
                    rc, rb, ra = _resolve_poe2_class_names("", c_class, allow_slug=True)
                    snap.char_class = rc or c_class
                    if not snap.base_class:
                        snap.base_class = rb
                    if not snap.ascendancy_class:
                        snap.ascendancy_class = ra
                    if prof is not None and not prof.char_class:
                        prof.char_class = snap.char_class
            fb_lg = (fallback_league or "").strip()
            if fb_lg and (not snap.league or snap.league == LOCAL_BUILD_LEAGUE_LABEL):
                snap.league = fb_lg
            return snap, prof

        if ident.lower().startswith("pob:"):
            found = self.store.get_pob_character(ident)
            if found is None:
                raw_name = PoEOAuthStore._strip_pob_prefix(ident)
                raise PoEOAuthError(f"Kayıtlı PoB karakteri bulunamadı: '{raw_name}'.")
            snap, prof = _apply_client_upgrade(found[0], found[1])
            self.store.save_synced_character(snap)
            return snap, prof

        if self.is_authenticated:
            snap = self.fetch_poe2_character(ident, background=background)
            return snap, None

        found_by_name = self.store.get_pob_character(ident)
        if found_by_name is not None:
            snap, prof = _apply_client_upgrade(found_by_name[0], found_by_name[1])
            self.store.save_synced_character(snap)
            return snap, prof

        raise PoEOAuthError(
            f"'{ident}' karakteri bulunamadı — lütfen 📋 PoB butonuyla PoB kodunu yapıştırın veya GGG OAuth ile bağlanın."
        )



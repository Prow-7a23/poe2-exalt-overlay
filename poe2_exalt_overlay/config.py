"""Uygulama yapılandırması ve yerel önbellek yolları."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def get_config_dir() -> Path:
    """Platforma göre ayar dizinini döndürür."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return base / "PoE2ExaltOverlay"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "poe2-exalt-overlay"


def get_cache_dir() -> Path:
    """Platforma göre önbellek dizinini döndürür."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "PoE2ExaltOverlay" / "cache"
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".cache")
    return base / "poe2-exalt-overlay"


@dataclass
class AppConfig:
    league: str = "auto"
    language: str = "tr"
    hotkey_price_check: str = "Ctrl+D"
    hotkey_open_trade: str = "Ctrl+Alt+D"
    hotkey_quick_search: str = "Ctrl+Shift+D"
    hotkey_toggle_dashboard: str = "F9"
    hotkey_hideout: str = "F5"
    hideout_f5_open_world_map: bool = True
    overlay_opacity: float = 0.94
    dashboard_overlay_mode: bool = True
    dashboard_opacity: float = 0.95
    show_ingame_dock: bool = True
    instant_buyout_only: bool = True
    min_roll_ratio: float = 0.85
    poesessid: str = ""
    account_name: str = ""
    character_level: int = 0
    upgrade_budget: float = 20.0
    upgrade_budget_currency: str = "exalted_eq"
    show_dashboard_on_start: bool = True
    auto_check_updates: bool = True
    show_whats_new: bool = True
    last_seen_version: str = ""
    skipped_version: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)
    ui_layout: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def config_path(cls) -> Path:
        return get_config_dir() / "config.json"

    @classmethod
    def load(cls, path: Path | None = None) -> AppConfig:
        target = path or cls.config_path()
        if not target.exists():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        if not isinstance(raw, dict):
            return cls()
        defaults = asdict(cls())
        merged: dict[str, Any] = {}
        for k, default_val in defaults.items():
            val = raw.get(k, default_val)
            if k == "language":
                raw_lang = str(val or "tr").strip().lower()
                if raw_lang in ("zh-cn", "zh_cn", "zh-hans", "zh"):
                    val = "zh"
                elif raw_lang in ("tr", "en"):
                    val = raw_lang
                else:
                    val = "tr"
            elif k == "overlay_opacity":
                try:
                    val = max(0.45, min(1.0, float(val)))
                except (TypeError, ValueError):
                    val = default_val
            elif k == "dashboard_opacity":
                try:
                    val = max(0.55, min(1.0, float(val)))
                except (TypeError, ValueError):
                    val = default_val
            elif k in ("dashboard_overlay_mode", "show_ingame_dock", "auto_check_updates", "show_whats_new"):
                val = bool(val)
            elif k in ("last_seen_version", "skipped_version"):
                val = str(val or "").strip()
            elif k == "min_roll_ratio":
                try:
                    val = max(0.5, min(1.0, float(val)))
                except (TypeError, ValueError):
                    val = default_val
            elif k == "character_level":
                try:
                    val = max(0, min(100, int(val)))
                except (TypeError, ValueError):
                    val = default_val
            elif k == "upgrade_budget":
                try:
                    val = max(0.0, float(val))
                except (TypeError, ValueError):
                    val = default_val
            elif k == "history" and not isinstance(val, list):
                val = []
            elif k == "ui_layout" and not isinstance(val, dict):
                val = {}
            merged[k] = val
        return cls(**merged)

    def save(self, path: Path | None = None) -> Path:
        target = path or self.config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = asdict(self)
        payload["history"] = payload["history"][:50]
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return target

    def add_history(self, entry: dict[str, Any], max_items: int = 40) -> None:
        self.history.insert(0, entry)
        self.history = self.history[:max_items]
        self.save()

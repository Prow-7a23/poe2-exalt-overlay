#!/usr/bin/env python3
"""Export v1.47.0 Python locale catalogs and changelog into shared JSON assets for Rust & React."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poe2_exalt_overlay.changelog import CHANGELOG_ENTRIES  # noqa: E402
from poe2_exalt_overlay.locales import LOCALES  # noqa: E402

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::[^}]*)?\}")


def _extract_placeholders(text: str) -> set[str]:
    return set(_PLACEHOLDER_RE.findall(text))


def _unescape_qt_mnemonic(text: str) -> str:
    return text.replace("&&", "&")


def export_locales(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    langs = ("tr", "en", "zh")
    key_sets = {lang: set(LOCALES[lang].keys()) for lang in langs}
    base_keys = key_sets["tr"]

    for lang in langs:
        missing = sorted(base_keys - key_sets[lang])
        extra = sorted(key_sets[lang] - base_keys)
        if missing or extra:
            raise SystemExit(f"Locale parity mismatch for {lang}: missing={missing[:10]}, extra={extra[:10]}")

    mismatches: list[str] = []
    for key in sorted(base_keys):
        base_ph = _extract_placeholders(LOCALES["tr"][key])
        for lang in ("en", "zh"):
            cur_ph = _extract_placeholders(LOCALES[lang][key])
            if cur_ph != base_ph:
                mismatches.append(f"{key}: tr={sorted(base_ph)} vs {lang}={sorted(cur_ph)}")
    if mismatches:
        raise SystemExit("Placeholder mismatch:\n" + "\n".join(mismatches[:20]))

    for lang in langs:
        cleaned = {k: _unescape_qt_mnemonic(v) for k, v in LOCALES[lang].items()}
        dest = out_dir / f"{lang}.json"
        dest.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Exported {dest} ({len(cleaned)} keys)")


def export_changelog(out_file: Path) -> None:
    out_file.parent.mkdir(parents=True, exist_ok=True)
    entries = [asdict(entry) for entry in CHANGELOG_ENTRIES]
    out_file.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {out_file} ({len(entries)} entries)")


def main() -> None:
    export_locales(ROOT / "shared" / "locales")
    export_changelog(ROOT / "shared" / "changelog.json")


if __name__ == "__main__":
    main()

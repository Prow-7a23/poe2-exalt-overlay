"""Export standalone trilingual Markdown release notes from shared/changelog.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG_PATH = ROOT / "shared" / "changelog.json"


def _normalize_version(raw: str) -> str:
    return raw.strip().lstrip("vV")


def _render_section(heading: str, items: list[str]) -> list[str]:
    if not items:
        return []
    lines = [f"**{heading}**"]
    for item in items:
        lines.append(f"- {item}")
    lines.append("")
    return lines


def _render_lang_block(entry: dict[str, Any], lang: str, labels: tuple[str, str, str, str]) -> list[str]:
    lang_heading, feat_lbl, fix_lbl, sec_lbl = labels
    title = (entry.get("title") or {}).get(lang) or ""
    lines = [f"## {lang_heading}"]
    if title:
        lines.append(f"### {title}")
    lines.append("")
    lines.extend(_render_section(feat_lbl, list((entry.get("features") or {}).get(lang) or [])))
    lines.extend(_render_section(fix_lbl, list((entry.get("fixes") or {}).get(lang) or [])))
    lines.extend(_render_section(sec_lbl, list((entry.get("security") or {}).get(lang) or [])))
    return lines


def render_markdown_release_notes(version: str) -> str:
    target = _normalize_version(version)
    entries: list[dict[str, Any]] = json.loads(CHANGELOG_PATH.read_text(encoding="utf-8"))
    entry = next((e for e in entries if _normalize_version(str(e.get("version", ""))) == target), None)
    if entry is None:
        raise SystemExit(f"Version {target!r} not found in {CHANGELOG_PATH}")

    date = entry.get("date", "")
    lines: list[str] = [
        f"# PoE2 Exalt Overlay v{target}",
        "",
        f"Release date: **{date}**" if date else "",
        "",
        "### Downloads",
        "- **Windows Installer (NSIS):** `PoE2-Exalt-Overlay-Setup.exe` *(per-user, upgrades v1.x automatically preserving `%APPDATA%\\PoE2ExaltOverlay\\`)*",
        "- **Windows Portable ZIP:** `PoE2-Exalt-Overlay-Portable-Windows.zip`",
        "- **Integrity Checksums:** `SHA256SUMS.txt` · **Hot-Data Bundle:** `poe2-data-bundle.zip` + `data-manifest.json`",
        "- **Verification:** Signed with GitHub SLSA Build Provenance attestations (`gh attestation verify`).",
        "",
        "---",
        "",
    ]
    lines.extend(_render_lang_block(entry, "en", ("English", "Features", "Fixes", "Security & Compatibility")))
    lines.append("---")
    lines.append("")
    lines.extend(_render_lang_block(entry, "tr", ("Türkçe", "Yenilikler", "Düzeltmeler", "Güvenlik ve Uyumluluk")))
    lines.append("---")
    lines.append("")
    lines.extend(_render_lang_block(entry, "zh", ("简体中文", "新功能", "修复", "安全性与兼容性")))
    return "\n".join(line for line in lines if line is not None).strip() + "\n"


def main() -> int:
    ver = sys.argv[1] if len(sys.argv) > 1 else "2.1.0"
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    notes = render_markdown_release_notes(ver)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(notes, encoding="utf-8")
    else:
        print(notes, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

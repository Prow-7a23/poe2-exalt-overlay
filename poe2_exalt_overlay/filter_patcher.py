"""Pure PoE 2 loot filter (.filter) safe patcher.

Inspired by Last Epoch recolor-by-affix rules:
- Never modifies the source `.filter` file in place; always writes a safe copy
  (default `<stem>_PoE2Exalt.filter`) atomically via `os.replace()`.
- Strips any previous `# BEGIN POE2-EXALT-OVERLAY` ... `# END POE2-EXALT-OVERLAY`
  block before prepending the freshly generated block so re-patching is idempotent.
- Emits valid PoE 2 `.filter` syntax with zero Qt imports.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .build_profile import BUILD_PRESETS
from .models import CurrencyRates, EconomyQuote

BEGIN_MARKER = "# BEGIN POE2-EXALT-OVERLAY"
END_MARKER = "# END POE2-EXALT-OVERLAY"
DEFAULT_OUTPUT_SUFFIX = "_PoE2Exalt"

# Safe PoE 2 item classes mapped to each BUILD_PRESETS key.
BUILD_BASE_CLASSES: dict[str, tuple[str, ...]] = {
    "deadeye_lightning": ("Bows", "Quivers"),
    "titan_slam": ("Two Hand Maces", "One Hand Maces", "Body Armours"),
    "witch_minions": ("Sceptres", "Foci"),
    "stormweaver_es": ("Wands", "Foci", "Staves"),
    "invoker_crit": ("Quarterstaves",),
    "custom": (),
}

_CURRENCY_CATEGORIES: frozenset[str] = frozenset({
    "Currency",
    "Stackable Currency",
})
_OMEN_CATEGORIES: frozenset[str] = frozenset({
    "Ritual",
    "Omen",
    "Omens",
})
_SOCKETABLE_CATEGORIES: frozenset[str] = frozenset({
    "Runes",
    "Rune",
    "SoulCores",
    "Soul Cores",
    "SoulCore",
})
_OTHER_EXCHANGE_CATEGORIES: frozenset[str] = frozenset({
    "Essences",
    "Fragments",
    "Breach",
    "Delirium",
    "Abyss",
    "Forgemarks",
})
_ELIGIBLE_CATEGORIES: frozenset[str] = (
    _CURRENCY_CATEGORIES
    | _OMEN_CATEGORIES
    | _SOCKETABLE_CATEGORIES
    | _OTHER_EXCHANGE_CATEGORIES
)

_MAX_BASETYPES_PER_BLOCK = 12

_PATCH_BLOCK_RE = re.compile(
    rf"(?ms)^[ \t]*{re.escape(BEGIN_MARKER)}[^\n]*\n.*?^[ \t]*{re.escape(END_MARKER)}[^\n]*\n?",
)


@dataclass(frozen=True)
class PatchStats:
    """Summary counts for a generated `.filter` patch block."""

    s_tier_count: int = 0
    a_tier_count: int = 0
    build_base_count: int = 0
    preset_key: str = "custom"
    s_threshold_ex: float = 0.0
    a_threshold_ex: float = 0.0


def normalize_preset_key(preset_key: str | None) -> str:
    """Return a known BUILD_PRESETS key, falling back to `'custom'`."""
    key = str(preset_key or "custom").strip().lower()
    if key in BUILD_PRESETS and key in BUILD_BASE_CLASSES:
        return key
    return "custom"


def get_build_base_classes(preset_key: str | None) -> tuple[str, ...]:
    """Return PoE 2 `.filter` `Class ==` names associated with `preset_key`."""
    return BUILD_BASE_CLASSES.get(normalize_preset_key(preset_key), ())


def _sanitize_filter_token(value: str) -> str:
    """Strip quotes, control chars, and comment markers from a quoted filter token."""
    cleaned = str(value or "").replace('"', "").replace("\r", " ").replace("\n", " ")
    cleaned = cleaned.replace("#", "").strip()
    return " ".join(cleaned.split())


def _quote_list(values: Iterable[str]) -> str:
    return " ".join(f'"{_sanitize_filter_token(v)}"' for v in values if _sanitize_filter_token(v))


def _chunked(items: list[str], size: int = _MAX_BASETYPES_PER_BLOCK) -> list[list[str]]:
    if size <= 0:
        return [items] if items else []
    return [items[i : i + size] for i in range(0, len(items), size)]


def _quote_filter_name(quote: EconomyQuote) -> str:
    """Pick the most accurate BaseType name for an economy quote."""
    name = _sanitize_filter_token(quote.name)
    base = _sanitize_filter_token(quote.base_type)
    return base if (base and quote.category.startswith("Unique")) else (name or base)


def _quote_group_key(category: str) -> str:
    if category in _CURRENCY_CATEGORIES:
        return "currency"
    if category in _OMEN_CATEGORIES:
        return "omen"
    if category in _SOCKETABLE_CATEGORIES:
        return "socketable"
    return "other"


def _group_heading_and_class(group_key: str) -> tuple[str, str | None]:
    if group_key == "currency":
        return "Currency", "Stackable Currency"
    if group_key == "omen":
        return "Omens", "Omen"
    if group_key == "socketable":
        # Omit Class filter for Runes/Soul Cores so rules stay valid across
        # PoE 2 Socketable / Augment class naming revisions.
        return "Runes & Soul Cores", None
    return "High-Value Exchange", None


def _is_eligible_quote(quote: EconomyQuote) -> bool:
    if quote.category in _ELIGIBLE_CATEGORIES:
        return True
    name_low = (quote.name or "").lower()
    base_low = (quote.base_type or "").lower()
    return (
        "omen of " in name_low
        or "soul core of " in name_low
        or "soul core of " in base_low
        or " rune" in name_low
        or " rune" in base_low
    )


def _resolve_exalted_value(quote: EconomyQuote, ex_per_div: float) -> float:
    ex_val = float(quote.exalted_value or 0.0)
    if ex_val > 0.0:
        return ex_val
    div_val = float(quote.divine_value or 0.0)
    if div_val > 0.0 and ex_per_div > 0.0:
        return div_val * ex_per_div
    return 0.0


def _classify_quotes(
    quotes: Iterable[EconomyQuote],
    rates: CurrencyRates | None,
    *,
    high_div: float,
    mid_ex: float,
) -> tuple[dict[str, list[str]], dict[str, list[str]], float, float]:
    ex_per_div = float(rates.exalted_per_divine) if (rates and rates.exalted_per_divine) else 0.0
    safe_high_div = max(0.0, float(high_div))
    safe_mid_ex = max(0.0, float(mid_ex))
    s_threshold_ex = safe_high_div * ex_per_div if ex_per_div > 0.0 else 0.0

    # Keep highest seen tier per sanitized item name (S beats A).
    best_by_name: dict[str, tuple[str, str, float]] = {}  # name -> (tier, group_key, ex_val)
    for quote in quotes:
        if not _is_eligible_quote(quote):
            continue
        item_name = _quote_filter_name(quote)
        if not item_name:
            continue

        ex_val = _resolve_exalted_value(quote, ex_per_div)
        div_val = float(quote.divine_value or 0.0)

        is_s_tier = False
        if s_threshold_ex > 0.0:
            is_s_tier = ex_val >= s_threshold_ex
        elif safe_high_div > 0.0 and div_val >= safe_high_div:
            is_s_tier = True

        if is_s_tier:
            tier = "S"
        elif safe_mid_ex > 0.0 and ex_val >= safe_mid_ex:
            tier = "A"
        else:
            continue

        group_key = _quote_group_key(quote.category)
        if group_key == "other":
            low = item_name.lower()
            if "omen of " in low:
                group_key = "omen"
            elif "soul core of " in low or low.endswith(" rune"):
                group_key = "socketable"

        prev = best_by_name.get(item_name)
        if prev is None:
            best_by_name[item_name] = (tier, group_key, ex_val)
        else:
            prev_tier, _prev_grp, prev_ex = prev
            if (tier == "S" and prev_tier != "S") or (tier == prev_tier and ex_val > prev_ex):
                best_by_name[item_name] = (tier, group_key, ex_val)

    s_groups: dict[str, list[str]] = {"currency": [], "omen": [], "socketable": [], "other": []}
    a_groups: dict[str, list[str]] = {"currency": [], "omen": [], "socketable": [], "other": []}

    for item_name, (tier, group_key, _ex_val) in best_by_name.items():
        if tier == "S":
            s_groups[group_key].append(item_name)
        else:
            a_groups[group_key].append(item_name)

    for grp in s_groups.values():
        grp.sort()
    for grp in a_groups.values():
        grp.sort()

    return s_groups, a_groups, s_threshold_ex, safe_mid_ex


def _format_tier_block(
    *,
    tier_label: str,
    group_label: str,
    filter_class: str | None,
    names: list[str],
    styles: list[str],
) -> list[str]:
    lines: list[str] = [f"Show # POE2-EXALT {tier_label} {group_label}"]
    if filter_class:
        lines.append(f'    Class == "{_sanitize_filter_token(filter_class)}"')
    lines.append(f"    BaseType == {_quote_list(names)}")
    for style_line in styles:
        lines.append(f"    {style_line}")
    return lines


def compute_patch_stats(
    quotes: Iterable[EconomyQuote],
    rates: CurrencyRates | None,
    *,
    preset_key: str = "custom",
    high_div: float = 1.0,
    mid_ex: float = 15.0,
    include_build_bases: bool = True,
) -> PatchStats:
    """Compute S-tier, A-tier, and build-base rule counts without formatting."""
    norm_preset = normalize_preset_key(preset_key)
    s_groups, a_groups, s_thr, a_thr = _classify_quotes(
        quotes, rates, high_div=high_div, mid_ex=mid_ex
    )
    bases = get_build_base_classes(norm_preset) if include_build_bases else ()
    return PatchStats(
        s_tier_count=sum(len(v) for v in s_groups.values()),
        a_tier_count=sum(len(v) for v in a_groups.values()),
        build_base_count=len(bases),
        preset_key=norm_preset,
        s_threshold_ex=s_thr,
        a_threshold_ex=a_thr,
    )


def build_filter_patch_block(
    quotes: Iterable[EconomyQuote],
    rates: CurrencyRates | None,
    *,
    preset_key: str = "custom",
    high_div: float = 1.0,
    mid_ex: float = 15.0,
    include_build_bases: bool = True,
) -> str:
    """Build an idempotent, valid PoE 2 `.filter` overlay patch block."""
    norm_preset = normalize_preset_key(preset_key)
    s_groups, a_groups, s_thr, a_thr = _classify_quotes(
        quotes, rates, high_div=high_div, mid_ex=mid_ex
    )

    s_styles = [
        "SetFontSize 45",
        "SetTextColor 255 255 255 255",
        "SetBorderColor 255 224 128 255",
        "SetBackgroundColor 140 24 24 245",
        "PlayAlertSound 6 300",
        "MinimapIcon 0 Red Star",
        "PlayEffect Red",
    ]
    a_styles = [
        "SetFontSize 40",
        "SetTextColor 255 236 168 255",
        "SetBorderColor 243 202 99 255",
        "SetBackgroundColor 42 30 12 240",
        "PlayAlertSound 2 220",
        "MinimapIcon 1 Yellow Circle",
        "PlayEffect Yellow",
    ]

    ex_div_note = f"{s_thr:.0f} Ex" if s_thr > 0.0 else "div-rate N/A"
    lines: list[str] = [
        BEGIN_MARKER,
        (
            f"# Generated by PoE2 Exalt Overlay | Preset: {norm_preset} | "
            f"S >= {max(0.0, float(high_div)):.2f} Div ({ex_div_note}) | A >= {a_thr:.1f} Ex"
        ),
        "",
    ]

    group_order = ("currency", "omen", "socketable", "other")
    has_rules = False

    for group_key in group_order:
        names = s_groups[group_key]
        if not names:
            continue
        group_label, filter_class = _group_heading_and_class(group_key)
        for chunk in _chunked(names):
            lines.extend(
                _format_tier_block(
                    tier_label="S-Tier",
                    group_label=group_label,
                    filter_class=filter_class,
                    names=chunk,
                    styles=s_styles,
                )
            )
            lines.append("")
            has_rules = True

    for group_key in group_order:
        names = a_groups[group_key]
        if not names:
            continue
        group_label, filter_class = _group_heading_and_class(group_key)
        for chunk in _chunked(names):
            lines.extend(
                _format_tier_block(
                    tier_label="A-Tier",
                    group_label=group_label,
                    filter_class=filter_class,
                    names=chunk,
                    styles=a_styles,
                )
            )
            lines.append("")
            has_rules = True

    if include_build_bases:
        base_classes = get_build_base_classes(norm_preset)
        if base_classes:
            lines.append(f"Show # POE2-EXALT Build Base Highlight ({norm_preset})")
            lines.append("    Rarity <= Rare")
            lines.append("    AreaLevel >= 65")
            lines.append(f"    Class == {_quote_list(base_classes)}")
            lines.append("    SetFontSize 36")
            lines.append("    SetTextColor 224 242 254 255")
            lines.append("    SetBorderColor 96 165 250 255")
            lines.append("    SetBackgroundColor 18 32 48 225")
            lines.append("    MinimapIcon 2 Blue Diamond")
            lines.append("")
            has_rules = True

    if not has_rules:
        lines.append("# No items met the configured thresholds (adjust S/A thresholds or preset).")
        lines.append("")

    lines.append(END_MARKER)
    return "\n".join(lines) + "\n"


def strip_patch_block(content: str) -> str:
    """Remove any existing POE2-EXALT-OVERLAY patch blocks from filter text."""
    if not content:
        return ""
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    stripped = _PATCH_BLOCK_RE.sub("", normalized)
    return stripped.lstrip("\n")


def default_output_path(source_path: Path | str) -> Path:
    """Compute a safe non-overwriting output path next to `source_path`."""
    src = Path(source_path)
    stem = src.stem
    suffix = src.suffix or ".filter"
    if stem.endswith(DEFAULT_OUTPUT_SUFFIX):
        new_stem = f"{stem}_Safe"
    else:
        new_stem = f"{stem}{DEFAULT_OUTPUT_SUFFIX}"
    return src.with_name(f"{new_stem}{suffix}")


def _paths_refer_to_same_file(source: Path, output: Path) -> bool:
    src_res = source.expanduser().resolve(strict=False)
    out_res = output.expanduser().resolve(strict=False)
    if os.path.normcase(str(src_res)) == os.path.normcase(str(out_res)):
        return True
    try:
        if source.exists() and output.exists() and os.path.samefile(source, output):
            return True
    except OSError:
        pass
    return False


def patch_filter_file(
    source_path: Path | str,
    output_path: Path | str,
    patch_block: str,
) -> Path:
    """Read `source_path`, replace any prior overlay block, and write `output_path` atomically.

    Raises:
        FileNotFoundError: If `source_path` does not exist.
        ValueError: If `output_path` resolves to `source_path` or is a directory.
    """
    src = Path(source_path)
    out = Path(output_path)

    if not src.exists():
        raise FileNotFoundError(f"Source filter file not found: {src}")
    if src.is_dir():
        raise ValueError(f"Source path is a directory, not a .filter file: {src}")
    if out.exists() and out.is_dir():
        raise ValueError(f"Output path is a directory, not a .filter file: {out}")
    if _paths_refer_to_same_file(src, out):
        raise ValueError("Output path cannot be the same as the source .filter file.")

    raw_source = src.read_text(encoding="utf-8-sig")
    body = strip_patch_block(raw_source)

    block_clean = str(patch_block or "").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if block_clean:
        if BEGIN_MARKER not in block_clean:
            block_clean = f"{BEGIN_MARKER}\n{block_clean}\n{END_MARKER}"
        merged = f"{block_clean}\n\n{body}" if body else f"{block_clean}\n"
    else:
        merged = body

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=out.parent,
            prefix=f".{out.stem}_",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(merged)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, out)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    return out

"""GitHub Release için changelog.py içeriğini Markdown olarak dışa aktarır."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from poe2_exalt_overlay import __version__  # noqa: E402
from poe2_exalt_overlay.changelog import render_markdown_release_notes  # noqa: E402


def main() -> int:
    ver = sys.argv[1] if len(sys.argv) > 1 else __version__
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

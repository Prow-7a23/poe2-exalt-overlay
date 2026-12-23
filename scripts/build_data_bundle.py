"""Build deterministic hot-data bundle and SHA-256 manifest from shared/data JSON files.

Outputs:
- ``dist/poe2-data-bundle.zip`` (``data/...`` relative entries, deterministic ZIP metadata)
- ``dist/data-manifest.json`` (version, ``min_app_version``, size, bundle & per-file SHA-256 digests)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ROOT / "shared" / "data"
DEFAULT_OUTPUT_DIR = ROOT / "dist"
DEFAULT_APP_VERSION = "2.0.0"
DATA_BUNDLE_ASSET = "poe2-data-bundle.zip"
DATA_MANIFEST_ASSET = "data-manifest.json"
MAX_BUNDLE_SIZE_BYTES = 50 * 1024 * 1024
_DETERMINISTIC_ZIP_DT = (2026, 1, 1, 0, 0, 0)


def _default_data_version() -> str:
    return datetime.now(timezone.utc).strftime("%Y.%m.%d")


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def collect_data_json_files(data_dir: Path) -> list[tuple[str, Path]]:
    """Collect all valid JSON files under ``data_dir`` in deterministic sorted order."""
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Data directory not found: {data_dir}")

    entries: list[tuple[str, Path]] = []
    for path in sorted(data_dir.rglob("*.json"), key=lambda p: p.relative_to(data_dir).as_posix()):
        if path.is_symlink():
            raise ValueError(f"Symlink not allowed in data directory: {path}")
        if not path.is_file():
            continue
        rel = path.relative_to(data_dir).as_posix()
        arcname = f"data/{rel}"
        entries.append((arcname, path))

    if not entries:
        raise ValueError(f"No JSON data files found under: {data_dir}")
    return entries


def build_data_bundle(
    data_dir: Path = DEFAULT_DATA_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    version: str | None = None,
    min_app_version: str = DEFAULT_APP_VERSION,
    bundle_name: str = DATA_BUNDLE_ASSET,
    manifest_name: str = DATA_MANIFEST_ASSET,
) -> tuple[Path, Path, dict[str, Any]]:
    """Create the deterministic hot-data ZIP bundle and manifest JSON."""
    data_version = (version or _default_data_version()).strip()
    if not data_version:
        raise ValueError("data_version must not be empty.")
    if not min_app_version or not min_app_version.strip():
        raise ValueError("min_app_version must not be empty.")

    entries = collect_data_json_files(data_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = output_dir / bundle_name
    manifest_path = output_dir / manifest_name

    files_meta: dict[str, dict[str, Any]] = {}
    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, file_path in entries:
            raw = file_path.read_bytes()
            try:
                json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError(f"Invalid JSON in {file_path}: {exc}") from exc

            digest = hashlib.sha256(raw).hexdigest().lower()
            files_meta[arcname] = {"sha256": digest, "size": len(raw)}

            zinfo = zipfile.ZipInfo(filename=arcname, date_time=_DETERMINISTIC_ZIP_DT)
            zinfo.compress_type = zipfile.ZIP_DEFLATED
            zinfo.external_attr = 0o100644 << 16
            zf.writestr(zinfo, raw)

    bundle_size = bundle_path.stat().st_size
    if bundle_size > MAX_BUNDLE_SIZE_BYTES:
        bundle_path.unlink(missing_ok=True)
        raise ValueError(
            f"Built bundle size ({bundle_size} bytes) exceeds limit ({MAX_BUNDLE_SIZE_BYTES} bytes)."
        )

    bundle_sha256 = compute_file_sha256(bundle_path)
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "data_version": data_version,
        "min_app_version": min_app_version.strip(),
        "bundle_name": bundle_name,
        "bundle_size": bundle_size,
        "bundle_sha256": bundle_sha256,
        "file_count": len(files_meta),
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": files_meta,
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return bundle_path, manifest_path, manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build PoE2 hot-data bundle and manifest.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Source data directory containing JSON files (default: shared/data).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output directory for zip bundle and manifest.",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="Data version string (e.g. 2.0.0 or 2026.12.23). Defaults to UTC YYYY.MM.DD.",
    )
    parser.add_argument(
        "--min-app-version",
        default=DEFAULT_APP_VERSION,
        help=f"Minimum compatible app version (default: {DEFAULT_APP_VERSION}).",
    )
    parser.add_argument(
        "--bundle-name",
        default=DATA_BUNDLE_ASSET,
        help=f"Output zip filename (default: {DATA_BUNDLE_ASSET}).",
    )
    parser.add_argument(
        "--manifest-name",
        default=DATA_MANIFEST_ASSET,
        help=f"Output manifest filename (default: {DATA_MANIFEST_ASSET}).",
    )
    args = parser.parse_args(argv)

    bundle_path, manifest_path, manifest = build_data_bundle(
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        version=args.version,
        min_app_version=args.min_app_version,
        bundle_name=args.bundle_name,
        manifest_name=args.manifest_name,
    )
    print(
        f"Built {bundle_path} ({manifest['bundle_size']} bytes, {manifest['file_count']} files, "
        f"sha256={manifest['bundle_sha256'][:12]}...)"
    )
    print(f"Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""GitHub Releases tabanlı otomatik güncelleme kontrolü, SHA-256 doğrulama ve kurulum yöneticisi."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

import httpx

from . import __version__
from .config import get_cache_dir

GITHUB_REPO = "akinba/poe2-exalt-overlay"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases"

FORK_GITHUB_REPO = "Prow-7a23/poe2-exalt-overlay"
FORK_LATEST_RELEASE_API = f"https://api.github.com/repos/{FORK_GITHUB_REPO}/releases/latest"
FORK_RELEASES_PAGE_URL = f"https://github.com/{FORK_GITHUB_REPO}/releases"

AssetKind = Literal["setup", "portable_zip", "legacy_exe", "none"]
CheckStatus = Literal["up_to_date", "update_available", "skipped", "error"]


@dataclass(frozen=True)
class UpdateInfo:
    current_version: str
    latest_version: str
    tag_name: str
    title: str
    notes_markdown: str
    published_at: str
    release_url: str
    asset_name: str
    asset_url: str
    asset_size: int
    asset_kind: AssetKind
    expected_sha256: str = ""
    is_update_available: bool = False


@dataclass(frozen=True)
class UpdateCheckResult:
    info: UpdateInfo | None
    status: CheckStatus
    error: str = ""


def _parse_version_key(
    version_str: str,
) -> tuple[tuple[int, ...], int, tuple[tuple[int, int | str], ...]]:
    clean = (version_str or "").strip().lstrip("vV")
    clean = clean.split("+", 1)[0]
    if "-" in clean:
        base_part, pre_part = clean.split("-", 1)
    else:
        base_part, pre_part = clean, ""
    nums = [int(x) for x in re.findall(r"\d+", base_part)]
    while len(nums) < 3:
        nums.append(0)
    base = tuple(nums[:4])
    if not pre_part:
        return base, 1, ()
    pre_tokens: list[tuple[int, int | str]] = []
    for tok in pre_part.split("."):
        tok = tok.strip()
        if not tok:
            continue
        if tok.isdigit():
            pre_tokens.append((0, int(tok)))
        else:
            pre_tokens.append((1, tok.lower()))
    return base, 0, tuple(pre_tokens)


def parse_version(version_str: str) -> tuple[int, ...]:
    base, _is_final, _pre = _parse_version_key(version_str)
    return base


def is_newer_version(latest: str, current: str) -> bool:
    l_base, l_final, l_pre = _parse_version_key(latest)
    c_base, c_final, c_pre = _parse_version_key(current)
    max_len = max(len(l_base), len(c_base))
    l_pad = l_base + (0,) * (max_len - len(l_base))
    c_pad = c_base + (0,) * (max_len - len(c_base))
    if l_pad != c_pad:
        return l_pad > c_pad
    if l_final != c_final:
        return l_final > c_final
    if l_pre == c_pre:
        return False
    for lp, cp in zip(l_pre, c_pre):
        if lp == cp:
            continue
        if lp[0] != cp[0]:
            return lp[0] > cp[0]
        return lp[1] > cp[1]  # type: ignore[operator]
    return len(l_pre) > len(c_pre)


def parse_sha256sums(text: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^([a-fA-F0-9]{64})\s+\*?(.+)$", s)
        if m:
            digest = m.group(1).lower()
            filename = Path(m.group(2).strip()).name
            mapping[filename] = digest
            mapping[filename.lower()] = digest
    return mapping


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def select_best_asset(assets: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, AssetKind]:
    """İndirme için en uygun Windows paketini seçer (Setup > Portable ZIP > Legacy EXE)."""
    if not assets:
        return None, "none"

    def _name(a: dict[str, Any]) -> str:
        return str(a.get("name") or "").strip()

    # 1. Inno Setup kurulum exe
    for a in assets:
        nl = _name(a).lower()
        if nl == "poe2-exalt-overlay-setup.exe":
            return a, "setup"
    for a in assets:
        nl = _name(a).lower()
        if nl.endswith("-setup.exe") or nl.endswith("setup.exe"):
            return a, "setup"

    # 2. Portable ZIP (--onedir)
    for a in assets:
        nl = _name(a).lower()
        if nl.endswith(".zip") and "portable" in nl:
            return a, "portable_zip"

    # 3. Eski tek dosya exe
    for a in assets:
        nl = _name(a).lower()
        if nl.endswith(".exe"):
            return a, "legacy_exe"

    return None, "none"


def get_updates_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "PoE2ExaltOverlay" / "updates"
    return get_cache_dir() / "updates"


def is_frozen_windows() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def is_installed_via_setup() -> bool:
    if not is_frozen_windows():
        return False
    exe_dir = Path(sys.executable).resolve().parent
    return (exe_dir / "unins000.exe").exists()


def build_installer_command(installer_path: Path, current_version: str) -> list[str]:
    """Inno Setup kurulumunu sessiz, güvenli ve bitince yeniden başlatacak şekilde çağırır."""
    return [
        str(installer_path),
        "/SILENT",
        "/CLOSEAPPLICATIONS",
        "/NORESTART",
        "/SP-",
        "/RELAUNCH=1",
        f"/PREVVER={current_version}",
    ]


class AppUpdater:
    """GitHub Releases üzerinden sürüm kontrolü, indirme ve doğrulama yapan istemci."""

    def __init__(
        self,
        http_client: httpx.Client | None = None,
        updates_dir: Path | None = None,
        api_url: str = LATEST_RELEASE_API,
        releases_page_url: str = RELEASES_PAGE_URL,
    ) -> None:
        self._owns_client = http_client is None
        self.api_url = api_url
        self.releases_page_url = releases_page_url
        self.updates_dir = updates_dir or get_updates_dir()
        self.http = http_client or httpx.Client(
            timeout=httpx.Timeout(connect=8.0, read=60.0, write=15.0, pool=8.0),
            follow_redirects=True,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"PoE2-Exalt-Overlay/{__version__}",
            },
        )

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def _fetch_sha256_map(self, assets: list[dict[str, Any]]) -> dict[str, str]:
        sums_asset = next(
            (a for a in assets if str(a.get("name") or "").lower() == "sha256sums.txt"),
            None,
        )
        if not sums_asset:
            return {}
        url = str(sums_asset.get("browser_download_url") or "")
        if not url:
            return {}
        try:
            resp = self.http.get(url, timeout=8.0)
            if resp.status_code == 200:
                return parse_sha256sums(resp.text)
        except Exception:
            return {}
        return {}

    def check_for_updates(
        self,
        current_version: str = __version__,
        ignore_skipped: bool = False,
        skipped_version: str = "",
    ) -> UpdateCheckResult:
        try:
            resp = self.http.get(self.api_url, timeout=10.0)
        except Exception as exc:
            return UpdateCheckResult(info=None, status="error", error=str(exc))

        if resp.status_code != 200:
            return UpdateCheckResult(
                info=None,
                status="error",
                error=f"HTTP {resp.status_code}",
            )

        try:
            data = resp.json()
        except Exception as exc:
            return UpdateCheckResult(info=None, status="error", error=str(exc))

        if not isinstance(data, dict):
            return UpdateCheckResult(info=None, status="error", error="Invalid release payload")

        tag = str(data.get("tag_name") or "").strip()
        latest_ver = tag.lstrip("vV") or str(data.get("name") or "").strip()
        if not latest_ver:
            return UpdateCheckResult(info=None, status="error", error="Empty release tag")

        raw_assets = data.get("assets")
        assets = [a for a in raw_assets if isinstance(a, dict)] if isinstance(raw_assets, list) else []
        best_asset, asset_kind = select_best_asset(assets)
        asset_name = str(best_asset.get("name") or "") if best_asset else ""
        asset_url = str(best_asset.get("browser_download_url") or "") if best_asset else ""
        raw_size = best_asset.get("size") if best_asset else 0
        try:
            asset_size = max(0, int(raw_size or 0)) if not isinstance(raw_size, bool) else 0
        except (TypeError, ValueError):
            asset_size = 0

        newer = is_newer_version(latest_ver, current_version)
        expected_sha = ""
        if newer and best_asset:
            raw_digest = str(best_asset.get("digest") or "")
            if raw_digest.lower().startswith("sha256:"):
                expected_sha = raw_digest.split(":", 1)[1].strip().lower()
            if not expected_sha:
                sums = self._fetch_sha256_map(assets)
                expected_sha = sums.get(asset_name) or sums.get(asset_name.lower()) or ""

        info = UpdateInfo(
            current_version=current_version,
            latest_version=latest_ver,
            tag_name=tag or f"v{latest_ver}",
            title=str(data.get("name") or f"PoE2 Exalt Overlay v{latest_ver}"),
            notes_markdown=str(data.get("body") or ""),
            published_at=str(data.get("published_at") or "")[:10],
            release_url=str(data.get("html_url") or self.releases_page_url),
            asset_name=asset_name,
            asset_url=asset_url,
            asset_size=asset_size,
            asset_kind=asset_kind,
            expected_sha256=expected_sha,
            is_update_available=newer,
        )

        if not newer:
            return UpdateCheckResult(info=info, status="up_to_date")
        if (
            not ignore_skipped
            and skipped_version
            and _parse_version_key(skipped_version) == _parse_version_key(latest_ver)
        ):
            return UpdateCheckResult(info=info, status="skipped")
        return UpdateCheckResult(info=info, status="update_available")

    def download_update(
        self,
        info: UpdateInfo,
        progress_cb: Callable[[int, int], None] | None = None,
        cancel_event: threading.Event | None = None,
        require_sha256: bool = True,
    ) -> Path:
        if not info.asset_url or not info.asset_name:
            raise ValueError("No downloadable asset URL available.")

        expected_sha = (info.expected_sha256 or "").strip().lower()
        if require_sha256 and not expected_sha:
            raise ValueError("Missing expected SHA-256 checksum for update asset.")
        if expected_sha and not re.fullmatch(r"[a-f0-9]{64}", expected_sha):
            raise ValueError("Invalid expected SHA-256 checksum format.")

        self.updates_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(info.asset_name).name
        target_path = self.updates_dir / safe_name
        part_path = self.updates_dir / f"{safe_name}.part"

        if part_path.exists():
            part_path.unlink(missing_ok=True)

        total = int(info.asset_size or 0)
        downloaded = 0
        try:
            with self.http.stream("GET", info.asset_url, timeout=120.0) as resp:
                resp.raise_for_status()
                cl = resp.headers.get("content-length")
                if cl and cl.isdigit():
                    total = int(cl)
                with part_path.open("wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                        if cancel_event is not None and cancel_event.is_set():
                            raise InterruptedError("Download cancelled")
                        if not chunk:
                            continue
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb is not None:
                            progress_cb(downloaded, total)
        except Exception:
            part_path.unlink(missing_ok=True)
            raise

        if expected_sha:
            actual = compute_file_sha256(part_path)
            if actual != expected_sha:
                part_path.unlink(missing_ok=True)
                raise ValueError(
                    f"SHA-256 mismatch: expected {expected_sha[:12]}..., got {actual[:12]}..."
                )

        if target_path.exists():
            target_path.unlink(missing_ok=True)
        part_path.replace(target_path)
        return target_path

    def cleanup_old_downloads(self, keep_filename: str = "") -> None:
        if not self.updates_dir.exists():
            return
        for p in self.updates_dir.iterdir():
            if not p.is_file():
                continue
            if keep_filename and p.name == keep_filename:
                continue
            if p.suffix.lower() in (".exe", ".zip", ".part", ".ps1", ".cmd"):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass

    def launch_update_and_prepare_exit(
        self,
        downloaded_path: Path,
        info: UpdateInfo,
        current_version: str = __version__,
    ) -> tuple[bool, str]:
        """İndirilen güncellemeyi başlatır; True dönerse uygulama hemen kapatılmalıdır."""
        if not downloaded_path.exists():
            return False, "Downloaded file not found."

        if sys.platform != "win32":
            return False, "Auto-install is Windows only."

        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )

        if info.asset_kind == "setup" or downloaded_path.suffix.lower() == ".exe":
            if info.asset_kind == "setup":
                cmd = build_installer_command(downloaded_path, current_version)
                subprocess.Popen(cmd, close_fds=True, creationflags=flags)
                return True, ""

            if not is_frozen_windows():
                return False, "Running from source."

            # Legacy onefile replacement helper
            target_exe = Path(sys.executable).resolve()
            pid = os.getpid()
            script = self.updates_dir / "apply_exe_update.cmd"
            script.write_text(
                "\n".join([
                    "@echo off",
                    f"set PID={pid}",
                    ":waitloop",
                    'tasklist /FI "PID eq %PID%" 2>NUL | find "%PID%" >NUL',
                    "if %errorlevel%==0 (",
                    "  timeout /t 1 /nobreak >NUL",
                    "  goto waitloop",
                    ")",
                    f'move /Y "{downloaded_path}" "{target_exe}" >NUL',
                    f'start "" "{target_exe}" --updated-from={current_version}',
                    'del "%~f0"',
                ]),
                encoding="utf-8",
            )
            subprocess.Popen(["cmd.exe", "/c", str(script)], close_fds=True, creationflags=flags)
            return True, ""

        if info.asset_kind == "portable_zip":
            if not is_frozen_windows():
                return False, "Running from source."
            target_dir = Path(sys.executable).resolve().parent
            target_exe = Path(sys.executable).resolve()
            pid = os.getpid()
            ps_script = self.updates_dir / "apply_zip_update.ps1"
            log_path = self.updates_dir / "apply_zip_update.log"
            esc_zip = str(downloaded_path).replace("'", "''")
            esc_dest = str(target_dir).replace("'", "''")
            esc_exe = str(target_exe).replace("'", "''")
            esc_log = str(log_path).replace("'", "''")
            esc_ver = str(current_version).replace("'", "''")
            ps_script.write_text(
                "\n".join([
                    "$ProgressPreference = 'SilentlyContinue'",
                    "$ErrorActionPreference = 'Stop'",
                    f"$log = '{esc_log}'",
                    "function Log-Msg([string]$msg) {",
                    "  try { Add-Content -Path $log -Value ('[' + (Get-Date -Format 'o') + '] ' + $msg) -Encoding UTF8 } catch {}",
                    "}",
                    "try {",
                    f"  $pidToWait = {pid}",
                    "  Log-Msg \"Waiting for PID $pidToWait to exit\"",
                    "  while (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 300 }",
                    "  Start-Sleep -Milliseconds 800",
                    f"  $zip = '{esc_zip}'",
                    f"  $dest = '{esc_dest}'",
                    f"  $exe = '{esc_exe}'",
                    "  $stage = Join-Path $env:TEMP 'poe2_exalt_overlay_update_stage'",
                    "  if (Test-Path $stage) { Remove-Item -Path $stage -Recurse -Force }",
                    "  New-Item -ItemType Directory -Path $stage -Force | Out-Null",
                    "  Log-Msg \"Extracting $zip to $stage\"",
                    "  Add-Type -AssemblyName System.IO.Compression.FileSystem",
                    "  [System.IO.Compression.ZipFile]::ExtractToDirectory($zip, $stage)",
                    "  $src = Get-ChildItem -Path $stage -Directory | Select-Object -First 1",
                    "  $copySrc = if ($src) { Join-Path $src.FullName '*' } else { Join-Path $stage '*' }",
                    "  $copied = $false",
                    "  for ($i = 1; $i -le 5; $i++) {",
                    "    try {",
                    "      Copy-Item -Path $copySrc -Destination $dest -Recurse -Force",
                    "      $copied = $true",
                    "      break",
                    "    } catch {",
                    "      Log-Msg \"Copy attempt $i failed: $($_.Exception.Message)\"",
                    "      if ($i -eq 5) { throw }",
                    "      Start-Sleep -Milliseconds 700",
                    "    }",
                    "  }",
                    "  Log-Msg \"Copied update to $dest (ok=$copied)\"",
                    "  Remove-Item -Path $stage -Recurse -Force -ErrorAction SilentlyContinue",
                    f"  Start-Process -FilePath $exe -WorkingDirectory $dest -ArgumentList '--updated-from={esc_ver}'",
                    "  Log-Msg \"Relaunched $exe\"",
                    "} catch {",
                    "  Log-Msg \"ERROR: $($_.Exception.Message)\"",
                    "  exit 1",
                    "}",
                ]),
                encoding="utf-8-sig",
            )
            no_win_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            subprocess.Popen(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-WindowStyle",
                    "Hidden",
                    "-File",
                    str(ps_script),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=no_win_flags,
            )
            return True, ""

        return False, "Unsupported asset type."

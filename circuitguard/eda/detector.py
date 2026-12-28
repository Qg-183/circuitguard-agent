"""Auto-detect local JLCEDA Pro / EasyEDA Pro CLI executable."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional


@dataclass
class EdaInstallation:
    executable: Path
    version: str
    edition: str  # "mainland" (lceda-pro) or "overseas" (easyeda-pro)
    source: str


def _probe_help(exe: Path, timeout: float = 10.0) -> Optional[tuple[str, str]]:
    """Run `<exe> --help` and extract version string and edition."""
    if not exe.exists():
        return None
    try:
        proc = subprocess.run(
            [str(exe), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    m = re.search(r"(JLCEDA Pro|EasyEDA Pro)\s+([0-9]+\.[0-9]+\.[0-9]+[^\s]*)", output)
    if not m:
        return None
    product, ver = m.group(1), m.group(2)
    edition = "mainland" if "JLCEDA" in product else "overseas"
    return ver, edition


def _version_tuple(ver: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", ver.split(".")[0:3] and ver)
    return tuple(int(x) for x in nums[:4]) if nums else (0,)


def _registry_candidates() -> list[tuple[Path, str]]:
    """Scan Windows Uninstall registry keys for JLCEDA Pro / EasyEDA Pro."""
    if os.name != "nt":
        return []
    import winreg

    candidates: list[tuple[Path, str]] = []
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in roots:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    try:
                        name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, name) as item:
                            display_name = ""
                            install_loc = ""
                            try:
                                display_name = str(winreg.QueryValueEx(item, "DisplayName")[0])
                            except OSError:
                                pass
                            try:
                                install_loc = str(winreg.QueryValueEx(item, "InstallLocation")[0])
                            except OSError:
                                pass
                            low = display_name.lower()
                            if any(k in low for k in ("lceda", "easyeda", "嘉立创eda")) and install_loc:
                                base = Path(install_loc)
                                for bin_name in ("lceda-pro.exe", "easyeda-pro.exe"):
                                    p = base / bin_name
                                    if p.exists():
                                        candidates.append((p, "registry"))
                    except OSError:
                        continue
        except OSError:
            continue
    return candidates


@lru_cache(maxsize=4)
def detect_eda_cli(explicit_path: Optional[str] = None) -> Optional[EdaInstallation]:
    """Detect the highest-version installed JLCEDA Pro / EasyEDA Pro CLI."""
    raw_candidates: list[tuple[Path, str]] = []

    env_path = explicit_path or os.environ.get("LCEDA_PRO_PATH", "").strip()
    if env_path:
        raw_candidates.append((Path(env_path), "env"))

    for cmd in ("lceda-pro", "easyeda-pro"):
        found = shutil.which(cmd)
        if found:
            raw_candidates.append((Path(found), "PATH"))

    raw_candidates.extend(_registry_candidates())

    # Common fallback paths (prefer E:\比赛\嘉立创 workspace installation first)
    if os.name == "nt":
        for drive_path in (
            Path(r"E:\比赛\嘉立创\lceda-pro\lceda-pro.exe"),
            Path(r"E:\比赛\嘉立创\lceda-pro.exe"),
            Path(r"C:\Program Files\lceda-pro\lceda-pro.exe"),
            Path(r"C:\Program Files\easyeda-pro\easyeda-pro.exe"),
        ):
            if drive_path.exists():
                raw_candidates.append((drive_path, "common"))
    else:
        for p in (
            Path("/Applications/JLCEDA Pro.app/Contents/MacOS/lceda-pro"),
            Path("/Applications/EasyEDA Pro.app/Contents/MacOS/easyeda-pro"),
            Path("/opt/lceda-pro/lceda-pro"),
        ):
            if p.exists():
                raw_candidates.append((p, "common"))

    seen: set[str] = set()
    probed: list[EdaInstallation] = []
    for path, src in raw_candidates:
        norm = str(path.resolve()).lower()
        if norm in seen:
            continue
        seen.add(norm)
        res = _probe_help(path)
        if res:
            ver, edition = res
            probed.append(
                EdaInstallation(
                    executable=path.resolve(),
                    version=ver,
                    edition=edition,
                    source=src,
                )
            )

    if not probed:
        return None
    # Prefer env override if valid; otherwise pick highest version
    for inst in probed:
        if inst.source == "env":
            return inst
    probed.sort(key=lambda x: _version_tuple(x.version), reverse=True)
    return probed[0]

"""Build the JLCEDA Pro native extension package (.eext) for CircuitGuard."""

from __future__ import annotations

import shutil
import struct
import zipfile
import zlib
from pathlib import Path


def _write_logo_png(path: Path, size: int = 128) -> None:
    """Generate a clean 128x128 ENIG-emerald/cyan gradient PNG icon without external dependencies."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw_rows = bytearray()
    for y in range(size):
        raw_rows.append(0)  # filter type 0
        for x in range(size):
            # Rounded-corner mask
            r_corner = 24
            dx = max(r_corner - x, 0, x - (size - 1 - r_corner))
            dy = max(r_corner - y, 0, y - (size - 1 - r_corner))
            inside = (dx * dx + dy * dy) <= (r_corner * r_corner)
            if not inside:
                raw_rows.extend((0, 0, 0, 0))
                continue

            # Diagonal gradient: emerald (#10b981) -> cyan (#06b6d4) -> indigo (#4f46e5)
            t = (x + y) / (2.0 * (size - 1))
            if t < 0.5:
                k = t * 2.0
                red = int(16 + (6 - 16) * k)
                grn = int(185 + (182 - 185) * k)
                blu = int(129 + (212 - 129) * k)
            else:
                k = (t - 0.5) * 2.0
                red = int(6 + (79 - 6) * k)
                grn = int(182 + (70 - 182) * k)
                blu = int(212 + (229 - 212) * k)

            # Simple geometric shield outline in white
            nx = (x - size / 2.0) / (size * 0.34)
            ny = (y - size / 2.0) / (size * 0.36)
            in_shield = abs(nx) <= (1.0 - max(0.0, ny) * 0.55) and -0.95 <= ny <= 1.0
            in_inner = abs(nx) <= (0.76 - max(0.0, ny) * 0.45) and -0.72 <= ny <= 0.72
            if in_shield and not in_inner:
                raw_rows.extend((255, 255, 255, 255))
            else:
                raw_rows.extend((red, grn, blu, 255))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(raw_rows), 9))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def build_eext() -> Path:
    root = Path(__file__).resolve().parent
    src_dir = root / "circuitguard-panel"
    logo_path = src_dir / "images" / "logo.png"
    if not logo_path.exists():
        _write_logo_png(logo_path)

    out_eext = root / "circuitguard-panel.eext"
    files = [
        "extension.json",
        "dist/index.js",
        "iframe/index.html",
        "images/logo.png",
    ]
    with zipfile.ZipFile(out_eext, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in files:
            fp = src_dir / rel
            if not fp.exists():
                raise FileNotFoundError(f"Missing extension file: {fp}")
            zf.write(fp, arcname=rel)

    submission_dir = root.parent.parent / "submission"
    if submission_dir.exists():
        shutil.copy2(out_eext, submission_dir / out_eext.name)

    print(f"Built {out_eext} ({out_eext.stat().st_size} bytes)")
    return out_eext


if __name__ == "__main__":
    build_eext()

"""Build a clean, lightweight source zip package for Nexus Mods release."""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_ROOT = "ac6-build-optimizer"

RUNTIME_BACKEND_FILES: tuple[str, ...] = (
    "__init__.py",
    "arena.py",
    "core_api.py",
    "main.py",
    "missions.py",
    "optimizer.py",
    "save_parser.py",
    "scoring.py",
    "stats.py",
    "upgrades.py",
)

RUNTIME_DATA_FILES: tuple[str, ...] = (
    "arena.json",
    "id_map.json",
    "missions.json",
    "parts_data.json",
)

RUNTIME_STATIC_FILES: tuple[str, ...] = (
    "app.js",
    "index.html",
    "style.css",
)

RUNTIME_ROOT_FILES: tuple[str, ...] = (
    "LICENSE",
    "README.md",
    "requirements.txt",
    "start.bat",
)


def build_nexus_package(version: str = "1.0.0", out_dir: Path | None = None) -> Path:
    dest_dir = Path(out_dir) if out_dir is not None else ROOT / "release"
    zip_path = dest_dir / f"ac6-build-optimizer-v{version}.zip"

    entries: list[tuple[Path, str]] = []
    for name in RUNTIME_BACKEND_FILES:
        entries.append((ROOT / "backend" / name, f"{ARCHIVE_ROOT}/backend/{name}"))
    for name in RUNTIME_DATA_FILES:
        entries.append((ROOT / "data" / name, f"{ARCHIVE_ROOT}/data/{name}"))
    for name in RUNTIME_STATIC_FILES:
        entries.append((ROOT / "static" / name, f"{ARCHIVE_ROOT}/static/{name}"))
    for name in RUNTIME_ROOT_FILES:
        entries.append((ROOT / name, f"{ARCHIVE_ROOT}/{name}"))

    missing = [src for src, _ in entries if not src.is_file()]
    if missing:
        raise FileNotFoundError(f"Required release file missing: {missing[0]}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arcname in entries:
            zf.write(src, arcname=arcname)

    return zip_path


if __name__ == "__main__":
    ver = sys.argv[1] if len(sys.argv) > 1 else "1.0.0"
    out = build_nexus_package(version=ver)
    size_kb = out.stat().st_size / 1024
    print(f"Built Nexus Mods release package: {out} ({size_kb:.1f} KB)")

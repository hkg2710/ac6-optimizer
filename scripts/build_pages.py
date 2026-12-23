"""Build the static GitHub Pages bundle (dist/) using Pyodide."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RUNTIME_BACKEND_FILES: tuple[str, ...] = (
    "__init__.py",
    "arena.py",
    "core_api.py",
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


def build_pages(out_dir: Path | None = None) -> Path:
    dist = Path(out_dir) if out_dir is not None else ROOT / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir(parents=True, exist_ok=True)

    # Static frontend assets
    for name in ("style.css", "app.js"):
        shutil.copy2(ROOT / "static" / name, dist / name)

    # Rewrite /static/ -> ./ and inject pyodide-bridge.js before app.js
    index_html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    if "/static/" not in index_html:
        raise RuntimeError("Expected /static/ asset references in static/index.html")
    rewritten = index_html.replace("/static/", "./")
    marker = '<script src="./app.js'
    if marker not in rewritten:
        raise RuntimeError("Expected ./app.js script tag in rewritten index.html")
    rewritten = rewritten.replace(marker, f'<script src="./pyodide-bridge.js"></script>\n  {marker}', 1)
    if "/static/" in rewritten:
        raise RuntimeError("Unexpected leftover /static/ reference in dist/index.html")
    (dist / "index.html").write_text(rewritten, encoding="utf-8")

    # Pages worker & fetch bridge
    for name in ("pyodide-bridge.js", "py-worker.js"):
        shutil.copy2(ROOT / "pages" / name, dist / name)

    # Runtime Python modules (allowlist excludes main.py)
    py_backend = dist / "py" / "backend"
    py_backend.mkdir(parents=True, exist_ok=True)
    for name in RUNTIME_BACKEND_FILES:
        shutil.copy2(ROOT / "backend" / name, py_backend / name)

    # Runtime JSON data files (allowlist excludes regulation.bin)
    py_data = dist / "py" / "data"
    py_data.mkdir(parents=True, exist_ok=True)
    for name in RUNTIME_DATA_FILES:
        shutil.copy2(ROOT / "data" / name, py_data / name)

    (dist / ".nojekyll").write_text("", encoding="utf-8")
    return dist


if __name__ == "__main__":
    out = build_pages()
    print(f"Built static GitHub Pages bundle at {out}")

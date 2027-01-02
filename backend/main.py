"""FastAPI local server for the Armored Core VI Build Optimizer."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .core_api import (
    make_demo_payload,
    make_meta_payload,
    run_optimize_payload,
    run_upgrades_payload,
)
from .save_parser import discover_save_files, parse_save_bytes, parse_save_file
from .stats import DEFAULT_OS_TUNING

APP_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = APP_ROOT / "static"

app = FastAPI(title="AC6 Build Optimizer", version="1.0.0")


@app.middleware("http")
async def _no_cache_static(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


class OptimizeRequest(BaseModel):
    owned: dict[str, list[str]] | None = None
    preset: str = "pve_auto"
    weights: dict[str, float] | None = None
    locked: dict[str, str | None] = Field(default_factory=dict)
    excluded: list[str] = Field(default_factory=list)
    leg_types: list[str] | None = None
    os_tuning: dict[str, Any] = Field(default_factory=lambda: dict(DEFAULT_OS_TUNING))
    current_build: dict[str, str | None] | None = None
    top_k: int = 5
    mission_id: str | None = None
    use_mission_preset: bool = True
    archetype: str | None = None
    arena_id: str | None = None
    swap_style: Literal["no_swap", "casual", "balanced", "pro"] = "balanced"


class UpgradesRequest(BaseModel):
    owned: dict[str, list[str]]
    preset: str = "pve_auto"
    weights: dict[str, float] | None = None
    locked: dict[str, str | None] = Field(default_factory=dict)
    excluded: list[str] = Field(default_factory=list)
    leg_types: list[str] | None = None
    os_tuning: dict[str, Any] = Field(default_factory=lambda: dict(DEFAULT_OS_TUNING))
    mission_id: str | None = None
    use_mission_preset: bool = True
    archetype: str | None = None
    arena_id: str | None = None
    swap_style: Literal["no_swap", "casual", "balanced", "pro"] = "balanced"
    max_chapter: int | None = Field(default=None, ge=1, le=5)
    sort_by: Literal["score", "value"] = "score"
    current_build: dict[str, str | None] | None = None


@app.get("/api/meta")
def get_meta() -> dict[str, Any]:
    return make_meta_payload(has_local_save=bool(discover_save_files()), is_static_pages=False)


def _validate_discovered_save(path: str | None, saves: list[dict[str, Any]] | None = None) -> str:
    saves = discover_save_files() if saves is None else saves
    if not saves:
        raise HTTPException(status_code=404, detail="AC60000.sl2 not found in %APPDATA%\\ArmoredCore6.")
    if not path:
        return saves[0]["path"]
    target = Path(path).resolve()
    allowed = {Path(s["path"]).resolve() for s in saves}
    if target not in allowed:
        raise HTTPException(status_code=403, detail="Only save files inside the default AC6 Steam directory are allowed.")
    return str(target)


@app.get("/api/saves/load")
def api_load_save(path: str | None = None) -> dict[str, Any]:
    target = _validate_discovered_save(path)
    try:
        return parse_save_file(target)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Cannot read AC60000.sl2 right now (the game may be writing to it). Please try again.") from exc


@app.get("/api/saves/check")
def api_check_save(path: str) -> dict[str, Any]:
    if not path or not path.strip():
        raise HTTPException(status_code=400, detail="Save path is required.")
    saves = discover_save_files()
    if not saves:
        return {"exists": False, "mtime": None, "size": None}
    target = Path(_validate_discovered_save(path, saves=saves))
    try:
        if not target.is_file():
            return {"exists": False, "mtime": None, "size": None}
        st = target.stat()
        return {"exists": True, "mtime": st.st_mtime, "size": st.st_size}
    except OSError:
        return {"exists": False, "mtime": None, "size": None}


@app.post("/api/saves/upload")
async def api_upload_save(file: UploadFile = File(...)) -> dict[str, Any]:
    max_bytes = 100 * 1024 * 1024
    buf = await file.read(max_bytes + 1)
    if len(buf) > max_bytes:
        raise HTTPException(status_code=400, detail="File too large (> 100 MB).")
    try:
        return await run_in_threadpool(parse_save_bytes, buf, source_label=file.filename or "uploaded.sl2")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/demo/{demo_id}")
def api_get_demo(demo_id: str) -> dict[str, Any]:
    try:
        return make_demo_payload(demo_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc


@app.post("/api/optimize")
def api_optimize(req: OptimizeRequest) -> dict[str, Any]:
    try:
        return run_optimize_payload(req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/upgrades")
def api_upgrades(req: UpgradesRequest) -> dict[str, Any]:
    try:
        return run_upgrades_payload(req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")

"""FastAPI local server for the Armored Core VI Build Optimizer."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .arena import ARENA_LIST, summarize_arena
from .missions import MISSIONS_LIST, summarize_mission
from .optimizer import ARCHETYPES, PRESETS, optimize_builds
from .upgrades import compute_shop_upgrades
from .save_parser import discover_save_files, infer_arena_progress, infer_mission_progress, parse_save_bytes, parse_save_file
from .stats import CATALOG, DEFAULT_OS_TUNING, SWAP_PROFILES

APP_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = APP_ROOT / "static"

app = FastAPI(title="AC6 Build Optimizer", version="1.0.0")


@app.middleware("http")
async def _no_cache_static(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def _make_demo_inventories() -> dict[str, dict[str, Any]]:
    """Built-in Sandbox inventories so the app works even without a save file."""
    full_owned = CATALOG.all_part_names_by_slot(weapon_bay=False)
    starter_owned = {
        "rightArm": ["RF-024 TURNER", "MG-014 LUDLOW", "DF-BA-06 XUAN-GE", "MA-J-200 RANSETSU-RF", "LR-036 CURTIS", "HG-003 COQUILLETT"],
        "leftArm": ["HI-32: BU-TT/A", "RF-024 TURNER", "MG-014 LUDLOW", "DF-BA-06 XUAN-GE", "MA-J-200 RANSETSU-RF", "LR-036 CURTIS", "HG-003 COQUILLETT"],
        "rightBack": ["BML-G1/P20MLT-04", "BML-G1/P31DUO-02"],
        "leftBack": ["SI-24: SU-Q5", "BML-G1/P20MLT-04", "BML-G1/P31DUO-02"],
        "head": ["HC-2000 FINDER EYE", "HD-011 MELANDER", "HD-012 MELANDER C3", "DF-HD-08 TIAN-QIANG", "VP-44S", "NACHTREIHER/44E"],
        "core": ["CC-2000 ORBITER", "BD-011 MELANDER", "BD-012 MELANDER C3", "DF-BD-08 TIAN-QIANG", "VP-40S", "NACHTREIHER/40E"],
        "arms": ["AC-2000 TOOL ARM", "AR-011 MELANDER", "AR-012 MELANDER C3", "DF-AR-08 TIAN-QIANG", "VP-46S", "NACHTREIHER/46E"],
        "legs": ["2C-2000 CRAWLER", "LG-011 MELANDER", "LG-012 MELANDER C3", "DF-LG-08 TIAN-QIANG", "VP-422", "NACHTREIHER/42E"],
        "booster": ["BST-G1/P10", "BST-G2/P04"],
        "fcs": ["FCS-G1/P01", "FCS-G2/P10SLT"],
        "generator": ["AG-J-098 JOSO", "DF-GN-02 LING-TAI"],
        "expansion": ["PULSE ARMOR", "ASSAULT ARMOR"],
    }
    midgame_owned = {
        "rightArm": [
            "SG-027 ZIMMERMAN", "MA-J-200 RANSETSU-RF", "LR-037 HARRIS", "DF-GA-08 HU-BEN",
            "VP-66LR", "MA-E-210 ETSUJIN", "MAJESTIC", "RF-025 SCUDDER", "Vvc-760PR",
        ],
        "leftArm": [
            "SG-027 ZIMMERMAN", "HI-32: BU-TT/A", "PB-033M ASHMEAD", "Vvc-770LB",
            "MA-J-200 RANSETSU-RF", "MA-E-210 ETSUJIN", "DF-GA-08 HU-BEN", "MAJESTIC",
        ],
        "rightBack": [
            "BML-G1/P20MLT-04", "BML-G2/P03MLT-06", "SONGBIRDS", "VP-60LCS",
            "VE-60SNA", "BML-G1/P07VTC-12", "BML-G2/P08DUO-03",
        ],
        "leftBack": [
            "BML-G1/P20MLT-04", "BML-G2/P03MLT-06", "SONGBIRDS", "VP-60LCS",
            "VE-60SNA", "SI-24: SU-Q5", "SI-27: SU-R8",
        ],
        "head": ["HD-011 MELANDER", "HD-012 MELANDER C3", "VP-44D", "KASUAR/44Z", "HD-033M VERRILL", "EL-TH-10 FIRMEZA", "AH-J-124 BASHO"],
        "core": ["BD-011 MELANDER", "VP-40S", "NACHTREIHER/40E", "DF-BD-08 TIAN-QIANG", "EL-TC-10 FIRMEZA", "AC-J-120 BASHO", "CS-5000 MAIN DISH"],
        "arms": ["AR-011 MELANDER", "VP-46D", "NACHTREIHER/46E", "AA-J-123 BASHO", "EL-TA-10 FIRMEZA", "DF-AR-08 TIAN-QIANG", "04-101 MIND ALPHA"],
        "legs": ["LG-011 MELANDER", "NACHTREIHER/42E", "KASUAR/42Z", "VP-422", "VP-424", "LG-022T BORNEMISSZA", "EL-TL-11 FORTALEZA", "EL-TL-10 FIRMEZA"],
        "booster": ["BST-G1/P10", "BST-G2/P04", "ALULA/21E", "FLUEGEL/21Z", "BUERZEL/21D", "BST-G2/P06SPD"],
        "fcs": ["FCS-G1/P01", "FCS-G2/P05", "FCS-G2/P10SLT", "FC-006 ABBOT", "FC-008 TALBOT", "VE-21A"],
        "generator": ["AG-J-098 JOSO", "DF-GN-02 LING-TAI", "DF-GN-06 MING-TANG", "VP-20C", "VP-20S", "AG-T-005 HOKUSHI", "VE-20A"],
        "expansion": ["ASSAULT ARMOR", "PULSE ARMOR", "PULSE PROTECTION", "TERMINAL ARMOR"],
    }
    return {
        "chapter1": {
            "id": "chapter1",
            "label": "Demo: Early Game (Chapter 1)",
            "owned": starter_owned,
            "equipped": {
                "rightArm": "RF-024 TURNER",
                "leftArm": "HI-32: BU-TT/A",
                "rightBack": "BML-G1/P20MLT-04",
                "leftBack": "SI-24: SU-Q5",
                "head": "HD-012 MELANDER C3",
                "core": "BD-012 MELANDER C3",
                "arms": "AR-012 MELANDER C3",
                "legs": "LG-012 MELANDER C3",
                "booster": "BST-G2/P04",
                "fcs": "FCS-G2/P10SLT",
                "generator": "DF-GN-02 LING-TAI",
                "expansion": "PULSE ARMOR",
            },
        },
        "midgame": {
            "id": "midgame",
            "label": "Demo: Mid Game (Chapter 3-4)",
            "owned": midgame_owned,
            "equipped": {
                "rightArm": "SG-027 ZIMMERMAN",
                "leftArm": "HI-32: BU-TT/A",
                "rightBack": "SONGBIRDS",
                "leftBack": "BML-G2/P03MLT-06",
                "head": "VP-44D",
                "core": "VP-40S",
                "arms": "VP-46D",
                "legs": "VP-422",
                "booster": "ALULA/21E",
                "fcs": "FC-006 ABBOT",
                "generator": "VP-20C",
                "expansion": "ASSAULT ARMOR",
            },
        },
        "full": {
            "id": "full",
            "label": "Sandbox: Full 231 parts",
            "owned": full_owned,
            "equipped": {
                "rightArm": "SG-027 ZIMMERMAN",
                "leftArm": "PB-033M ASHMEAD",
                "rightBack": "SONGBIRDS",
                "leftBack": "VE-60SNA",
                "head": "VP-44D",
                "core": "IB-C03C: HAL 826",
                "arms": "AA-J-123 BASHO",
                "legs": "DF-LG-08 TIAN-QIANG",
                "booster": "ALULA/21E",
                "fcs": "IA-C01F: OCELLUS",
                "generator": "DF-GN-08 SAN-TAI",
                "expansion": "ASSAULT ARMOR",
            },
        },
    }


DEMO_PRESETS = _make_demo_inventories()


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
    return {
        "presets": list(PRESETS.values()),
        "archetypes": [{"id": k, "label": v["label"]} for k, v in ARCHETYPES.items()],
        "swap_styles": [{"id": k, "label": v["label"]} for k, v in SWAP_PROFILES.items()],
        "leg_types": CATALOG.leg_types,
        "default_os_tuning": DEFAULT_OS_TUNING,
        "catalog": CATALOG.serialize_catalog(),
        "chapters": [1, 2, 3, 4, 5],
        "missions": [summarize_mission(m) for m in MISSIONS_LIST],
        "arena": [summarize_arena(a) for a in ARENA_LIST],
        "demo_presets": [
            {"id": d["id"], "label": d["label"]} for d in DEMO_PRESETS.values()
        ],
        "has_local_save": bool(discover_save_files()),
    }


def _validate_discovered_save(path: str | None) -> str:
    saves = discover_save_files()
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
    if not discover_save_files():
        return {"exists": False, "mtime": None, "size": None}
    target = Path(_validate_discovered_save(path))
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
    if demo_id not in DEMO_PRESETS:
        raise HTTPException(status_code=404, detail="Demo preset not found.")
    d = DEMO_PRESETS[demo_id]
    unique_count = len({n for vs in d["owned"].values() for n in vs})
    return {
        "source": d["label"],
        "is_demo": True,
        "md5_ok": True,
        "owned": d["owned"],
        "owned_counts": {k: len(v) for k, v in d["owned"].items()},
        "unique_parts_count": unique_count,
        "equipped": d["equipped"],
        "os_status": "demo",
        "os_message": "Demo/Sandbox mode — you can adjust OS Tuning manually below.",
        "mission_progress": infer_mission_progress({}, {}, d["owned"]),
        "arena_progress": infer_arena_progress([], is_demo=True),
        "warnings": [],
    }


@app.post("/api/optimize")
def api_optimize(req: OptimizeRequest) -> dict[str, Any]:
    if req.mission_id and req.arena_id:
        raise HTTPException(status_code=400, detail="Specify either mission_id or arena_id, not both.")
    return optimize_builds(
        owned=req.owned,
        preset_id=req.preset,
        custom_weights=req.weights,
        locked=req.locked,
        excluded=req.excluded,
        leg_types=req.leg_types,
        os_tuning=req.os_tuning,
        current_build=req.current_build,
        top_k=req.top_k,
        mission_id=req.mission_id,
        use_mission_preset=req.use_mission_preset,
        archetype=req.archetype,
        arena_id=req.arena_id,
        swap_style=req.swap_style,
    )


@app.post("/api/upgrades")
def api_upgrades(req: UpgradesRequest) -> dict[str, Any]:
    if req.mission_id and req.arena_id:
        raise HTTPException(status_code=400, detail="Specify either mission_id or arena_id, not both.")
    return compute_shop_upgrades(
        owned=req.owned,
        preset_id=req.preset,
        custom_weights=req.weights,
        locked=req.locked,
        excluded=req.excluded,
        leg_types=req.leg_types,
        os_tuning=req.os_tuning,
        mission_id=req.mission_id,
        use_mission_preset=req.use_mission_preset,
        archetype=req.archetype,
        max_chapter=req.max_chapter,
        sort_by=req.sort_by,
        current_build=req.current_build,
        arena_id=req.arena_id,
        swap_style=req.swap_style,
    )


if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")

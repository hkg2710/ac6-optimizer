"""Stdlib-only API payload layer shared by FastAPI and Pyodide runtimes."""

from __future__ import annotations

from typing import Any

from .arena import ARENA_LIST, summarize_arena
from .missions import MISSIONS_LIST, summarize_mission
from .optimizer import ARCHETYPES, PRESETS, optimize_builds
from .save_parser import infer_arena_progress, infer_mission_progress
from .stats import CATALOG, DEFAULT_OS_TUNING, SWAP_PROFILES
from .upgrades import compute_shop_upgrades

VALID_SWAP_STYLES: frozenset[str] = frozenset({"no_swap", "casual", "balanced", "pro"})
VALID_SORT_BY: frozenset[str] = frozenset({"score", "value"})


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


def make_meta_payload(*, has_local_save: bool, is_static_pages: bool = False) -> dict[str, Any]:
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
        "has_local_save": has_local_save,
        "is_static_pages": is_static_pages,
    }


def make_demo_payload(demo_id: str) -> dict[str, Any]:
    if demo_id not in DEMO_PRESETS:
        raise KeyError("Demo preset not found.")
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


def _validate_common_payload(payload: dict[str, Any], *, require_owned: bool) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Request payload must be a JSON object.")
    if payload.get("mission_id") and payload.get("arena_id"):
        raise ValueError("Specify either mission_id or arena_id, not both.")
    swap_style = payload.get("swap_style", "balanced")
    if not isinstance(swap_style, str) or swap_style not in VALID_SWAP_STYLES:
        raise ValueError(f"Invalid swap_style: {swap_style!r}.")
    owned = payload.get("owned")
    if require_owned and owned is None:
        raise ValueError("owned must be an object mapping slots to part name lists.")
    if owned is not None:
        if (
            not isinstance(owned, dict)
            or not all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in owned.values())
        ):
            raise ValueError("owned must be an object mapping slots to part name lists.")
    preset = payload.get("preset", "pve_auto")
    if preset is not None and not isinstance(preset, str):
        raise ValueError("preset must be a string.")
    locked = payload.get("locked")
    if locked is not None and (
        not isinstance(locked, dict) or not all(v is None or isinstance(v, str) for v in locked.values())
    ):
        raise ValueError("locked must be an object mapping slots to part names or null.")
    for key in ("current_build", "weights", "os_tuning"):
        val = payload.get(key)
        if val is not None and not isinstance(val, dict):
            raise ValueError(f"{key} must be an object.")
    for key in ("excluded", "leg_types"):
        val = payload.get(key)
        if val is not None and (not isinstance(val, list) or not all(isinstance(x, str) for x in val)):
            raise ValueError(f"{key} must be a list of strings.")
    for key in ("mission_id", "arena_id", "archetype"):
        val = payload.get(key)
        if val is not None and not isinstance(val, str):
            raise ValueError(f"{key} must be a string.")
    return {
        "owned": owned,
        "preset_id": preset if preset is not None else "pve_auto",
        "custom_weights": payload.get("weights"),
        "locked": payload.get("locked") if payload.get("locked") is not None else {},
        "excluded": payload.get("excluded") if payload.get("excluded") is not None else [],
        "leg_types": payload.get("leg_types"),
        "os_tuning": payload.get("os_tuning") if payload.get("os_tuning") is not None else dict(DEFAULT_OS_TUNING),
        "current_build": payload.get("current_build"),
        "mission_id": payload.get("mission_id"),
        "use_mission_preset": bool(payload.get("use_mission_preset", True)),
        "archetype": payload.get("archetype"),
        "arena_id": payload.get("arena_id"),
        "swap_style": swap_style,
    }


def run_optimize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    common = _validate_common_payload(payload, require_owned=False)
    top_k = payload.get("top_k", 5)
    if not isinstance(top_k, int) or isinstance(top_k, bool):
        raise ValueError("top_k must be an integer.")
    return optimize_builds(**common, top_k=top_k)


def run_upgrades_payload(payload: dict[str, Any]) -> dict[str, Any]:
    common = _validate_common_payload(payload, require_owned=True)
    max_chapter = payload.get("max_chapter")
    if max_chapter is not None:
        if not isinstance(max_chapter, int) or isinstance(max_chapter, bool) or not (1 <= max_chapter <= 5):
            raise ValueError("max_chapter must be an integer between 1 and 5.")
    sort_by = payload.get("sort_by", "score")
    if not isinstance(sort_by, str) or sort_by not in VALID_SORT_BY:
        raise ValueError(f"Invalid sort_by: {sort_by!r}.")
    return compute_shop_upgrades(**common, max_chapter=max_chapter, sort_by=sort_by)

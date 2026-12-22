"""Mission tactical catalog loader and validation helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .stats import CATALOG

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MISSIONS_PATH = DATA_DIR / "missions.json"

with MISSIONS_PATH.open(encoding="utf-8") as _f:
    MISSIONS_LIST: list[dict[str, Any]] = json.load(_f)

MISSION_CATALOG: dict[str, dict[str, Any]] = {m["id"]: m for m in MISSIONS_LIST}


def get_mission(mission_id: str | None) -> dict[str, Any] | None:
    """Return mission tactical profile by id, or None if unset/unknown."""
    if not mission_id:
        return None
    return MISSION_CATALOG.get(mission_id)


def summarize_mission(mission: dict[str, Any]) -> dict[str, Any]:
    """Return serialized mission metadata for API responses and UI."""
    sp = mission.get("score_profile") or {}
    return {
        "id": mission["id"],
        "order": mission["order"],
        "chapter": mission["chapter"],
        "code": mission["code"],
        "name": mission["name"],
        "ng_cycle": mission["ng_cycle"],
        "branch_group": mission.get("branch_group"),
        "length": mission["length"],
        "terrain": mission["terrain"],
        "enemies": mission["enemies"],
        "boss": mission.get("boss"),
        "required_weapons": list(mission.get("required_weapons", [])),
        "recommended_traits": list(mission.get("recommended_traits", [])),
        "preset_base": mission["preset_base"],
        "weights": dict(mission["weights"]),
        "preferred_archetypes": list(mission["preferred_archetypes"]),
        "tactical_summary": mission["tactical_summary"],
        "enemy_en_resist": sp.get("enemy_en_resist"),
        "base_reward": mission.get("base_reward"),
        "s_rank_threshold": mission.get("s_rank_threshold"),
        "max_clear_time": mission.get("max_clear_time"),
        "infinite_en": bool(mission.get("infinite_en")),
        "preset_ac": mission.get("preset_ac"),
        "stealth_enemies": bool(mission.get("stealth_enemies")),
    }


def validate_missions_catalog() -> list[str]:
    """Validate missions.json integrity against parts catalog, presets, and archetypes."""
    from .scoring import ARCHETYPES, PRESETS

    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_orders: set[int] = set()
    valid_parts = {p["Name"] for items in CATALOG.by_kind.values() for p in items}

    for m in MISSIONS_LIST:
        mid = m.get("id", "<missing>")
        if mid in seen_ids:
            errors.append(f"Duplicate mission id: {mid}")
        seen_ids.add(mid)

        order = m.get("order")
        if order in seen_orders:
            errors.append(f"Duplicate order {order} on {mid}")
        seen_orders.add(order)

        if m.get("length") not in {"short", "medium", "long"}:
            errors.append(f"Invalid length on {mid}: {m.get('length')}")
        if m.get("preset_base") not in PRESETS:
            errors.append(f"Invalid preset_base on {mid}: {m.get('preset_base')}")
        for aid in m.get("preferred_archetypes", []):
            if aid not in ARCHETYPES:
                errors.append(f"Invalid archetype {aid} on {mid}")
        for pname in m.get("required_weapons", []) + m.get("clue_parts", []):
            if pname not in valid_parts:
                errors.append(f"Unknown part '{pname}' referenced on {mid}")

        sp = m.get("score_profile") or {}
        if "enemy_en_resist" in sp:
            en_res = sp["enemy_en_resist"]
            if not isinstance(en_res, (int, float)) or not (-0.5 <= en_res <= 0.5):
                errors.append(f"Invalid enemy_en_resist on {mid}: {en_res}")
        db = sp.get("defense_bias") or {}
        if set(db.keys()) != {"kinetic", "energy", "explosive"}:
            errors.append(f"Invalid defense_bias keys on {mid}: {list(db.keys())}")
        elif not (0.95 <= sum(db.values()) <= 1.05):
            errors.append(f"defense_bias sum out of range on {mid}: {sum(db.values())}")
    return errors

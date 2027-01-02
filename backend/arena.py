"""Arena 1v1 duel catalog loader and validation helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .stats import ALL_SLOTS, CATALOG, SLOT_TO_KIND

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ARENA_PATH = DATA_DIR / "arena.json"

with ARENA_PATH.open(encoding="utf-8") as _f:
    ARENA_LIST: list[dict[str, Any]] = json.load(_f)

ARENA_CATALOG: dict[str, dict[str, Any]] = {a["id"]: a for a in ARENA_LIST}


def get_arena(arena_id: str | None) -> dict[str, Any] | None:
    """Return Arena tactical profile by id, or None if unset/unknown."""
    if not arena_id:
        return None
    return ARENA_CATALOG.get(arena_id)


def summarize_arena(arena: dict[str, Any]) -> dict[str, Any]:
    """Return serialized Arena metadata for API responses and UI."""
    sp = arena.get("score_profile") or {}
    return {
        "id": arena["id"],
        "arena_id": arena["arena_id"],
        "order": arena["order"],
        "category": arena["category"],
        "rank_number": arena["rank_number"],
        "rank_label": arena["rank_label"],
        "pilot_name": arena["pilot_name"],
        "ac_name": arena["ac_name"],
        "mission_param_id": arena["mission_param_id"],
        "first_reward_cash": arena["first_reward_cash"],
        "rematch_reward_cash": arena["rematch_reward_cash"],
        "first_reward_os_exp": arena["first_reward_os_exp"],
        "rematch_reward_os_exp": arena["rematch_reward_os_exp"],
        "is_arena": True,
        "length": "duel",
        "loadout_source": arena["loadout_source"],
        "enemy_loadout": dict(arena["enemy_loadout"]),
        "enemy_stats": dict(arena["enemy_stats"]),
        "threat_flags": list(arena.get("threat_flags", [])),
        "preset_base": arena["preset_base"],
        "weights": dict(arena["weights"]),
        "preferred_archetypes": list(arena["preferred_archetypes"]),
        "enemy_en_resist": sp.get("enemy_en_resist"),
        "enemy_defense_weakness": dict(sp.get("enemy_defense_weakness") or {}),
        "walkthrough_url": arena.get("walkthrough_url") or "",
        "tactical_summary": arena["tactical_summary"],
    }


def validate_arena_catalog() -> list[str]:
    """Validate arena.json integrity against parts catalog, presets, and archetypes."""
    from .scoring import ARCHETYPES, PRESETS

    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_orders: set[int] = set()
    seen_raw_ids: set[int] = set()

    for a in ARENA_LIST:
        aid = a.get("id", "<missing>")
        if aid in seen_ids:
            errors.append(f"Duplicate arena id: {aid}")
        seen_ids.add(aid)

        order = a.get("order")
        if order in seen_orders:
            errors.append(f"Duplicate order {order} on {aid}")
        seen_orders.add(order)

        raw_id = a.get("arena_id")
        if raw_id in seen_raw_ids:
            errors.append(f"Duplicate arena_id {raw_id} on {aid}")
        seen_raw_ids.add(raw_id)

        if a.get("category") not in {"records", "analysis"}:
            errors.append(f"Invalid category on {aid}: {a.get('category')}")
        if a.get("loadout_source") not in {"param", "curated"}:
            errors.append(f"Invalid loadout_source on {aid}: {a.get('loadout_source')}")
        if a.get("preset_base") not in PRESETS:
            errors.append(f"Invalid preset_base on {aid}: {a.get('preset_base')}")
        for arch in a.get("preferred_archetypes", []):
            if arch not in ARCHETYPES:
                errors.append(f"Invalid archetype {arch} on {aid}")

        loadout = a.get("enemy_loadout") or {}
        if set(loadout.keys()) != set(ALL_SLOTS):
            errors.append(f"Invalid enemy_loadout keys on {aid}")
        for slot, pname in loadout.items():
            if pname and pname != "(NOTHING)":
                kind = SLOT_TO_KIND.get(slot)
                if not kind or (kind, pname) not in CATALOG.by_kind_name:
                    errors.append(f"Unknown part '{pname}' for kind '{kind}' in {aid}.{slot}")
                elif kind == "Unit" and not CATALOG.can_fit_slot(CATALOG.get("Unit", pname), slot, weapon_bay=True):
                    errors.append(f"Part '{pname}' cannot equip in {aid}.{slot}")

        sp = a.get("score_profile") or {}
        if sp.get("ammo_importance") != "none":
            errors.append(f"Arena ammo_importance must be 'none' on {aid}")
        if sp.get("aoe_bonus") != 0.0:
            errors.append(f"Arena aoe_bonus must be 0.0 on {aid}")
        db = sp.get("defense_bias") or {}
        if set(db.keys()) != {"kinetic", "energy", "explosive"}:
            errors.append(f"Invalid defense_bias keys on {aid}: {list(db.keys())}")
        elif not (0.95 <= sum(db.values()) <= 1.05):
            errors.append(f"defense_bias sum out of range on {aid}: {sum(db.values())}")
        wk = sp.get("enemy_defense_weakness") or {}
        if set(wk.keys()) != {"kinetic", "energy", "explosive"}:
            errors.append(f"Invalid enemy_defense_weakness keys on {aid}")
        else:
            for k, val in wk.items():
                if not isinstance(val, (int, float)) or not (-0.5 <= val <= 0.5):
                    errors.append(f"Invalid enemy_defense_weakness[{k}] on {aid}: {val}")
        wurl = a.get("walkthrough_url")
        if wurl is not None and (not isinstance(wurl, str) or (wurl and not wurl.startswith("https://www.youtube.com/watch?v="))):
            errors.append(f"Invalid walkthrough_url on {aid}: {wurl}")
    return errors

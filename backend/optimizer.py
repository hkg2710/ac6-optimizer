"""Constraint-aware build optimizer for Armored Core VI."""

from __future__ import annotations

import math
from typing import Any

from .stats import (
    ALL_SLOTS,
    CATALOG,
    FRAME_SLOTS,
    INNER_SLOTS,
    UNIT_SLOTS,
    compute_ac_stats,
    normalize_os_tuning,
)

PRESETS: dict[str, dict[str, Any]] = {
    "pve_boss": {
        "id": "pve_boss",
        "label": "Boss / S-Rank",
        "description": "Meta phá Stagger + Direct Hit punish (kiểu Zimmerman / Laser Lance / Pulse Blade), tốc độ nhanh để lấy S-Rank.",
        "weights": {"ap": 35, "speed": 65, "stagger": 95, "damage": 95, "en": 60, "stability": 45},
        "preferred_expansion": "ASSAULT ARMOR",
    },
    "pve_mission": {
        "id": "pve_mission",
        "label": "Cày Mission / Đa năng",
        "description": "Cân bằng AP, sát thương duy trì, hồi EN và Stability để qua màn dài ít tốn Repair Kit.",
        "weights": {"ap": 75, "speed": 60, "stagger": 70, "damage": 75, "en": 70, "stability": 65},
        "preferred_expansion": "PULSE ARMOR",
    },
    "pve_tank": {
        "id": "pve_tank",
        "label": "Tank / Brute-Force",
        "description": "Tối đa AP & Stability (kiểu Laser Tank / Bornemissza), gắn vũ khí nặng càn quét boss & bầy MT.",
        "weights": {"ap": 100, "speed": 15, "stagger": 75, "damage": 90, "en": 50, "stability": 95},
        "preferred_expansion": "TERMINAL ARMOR",
    },
    "pve_shield": {
        "id": "pve_shield",
        "label": "Phá Shield (Pulse)",
        "description": "Ưu tiên vũ khí PA Interference cao (Pulse Gun / Bubble Gun) kết hợp Direct Hit punish cho Balteus & boss có khiên.",
        "weights": {"ap": 55, "speed": 65, "stagger": 75, "damage": 90, "en": 75, "stability": 55},
        "preferred_expansion": "ASSAULT ARMOR",
    },
}

# Normalization reference ceilings (typical strong AC6 values)
NORM_REF = {
    "effectiveAP": 16000.0,
    "stability": 2300.0,
    "boostSpeed": 385.0,
    "qbSpeed": 430.0,
    "enSupply": 9000.0,
    "enCapacity": 4000.0,
    "fullRecharge": 2.2,
    "dps": 1800.0,
    "directDps": 3100.0,
    "ips": 1100.0,
    "accIps": 650.0,
}


def resolve_weights(preset_id: str, custom_weights: dict[str, Any] | None = None) -> dict[str, float]:
    preset = PRESETS.get(preset_id, PRESETS["pve_mission"])
    w = {k: float(v) for k, v in preset["weights"].items()}
    if custom_weights:
        for k in w:
            if k in custom_weights and custom_weights[k] is not None:
                try:
                    val = float(custom_weights[k])
                    if math.isfinite(val):
                        w[k] = max(0.0, min(100.0, val))
                except (TypeError, ValueError):
                    pass
    if sum(w.values()) <= 0:
        w = {k: 50.0 for k in w}
    return w


def score_build(
    stats: dict[str, Any],
    weights: dict[str, float],
    preset_id: str = "pve_mission",
) -> float:
    """Compute a normalized 0..100+ composite score aligned with user weights."""
    if not stats["valid"]:
        return -1e9

    s_ap = stats["effectiveAP"] / NORM_REF["effectiveAP"] + 0.08 * (stats["shieldMitigation"] / 100.0)
    s_stab = (stats["attitudeStability"] / NORM_REF["stability"]) + 0.12 * (stats["attitudeRecovery"] / 150.0)
    s_spd = (
        0.55 * (stats["boostSpeed"] / NORM_REF["boostSpeed"])
        + 0.30 * (stats["qbSpeed"] / NORM_REF["qbSpeed"])
        + 0.15 * max(0.0, 1.0 - max(0.0, stats["qbReloadTime"] - 0.35) / 1.5)
    )

    s_en = (
        0.50 * (stats["enSupplyEfficiency"] / NORM_REF["enSupply"])
        + 0.25 * (stats["enCapacity"] / NORM_REF["enCapacity"])
        + 0.25 * max(0.0, 1.25 - stats["fullRechargeTime"] / NORM_REF["fullRecharge"])
    )
    s_stag = (
        0.45 * (stats["impactPerSec"] / NORM_REF["ips"])
        + 0.55 * (stats["accImpactPerSec"] / NORM_REF["accIps"])
    )
    # Factor weapon-FCS range synergy & arm target tracking into damage score
    synergy = 0.72 + 0.28 * min(1.15, stats["rangeSynergy"])
    track_factor = 0.85 + 0.15 * min(1.2, stats["targetTracking"] / 100.0)
    s_dmg = (
        0.48 * (stats["dps"] / NORM_REF["dps"])
        + 0.52 * (stats["directDps"] / NORM_REF["directDps"])
    ) * synergy * track_factor

    # Preset PvE archetype fit grounded in community S-Rank / Balteus / Laser Tank guides
    fit_bonus = 0.0
    if preset_id == "pve_boss" and stats.get("meleeCount", 0) >= 1:
        fit_bonus += 0.05
    elif preset_id == "pve_tank" and stats.get("legType") == "Tank":
        fit_bonus += 0.08
    elif preset_id == "pve_shield":
        if stats.get("maxPAInterference", 0.0) >= 200.0:
            fit_bonus += 0.16 * min(1.5, stats["maxPAInterference"] / 500.0)
        if stats.get("meleeCount", 0) >= 1:
            fit_bonus += 0.05

    # Penalize leaving weapon slots completely empty (unless intentionally locked)
    empty_penalty = 0.0
    if stats["equippedUnitCount"] < 4:
        empty_penalty = 0.08 * (4 - stats["equippedUnitCount"])

    total_w = sum(weights.values())
    raw = (
        weights["ap"] * s_ap
        + weights["stability"] * s_stab
        + weights["speed"] * s_spd
        + weights["en"] * s_en
        + weights["stagger"] * s_stag
        + weights["damage"] * s_dmg
    ) / total_w

    return round((raw + fit_bonus - empty_penalty) * 100.0, 2)


def _explain_build(
    build: dict[str, str | None],
    stats: dict[str, Any],
    preset_id: str,
    baseline_stats: dict[str, Any] | None = None,
) -> list[str]:
    reasons: list[str] = []
    if stats["maxPAInterference"] >= 200 and preset_id == "pve_shield":
        reasons.append(f"Chuyên phá Pulse Shield (PA Interference {stats['maxPAInterference']:.0f})")
    if stats["accImpactPerSec"] >= 420:
        reasons.append(f"Gây Stagger rất nhanh (Acc. Impact {stats['accImpactPerSec']:.0f}/s)")
    elif stats["impactPerSec"] >= 650:
        reasons.append(f"Áp lực Impact ổn định ({stats['impactPerSec']:.0f}/s)")

    if stats["directDps"] >= 1900:
        reasons.append(f"Direct Hit bùng nổ ({stats['directDps']:.0f} DPS khi staggered)")
    elif stats["dps"] >= 950:
        reasons.append(f"DPS duy trì tốt ({stats['dps']:.0f}/s)")

    if stats["boostSpeed"] >= 340:
        reasons.append(f"Cơ động cao (Boost Speed {stats['boostSpeed']:.0f}, QB {stats['qbSpeed']:.0f})")
    elif stats["legType"] == "Tank":
        reasons.append("Chân Tank tối đa AP & tải trọng cho vũ khí nặng")

    if stats["effectiveAP"] >= 12000:
        reasons.append(f"Độ bền cao (Effective AP ~{stats['effectiveAP']:,}, Stability {stats['attitudeStability']})")

    if stats["enSupplyEfficiency"] >= 3800:
        reasons.append(f"Hồi EN nhanh (Supply Eff {stats['enSupplyEfficiency']:,}, Full {stats['fullRechargeTime']:.2f}s)")

    if stats["rangeSynergy"] >= 0.98 and build.get("fcs"):
        reasons.append(f"FCS {build['fcs']} khớp tầm bắn của bộ vũ khí")

    if baseline_stats:
        d_ap = stats["ap"] - baseline_stats["ap"]
        d_spd = stats["boostSpeed"] - baseline_stats["boostSpeed"]
        d_dps = stats["directDps"] - baseline_stats["directDps"]
        deltas = []
        if abs(d_ap) >= 300:
            deltas.append(f"AP {d_ap:+,}")
        if abs(d_spd) >= 12:
            deltas.append(f"Speed {d_spd:+.0f}")
        if abs(d_dps) >= 120:
            deltas.append(f"Direct DPS {d_dps:+.0f}")
        if deltas:
            reasons.append("So với build hiện tại: " + ", ".join(deltas))

    if not reasons:
        reasons.append("Cân bằng tối ưu trong giới hạn Weight / EN Load hiện có.")
    return reasons[:4]


def _pick_expansion(
    allowed_expansions: list[str],
    preset_id: str,
    locked_exp: str | None,
) -> str:
    if locked_exp is not None:
        return locked_exp
    pref = PRESETS.get(preset_id, PRESETS["pve_mission"])["preferred_expansion"]
    if pref in allowed_expansions:
        return pref
    for fallback in ("PULSE ARMOR", "ASSAULT ARMOR", "TERMINAL ARMOR", "PULSE PROTECTION"):
        if fallback in allowed_expansions:
            return fallback
    return "(NOTHING)"


def _owned_for_slot(owned: dict[str, list[str]], slot: str, weapon_bay: bool) -> set[str]:
    names = set(owned.get(slot, []))
    if weapon_bay:
        if slot == "rightBack":
            names |= set(owned.get("rightArm", []))
        elif slot == "leftBack":
            names |= set(owned.get("leftArm", []))
    return names


def _build_candidates(
    owned: dict[str, list[str]] | None,
    locked: dict[str, str | None],
    excluded: set[str],
    allowed_leg_types: set[str] | None,
    weapon_bay: bool,
) -> dict[str, list[str]]:
    """Build legal candidate name lists per slot."""
    for arm_s, back_s in (("rightArm", "rightBack"), ("leftArm", "leftBack")):
        la, lb = locked.get(arm_s), locked.get(back_s)
        if la and lb and la != "(NOTHING)" and la == lb:
            raise ValueError(f"Không thể khóa trùng vũ khí '{la}' cho cả {arm_s} và {back_s} (luật Weapon Bay).")

    cands: dict[str, list[str]] = {}
    for slot in ALL_SLOTS:
        if slot in locked and locked[slot] is not None:
            name = locked[slot]
            kind = "Unit" if slot in UNIT_SLOTS else ("Expansion" if slot == "expansion" else ("FCS" if slot == "fcs" else slot.capitalize()))
            part = CATALOG.get(kind, name)
            if not part or (name != "(NOTHING)" and (kind, name) not in CATALOG.by_kind_name):
                raise ValueError(f"Part khóa không hợp lệ cho slot '{slot}': {name}")
            if slot == "booster" and name == "(NOTHING)":
                # Legal only when Tank legs are allowed
                cands[slot] = ["(NOTHING)"]
                continue
            if not CATALOG.can_fit_slot(part, slot, weapon_bay):
                raise ValueError(f"Part '{name}' không thể gắn vào slot '{slot}' với cấu hình hiện tại.")
            cands[slot] = [name]  # type: ignore[list-item]
            continue

        if owned is None:
            # Full game catalog
            if slot in UNIT_SLOTS:
                pool = [p["Name"] for p in CATALOG.by_kind["Unit"] if CATALOG.can_fit_slot(p, slot, weapon_bay)]
            elif slot == "expansion":
                pool = [p["Name"] for p in CATALOG.by_kind["Expansion"]]
            else:
                kind = "FCS" if slot == "fcs" else slot.capitalize()
                pool = [p["Name"] for p in CATALOG.by_kind[kind]]
        else:
            base_names = _owned_for_slot(owned, slot, weapon_bay)
            if slot in UNIT_SLOTS:
                pool = [
                    n for n in base_names
                    if CATALOG.get("Unit", n)["Name"] != "(NOTHING)"
                    and CATALOG.can_fit_slot(CATALOG.get("Unit", n), slot, weapon_bay)
                ]
            elif slot == "expansion":
                pool = [n for n in base_names if n in {p["Name"] for p in CATALOG.by_kind["Expansion"]}]
            else:
                kind = "FCS" if slot == "fcs" else slot.capitalize()
                valid_set = {p["Name"] for p in CATALOG.by_kind[kind]}
                pool = [n for n in base_names if n in valid_set]

        # Apply exclusions
        pool = [n for n in pool if n not in excluded]

        # Apply leg-type filter
        if slot == "legs" and allowed_leg_types:
            pool = [n for n in pool if CATALOG.get("Legs", n).get("LegType") in allowed_leg_types]

        # Ensure empty fallback for weapons/expansion when nothing owned or all excluded
        if slot in UNIT_SLOTS and not pool:
            pool = ["(NOTHING)"]
        elif slot == "expansion" and not pool:
            pool = ["(NOTHING)"]

        cands[slot] = sorted(pool)

    # Allow leaving an unlocked slot empty when its only weapon overlaps with its paired Weapon Bay slot
    if weapon_bay:
        for arm_s, back_s in (("rightArm", "rightBack"), ("leftArm", "leftBack")):
            for s, other in ((back_s, arm_s), (arm_s, back_s)):
                if s not in locked and "(NOTHING)" not in cands[s]:
                    if len(cands[s]) <= 1 and set(cands[s]).issubset(set(cands[other])):
                        cands[s].append("(NOTHING)")
    # Respect booster lock vs Tank leg compatibility
    if locked.get("booster") == "(NOTHING)":
        cands["legs"] = [n for n in cands["legs"] if CATALOG.get("Legs", n).get("LegType") == "Tank"]
    elif locked.get("booster"):
        cands["legs"] = [n for n in cands["legs"] if CATALOG.get("Legs", n).get("LegType") != "Tank"]
    return cands


def _unit_quick_score(name: str, weights: dict[str, float], preset_id: str = "pve_mission") -> float:
    if name == "(NOTHING)":
        return -50.0
    u = CATALOG.get("Unit", name)
    if u.get("_is_shield"):
        return (weights["ap"] * 0.6 + weights["stability"] * 0.5) * (u.get("_damage_mit", 40.0) / 100.0)
    s_dmg = (0.45 * u["_dps"] / 500.0 + 0.55 * u["_direct_dps"] / 850.0)
    s_stag = (0.45 * u["_ips"] / 300.0 + 0.55 * u["_acc_ips"] / 180.0)
    cost = (u.get("Weight", 0.0) / 12000.0) * (weights["speed"] / 100.0) * 0.35 + (
        u.get("ENLoad", 0.0) / 900.0
    ) * (weights["en"] / 100.0) * 0.35
    bonus = 0.0
    if preset_id == "pve_shield" and u.get("_pa_interference", 0.0) >= 200.0:
        bonus += 120.0 * min(1.5, u["_pa_interference"] / 500.0)
    elif preset_id == "pve_boss" and u.get("_is_melee"):
        bonus += 22.0
    return (weights["damage"] * s_dmg + weights["stagger"] * s_stag) + bonus - cost * 35.0


def _generate_weapon_loadouts(
    cands: dict[str, list[str]],
    weights: dict[str, float],
    max_loadouts: int = 24,
    preset_id: str = "pve_mission",
) -> list[tuple[str, str, str, str]]:
    """Beam-search diverse, legal 4-weapon loadouts (respecting AC6 unique R/L ownership)."""
    ranked: dict[str, list[str]] = {}
    for slot in UNIT_SLOTS:
        pool = list(cands[slot])
        pool.sort(key=lambda n: _unit_quick_score(n, weights, preset_id), reverse=True)
        # Keep top performers + a couple of lightweight/low-EN options for heavy frame constraints
        top = pool[:10]
        if len(pool) > 10:
            light = sorted(pool, key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0) + CATALOG.get("Unit", n).get("ENLoad", 0.0) * 8.0)[:4]
            for n in light:
                if n not in top:
                    top.append(n)
        ranked[slot] = top if top else ["(NOTHING)"]

    # Beam search across R-Arm -> L-Arm -> R-Back -> L-Back
    beam: list[tuple[float, tuple[str, ...]]] = [(0.0, ())]
    beam_width = 36
    for idx, slot in enumerate(UNIT_SLOTS):
        next_beam: list[tuple[float, tuple[str, ...]]] = []
        for acc_score, combo in beam:
            for name in ranked[slot]:
                # AC6 Weapon Bay rule: same weapon name cannot occupy both arm & paired back slot
                if slot == "rightBack" and name != "(NOTHING)" and name == combo[0]:
                    continue
                if slot == "leftBack" and name != "(NOTHING)" and name == combo[1]:
                    continue
                s = _unit_quick_score(name, weights, preset_id)
                # Bonus for melee stagger-punish on different hands
                u = CATALOG.get("Unit", name)
                if idx >= 1 and u.get("_is_melee"):
                    s += weights["damage"] * 0.12
                next_beam.append((acc_score + s, combo + (name,)))
        next_beam.sort(key=lambda x: x[0], reverse=True)
        beam = next_beam[:beam_width]

    # Pick diverse subset from top beam entries
    chosen: list[tuple[str, str, str, str]] = []
    seen_set: set[tuple[str, str, str, str]] = set()
    for _, combo in beam:
        c4 = (combo[0], combo[1], combo[2], combo[3])
        if c4 in seen_set:
            continue
        if len(chosen) < 6 or all(sum(a != b for a, b in zip(c4, prev)) >= 2 for prev in chosen[:12]):
            chosen.append(c4)
            seen_set.add(c4)
        if len(chosen) >= max_loadouts:
            break
    # Ensure at least 1 lightest possible combo if tight constraints exist
    lightest = (
        min(ranked["rightArm"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
        min(ranked["leftArm"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
        min(ranked["rightBack"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
        min(ranked["leftBack"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
    )
    if lightest not in seen_set and (lightest[0] == "(NOTHING)" or lightest[0] != lightest[2]) and (lightest[1] == "(NOTHING)" or lightest[1] != lightest[3]):
        chosen.append(lightest)
    return chosen


def _rank_non_weapon_cands(cands: dict[str, list[str]], weights: dict[str, float]) -> dict[str, list[str]]:
    """Keep strong + lightweight/high-output parts per frame/inner slot so pruning never drops feasible solutions."""
    out: dict[str, list[str]] = {}
    for slot in FRAME_SLOTS + INNER_SLOTS:
        pool = cands[slot]
        if len(pool) <= 10:
            out[slot] = pool
            continue
        kind = "FCS" if slot == "fcs" else slot.capitalize()

        def part_key(n: str) -> float:
            p = CATALOG.get(kind, n)
            if slot == "head":
                return weights["ap"] * p["AP"] / 1500.0 + weights["stability"] * p["AttitudeStability"] / 500.0 - weights["speed"] * p["Weight"] / 6000.0
            if slot == "core":
                return (
                    weights["ap"] * p["AP"] / 4000.0
                    + weights["stability"] * p["AttitudeStability"] / 600.0
                    + weights["en"] * (p["GeneratorOutputAdj"] + p["GeneratorSupplyAdj"]) / 200.0
                    - weights["speed"] * p["Weight"] / 18000.0
                )
            if slot == "arms":
                return (
                    weights["ap"] * p["AP"] / 3000.0
                    + weights["damage"] * (p["FirearmSpecialization"] + p["MeleeSpecialization"]) / 200.0
                )
            if slot == "legs":
                return (
                    weights["ap"] * p["AP"] / 5000.0
                    + weights["stability"] * p["AttitudeStability"] / 1000.0
                    + weights["speed"] * p["LoadLimit"] / 80000.0
                )
            if slot == "booster":
                return (
                    weights["speed"] * (p["Thrust"] / 6000.0 + p["QBThrust"] / 20000.0)
                    - weights["en"] * p["QBENConsumption"] / 800.0
                )
            if slot == "fcs":
                return weights["damage"] * (p["CloseRangeAssist"] + p["MediumRangeAssist"] + p["LongRangeAssist"]) / 200.0
            if slot == "generator":
                return weights["en"] * (p["ENOutput"] / 4000.0 + p["ENCapacity"] / 3500.0 + p["ENRecharge"] / 1000.0)
            return 0.0

        ranked = sorted(pool, key=part_key, reverse=True)
        picked = list(ranked[:7])
        # Always include highest-capacity / lightest extremes for feasibility
        if slot == "legs":
            for n in sorted(pool, key=lambda x: CATALOG.get("Legs", x)["LoadLimit"], reverse=True)[:3]:
                if n not in picked:
                    picked.append(n)
            for n in sorted(pool, key=lambda x: CATALOG.get("Legs", x)["Weight"])[:2]:
                if n not in picked:
                    picked.append(n)
        elif slot == "arms":
            for n in sorted(pool, key=lambda x: CATALOG.get("Arms", x)["ArmsLoadLimit"], reverse=True)[:3]:
                if n not in picked:
                    picked.append(n)
        elif slot == "generator":
            for n in sorted(pool, key=lambda x: CATALOG.get("Generator", x)["ENOutput"], reverse=True)[:3]:
                if n not in picked:
                    picked.append(n)
        elif slot == "core":
            for n in sorted(pool, key=lambda x: CATALOG.get("Core", x)["GeneratorOutputAdj"], reverse=True)[:2]:
                if n not in picked:
                    picked.append(n)
            for n in sorted(pool, key=lambda x: CATALOG.get("Core", x)["Weight"])[:2]:
                if n not in picked:
                    picked.append(n)
        elif slot == "head":
            for n in sorted(pool, key=lambda x: CATALOG.get("Head", x)["Weight"])[:2]:
                if n not in picked:
                    picked.append(n)
        out[slot] = picked
    return out


def _optimize_frame_for_weapons(
    weapons: tuple[str, str, str, str],
    rcands: dict[str, list[str]],
    exp_name: str,
    weights: dict[str, float],
    preset_id: str,
    os_tuning: dict[str, Any],
    max_results: int = 2,
) -> list[tuple[float, dict[str, str | None], dict[str, Any]]]:
    """Coordinate-ascent optimizer over Frame + Inner parts for a fixed 4-weapon loadout."""
    arms_load = CATALOG.get("Unit", weapons[0]).get("Weight", 0.0) + CATALOG.get("Unit", weapons[1]).get("Weight", 0.0)
    feasible_arms = [a for a in rcands["arms"] if CATALOG.get("Arms", a)["ArmsLoadLimit"] >= arms_load]
    if not feasible_arms:
        return []

    legs_list = rcands["legs"]
    cores_list = rcands["core"]
    heads_list = rcands["head"]
    gens_list = rcands["generator"]
    fcss_list = rcands["fcs"]
    boosters_list = rcands["booster"]

    results: list[tuple[float, dict[str, str | None], dict[str, Any]]] = []

    # Try diverse starting points (spread across legs + generators)
    for leg in legs_list:
        leg_obj = CATALOG.get("Legs", leg)
        is_tank = leg_obj.get("LegType") == "Tank"
        b_list = ["(NOTHING)"] if is_tank else boosters_list
        if not b_list:
            continue

        # Initial feasible seed via greedy lowest weight/EN or highest generator
        gen_sorted = sorted(gens_list, key=lambda g: CATALOG.get("Generator", g)["ENOutput"], reverse=True)
        arm_sorted = sorted(feasible_arms, key=lambda a: CATALOG.get("Arms", a)["Weight"])
        head_sorted = sorted(heads_list, key=lambda h: CATALOG.get("Head", h)["Weight"])
        core_sorted = sorted(cores_list, key=lambda c: CATALOG.get("Core", c)["GeneratorOutputAdj"], reverse=True)
        fcs_sorted = sorted(fcss_list, key=lambda f: CATALOG.get("FCS", f)["ENLoad"])
        b_sorted = sorted(b_list, key=lambda b: CATALOG.get("Booster", b).get("ENLoad", 0.0))

        seed: dict[str, str | None] = {
            "rightArm": weapons[0],
            "leftArm": weapons[1],
            "rightBack": weapons[2],
            "leftBack": weapons[3],
            "head": head_sorted[0],
            "core": core_sorted[0],
            "arms": arm_sorted[0],
            "legs": leg,
            "booster": b_sorted[0],
            "fcs": fcs_sorted[0],
            "generator": gen_sorted[0],
            "expansion": exp_name,
        }
        try:
            seed_stats = compute_ac_stats(seed, os_tuning)
        except ValueError:
            continue
        if not seed_stats["valid"]:
            # Try lightest cores across all generators so mid-weight generators also recover valid light builds
            light_cores = sorted(cores_list, key=lambda c: CATALOG.get("Core", c)["Weight"])[:2]
            for g_try in gen_sorted:
                for c_try in light_cores:
                    seed["generator"] = g_try
                    seed["core"] = c_try
                    seed_stats = compute_ac_stats(seed, os_tuning)
                    if seed_stats["valid"]:
                        break
                if seed_stats["valid"]:
                    break
            if not seed_stats["valid"]:
                continue

        cur = dict(seed)
        cur_score = score_build(seed_stats, weights, preset_id)
        cur_stats = seed_stats

        # 2 passes of coordinate ascent over non-leg, non-weapon slots
        opt_slots = [
            ("head", heads_list),
            ("core", cores_list),
            ("arms", feasible_arms),
            ("generator", gens_list),
            ("fcs", fcss_list),
        ]
        if not is_tank:
            opt_slots.append(("booster", b_list))

        for _ in range(2):
            improved = False
            for slot, pool in opt_slots:
                if len(pool) <= 1:
                    continue
                best_part = cur[slot]
                best_sc = cur_score
                best_st = cur_stats
                for cand in pool:
                    if cand == cur[slot]:
                        continue
                    cur[slot] = cand
                    st = compute_ac_stats(cur, os_tuning)
                    if st["valid"]:
                        sc = score_build(st, weights, preset_id)
                        if sc > best_sc:
                            best_sc = sc
                            best_part = cand
                            best_st = st
                cur[slot] = best_part
                if best_sc > cur_score:
                    cur_score = best_sc
                    cur_stats = best_st
                    improved = True
            if not improved:
                break

        results.append((cur_score, cur, cur_stats))

    results.sort(key=lambda x: x[0], reverse=True)
    return results[:max_results]


def _build_signature(b: dict[str, str | None]) -> tuple[Any, ...]:
    """Treat swapped R-Arm/R-Back and L-Arm/L-Back pairs as identical weapons."""
    return (
        frozenset((b.get("rightArm"), b.get("rightBack"))),
        frozenset((b.get("leftArm"), b.get("leftBack"))),
        *(b.get(s) for s in FRAME_SLOTS + INNER_SLOTS),
    )


def _build_diff_count(a: dict[str, str | None], b: dict[str, str | None]) -> int:
    """Count meaningful part differences ignoring weapon-bay arm/back swaps."""
    a_r = {a.get("rightArm"), a.get("rightBack")}
    b_r = {b.get("rightArm"), b.get("rightBack")}
    a_l = {a.get("leftArm"), a.get("leftBack")}
    b_l = {b.get("leftArm"), b.get("leftBack")}
    diff = len(a_r ^ b_r) // 2 + (1 if len(a_r ^ b_r) % 2 else 0)
    diff += len(a_l ^ b_l) // 2 + (1 if len(a_l ^ b_l) % 2 else 0)
    diff += sum(a.get(s) != b.get(s) for s in FRAME_SLOTS + INNER_SLOTS)
    return diff


def _select_diverse(
    pool: list[tuple[float, dict[str, str | None], dict[str, Any]]],
    top_k: int = 5,
) -> list[tuple[float, dict[str, str | None], dict[str, Any]]]:
    """Select top_k meaningfully distinct builds, always sorted by score descending."""
    pool.sort(key=lambda x: x[0], reverse=True)
    chosen: list[tuple[float, dict[str, str | None], dict[str, Any]]] = []
    seen_sigs: set[tuple[Any, ...]] = set()

    for min_diff in (3, 2, 1):
        for item in pool:
            if len(chosen) >= top_k:
                chosen.sort(key=lambda x: x[0], reverse=True)
                return chosen
            sig = _build_signature(item[1])
            if sig in seen_sigs:
                continue
            if all(_build_diff_count(item[1], c[1]) >= min_diff for c in chosen):
                chosen.append(item)
                seen_sigs.add(sig)
    chosen.sort(key=lambda x: x[0], reverse=True)
    return chosen


def optimize_builds(
    owned: dict[str, list[str]] | None,
    preset_id: str = "pve_boss",
    custom_weights: dict[str, Any] | None = None,
    locked: dict[str, str | None] | None = None,
    excluded: list[str] | None = None,
    leg_types: list[str] | None = None,
    os_tuning: dict[str, Any] | None = None,
    current_build: dict[str, str | None] | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Run optimization and return Top K diverse builds + comparison."""
    os_t = normalize_os_tuning(os_tuning)
    weights = resolve_weights(preset_id, custom_weights)
    locked_clean = {k: v for k, v in (locked or {}).items() if k in ALL_SLOTS and v}
    excluded_set = set(excluded or [])
    allowed_legs = set(leg_types) if leg_types else None

    try:
        cands = _build_candidates(owned, locked_clean, excluded_set, allowed_legs, os_t["weapon_bay"])
    except ValueError as exc:
        return {
            "builds": [],
            "preset": preset_id,
            "weights": weights,
            "baseline": None,
            "error": str(exc),
        }
    for slot in ("head", "core", "arms", "legs", "fcs", "generator"):
        if not cands[slot]:
            return {
                "builds": [],
                "preset": preset_id,
                "weights": weights,
                "baseline": None,
                "error": f"Không có part hợp lệ nào cho slot '{slot}' sau khi áp dụng bộ lọc/loại trừ.",
            }

    # Baseline stats from currently equipped build
    baseline = None
    baseline_stats = None
    if current_build and all(current_build.get(s) for s in ("head", "core", "arms", "legs", "fcs", "generator")):
        try:
            baseline_stats = compute_ac_stats(current_build, os_t)
            baseline = {
                "build": current_build,
                "stats": baseline_stats,
                "score": score_build(baseline_stats, weights, preset_id) if baseline_stats["valid"] else None,
            }
        except ValueError:
            baseline = None

    exp_name = _pick_expansion(cands["expansion"], preset_id, locked_clean.get("expansion"))
    weapon_loadouts = _generate_weapon_loadouts(cands, weights, max_loadouts=22, preset_id=preset_id)
    rcands = _rank_non_weapon_cands(cands, weights)

    all_results: list[tuple[float, dict[str, str | None], dict[str, Any]]] = []
    for w4 in weapon_loadouts:
        all_results.extend(
            _optimize_frame_for_weapons(w4, rcands, exp_name, weights, preset_id, os_t, max_results=2)
        )

    diverse = _select_diverse(all_results, top_k=top_k)
    if not diverse:
        return {
            "builds": [],
            "preset": preset_id,
            "weights": weights,
            "baseline": baseline,
            "error": (
                "Không tìm thấy build hợp lệ (không bị Overburdened / Arms Overburdened / EN Shortfall) "
                "với ràng buộc hiện tại. Hãy thử mở khóa bớt part hoặc chọn thêm loại chân khác."
            ),
        }

    formatted = []
    for rank, (sc, b, st) in enumerate(diverse, start=1):
        formatted.append({
            "rank": rank,
            "score": sc,
            "build": b,
            "stats": st,
            "reasons": _explain_build(b, st, preset_id, baseline_stats),
        })

    return {
        "builds": formatted,
        "preset": preset_id,
        "weights": weights,
        "baseline": baseline,
        "os_tuning": os_t,
        "error": None,
    }


def compute_shop_upgrades(
    owned: dict[str, list[str]],
    preset_id: str = "pve_boss",
    custom_weights: dict[str, Any] | None = None,
    locked: dict[str, str | None] | None = None,
    excluded: list[str] | None = None,
    leg_types: list[str] | None = None,
    os_tuning: dict[str, Any] | None = None,
    max_upgrades: int = 12,
) -> dict[str, Any]:
    """Compare best owned build against single-part purchases & full-catalog dream build."""
    os_t = normalize_os_tuning(os_tuning)
    weights = resolve_weights(preset_id, custom_weights)
    locked_clean = {k: v for k, v in (locked or {}).items() if k in ALL_SLOTS and v}
    excluded_set = set(excluded or [])
    allowed_legs = set(leg_types) if leg_types else None

    owned_res = optimize_builds(
        owned=owned,
        preset_id=preset_id,
        custom_weights=custom_weights,
        locked=locked,
        excluded=excluded,
        leg_types=leg_types,
        os_tuning=os_tuning,
        top_k=1,
    )
    if not owned_res["builds"]:
        return {
            "owned_best": None,
            "single_upgrades": [],
            "dream_build": None,
            "error": owned_res.get("error") or "Không thể tạo build nền từ kho đồ hiện tại.",
        }

    base = owned_res["builds"][0]
    base_build = base["build"]
    base_score = base["score"]
    base_stats = base["stats"]

    # Evaluate every unowned part dropped into each slot (keeping other 11 slots fixed)
    try:
        all_cands = _build_candidates(None, locked_clean, excluded_set, allowed_legs, os_t["weapon_bay"])
    except ValueError as exc:
        return {
            "owned_best": base,
            "single_upgrades": [],
            "dream_build": None,
            "error": str(exc),
        }
    upgrades_list: list[dict[str, Any]] = []
    locked_booster = locked_clean.get("booster")

    for slot in ALL_SLOTS:
        if slot in locked_clean or slot == "expansion":
            continue
        owned_in_slot = _owned_for_slot(owned, slot, os_t["weapon_bay"])

        for name in all_cands[slot]:
            if name == "(NOTHING)" or name in owned_in_slot:
                continue
            # Respect Weapon Bay duplicate rule
            if slot == "rightBack" and name == base_build.get("rightArm"):
                continue
            if slot == "leftBack" and name == base_build.get("leftArm"):
                continue
            if slot == "rightArm" and name == base_build.get("rightBack"):
                continue
            if slot == "leftArm" and name == base_build.get("leftBack"):
                continue

            trial_candidates: list[dict[str, str | None]] = []
            if slot == "legs":
                is_tank = CATALOG.get("Legs", name).get("LegType") == "Tank"
                if is_tank:
                    if locked_booster and locked_booster != "(NOTHING)":
                        continue
                    t = dict(base_build)
                    t["legs"] = name
                    t["booster"] = "(NOTHING)"
                    trial_candidates.append(t)
                else:
                    if locked_booster == "(NOTHING)":
                        continue
                    if not base_build.get("booster") or base_build["booster"] == "(NOTHING)":
                        owned_b = [locked_booster] if locked_booster else [b for b in owned.get("booster", []) if b not in excluded_set]
                        for b_name in owned_b:
                            t = dict(base_build)
                            t["legs"] = name
                            t["booster"] = b_name
                            trial_candidates.append(t)
                    else:
                        t = dict(base_build)
                        t["legs"] = name
                        trial_candidates.append(t)
            else:
                t = dict(base_build)
                t[slot] = name
                trial_candidates.append(t)

            best_st = None
            best_sc = -1e9
            for trial in trial_candidates:
                try:
                    st = compute_ac_stats(trial, os_t)
                except ValueError:
                    continue
                if not st["valid"]:
                    continue
                sc = score_build(st, weights, preset_id)
                if sc > best_sc:
                    best_sc = sc
                    best_st = st

            if best_st is None:
                continue
            delta = round(best_sc - base_score, 2)
            if delta > 0.15:
                kind = "Unit" if slot in UNIT_SLOTS else ("FCS" if slot == "fcs" else slot.capitalize())
                part_meta = CATALOG.get(kind, name)
                upgrades_list.append({
                    "slot": slot,
                    "part": name,
                    "replaces": base_build.get(slot),
                    "description": part_meta.get("Description", ""),
                    "manufacturer": part_meta.get("Manufacturer", ""),
                    "new_score": best_sc,
                    "score_delta": delta,
                    "delta_ap": best_st["ap"] - base_stats["ap"],
                    "delta_speed": round(best_st["boostSpeed"] - base_stats["boostSpeed"], 1),
                    "delta_dps": round(best_st["directDps"] - base_stats["directDps"], 1),
                    "delta_stagger": round(best_st["accImpactPerSec"] - base_stats["accImpactPerSec"], 1),
                    "delta_en": best_st["enSupplyEfficiency"] - base_stats["enSupplyEfficiency"],
                })

    upgrades = sorted(upgrades_list, key=lambda x: x["score_delta"], reverse=True)[:max_upgrades]

    # Full-catalog dream build (all parts unlocked)
    dream_res = optimize_builds(
        owned=None,
        preset_id=preset_id,
        custom_weights=custom_weights,
        locked=locked,
        excluded=excluded,
        leg_types=leg_types,
        os_tuning=os_tuning,
        current_build=base_build,
        top_k=1,
    )
    dream_build = dream_res["builds"][0] if dream_res["builds"] else None
    if dream_build:
        missing_parts = []
        for s in ALL_SLOTS:
            if s == "expansion":
                continue
            pname = dream_build["build"].get(s)
            if not pname or pname == "(NOTHING)":
                continue
            own_s = _owned_for_slot(owned, s, os_t["weapon_bay"])
            if pname not in own_s:
                missing_parts.append({"slot": s, "part": pname})
        dream_build["missing_parts"] = missing_parts

    return {
        "owned_best": base,
        "single_upgrades": upgrades,
        "dream_build": dream_build,
        "note": (
            "Bảng so sánh dựa trên toàn bộ database patch 1.09 (cập nhật từ ac6-advanced-garage). "
            "Giá COAM và điều kiện mở khóa trong Shop chưa được tích hợp sẵn."
        ),
        "error": None,
    }

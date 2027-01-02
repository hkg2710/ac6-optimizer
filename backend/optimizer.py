"""Archetype-aware, constraint-safe PvE build optimizer for Armored Core VI."""

from __future__ import annotations

import math
from typing import Any

from .arena import summarize_arena
from .missions import summarize_mission
from .scoring import (
    ARCHETYPES,
    PRESETS,
    _MID_RIFLE_DESCS,
    _explain_build,
    _pa_quick_bonus,
    _pick_expansion,
    _required_weapon_bonus,
    _resolve_mission_context,
    _unit_quick_score,
    resolve_weights,
    score_build,
    score_build_breakdown,
)
from .stats import (
    AKIMBO_PAIR_DESCS,
    AKIMBO_PISTOL_DESCS,
    ALL_SLOTS,
    ARCHETYPE_DISPLAY_LABELS,
    CATALOG,
    FRAME_SLOTS,
    INNER_SLOTS,
    is_aerial_mission,
    NON_TRACKING_DESCS,
    ORBIT_DESCS,
    SLOT_TO_KIND,
    SWAP_PROFILES,
    UNIT_SLOTS,
    analyze_build,
    classify_archetype,
    compute_ac_stats,
    is_arm_range_mismatch,
    simulate_weapon_bay_pair,
    normalize_os_tuning,
)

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
            raise ValueError(f"Cannot lock the same weapon '{la}' on both {arm_s} and {back_s} (Weapon Bay rule).")

    cands: dict[str, list[str]] = {}
    for slot in ALL_SLOTS:
        if slot in locked and locked[slot] is not None:
            name = locked[slot]
            if name != "(NOTHING)" and name in excluded:
                raise ValueError(f"Part '{name}' in slot '{slot}' is both Locked and Excluded.")
            kind = SLOT_TO_KIND[slot]
            part = CATALOG.get(kind, name)
            if not part or (name != "(NOTHING)" and (kind, name) not in CATALOG.by_kind_name):
                raise ValueError(f"Invalid locked part for slot '{slot}': {name}")
            if slot == "booster" and name == "(NOTHING)":
                cands[slot] = ["(NOTHING)"]
                continue
            if not CATALOG.can_fit_slot(part, slot, weapon_bay):
                if not weapon_bay and slot in ("rightBack", "leftBack") and CATALOG.can_fit_slot(part, slot, True):
                    raise ValueError(
                        f"Part '{name}' is an arm weapon on '{slot}' — enable Weapon Bay and switch Swap Style off 'No Swap (Avoid Bay)'."
                    )
                raise ValueError(f"Part '{name}' cannot be equipped in slot '{slot}' with the current settings.")
            if slot == "legs" and allowed_leg_types and part.get("LegType") not in allowed_leg_types:
                raise ValueError(f"Locked legs '{name}' ({part.get('LegType')}) are not included in the active leg type filter.")
            cands[slot] = [name]  # type: ignore[list-item]
            continue

        if owned is None:
            if slot in UNIT_SLOTS:
                pool = [p["Name"] for p in CATALOG.by_kind["Unit"] if CATALOG.can_fit_slot(p, slot, weapon_bay)]
            else:
                pool = [p["Name"] for p in CATALOG.by_kind[SLOT_TO_KIND[slot]]]
        else:
            base_names = _owned_for_slot(owned, slot, weapon_bay)
            if slot in UNIT_SLOTS:
                pool = [
                    n for n in base_names
                    if CATALOG.get("Unit", n)["Name"] != "(NOTHING)"
                    and CATALOG.can_fit_slot(CATALOG.get("Unit", n), slot, weapon_bay)
                ]
            else:
                valid_set = {p["Name"] for p in CATALOG.by_kind[SLOT_TO_KIND[slot]]}
                pool = [n for n in base_names if n in valid_set]

        pool = [n for n in pool if n not in excluded]

        if slot == "legs" and allowed_leg_types:
            pool = [n for n in pool if CATALOG.get("Legs", n).get("LegType") in allowed_leg_types]

        if slot in UNIT_SLOTS and not pool:
            pool = ["(NOTHING)"]
        elif slot == "expansion" and not pool:
            pool = ["(NOTHING)"]

        cands[slot] = sorted(pool)

    if weapon_bay and owned is not None:
        for arm_s, back_s in (("rightArm", "rightBack"), ("leftArm", "leftBack")):
            if locked.get(back_s) is None and "(NOTHING)" not in cands[back_s]:
                if not owned.get(back_s) or set(cands[back_s]).issubset(set(cands[arm_s])):
                    cands[back_s].append("(NOTHING)")
            if locked.get(arm_s) is None and "(NOTHING)" not in cands[arm_s]:
                if len(cands[arm_s]) <= 1 and set(cands[arm_s]).issubset(set(cands[back_s])):
                    cands[arm_s].append("(NOTHING)")
    if locked.get("booster") == "(NOTHING)":
        cands["legs"] = [n for n in cands["legs"] if CATALOG.get("Legs", n).get("LegType") == "Tank"]
    elif locked.get("booster"):
        cands["legs"] = [n for n in cands["legs"] if CATALOG.get("Legs", n).get("LegType") != "Tank"]
    return cands



def _estimate_capacity_budget(
    cands: dict[str, list[str]],
    archetype_id: str | None = None,
) -> dict[str, float]:
    """Estimate maximum weapon Weight and EN load achievable by available frame/inner parts."""
    arch_legs = ARCHETYPES.get(archetype_id or "", {}).get("leg_types") or set()
    all_legs = cands.get("legs", [])
    leg_names = [n for n in all_legs if not arch_legs or CATALOG.get("Legs", n).get("LegType") in arch_legs]
    if not leg_names:
        leg_names = list(all_legs)
    if not leg_names or not cands.get("generator") or not cands.get("core"):
        arms_cap = max((CATALOG.get("Arms", a)["ArmsLoadLimit"] for a in cands.get("arms", [])), default=1e9)
        return {"weapon_weight_cap": 1e9, "weapon_en_cap": 1e9, "arms_weight_cap": arms_cap, "min_non_unit_weight": 0.0}

    leg_objs = [CATALOG.get("Legs", n) for n in leg_names]
    min_common_w = 0.0
    min_common_en = 0.0
    for slot, kind in (("head", "Head"), ("core", "Core"), ("arms", "Arms"), ("fcs", "FCS"), ("generator", "Generator")):
        pool = cands.get(slot, [])
        if pool:
            min_common_w += min(CATALOG.get(kind, n).get("Weight", 0.0) for n in pool)
            if kind != "Generator":
                min_common_en += min(CATALOG.get(kind, n).get("ENLoad", 0.0) for n in pool)

    boosters = [b for b in cands.get("booster", []) if b != "(NOTHING)"]
    min_bst_w = min((CATALOG.get("Booster", b).get("Weight", 0.0) for b in boosters), default=0.0)
    min_bst_en = min((CATALOG.get("Booster", b).get("ENLoad", 0.0) for b in boosters), default=0.0)

    max_core_out_adj = max(CATALOG.get("Core", c).get("GeneratorOutputAdj", 100.0) for c in cands["core"])
    max_en_output = max(math.floor(CATALOG.get("Generator", g)["ENOutput"] * 0.01 * max_core_out_adj) for g in cands["generator"])

    def leg_bst_w(l: dict[str, Any]) -> float:
        return 0.0 if l.get("LegType") == "Tank" else min_bst_w

    def leg_bst_en(l: dict[str, Any]) -> float:
        return 0.0 if l.get("LegType") == "Tank" else min_bst_en

    weapon_weight_cap = max(l["LoadLimit"] - leg_bst_w(l) for l in leg_objs) - min_common_w
    weapon_en_cap = max_en_output - min(l["ENLoad"] + leg_bst_en(l) for l in leg_objs) - min_common_en
    arms_weight_cap = max((CATALOG.get("Arms", a)["ArmsLoadLimit"] for a in cands.get("arms", [])), default=1e9)
    min_non_unit_w = min(l["Weight"] + leg_bst_w(l) for l in leg_objs) + min_common_w

    return {
        "weapon_weight_cap": max(0.0, weapon_weight_cap),
        "weapon_en_cap": max(0.0, weapon_en_cap),
        "arms_weight_cap": max(0.0, arms_weight_cap),
        "min_non_unit_weight": min_non_unit_w,
    }


def _generate_weapon_loadouts(
    cands: dict[str, list[str]],
    weights: dict[str, float],
    max_loadouts: int = 24,
    preset_id: str = "pve_mission",
    archetype_id: str | None = None,
    locked: dict[str, str | None] | None = None,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
    swap_style: str = "balanced",
) -> list[tuple[str, str, str, str]]:
    """Beam-search diverse, synergistic 4-weapon loadouts for the target archetype."""
    swap_prof = SWAP_PROFILES.get(swap_style, SWAP_PROFILES["balanced"])
    locked = locked or {}
    arch = ARCHETYPES.get(archetype_id or "", {})
    max_stance = int(arch.get("max_hard_stance", 2))
    locked_stance = sum(
        1 for s in UNIT_SLOTS
        if locked.get(s) and CATALOG.get("Unit", locked[s]).get("_has_hard_stance")
    )
    stance_cap = max(max_stance, locked_stance)
    req_weapons = set((mission or {}).get("required_weapons") or [])
    budget = _estimate_capacity_budget(cands, archetype_id)

    # Reserve Weight / EN / ArmsLoad for locked slots downstream so earlier slots don't starve them
    locked_rem_w = [
        sum(CATALOG.get("Unit", locked[s]).get("Weight", 0.0) for s in UNIT_SLOTS[i + 1 :] if locked.get(s))
        for i in range(len(UNIT_SLOTS))
    ]
    locked_rem_en = [
        sum(CATALOG.get("Unit", locked[s]).get("ENLoad", 0.0) for s in UNIT_SLOTS[i + 1 :] if locked.get(s))
        for i in range(len(UNIT_SLOTS))
    ]
    locked_left_arm_w = CATALOG.get("Unit", locked["leftArm"]).get("Weight", 0.0) if locked.get("leftArm") else 0.0

    def is_arm_only_bay_weapon(name: str) -> bool:
        u = CATALOG.get("Unit", name)
        return name != "(NOTHING)" and bool(u.get("RightArm") or u.get("LeftArm")) and not u.get("_is_melee")

    qs_cache: dict[tuple[str, bool], float] = {}

    def quick_score(name: str, include_pa_bonus: bool = True) -> float:
        key = (name, include_pa_bonus)
        val = qs_cache.get(key)
        if val is None:
            val = _unit_quick_score(
                name, weights, preset_id, archetype_id, mission=mission, use_mission_preset=use_mission_preset, include_pa_bonus=include_pa_bonus
            )
            qs_cache[key] = val
        return val

    ranked: dict[str, list[str]] = {}
    for slot in UNIT_SLOTS:
        pool = list(cands[slot])
        pool.sort(key=lambda n: quick_score(n, True), reverse=True)
        top = pool[:10]
        if len(pool) > 10:
            # Ensure non-PA punishers/stagger weapons also stay visible on shield missions
            non_pa = [
                n for n in sorted(pool, key=lambda n: quick_score(n, False), reverse=True)
                if n not in top
            ][:4]
            top.extend(non_pa)
            light = sorted(pool, key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0) + CATALOG.get("Unit", n).get("ENLoad", 0.0) * 8.0)[:4]
            for n in light:
                if n not in top:
                    top.append(n)
            for req in req_weapons:
                if req in pool and req not in top:
                    top.append(req)
        ranked[slot] = top if top else ["(NOTHING)"]

    terrain_tags = ((mission or {}).get("terrain") or {}).get("tags") or []
    tight_corridor = "tight_corridor" in terrain_tags
    dedicated_back_cnt = {
        bs: sum(
            1 for n in cands[bs]
            if n != "(NOTHING)"
            and not is_arm_only_bay_weapon(n)
            and not CATALOG.get("Unit", n).get("_is_low_pve_utility")
            and not (tight_corridor and CATALOG.get("Unit", n).get("_is_vertical_kinetic"))
        )
        for bs in ("rightBack", "leftBack")
    }

    def eff_pa_bonus(unit: dict[str, Any]) -> float:
        base = _pa_quick_bonus(unit, preset_id, mission, use_mission_preset)
        pa = unit.get("_pa_interference", 0.0)
        if archetype_id == "pulse_breaker" and pa >= 200.0:
            return max(base, 130.0 if pa >= 450.0 else 95.0)
        return base

    # (predicate, min count) the final 4-weapon loadout must satisfy to classify as this archetype;
    # pruned inside the beam so identity-fitting combos are not crowded out by higher-scoring off-archetype ones.
    identity_rule: tuple[Any, int] | None = {
        "missile_kite": (lambda u: bool(u.get("_is_homing")), 2),
        "energy_spec": (lambda u: bool(u.get("_is_en_weapon")), 2),
        "melee_rush": (lambda u: bool(u.get("_is_lunging_melee")), 1),
        "pulse_breaker": (lambda u: u.get("_pa_interference", 0.0) >= 200.0, 1),
    }.get(archetype_id or "")

    def _missile_weight_cap(u: dict[str, Any]) -> float:
        base_w = u["_dps"] + u["_acc_ips"]
        # AURORA reload scales with EN Firearm Spec (VE-20B) + FCS MissileLockCorrection (up to ~1.72x).
        return base_w * (1.75 if u["Name"] == "IA-C01W3: AURORA" else 1.20)

    locked_slots = {s for s in UNIT_SLOTS if locked.get(s)}
    max_missile_weight = max(
        (
            _missile_weight_cap(u)
            for s in UNIT_SLOTS for n in cands[s]
            for u in [CATALOG.get("Unit", n)]
            if u.get("_is_homing")
        ),
        default=0.0,
    )

    unit_cache: dict[str, dict[str, Any]] = {}

    def get_unit(name: str) -> dict[str, Any]:
        u_obj = unit_cache.get(name)
        if u_obj is None:
            u_obj = CATALOG.get("Unit", name)
            unit_cache[name] = u_obj
        return u_obj

    def breaks_identity(combo: tuple[str, ...], name: str, slot_idx: int) -> bool:
        picked_names = [*combo, name]
        picked = [get_unit(n) for n in picked_names]
        # User-locked slots are exempt so an explicit lock can still define the build without exempting unlocked duplicates.
        free = [picked[i] for i in range(len(picked_names)) if UNIT_SLOTS[i] not in locked_slots]
        if archetype_id != "pulse_breaker":
            # classify_archetype checks pulse_breaker first: one >=450 PA weapon or two >=200 PA weapons flips it.
            if any(u.get("_pa_interference", 0.0) >= 450.0 for u in free):
                return True
            if (
                UNIT_SLOTS[slot_idx] not in locked_slots
                and picked[-1].get("_pa_interference", 0.0) >= 200.0
                and sum(1 for u in picked if u.get("_pa_interference", 0.0) >= 200.0) >= 2
            ):
                return True
        if archetype_id in ("mid_kinetic", "tetra_artillery", "missile_kite") and any(u.get("_is_lunging_melee") for u in free):
            # any lunging melee reclassifies these builds as melee_rush
            return True
        if identity_rule is None:
            return False
        pred, need = identity_rule
        if sum(1 for u in picked if pred(u)) + (3 - slot_idx) < need:
            return True
        if archetype_id == "missile_kite":
            # classify_archetype needs missiles to be the single heaviest range band; prune combos where
            # even filling the remaining slots with the strongest missile (with FCS/EN-spec headroom) could not out-weigh the best gun band
            bands = {"missile": 0.0, "close": 0.0, "mid": 0.0, "long": 0.0}
            for u in picked:
                if u["Name"] == "(NOTHING)" or u.get("_is_shield"):
                    continue
                b = u.get("_range_band", "mid")
                if b == "missile":
                    bands["missile"] += _missile_weight_cap(u)
                else:
                    bands["close" if b == "melee" else b] += u["_dps"] + u["_acc_ips"]
            gun_best = max(bands["close"], bands["mid"], bands["long"])
            return bands["missile"] + (3 - slot_idx) * max_missile_weight <= gun_best
        return False

    beam: list[tuple[float, tuple[str, ...]]] = [(0.0, ())]
    beam_width = 40
    for idx, slot in enumerate(UNIT_SLOTS):
        next_beam: list[tuple[float, tuple[str, ...]]] = []
        bay_cap = 2 if dedicated_back_cnt.get(slot, 0) < 2 else 1
        for acc_score, combo in beam:
            cur_stance = sum(1 for n in combo if CATALOG.get("Unit", n).get("_has_hard_stance"))
            cur_lunging = sum(1 for n in combo if CATALOG.get("Unit", n).get("_is_lunging_melee"))
            cur_shotguns = sum(1 for n in combo if CATALOG.get("Unit", n).get("Description") == "Shotgun")
            cur_bay_guns = sum(
                1 for s_i, n in enumerate(combo)
                if UNIT_SLOTS[s_i] in ("rightBack", "leftBack") and is_arm_only_bay_weapon(n)
            )
            cur_pulse = sum(1 for n in combo if CATALOG.get("Unit", n).get("_pa_interference", 0.0) >= 200.0)
            cur_low_ammo = sum(1 for n in combo if CATALOG.get("Unit", n).get("_is_low_ammo"))
            cur_low_volley = sum(1 for n in combo if CATALOG.get("Unit", n).get("_is_low_volley"))
            cur_sustain = sum(1 for n in combo if CATALOG.get("Unit", n).get("_is_sustain_weapon"))
            cur_max_pa_bonus = max(
                (eff_pa_bonus(CATALOG.get("Unit", n)) for n in combo if n != "(NOTHING)"),
                default=0.0,
            )
            cur_w = sum(CATALOG.get("Unit", n).get("Weight", 0.0) for n in combo)
            cur_en = sum(CATALOG.get("Unit", n).get("ENLoad", 0.0) for n in combo)
            cur_arm_w = sum(
                CATALOG.get("Unit", n).get("Weight", 0.0)
                for s_i, n in enumerate(combo)
                if UNIT_SLOTS[s_i] in ("rightArm", "leftArm")
            )

            for name in ranked[slot]:
                if slot == "rightBack" and name != "(NOTHING)" and name == combo[0]:
                    continue
                if slot == "leftBack" and name != "(NOTHING)" and name == combo[1]:
                    continue

                u = CATALOG.get("Unit", name)
                is_locked_slot = slot in locked and locked[slot] == name

                if not is_locked_slot:
                    if cur_w + u.get("Weight", 0.0) + locked_rem_w[idx] > budget["weapon_weight_cap"]:
                        continue
                    if cur_en + u.get("ENLoad", 0.0) + locked_rem_en[idx] > budget["weapon_en_cap"]:
                        continue
                    if slot in ("rightArm", "leftArm"):
                        rem_arm = locked_left_arm_w if slot == "rightArm" else 0.0
                        if cur_arm_w + u.get("Weight", 0.0) + rem_arm > budget["arms_weight_cap"]:
                            continue
                    if u.get("_has_hard_stance") and (cur_stance + 1) > stance_cap:
                        continue
                    if u.get("_is_lunging_melee") and cur_lunging >= 1:
                        prev_names = set(combo)
                        if "VE-67LLA" not in prev_names and name != "VE-67LLA":
                            continue
                    if u.get("Description") == "Shotgun" and cur_shotguns >= 2:
                        continue
                    if slot in ("rightBack", "leftBack") and is_arm_only_bay_weapon(name) and cur_bay_guns >= bay_cap:
                        continue
                    # Pulse breaker wants 1-2 pulse weapons + 2 direct-hit punishers, never 4 bubble guns
                    if archetype_id == "pulse_breaker" and u.get("_pa_interference", 0.0) >= 200.0 and cur_pulse >= 2:
                        continue
                    if breaks_identity(combo, name, idx):
                        continue

                # Score marginal PA bonus only (score_build uses maxPAInterference, not sum)
                s = quick_score(name, False)
                pa_b = eff_pa_bonus(u)
                if pa_b > cur_max_pa_bonus:
                    s += pa_b - cur_max_pa_bonus
                elif (
                    archetype_id == "pulse_breaker"
                    and cur_pulse == 1
                    and u.get("_pa_interference", 0.0) >= 200.0
                    and pa_b > 0.0
                ):
                    # Mirror score_build's 2nd high-PA weapon bonus so beam keeps dual-Pulse combos
                    s += pa_b * 0.45
                elif pa_b > 0.0 and archetype_id != "pulse_breaker":
                    # Avoid crowding both back slots with redundant pulse weapons when 1 already maximizes shield break
                    s -= 15.0
                # Mirror score_build's ammo penalties so beam retains sustain weapons on medium/long missions
                if mission and use_mission_preset and not mission.get("is_arena"):
                    m_sp = mission.get("score_profile") or {}
                    ammo_imp = m_sp.get("ammo_importance")
                    if ammo_imp == "high" or mission.get("length") == "long":
                        if u.get("_is_low_volley") and cur_low_volley >= 2:
                            s -= 45.0
                        elif u.get("_is_low_volley") and cur_low_volley == 1 and (cur_sustain + int(bool(u.get("_is_sustain_weapon")))) < 2:
                            s -= 18.0
                        if idx == len(UNIT_SLOTS) - 1 and cur_sustain == 0 and not u.get("_is_sustain_weapon"):
                            s -= 65.0
                    elif ammo_imp == "medium" and u.get("_is_low_ammo") and cur_low_ammo >= 1:
                        s -= 35.0

                # Mirror score_build's Weapon Bay duty-cycle & cognitive tax so dedicated back weapons stay competitive
                if slot in ("rightBack", "leftBack") and name != "(NOTHING)" and not u.get("_is_shield"):
                    arm_key = "RightArm" if slot == "rightBack" else "LeftArm"
                    arm_name = combo[0] if slot == "rightBack" else combo[1]
                    if arm_name != "(NOTHING)" and u.get(arm_key):
                        arm_u = CATALOG.get("Unit", arm_name)
                        if not arm_u.get("_is_shield"):
                            sim = simulate_weapon_bay_pair(arm_u, u, swap_prof["t_swap"])
                            u_a_eff = sim["u_arm"]
                            u_b_eff = sim["u_back"]
                            if bool(arm_u.get("_is_melee")) != bool(u.get("_is_melee")):
                                d_floor = float(swap_prof["melee_direct_floor"])
                                if arm_u.get("_is_melee"):
                                    u_a_eff = max(u_a_eff, 0.5 * (u_a_eff + d_floor))
                                else:
                                    u_b_eff = max(u_b_eff, 0.5 * (u_b_eff + d_floor))
                            u_avg = 0.5 * (u_a_eff + u_b_eff)
                            s -= max(0.0, 1.0 - u_avg) * 200.0
                            bay_tax = (
                                0.04 * sim["sw_per_sec"]
                                + (0.012 if sim["has_overheat_gun"] else 0.0)
                            ) * float(swap_prof["tax_mult"])
                            if slot == "leftBack" and (
                                combo[0] != "(NOTHING)"
                                and combo[2] != "(NOTHING)"
                                and not CATALOG.get("Unit", combo[0]).get("_is_shield")
                                and not CATALOG.get("Unit", combo[2]).get("_is_shield")
                                and bool(CATALOG.get("Unit", combo[2]).get("RightArm"))
                            ):
                                bay_tax *= 1.35
                            s -= bay_tax * 350.0

                if archetype_id in ("melee_rush", "missile_kite", "mid_kinetic") and name != "(NOTHING)":
                    est_total = cur_w + u.get("Weight", 0.0) + budget["min_non_unit_weight"]
                    if est_total > 75000.0:
                        s -= min(45.0, (est_total - 75000.0) / 300.0)
                if idx >= 1 and name != "(NOTHING)":
                    prev_units = [CATALOG.get("Unit", p) for p in combo if p != "(NOTHING)"]
                    has_high_stagger = any(pu["_acc_ips"] >= 160 for pu in prev_units)
                    if u.get("_is_lunging_melee") and has_high_stagger:
                        s += 45.0
                    elif u["_acc_ips"] >= 160 and any(pu.get("_is_lunging_melee") for pu in prev_units):
                        s += 45.0
                    if u.get("_dh_adj", 100.0) >= 190.0 and has_high_stagger:
                        s += 30.0
                    elif u["_acc_ips"] >= 160 and any(pu.get("_dh_adj", 100.0) >= 190.0 for pu in prev_units):
                        s += 30.0
                    # Akimbo pairs compound stagger cadence; penalize mismatched direct-fire arm guns
                    if slot == "leftArm" and combo:
                        ra_u = CATALOG.get("Unit", combo[0])
                        ra_desc = ra_u.get("Description") or ""
                        la_desc = u.get("Description") or ""
                        if la_desc in AKIMBO_PISTOL_DESCS and ra_desc in AKIMBO_PISTOL_DESCS:
                            s += 30.0
                        elif la_desc in AKIMBO_PAIR_DESCS and la_desc == ra_desc:
                            s += 16.0
                        elif is_arm_range_mismatch(ra_u, u):
                            s -= 14.0
                    if u.get("Description") in _MID_RIFLE_DESCS and any(pu.get("_is_lunging_melee") for pu in prev_units):
                        s += 18.0
                    elif u.get("_is_lunging_melee") and any(pu.get("Description") in _MID_RIFLE_DESCS for pu in prev_units):
                        s += 18.0
                    if not u.get("_is_homing") and not u.get("_is_melee") and u.get("_range", 0.0) > 0:
                        for pu in prev_units:
                            if not pu.get("_is_homing") and not pu.get("_is_melee") and pu.get("_range", 0.0) > 0:
                                if abs(pu["_range"] - u["_range"]) <= 75.0:
                                    s += 12.0

                next_beam.append((acc_score + s, combo + (name,)))
        if not next_beam:
            fb_light = sorted(
                ranked[slot],
                key=lambda n: (CATALOG.get("Unit", n).get("Weight", 0.0), CATALOG.get("Unit", n).get("ENLoad", 0.0)),
            )[:3]
            fb_pool = list(dict.fromkeys(fb_light + ranked[slot][:1]))
            for enforce_stance, enforce_arms in ((True, True), (False, True), (False, False)):
                for acc_score, combo in beam:
                    cur_stance = sum(1 for n in combo if CATALOG.get("Unit", n).get("_has_hard_stance"))
                    cur_arm_w = sum(
                        CATALOG.get("Unit", n).get("Weight", 0.0)
                        for s_i, n in enumerate(combo)
                        if UNIT_SLOTS[s_i] in ("rightArm", "leftArm")
                    )
                    for name in fb_pool:
                        if (slot == "rightBack" and name != "(NOTHING)" and name == combo[0]) or (
                            slot == "leftBack" and name != "(NOTHING)" and name == combo[1]
                        ):
                            continue
                        u = CATALOG.get("Unit", name)
                        is_locked_slot = slot in locked and locked[slot] == name
                        if enforce_stance and not is_locked_slot and u.get("_has_hard_stance") and (cur_stance + 1) > stance_cap:
                            continue
                        if enforce_arms and not is_locked_slot and slot in ("rightArm", "leftArm"):
                            rem_arm = locked_left_arm_w if slot == "rightArm" else 0.0
                            if cur_arm_w + u.get("Weight", 0.0) + rem_arm > budget["arms_weight_cap"]:
                                continue
                        next_beam.append((acc_score + quick_score(name, True), combo + (name,)))
                if next_beam:
                    break
        next_beam.sort(key=lambda x: x[0], reverse=True)
        beam = next_beam[:beam_width]

    def fits_archetype_identity(c4: tuple[str, str, str, str]) -> bool:
        us = [CATALOG.get("Unit", n) for n in c4 if n != "(NOTHING)"]
        if not us:
            return True
        if archetype_id == "missile_kite":
            return sum(1 for u in us if u.get("_is_homing")) >= 2 and (
                locked_stance > 0 or not any(u.get("_has_hard_stance") for u in us)
            )
        if archetype_id == "energy_spec":
            return sum(1 for u in us if u.get("_is_en_weapon")) >= 2
        if archetype_id == "melee_rush":
            return any(u.get("_is_lunging_melee") for u in us)
        if archetype_id == "pulse_breaker":
            return any(u.get("_pa_interference", 0.0) >= 200.0 for u in us)
        return True

    chosen: list[tuple[str, str, str, str]] = []
    seen_set: set[Any] = set()
    has_unit_locks = any(locked.get(s) for s in UNIT_SLOTS)
    for strict in (True, False):
        for _, combo in beam:
            c4 = (combo[0], combo[1], combo[2], combo[3])
            if has_unit_locks:
                sig: Any = c4
            else:
                # Collapse arm/back Weapon Bay swaps and L/R mirrors so loadouts_per_arch covers distinct 4-weapon sets
                sig = _weapon_set_sig({"rightArm": c4[0], "leftArm": c4[1], "rightBack": c4[2], "leftBack": c4[3]})
            if sig in seen_set:
                continue
            if strict and not fits_archetype_identity(c4):
                continue
            if len(chosen) < 3 or all(sum(a != b for a, b in zip(c4, prev)) >= 2 for prev in chosen[:10]):
                chosen.append(c4)
                seen_set.add(sig)
            if len(chosen) >= max_loadouts:
                break
        if len(chosen) >= max_loadouts:
            break

    lightest = (
        min(ranked["rightArm"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
        min(ranked["leftArm"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
        min(ranked["rightBack"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
        min(ranked["leftBack"], key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0)),
    )
    light_sig: Any = (
        lightest
        if has_unit_locks
        else _weapon_set_sig({"rightArm": lightest[0], "leftArm": lightest[1], "rightBack": lightest[2], "leftBack": lightest[3]})
    )
    if not chosen and light_sig not in seen_set and (lightest[0] == "(NOTHING)" or lightest[0] != lightest[2]) and (lightest[1] == "(NOTHING)" or lightest[1] != lightest[3]):
        chosen.append(lightest)
    return chosen


def _detect_lock_boosted_archetypes(locked: dict[str, str | None]) -> list[str]:
    boost: list[str] = []
    locked_units = [CATALOG.get("Unit", locked[s]) for s in UNIT_SLOTS if locked.get(s) and locked[s] != "(NOTHING)"]
    if any(u.get("_is_lunging_melee") for u in locked_units):
        boost.append("melee_rush")
    if any(u.get("_is_en_weapon") for u in locked_units) or (
        locked.get("generator") and CATALOG.get("Generator", locked["generator"]).get("EnergyFirearmSpec", 100) >= 120
    ):
        boost.append("energy_spec")
    if any(u.get("_pa_interference", 0.0) >= 200.0 for u in locked_units):
        boost.append("pulse_breaker")
    if sum(1 for u in locked_units if u.get("_has_hard_stance")) >= 2:
        boost.extend(["tetra_artillery", "tank_juggernaut"])
    if sum(1 for u in locked_units if u.get("_is_homing")) >= 2:
        boost.append("missile_kite")
    if locked.get("legs"):
        lt = CATALOG.get("Legs", locked["legs"]).get("LegType")
        if lt == "Tank":
            boost.append("tank_juggernaut")
        elif lt == "Tetrapod":
            boost.append("tetra_artillery")
        elif lt == "Reverse-Joint":
            boost.extend(["missile_kite", "melee_rush"])
    return boost


def _select_active_archetypes(
    cands: dict[str, list[str]],
    preset_id: str,
    locked: dict[str, str | None],
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
) -> list[str]:
    """Infer the best PvE archetypes from inventory, leg filter, locks, preset, and mission."""
    avail_leg_types = {CATALOG.get("Legs", n).get("LegType") for n in cands["legs"]}
    # Count dual-wieldable copies across left/right sides without double-counting Weapon Bay mirrors
    right_names = (set(cands["rightArm"]) | set(cands["rightBack"])) - {"(NOTHING)"}
    left_names = (set(cands["leftArm"]) | set(cands["leftBack"])) - {"(NOTHING)"}
    all_units = [CATALOG.get("Unit", n) for n in right_names] + [CATALOG.get("Unit", n) for n in left_names]

    has_lunging_melee = any(u.get("_is_lunging_melee") for u in all_units)
    has_en_firearms = sum(1 for u in all_units if u.get("_is_en_weapon")) >= 2 and any(
        CATALOG.get("Generator", g).get("EnergyFirearmSpec", 100) >= 120 for g in cands["generator"]
    )
    has_pa_weapons = any(u.get("_pa_interference", 0.0) >= 200.0 for u in all_units)
    has_stance_weapons = sum(1 for u in all_units if u.get("_has_hard_stance") or u.get("_has_charge_stance")) >= 2
    has_homing = sum(1 for u in all_units if u.get("_is_homing")) >= 2

    # Base priority per mission or preset
    if mission and use_mission_preset:
        pref = list(mission.get("preferred_archetypes") or [])
        fallback_order = ["melee_rush", "mid_kinetic", "energy_spec", "tetra_artillery", "missile_kite", "tank_juggernaut", "pulse_breaker"]
        order = pref + [a for a in fallback_order if a not in pref]
    elif preset_id == "pve_tank":
        order = ["tank_juggernaut", "tetra_artillery", "energy_spec", "mid_kinetic"]
    elif preset_id == "pve_shield":
        order = ["pulse_breaker", "melee_rush", "energy_spec", "mid_kinetic", "tank_juggernaut"]
    elif preset_id == "pve_mission":
        order = ["mid_kinetic", "energy_spec", "missile_kite", "tetra_artillery", "melee_rush", "tank_juggernaut"]
    elif preset_id == "pve_boss":
        order = ["melee_rush", "mid_kinetic", "energy_spec", "tetra_artillery", "missile_kite", "tank_juggernaut"]
    else:  # pve_auto
        order = ["melee_rush", "mid_kinetic", "energy_spec", "tetra_artillery", "missile_kite", "tank_juggernaut", "pulse_breaker"]

    boost = _detect_lock_boosted_archetypes(locked)

    merged = []
    for a in boost + order:
        if a not in merged:
            merged.append(a)

    active: list[str] = []
    for aid in merged:
        spec = ARCHETYPES[aid]
        if not (avail_leg_types & spec["leg_types"]):
            continue
        if aid == "melee_rush" and not has_lunging_melee:
            continue
        if aid == "energy_spec" and not has_en_firearms and "energy_spec" not in boost:
            continue
        if aid == "pulse_breaker" and not has_pa_weapons and preset_id != "pve_shield" and "pulse_breaker" not in boost:
            continue
        if aid == "tetra_artillery" and not has_stance_weapons and "tetra_artillery" not in boost:
            continue
        if aid == "missile_kite" and not has_homing and "missile_kite" not in boost:
            continue
        active.append(aid)

    if not active:
        # Guaranteed fallback compatible with whatever legs are allowed
        for aid, spec in ARCHETYPES.items():
            if avail_leg_types & spec["leg_types"]:
                active.append(aid)
                break
        if not active:
            active = ["mid_kinetic"]
    return active[:6]


def _weapon_profile(weapons: tuple[str, str, str, str]) -> dict[str, Any]:
    units = [CATALOG.get("Unit", n) for n in weapons]
    off = [u for u in units if u["Name"] != "(NOTHING)" and not u.get("_is_shield")]
    total_dps = sum(u["_dps"] for u in off)
    en_dps = sum(u["_dps"] for u in off if u.get("_is_en_weapon"))
    melee_dps = sum(u["_dps"] for u in off if u.get("_is_melee"))
    firearm_dps = sum(u["_dps"] for u in off if not u.get("_is_melee") and not u.get("_is_homing"))
    lunging_melee = sum(1 for u in off if u.get("_is_lunging_melee"))
    homing_cnt = sum(1 for u in off if u.get("_is_homing"))
    recoil_load = sum(u.get("_recoil_load", 0.0) for u in off)
    has_shao_wei = any(u["Name"] == "DF-GA-09 SHAO-WEI" for u in off)
    w_close = sum(u["_dps"] + u["_acc_ips"] for u in off if u.get("_range_band") in ("close", "melee"))
    w_mid = sum(u["_dps"] + u["_acc_ips"] for u in off if u.get("_range_band") == "mid")
    w_long = sum(u["_dps"] + u["_acc_ips"] for u in off if u.get("_range_band") == "long")
    w_msl = sum(u["_dps"] + u["_acc_ips"] for u in off if u.get("_range_band") == "missile")
    return {
        "arms_load": units[0].get("Weight", 0.0) + units[1].get("Weight", 0.0),
        "total_weapon_weight": sum(u.get("Weight", 0.0) for u in units),
        "en_ratio": (en_dps / total_dps) if total_dps > 0 else 0.0,
        "melee_dps": melee_dps,
        "firearm_dps": firearm_dps,
        "lunging_melee": lunging_melee,
        "homing_cnt": homing_cnt,
        "recoil_load": recoil_load,
        "has_shao_wei": has_shao_wei,
        "w_close": w_close,
        "w_mid": w_mid,
        "w_long": w_long,
        "w_msl": w_msl,
        "pure_missile_or_flame": all(
            u.get("_is_homing") or u.get("Description") in NON_TRACKING_DESCS or u.get("Description") in ORBIT_DESCS
            for u in off
        ) if off else False,
    }


def _select_frame_inner_for_weapons(
    cands: dict[str, list[str]],
    wp: dict[str, Any],
    archetype_id: str,
    weights: dict[str, float],
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
) -> dict[str, list[str]]:
    """Select synergy-matched Frame + Inner candidates for a specific 4-weapon loadout."""
    infinite_en = bool((mission or {}).get("infinite_en"))
    stealth_mode = bool((mission or {}).get("stealth_enemies"))
    aerial_mode = bool(
        mission
        and use_mission_preset
        and (
            is_aerial_mission(mission)
            or float((mission.get("score_profile") or {}).get("vertical_bonus", 0.0)) >= 0.05
        )
    )
    arch_legs = ARCHETYPES[archetype_id]["leg_types"]
    leg_pool = [n for n in cands["legs"] if CATALOG.get("Legs", n).get("LegType") in arch_legs]
    if not leg_pool:
        leg_pool = list(cands["legs"])

    def leg_key(n: str) -> float:
        l = CATALOG.get("Legs", n)
        sc = (
            weights["ap"] * l["AP"] / 5000.0
            + weights["stability"] * l["AttitudeStability"] / 1000.0
            + weights["speed"] * (l.get("BaseHoverSpeed") or l.get("HighSpeedPerf") or 300) / 350.0
        )
        if wp["lunging_melee"] >= 1 and l.get("LegType") == "Tank":
            sc -= 200.0
        if archetype_id in ("melee_rush", "missile_kite", "mid_kinetic") or wp["lunging_melee"] >= 1:
            # Bias agile / lunging-melee archetypes toward Midweight/Lightweight legs able to stay <75k
            if l["Weight"] > 23500:
                sc -= 90.0
            elif l["LoadLimit"] >= wp["total_weapon_weight"] + 34000:
                sc += 65.0
        return sc

    leg_pool_sorted = sorted(leg_pool, key=leg_key, reverse=True)
    legs_picked = leg_pool_sorted[:3]
    for extra in (
        sorted(leg_pool, key=lambda n: CATALOG.get("Legs", n)["LoadLimit"], reverse=True)[:1]
        + sorted(leg_pool, key=lambda n: CATALOG.get("Legs", n)["Weight"])[:1]
        + leg_pool_sorted[3:]
    ):
        if len(legs_picked) >= 5:
            break
        if extra not in legs_picked:
            legs_picked.append(extra)

    # Arms: match MeleeSpec vs FirearmSpec+RecoilControl vs pure AP
    feasible_arms = [a for a in cands["arms"] if CATALOG.get("Arms", a)["ArmsLoadLimit"] >= wp["arms_load"]]
    if not feasible_arms:
        return {"legs": []}

    def arm_key(n: str) -> float:
        a = CATALOG.get("Arms", n)
        if wp["pure_missile_or_flame"]:
            return weights["ap"] * a["AP"] / 2500.0 - weights["speed"] * a["Weight"] / 15000.0
        if wp["lunging_melee"] >= 1 and (archetype_id == "melee_rush" or wp["firearm_dps"] < wp["melee_dps"] * 1.15):
            fire_w = 0.35 if wp["w_close"] > wp["w_mid"] else 0.85
            return a["MeleeSpecialization"] * 1.35 + a["FirearmSpecialization"] * fire_w + a["AP"] / 180.0
        if wp["lunging_melee"] >= 1:
            return a["FirearmSpecialization"] * 1.15 + a["MeleeSpecialization"] * 0.75 + a["RecoilControl"] * 0.3 + a["AP"] / 250.0
        recoil_bonus = 0.0 if wp.get("has_shao_wei") else a["RecoilControl"] * (0.7 if wp["recoil_load"] > 120 else 0.2)
        return a["FirearmSpecialization"] * 1.35 + recoil_bonus + weights["ap"] * a["AP"] / 3000.0

    arms_picked = sorted(feasible_arms, key=arm_key, reverse=True)[:5]
    for extra in (
        sorted(feasible_arms, key=lambda n: CATALOG.get("Arms", n)["Weight"])[:2]
        + sorted(feasible_arms, key=lambda n: CATALOG.get("Arms", n)["ArmsLoadLimit"], reverse=True)[:2]
    ):
        if extra not in arms_picked:
            arms_picked.append(extra)

    # FCS: match range weights of the actual 4 weapons (don't let homing missiles drown out direct-fire guns)
    has_direct = (wp["w_close"] + wp["w_mid"] + wp["w_long"]) > 0
    msl_scale = 0.4 if (has_direct and archetype_id != "missile_kite") else 1.0
    w_msl_eff = wp["w_msl"] * msl_scale
    tot_r = max(1.0, wp["w_close"] + wp["w_mid"] + wp["w_long"] + w_msl_eff)
    fc, fm, fl, fmsl = wp["w_close"] / tot_r, wp["w_mid"] / tot_r, wp["w_long"] / tot_r, w_msl_eff / tot_r
    # Slow tanks facing aerial bosses get pushed into close range (<130m); keep hybrid FCS like TALBOT competitive
    if aerial_mode and archetype_id == "tank_juggernaut" and fc < 0.40:
        rem = fm + fl + fmsl
        if rem > 0.0:
            scale = (1.0 - 0.40) / rem
            fm, fl, fmsl = fm * scale, fl * scale, fmsl * scale
        fc = 0.40

    def fcs_key(n: str) -> float:
        f = CATALOG.get("FCS", n)
        return (
            fc * f["CloseRangeAssist"]
            + fm * f["MediumRangeAssist"]
            + fl * f["LongRangeAssist"]
            + fmsl * (0.75 * f["MissileLockCorrection"] + 0.25 * f["MultiLockCorrection"])
        )

    fcs_picked = sorted(cands["fcs"], key=fcs_key, reverse=True)[:4]
    low_en_fcs = min(cands["fcs"], key=lambda n: CATALOG.get("FCS", n)["ENLoad"])
    if low_en_fcs not in fcs_picked:
        fcs_picked.append(low_en_fcs)

    # Generator: Energy Spec vs Combustion vs Coral + highest ENOutput for feasibility
    def gen_key(n: str) -> float:
        g = CATALOG.get("Generator", n)
        if infinite_en:
            base = g["ENOutput"] / 6000.0 - g["Weight"] / 8000.0
            if wp["en_ratio"] >= 0.35:
                base += max(0.0, (g["EnergyFirearmSpec"] - 100.0) / 18.0)
            return base
        base = g["ENOutput"] / 4000.0 + g["ENCapacity"] / 3500.0 + g["ENRecharge"] / 1200.0
        if wp["en_ratio"] >= 0.35:
            base += max(0.0, (g["EnergyFirearmSpec"] - 100.0) / 18.0)
        if archetype_id in ("melee_rush", "missile_kite") and g.get("GeneratorType") == "Internal combustion":
            base += 0.9
        if archetype_id == "tetra_artillery" and g.get("GeneratorType") == "Coral":
            base += 0.6
        return base

    if infinite_en:
        gens_picked = sorted(cands["generator"], key=gen_key, reverse=True)[:4]
        extras = (
            sorted(cands["generator"], key=lambda n: CATALOG.get("Generator", n)["ENOutput"], reverse=True)[:2]
            + sorted(cands["generator"], key=lambda n: CATALOG.get("Generator", n)["Weight"])[:2]
        )
        if wp["en_ratio"] >= 0.15:
            extras += sorted(cands["generator"], key=lambda n: CATALOG.get("Generator", n).get("EnergyFirearmSpec", 100), reverse=True)[:1]
        for extra in extras:
            if extra not in gens_picked:
                gens_picked.append(extra)
    else:
        gens_picked = sorted(cands["generator"], key=gen_key, reverse=True)[:5]
        for extra in (
            sorted(cands["generator"], key=lambda n: CATALOG.get("Generator", n)["ENOutput"], reverse=True)[:2]
            + sorted(cands["generator"], key=lambda n: CATALOG.get("Generator", n)["Weight"])[:1]
            + sorted(cands["generator"], key=lambda n: CATALOG.get("Generator", n)["ENOutput"] / max(1.0, CATALOG.get("Generator", n)["Weight"]), reverse=True)[:1]
        ):
            if extra not in gens_picked:
                gens_picked.append(extra)

    # Core: always retain OutputAdj leaders (for VE-20B/C), AP & light (+ SupplyAdj / BoosterEff when EN matters)
    cores_pool = cands["core"]
    cores_picked: list[str] = []
    if infinite_en:
        core_specs = (
            (lambda n: CATALOG.get("Core", n)["GeneratorOutputAdj"], 2),
            (lambda n: CATALOG.get("Core", n)["AP"] + CATALOG.get("Core", n)["AttitudeStability"] * 2.0, 3),
        )
        for key_fn, limit in core_specs:
            for n in sorted(cores_pool, key=key_fn, reverse=True)[:limit]:
                if n not in cores_picked:
                    cores_picked.append(n)
        for n in sorted(cores_pool, key=lambda n: CATALOG.get("Core", n)["Weight"])[:3]:
            if n not in cores_picked:
                cores_picked.append(n)
    else:
        for key_fn in (
            lambda n: CATALOG.get("Core", n)["GeneratorOutputAdj"],
            lambda n: CATALOG.get("Core", n)["GeneratorSupplyAdj"],
            lambda n: CATALOG.get("Core", n)["BoosterEfficiencyAdj"],
            lambda n: CATALOG.get("Core", n)["AP"] + CATALOG.get("Core", n)["AttitudeStability"] * 2.0,
        ):
            for n in sorted(cores_pool, key=key_fn, reverse=True)[:2]:
                if n not in cores_picked:
                    cores_picked.append(n)
        for n in sorted(cores_pool, key=lambda n: CATALOG.get("Core", n)["Weight"])[:2]:
            if n not in cores_picked:
                cores_picked.append(n)

    # Booster: MeleeThrust vs Hover QBDuration vs ABThrust vs QB/Thrust
    bst_pool = cands["booster"]
    if len(bst_pool) <= 6:
        boosters_picked = list(bst_pool)
    else:
        def bst_key(n: str) -> float:
            if n == "(NOTHING)":
                return -1e6
            b = CATALOG.get("Booster", n)
            if wp["lunging_melee"] >= 1:
                return b["MeleeAttackThrust"] / 2500.0 + b["Thrust"] / 3000.0 - b["QBReloadTime"]
            if archetype_id == "tetra_artillery":
                return b["QBJetDuration"] * 6.0 + b["QBThrust"] / 5000.0 + b["ABThrust"] / 4000.0
            if archetype_id == "missile_kite":
                return b["Thrust"] / 1500.0 + b["ABThrust"] / 2500.0 + b["QBThrust"] / 5000.0 - b["QBReloadTime"]
            return b["Thrust"] / 1500.0 + b["QBThrust"] / 5000.0 - b["QBReloadTime"] * 2.0

        boosters_picked = sorted(bst_pool, key=bst_key, reverse=True)[:5]
        low_en_b = min(bst_pool, key=lambda n: CATALOG.get("Booster", n).get("ENLoad", 0.0))
        if low_en_b not in boosters_picked:
            boosters_picked.append(low_en_b)
        real_bst = [b for b in bst_pool if b != "(NOTHING)"]
        if infinite_en and real_bst:
            fast_qb_b = min(real_bst, key=lambda n: float(CATALOG.get("Booster", n).get("QBReloadTime") or 99.0))
            if fast_qb_b not in boosters_picked:
                boosters_picked.append(fast_qb_b)
        if aerial_mode and real_bst:
            for up_b in sorted(real_bst, key=lambda n: float(CATALOG.get("Booster", n).get("UpwardThrust") or 0.0), reverse=True)[:2]:
                if up_b not in boosters_picked:
                    boosters_picked.append(up_b)
        is_speed_mission = bool(
            mission
            and use_mission_preset
            and (mission.get("length") == "long" or mission.get("preset_base") == "pve_boss")
        )
        if is_speed_mission and real_bst:
            for ab_b in sorted(
                real_bst,
                key=lambda n: float(CATALOG.get("Booster", n).get("ABThrust") or 0.0),
                reverse=True,
            )[:2]:
                if ab_b not in boosters_picked:
                    boosters_picked.append(ab_b)
        if wp["lunging_melee"] >= 1 and real_bst:
            kikaku_b = max(
                real_bst,
                key=lambda n: float(CATALOG.get("Booster", n).get("MeleeAttackThrust") or 0.0),
            )
            if kikaku_b not in boosters_picked:
                boosters_picked.append(kikaku_b)

    # Head: balanced AP, Stability, lightweight (+ fast scan on stealth missions)
    heads_pool = cands["head"]
    heads_picked = sorted(
        heads_pool,
        key=lambda n: weights["ap"] * CATALOG.get("Head", n)["AP"] / 1500.0 + weights["stability"] * CATALOG.get("Head", n)["AttitudeStability"] / 500.0,
        reverse=True,
    )[:4]
    light_h = min(heads_pool, key=lambda n: CATALOG.get("Head", n)["Weight"])
    if light_h not in heads_picked:
        heads_picked.append(light_h)
    if stealth_mode:
        scan_heads = [h for h in heads_pool if float(CATALOG.get("Head", h).get("ScanStandbyTime") or 0.0) > 0.0]
        for sh in sorted(
            scan_heads,
            key=lambda h: (float(CATALOG.get("Head", h)["ScanStandbyTime"]), -float(CATALOG.get("Head", h).get("ScanDistance") or 0.0)),
        )[:2]:
            if sh not in heads_picked:
                heads_picked.append(sh)

    return {
        "legs": legs_picked,
        "arms": arms_picked,
        "fcs": fcs_picked,
        "generator": gens_picked,
        "core": cores_picked,
        "booster": boosters_picked,
        "head": heads_picked,
    }


def _matching_core_for_gen(gen_name: str, cores: list[str], infinite_en: bool = False) -> str:
    g = CATALOG.get("Generator", gen_name)
    if infinite_en:
        if g.get("EnergyFirearmSpec", 100) >= 120:
            return max(cores, key=lambda c: CATALOG.get("Core", c)["GeneratorOutputAdj"])
        return max(cores, key=lambda c: CATALOG.get("Core", c)["AP"] + CATALOG.get("Core", c)["AttitudeStability"] * 2.0)
    if g.get("GeneratorType") == "Coral":
        return max(cores, key=lambda c: CATALOG.get("Core", c)["GeneratorSupplyAdj"])
    if g.get("EnergyFirearmSpec", 100) >= 120:
        return max(cores, key=lambda c: CATALOG.get("Core", c)["GeneratorOutputAdj"])
    return cores[0]


def _canonicalize_bay_arms(
    weapons: tuple[str, str, str, str],
    locked: dict[str, str | None] | None,
    weapon_bay: bool,
) -> tuple[str, str, str, str]:
    """Place the lighter weapon in the arm slot when Weapon Bay allows swapping an unlocked pair."""
    if not weapon_bay:
        return weapons
    locked = locked or {}
    w = list(weapons)
    for arm_i, back_i, arm_s, back_s in ((0, 2, "rightArm", "rightBack"), (1, 3, "leftArm", "leftBack")):
        if locked.get(arm_s) or locked.get(back_s):
            continue
        arm_u = CATALOG.get("Unit", w[arm_i])
        back_u = CATALOG.get("Unit", w[back_i])
        if back_u["Name"] != "(NOTHING)" and back_u.get("Weight", 0.0) < arm_u.get("Weight", 0.0):
            if CATALOG.can_fit_slot(back_u, arm_s, weapon_bay=True) and CATALOG.can_fit_slot(arm_u, back_s, weapon_bay=True):
                w[arm_i], w[back_i] = w[back_i], w[arm_i]
    return (w[0], w[1], w[2], w[3])


def _recover_valid_seed(
    weapons: tuple[str, str, str, str],
    leg: str,
    b_list: list[str],
    sel: dict[str, list[str]],
    cg_seeds: list[tuple[str, str]],
    exp_name: str,
    heads_light: list[str],
    arms_light: list[str],
    cores_out: list[str],
    cores_light: list[str],
    gens_out: list[str],
    eval_build: Any,
) -> tuple[float, dict[str, str | None], dict[str, Any]] | None:
    """Find the first feasible frame/inner seed when default seeds are overburdened or short on EN."""
    b_low_en = min(b_list, key=lambda b: (CATALOG.get("Booster", b).get("ENLoad", 0.0), CATALOG.get("Booster", b).get("Weight", 0.0)))
    f_low_en = min(sel["fcs"], key=lambda f: (CATALOG.get("FCS", f).get("ENLoad", 0.0), CATALOG.get("FCS", f).get("Weight", 0.0)))
    h_low_en = min(sel["head"], key=lambda h: (CATALOG.get("Head", h).get("ENLoad", 0.0), CATALOG.get("Head", h).get("Weight", 0.0)))
    a_low_en = min(sel["arms"], key=lambda a: (CATALOG.get("Arms", a).get("ENLoad", 0.0), CATALOG.get("Arms", a).get("Weight", 0.0)))
    b_tries = list(dict.fromkeys((b_list[0], b_low_en)))
    f_tries = list(dict.fromkeys((sel["fcs"][0], f_low_en)))
    h_tries = list(dict.fromkeys((heads_light[0], h_low_en)))
    a_tries = list(dict.fromkeys((sel["arms"][0], arms_light[0], a_low_en)))
    rec_seed: dict[str, str | None] = {
        "rightArm": weapons[0],
        "leftArm": weapons[1],
        "rightBack": weapons[2],
        "leftBack": weapons[3],
        "head": h_tries[0],
        "core": cores_out[0],
        "arms": sel["arms"][0],
        "legs": leg,
        "booster": b_list[0],
        "fcs": sel["fcs"][0],
        "generator": gens_out[0],
        "expansion": exp_name,
    }
    for g_try in dict.fromkeys([cg_seeds[0][1]] + gens_out):
        for c_try in dict.fromkeys([cg_seeds[0][0], cores_out[0]] + cores_light[:2]):
            for a_try in a_tries:
                for h_try in h_tries:
                    for b_try in b_tries:
                        for f_try in f_tries:
                            rec_seed["generator"] = g_try
                            rec_seed["core"] = c_try
                            rec_seed["arms"] = a_try
                            rec_seed["head"] = h_try
                            rec_seed["booster"] = b_try
                            rec_seed["fcs"] = f_try
                            ev = eval_build(rec_seed)
                            if ev is not None and ev[1]["valid"]:
                                return (ev[0], rec_seed, ev[1])
    return None


def _optimize_frame_for_weapons(
    weapons: tuple[str, str, str, str],
    cands: dict[str, list[str]],
    exp_name: str,
    weights: dict[str, float],
    preset_id: str,
    os_tuning: dict[str, Any],
    archetype_id: str | None = None,
    max_results: int = 2,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
    locked: dict[str, str | None] | None = None,
    swap_style: str = "balanced",
    archetype_filter: str | None = None,
) -> list[tuple[float, dict[str, str | None], dict[str, Any], str | None]]:
    """Multi-seed coordinate-ascent optimizer pairing Generator+Core+Booster+FCS to the weapons."""
    os_t = normalize_os_tuning(os_tuning)
    weapons = _canonicalize_bay_arms(weapons, locked, os_t["weapon_bay"] and swap_style != "no_swap")
    wp = _weapon_profile(weapons)
    arch = archetype_id or "mid_kinetic"
    infinite_en = bool((mission or {}).get("infinite_en"))
    sel = _select_frame_inner_for_weapons(cands, wp, arch, weights, mission=mission, use_mission_preset=use_mission_preset)
    if not sel["legs"]:
        return []

    results: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]] = []
    seen_local: set[tuple[Any, ...]] = set()

    arms_light = sorted(sel["arms"], key=lambda a: CATALOG.get("Arms", a)["Weight"])
    heads_light = sorted(sel["head"], key=lambda h: CATALOG.get("Head", h)["Weight"])
    cores_out = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["GeneratorOutputAdj"], reverse=True)
    cores_sup = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["GeneratorSupplyAdj"], reverse=True)
    cores_light = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["Weight"])
    cores_eff = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["BoosterEfficiencyAdj"], reverse=True)
    cores_ap = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["AP"] + CATALOG.get("Core", c)["AttitudeStability"] * 2.0, reverse=True)
    gens_out = sorted(sel["generator"], key=lambda g: CATALOG.get("Generator", g)["ENOutput"], reverse=True)
    gens_light = sorted(sel["generator"], key=lambda g: CATALOG.get("Generator", g)["Weight"])
    coral_gens = [g for g in sel["generator"] if CATALOG.get("Generator", g).get("GeneratorType") == "Coral"]
    best_en_spec_gen = max(sel["generator"], key=lambda g: CATALOG.get("Generator", g).get("EnergyFirearmSpec", 100))

    # Build up to 6 unique synergistic (core, generator) seed pairs
    raw_cg_seeds: list[tuple[str, str]] = [
        (_matching_core_for_gen(g, sel["core"], infinite_en=infinite_en), g) for g in sel["generator"][:3]
    ]
    raw_cg_seeds.append((cores_out[0], gens_out[0]))
    if wp["en_ratio"] >= 0.35:
        raw_cg_seeds.append((cores_out[0], best_en_spec_gen))
    if infinite_en:
        raw_cg_seeds.append((cores_ap[0], gens_light[0]))
        raw_cg_seeds.append((cores_light[0], gens_light[0]))
    elif coral_gens:
        raw_cg_seeds.append((cores_sup[0], coral_gens[0]))
    cg_seeds = list(dict.fromkeys(raw_cg_seeds))[:6]

    eval_cache: dict[tuple[str | None, ...], tuple[float, dict[str, Any]]] = {}

    def eval_build(cand_build: dict[str, str | None]) -> tuple[float, dict[str, Any]] | None:
        key = (
            cand_build.get("legs"),
            cand_build.get("arms"),
            cand_build.get("head"),
            cand_build.get("booster"),
            cand_build.get("fcs"),
            cand_build.get("core"),
            cand_build.get("generator"),
        )
        if key in eval_cache:
            return eval_cache[key]
        try:
            st = compute_ac_stats(cand_build, os_t, _pre_normalized_os=True, _skip_warnings=True, swap_style=swap_style)
        except ValueError:
            return None
        if not st["valid"]:
            sc = -1e9
        else:
            real_arch = classify_archetype(st)
            sc = score_build(
                st,
                weights,
                preset_id,
                real_arch,
                mission=mission,
                use_mission_preset=use_mission_preset,
            )
            if archetype_filter and real_arch != archetype_filter:
                sc -= 1e6
        eval_cache[key] = (sc, st)
        return sc, st

    for leg in sel["legs"][:5]:
        leg_obj = CATALOG.get("Legs", leg)
        is_tank = leg_obj.get("LegType") == "Tank"
        b_list = ["(NOTHING)"] if is_tank else [b for b in sel["booster"] if b != "(NOTHING)"]
        if not b_list:
            continue

        valid_seeds: list[tuple[float, dict[str, str | None], dict[str, Any]]] = []
        for seed_core, gen_seed in cg_seeds:
            seed: dict[str, str | None] = {
                "rightArm": weapons[0],
                "leftArm": weapons[1],
                "rightBack": weapons[2],
                "leftBack": weapons[3],
                "head": sel["head"][0],
                "core": seed_core,
                "arms": sel["arms"][0],
                "legs": leg,
                "booster": b_list[0],
                "fcs": sel["fcs"][0],
                "generator": gen_seed,
                "expansion": exp_name,
            }
            ev = eval_build(seed)
            if ev is not None and ev[1]["valid"]:
                valid_seeds.append((ev[0], seed, ev[1]))

        if not valid_seeds:
            recovered = _recover_valid_seed(
                weapons, leg, b_list, sel, cg_seeds, exp_name,
                heads_light, arms_light, cores_out, cores_light, gens_out, eval_build,
            )
            if recovered is None:
                continue
            valid_seeds.append(recovered)

        valid_seeds.sort(key=lambda x: x[0], reverse=True)
        opt_slots: list[tuple[str, list[str]]] = [
            ("arms", sel["arms"]),
            ("fcs", sel["fcs"]),
            ("core", sel["core"]),
            ("generator", sel["generator"]),
            ("head", sel["head"]),
        ]
        if not is_tank:
            opt_slots.append(("booster", b_list))

        for cur_score, seed, cur_stats in valid_seeds[:2]:
            cur = dict(seed)
            for pass_idx in range(2):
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
                        ev = eval_build(cur)
                        if ev is not None and ev[1]["valid"] and ev[0] > best_sc:
                            best_sc, best_st = ev
                            best_part = cand
                    cur[slot] = best_part
                    if best_sc > cur_score:
                        cur_score = best_sc
                        cur_stats = best_st
                        improved = True

                # Joint (core, generator) scan after pass 0 across diverse cores & generators
                if pass_idx == 0 and len(sel["core"]) >= 2 and len(sel["generator"]) >= 2:
                    best_pair = (cur["core"], cur["generator"])
                    best_sc = cur_score
                    best_st = cur_stats
                    orig_c, orig_g = best_pair
                    pair_cores = list(dict.fromkeys(
                        (cores_out[:2] + cores_ap[:2] + cores_light[:2])
                        if infinite_en
                        else (cores_out[:2] + cores_sup[:1] + cores_light[:1] + cores_eff[:1] + cores_ap[:1])
                    ))[:6]
                    pair_gens = list(dict.fromkeys(sel["generator"][:3] + gens_out[:2] + gens_light[:1]))[:6]
                    for c_try in pair_cores:
                        for g_try in pair_gens:
                            if (c_try, g_try) == (orig_c, orig_g):
                                continue
                            cur["core"] = c_try
                            cur["generator"] = g_try
                            ev = eval_build(cur)
                            if ev is not None and ev[1]["valid"] and ev[0] > best_sc:
                                best_sc, best_st = ev
                                best_pair = (c_try, g_try)
                    cur["core"], cur["generator"] = best_pair
                    if best_sc > cur_score:
                        cur_score = best_sc
                        cur_stats = best_st
                        improved = True

                if not improved:
                    break

            if archetype_filter and classify_archetype(cur_stats) != archetype_filter:
                continue
            sig = _build_signature(cur)
            if sig not in seen_local:
                seen_local.add(sig)
                results.append((cur_score, cur, cur_stats, archetype_id))

    results.sort(key=lambda x: x[0], reverse=True)
    return results[:max_results]


def _weapon_set_sig(b: dict[str, str | None]) -> tuple[tuple[str, str], tuple[str, str]]:
    """Canonical weapon signature ignoring arm/back swaps and pure L/R mirror swaps."""
    side_r = tuple(sorted((b.get("rightArm") or "(NOTHING)", b.get("rightBack") or "(NOTHING)")))
    side_l = tuple(sorted((b.get("leftArm") or "(NOTHING)", b.get("leftBack") or "(NOTHING)")))
    return (side_r, side_l) if side_r <= side_l else (side_l, side_r)


def _build_signature(b: dict[str, str | None]) -> tuple[Any, ...]:
    """Treat swapped R-Arm/R-Back, L-Arm/L-Back, and pure L/R mirror pairs as identical weapons."""
    return (
        *_weapon_set_sig(b),
        *(b.get(s) for s in FRAME_SLOTS + INNER_SLOTS),
    )


def _build_diff_count(a: dict[str, str | None], b: dict[str, str | None]) -> int:
    """Count meaningful part differences ignoring weapon-bay arm/back swaps and pure L/R mirrors."""
    a_r = {a.get("rightArm") or "(NOTHING)", a.get("rightBack") or "(NOTHING)"}
    b_r = {b.get("rightArm") or "(NOTHING)", b.get("rightBack") or "(NOTHING)"}
    a_l = {a.get("leftArm") or "(NOTHING)", a.get("leftBack") or "(NOTHING)"}
    b_l = {b.get("leftArm") or "(NOTHING)", b.get("leftBack") or "(NOTHING)"}
    diff_direct = (len(a_r ^ b_r) + 1) // 2 + (len(a_l ^ b_l) + 1) // 2
    diff_mirror = (len(a_r ^ b_l) + 1) // 2 + (len(a_l ^ b_r) + 1) // 2
    diff = min(diff_direct, diff_mirror)
    diff += sum(a.get(s) != b.get(s) for s in FRAME_SLOTS + INNER_SLOTS)
    return diff


def _select_diverse(
    pool: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]],
    top_k: int = 5,
    prefer_archetype_spread: bool = True,
) -> list[tuple[float, dict[str, str | None], dict[str, Any], str | None]]:
    """Select top_k genuinely distinct builds across archetypes & weapon sets, sorted by score descending."""
    pool.sort(key=lambda x: x[0], reverse=True)
    chosen: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]] = []
    seen_sigs: set[tuple[Any, ...]] = set()
    used_archs: set[str] = set()
    used_weapons: set[tuple[tuple[str, str], tuple[str, str]]] = set()

    if prefer_archetype_spread and pool:
        top_score = pool[0][0]
        floor = top_score * 0.78 if top_score >= 0 else top_score * 1.22
        # First take the strongest representative from each distinct archetype & weapon set
        for require_new_weapons in (True, False):
            for item in pool:
                if len(chosen) >= top_k:
                    break
                aid = item[3] or ""
                sig = _build_signature(item[1])
                wsig = _weapon_set_sig(item[1])
                if sig in seen_sigs or aid in used_archs:
                    continue
                if require_new_weapons and wsig in used_weapons:
                    continue
                if item[0] < floor and len(chosen) >= 2:
                    continue
                if require_new_weapons or all(_build_diff_count(item[1], c[1]) >= 2 for c in chosen):
                    chosen.append(item)
                    seen_sigs.add(sig)
                    used_archs.add(aid)
                    used_weapons.add(wsig)

    for require_new_weapons in (True, False):
        # Distinct weapon sets keep their highest-scoring frame instead of degrading inner parts just to inflate diff count
        for min_diff in ((1,) if require_new_weapons else (3, 2, 1)):
            for item in pool:
                if len(chosen) >= top_k:
                    chosen.sort(key=lambda x: x[0], reverse=True)
                    return chosen
                sig = _build_signature(item[1])
                wsig = _weapon_set_sig(item[1])
                if sig in seen_sigs:
                    continue
                if require_new_weapons and wsig in used_weapons:
                    continue
                if all(_build_diff_count(item[1], c[1]) >= min_diff for c in chosen):
                    chosen.append(item)
                    seen_sigs.add(sig)
                    used_weapons.add(wsig)
    chosen.sort(key=lambda x: x[0], reverse=True)
    return chosen



def _mission_required_info(
    mission: dict[str, Any] | None,
    cands: dict[str, list[str]],
    excluded_set: set[str],
) -> tuple[list[str], list[str]]:
    if not mission:
        return [], []
    warnings: list[str] = []
    if mission.get("preset_ac"):
        warnings.append(
            f"Mission {mission['name']} locks you into the preset {mission['preset_ac']} AC — your garage build and shop upgrades do not apply."
        )
    req_list = list(mission.get("required_weapons") or [])
    if not req_list:
        return [], warnings
    avail_in_cands = {n for s in UNIT_SLOTS for n in cands[s] if n != "(NOTHING)"}
    available: list[str] = []
    for req in req_list:
        if req in avail_in_cands:
            available.append(req)
        elif req in excluded_set:
            warnings.append(f"Mission {mission['name']} strongly recommends {req}, but it is currently excluded.")
        else:
            warnings.append(f"Mission {mission['name']} strongly recommends {req} (not owned or blocked by slot locks).")
    return available, warnings



def optimize_builds(
    owned: dict[str, list[str]] | None,
    preset_id: str = "pve_auto",
    custom_weights: dict[str, Any] | None = None,
    locked: dict[str, str | None] | None = None,
    excluded: list[str] | None = None,
    leg_types: list[str] | None = None,
    os_tuning: dict[str, Any] | None = None,
    current_build: dict[str, str | None] | None = None,
    top_k: int = 5,
    mission_id: str | None = None,
    use_mission_preset: bool = True,
    archetype: str | None = None,
    arena_id: str | None = None,
    swap_style: str = "balanced",
) -> dict[str, Any]:
    """Run archetype-aware PvE optimization and return Top K diverse builds + analysis."""
    top_k = max(1, min(10, top_k))
    try:
        eff_preset, weights, mission = _resolve_mission_context(
            preset_id, custom_weights, mission_id, use_mission_preset, arena_id=arena_id
        )
    except ValueError as exc:
        return {
            "builds": [],
            "preset": preset_id if preset_id in PRESETS else "pve_auto",
            "weights": resolve_weights(preset_id if preset_id in PRESETS else "pve_auto", custom_weights),
            "baseline": None,
            "mission": None,
            "mission_warnings": [],
            "arena": None,
            "arena_warnings": [],
            "error": str(exc),
        }
    is_arena = bool(mission and mission.get("is_arena"))
    mission_summary = None if is_arena else (summarize_mission(mission) if mission else None)
    arena_summary = summarize_arena(mission) if is_arena else None
    mission_warnings_init: list[str] = []
    arena_warnings: list[str] = []
    if arena_id and not is_arena:
        arena_warnings.append(f"Unknown Arena ID '{arena_id}' — running in Free Mode.")
    if mission_id and not mission:
        mission_warnings_init.append(f"Unknown Mission ID '{mission_id}' — running in Free Mode.")
    os_t = normalize_os_tuning(os_tuning)
    locked_clean = {k: v for k, v in (locked or {}).items() if k in ALL_SLOTS and v}
    excluded_set = set(excluded or [])
    allowed_legs = set(leg_types) if leg_types else None
    archetype_filter = archetype if (archetype and archetype in ARCHETYPES) else None
    if archetype and not archetype_filter:
        return {
            "builds": [],
            "preset": eff_preset,
            "weights": weights,
            "baseline": None,
            "mission": mission_summary,
            "mission_warnings": mission_warnings_init,
            "arena": arena_summary,
            "arena_warnings": arena_warnings,
            "error": f"Unknown archetype '{archetype}'.",
        }

    eff_weapon_bay = bool(os_t["weapon_bay"]) and swap_style != "no_swap"
    try:
        cands = _build_candidates(owned, locked_clean, excluded_set, allowed_legs, eff_weapon_bay)
    except ValueError as exc:
        return {
            "builds": [],
            "preset": eff_preset,
            "weights": weights,
            "baseline": None,
            "mission": mission_summary,
            "mission_warnings": mission_warnings_init,
            "arena": arena_summary,
            "arena_warnings": arena_warnings,
            "error": str(exc),
        }
    for slot in ("head", "core", "arms", "legs", "fcs", "generator"):
        if not cands[slot]:
            err_msg = f"No valid part available for slot '{slot}' after applying filters/exclusions."
            if slot == "legs" and locked_clean.get("booster") == "(NOTHING)":
                err_msg = "Locked booster '(NOTHING)' requires Tank legs, which are excluded by your current locks/leg filters."
            elif slot == "legs" and locked_clean.get("booster"):
                err_msg = f"Locked booster '{locked_clean['booster']}' cannot be used with Tank legs — unlock the booster or allow non-Tank legs."
            return {
                "builds": [],
                "preset": eff_preset,
                "weights": weights,
                "baseline": None,
                "mission": mission_summary,
                "mission_warnings": mission_warnings_init,
                "arena": arena_summary,
                "arena_warnings": arena_warnings,
                "error": err_msg,
            }

    if not cands["booster"] and all(CATALOG.get("Legs", n).get("LegType") != "Tank" for n in cands["legs"]):
        return {
            "builds": [],
            "preset": eff_preset,
            "weights": weights,
            "baseline": None,
            "mission": mission_summary,
            "mission_warnings": mission_warnings_init,
            "arena": arena_summary,
            "arena_warnings": arena_warnings,
            "error": "No valid part available for slot 'booster' (required for non-Tank legs).",
        }

    req_avail, mission_warnings = _mission_required_info(mission, cands, excluded_set)
    if mission_warnings_init:
        mission_warnings = mission_warnings_init + mission_warnings
    owned_fcs = set(owned.get("fcs", [])) if owned is not None else None
    baseline = None
    baseline_stats = None
    if current_build and all(current_build.get(s) for s in ("head", "core", "arms", "legs", "fcs", "generator")):
        try:
            baseline_stats = compute_ac_stats(current_build, os_t, swap_style=swap_style)
            base_arch = classify_archetype(baseline_stats)
            base_sc = None
            base_bd = None
            if baseline_stats["valid"]:
                base_bd = score_build_breakdown(baseline_stats, weights, eff_preset, archetype_id=base_arch, mission=mission, use_mission_preset=use_mission_preset)
                req_bonus = _required_weapon_bonus(current_build, req_avail)
                base_sc = round((base_bd["total"] if base_bd else 0.0) + req_bonus, 2)
                if base_bd is not None:
                    base_bd["required_bonus"] = round(req_bonus, 1)
                    base_bd["total"] = base_sc
            baseline = {
                "build": current_build,
                "stats": baseline_stats,
                "score": base_sc,
                "score_breakdown": base_bd,
                "analysis": analyze_build(current_build, baseline_stats, os_t, owned_fcs=owned_fcs, mission=mission),
            }
        except ValueError:
            baseline = None

    if archetype_filter:
        active_archetypes = [archetype_filter]
    else:
        active_archetypes = _select_active_archetypes(
            cands, eff_preset, locked_clean, mission=mission, use_mission_preset=use_mission_preset
        )
    all_results: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]] = []

    cands_nobay = None
    if eff_weapon_bay and not any(
        locked_clean.get(s) and not CATALOG.can_fit_slot(CATALOG.get("Unit", locked_clean[s]), s, False)
        for s in ("rightBack", "leftBack")
    ):
        try:
            cands_nobay = _build_candidates(owned, locked_clean, excluded_set, allowed_legs, False)
        except ValueError:
            cands_nobay = None

    loadouts_per_arch = 4 if len(active_archetypes) >= 4 else 6
    # Retry once allowing "(NOTHING)" on unlocked weapon slots if overloaded parts yield zero legal builds
    cands_passes = [cands]
    if owned is not None:
        cands_empty_ok = {k: list(v) for k, v in cands.items()}
        added_empty = False
        for s in UNIT_SLOTS:
            if s not in locked_clean and "(NOTHING)" not in cands_empty_ok[s]:
                cands_empty_ok[s].append("(NOTHING)")
                added_empty = True
        if added_empty:
            cands_passes.append(cands_empty_ok)

    for pass_idx, pass_cands in enumerate(cands_passes):
        if pass_idx > 0 and all_results:
            break
        for aid in active_archetypes:
            exp_name = _pick_expansion(
                pass_cands["expansion"], eff_preset, locked_clean.get("expansion"), archetype_id=aid, mission=mission, use_mission_preset=use_mission_preset
            )
            w_loadouts = _generate_weapon_loadouts(
                pass_cands, weights, max_loadouts=loadouts_per_arch, preset_id=eff_preset, archetype_id=aid, locked=locked_clean, mission=mission, use_mission_preset=use_mission_preset, swap_style=swap_style
            )
            # Keep top dedicated-back (no-swap) loadouts in the pool so non-swap builds compete fairly under swap penalties
            if pass_idx == 0 and cands_nobay is not None:
                nb_loadouts = _generate_weapon_loadouts(
                    cands_nobay, weights, max_loadouts=3, preset_id=eff_preset, archetype_id=aid, locked=locked_clean, mission=mission, use_mission_preset=use_mission_preset, swap_style="no_swap"
                )
                seen_w = {_weapon_set_sig({"rightArm": w[0], "leftArm": w[1], "rightBack": w[2], "leftBack": w[3]}) for w in w_loadouts}
                for nb in nb_loadouts:
                    nb_sig = _weapon_set_sig({"rightArm": nb[0], "leftArm": nb[1], "rightBack": nb[2], "leftBack": nb[3]})
                    if nb_sig not in seen_w:
                        w_loadouts.append(nb)
                        seen_w.add(nb_sig)
            for w4 in w_loadouts:
                arch_res = _optimize_frame_for_weapons(
                    w4, pass_cands, exp_name, weights, eff_preset, os_t, archetype_id=aid, max_results=2, mission=mission, use_mission_preset=use_mission_preset, locked=locked_clean, swap_style=swap_style, archetype_filter=archetype_filter
                )
                # Re-classify and re-score with canonical archetype so result scores exactly match baseline / upgrades
                res_canon = []
                for _, b, st, _ in arch_res:
                    real_arch = classify_archetype(st)
                    if archetype_filter and real_arch != archetype_filter:
                        continue
                    canon_sc = score_build(st, weights, eff_preset, archetype_id=real_arch, mission=mission, use_mission_preset=use_mission_preset)
                    canon_sc = round(canon_sc + _required_weapon_bonus(b, req_avail), 2)
                    res_canon.append((canon_sc, b, st, real_arch))
                all_results.extend(res_canon)

    diverse = _select_diverse(
        all_results,
        top_k=top_k,
        prefer_archetype_spread=(eff_preset != "pve_tank" and not archetype_filter),
    )
    if diverse and req_avail and not any(any(r in b.values() for r in req_avail) for _, b, _, _ in diverse):
        mission_warnings.append(
            f"Mission {mission['name']} strongly recommends {', '.join(req_avail)}, but current locks/load limits prevented fitting it into a legal build."
        )
    if not diverse:
        return {
            "builds": [],
            "preset": eff_preset,
            "weights": weights,
            "baseline": baseline,
            "mission": mission_summary,
            "mission_warnings": mission_warnings,
            "arena": arena_summary,
            "arena_warnings": arena_warnings,
            "error": (
                f"No legal build matching archetype '{ARCHETYPES[archetype_filter]['label']}' found under the current parts/constraints. "
                "Try switching Target Archetype to Auto, unlocking parts, or allowing more leg types."
                if archetype_filter
                else (
                    "No legal build found (without Overburdened / Arms Overburdened / EN Shortfall) "
                    "under the current constraints. Try unlocking parts or allowing more leg types."
                )
            ),
        }

    formatted = []
    for rank, (sc, b, st, aid) in enumerate(diverse, start=1):
        full_st = compute_ac_stats(b, os_t, _pre_normalized_os=True, swap_style=swap_style) if "fcsRangeWarning" not in st else st
        formatted.append({
            "rank": rank,
            "score": sc,
            "archetype": aid,
            "archetype_label": ARCHETYPES[aid]["label"] if aid in ARCHETYPES else ARCHETYPE_DISPLAY_LABELS.get(aid, ""),
            "build": b,
            "stats": full_st,
            "reasons": _explain_build(b, full_st, eff_preset, aid, baseline_stats, mission=mission),
            "analysis": analyze_build(b, full_st, os_t, owned_fcs=owned_fcs, mission=mission),
        })

    return {
        "builds": formatted,
        "preset": eff_preset,
        "weights": weights,
        "baseline": baseline,
        "os_tuning": os_t,
        "mission": mission_summary,
        "mission_warnings": mission_warnings,
        "arena": arena_summary,
        "arena_warnings": arena_warnings,
        "archetype": archetype_filter,
        "analyzed_archetypes": [ARCHETYPES[a]["label"] for a in active_archetypes],
        "error": None,
    }


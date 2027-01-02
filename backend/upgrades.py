"""Shop upgrade, 2-part combo upgrade, and full-catalog Dream Build analysis."""

from __future__ import annotations

from typing import Any

from .arena import summarize_arena
from .missions import summarize_mission
from .optimizer import _build_candidates, _owned_for_slot, optimize_builds
from .scoring import (
    ARCHETYPES,
    _explain_build,
    _pick_expansion,
    _required_weapon_bonus,
    _resolve_mission_context,
    score_build,
)
from .stats import (
    AKIMBO_PAIR_DESCS,
    AKIMBO_PISTOL_DESCS,
    ALL_SLOTS,
    CATALOG,
    SLOT_TO_KIND,
    analyze_build,
    classify_archetype,
    compute_ac_stats,
    normalize_os_tuning,
)


def _sort_upgrades(items: list[dict[str, Any]], sort_by: str) -> list[dict[str, Any]]:
    if sort_by == "value":
        return sorted(
            items,
            key=lambda x: (x["score_per_100k_coam"] is not None, x["score_per_100k_coam"] or 0.0, x["score_delta"]),
            reverse=True,
        )
    return sorted(items, key=lambda x: x["score_delta"], reverse=True)


def compute_shop_upgrades(
    owned: dict[str, list[str]],
    preset_id: str = "pve_auto",
    custom_weights: dict[str, Any] | None = None,
    locked: dict[str, str | None] | None = None,
    excluded: list[str] | None = None,
    leg_types: list[str] | None = None,
    os_tuning: dict[str, Any] | None = None,
    max_upgrades: int = 12,
    mission_id: str | None = None,
    use_mission_preset: bool = True,
    archetype: str | None = None,
    max_chapter: int | None = None,
    sort_by: str = "score",
    current_build: dict[str, str | None] | None = None,
    arena_id: str | None = None,
    swap_style: str = "balanced",
) -> dict[str, Any]:
    """Compare best owned build against single-part purchases & full-catalog dream build."""
    try:
        eff_preset, weights, mission = _resolve_mission_context(
            preset_id, custom_weights, mission_id, use_mission_preset, arena_id=arena_id
        )
    except ValueError as exc:
        return {
            "owned_best": None,
            "owned_swaps": [],
            "single_upgrades": [],
            "combo_upgrades": [],
            "dream_build": None,
            "mission": None,
            "mission_warnings": [],
            "arena": None,
            "arena_warnings": [],
            "error": str(exc),
        }
    is_arena = bool(mission and mission.get("is_arena"))
    mission_summary = None if is_arena else (summarize_mission(mission) if mission else None)
    arena_summary = summarize_arena(mission) if is_arena else None
    arena_warnings: list[str] = []
    os_t = normalize_os_tuning(os_tuning)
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
        mission_id=mission_id,
        use_mission_preset=use_mission_preset,
        archetype=archetype,
        arena_id=arena_id,
        swap_style=swap_style,
    )
    mission_warnings = list(owned_res.get("mission_warnings") or [])
    arena_warnings = list(owned_res.get("arena_warnings") or [])
    if not owned_res["builds"]:
        return {
            "owned_best": None,
            "owned_swaps": [],
            "single_upgrades": [],
            "combo_upgrades": [],
            "dream_build": None,
            "mission": mission_summary,
            "mission_warnings": mission_warnings,
            "arena": arena_summary,
            "arena_warnings": arena_warnings,
            "error": owned_res.get("error") or "Could not generate a baseline build from your current inventory.",
        }

    base = owned_res["builds"][0]
    base_build = base["build"]
    base_stats = base["stats"]
    base_arch = classify_archetype(base_stats)
    req_names = list((mission or {}).get("required_weapons") or [])
    req_available = [r for r in req_names if r not in excluded_set]
    base_score = score_build(base_stats, weights, eff_preset, archetype_id=base_arch, mission=mission, use_mission_preset=use_mission_preset)
    base_score += _required_weapon_bonus(base_build, req_available)

    eff_bay = bool(os_t["weapon_bay"]) and swap_style != "no_swap"
    try:
        all_cands = _build_candidates(None, locked_clean, excluded_set, allowed_legs, eff_bay)
    except ValueError as exc:
        return {
            "owned_best": base,
            "owned_swaps": [],
            "single_upgrades": [],
            "combo_upgrades": [],
            "dream_build": None,
            "mission": mission_summary,
            "mission_warnings": mission_warnings,
            "arena": arena_summary,
            "arena_warnings": arena_warnings,
            "error": str(exc),
        }
    upgrades_list: list[dict[str, Any]] = []
    best_single: dict[str, Any] | None = None
    locked_booster = locked_clean.get("booster")

    def _in_chapter(meta: dict[str, Any]) -> bool:
        if max_chapter is None:
            return True
        uch = meta.get("UnlockChapter")
        return uch is not None and uch <= max_chapter

    for slot in ALL_SLOTS:
        if slot in locked_clean or slot == "expansion":
            continue
        if slot == "booster" and CATALOG.get("Legs", base_build["legs"]).get("LegType") == "Tank":
            continue
        owned_in_slot = _owned_for_slot(owned, slot, eff_bay)

        for name in all_cands[slot]:
            if name == "(NOTHING)" or name in owned_in_slot:
                continue
            part_meta = CATALOG.get(SLOT_TO_KIND[slot], name)
            if not _in_chapter(part_meta):
                continue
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
                        owned_b = [locked_booster] if locked_booster else sorted(b for b in owned.get("booster", []) if b not in excluded_set)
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
            best_trial: dict[str, str | None] | None = None
            best_arch: str | None = None
            for trial in trial_candidates:
                try:
                    st = compute_ac_stats(trial, os_t, _pre_normalized_os=True, _skip_warnings=True, swap_style=swap_style)
                except ValueError:
                    continue
                if not st["valid"]:
                    continue
                trial_arch = classify_archetype(st)
                if archetype and trial_arch != archetype:
                    continue
                sc = score_build(st, weights, eff_preset, archetype_id=trial_arch, mission=mission, use_mission_preset=use_mission_preset)
                sc += _required_weapon_bonus(trial, req_available)
                if sc > best_sc:
                    best_sc = sc
                    best_st = st
                    best_trial = trial
                    best_arch = trial_arch

            if best_st is None or best_trial is None:
                continue
            delta = round(best_sc - base_score, 2)
            if delta > 0.15:
                new_sc_rounded = round(best_sc, 2)
                is_shop = part_meta.get("UnlockSource") == "shop"
                price_coam = part_meta.get("PriceCOAM") if is_shop else None
                score_per_100k = round(delta / (price_coam / 100000.0), 2) if (isinstance(price_coam, (int, float)) and price_coam > 0) else None
                upgrades_list.append({
                    "slot": slot,
                    "part": name,
                    "replaces": base_build.get(slot),
                    "description": part_meta.get("Description", ""),
                    "manufacturer": part_meta.get("Manufacturer", ""),
                    "price_coam": price_coam,
                    "unlock_chapter": part_meta.get("UnlockChapter"),
                    "unlock_source": part_meta.get("UnlockSource"),
                    "score_per_100k_coam": score_per_100k,
                    "new_score": new_sc_rounded,
                    "score_delta": delta,
                    "delta_ap": best_st["ap"] - base_stats["ap"],
                    "delta_speed": round(best_st["boostSpeed"] - base_stats["boostSpeed"], 1),
                    "delta_dps": round(best_st["directDps"] - base_stats["directDps"], 1),
                    "delta_stagger": round(best_st["accImpactPerSec"] - base_stats["accImpactPerSec"], 1),
                    "delta_en": best_st["enSupplyEfficiency"] - base_stats["enSupplyEfficiency"],
                })
                if best_single is None or new_sc_rounded > best_single["score"]:
                    best_single = {
                        "rank": 1,
                        "score": new_sc_rounded,
                        "archetype": best_arch,
                        "archetype_label": ARCHETYPES[best_arch]["label"] if best_arch in ARCHETYPES else "",
                        "build": dict(best_trial),
                        "stats": best_st,
                    }

    upgrades = _sort_upgrades(upgrades_list, sort_by)[:max_upgrades]
    best_single_delta = max((u["score_delta"] for u in upgrades_list), default=0.0)

    # F-07: Capped 2-part combo upgrade scan (Core+Generator and symmetric akimbo R-Arm+L-Arm)
    combo_candidates: list[tuple[list[tuple[str, str]], dict[str, str | None]]] = []
    if "core" not in locked_clean and "generator" not in locked_clean:
        own_c = _owned_for_slot(owned, "core", eff_bay)
        own_g = _owned_for_slot(owned, "generator", eff_bay)
        unowned_c = [
            n for n in all_cands["core"]
            if n != "(NOTHING)" and n not in own_c and _in_chapter(CATALOG.get("Core", n))
        ]
        unowned_g = [
            n for n in all_cands["generator"]
            if n != "(NOTHING)" and n not in own_g and _in_chapter(CATALOG.get("Generator", n))
        ]
        top_c = list(dict.fromkeys(
            sorted(unowned_c, key=lambda c: CATALOG.get("Core", c)["GeneratorOutputAdj"], reverse=True)[:2]
            + sorted(unowned_c, key=lambda c: CATALOG.get("Core", c)["GeneratorSupplyAdj"], reverse=True)[:1]
            + sorted(unowned_c, key=lambda c: CATALOG.get("Core", c)["AP"], reverse=True)[:1]
        ))[:4]
        top_g = list(dict.fromkeys(
            sorted(unowned_g, key=lambda g: CATALOG.get("Generator", g)["ENOutput"], reverse=True)[:2]
            + sorted(unowned_g, key=lambda g: CATALOG.get("Generator", g)["EnergyFirearmSpec"], reverse=True)[:2]
        ))[:3]
        for c_name in top_c:
            for g_name in top_g:
                t = dict(base_build)
                t["core"] = c_name
                t["generator"] = g_name
                combo_candidates.append(([("core", c_name), ("generator", g_name)], t))
    if "rightArm" not in locked_clean and "leftArm" not in locked_clean:
        own_ra = _owned_for_slot(owned, "rightArm", eff_bay)
        own_la = _owned_for_slot(owned, "leftArm", eff_bay)
        akimbo_descs = set(AKIMBO_PISTOL_DESCS) | set(AKIMBO_PAIR_DESCS)
        ra_set = set(all_cands["rightArm"])
        la_set = set(all_cands["leftArm"])
        dual_pool = [
            n for n in (ra_set & la_set)
            if n != "(NOTHING)"
            and n not in own_ra and n not in own_la
            and n != base_build.get("rightBack") and n != base_build.get("leftBack")
            and (CATALOG.get("Unit", n).get("Description") or "") in akimbo_descs
            and _in_chapter(CATALOG.get("Unit", n))
        ]
        dual_pool.sort(key=lambda n: CATALOG.get("Unit", n)["_direct_dps"] + CATALOG.get("Unit", n)["_acc_ips"], reverse=True)
        for w_name in dual_pool[:8]:
            t = dict(base_build)
            t["rightArm"] = w_name
            t["leftArm"] = w_name
            combo_candidates.append(([("rightArm", w_name), ("leftArm", w_name)], t))

    combo_upgrades: list[dict[str, Any]] = []
    seen_combo: set[tuple[tuple[str, str], ...]] = set()
    for pair_items, trial in combo_candidates:
        ckey = tuple(pair_items)
        if ckey in seen_combo:
            continue
        seen_combo.add(ckey)
        try:
            st = compute_ac_stats(trial, os_t, _pre_normalized_os=True, _skip_warnings=True, swap_style=swap_style)
        except ValueError:
            continue
        if not st["valid"]:
            continue
        trial_arch = classify_archetype(st)
        if archetype and trial_arch != archetype:
            continue
        sc = score_build(st, weights, eff_preset, archetype_id=trial_arch, mission=mission, use_mission_preset=use_mission_preset)
        sc += _required_weapon_bonus(trial, req_available)
        delta = round(sc - base_score, 2)
        if delta > max(best_single_delta + 0.5, 1.0):
            metas = [CATALOG.get(SLOT_TO_KIND[s], p) for s, p in pair_items]
            all_shop = all(
                m.get("UnlockSource") == "shop"
                and isinstance(m.get("PriceCOAM"), (int, float))
                and m["PriceCOAM"] > 0
                for m in metas
            )
            total_price = sum(int(m["PriceCOAM"]) for m in metas) if all_shop else None
            score_per_100k = round(delta / (total_price / 100000.0), 2) if (total_price and total_price > 0) else None
            combo_upgrades.append({
                "parts": [
                    {
                        "slot": s,
                        "part": p,
                        "replaces": base_build.get(s),
                        "price_coam": m.get("PriceCOAM") if m.get("UnlockSource") == "shop" else None,
                    }
                    for (s, p), m in zip(pair_items, metas)
                ],
                "total_price_coam": total_price,
                "score_per_100k_coam": score_per_100k,
                "new_score": round(sc, 2),
                "score_delta": delta,
                "delta_ap": st["ap"] - base_stats["ap"],
                "delta_speed": round(st["boostSpeed"] - base_stats["boostSpeed"], 1),
                "delta_dps": round(st["directDps"] - base_stats["directDps"], 1),
                "delta_stagger": round(st["accImpactPerSec"] - base_stats["accImpactPerSec"], 1),
                "delta_en": st["enSupplyEfficiency"] - base_stats["enSupplyEfficiency"],
            })
    combo_upgrades = _sort_upgrades(combo_upgrades, sort_by)[:6]

    owns_all_catalog = all(
        {n for n in all_cands[s] if n != "(NOTHING)"}.issubset(_owned_for_slot(owned, s, eff_bay))
        for s in ALL_SLOTS
        if s != "expansion"
    )
    if owns_all_catalog:
        dream_build = {**base, "build": dict(base["build"]), "missing_parts": []}
        if dream_build["build"].get("expansion") in (None, "(NOTHING)") and locked_clean.get("expansion") != "(NOTHING)":
            picked_exp = _pick_expansion(
                all_cands["expansion"], eff_preset, locked_clean.get("expansion"), archetype_id=base_arch, mission=mission, use_mission_preset=use_mission_preset
            )
            dream_build["build"]["expansion"] = picked_exp
            dream_build["stats"] = {**dream_build["stats"], "expansion": picked_exp}
            owned_fcs = set(owned.get("fcs", []))
            dream_build["reasons"] = _explain_build(dream_build["build"], dream_build["stats"], eff_preset, base_arch, base_stats, mission=mission)
            dream_build["analysis"] = analyze_build(dream_build["build"], dream_build["stats"], os_t, owned_fcs=owned_fcs, mission=mission)
    else:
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
            mission_id=mission_id,
            use_mission_preset=use_mission_preset,
            archetype=archetype,
            arena_id=arena_id,
            swap_style=swap_style,
        )
        dream_build = dream_res["builds"][0] if dream_res["builds"] else None
        # Guarantee dream_build never scores strictly lower than a single-part purchase already found
        if best_single and (dream_build is None or best_single["score"] > dream_build["score"]):
            full_best_st = compute_ac_stats(best_single["build"], os_t, _pre_normalized_os=True, swap_style=swap_style) if "fcsRangeWarning" not in best_single["stats"] else best_single["stats"]
            dream_build = {
                **best_single,
                "stats": full_best_st,
                "reasons": _explain_build(best_single["build"], full_best_st, eff_preset, best_single["archetype"], base_stats, mission=mission),
                "analysis": analyze_build(best_single["build"], full_best_st, os_t, owned_fcs=set(owned.get("fcs", [])), mission=mission),
            }
        if dream_build:
            missing_parts = []
            for s in ALL_SLOTS:
                if s == "expansion":
                    continue
                pname = dream_build["build"].get(s)
                if not pname or pname == "(NOTHING)":
                    continue
                own_s = _owned_for_slot(owned, s, eff_bay)
                if pname not in own_s:
                    missing_parts.append({"slot": s, "part": pname})
            dream_build["missing_parts"] = missing_parts

    owned_swaps: list[dict[str, Any]] = []
    if current_build:
        try:
            cur_st = compute_ac_stats(current_build, os_t, _pre_normalized_os=True, swap_style=swap_style)
            cur_arch = classify_archetype(cur_st)
            cur_score = score_build(cur_st, weights, eff_preset, archetype_id=cur_arch, mission=mission, use_mission_preset=use_mission_preset)
            cur_score += _required_weapon_bonus(current_build, req_available)
            if cur_st.get("valid"):
                cur_leg_is_tank = CATALOG.get("Legs", current_build.get("legs")).get("LegType") == "Tank"
                avail_boosters = [
                    b for b in sorted(_owned_for_slot(owned, "booster", eff_bay))
                    if b != "(NOTHING)" and b not in excluded_set
                ]
                for s in ALL_SLOTS:
                    if s == "expansion" or locked_clean.get(s):
                        continue
                    cur_part = current_build.get(s)
                    for cand in sorted(_owned_for_slot(owned, s, eff_bay)):
                        if cand == cur_part or cand in excluded_set:
                            continue
                        if cand == "(NOTHING)" and s not in ("rightArm", "leftArm", "rightBack", "leftBack"):
                            continue
                        if s in ("rightArm", "leftArm", "rightBack", "leftBack") and cand != "(NOTHING)":
                            if ("Unit", cand) not in CATALOG.by_kind_name or not CATALOG.can_fit_slot(CATALOG.get("Unit", cand), s, eff_bay):
                                continue
                        if s == "rightBack" and cand != "(NOTHING)" and cand == current_build.get("rightArm"):
                            continue
                        if s == "leftBack" and cand != "(NOTHING)" and cand == current_build.get("leftArm"):
                            continue
                        if s == "rightArm" and cand != "(NOTHING)" and cand == current_build.get("rightBack"):
                            continue
                        if s == "leftArm" and cand != "(NOTHING)" and cand == current_build.get("leftBack"):
                            continue
                        if s == "legs" and allowed_legs and CATALOG.get("Legs", cand).get("LegType") not in allowed_legs:
                            continue
                        if s == "booster" and cur_leg_is_tank:
                            continue
                        trial = dict(current_build)
                        trial[s] = None if cand == "(NOTHING)" else cand
                        trial_list: list[dict[str, str | None]] = [trial]
                        if s == "legs":
                            cand_is_tank = CATALOG.get("Legs", cand).get("LegType") == "Tank"
                            locked_b = locked_clean.get("booster")
                            if cand_is_tank:
                                if locked_b and locked_b != "(NOTHING)":
                                    continue
                                trial["booster"] = None
                            elif locked_b == "(NOTHING)":
                                continue
                            elif cur_leg_is_tank or not trial.get("booster") or trial.get("booster") == "(NOTHING)":
                                if locked_b:
                                    trial["booster"] = locked_b
                                elif avail_boosters:
                                    trial_list = [{**trial, "booster": b_name} for b_name in avail_boosters]
                                else:
                                    continue
                        best_swap_score = -1e9
                        for tr in trial_list:
                            try:
                                t_st = compute_ac_stats(tr, os_t, _pre_normalized_os=True, _skip_warnings=True, swap_style=swap_style)
                            except ValueError:
                                continue
                            if not t_st.get("valid"):
                                continue
                            t_arch = classify_archetype(t_st)
                            if archetype and t_arch != archetype:
                                continue
                            t_sc = score_build(t_st, weights, eff_preset, archetype_id=t_arch, mission=mission, use_mission_preset=use_mission_preset)
                            t_sc += _required_weapon_bonus(tr, req_available)
                            if t_sc > best_swap_score:
                                best_swap_score = t_sc
                        if best_swap_score > -1e8:
                            delta = best_swap_score - cur_score
                            if delta >= 1.0:
                                owned_swaps.append({
                                    "slot": s,
                                    "from_part": cur_part or "(NOTHING)",
                                    "to_part": cand,
                                    "score_delta": round(delta, 2),
                                    "score": round(best_swap_score, 2),
                                })
                owned_swaps.sort(key=lambda x: x["score_delta"], reverse=True)
                owned_swaps = owned_swaps[:5]
        except ValueError:
            owned_swaps = []

    return {
        "owned_best": base,
        "owned_swaps": owned_swaps,
        "single_upgrades": upgrades,
        "combo_upgrades": combo_upgrades,
        "dream_build": dream_build,
        "mission": mission_summary,
        "mission_warnings": mission_warnings,
        "arena": arena_summary,
        "arena_warnings": arena_warnings,
        "note": (
            "Patch 1.09 shop COAM prices & unlock chapters from EquipmentLineupParam.param "
            "(153 shop parts show COAM & value; reward/hidden parts show —)."
        ),
        "error": None,
    }

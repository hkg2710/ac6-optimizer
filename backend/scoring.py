"""Preset definitions, archetype metadata, and PvE build scoring/explanation helpers."""

from __future__ import annotations

import math
from typing import Any

from .arena import get_arena
from .missions import get_mission
from .stats import (
    AKIMBO_PISTOL_DESCS,
    CATALOG,
    LOW_FIREARM_SPEC_THRESHOLD,
    NON_TRACKING_DESCS,
    RECOIL_WARN_FACTOR,
    STRONG_PUNISH_DIRECT_DPS,
    STRONG_STAGGER_ACC_IPS,
    SWAP_PROFILES,
    UNIT_SLOTS,
    is_aerial_mission,
)

_MID_RIFLE_DESCS = ("Burst Rifle", "Linear Rifle", "Assault Rifle")

PRESETS: dict[str, dict[str, Any]] = {
    "pve_auto": {
        "id": "pve_auto",
        "label": "Auto PvE Analysis",
        "description": "Analyzes your inventory & locked parts to recommend meta PvE archetypes (Stagger-Punish, Energy VE-20, Tetrapod Hover, Tank, Mobile).",
        "weights": {"ap": 60, "speed": 65, "stagger": 85, "damage": 90, "en": 70, "stability": 60},
        "preferred_expansion": "ASSAULT ARMOR",
    },
    "pve_boss": {
        "id": "pve_boss",
        "label": "Boss / S-Rank",
        "description": "Prioritizes fast Stagger buildup, Direct Hit / Melee punish, and high mobility for bosses and S-Ranks.",
        "weights": {"ap": 40, "speed": 75, "stagger": 95, "damage": 95, "en": 65, "stability": 50},
        "preferred_expansion": "ASSAULT ARMOR",
    },
    "pve_mission": {
        "id": "pve_mission",
        "label": "Mission / All-Rounder",
        "description": "Balances AP, sustained DPS, generous ammo/AoE for adds, and smooth EN regen to clear long missions with fewer Repair Kits.",
        "weights": {"ap": 75, "speed": 65, "stagger": 70, "damage": 75, "en": 75, "stability": 65},
        "preferred_expansion": "PULSE ARMOR",
    },
    "pve_tank": {
        "id": "pve_tank",
        "label": "Tank / Brute-Force",
        "description": "Maximizes AP, Stability, and Tank load capacity (Bornemissza / VE-42B / Fortaleza) to fire heavy weapons without stance lock.",
        "weights": {"ap": 100, "speed": 20, "stagger": 75, "damage": 95, "en": 55, "stability": 95},
        "preferred_expansion": "TERMINAL ARMOR",
    },
    "pve_shield": {
        "id": "pve_shield",
        "label": "Shield Breaker (Pulse)",
        "description": "Prioritizes high PA Interference weapons (Pulse Gun / Pulse Blade / Kranich) with Direct Hit punish for Balteus and shielded bosses.",
        "weights": {"ap": 55, "speed": 70, "stagger": 75, "damage": 90, "en": 75, "stability": 55},
        "preferred_expansion": "ASSAULT ARMOR",
    },
}

ARCHETYPES: dict[str, dict[str, Any]] = {
    "melee_rush": {
        "id": "melee_rush",
        "label": "Close-Range Stagger & Melee",
        "leg_types": {"Bipedal", "Reverse-Joint"},
        "preferred_expansion": "ASSAULT ARMOR",
        "max_hard_stance": 1,
    },
    "mid_kinetic": {
        "id": "mid_kinetic",
        "label": "Dual-Gun Mid-Range / S-Rank",
        "leg_types": {"Bipedal", "Reverse-Joint", "Tetrapod"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 1,
    },
    "energy_spec": {
        "id": "energy_spec",
        "label": "Energy Specialist (VE-20)",
        "leg_types": {"Bipedal", "Tetrapod", "Reverse-Joint", "Tank"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 2,
    },
    "tetra_artillery": {
        "id": "tetra_artillery",
        "label": "Tetrapod Hover Heavy Artillery",
        "leg_types": {"Tetrapod"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 4,
    },
    "tank_juggernaut": {
        "id": "tank_juggernaut",
        "label": "Tank Juggernaut (Brute-Force)",
        "leg_types": {"Tank"},
        "preferred_expansion": "TERMINAL ARMOR",
        "max_hard_stance": 4,
    },
    "missile_kite": {
        "id": "missile_kite",
        "label": "Mobile Missile / AoE",
        "leg_types": {"Reverse-Joint", "Bipedal", "Tetrapod"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 0,
    },
    "pulse_breaker": {
        "id": "pulse_breaker",
        "label": "Pulse Shield Breaker",
        "leg_types": {"Bipedal", "Reverse-Joint", "Tetrapod", "Tank"},
        "preferred_expansion": "ASSAULT ARMOR",
        "max_hard_stance": 2,
    },
}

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
    preset = PRESETS.get(preset_id, PRESETS["pve_auto"])
    w = {k: float(v) for k, v in preset["weights"].items()}
    if custom_weights:
        for k in w:
            if k in custom_weights and custom_weights[k] is not None:
                try:
                    val = float(custom_weights[k])
                    if math.isfinite(val):
                        w[k] = max(0.0, min(100.0, val))
                except (TypeError, ValueError, OverflowError):
                    pass
    if sum(w.values()) <= 0:
        w = {k: 50.0 for k in w}
    return w


def _arena_coral_advantage(mission: dict[str, Any] | None) -> float:
    """Return Coral defense-bypass advantage vs average Arena enemy defenses (clamped to [-0.25, 0.25])."""
    es = (mission or {}).get("enemy_stats") or {}
    ap = float(es.get("ap") or 0.0)
    ek = float(es.get("effectiveAPKinetic") or 0.0)
    ee = float(es.get("effectiveAPEnergy") or 0.0)
    ex = float(es.get("effectiveAPExplosive") or 0.0)
    if ap <= 0.0 or ek <= 0.0 or ee <= 0.0 or ex <= 0.0:
        return 0.0
    avg_eap = (ek + ee + ex) / 3.0
    # Coral ignores defense (1.0x), matching enemy_defense_weakness scale centered on avg_eap
    return max(-0.25, min(0.25, (avg_eap - ap) / avg_eap))


def _score_components(
    stats: dict[str, Any],
    weights: dict[str, float],
    preset_id: str = "pve_mission",
    archetype_id: str | None = None,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
    need_breakdown: bool = True,
) -> tuple[float, dict[str, Any] | None]:
    """Compute a normalized PvE composite score and its per-category breakdown."""
    if not stats["valid"]:
        return -1e9, None

    leg_type = stats.get("legType", "")
    is_tank = leg_type == "Tank"
    is_tetra = leg_type == "Tetrapod"
    infinite_en = bool((mission or {}).get("infinite_en"))

    ap_ratio = stats["effectiveAP"] / NORM_REF["effectiveAP"]
    # Soft-compress extreme Tank AP above 1.0 so AP weight stays balanced against mobility/offense
    s_ap = (ap_ratio if ap_ratio <= 1.0 else 1.0 + 0.45 * (ap_ratio - 1.0)) + 0.08 * (stats.get("shieldScore", stats["shieldMitigation"]) / 100.0)
    s_stab = (stats["attitudeStability"] / NORM_REF["stability"]) + 0.12 * (stats["attitudeRecovery"] / 150.0)

    # Mobility: Tetrapod hover speed + QB duration matter in real play (except lunging-melee builds that exit hover)
    eff_boost = stats["boostSpeed"]
    eff_qb = stats["qbSpeed"]
    has_lunging_melee = stats.get("lungingMeleeCount", 0) >= 1
    m_sp = (mission or {}).get("score_profile") or {}
    m_traits = (mission or {}).get("recommended_traits") or ()
    is_speed_critical = bool(
        mission
        and use_mission_preset
        and ("aerial_mobility" in m_traits)
        and float(m_sp.get("tank_penalty", 0.0)) >= 0.04
    )
    if is_tetra and stats.get("hoverSpeed"):
        if has_lunging_melee:
            eff_boost = 0.75 * stats["boostSpeed"] + 0.25 * stats["hoverSpeed"]
            eff_qb = 0.75 * stats["qbSpeed"] + 0.25 * (stats.get("hoverQBSpeed") or stats["qbSpeed"])
        elif is_speed_critical and stats.get("totalWeight", 0) > 85000:
            # Ultra-heavy Tetrapods still lag on AB/chase speed despite fixed hoverSpeed
            eff_boost = 0.65 * stats["boostSpeed"] + 0.35 * stats["hoverSpeed"]
            eff_qb = 0.65 * stats["qbSpeed"] + 0.35 * (stats.get("hoverQBSpeed") or stats["qbSpeed"])
        else:
            eff_boost = 0.35 * stats["boostSpeed"] + 0.65 * stats["hoverSpeed"]
            eff_qb = 0.35 * stats["qbSpeed"] + 0.65 * (stats.get("hoverQBSpeed") or stats["qbSpeed"])
            if stats.get("qbJetDuration", 0.0) >= 0.38:
                eff_qb *= 1.07

    qb_rel_score = max(0.0, 1.0 - max(0.0, stats["qbReloadTime"] - 0.35) / 1.5)
    vert_score = min(1.15, stats.get("upwardSpeed", 250.0) / 360.0)
    s_spd = (
        0.50 * (eff_boost / NORM_REF["boostSpeed"])
        + 0.28 * (eff_qb / NORM_REF["qbSpeed"])
        + 0.14 * qb_rel_score
        + 0.08 * vert_score
    )
    # Heavyweight and Tank builds rely on Assault Boost for primary mobility (dsaBOSS #4)
    if is_tank or stats.get("totalWeight", 0) >= 80000:
        ab_score = min(1.15, stats.get("abSpeed", 400.0) / 510.0)
        ab_dur = 1.15 if infinite_en else min(1.15, stats.get("maxABDuration", 4.0) / 6.5)
        s_spd = 0.88 * s_spd + 0.08 * ab_score + 0.04 * ab_dur

    # Coral generators operate by redlining rather than passive Supply Efficiency
    if stats.get("generatorType") == "Coral":
        redline_factor = max(0.35, 1.25 - stats.get("enRedlineDelay", 3.5) / 4.2)
        post_ratio = min(1.0, stats.get("postRecoveryENSupply", 0) / max(1.0, stats["enCapacity"]))
        sup_adj_bonus = 0.08 if stats.get("coreSupplyAdj", 100) >= 106 else 0.0
        s_en = 0.35 * (stats["enCapacity"] / NORM_REF["enCapacity"]) + 0.35 * post_ratio + 0.30 * redline_factor + sup_adj_bonus
    else:
        eff_ratio = stats["enSupplyEfficiency"] / NORM_REF["enSupply"]
        eff_score = eff_ratio if eff_ratio <= 1.0 else 1.0 + 0.25 * (eff_ratio - 1.0)
        delay_score = max(0.0, 1.25 - stats.get("enRechargeDelay", 1.0) / 1.4)
        qb_en = float(stats.get("qbENConsumption") or 0.0)
        qb_eff_score = min(1.2, (stats["enCapacity"] / qb_en) / 5.5) if qb_en > 0 else 0.7
        s_en = (
            0.38 * eff_score
            + 0.20 * (stats["enCapacity"] / NORM_REF["enCapacity"])
            + 0.20 * max(0.0, 1.25 - stats["fullRechargeTime"] / NORM_REF["fullRecharge"])
            + 0.12 * delay_score
            + 0.10 * qb_eff_score
        )

    s_stag = (
        0.45 * (stats["impactPerSec"] / NORM_REF["ips"])
        + 0.55 * (stats["accImpactPerSec"] / NORM_REF["accIps"])
    )
    synergy = 0.52 + 0.48 * min(1.15, stats["rangeSynergy"])
    track_factor = 1.0 if stats.get("trackingFirearmCount", 1) == 0 else (0.78 + 0.22 * min(1.2, stats["targetTracking"] / 100.0))
    # Zero-inflation charged melee punish credit: only active in melee_rush / boss contexts
    is_punish_context = (
        archetype_id == "melee_rush"
        or preset_id == "pve_boss"
        or bool(mission and use_mission_preset and mission.get("preset_base") == "pve_boss")
    )
    eff_direct_dps = stats["directDps"] + (0.25 * float(stats.get("meleeChargeDirectBonus", 0.0)) if is_punish_context else 0.0)
    s_dmg = (
        0.48 * (stats["dps"] / NORM_REF["dps"])
        + 0.52 * (eff_direct_dps / NORM_REF["directDps"])
    ) * synergy * track_factor

    # Synergy & real-assembly adjustments (grounded in playlist guides)
    adj = 0.0

    # 1. Weight breakpoint: avoid 75k-80k deadweight cliff on non-Tank builds (scaled by speed priority)
    if stats.get("isDeadweight"):
        adj -= 0.08 * min(1.0, max(0.0, weights["speed"] / 65.0))

    # 2. Firing-stance penalty on Biped / RJ (max 1 hard-stance weapon for punish)
    eff_stance = stats.get("effectiveFiringStance", 0)
    if eff_stance >= 2:
        adj -= 0.09 * (eff_stance - 1)

    # 3. Stagger -> Punish completeness vs pure Energy/Direct damage
    has_stagger_punish = stats["accImpactPerSec"] >= 300.0 and stats["directDps"] >= 1800.0
    is_en_focused = stats.get("enWeaponRatio", 0.0) >= 0.45
    if has_stagger_punish:
        adj += 0.04
    elif is_en_focused and stats["dps"] >= 950.0:
        adj += 0.03

    # 4. Redundant double lunging melee, or sluggish/non-hover legs carrying lunging melee
    if stats.get("lungingMeleeCount", 0) >= 2:
        adj -= 0.05
    if is_tank and has_lunging_melee:
        adj -= 0.14
    elif is_tetra and has_lunging_melee:
        # Melee lunges break Tetrapod hover rhythm; ground boost/QB reload lag hurts close-range fights
        adj -= 0.06
    if not is_tank and has_lunging_melee and archetype_id != "melee_rush" and eff_boost < 315.0:
        # Close-range melee punishers still need agile ground speed even when classified as pulse_breaker
        adj -= 0.08

    # 5. Part-synergy matches
    if is_en_focused:
        en_spec = stats.get("enFirearmSpec", 100)
        if en_spec >= 140:
            adj += 0.10
        elif en_spec >= 120:
            adj += 0.06
        elif en_spec < 105:
            adj -= 0.04

    if stats.get("lungingMeleeCount", 0) >= 1:
        if stats.get("armsMeleeSpec", 100) >= 135:
            adj += 0.03
        mb = float(stats.get("meleeBoost", 0.0))
        if mb >= 350.0:
            # Keep the old +0.03 ceiling while scaling smoothly so FLUEGEL/GRIDWALKER/KIKAKU beat ALULA on melee builds
            adj += 0.03 * min(1.0, (mb - 350.0) / 370.0)
        elif not is_tank and mb < 280.0:
            adj -= 0.02

    non_melee_firearms = stats.get("trackingFirearmCount")
    if non_melee_firearms is None:
        non_melee_firearms = max(
            0,
            stats["equippedUnitCount"] - stats.get("meleeCount", 0) - stats.get("homingWeaponCount", 0) - stats.get("shieldCount", 0),
        )
    if non_melee_firearms >= 1 and stats.get("armsFirearmSpec", 100) < LOW_FIREARM_SPEC_THRESHOLD:
        # Low Firearm Spec arms (BASHO 53, WRECKER 26) hurt tracking whenever ranged guns/lasers do the work
        if stats.get("primaryRangeBand") in ("mid", "long") or is_en_focused:
            adj -= 0.10
        elif archetype_id != "melee_rush" or non_melee_firearms >= 2:
            adj -= 0.06
    elif non_melee_firearms >= 2 and stats.get("armsFirearmSpec", 100) >= 115:
        adj += 0.03

    if non_melee_firearms >= 1 and stats["rangeSynergy"] < 0.90:
        adj -= min(0.09, 0.06 * ((0.90 - stats["rangeSynergy"]) / 0.10))

    if not stats.get("hasShaoWei") and stats.get("recoilLoad", 0.0) > stats.get("armsRecoilControl", 100) * RECOIL_WARN_FACTOR:
        over_ratio = min(1.8, stats["recoilLoad"] / max(1.0, stats["armsRecoilControl"] * RECOIL_WARN_FACTOR) - 1.0)
        adj -= 0.035 * over_ratio

    if stats.get("akimboPair"):
        adj += 0.035 if stats.get("akimboPistol") else 0.02
    if stats.get("armRangeMismatch"):
        adj -= 0.035

    # Weapon Bay Tier-2 cognitive tax (swap rate, Overheat gauge, dual-side load);
    # wait_frac is intentionally omitted because u_arm/u_back already price reload wait time.
    bay_pairs = int(stats.get("bayPairCount", 0))
    if bay_pairs >= 1:
        prof = SWAP_PROFILES.get(stats.get("swapStyle", "balanced"), SWAP_PROFILES["balanced"])
        bay_tax = (
            0.04 * float(stats.get("baySwapPerSec", 0.0))
            + 0.012 * float(stats.get("bayOverheatSides", 0))
        ) * float(prof["tax_mult"])
        if bay_pairs >= 2:
            bay_tax *= 1.35
        adj -= bay_tax

    # Small conservative adjustments for charge EN trap (unless Infinite EN mission), charge burst, Burn, scan CD, and status recovery
    if stats.get("enChargeEnLoadPeak", 0) > 0 and not (mission or {}).get("infinite_en"):
        chg_eff = stats.get("enChargeSupplyEff", 9999)
        if chg_eff <= 100:
            adj -= 0.04
        elif chg_eff < 1500:
            adj -= 0.02
    if stats.get("hasBurn"):
        sh_b_now = float(((mission or {}).get("score_profile") or {}).get("shield_break_bonus", 0.0)) if use_mission_preset else 0.0
        adj += 0.025 if (preset_id == "pve_shield" or sh_b_now >= 0.08) else 0.015
    eff_good_chg = stats.get("goodChargeCount", 0) if is_punish_context else stats.get("goodRangedChargeCount", stats.get("goodChargeCount", 0))
    eff_best_chg = stats.get("bestChargeDirectDps", 0.0) if is_punish_context else stats.get("bestRangedChargeDirectDps", stats.get("bestChargeDirectDps", 0.0))
    if eff_good_chg >= 1 and eff_best_chg >= 900.0:
        adj += min(0.03, 0.015 * eff_good_chg)
    # Center single-window punish burst around ~5,800 so heavy bunkers (ASHMEAD) compete with light blades without inflating melee_rush over other archetypes
    if archetype_id == "melee_rush" and stats.get("lungingMeleeCount", 0) >= 1:
        punish_dmg = float(stats.get("bestMeleePunishDmg", 0.0))
        if punish_dmg > 0.0:
            adj += max(-0.03, min(0.045, 0.045 * ((punish_dmg - 5800.0) / 2500.0)))
    # Center mobile single-shot stagger burst around ~460 so high-impact mobile shots (Zimmerman) edge out fast-reload spam (Haldeman) without inflating archetypes
    mob_shot_imp = float(stats.get("bestMobileShotImpact", 0.0))
    if mob_shot_imp > 0.0:
        adj += max(-0.008, min(0.008, 0.008 * ((mob_shot_imp - 460.0) / 180.0)))
    # Mirror _unit_quick_score's stationary Chainsaw whiff penalty in score_build (extra against aerial/vertical bosses)
    if stats.get("hasChainsaw"):
        if is_aerial_mission(mission) or "vertical_mobility" in m_traits:
            adj -= 0.045
        elif archetype_id == "melee_rush":
            adj -= 0.035
    if (stats.get("homingWeaponCount", 0) >= 1) or bool((mission or {}).get("stealth_enemies")):
        scan_cd = float(stats.get("scanStandbyTime") or 0.0)
        if scan_cd > 0.0:
            # Smoothly ramp from +0.015 (<=4.5s) to -0.015 (>=10.2s) to avoid the old 5.0s cliff vs VERRILL (5.4s)
            adj += max(-0.015, min(0.015, 0.015 - 0.03 * max(0.0, (scan_cd - 4.5) / 5.7)))
    sys_rec = float(stats.get("systemRecovery") or 100.0)
    if 0.0 < sys_rec < 80.0:
        adj -= 0.015

    # 6. Mission-specific profile vs user-selected preset (avoid double-stacking)
    if mission:
        sp = mission.get("score_profile") or {}
        db = sp.get("defense_bias") or {}
        if db:
            mission_eff_ap = (
                db.get("kinetic", 0.33) * stats.get("effectiveAPKinetic", stats["effectiveAP"])
                + db.get("energy", 0.33) * stats.get("effectiveAPEnergy", stats["effectiveAP"])
                + db.get("explosive", 0.34) * stats.get("effectiveAPExplosive", stats["effectiveAP"])
            )
            adj += 0.06 * ((mission_eff_ap - stats["effectiveAP"]) / NORM_REF["effectiveAP"])

        terrain_tags = (mission.get("terrain") or {}).get("tags") or []
        if "tight_corridor" in terrain_tags:
            if stats.get("homingWeaponCount", 0) >= 3:
                adj -= 0.03
            if stats.get("verticalKineticCount", 0) >= 1:
                adj -= 0.08 * stats["verticalKineticCount"]

        if use_mission_preset:
            if is_aerial_mission(mission):
                manual_cnt = int(stats.get("manualShortAoeCount", 0))
                if manual_cnt >= 1:
                    adj -= min(0.10, 0.05 * manual_cnt)
                other_short_cnt = max(0, int(stats.get("shortNonTrackingCount", 0)) - manual_cnt)
                if other_short_cnt >= 1:
                    adj -= min(0.05, 0.025 * other_short_cnt)
                slow_cnt = int(stats.get("slowProjCount", 0))
                if slow_cnt >= 1:
                    adj -= min(0.08, 0.035 * slow_cnt)
                blast_cnt = int(stats.get("largeBlastCount", 0))
                if blast_cnt >= 1:
                    adj += min(0.05, 0.02 * blast_cnt)
                # Slow ACs cannot kite aerial bosses out of <130m melee pressure, so Close Assist matters
                if (is_tank or eff_boost < 310.0) and stats.get("trackingFirearmCount", 0) >= 1:
                    close_assist = float(stats.get("closeAssist", 55))
                    adj += max(-0.02, min(0.02, 0.02 * (close_assist - 55.0) / 15.0))
            is_arena = bool(mission.get("is_arena"))
            if not is_arena:
                ammo_imp = sp.get("ammo_importance", "medium")
                sustain_cnt = stats.get("sustainWeaponCount")
                low_volley_cnt = stats.get("lowVolleyCount", 0)
                if ammo_imp == "high" or mission.get("length") == "long":
                    if stats.get("lowAmmoCount", 0) >= 2:
                        adj -= 0.14
                    elif stats.get("lowAmmoCount", 0) == 1:
                        adj -= 0.05
                    # Penalize long-mission loadouts lacking any workhorse/melee sustain or stacking low-volley (<45 shot) cannons.
                    if sustain_cnt is not None and stats.get("equippedUnitCount", 0) >= 2:
                        if sustain_cnt == 0:
                            adj -= 0.14
                        if low_volley_cnt >= 3:
                            adj -= 0.10
                        elif low_volley_cnt == 2 and sustain_cnt < 2:
                            adj -= 0.04
                elif ammo_imp == "medium" and stats.get("lowAmmoCount", 0) >= 2:
                    adj -= 0.05

                aoe_b = float(sp.get("aoe_bonus", 0.0))
                eff_aoe_cnt = max(0, int(stats.get("aoeWeaponCount", 0)) - (int(stats.get("shortNonTrackingCount", 0)) if is_aerial_mission(mission) else 0))
                # Multi-lock homing missiles clear spread-out aerial waves as effectively as AoE blasts
                if is_aerial_mission(mission) and "aoe_clear" in m_traits:
                    eff_aoe_cnt = max(eff_aoe_cnt, int(stats.get("homingWeaponCount", 0)))
                if aoe_b > 0.0 and eff_aoe_cnt >= 1:
                    adj += aoe_b * min(1.5, 0.7 + 0.3 * eff_aoe_cnt)

            sh_b = float(sp.get("shield_break_bonus", 0.0))
            if sh_b > 0.0:
                # shortcut: PAInterference is an approximate proxy post-patch 1.05 (true shield-break HP multipliers are not in parts_data.json).
                pa = stats.get("maxPAInterference", 0.0)
                if pa >= 450.0:
                    adj += sh_b * 1.15
                elif pa >= 200.0:
                    adj += sh_b * 0.85
                elif pa >= 140.0:
                    adj += sh_b * 0.35
                elif sh_b >= 0.12:
                    adj -= 0.12
                # A second high-PA weapon halves overheat downtime while breaking shielded bosses
                if stats.get("paWeaponCount", 0) >= 2:
                    adj += sh_b * 0.35

            vert_b = float(sp.get("vertical_bonus", 0.0))
            is_heavy_brick = (
                stats.get("totalWeight", 0) > 85000
                and stats.get("boostSpeed", 0.0) < 305.0
                and stats.get("abSpeed", 0.0) < 420.0
            )
            if vert_b > 0.0:
                vert_delta = max(-0.5, min(1.2, (stats.get("upwardSpeed", 250.0) - 260.0) / 140.0))
                adj += vert_b * vert_delta
                if is_tetra and stats.get("hoverSpeed") and not has_lunging_melee and not is_heavy_brick:
                    adj += min(0.03, vert_b * 0.4)

            tank_pen = float(sp.get("tank_penalty", 0.0))
            if tank_pen > 0.0:
                if is_tank and eff_boost < 325.0:
                    adj -= tank_pen
                elif (not is_tank) and is_heavy_brick and tank_pen >= 0.04:
                    adj -= tank_pen * (1.4 if tank_pen >= 0.05 else 1.0)

            if is_arena:
                wk = sp.get("enemy_defense_weakness") or {}
                coral_adv = _arena_coral_advantage(mission)
                if wk or coral_adv != 0.0:
                    adj += 0.18 * (
                        float(wk.get("kinetic", 0.0)) * stats.get("kineticWeaponRatio", 0.0)
                        + float(wk.get("energy", 0.0)) * stats.get("energyWeaponRatio", stats.get("enWeaponRatio", 0.0))
                        + float(wk.get("explosive", 0.0)) * stats.get("explosiveWeaponRatio", 0.0)
                        + coral_adv * stats.get("coralWeaponRatio", 0.0)
                    )
                threats = mission.get("threat_flags") or ()
                if "is_melee_rush" in threats and stats.get("attitudeStability", 0) >= 1800:
                    adj += 0.02
                if "is_tank" in threats and eff_boost >= 335.0:
                    adj += 0.02
            else:
                en_res = float(sp.get("enemy_en_resist", 0.0))
                if en_res != 0.0:
                    # shortcut: applies a flat fight-wide EN adjustment; does not model weak-spot or phase-shield states.
                    adj -= 0.25 * en_res * stats.get("energyWeaponRatio", stats.get("enWeaponRatio", 0.0))

            if archetype_id:
                pref_archs = mission.get("preferred_archetypes") or []
                if archetype_id in pref_archs:
                    adj += 0.06
                    if (not is_arena) and pref_archs[0] == archetype_id:
                        adj += 0.03
                elif pref_archs:
                    adj -= 0.10
                    if (not is_arena) and archetype_id == "melee_rush" and ("aerial_mobility" in m_traits or float(sp.get("tank_penalty", 0.0)) >= 0.05):
                        adj -= 0.08

    if (not mission) or (not use_mission_preset):
        if preset_id == "pve_boss":
            if stats.get("meleeCount", 0) >= 1 and not is_tank:
                adj += 0.04
            if is_tank and eff_boost < 320.0:
                adj -= 0.07
            if eff_boost >= 325.0:
                adj += 0.03
        elif preset_id == "pve_mission":
            if stats.get("aoeWeaponCount", 0) >= 1:
                adj += 0.04
            if stats.get("lowAmmoCount", 0) >= 2:
                adj -= 0.11
            elif stats.get("lowAmmoCount", 0) == 1:
                adj -= 0.04
            sustain_cnt = stats.get("sustainWeaponCount")
            if sustain_cnt is not None and stats.get("equippedUnitCount", 0) >= 2:
                if sustain_cnt == 0:
                    adj -= 0.08
                if stats.get("lowVolleyCount", 0) >= 3:
                    adj -= 0.06
            if eff_boost >= 325.0:
                adj += 0.04
            elif is_tank and eff_boost < 310.0:
                adj -= 0.05
        elif preset_id == "pve_tank":
            if is_tank:
                adj += 0.12 if mission else 0.10
            elif is_tetra and stats["totalWeight"] >= 80000:
                adj += 0.04
            if archetype_id == "tank_juggernaut":
                adj += 0.07
        elif preset_id == "pve_shield":
            if stats.get("maxPAInterference", 0.0) >= 450.0:
                adj += 0.24
            elif stats.get("maxPAInterference", 0.0) >= 200.0:
                adj += 0.16
            elif stats.get("maxPAInterference", 0.0) >= 140.0:
                adj += 0.06
            else:
                adj -= 0.15
            if stats.get("paWeaponCount", 0) >= 2:
                adj += 0.07
            if archetype_id == "pulse_breaker":
                adj += 0.05
            if archetype_id == "pulse_breaker" and stats.get("maxPAInterference", 0.0) >= 200.0:
                adj += 0.14
            if stats.get("directDps", 0.0) >= 1700.0:
                adj += 0.04

    if archetype_id == "tetra_artillery":
        if is_tetra:
            adj += 0.03
        # Airborne Tetrapod prefers hover cannons/rifles rather than short-lunge melee or manual short-range throwers
        if stats.get("lungingMeleeCount", 0) >= 1:
            adj -= 0.08
        if stats.get("manualShortAoeCount", 0) >= 1:
            adj -= 0.08
    elif archetype_id == "missile_kite":
        if stats.get("homingWeaponCount", 0) >= 2 and eff_boost >= 325.0:
            adj += 0.06
        if stats["totalWeight"] > 75000 or eff_boost < 325.0:
            adj -= 0.12
        if stats.get("manualShortAoeCount", 0) >= 1:
            adj -= 0.08
    elif archetype_id == "energy_spec":
        if is_en_focused and stats.get("enFirearmSpec", 100) >= 120:
            adj += 0.08
    elif archetype_id == "melee_rush":
        if stats.get("lungingMeleeCount", 0) >= 1 and not is_tank:
            adj += 0.06
        if stats["totalWeight"] > 75000 or eff_boost < 325.0:
            adj -= 0.14
        elif eff_boost > 325.0:
            adj += 0.04 * min(1.0, (eff_boost - 325.0) / 25.0)
    elif archetype_id == "mid_kinetic":
        if stats.get("primaryRangeBand") == "mid" and not is_tank:
            adj += 0.05
        if stats["totalWeight"] > 75000 or eff_boost < 315.0:
            adj -= 0.08
        if stats.get("manualShortAoeCount", 0) >= 1:
            adj -= 0.05

    empty_penalty = 0.0
    if stats["equippedUnitCount"] < 4:
        empty_penalty = 0.08 * (4 - stats["equippedUnitCount"])

    eff_w_en = 0.0 if infinite_en else weights["en"]
    eff_weights = {**weights, "en": eff_w_en}
    total_w = sum(eff_weights.values())
    if total_w <= 0:
        eff_weights = {k: (0.0 if (infinite_en and k == "en") else 50.0) for k in weights}
        total_w = sum(eff_weights.values()) or 1.0
    raw = (
        eff_weights["ap"] * s_ap
        + eff_weights["stability"] * s_stab
        + eff_weights["speed"] * s_spd
        + eff_weights["en"] * s_en
        + eff_weights["stagger"] * s_stag
        + eff_weights["damage"] * s_dmg
    ) / total_w

    total = round((raw + adj - empty_penalty) * 100.0, 2)
    if not need_breakdown:
        return total, None
    breakdown = {
        "ap": round(s_ap * 100.0, 1),
        "stability": round(s_stab * 100.0, 1),
        "speed": round(s_spd * 100.0, 1),
        "en": round(s_en * 100.0, 1),
        "stagger": round(s_stag * 100.0, 1),
        "damage": round(s_dmg * 100.0, 1),
        "weights": eff_weights,
        "weighted_raw": round(raw * 100.0, 1),
        "adjustments": round(adj * 100.0, 1),
        "empty_penalty": round(-empty_penalty * 100.0, 1),
        "required_bonus": 0.0,
        "total": total,
    }
    return total, breakdown


def score_build(
    stats: dict[str, Any],
    weights: dict[str, float],
    preset_id: str = "pve_mission",
    archetype_id: str | None = None,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
) -> float:
    """Compute a normalized PvE composite score accounting for synergies, breakpoints, and stance."""
    return _score_components(stats, weights, preset_id, archetype_id, mission, use_mission_preset, need_breakdown=False)[0]


def score_build_breakdown(
    stats: dict[str, Any],
    weights: dict[str, float],
    preset_id: str = "pve_mission",
    archetype_id: str | None = None,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
) -> dict[str, Any] | None:
    """Return the per-category score breakdown matching score_build, or None if invalid."""
    return _score_components(stats, weights, preset_id, archetype_id, mission, use_mission_preset)[1]


def _explain_build(
    build: dict[str, str | None],
    stats: dict[str, Any],
    preset_id: str,
    archetype_id: str | None = None,
    baseline_stats: dict[str, Any] | None = None,
    mission: dict[str, Any] | None = None,
) -> list[str]:
    reasons: list[str] = []
    if archetype_id and archetype_id in ARCHETYPES:
        reasons.append(f"Archetype: {ARCHETYPES[archetype_id]['label']} ({stats['weightClass']}, {stats['totalWeight']:,})")

    if mission:
        sp = mission.get("score_profile") or {}
        if mission.get("is_arena"):
            opp_name = f"{mission['rank_label']} {mission['pilot_name']}"
            if sp.get("shield_break_bonus", 0.0) >= 0.08 and stats["maxPAInterference"] >= 140:
                pa_cnt_txt = f", {stats['paWeaponCount']}× PA weapons" if stats.get("paWeaponCount", 0) >= 2 else ""
                reasons.append(f"Breaks {opp_name}'s shield quickly (PA Interference {stats['maxPAInterference']:.0f}{pa_cnt_txt})")
            elif sp.get("shield_break_bonus", 0.0) >= 0.05 and stats["maxPAInterference"] >= 140:
                reasons.append(f"Good Pulse Armor pressure vs {opp_name} (PA Interference {stats['maxPAInterference']:.0f})")
            wk_def = (mission.get("enemy_stats") or {}).get("weakestDefense")
            ratio_map = {
                "Kinetic": stats.get("kineticWeaponRatio", 0.0),
                "Energy": stats.get("energyWeaponRatio", stats.get("enWeaponRatio", 0.0)),
                "Explosive": stats.get("explosiveWeaponRatio", 0.0),
            }
            if wk_def and ratio_map.get(wk_def, 0.0) >= 0.45:
                reasons.append(f"{wk_def} weapons exploit {opp_name}'s weakest defense ({wk_def})")
            if _arena_coral_advantage(mission) >= 0.12 and stats.get("coralWeaponRatio", 0.0) >= 0.25:
                reasons.append(f"Coral weapons bypass {opp_name}'s high defenses")
        else:
            req_w = [w for w in mission.get("required_weapons", []) if w in build.values()]
            if req_w:
                reasons.append(f"Equips required mission weapon: {', '.join(req_w)}")
            boss_name = (mission.get("boss") or {}).get("name") or mission["name"]
            if sp.get("shield_break_bonus", 0.0) >= 0.08 and stats["maxPAInterference"] >= 140:
                pa_cnt_txt = f", {stats['paWeaponCount']}× PA weapons" if stats.get("paWeaponCount", 0) >= 2 else ""
                reasons.append(f"Strong Pulse Shield break against {boss_name} (PA Interference {stats['maxPAInterference']:.0f}{pa_cnt_txt})")
            if sp.get("ammo_importance") == "high" or mission.get("length") == "long":
                sustain_ok = stats.get("sustainWeaponCount") is None or stats.get("sustainWeaponCount", 0) >= 1
                volley_ok = stats.get("lowVolleyCount", 0) <= 2
                if stats.get("lowAmmoCount", 0) == 0 and sustain_ok and volley_ok:
                    aoe_txt = " + AoE clear" if stats.get("aoeWeaponCount", 0) >= 1 else ""
                    reasons.append(f"Enough ammo for a long mission{aoe_txt}")
            if sp.get("vertical_bonus", 0.0) >= 0.05 and (stats.get("upwardSpeed", 0.0) >= 320 or stats.get("hoverSpeed")):
                reasons.append("Strong vertical/hover mobility for aerial terrain")
            en_res = float(sp.get("enemy_en_resist", 0.0))
            en_ratio = stats.get("energyWeaponRatio", stats.get("enWeaponRatio", 0.0))
            if en_res <= -0.15 and en_ratio >= 0.45:
                reasons.append(f"Energy weapons exploit {boss_name}'s low EN defense")
            elif en_res >= 0.15 and en_ratio >= 0.45:
                reasons.append(f"Note: {boss_name} has higher EN resistance — mixing Kinetic/Explosive helps")
    elif stats["maxPAInterference"] >= 200 and preset_id == "pve_shield":
        reasons.append(f"Fast Pulse Shield break (PA Interference {stats['maxPAInterference']:.0f})")

    if stats.get("enWeaponRatio", 0.0) >= 0.45 and stats.get("enFirearmSpec", 100) >= 120:
        bonus_pct = round((stats["enFirearmSpec"] - 100) * 0.5)
        reasons.append(f"Gen {build.get('generator')} (+{bonus_pct}% Energy dmg) + Core {build.get('core')} (Output Adj {stats['coreOutputAdj']})")
    elif (not (mission or {}).get("infinite_en")) and stats.get("generatorType") == "Coral" and stats.get("coreSupplyAdj", 100) >= 106:
        reasons.append(f"Coral Gen {build.get('generator')} + Core Supply Adj {stats['coreSupplyAdj']} for fast redline recovery")

    if stats.get("lungingMeleeCount", 0) >= 1 and stats.get("armsMeleeSpec", 100) >= 125:
        booster_name = build.get("booster")
        booster_melee_thrust = (
            float(CATALOG.get("Booster", booster_name).get("MeleeAttackThrust") or 0.0)
            if (booster_name and booster_name != "(NOTHING)")
            else 0.0
        )
        if stats.get("legType") != "Tank" and booster_melee_thrust >= 12000.0:
            reasons.append(f"Arms {build.get('arms')} (Melee {stats['armsMeleeSpec']}) + Booster {booster_name} amplify melee strikes")
        else:
            reasons.append(f"Arms {build.get('arms')} (Melee {stats['armsMeleeSpec']}) amplify melee strikes")

    if stats["accImpactPerSec"] >= STRONG_STAGGER_ACC_IPS and stats["directDps"] >= STRONG_PUNISH_DIRECT_DPS:
        reasons.append(f"Strong Stagger → Punish (Acc. Impact {stats['accImpactPerSec']:.0f}/s, Direct DPS {stats['directDps']:.0f})")
    elif stats["accImpactPerSec"] >= STRONG_STAGGER_ACC_IPS:
        reasons.append(f"Fast Stagger buildup (Acc. Impact {stats['accImpactPerSec']:.0f}/s)")
    elif stats["directDps"] >= STRONG_PUNISH_DIRECT_DPS:
        reasons.append(f"High Direct Hit burst ({stats['directDps']:.0f} DPS while staggered)")

    if stats["legType"] == "Tetrapod" and stats.get("hoverSpeed"):
        reasons.append(f"Tetrapod Hover speed {stats['hoverSpeed']:.0f}, negates heavy Firing Stance while hovering")
    elif stats["legType"] == "Tank":
        reasons.append(f"Tank legs AP {stats['ap']:,} / Stability {stats['attitudeStability']}, fires heavy weapons without stance lock")
    elif stats["boostSpeed"] >= 340:
        reasons.append(f"High mobility (Boost {stats['boostSpeed']:.0f}, QB {stats['qbSpeed']:.0f})")

    if stats["rangeSynergy"] >= 0.96 and build.get("fcs") and not stats.get("fcsRangeWarning"):
        reasons.append(f"FCS {build['fcs']} matches weapon range band")

    booster_name = build.get("booster")
    if stats.get("legType") != "Tank" and booster_name and booster_name != "(NOTHING)":
        b_info = CATALOG.get("Booster", booster_name)
        ab_thr = float(b_info.get("ABThrust") or 0.0)
        ml_thr = float(b_info.get("MeleeAttackThrust") or 0.0)
        if mission and mission.get("length") == "long" and ab_thr >= 9000.0:
            reasons.append(f"Booster {booster_name} boosts AB speed to trim S-Rank clear time")
        elif stats.get("lungingMeleeCount", 0) >= 1 and ml_thr >= 12000.0 and not any(booster_name in r for r in reasons):
            reasons.append(f"Booster {booster_name} maximizes melee lunge for Stagger punish")

    if len(reasons) < 5 and mission and (mission.get("is_arena") or mission.get("boss")):
        exp = build.get("expansion")
        if exp == "ASSAULT ARMOR":
            reasons.append("Expansion: ASSAULT ARMOR breaks shields/staggers (use PULSE ARMOR at start for No-Damage/S-Rank)")
        elif exp == "PULSE ARMOR":
            reasons.append("Expansion: PULSE ARMOR blocks opening salvos for zero AP damage")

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
            reasons.append("vs. current: " + ", ".join(deltas))

    if not reasons:
        reasons.append("Well-balanced within current Weight / EN Load limits.")
    return reasons[:5]


def _pick_expansion(
    allowed_expansions: list[str],
    preset_id: str,
    locked_exp: str | None,
    archetype_id: str | None = None,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
) -> str:
    if locked_exp is not None:
        return locked_exp
    sh_b = float(((mission or {}).get("score_profile") or {}).get("shield_break_bonus", 0.0))
    if mission and use_mission_preset and sh_b >= 0.08:
        pref = "ASSAULT ARMOR"
    elif preset_id == "pve_tank" or archetype_id == "tank_juggernaut":
        pref = "TERMINAL ARMOR"
    elif preset_id == "pve_shield":
        pref = "ASSAULT ARMOR"
    elif archetype_id and archetype_id in ARCHETYPES:
        pref = ARCHETYPES[archetype_id]["preferred_expansion"]
    else:
        pref = PRESETS.get(preset_id, PRESETS["pve_mission"])["preferred_expansion"]
    if pref in allowed_expansions:
        return pref
    for fallback in ("PULSE ARMOR", "ASSAULT ARMOR", "TERMINAL ARMOR", "PULSE PROTECTION"):
        if fallback in allowed_expansions:
            return fallback
    return "(NOTHING)"


def _pa_quick_bonus(
    u: dict[str, Any],
    preset_id: str,
    mission: dict[str, Any] | None,
    use_mission_preset: bool,
) -> float:
    if u.get("Description") == "Pulse Shield Launcher":
        return 0.0
    pa = u.get("_pa_interference", 0.0)
    if pa < 140.0:
        return 0.0
    mult = 1.15 if pa >= 450.0 else (0.85 if pa >= 200.0 else 0.35)
    if mission and use_mission_preset:
        sh_b = float((mission.get("score_profile") or {}).get("shield_break_bonus", 0.0))
        if sh_b <= 0.0:
            return 0.0
        return 130.0 * mult * min(1.5, sh_b / 0.16)
    if preset_id == "pve_shield" and ((not mission) or (not use_mission_preset)):
        return 120.0 * mult
    return 0.0


def _unit_quick_score(
    name: str,
    weights: dict[str, float],
    preset_id: str = "pve_mission",
    archetype_id: str | None = None,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
    include_pa_bonus: bool = True,
) -> float:
    if name == "(NOTHING)":
        return -50.0
    u = CATALOG.get("Unit", name)
    if u.get("_is_shield"):
        base = (weights["ap"] * 0.55 + weights["stability"] * 0.45) * (u.get("_shield_score", u.get("_damage_mit", 40.0)) / 100.0)
        return base - 15.0 if archetype_id in ("melee_rush", "tetra_artillery", "tank_juggernaut") else base

    # Blend charged direct DPS for lunging melee in melee_rush/boss so Pile Bunker/Lance enter beam search
    is_boss_ctx = preset_id == "pve_boss" or bool(mission and use_mission_preset and mission.get("preset_base") == "pve_boss")
    use_chg_melee = u.get("_is_lunging_melee") and (archetype_id == "melee_rush" or is_boss_ctx)
    eff_u_direct_dps = max(u["_direct_dps"], 0.5 * (u["_direct_dps"] + u.get("_chg_direct_dps", 0.0))) if use_chg_melee else u["_direct_dps"]
    s_dmg = 0.45 * u["_dps"] / 500.0 + 0.55 * eff_u_direct_dps / 850.0
    s_stag = 0.45 * u["_ips"] / 300.0 + 0.55 * u["_acc_ips"] / 180.0
    infinite_en = bool((mission or {}).get("infinite_en"))
    eff_w_en = 0.0 if infinite_en else weights["en"]
    cost = (u.get("Weight", 0.0) / 12000.0) * (weights["speed"] / 100.0) * 0.35 + (
        u.get("ENLoad", 0.0) / 900.0
    ) * (eff_w_en / 100.0) * 0.35
    score = (weights["damage"] * s_dmg + weights["stagger"] * s_stag) - cost * 35.0
    # Mirror score_build's mobile single-shot stagger burst term so beam search ranks Zimmerman alongside/above Haldeman
    if (
        u.get("ReloadType") == "Single Shot"
        and not u.get("_is_homing")
        and not u.get("_has_hard_stance")
        and not u.get("_is_low_pve_utility")
    ):
        shot_imp = u["_imp"] * u.get("_pve_hit_factor", 1.0)
        score += max(-12.0, min(12.0, 12.0 * ((shot_imp - 460.0) / 180.0)))

    # Universal PvE sanity adjustments
    if u.get("_is_vertical_kinetic"):
        terrain_tags = ((mission or {}).get("terrain") or {}).get("tags") or []
        if "tight_corridor" in terrain_tags:
            score -= 140.0  # Hits ceilings indoors
        elif not mission:
            score -= 60.0
    if u.get("_is_low_pve_utility"):
        score -= 110.0
    if mission:
        sp = mission.get("score_profile") or {}
        if name in (mission.get("required_weapons") or []):
            score += 240.0
        if use_mission_preset:
            if mission.get("is_arena"):
                if u.get("_is_coral"):
                    score += 120.0 * _arena_coral_advantage(mission)
                else:
                    wk = sp.get("enemy_defense_weakness") or {}
                    atk_key = (u.get("_atk_type") or "").lower()
                    if atk_key in wk:
                        score += 120.0 * float(wk[atk_key])
            else:
                if sp.get("ammo_importance") == "high" or mission.get("length") == "long":
                    if u.get("_is_low_ammo"):
                        score -= 85.0
                    elif u.get("_is_low_volley"):
                        score -= 30.0
                    elif u.get("_is_sustain_weapon") and (not u.get("_is_melee") or archetype_id not in ("tetra_artillery", "tank_juggernaut", "missile_kite", "mid_kinetic")):
                        score += 25.0
                aerial_m = is_aerial_mission(mission)
                m_traits_q = set(mission.get("recommended_traits") or [])
                aoe_b = float(sp.get("aoe_bonus", 0.0))
                if aoe_b > 0.0 and u.get("_has_aoe") and not (aerial_m and u.get("_is_short_non_tracking")):
                    score += 40.0 * (1.0 + aoe_b * 5.0)
                elif aoe_b > 0.0 and aerial_m and "aoe_clear" in m_traits_q and u.get("_is_homing"):
                    score += 35.0 * (1.0 + aoe_b * 5.0)
                en_res = float(sp.get("enemy_en_resist", 0.0))
                if en_res != 0.0 and u.get("_atk_type") == "Energy":
                    score -= 120.0 * en_res
                if aerial_m:
                    if u.get("_is_manual_short_aoe"):
                        score -= 70.0
                    elif u.get("_is_short_non_tracking"):
                        score -= 35.0
                    elif (not u.get("_is_homing")) and (not u.get("_is_melee")) and (u.get("Description") not in NON_TRACKING_DESCS):
                        if 0.0 < u.get("_bullet_speed", 0.0) <= 1200.0:
                            score -= 35.0
                        if u.get("_blast_radius", 0.0) >= 60.0:
                            score += 25.0
    if ((not mission) or (not use_mission_preset)) and preset_id == "pve_mission":
        if u.get("_is_low_ammo"):
            score -= 65.0
        elif u.get("_is_low_volley"):
            score -= 20.0
        elif u.get("_is_sustain_weapon") and (not u.get("_is_melee") or archetype_id not in ("tetra_artillery", "tank_juggernaut", "missile_kite", "mid_kinetic")):
            score += 18.0
        if u.get("_has_aoe"):
            score += 28.0
    if include_pa_bonus:
        score += _pa_quick_bonus(u, preset_id, mission, use_mission_preset)

    # Archetype-specific weapon affinity
    desc = u.get("Description") or ""
    raw_chg = u.get("ChgAttackPower")
    chg_atk = (float(raw_chg[0]) * float(raw_chg[1])) if isinstance(raw_chg, list) else float(raw_chg or 0.0)
    melee_punish_bonus = min(75.0, (chg_atk * (u.get("_chg_dh", u["_dh_adj"]) / 100.0)) / 120.0) if u.get("_is_melee") else 0.0

    if archetype_id == "melee_rush":
        if u.get("_is_lunging_melee"):
            # Agile melee rush favors true blades/bunkers over stationary Whip/Chainsaw trap on fast bosses
            whip_adj = -20.0 if name == "WB-0010 DOUBLE TROUBLE" else 25.0
            score += 90.0 + melee_punish_bonus + whip_adj
        elif u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score += 35.0
        elif u.get("_range_band") == "close":
            # Solo pistols shine akimbo; keep single-pistol affinity modest vs shotguns/SMGs
            if desc in AKIMBO_PISTOL_DESCS:
                score += 32.0 + 0.06 * u["_acc_ips"]
            else:
                score += 55.0 + 0.08 * u["_acc_ips"]
        elif desc in _MID_RIFLE_DESCS and u.get("_range_band") == "mid":
            score += 28.0
        elif u.get("_is_homing") and not u.get("_has_hard_stance"):
            score += 28.0 if u.get("Weight", 0.0) < 5000.0 else -35.0
        elif u.get("_range_band") == "long":
            score -= 35.0
        if u.get("Weight", 0.0) >= 5800.0:
            score -= 30.0
    elif archetype_id == "mid_kinetic":
        if u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score -= 45.0
        elif u.get("_is_manual_short_aoe"):
            score -= 45.0
        elif desc == "Shotgun" or desc in AKIMBO_PISTOL_DESCS:
            score -= 45.0
        elif u.get("_has_hard_stance") and desc != "Plasma Thrower":
            score += 22.0
        elif not u.get("_is_en_weapon") and u.get("_range_band") == "mid" and not u.get("_is_homing"):
            score += 55.0
        elif u.get("_is_homing"):
            score += 20.0
    elif archetype_id == "energy_spec":
        if u.get("_is_en_weapon"):
            score += 120.0
        elif u.get("_atk_type") == "Energy":
            score += 35.0
        elif u.get("_is_melee") and not u.get("_is_ranged_melee"):
            # Plasma Thrower (HMMR) works as a ranged defensive whip without breaking Energy Spec builds
            score += 0.0 if desc == "Plasma Thrower" else -55.0
        else:
            score -= 45.0
    elif archetype_id == "tetra_artillery":
        if u.get("_is_manual_short_aoe"):
            score -= 65.0
        elif u.get("_has_hard_stance") or u.get("_has_charge_stance"):
            score += 65.0
        if u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score -= 65.0
    elif archetype_id == "tank_juggernaut":
        if (not u.get("_is_manual_short_aoe")) and (u.get("_has_hard_stance") or u.get("Weight", 0.0) >= 4500.0):
            score += 55.0
        if u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score -= 90.0
    elif archetype_id == "missile_kite":
        if u.get("_is_homing"):
            score += 95.0 - (25.0 if u.get("Weight", 0.0) >= 6000.0 else 0.0)
        elif u.get("_range_band") in ("mid", "long") and not u.get("_has_hard_stance"):
            score += 45.0
        elif desc == "Shotgun" or u.get("_is_manual_short_aoe") or (u.get("_is_melee") and not u.get("_is_ranged_melee")):
            score -= 70.0
    elif archetype_id == "pulse_breaker":
        if u.get("_pa_interference", 0.0) >= 450.0:
            score += 155.0 if include_pa_bonus else 25.0
        elif u.get("_pa_interference", 0.0) >= 200.0:
            score += 120.0 if include_pa_bonus else 15.0
        elif u.get("_is_melee") and name != "WB-0010 DOUBLE TROUBLE":
            score += 35.0 + melee_punish_bonus
        elif u["_dh_adj"] >= 180.0 or u["_acc_ips"] >= 200.0:
            score += 35.0

    if ((not mission) or (not use_mission_preset)) and preset_id == "pve_boss":
        if u.get("_is_melee") and archetype_id not in ("tank_juggernaut", "missile_kite", "mid_kinetic"):
            score += 15.0 + 0.3 * melee_punish_bonus

    return score


def _resolve_mission_context(
    preset_id: str,
    custom_weights: dict[str, Any] | None,
    mission_id: str | None,
    use_mission_preset: bool,
    arena_id: str | None = None,
) -> tuple[str, dict[str, float], dict[str, Any] | None]:
    if mission_id and arena_id:
        raise ValueError("Cannot specify both mission_id and arena_id.")
    if preset_id not in PRESETS:
        preset_id = "pve_auto"
    mission = get_arena(arena_id) if arena_id else get_mission(mission_id)
    if mission and use_mission_preset:
        eff_preset = mission["preset_base"]
        base_w = dict(mission["weights"])
        if custom_weights:
            for k, v in custom_weights.items():
                if v is None:
                    continue
                try:
                    fv = float(v)
                except (TypeError, ValueError, OverflowError):
                    continue
                if math.isfinite(fv):
                    base_w[k] = fv
        weights = resolve_weights(eff_preset, base_w)
    else:
        eff_preset = preset_id
        weights = resolve_weights(eff_preset, custom_weights)
    return eff_preset, weights, mission


def _required_weapon_bonus(build: dict[str, str | None], req_names: list[str]) -> float:
    if not req_names:
        return 0.0
    equipped_units = {build.get(s) for s in UNIT_SLOTS}
    return 40.0 if any(r in equipped_units for r in req_names) else 0.0


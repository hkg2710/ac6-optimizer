"""Archetype-aware, constraint-safe PvE build optimizer for Armored Core VI."""

from __future__ import annotations

import math
from typing import Any

from .missions import get_mission, summarize_mission
from .stats import (
    ALL_SLOTS,
    CATALOG,
    FRAME_SLOTS,
    INNER_SLOTS,
    SLOT_TO_KIND,
    UNIT_SLOTS,
    analyze_build,
    compute_ac_stats,
    normalize_os_tuning,
)

PRESETS: dict[str, dict[str, Any]] = {
    "pve_auto": {
        "id": "pve_auto",
        "label": "Tự phân tích PvE",
        "description": "Tự phân tích kho đồ & part đã khóa để đề xuất các archetype PvE chuẩn meta (Stagger-Punish, Energy VE-20, Tetrapod Hover, Tank, Cơ động).",
        "weights": {"ap": 60, "speed": 65, "stagger": 85, "damage": 90, "en": 70, "stability": 60},
        "preferred_expansion": "ASSAULT ARMOR",
    },
    "pve_boss": {
        "id": "pve_boss",
        "label": "Boss / S-Rank",
        "description": "Ưu tiên phá Stagger nhanh + Direct Hit / Melee punish + cơ động cao để diệt boss và lấy S-Rank.",
        "weights": {"ap": 40, "speed": 75, "stagger": 95, "damage": 95, "en": 65, "stability": 50},
        "preferred_expansion": "ASSAULT ARMOR",
    },
    "pve_mission": {
        "id": "pve_mission",
        "label": "Cày Mission / Đa năng",
        "description": "Cân bằng AP, sát thương duy trì, nhiều đạn/AoE dọn lính, hồi EN mượt để qua màn dài ít tốn Repair Kit.",
        "weights": {"ap": 75, "speed": 65, "stagger": 70, "damage": 75, "en": 75, "stability": 65},
        "preferred_expansion": "PULSE ARMOR",
    },
    "pve_tank": {
        "id": "pve_tank",
        "label": "Tank / Brute-Force",
        "description": "Tối đa AP, Stability & tải trọng Tank (Bornemissza / VE-42B / Fortaleza), xả hỏa lực nặng không bị khựng.",
        "weights": {"ap": 100, "speed": 20, "stagger": 75, "damage": 95, "en": 55, "stability": 95},
        "preferred_expansion": "TERMINAL ARMOR",
    },
    "pve_shield": {
        "id": "pve_shield",
        "label": "Phá Shield (Pulse)",
        "description": "Ưu tiên vũ khí PA Interference cao (Pulse Gun / Pulse Blade / Kranich) kết hợp Direct Hit punish cho Balteus & boss có khiên.",
        "weights": {"ap": 55, "speed": 70, "stagger": 75, "damage": 90, "en": 75, "stability": 55},
        "preferred_expansion": "ASSAULT ARMOR",
    },
}

ARCHETYPES: dict[str, dict[str, Any]] = {
    "melee_rush": {
        "id": "melee_rush",
        "label": "Cận chiến Stagger & Melee",
        "leg_types": {"Bipedal", "Reverse-Joint"},
        "preferred_expansion": "ASSAULT ARMOR",
        "max_hard_stance": 1,
    },
    "mid_kinetic": {
        "id": "mid_kinetic",
        "label": "Song súng Tầm trung / S-Rank",
        "leg_types": {"Bipedal", "Reverse-Joint", "Tetrapod"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 1,
    },
    "energy_spec": {
        "id": "energy_spec",
        "label": "Chuyên gia Energy (VE-20)",
        "leg_types": {"Bipedal", "Tetrapod", "Reverse-Joint", "Tank"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 2,
    },
    "tetra_artillery": {
        "id": "tetra_artillery",
        "label": "Tetrapod Hover Pháo nặng",
        "leg_types": {"Tetrapod"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 4,
    },
    "tank_juggernaut": {
        "id": "tank_juggernaut",
        "label": "Tank Càn quét (Brute-Force)",
        "leg_types": {"Tank"},
        "preferred_expansion": "TERMINAL ARMOR",
        "max_hard_stance": 4,
    },
    "missile_kite": {
        "id": "missile_kite",
        "label": "Cơ động Missile / AoE",
        "leg_types": {"Reverse-Joint", "Bipedal", "Tetrapod"},
        "preferred_expansion": "PULSE ARMOR",
        "max_hard_stance": 0,
    },
    "pulse_breaker": {
        "id": "pulse_breaker",
        "label": "Phá Pulse Shield",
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
                except (TypeError, ValueError):
                    pass
    if sum(w.values()) <= 0:
        w = {k: 50.0 for k in w}
    return w


def score_build(
    stats: dict[str, Any],
    weights: dict[str, float],
    preset_id: str = "pve_mission",
    archetype_id: str | None = None,
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
) -> float:
    """Compute a normalized PvE composite score accounting for synergies, breakpoints, and stance."""
    if not stats["valid"]:
        return -1e9

    leg_type = stats.get("legType", "")
    is_tank = leg_type == "Tank"
    is_tetra = leg_type == "Tetrapod"

    s_ap = stats["effectiveAP"] / NORM_REF["effectiveAP"] + 0.08 * (stats["shieldMitigation"] / 100.0)
    s_stab = (stats["attitudeStability"] / NORM_REF["stability"]) + 0.12 * (stats["attitudeRecovery"] / 150.0)

    # Mobility: Tetrapod hover speed + QB duration matter in real play; Tank upward/QB reload lag matters
    eff_boost = stats["boostSpeed"]
    eff_qb = stats["qbSpeed"]
    if is_tetra and stats.get("hoverSpeed"):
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

    # Coral generators operate by redlining rather than passive Supply Efficiency
    if stats.get("generatorType") == "Coral":
        redline_factor = max(0.3, 1.15 - stats.get("enRedlineDelay", 3.5) / 4.2)
        post_ratio = min(1.0, stats.get("postRecoveryENSupply", 0) / max(1.0, stats["enCapacity"]))
        sup_adj_bonus = 0.08 if stats.get("coreSupplyAdj", 100) >= 106 else 0.0
        s_en = 0.35 * (stats["enCapacity"] / NORM_REF["enCapacity"]) + 0.35 * post_ratio + 0.30 * redline_factor + sup_adj_bonus
    else:
        s_en = (
            0.50 * (stats["enSupplyEfficiency"] / NORM_REF["enSupply"])
            + 0.25 * (stats["enCapacity"] / NORM_REF["enCapacity"])
            + 0.25 * max(0.0, 1.25 - stats["fullRechargeTime"] / NORM_REF["fullRecharge"])
        )

    s_stag = (
        0.45 * (stats["impactPerSec"] / NORM_REF["ips"])
        + 0.55 * (stats["accImpactPerSec"] / NORM_REF["accIps"])
    )
    synergy = 0.52 + 0.48 * min(1.15, stats["rangeSynergy"])
    track_factor = 0.78 + 0.22 * min(1.2, stats["targetTracking"] / 100.0)
    s_dmg = (
        0.48 * (stats["dps"] / NORM_REF["dps"])
        + 0.52 * (stats["directDps"] / NORM_REF["directDps"])
    ) * synergy * track_factor

    # Synergy & real-assembly adjustments (grounded in playlist guides)
    adj = 0.0

    # 1. Weight breakpoint: avoid 75k-80k deadweight cliff on non-Tank builds
    if stats.get("isDeadweight"):
        adj -= 0.08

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

    # 4. Redundant double lunging melee or Tank carrying lunging melee (Tanks have meleeBoost=0)
    if stats.get("lungingMeleeCount", 0) >= 2:
        adj -= 0.05
    if is_tank and stats.get("lungingMeleeCount", 0) >= 1:
        adj -= 0.14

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
        if stats.get("meleeBoost", 0.0) >= 350.0:
            adj += 0.03
        elif not is_tank and stats.get("meleeBoost", 0.0) < 280.0:
            adj -= 0.02

    non_melee_firearms = max(0, stats["equippedUnitCount"] - stats.get("meleeCount", 0) - stats.get("homingWeaponCount", 0))
    if non_melee_firearms >= 1 and stats.get("armsFirearmSpec", 100) < 80:
        # Low Firearm Spec arms (BASHO 53, WRECKER 26) hurt tracking whenever ranged guns/lasers do the work
        if stats.get("primaryRangeBand") in ("mid", "long") or is_en_focused:
            adj -= 0.10
        elif archetype_id != "melee_rush" or non_melee_firearms >= 2:
            adj -= 0.06
    elif non_melee_firearms >= 2 and stats.get("armsFirearmSpec", 100) >= 115:
        adj += 0.03

    if non_melee_firearms >= 1 and stats["rangeSynergy"] < 0.90:
        adj -= min(0.09, 0.06 * ((0.90 - stats["rangeSynergy"]) / 0.10))

    if stats.get("recoilLoad", 0.0) > stats.get("armsRecoilControl", 100) * 1.45:
        over_ratio = min(1.8, stats["recoilLoad"] / max(1.0, stats["armsRecoilControl"]) - 1.0)
        adj -= 0.035 * over_ratio

    # 6. Mission-specific profile (replaces generic preset bonuses to avoid double-stacking)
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

        ammo_imp = sp.get("ammo_importance", "medium")
        if ammo_imp == "high" or mission.get("length") == "long":
            if stats.get("lowAmmoCount", 0) >= 2:
                adj -= 0.14
            elif stats.get("lowAmmoCount", 0) == 1:
                adj -= 0.05
        elif ammo_imp == "medium" and stats.get("lowAmmoCount", 0) >= 2:
            adj -= 0.05

        aoe_b = float(sp.get("aoe_bonus", 0.0))
        if aoe_b > 0.0 and stats.get("aoeWeaponCount", 0) >= 1:
            adj += aoe_b * min(1.5, 0.7 + 0.3 * stats["aoeWeaponCount"])

        sh_b = float(sp.get("shield_break_bonus", 0.0))
        if sh_b > 0.0:
            pa = stats.get("maxPAInterference", 0.0)
            if pa >= 450.0:
                adj += sh_b * 1.15
            elif pa >= 200.0:
                adj += sh_b * 0.85
            elif pa >= 140.0:
                adj += sh_b * 0.35
            elif sh_b >= 0.12:
                adj -= 0.12

        vert_b = float(sp.get("vertical_bonus", 0.0))
        if vert_b > 0.0:
            vert_delta = max(-0.5, min(1.2, (stats.get("upwardSpeed", 250.0) - 260.0) / 140.0))
            adj += vert_b * vert_delta
            if is_tetra and stats.get("hoverSpeed"):
                adj += min(0.03, vert_b * 0.4)

        tank_pen = float(sp.get("tank_penalty", 0.0))
        if not use_mission_preset and preset_id == "pve_tank":
            if is_tank:
                adj += 0.12
        elif tank_pen > 0.0 and is_tank and eff_boost < 325.0:
            adj -= tank_pen

        terrain_tags = (mission.get("terrain") or {}).get("tags") or []
        if "tight_corridor" in terrain_tags and stats.get("homingWeaponCount", 0) >= 3:
            adj -= 0.03

        if use_mission_preset and archetype_id:
            pref_archs = mission.get("preferred_archetypes") or []
            if archetype_id in pref_archs:
                adj += 0.06
            elif pref_archs:
                adj -= 0.10
    elif preset_id == "pve_boss":
        if stats.get("meleeCount", 0) >= 1 and not is_tank:
            adj += 0.04
        if is_tank and eff_boost < 320.0:
            # Heavy tanks struggle to chase fast vertical bosses / S-Rank timers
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
        if eff_boost >= 325.0:
            adj += 0.04
        elif is_tank and eff_boost < 310.0:
            adj -= 0.05
    elif preset_id == "pve_tank":
        if is_tank:
            adj += 0.10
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
        if archetype_id == "pulse_breaker" and stats.get("maxPAInterference", 0.0) >= 200.0:
            adj += 0.06
        if stats.get("directDps", 0.0) >= 1700.0:
            adj += 0.04

    if archetype_id == "tetra_artillery":
        if is_tetra:
            adj += 0.03
        # Airborne Tetrapod prefers hover cannons/rifles rather than short-lunge melee or Plasma Thrower
        if stats.get("lungingMeleeCount", 0) >= 1:
            adj -= 0.08
    elif archetype_id == "missile_kite":
        if stats.get("homingWeaponCount", 0) >= 2 and eff_boost >= 325.0:
            adj += 0.06
        if stats["totalWeight"] >= 75000 or eff_boost < 325.0:
            adj -= 0.12
    elif archetype_id == "energy_spec":
        if is_en_focused and stats.get("enFirearmSpec", 100) >= 120:
            adj += 0.08
    elif archetype_id == "melee_rush":
        if stats.get("lungingMeleeCount", 0) >= 1 and not is_tank:
            adj += 0.06
        if stats["totalWeight"] >= 75000 or eff_boost < 325.0:
            adj -= 0.14
        elif eff_boost >= 340.0:
            adj += 0.04
    elif archetype_id == "mid_kinetic":
        if stats.get("primaryRangeBand") == "mid" and not is_tank:
            adj += 0.05
        if stats["totalWeight"] >= 76000 or eff_boost < 315.0:
            adj -= 0.08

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

    return round((raw + adj - empty_penalty) * 100.0, 2)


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
        reasons.append(f"Lối chơi: {ARCHETYPES[archetype_id]['label']} ({stats['weightClass']}, {stats['totalWeight']:,})")

    if mission:
        sp = mission.get("score_profile") or {}
        req_w = [w for w in mission.get("required_weapons", []) if w in build.values()]
        if req_w:
            reasons.append(f"Trang bị vũ khí đặc thù màn: {', '.join(req_w)}")
        boss_name = (mission.get("boss") or {}).get("name") or mission["name"]
        if sp.get("shield_break_bonus", 0.0) >= 0.08 and stats["maxPAInterference"] >= 140:
            reasons.append(f"Phá Pulse Shield của {boss_name} hiệu quả (PA Interference {stats['maxPAInterference']:.0f})")
        if sp.get("ammo_importance") == "high" or mission.get("length") == "long":
            if stats.get("lowAmmoCount", 0) == 0:
                aoe_txt = " + AoE dọn lính" if stats.get("aoeWeaponCount", 0) >= 1 else ""
                reasons.append(f"Đủ đạn đánh màn dài{aoe_txt}")
        if sp.get("vertical_bonus", 0.0) >= 0.05 and (stats.get("upwardSpeed", 0.0) >= 320 or stats.get("hoverSpeed")):
            reasons.append("Cơ động đứng/Hover tốt, hợp địa hình bay cao của màn")
    elif stats["maxPAInterference"] >= 200 and preset_id == "pve_shield":
        reasons.append(f"Phá Pulse Shield nhanh (PA Interference {stats['maxPAInterference']:.0f})")

    if stats.get("enWeaponRatio", 0.0) >= 0.45 and stats.get("enFirearmSpec", 100) >= 120:
        bonus_pct = round((stats["enFirearmSpec"] - 100) * 0.5)
        reasons.append(f"Gen {build.get('generator')} (+{bonus_pct}% Energy dmg) + Core {build.get('core')} (Output Adj {stats['coreOutputAdj']})")
    elif stats.get("generatorType") == "Coral" and stats.get("coreSupplyAdj", 100) >= 106:
        reasons.append(f"Coral Gen {build.get('generator')} + Core Supply Adj {stats['coreSupplyAdj']} hồi redline nhanh")

    if stats.get("lungingMeleeCount", 0) >= 1 and stats.get("armsMeleeSpec", 100) >= 125:
        reasons.append(f"Tay {build.get('arms')} (Melee {stats['armsMeleeSpec']}) + Booster {build.get('booster')} tối ưu đòn cận chiến")

    if stats["accImpactPerSec"] >= 420 and stats["directDps"] >= 1900:
        reasons.append(f"Stagger → Punish mạnh (Acc. Impact {stats['accImpactPerSec']:.0f}/s, Direct DPS {stats['directDps']:.0f})")
    elif stats["accImpactPerSec"] >= 420:
        reasons.append(f"Gây Stagger nhanh (Acc. Impact {stats['accImpactPerSec']:.0f}/s)")
    elif stats["directDps"] >= 1900:
        reasons.append(f"Direct Hit bùng nổ ({stats['directDps']:.0f} DPS khi staggered)")

    if stats["legType"] == "Tetrapod" and stats.get("hoverSpeed"):
        reasons.append(f"Tetrapod Hover {stats['hoverSpeed']:.0f} tốc độ bay, triệt tiêu khựng vũ khí nặng")
    elif stats["legType"] == "Tank":
        reasons.append(f"Chân Tank AP {stats['ap']:,} / Stability {stats['attitudeStability']} bắn vũ khí nặng không khựng")
    elif stats["boostSpeed"] >= 340:
        reasons.append(f"Cơ động cao (Boost {stats['boostSpeed']:.0f}, QB {stats['qbSpeed']:.0f})")

    if stats["rangeSynergy"] >= 0.96 and build.get("fcs"):
        reasons.append(f"FCS {build['fcs']} khớp tầm vũ khí")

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
            reasons.append("So với hiện tại: " + ", ".join(deltas))

    if not reasons:
        reasons.append("Cân bằng tối ưu trong giới hạn Weight / EN Load hiện có.")
    return reasons[:4]


def _pick_expansion(
    allowed_expansions: list[str],
    preset_id: str,
    locked_exp: str | None,
    archetype_id: str | None = None,
) -> str:
    if locked_exp is not None:
        return locked_exp
    if preset_id in ("pve_tank", "pve_shield", "pve_boss"):
        pref = PRESETS[preset_id]["preferred_expansion"]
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
            if name != "(NOTHING)" and name in excluded:
                raise ValueError(f"Part '{name}' ở slot '{slot}' đang vừa bị Khóa vừa nằm trong danh sách Loại trừ.")
            kind = SLOT_TO_KIND[slot]
            part = CATALOG.get(kind, name)
            if not part or (name != "(NOTHING)" and (kind, name) not in CATALOG.by_kind_name):
                raise ValueError(f"Part khóa không hợp lệ cho slot '{slot}': {name}")
            if slot == "booster" and name == "(NOTHING)":
                cands[slot] = ["(NOTHING)"]
                continue
            if not CATALOG.can_fit_slot(part, slot, weapon_bay):
                raise ValueError(f"Part '{name}' không thể gắn vào slot '{slot}' với cấu hình hiện tại.")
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

    if weapon_bay:
        for arm_s, back_s in (("rightArm", "rightBack"), ("leftArm", "leftBack")):
            for s, other in ((back_s, arm_s), (arm_s, back_s)):
                if s not in locked and "(NOTHING)" not in cands[s]:
                    if len(cands[s]) <= 1 and set(cands[s]).issubset(set(cands[other])):
                        cands[s].append("(NOTHING)")
    if locked.get("booster") == "(NOTHING)":
        cands["legs"] = [n for n in cands["legs"] if CATALOG.get("Legs", n).get("LegType") == "Tank"]
    elif locked.get("booster"):
        cands["legs"] = [n for n in cands["legs"] if CATALOG.get("Legs", n).get("LegType") != "Tank"]
    return cands


def _unit_quick_score(
    name: str,
    weights: dict[str, float],
    preset_id: str = "pve_mission",
    archetype_id: str | None = None,
    mission: dict[str, Any] | None = None,
) -> float:
    if name == "(NOTHING)":
        return -50.0
    u = CATALOG.get("Unit", name)
    if u.get("_is_shield"):
        base = (weights["ap"] * 0.55 + weights["stability"] * 0.45) * (u.get("_damage_mit", 40.0) / 100.0)
        return base - 15.0 if archetype_id in ("melee_rush", "tetra_artillery", "tank_juggernaut") else base

    s_dmg = 0.45 * u["_dps"] / 500.0 + 0.55 * u["_direct_dps"] / 850.0
    s_stag = 0.45 * u["_ips"] / 300.0 + 0.55 * u["_acc_ips"] / 180.0
    cost = (u.get("Weight", 0.0) / 12000.0) * (weights["speed"] / 100.0) * 0.35 + (
        u.get("ENLoad", 0.0) / 900.0
    ) * (weights["en"] / 100.0) * 0.35
    score = (weights["damage"] * s_dmg + weights["stagger"] * s_stag) - cost * 35.0

    # Universal PvE sanity adjustments
    if u.get("_is_vertical_kinetic"):
        score -= 140.0  # Hits ceilings indoors
    if u.get("_is_low_pve_utility"):
        score -= 110.0
    if mission:
        sp = mission.get("score_profile") or {}
        if name in (mission.get("required_weapons") or []):
            score += 240.0
        if sp.get("ammo_importance") == "high" or mission.get("length") == "long":
            if u.get("_is_low_ammo"):
                score -= 85.0
            if u.get("_has_aoe"):
                score += 40.0 * (1.0 + float(sp.get("aoe_bonus", 0.0)) * 5.0)
        sh_b = float(sp.get("shield_break_bonus", 0.0))
        if sh_b >= 0.08 and u.get("_pa_interference", 0.0) >= 200.0:
            score += 130.0 * min(1.5, u["_pa_interference"] / 500.0) * (sh_b / 0.16)
    elif preset_id == "pve_mission":
        if u.get("_is_low_ammo"):
            score -= 65.0
        if u.get("_has_aoe"):
            score += 28.0

    # Archetype-specific weapon affinity
    desc = u.get("Description") or ""
    raw_chg = u.get("ChgAttackPower")
    chg_atk = (float(raw_chg[0]) * float(raw_chg[1])) if isinstance(raw_chg, list) else float(raw_chg or 0.0)
    melee_punish_bonus = min(75.0, (chg_atk * (u["_dh_adj"] / 100.0)) / 120.0) if u.get("_is_melee") else 0.0

    if archetype_id == "melee_rush":
        if u.get("_is_melee") and not u.get("_is_ranged_melee"):
            # Agile melee rush favors true blades/bunkers over stationary Whip/Chainsaw trap on fast bosses
            whip_adj = -35.0 if desc == "Plasma Thrower" else (-20.0 if name == "WB-0010 DOUBLE TROUBLE" else 25.0)
            score += 90.0 + melee_punish_bonus + whip_adj
        elif u.get("_range_band") == "close":
            score += 55.0 + 0.08 * u["_acc_ips"]
        elif u.get("_is_homing") and not u.get("_has_hard_stance"):
            score += 28.0 if u.get("Weight", 0.0) < 5000.0 else -35.0
        elif u.get("_range_band") == "long":
            score -= 35.0
        if u.get("Weight", 0.0) >= 5800.0:
            score -= 30.0
    elif archetype_id == "mid_kinetic":
        if u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score -= 45.0
        elif desc == "Shotgun":
            score -= 45.0
        elif not u.get("_is_en_weapon") and u.get("_range_band") == "mid" and not u.get("_is_homing"):
            score += 55.0
        elif u.get("_has_hard_stance") and desc != "Plasma Thrower":
            score += 22.0
        elif u.get("_is_homing"):
            score += 20.0
    elif archetype_id == "energy_spec":
        if u.get("_is_en_weapon"):
            score += 120.0
        elif u.get("_atk_type") == "Energy":
            score += 35.0
        elif u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score -= 55.0
        else:
            score -= 45.0
    elif archetype_id == "tetra_artillery":
        if u.get("_has_hard_stance") or u.get("_has_charge_stance"):
            score += 65.0
        if u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score -= 65.0
    elif archetype_id == "tank_juggernaut":
        if u.get("_has_hard_stance") or u.get("Weight", 0.0) >= 4500.0:
            score += 55.0
        if u.get("_is_melee") and not u.get("_is_ranged_melee"):
            score -= 90.0
    elif archetype_id == "missile_kite":
        if u.get("_is_homing"):
            score += 95.0 - (25.0 if u.get("Weight", 0.0) >= 6000.0 else 0.0)
        elif u.get("_range_band") in ("mid", "long") and not u.get("_has_hard_stance"):
            score += 45.0
        elif desc == "Shotgun" or (u.get("_is_melee") and not u.get("_is_ranged_melee")):
            score -= 70.0
    elif archetype_id == "pulse_breaker":
        if u.get("_pa_interference", 0.0) >= 450.0:
            score += 155.0
        elif u.get("_pa_interference", 0.0) >= 200.0:
            score += 120.0
        elif u.get("_is_melee") and name != "WB-0010 DOUBLE TROUBLE":
            score += 35.0 + melee_punish_bonus
        elif u["_dh_adj"] >= 180.0 or u["_acc_ips"] >= 200.0:
            score += 35.0

    if not mission:
        if preset_id == "pve_shield" and u.get("_pa_interference", 0.0) >= 200.0 and archetype_id != "melee_rush":
            score += 120.0 * min(1.5, u["_pa_interference"] / 500.0)
        elif preset_id == "pve_boss" and u.get("_is_melee") and archetype_id not in ("tank_juggernaut", "missile_kite", "mid_kinetic"):
            score += 15.0 + 0.3 * melee_punish_bonus

    return score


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
        return {"weapon_weight_cap": 1e9, "weapon_en_cap": 1e9, "min_non_unit_weight": 0.0}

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
    min_non_unit_w = min(l["Weight"] + leg_bst_w(l) for l in leg_objs) + min_common_w

    return {
        "weapon_weight_cap": max(0.0, weapon_weight_cap),
        "weapon_en_cap": max(0.0, weapon_en_cap),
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
) -> list[tuple[str, str, str, str]]:
    """Beam-search diverse, synergistic 4-weapon loadouts for the target archetype."""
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

    ranked: dict[str, list[str]] = {}
    for slot in UNIT_SLOTS:
        pool = list(cands[slot])
        pool.sort(key=lambda n: _unit_quick_score(n, weights, preset_id, archetype_id, mission=mission), reverse=True)
        top = pool[:10]
        if len(pool) > 10:
            light = sorted(pool, key=lambda n: CATALOG.get("Unit", n).get("Weight", 0.0) + CATALOG.get("Unit", n).get("ENLoad", 0.0) * 8.0)[:4]
            for n in light:
                if n not in top:
                    top.append(n)
            for req in req_weapons:
                if req in pool and req not in top:
                    top.append(req)
        ranked[slot] = top if top else ["(NOTHING)"]

    def is_arm_only_bay_weapon(name: str) -> bool:
        u = CATALOG.get("Unit", name)
        return name != "(NOTHING)" and bool(u.get("RightArm") or u.get("LeftArm")) and not u.get("_is_melee")

    beam: list[tuple[float, tuple[str, ...]]] = [(0.0, ())]
    beam_width = 36
    for idx, slot in enumerate(UNIT_SLOTS):
        next_beam: list[tuple[float, tuple[str, ...]]] = []
        for acc_score, combo in beam:
            cur_stance = sum(1 for n in combo if CATALOG.get("Unit", n).get("_has_hard_stance"))
            cur_lunging = sum(
                1 for n in combo
                if CATALOG.get("Unit", n).get("_is_melee") and not CATALOG.get("Unit", n).get("_is_ranged_melee")
            )
            cur_shotguns = sum(1 for n in combo if CATALOG.get("Unit", n).get("Description") == "Shotgun")
            cur_bay_guns = sum(
                1 for s_i, n in enumerate(combo)
                if UNIT_SLOTS[s_i] in ("rightBack", "leftBack") and is_arm_only_bay_weapon(n)
            )
            cur_pulse = sum(1 for n in combo if CATALOG.get("Unit", n).get("_pa_interference", 0.0) >= 200.0)
            cur_w = sum(CATALOG.get("Unit", n).get("Weight", 0.0) for n in combo)
            cur_en = sum(CATALOG.get("Unit", n).get("ENLoad", 0.0) for n in combo)

            for name in ranked[slot]:
                if slot == "rightBack" and name != "(NOTHING)" and name == combo[0]:
                    continue
                if slot == "leftBack" and name != "(NOTHING)" and name == combo[1]:
                    continue

                u = CATALOG.get("Unit", name)
                is_locked_slot = slot in locked and locked[slot] == name

                if not is_locked_slot:
                    if cur_w + u.get("Weight", 0.0) > budget["weapon_weight_cap"] or cur_en + u.get("ENLoad", 0.0) > budget["weapon_en_cap"]:
                        continue
                    if u.get("_has_hard_stance") and (cur_stance + 1) > stance_cap:
                        continue
                    is_lunging = bool(u.get("_is_melee") and not u.get("_is_ranged_melee"))
                    if is_lunging and cur_lunging >= 1:
                        prev_names = set(combo)
                        if "VE-67LLA" not in prev_names and name != "VE-67LLA":
                            continue
                    if u.get("Description") == "Shotgun" and cur_shotguns >= 2:
                        continue
                    # Cap Weapon Bay arm-guns in back slots to at most 1 (shoulders should carry missiles/cannons/melee)
                    if slot in ("rightBack", "leftBack") and is_arm_only_bay_weapon(name) and cur_bay_guns >= 1:
                        continue
                    # Pulse breaker wants 1-2 pulse weapons + 2 direct-hit punishers, never 4 bubble guns
                    if archetype_id == "pulse_breaker" and u.get("_pa_interference", 0.0) >= 200.0 and cur_pulse >= 2:
                        continue

                s = _unit_quick_score(name, weights, preset_id, archetype_id, mission=mission)
                if archetype_id in ("melee_rush", "missile_kite", "mid_kinetic") and name != "(NOTHING)":
                    est_total = cur_w + u.get("Weight", 0.0) + budget["min_non_unit_weight"]
                    if est_total > 75000.0:
                        s -= min(45.0, (est_total - 75000.0) / 300.0)
                if idx >= 1 and name != "(NOTHING)":
                    prev_units = [CATALOG.get("Unit", p) for p in combo if p != "(NOTHING)"]
                    has_high_stagger = any(pu["_acc_ips"] >= 160 for pu in prev_units)
                    is_lunging = bool(u.get("_is_melee") and not u.get("_is_ranged_melee"))
                    if is_lunging and has_high_stagger:
                        s += 45.0
                    if u.get("_dh_adj", 100.0) >= 190.0 and has_high_stagger:
                        s += 30.0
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
            for enforce_stance in (True, False):
                for acc_score, combo in beam:
                    cur_stance = sum(1 for n in combo if CATALOG.get("Unit", n).get("_has_hard_stance"))
                    for name in fb_pool:
                        if (slot == "rightBack" and name != "(NOTHING)" and name == combo[0]) or (
                            slot == "leftBack" and name != "(NOTHING)" and name == combo[1]
                        ):
                            continue
                        u = CATALOG.get("Unit", name)
                        is_locked_slot = slot in locked and locked[slot] == name
                        if enforce_stance and not is_locked_slot and u.get("_has_hard_stance") and (cur_stance + 1) > stance_cap:
                            continue
                        next_beam.append((acc_score + _unit_quick_score(name, weights, preset_id, archetype_id, mission=mission), combo + (name,)))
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
            return any(u.get("_is_melee") and not u.get("_is_ranged_melee") for u in us)
        if archetype_id == "pulse_breaker":
            return any(u.get("_pa_interference", 0.0) >= 200.0 for u in us)
        return True

    chosen: list[tuple[str, str, str, str]] = []
    seen_set: set[tuple[str, str, str, str]] = set()
    for strict in (True, False):
        for _, combo in beam:
            c4 = (combo[0], combo[1], combo[2], combo[3])
            if c4 in seen_set:
                continue
            if strict and not fits_archetype_identity(c4):
                continue
            if len(chosen) < 3 or all(sum(a != b for a, b in zip(c4, prev)) >= 2 for prev in chosen[:10]):
                chosen.append(c4)
                seen_set.add(c4)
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
    if not chosen and lightest not in seen_set and (lightest[0] == "(NOTHING)" or lightest[0] != lightest[2]) and (lightest[1] == "(NOTHING)" or lightest[1] != lightest[3]):
        chosen.append(lightest)
    return chosen


def _detect_lock_boosted_archetypes(locked: dict[str, str | None]) -> list[str]:
    boost: list[str] = []
    locked_units = [CATALOG.get("Unit", locked[s]) for s in UNIT_SLOTS if locked.get(s) and locked[s] != "(NOTHING)"]
    if any(u.get("_is_melee") and not u.get("_is_ranged_melee") for u in locked_units):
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
    all_unit_names = set(cands["rightArm"]) | set(cands["leftArm"]) | set(cands["rightBack"]) | set(cands["leftBack"])
    all_units = [CATALOG.get("Unit", n) for n in all_unit_names if n != "(NOTHING)"]

    has_lunging_melee = any(u.get("_is_melee") and not u.get("_is_ranged_melee") for u in all_units)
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
    lunging_melee = sum(1 for u in off if u.get("_is_melee") and not u.get("_is_ranged_melee"))
    homing_cnt = sum(1 for u in off if u.get("_is_homing"))
    recoil_load = sum(u.get("_recoil_load", 0.0) for u in off)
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
        "w_close": w_close,
        "w_mid": w_mid,
        "w_long": w_long,
        "w_msl": w_msl,
        "pure_missile_or_flame": all(u.get("_is_homing") or u["Name"] == "WB-0000 BAD COOK" for u in off) if off else False,
    }


def _select_frame_inner_for_weapons(
    cands: dict[str, list[str]],
    wp: dict[str, Any],
    archetype_id: str,
    weights: dict[str, float],
) -> dict[str, list[str]]:
    """Select synergy-matched Frame + Inner candidates for a specific 4-weapon loadout."""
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
        if archetype_id in ("melee_rush", "missile_kite", "mid_kinetic"):
            # Bias agile archetypes toward Midweight/Lightweight legs able to stay <75k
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
        recoil_bonus = a["RecoilControl"] * (0.7 if wp["recoil_load"] > 120 else 0.2)
        return a["FirearmSpecialization"] * 1.35 + recoil_bonus + weights["ap"] * a["AP"] / 3000.0

    arms_picked = sorted(feasible_arms, key=arm_key, reverse=True)[:5]
    for extra in (
        sorted(feasible_arms, key=lambda n: CATALOG.get("Arms", n)["Weight"])[:2]
        + sorted(feasible_arms, key=lambda n: CATALOG.get("Arms", n)["ArmsLoadLimit"], reverse=True)[:2]
    ):
        if extra not in arms_picked:
            arms_picked.append(extra)

    # FCS: match range weights of the actual 4 weapons
    tot_r = max(1.0, wp["w_close"] + wp["w_mid"] + wp["w_long"] + wp["w_msl"])
    fc, fm, fl, fmsl = wp["w_close"] / tot_r, wp["w_mid"] / tot_r, wp["w_long"] / tot_r, wp["w_msl"] / tot_r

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
        base = g["ENOutput"] / 4000.0 + g["ENCapacity"] / 3500.0 + g["ENRecharge"] / 1200.0
        if wp["en_ratio"] >= 0.35:
            base += max(0.0, (g["EnergyFirearmSpec"] - 100.0) / 18.0)
        if archetype_id in ("melee_rush", "missile_kite") and g.get("GeneratorType") == "Internal combustion":
            base += 0.9
        if archetype_id == "tetra_artillery" and g.get("GeneratorType") == "Coral":
            base += 0.6
        return base

    gens_picked = sorted(cands["generator"], key=gen_key, reverse=True)[:5]
    for extra in sorted(cands["generator"], key=lambda n: CATALOG.get("Generator", n)["ENOutput"], reverse=True)[:2]:
        if extra not in gens_picked:
            gens_picked.append(extra)

    # Core: always retain OutputAdj leaders (for VE-20B/C), SupplyAdj leaders (for Coral), BoosterEff leaders, AP & light
    cores_pool = cands["core"]
    cores_picked: list[str] = []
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

    # Head: balanced AP, Stability, lightweight
    heads_pool = cands["head"]
    heads_picked = sorted(
        heads_pool,
        key=lambda n: weights["ap"] * CATALOG.get("Head", n)["AP"] / 1500.0 + weights["stability"] * CATALOG.get("Head", n)["AttitudeStability"] / 500.0,
        reverse=True,
    )[:4]
    light_h = min(heads_pool, key=lambda n: CATALOG.get("Head", n)["Weight"])
    if light_h not in heads_picked:
        heads_picked.append(light_h)

    return {
        "legs": legs_picked,
        "arms": arms_picked,
        "fcs": fcs_picked,
        "generator": gens_picked,
        "core": cores_picked,
        "booster": boosters_picked,
        "head": heads_picked,
    }


def _matching_core_for_gen(gen_name: str, cores: list[str]) -> str:
    g = CATALOG.get("Generator", gen_name)
    if g.get("GeneratorType") == "Coral":
        return max(cores, key=lambda c: CATALOG.get("Core", c)["GeneratorSupplyAdj"])
    if g.get("EnergyFirearmSpec", 100) >= 120:
        return max(cores, key=lambda c: CATALOG.get("Core", c)["GeneratorOutputAdj"])
    return cores[0]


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
) -> list[tuple[float, dict[str, str | None], dict[str, Any], str | None]]:
    """Multi-seed coordinate-ascent optimizer pairing Generator+Core+Booster+FCS to the weapons."""
    wp = _weapon_profile(weapons)
    arch = archetype_id or "mid_kinetic"
    sel = _select_frame_inner_for_weapons(cands, wp, arch, weights)
    if not sel["legs"]:
        return []

    results: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]] = []
    seen_local: set[tuple[Any, ...]] = set()

    arms_light = sorted(sel["arms"], key=lambda a: CATALOG.get("Arms", a)["Weight"])
    heads_light = sorted(sel["head"], key=lambda h: CATALOG.get("Head", h)["Weight"])
    cores_out = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["GeneratorOutputAdj"], reverse=True)
    cores_sup = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["GeneratorSupplyAdj"], reverse=True)
    cores_light = sorted(sel["core"], key=lambda c: CATALOG.get("Core", c)["Weight"])
    gens_out = sorted(sel["generator"], key=lambda g: CATALOG.get("Generator", g)["ENOutput"], reverse=True)
    coral_gens = [g for g in sel["generator"] if CATALOG.get("Generator", g).get("GeneratorType") == "Coral"]
    best_en_spec_gen = max(sel["generator"], key=lambda g: CATALOG.get("Generator", g).get("EnergyFirearmSpec", 100))

    # Build up to 6 unique synergistic (core, generator) seed pairs
    raw_cg_seeds: list[tuple[str, str]] = [
        (_matching_core_for_gen(g, sel["core"]), g) for g in sel["generator"][:3]
    ]
    raw_cg_seeds.append((cores_out[0], gens_out[0]))
    if wp["en_ratio"] >= 0.35:
        raw_cg_seeds.append((cores_out[0], best_en_spec_gen))
    if coral_gens:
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
            st = compute_ac_stats(cand_build, os_tuning)
        except ValueError:
            return None
        sc = (
            score_build(st, weights, preset_id, archetype_id, mission=mission, use_mission_preset=use_mission_preset)
            if st["valid"]
            else -1e9
        )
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
            # Try recovering feasibility with high-OutputAdj/light core, lightest arms/head, higher-output generator, or low-EN booster/FCS
            b_low_en = min(b_list, key=lambda b: (CATALOG.get("Booster", b).get("ENLoad", 0.0), CATALOG.get("Booster", b).get("Weight", 0.0)))
            f_low_en = min(sel["fcs"], key=lambda f: (CATALOG.get("FCS", f).get("ENLoad", 0.0), CATALOG.get("FCS", f).get("Weight", 0.0)))
            b_tries = [b_list[0]] if b_low_en == b_list[0] else [b_list[0], b_low_en]
            f_tries = [sel["fcs"][0]] if f_low_en == sel["fcs"][0] else [sel["fcs"][0], f_low_en]
            rec_seed: dict[str, str | None] = {
                "rightArm": weapons[0],
                "leftArm": weapons[1],
                "rightBack": weapons[2],
                "leftBack": weapons[3],
                "head": heads_light[0],
                "core": cores_out[0],
                "arms": sel["arms"][0],
                "legs": leg,
                "booster": b_list[0],
                "fcs": sel["fcs"][0],
                "generator": gens_out[0],
                "expansion": exp_name,
            }
            recovered = False
            for g_try in dict.fromkeys([cg_seeds[0][1]] + gens_out):
                for c_try in dict.fromkeys([cg_seeds[0][0], cores_out[0]] + cores_light[:2]):
                    for a_try in dict.fromkeys((sel["arms"][0], arms_light[0])):
                        for b_try in b_tries:
                            for f_try in f_tries:
                                rec_seed["generator"] = g_try
                                rec_seed["core"] = c_try
                                rec_seed["arms"] = a_try
                                rec_seed["booster"] = b_try
                                rec_seed["fcs"] = f_try
                                ev = eval_build(rec_seed)
                                if ev is not None and ev[1]["valid"]:
                                    valid_seeds.append((ev[0], rec_seed, ev[1]))
                                    recovered = True
                                    break
                            if recovered:
                                break
                        if recovered:
                            break
                    if recovered:
                        break
                if recovered:
                    break
            if not valid_seeds:
                continue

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

                # Joint (core, generator) scan after pass 0 to escape 1-slot local optima
                if pass_idx == 0 and len(sel["core"]) >= 2 and len(sel["generator"]) >= 2:
                    best_pair = (cur["core"], cur["generator"])
                    best_sc = cur_score
                    best_st = cur_stats
                    orig_c, orig_g = best_pair
                    for c_try in sel["core"][:4]:
                        for g_try in sel["generator"][:4]:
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

            sig = _build_signature(cur)
            if sig not in seen_local:
                seen_local.add(sig)
                results.append((cur_score, cur, cur_stats, archetype_id))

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
    pool: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]],
    top_k: int = 5,
    prefer_archetype_spread: bool = True,
) -> list[tuple[float, dict[str, str | None], dict[str, Any], str | None]]:
    """Select top_k genuinely distinct builds across archetypes, always sorted by score descending."""
    pool.sort(key=lambda x: x[0], reverse=True)
    chosen: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]] = []
    seen_sigs: set[tuple[Any, ...]] = set()
    used_archs: set[str] = set()

    if prefer_archetype_spread and pool:
        top_score = pool[0][0]
        floor = top_score * 0.78 if top_score >= 0 else top_score * 1.22
        # First take the strongest representative from each distinct archetype (within reasonable quality floor)
        for item in pool:
            if len(chosen) >= top_k:
                break
            aid = item[3] or ""
            sig = _build_signature(item[1])
            if sig in seen_sigs or aid in used_archs:
                continue
            if item[0] < floor and len(chosen) >= 2:
                continue
            if all(_build_diff_count(item[1], c[1]) >= 2 for c in chosen):
                chosen.append(item)
                seen_sigs.add(sig)
                used_archs.add(aid)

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


def _infer_archetype_id(stats: dict[str, Any]) -> str:
    if stats.get("paWeaponCount", 0) >= 1 and stats.get("maxPAInterference", 0) >= 450:
        return "pulse_breaker"
    if stats.get("enWeaponRatio", 0.0) >= 0.45 and stats.get("enFirearmSpec", 100) >= 120:
        return "energy_spec"
    if stats.get("lungingMeleeCount", 0) >= 1 and stats.get("legType") != "Tank":
        return "melee_rush"
    if stats.get("legType") == "Tetrapod" and (stats.get("hardStanceCount", 0) >= 1 or stats.get("chargeStanceCount", 0) >= 1):
        return "tetra_artillery"
    if stats.get("legType") == "Tank":
        return "tank_juggernaut"
    if stats.get("homingWeaponCount", 0) >= 2 and stats.get("primaryRangeBand") in ("missile", "long"):
        return "missile_kite"
    return "mid_kinetic"


def _resolve_mission_context(
    preset_id: str,
    custom_weights: dict[str, Any] | None,
    mission_id: str | None,
    use_mission_preset: bool,
) -> tuple[str, dict[str, float], dict[str, Any] | None]:
    if preset_id not in PRESETS:
        preset_id = "pve_auto"
    mission = get_mission(mission_id)
    if mission and use_mission_preset:
        eff_preset = mission["preset_base"]
        base_w = custom_weights if custom_weights else mission["weights"]
        weights = resolve_weights(eff_preset, base_w)
    else:
        eff_preset = preset_id
        weights = resolve_weights(eff_preset, custom_weights)
    return eff_preset, weights, mission


def _mission_required_info(
    mission: dict[str, Any] | None,
    cands: dict[str, list[str]],
    excluded_set: set[str],
) -> tuple[list[str], list[str]]:
    if not mission:
        return [], []
    req_list = list(mission.get("required_weapons") or [])
    if not req_list:
        return [], []
    avail_in_cands = {n for s in UNIT_SLOTS for n in cands[s] if n != "(NOTHING)"}
    available: list[str] = []
    warnings: list[str] = []
    for req in req_list:
        if req in avail_in_cands:
            available.append(req)
        elif req in excluded_set:
            warnings.append(f"Màn {mission['name']} khuyến nghị bắt buộc {req}, nhưng bạn đang loại trừ (Exclude) part này.")
        else:
            warnings.append(f"Màn {mission['name']} khuyến nghị bắt buộc {req} (chưa có trong kho đồ hoặc đang bị khóa slot chặn).")
    return available, warnings


def _required_weapon_bonus(build: dict[str, str | None], req_names: list[str]) -> float:
    if not req_names:
        return 0.0
    equipped_units = {build.get(s) for s in UNIT_SLOTS}
    return 40.0 if any(r in equipped_units for r in req_names) else 0.0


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
) -> dict[str, Any]:
    """Run archetype-aware PvE optimization and return Top K diverse builds + analysis."""
    eff_preset, weights, mission = _resolve_mission_context(preset_id, custom_weights, mission_id, use_mission_preset)
    mission_summary = summarize_mission(mission) if mission else None
    os_t = normalize_os_tuning(os_tuning)
    locked_clean = {k: v for k, v in (locked or {}).items() if k in ALL_SLOTS and v}
    excluded_set = set(excluded or [])
    allowed_legs = set(leg_types) if leg_types else None

    try:
        cands = _build_candidates(owned, locked_clean, excluded_set, allowed_legs, os_t["weapon_bay"])
    except ValueError as exc:
        return {
            "builds": [],
            "preset": eff_preset,
            "weights": weights,
            "baseline": None,
            "mission": mission_summary,
            "mission_warnings": [],
            "error": str(exc),
        }
    for slot in ("head", "core", "arms", "legs", "fcs", "generator"):
        if not cands[slot]:
            return {
                "builds": [],
                "preset": eff_preset,
                "weights": weights,
                "baseline": None,
                "mission": mission_summary,
                "mission_warnings": [],
                "error": f"Không có part hợp lệ nào cho slot '{slot}' sau khi áp dụng bộ lọc/loại trừ.",
            }

    req_avail, mission_warnings = _mission_required_info(mission, cands, excluded_set)
    lock_boosted = set(_detect_lock_boosted_archetypes(locked_clean))
    baseline = None
    baseline_stats = None
    if current_build and all(current_build.get(s) for s in ("head", "core", "arms", "legs", "fcs", "generator")):
        try:
            baseline_stats = compute_ac_stats(current_build, os_t)
            base_arch = _infer_archetype_id(baseline_stats)
            base_sc = None
            if baseline_stats["valid"]:
                base_sc = score_build(baseline_stats, weights, eff_preset, archetype_id=base_arch, mission=mission, use_mission_preset=use_mission_preset)
                base_sc = round(base_sc + _required_weapon_bonus(current_build, req_avail), 2)
                if eff_preset == "pve_auto" and base_arch in lock_boosted:
                    base_sc = round(base_sc + 6.0, 2)
            baseline = {
                "build": current_build,
                "stats": baseline_stats,
                "score": base_sc,
                "analysis": analyze_build(current_build, baseline_stats, os_t),
            }
        except ValueError:
            baseline = None

    active_archetypes = _select_active_archetypes(
        cands, eff_preset, locked_clean, mission=mission, use_mission_preset=use_mission_preset
    )
    all_results: list[tuple[float, dict[str, str | None], dict[str, Any], str | None]] = []

    loadouts_per_arch = 4 if len(active_archetypes) >= 4 else 6
    for aid in active_archetypes:
        exp_name = _pick_expansion(cands["expansion"], eff_preset, locked_clean.get("expansion"), archetype_id=aid)
        w_loadouts = _generate_weapon_loadouts(
            cands, weights, max_loadouts=loadouts_per_arch, preset_id=eff_preset, archetype_id=aid, locked=locked_clean, mission=mission
        )
        for w4 in w_loadouts:
            arch_res = _optimize_frame_for_weapons(
                w4, cands, exp_name, weights, eff_preset, os_t, archetype_id=aid, max_results=2, mission=mission, use_mission_preset=use_mission_preset
            )
            if req_avail:
                arch_res = [(round(sc + _required_weapon_bonus(b, req_avail), 2), b, st, a) for sc, b, st, a in arch_res]
            if eff_preset == "pve_auto" and aid in lock_boosted:
                # Reward builds whose archetype directly fulfills a user-locked signature part
                arch_res = [(round(sc + 6.0, 2), b, st, a) for sc, b, st, a in arch_res]
            all_results.extend(arch_res)

    diverse = _select_diverse(all_results, top_k=top_k, prefer_archetype_spread=(eff_preset != "pve_tank"))
    if diverse and req_avail and not any(any(r in b.values() for r in req_avail) for _, b, _, _ in diverse):
        mission_warnings.append(
            f"Màn {mission['name']} khuyến nghị bắt buộc {', '.join(req_avail)}, nhưng ràng buộc khóa/tải trọng hiện tại không ghép được vào build hợp lệ."
        )
    if not diverse:
        return {
            "builds": [],
            "preset": eff_preset,
            "weights": weights,
            "baseline": baseline,
            "mission": mission_summary,
            "mission_warnings": mission_warnings,
            "error": (
                "Không tìm thấy build hợp lệ (không bị Overburdened / Arms Overburdened / EN Shortfall) "
                "với ràng buộc hiện tại. Hãy thử mở khóa bớt part hoặc chọn thêm loại chân khác."
            ),
        }

    formatted = []
    for rank, (sc, b, st, aid) in enumerate(diverse, start=1):
        formatted.append({
            "rank": rank,
            "score": sc,
            "archetype": aid,
            "archetype_label": ARCHETYPES[aid]["label"] if aid in ARCHETYPES else "",
            "build": b,
            "stats": st,
            "reasons": _explain_build(b, st, eff_preset, aid, baseline_stats, mission=mission),
            "analysis": analyze_build(b, st, os_t),
        })

    return {
        "builds": formatted,
        "preset": eff_preset,
        "weights": weights,
        "baseline": baseline,
        "os_tuning": os_t,
        "mission": mission_summary,
        "mission_warnings": mission_warnings,
        "analyzed_archetypes": [ARCHETYPES[a]["label"] for a in active_archetypes],
        "error": None,
    }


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
) -> dict[str, Any]:
    """Compare best owned build against single-part purchases & full-catalog dream build."""
    eff_preset, weights, mission = _resolve_mission_context(preset_id, custom_weights, mission_id, use_mission_preset)
    mission_summary = summarize_mission(mission) if mission else None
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
    )
    mission_warnings = list(owned_res.get("mission_warnings") or [])
    if not owned_res["builds"]:
        return {
            "owned_best": None,
            "single_upgrades": [],
            "dream_build": None,
            "mission": mission_summary,
            "mission_warnings": mission_warnings,
            "error": owned_res.get("error") or "Không thể tạo build nền từ kho đồ hiện tại.",
        }

    base = owned_res["builds"][0]
    base_build = base["build"]
    base_stats = base["stats"]
    base_arch = base.get("archetype")
    req_names = list((mission or {}).get("required_weapons") or [])
    # Re-score without lock-affinity offset so single-part deltas are apples-to-apples
    base_score = score_build(base_stats, weights, eff_preset, archetype_id=base_arch, mission=mission, use_mission_preset=use_mission_preset)
    base_score += _required_weapon_bonus(base_build, req_names)
    lock_boosted = set(_detect_lock_boosted_archetypes(locked_clean))
    lock_offset = 6.0 if (eff_preset == "pve_auto" and base_arch in lock_boosted) else 0.0

    try:
        all_cands = _build_candidates(None, locked_clean, excluded_set, allowed_legs, os_t["weapon_bay"])
    except ValueError as exc:
        return {
            "owned_best": base,
            "single_upgrades": [],
            "dream_build": None,
            "mission": mission_summary,
            "mission_warnings": mission_warnings,
            "error": str(exc),
        }
    upgrades_list: list[dict[str, Any]] = []
    locked_booster = locked_clean.get("booster")

    for slot in ALL_SLOTS:
        if slot in locked_clean or slot == "expansion":
            continue
        if slot == "booster" and CATALOG.get("Legs", base_build["legs"]).get("LegType") == "Tank":
            continue
        owned_in_slot = _owned_for_slot(owned, slot, os_t["weapon_bay"])

        for name in all_cands[slot]:
            if name == "(NOTHING)" or name in owned_in_slot:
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
            for trial in trial_candidates:
                try:
                    st = compute_ac_stats(trial, os_t)
                except ValueError:
                    continue
                if not st["valid"]:
                    continue
                sc = score_build(st, weights, eff_preset, archetype_id=base_arch, mission=mission, use_mission_preset=use_mission_preset)
                sc += _required_weapon_bonus(trial, req_names)
                if sc > best_sc:
                    best_sc = sc
                    best_st = st

            if best_st is None:
                continue
            delta = round(best_sc - base_score, 2)
            if delta > 0.15:
                part_meta = CATALOG.get(SLOT_TO_KIND[slot], name)
                upgrades_list.append({
                    "slot": slot,
                    "part": name,
                    "replaces": base_build.get(slot),
                    "description": part_meta.get("Description", ""),
                    "manufacturer": part_meta.get("Manufacturer", ""),
                    "new_score": round(best_sc + lock_offset, 2),
                    "score_delta": delta,
                    "delta_ap": best_st["ap"] - base_stats["ap"],
                    "delta_speed": round(best_st["boostSpeed"] - base_stats["boostSpeed"], 1),
                    "delta_dps": round(best_st["directDps"] - base_stats["directDps"], 1),
                    "delta_stagger": round(best_st["accImpactPerSec"] - base_stats["accImpactPerSec"], 1),
                    "delta_en": best_st["enSupplyEfficiency"] - base_stats["enSupplyEfficiency"],
                })

    upgrades = sorted(upgrades_list, key=lambda x: x["score_delta"], reverse=True)[:max_upgrades]

    owns_all_catalog = all(
        {n for n in all_cands[s] if n != "(NOTHING)"}.issubset(_owned_for_slot(owned, s, os_t["weapon_bay"]))
        for s in ALL_SLOTS
        if s != "expansion"
    )
    if owns_all_catalog:
        dream_build = {**base, "build": dict(base["build"]), "missing_parts": []}
        if dream_build["build"].get("expansion") in (None, "(NOTHING)") and locked_clean.get("expansion") != "(NOTHING)":
            picked_exp = _pick_expansion(all_cands["expansion"], eff_preset, locked_clean.get("expansion"), archetype_id=base_arch)
            dream_build["build"]["expansion"] = picked_exp
            dream_build["stats"] = {**dream_build["stats"], "expansion": picked_exp}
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
        "mission": mission_summary,
        "mission_warnings": mission_warnings,
        "note": (
            "Bảng so sánh dựa trên toàn bộ database patch 1.09 (cập nhật từ ac6-advanced-garage). "
            "Giá COAM và điều kiện mở khóa trong Shop chưa được tích hợp sẵn."
        ),
        "error": None,
    }

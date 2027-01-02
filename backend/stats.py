"""Armored Core VI part database and derived stat calculator.

Formulas closely follow matteosal/ac6-advanced-garage (patch 1.09 data).
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

UNIT_SLOTS = ("rightArm", "leftArm", "rightBack", "leftBack")
FRAME_SLOTS = ("head", "core", "arms", "legs")
INNER_SLOTS = ("booster", "fcs", "generator")
ALL_SLOTS = UNIT_SLOTS + FRAME_SLOTS + INNER_SLOTS + ("expansion",)
SLOT_TO_KIND: dict[str, str] = {
    **{s: "Unit" for s in UNIT_SLOTS},
    "head": "Head",
    "core": "Core",
    "arms": "Arms",
    "legs": "Legs",
    "booster": "Booster",
    "fcs": "FCS",
    "generator": "Generator",
    "expansion": "Expansion",
}

SINGLE_BULLET_RAPID_FIRE_UNITS = {
    "45-091 ORBT",
    "BO-044 HUXLEY",
    "MA-E-210 ETSUJIN",
    "MA-E-211 SAMPU",
    "MA-J-201 RANSETSU-AR",
}
ORBIT_SALVOS_PER_OVERHEAT = 6

AKIMBO_PISTOL_DESCS = ("Handgun", "Burst Handgun")
AKIMBO_PAIR_DESCS = ("Shotgun", "Machine Gun", "Burst Machine Gun", "HEAVY MACHINE GUN")
NON_TRACKING_DESCS = frozenset({
    "Flamethrower",
    "Explosive Thrower",
    "Laser Turret",
    "Jamming Bomb Launcher",
    "Napalm Bomb Launcher",
    "Pulse Shield Launcher",
    "Stun Bomb Launcher",
})
HARD_STANCE_DESCS = frozenset({
    "Bazooka", "Detonating Bazooka", "Grenade Launcher", "Grenade Cannon",
    "Spread Bazooka", "Stun Needle Launcher", "Explosive Thrower", "Plasma Thrower",
    "Laser Cannon", "Diffuse Laser Cannon", "Plasma Cannon",
    "Needle Missile Launcher", "Container Missile Launcher",
})
ORBIT_DESCS = frozenset({"Laser Orbit", "Bullet Orbit"})


def is_aerial_mission(mission: dict[str, Any] | None) -> bool:
    """Return True for missions emphasizing aerial mobility or fighting an aerial boss."""
    if not mission:
        return False
    traits = mission.get("recommended_traits") or ()
    if "aerial_mobility" in traits:
        return True
    enemies = mission.get("enemies")
    return bool(enemies) and "aerial_boss" in (enemies.get("tags") or ())


RECOIL_WARN_FACTOR = 0.85
STRONG_STAGGER_ACC_IPS = 420.0
STRONG_PUNISH_DIRECT_DPS = 1800.0
LOW_FIREARM_SPEC_THRESHOLD = 80

BOOST_BP = [(4.0, 1.0), (6.25, 0.925), (7.5, 0.85), (8.0, 0.775), (12.0, 0.65)]
QB_BP = [(4.0, 1.0), (6.25, 0.9), (7.5, 0.85), (8.0, 0.8), (12.0, 0.7)]
OVERWEIGHT_BP = [(1.0, 1.0), (1.05, 0.95), (1.1, 0.8), (1.3, 0.75), (1.5, 0.7)]
TANK_FORTALEZA_BP = [(5.0, 1.0), (6.25, 0.94), (7.5, 0.86), (10.0, 0.75), (15.0, 0.6)]
TANK_HEAVY_BP = [(5.0, 1.0), (7.5, 0.9), (10.0, 0.85), (12.0, 0.8), (14.0, 0.7)]
UPWARD_BP = [(4.0, 1.0), (6.25, 0.9), (7.5, 0.85), (8.0, 0.8), (12.0, 0.7)]
AB_BP = [(4.0, 1.0), (5.0, 0.95), (7.5, 0.9), (10.0, 0.7), (15.0, 0.55)]
MELEE_BP = [(4.0, 1.0), (6.25, 0.95), (7.5, 0.85), (8.0, 0.75), (12.0, 0.65)]

DEFAULT_OS_TUNING: dict[str, Any] = {
    "kinetic": 0,       # 0..5 -> +0..15% (+3% per level)
    "explosive": 0,     # 0..5 -> +0..15% (+3% per level)
    "energy": 0,        # 0..5 -> +0..15% (+3% per level)
    "melee": 0,         # 0..3 -> +0..15% (+5% per level)
    "direct_hit": 0,    # 0..3 -> +0..15% (+5% per level)
    "mitigation": 0,    # 0..5 -> +0..15% effective AP (+3% per level, ACS Dynamic Deflection)
    "weapon_bay": False,
}

SWAP_PROFILES: dict[str, dict[str, Any]] = {
    "no_swap": {"id": "no_swap", "label": "No Swap (Avoid Bay)", "t_swap": 0.90, "tax_mult": 1.6, "melee_direct_floor": 0.75},
    "casual": {"id": "casual", "label": "Casual / Newbie (0.90s)", "t_swap": 0.90, "tax_mult": 1.6, "melee_direct_floor": 0.75},
    "balanced": {"id": "balanced", "label": "Balanced (0.60s)", "t_swap": 0.60, "tax_mult": 1.0, "melee_direct_floor": 0.85},
    "pro": {"id": "pro", "label": "Pro (0.40s)", "t_swap": 0.40, "tax_mult": 0.5, "melee_direct_floor": 0.95},
}


def _weapon_bay_cycle(u: dict[str, Any]) -> tuple[float, float, str] | None:
    if u["Name"] == "(NOTHING)" or u.get("_is_shield"):
        return None
    rt = u.get("ReloadType") or ""
    if u.get("_is_melee"):
        ch = float(u.get("ConsecutiveHits") or 1.0)
        cool = float(u.get("Cooling") or 100.0)
        cd = float(u.get("CoolingDelay") or 0.5)
        total_cycle = max(2.6 + 0.65 * ch, cd + (1000.0 / max(cool, 100.0)))
        t_act = min(total_cycle - 0.5, 0.45 * ch + 0.45)
        return (t_act, max(0.5, total_cycle - t_act), "melee")
    if rt == "Single Shot":
        return (0.25, max(0.3, float(u.get("ReloadTime") or 1.5)), "single")
    if rt == "Magazine":
        mag = float(u.get("MagazineRounds") or 1.0)
        bg = float(u["AttackPower"][1]) if isinstance(u.get("AttackPower"), list) else 1.0
        rf = float(u.get("RapidFire") or 1.0)
        if u["Name"] in SINGLE_BULLET_RAPID_FIRE_UNITS and bg > 1.0:
            rf = rf / bg
        if u.get("Description") != "Laser Turret" and bg > 1.0:
            mag = mag / bg
        t_act = max(0.25, (max(1.0, mag) - 1.0) / max(0.1, rf))
        t_down = max(0.3, float(u.get("ReloadTime") or 1.5))
        return (t_act, t_down, "mag")
    if rt == "Overheat":
        heat = float(u.get("ATKHeatBuildup") or 0.0)
        bg = float(u["AttackPower"][1]) if isinstance(u.get("AttackPower"), list) else 1.0
        rf = float(u.get("RapidFire") or 1.0)
        if u["Name"] in SINGLE_BULLET_RAPID_FIRE_UNITS and bg > 1.0:
            rf = rf / bg
        cool = float(u.get("Cooling") or 0.0)
        cd = float(u.get("CoolingDelay") or 0.0)
        oh_delay = float(u.get("OverheatCoolingDelay") or cd or 1.0)
        oh_scale = float(u.get("OverheatCoolingScale") or 1.0)
        if heat > 0.0 and cool > 0.0:
            heat_per_shot = heat - max(0.0, 1.0 / max(0.1, rf) - cd) * cool
            n_oh = max(1.0, math.ceil(1000.0 / max(1.0, heat_per_shot))) if heat_per_shot > 0.0 else 10.0
        elif heat <= 0.0 and cool > 0.0:
            n_oh = float(ORBIT_SALVOS_PER_OVERHEAT)
        else:
            n_oh = max(1.0, math.ceil(1000.0 / max(1.0, heat or 100.0)))
        t_act = max(0.25, (n_oh - 1.0) / max(0.1, rf))
        rto = float(u.get("ReloadTimeOverheat") or 0.0)
        if rto <= 0.0:
            rto = (oh_delay + 1000.0 / max(1.0, cool * oh_scale)) if cool > 0.0 else 2.5
        return (t_act, rto, "overheat")
    return (0.5, 1.5, "other")


@lru_cache(maxsize=2048)
def _sim_bay_cached(ta: float, da: float, tb: float, db: float, t_swap: float, horizon: float = 1200.0) -> tuple[float, float, float, float]:
    # shortcut: continuous 1v1 greedy alternation over 1200s; does not model player pausing fire while dodging.
    ready = [0.0, 0.0]
    dur = [(ta, da), (tb, db)]
    cur = 0
    t = 0.0
    shots = [0, 0]
    swaps = 0
    waits = 0.0
    while t < horizon:
        other = 1 - cur
        if ready[cur] <= t + 1e-9:
            t_act, t_down = dur[cur]
            t += t_act
            ready[cur] = t + t_down
            shots[cur] += 1
            if max(t + t_swap, ready[other]) <= ready[cur]:
                t += t_swap
                swaps += 1
                cur = other
                if ready[cur] > t + 1e-9:
                    waits += ready[cur] - t
                    t = ready[cur]
        else:
            if max(t + t_swap, ready[other]) < ready[cur]:
                t += t_swap
                swaps += 1
                cur = other
                if ready[cur] > t + 1e-9:
                    waits += ready[cur] - t
                    t = ready[cur]
            else:
                waits += ready[cur] - t
                t = ready[cur]
    alone_a = t / (ta + da)
    alone_b = t / (tb + db)
    u_a = max(0.20, min(1.0, shots[0] / max(1e-6, alone_a)))
    u_b = max(0.20, min(1.0, shots[1] / max(1e-6, alone_b)))
    if ta == tb and da == db and swaps > 0:
        u_sym = 0.5 * (u_a + u_b)
        u_a = u_b = u_sym
    return round(u_a, 3), round(u_b, 3), round(swaps / max(1e-6, t), 3), round(min(1.0, waits / max(1e-6, t)), 3)


def simulate_weapon_bay_pair(arm_u: dict[str, Any], back_u: dict[str, Any], t_swap: float = 0.60) -> dict[str, Any]:
    """Simulate real Weapon Bay duty cycle (u_arm, u_back), swap rate, and reload/cool wait fraction."""
    ca = _weapon_bay_cycle(arm_u)
    cb = _weapon_bay_cycle(back_u)
    if not ca or not cb:
        return {"u_arm": 1.0, "u_back": 1.0, "sw_per_sec": 0.0, "wait_frac": 0.0, "has_overheat_gun": False}
    u_arm, u_back, sw_s, wait_f = _sim_bay_cached(round(ca[0], 3), round(ca[1], 3), round(cb[0], 3), round(cb[1], 3), round(float(t_swap), 3))
    has_oh = (ca[2] == "overheat") or (cb[2] == "overheat")
    return {
        "u_arm": u_arm,
        "u_back": u_back,
        "sw_per_sec": sw_s,
        "wait_frac": wait_f,
        "has_overheat_gun": has_oh,
    }

# Exact OS Tuning per-level % multipliers matching AC6 in-game tooltips
OS_LEVEL_MAX = {
    "kinetic": 5,
    "explosive": 5,
    "energy": 5,
    "melee": 3,
    "direct_hit": 3,
    "mitigation": 5,
}

OS_STEP_PCT = {
    "kinetic": 3.0,
    "explosive": 3.0,
    "energy": 3.0,
    "melee": 5.0,
    "direct_hit": 5.0,
    "mitigation": 3.0,
}

NOTHING_UNIT: dict[str, Any] = {
    "Name": "(NOTHING)",
    "Kind": "Unit",
    "RightArm": True,
    "LeftArm": True,
    "RightBack": True,
    "LeftBack": True,
    "Weight": 0.0,
    "ENLoad": 0.0,
}

NOTHING_BOOSTER: dict[str, Any] = {
    "Name": "(NOTHING)",
    "Kind": "Booster",
    "Weight": 0.0,
    "ENLoad": 0.0,
}

NOTHING_EXPANSION: dict[str, Any] = {
    "Name": "(NOTHING)",
    "Kind": "Expansion",
}

# Combat engagement ranges (m) for non-homing firearms lacking IdealRange
# (EffectiveRange on explosive/pulse/plasma weapons is projectile fuse distance, not lock range)
COMBAT_RANGE_BY_DESC: dict[str, float] = {
    "Pulse Shield Launcher": 80.0,
    "Explosive Thrower": 110.0,
    "Flamethrower": 115.0,
    "Pulse Gun": 120.0,
    "Pulse Cannon": 125.0,
    "Napalm Bomb Launcher": 170.0,
    "Stun Bomb Launcher": 180.0,
    "Bazooka": 190.0,
    "Grenade Launcher": 200.0,
    "Plasma Rifle": 200.0,
    "Detonating Bazooka": 210.0,
    "Grenade Cannon": 210.0,
    "Multi Energy Rifle": 220.0,
    "Coral Rifle": 230.0,
    "Plasma Cannon": 250.0,
}


def piecewise_linear(x: float, points: list[tuple[float, float]]) -> float:
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            t = (x - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)
    return points[-1][1]


def _resolve_val(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, list):
        return float(val[0]) * float(val[1])
    return float(val)


def _add_unit_derived_stats(u: dict[str, Any]) -> dict[str, Any]:
    res = dict(u)
    raw_atk = u.get("AttackPower")
    raw_imp = u.get("Impact")
    raw_acc = u.get("AccumulativeImpact")
    atk = _resolve_val(raw_atk)
    imp = _resolve_val(raw_imp)
    acc = _resolve_val(raw_acc)
    dh_adj = float(u.get("DirectHitAdjustment") or 100.0)
    desc = u.get("Description") or ""
    shield_descs = {"Pulse Shield", "Pulse Buckler", "Pulse Scutum", "Coral Shield"}
    melee_descs = {
        "Pulse Blade", "Laser Blade", "Laser Dagger", "Laser Lance", "Laser Slicer",
        "Light Wave Blade", "Coral Oscillator", "Pile Bunker", "Chainsaw",
        "Plasma Thrower", "Stun Baton",
    }
    is_shield = desc in shield_descs
    is_melee = desc in melee_descs or "ConsecutiveHits" in u
    is_melee_flag = bool(u.get("IsMeleeSpec")) or is_melee
    wtype = u.get("WeaponType") or ""
    is_homing = wtype == "Homing"
    if u.get("IdealRange") is not None:
        unit_range = float(u["IdealRange"])
    elif is_shield or is_melee_flag or is_homing:
        unit_range = float(u.get("EffectiveRange") or 0.0)
    elif desc == "Spread Bazooka":
        unit_range = 125.0 if float(u.get("BlastRadius") or 0.0) <= 40.0 else 200.0
    elif desc in COMBAT_RANGE_BY_DESC:
        unit_range = COMBAT_RANGE_BY_DESC[desc]
    else:
        unit_range = min(float(u.get("EffectiveRange") or 200.0), 230.0)
    blast_r = float(u.get("BlastRadius") or u.get("ChgBlastRadius") or 0.0)
    has_hard_stance = desc in HARD_STANCE_DESCS
    is_short_non_tracking = (
        (not is_shield)
        and (not is_homing)
        and (not is_melee_flag)
        and (desc in NON_TRACKING_DESCS)
        and (desc != "Pulse Shield Launcher")
        and (0.0 < unit_range <= 130.0)
    )
    is_manual_short_aoe = is_short_non_tracking and has_hard_stance and (blast_r >= 5.0)

    bullet_group = float(raw_atk[1]) if isinstance(raw_atk, list) else 1.0
    raw_rf_for_recoil = float(u["RapidFire"]) if u.get("RapidFire") else 0.0
    rf = raw_rf_for_recoil if raw_rf_for_recoil > 0.0 else math.nan
    lock_time = float(u["HomingLockTime"]) if u.get("HomingLockTime") else math.nan
    lock_delay = float(u["HomingLockDelay"]) if u.get("HomingLockDelay") else math.nan
    reload_time = float(u["ReloadTime"]) if u.get("ReloadTime") else math.nan
    mag_size = float(u["MagazineRounds"]) if u.get("MagazineRounds") else math.nan

    if not math.isnan(rf):
        if u["Name"] in SINGLE_BULLET_RAPID_FIRE_UNITS:
            rf /= bullet_group
        if not math.isnan(lock_delay) and not math.isnan(lock_time):
            rf = 1.0 / max(1.0 / rf, lock_delay + lock_time)

    if u.get("ReloadType") == "Single Shot":
        mag_size = bullet_group
    elif u.get("ReloadType") == "Overheat" and not math.isnan(rf):
        heat = float(u.get("ATKHeatBuildup") or 0.0)
        cool = float(u.get("Cooling") or 0.0)
        cool_delay = float(u.get("CoolingDelay") or 0.0)
        if cool > 0:
            heat_per_shot = heat - max(0.0, 1.0 / rf - cool_delay) * cool
            if heat_per_shot > 0:
                oh_delay = float(u.get("OverheatCoolingDelay") or cool_delay)
                oh_scale = float(u.get("OverheatCoolingScale") or 1.0)
                mag_size = max(bullet_group, math.ceil(1000.0 / heat_per_shot) * bullet_group)
                cat_rto_line = float(u.get("ReloadTimeOverheat") or 0.0)
                reload_time = cat_rto_line if cat_rto_line > 0.0 else (oh_delay + 1000.0 / (cool * oh_scale))
            elif heat <= 0.0:
                # Orbits (ORBT, HUXLEY) omit ATKHeatBuildup in EquipParamWeapon; Chrightt verified 6 salvos per overheat cycle.
                oh_delay = float(u.get("OverheatCoolingDelay") or cool_delay)
                oh_scale = float(u.get("OverheatCoolingScale") or 1.0)
                mag_size = ORBIT_SALVOS_PER_OVERHEAT * bullet_group
                cat_rto_line = float(u.get("ReloadTimeOverheat") or 0.0)
                reload_time = cat_rto_line if cat_rto_line > 0.0 else (oh_delay + 1000.0 / (cool * oh_scale))

    dps = 0.0
    ips = 0.0
    acc_ips = 0.0
    if not is_shield:
        if not math.isnan(rf) and rf > 0:
            # Laser Turret MagazineRounds counts deployed turrets (3), not individual turret bolts (10).
            if desc == "Laser Turret" and not math.isnan(mag_size) and mag_size > 0:
                group_mag = mag_size
            else:
                group_mag = mag_size / bullet_group if not math.isnan(mag_size) and mag_size > 0 else 1.0
            mag_dump = (group_mag - 1.0) / rf if group_mag > 1.0 else 0.0
            den = 0.0
            if not math.isnan(reload_time):
                den += reload_time
            den += mag_dump
            if not math.isnan(lock_time):
                den += lock_time
            burst_dps = atk * rf
            burst_ips = imp * rf
            burst_acc = acc * rf
            if den > 0 and not math.isnan(mag_size) and mag_size > 0:
                dps = group_mag * atk / den
                ips = group_mag * imp / den
                acc_ips = group_mag * acc / den
            else:
                dps, ips, acc_ips = burst_dps, burst_ips, burst_acc
        elif u.get("ConsecutiveHits"):
            # Melee weapons: include realistic swing + combo recovery + approach downtime
            ch = float(u.get("ConsecutiveHits") or 1.0)
            cool = float(u.get("Cooling") or 100.0)
            cool_delay = float(u.get("CoolingDelay") or 0.5)
            cycle = max(2.6 + 0.65 * ch, cool_delay + (1000.0 / max(cool, 100.0)))
            dps = (atk * ch) / cycle
            ips = (imp * ch) / cycle
            acc_ips = (acc * ch) / cycle
        elif not math.isnan(reload_time) and reload_time > 0:
            cycle = reload_time + (0.0 if math.isnan(lock_time) else lock_time) + (0.0 if math.isnan(lock_delay) else lock_delay)
            dps = atk / cycle
            ips = imp / cycle
            acc_ips = acc / cycle
        else:
            # Turret / special fallback
            dps = atk * 0.25
            ips = imp * 0.25
            acc_ips = acc * 0.25
        # Utility/puddle launchers, turrets, and slow active/cluster missiles rarely land 100% on moving targets
        pve_hit_factor = 1.0
        if desc in ("Napalm Bomb Launcher", "Pulse Shield Launcher", "Jamming Bomb Launcher"):
            pve_hit_factor = 0.5
        elif desc == "Laser Turret":
            pve_hit_factor = 0.4
        elif desc == "Active Homing Missile Launcher":
            pve_hit_factor = 0.72
        elif desc == "Cluster Missile Launcher":
            pve_hit_factor = 0.50
        if is_manual_short_aoe:
            pve_hit_factor *= 0.65
        # Ultra-short IdealRange (<100m) increases ricochet/whiff risk on moving targets; wide multi-pellet shotguns drop outer pellets
        ideal_rng = u.get("IdealRange")
        if not is_melee and u.get("WeaponType") != "Homing" and ideal_rng is not None and 0.0 < float(ideal_rng) < 100.0:
            pve_hit_factor *= 1.0 - (100.0 - float(ideal_rng)) * 0.005
        if desc == "Shotgun" and bullet_group >= 10.0:
            pve_hit_factor *= 0.85
        if pve_hit_factor != 1.0:
            dps *= pve_hit_factor
            ips *= pve_hit_factor
            acc_ips *= pve_hit_factor

    res["_atk"] = atk
    res["_imp"] = imp
    res["_acc"] = acc
    res["_dh_adj"] = dh_adj
    res["_dps"] = dps
    res["_ips"] = ips
    res["_acc_ips"] = acc_ips
    res["_direct_dps"] = dps * (dh_adj / 100.0)
    # Cache homing lock/reload parameters so compute_ac_stats can apply FCS MissileLockCorrection
    # (covers both lock-only missiles like Trueno/Aurora and rapid-fire homing launchers like PFAU/SOUP)
    is_homing_with_lock = (not is_shield) and (not math.isnan(reload_time)) and reload_time > 0 and (not math.isnan(lock_time)) and lock_time > 0
    raw_rf_orig = float(u["RapidFire"]) if u.get("RapidFire") else 0.0
    if is_homing_with_lock and raw_rf_orig > 0 and u["Name"] in SINGLE_BULLET_RAPID_FIRE_UNITS:
        raw_rf_orig /= bullet_group
    homing_group_mag = (mag_size / bullet_group) if (is_homing_with_lock and raw_rf_orig > 0 and not math.isnan(mag_size) and mag_size > 0) else 1.0
    res["_base_reload_time"] = reload_time if is_homing_with_lock else 0.0
    res["_base_lock_time"] = lock_time if is_homing_with_lock else 0.0
    res["_base_lock_delay"] = (0.0 if math.isnan(lock_delay) else lock_delay) if is_homing_with_lock else 0.0
    res["_base_rf_raw"] = raw_rf_orig if is_homing_with_lock else 0.0
    res["_base_group_mag"] = homing_group_mag if is_homing_with_lock else 1.0
    res["_pve_hit_factor"] = 1.0 if is_shield else pve_hit_factor
    # Charge-mode DPS / stagger estimate for weapons with ChgAttackPower (B-05) + 2-stage FullChg* (KRSV, WLT 011)
    cat_rto = float(u.get("ReloadTimeOverheat") or 0.0)
    chg_dps = 0.0
    chg_ips = 0.0
    chg_acc_ips = 0.0
    chg_direct_dps = 0.0
    chg_t_cached = 0.0
    chg_cool_cached = 0.0
    chg_lock_cached = 0.0
    chg_lock_delay_cached = 0.0
    chg_atk_cached = 0.0
    chg_imp_cached = 0.0
    chg_acc_cached = 0.0
    chg_dh_cached = dh_adj
    has_good_charge = False
    if not is_shield and u.get("ChgAttackPower") is not None:
        raw_chg_atk = u.get("ChgAttackPower")
        chg_group = float(raw_chg_atk[1]) if isinstance(raw_chg_atk, list) else 1.0
        chg_atk = _resolve_val(raw_chg_atk)
        chg_imp = _resolve_val(u.get("ChgImpact"))
        chg_acc = _resolve_val(u.get("ChgAccumImpact"))
        chg_dh = float(u.get("ChgDirectHitAdjustment") or dh_adj)
        chg_t = float(u.get("ChargeTime") or 0.0)
        chg_heat = float(u.get("ChgHeatBuildup") or 0.0)
        # shortcut: VP-66LH lists 6-shot ChgAttackPower with single-shot heat (90); verify per-bolt vs per-burst in-game.
        if u.get("ReloadType") == "Overheat" and chg_group > 1.0 and 0.0 < chg_heat < 1000.0:
            chg_heat *= chg_group
        cool_v = float(u.get("Cooling") or 0.0)
        cool_d = float(u.get("CoolingDelay") or 0.0)
        h_lock = (0.0 if math.isnan(lock_time) else lock_time) if u.get("WeaponType") == "Homing" else 0.0
        h_delay = (0.0 if math.isnan(lock_delay) else lock_delay) if u.get("WeaponType") == "Homing" else 0.0
        if chg_t > 0.0:
            if chg_heat >= 1000.0 and cat_rto > 0.0:
                cool_cycle = cat_rto
            elif chg_heat > 0.0 and cool_v > 0.0:
                cool_cycle = cool_d + (1000.0 / cool_v if chg_heat >= 1000.0 else chg_heat / cool_v)
            elif not math.isnan(reload_time) and reload_time > 0.0:
                cool_cycle = reload_time
            else:
                cool_cycle = 1.0
            chg_cycle = chg_t + cool_cycle + h_lock + h_delay
            chg_t_cached, chg_cool_cached = chg_t, cool_cycle
            chg_lock_cached, chg_lock_delay_cached = h_lock, h_delay
        elif is_melee:
            chg_cycle = max(2.8, cool_d + (1000.0 / max(cool_v, 100.0)))
        elif chg_heat > 0.0 and cool_v > 0.0:
            # 2-stage charge weapons (KRSV, WLT 011) omit ChargeTime; reuse stage-1 heat cool cycle and scale 0.8s fallback charge
            cool_cycle = cool_d + (1000.0 / cool_v if chg_heat >= 1000.0 else chg_heat / cool_v)
            chg_t_cached, chg_cool_cached = 0.8, cool_cycle
            chg_cycle = max(2.0, chg_t_cached + cool_cycle)
        else:
            chg_cycle = max(2.0, 0.8 + (reload_time if not math.isnan(reload_time) and reload_time > 0.0 else 1.5))
        chg_atk_cached, chg_imp_cached, chg_acc_cached, chg_dh_cached = chg_atk, chg_imp, chg_acc, chg_dh
        if chg_cycle > 0.0:
            chg_dps = (chg_atk / chg_cycle) * pve_hit_factor
            chg_ips = (chg_imp / chg_cycle) * pve_hit_factor
            chg_acc_ips = (chg_acc / chg_cycle) * pve_hit_factor
            chg_direct_dps = chg_dps * (chg_dh / 100.0)
            has_good_charge = (
                chg_direct_dps > res["_direct_dps"] * 1.15
                or chg_acc_ips > res["_acc_ips"] * 1.15
            )
    has_full_charge = (not is_shield) and (u.get("FullChgAttackPower") is not None)
    full_chg_direct_dps = 0.0
    full_chg_acc_ips = 0.0
    fc_t_cached = 0.0
    fc_cool_cached = 0.0
    fc_atk_cached = 0.0
    fc_acc_cached = 0.0
    fc_dh_cached = dh_adj
    if has_full_charge:
        fc_atk = _resolve_val(u.get("FullChgAttackPower"))
        fc_acc = _resolve_val(u.get("FullChgAccumImpact"))
        fc_dh = float(u.get("FullChgDirectHitAdjustment") or dh_adj)
        fc_t = float(u.get("FullChgTime") or 0.0)
        fc_heat = float(u.get("FullChgHeatBuildup") or 0.0)
        cool_v = float(u.get("Cooling") or 0.0)
        cool_d = float(u.get("CoolingDelay") or 0.0)
        fc_cool = cat_rto if (fc_heat >= 1000.0 and cat_rto > 0.0) else (
            cool_d + (1000.0 / cool_v if fc_heat >= 1000.0 else fc_heat / cool_v) if (fc_heat > 0.0 and cool_v > 0.0) else 2.0
        )
        fc_cycle = max(1.0, fc_t + fc_cool)
        full_chg_direct_dps = (fc_atk / fc_cycle) * (fc_dh / 100.0) * pve_hit_factor
        full_chg_acc_ips = (fc_acc / fc_cycle) * pve_hit_factor
        fc_t_cached, fc_cool_cached, fc_atk_cached, fc_acc_cached, fc_dh_cached = fc_t, fc_cool, fc_atk, fc_acc, fc_dh
        if full_chg_direct_dps > res["_direct_dps"] * 1.15 or full_chg_acc_ips > res["_acc_ips"] * 1.15:
            has_good_charge = True
    res["_chg_dps"] = chg_dps
    res["_chg_ips"] = chg_ips
    res["_chg_acc_ips"] = chg_acc_ips
    res["_chg_direct_dps"] = chg_direct_dps
    res["_chg_time"] = chg_t_cached
    res["_chg_cool_cycle"] = chg_cool_cached
    res["_chg_lock_time"] = chg_lock_cached
    res["_chg_lock_delay"] = chg_lock_delay_cached
    res["_chg_atk"] = chg_atk_cached
    res["_chg_imp"] = chg_imp_cached
    res["_chg_acc"] = chg_acc_cached
    res["_chg_dh"] = chg_dh_cached
    res["_has_full_charge"] = has_full_charge
    res["_full_chg_direct_dps"] = full_chg_direct_dps
    res["_full_chg_acc_ips"] = full_chg_acc_ips
    res["_fc_time"] = fc_t_cached
    res["_fc_cool_cycle"] = fc_cool_cached
    res["_fc_atk"] = fc_atk_cached
    res["_fc_acc"] = fc_acc_cached
    res["_fc_dh"] = fc_dh_cached
    res["_has_good_charge"] = has_good_charge
    res["_is_shield"] = is_shield
    res["_is_melee"] = is_melee_flag
    res["_is_melee_spec"] = bool(u.get("IsMeleeSpec"))
    res["_is_ranged_melee"] = u["Name"] in ("IA-C01W2: MOONLIGHT", "IA-C01W7: ML-REDSHIFT")
    res["_is_lunging_melee"] = res["_is_melee"] and not res["_is_ranged_melee"] and desc != "Plasma Thrower"
    res["_atk_type"] = u.get("AttackType") or ""
    res["_wtype"] = wtype
    res["_is_homing"] = is_homing
    res["_range"] = unit_range
    # Patch 1.09 catalog provides exact IsEnergyFirearmSpec (includes Moonlight & Aurora, excludes Coral/Missiles/Drones)
    res["_is_en_weapon"] = bool(u.get("IsEnergyFirearmSpec"))
    res["_is_vertical_kinetic"] = desc == "Vertical Missile Launcher"
    res["_is_low_pve_utility"] = (
        desc in ("Napalm Bomb Launcher", "Pulse Shield Launcher", "Jamming Bomb Launcher", "Stun Bomb Launcher")
        or u["Name"] == "MA-J-201 RANSETSU-AR"
    )
    res["_has_hard_stance"] = has_hard_stance
    res["_has_charge_stance"] = (not has_hard_stance) and (wtype == "Charge")
    res["_is_short_non_tracking"] = is_short_non_tracking
    res["_is_manual_short_aoe"] = is_manual_short_aoe
    res["_has_aoe"] = blast_r >= 5.0 or desc in (
        "Flamethrower", "Plasma Rifle", "Plasma Missile Launcher",
        "Grenade Launcher", "Grenade Cannon", "Spread Bazooka", "Coral Rifle",
    )
    total_rounds = float(u.get("TotalRounds") or 0.0)
    chg_ammo = max(1.0, float(u.get("ChgAmmoConsumption") or 1.0))
    full_chg_ammo = max(1.0, float(u.get("FullChgAmmoConsump") or 1.0))
    res["_is_low_ammo"] = (
        not is_shield
        and not res["_is_melee"]
        and total_rounds > 0.0
        and (
            total_rounds <= 18.0
            or (chg_ammo > 1.0 and (total_rounds / chg_ammo) <= 10.0)
            or (full_chg_ammo > 1.0 and (total_rounds / full_chg_ammo) <= 10.0)
            or (desc == "Laser Cannon" and total_rounds <= 24.0)
        )
    )
    # Laser Turret TotalRounds counts deployed turrets (each fires 10 bolts), not individual bolts.
    ammo_volleys = total_rounds if desc == "Laser Turret" else (total_rounds / bullet_group if bullet_group > 0.0 else total_rounds)
    res["_ammo_volleys"] = ammo_volleys
    res["_is_sustain_weapon"] = (
        not is_shield
        and (
            res["_is_melee"]
            or (
                not res["_is_low_ammo"]
                and (
                    ammo_volleys >= 80.0
                    or (res["_is_homing"] and total_rounds >= 120.0 and desc != "Laser Drone")
                )
            )
        )
    )
    res["_is_low_volley"] = (
        not is_shield
        and not res["_is_melee"]
        and not res["_is_sustain_weapon"]
        and 0.0 < ammo_volleys < 45.0
    )
    # Behavior-based pairing tags derived from stats (avoids hardcoding 107 weapons, F-06)
    ptags: set[str] = set()
    if not is_shield:
        if (not res["_is_melee"] and (res["_is_homing"] or (dps >= 240.0 and not res["_is_low_ammo"]))) or res["_is_lunging_melee"]:
            ptags.add("solo_reliable")
        if desc in AKIMBO_PISTOL_DESCS or desc in AKIMBO_PAIR_DESCS:
            ptags.add("akimbo_preferred")
        if acc_ips >= 200.0 or (res["_is_homing"] and acc >= 300.0):
            ptags.add("stagger_setup")
        if dh_adj >= 200.0 or has_good_charge or (res["_is_lunging_melee"] and atk * (dh_adj / 100.0) >= 2500.0):
            ptags.add("burst_punish")
    res["_pairing_tags"] = frozenset(ptags)
    if is_shield:
        res["_range_band"] = "shield"
    elif res["_is_ranged_melee"]:
        res["_range_band"] = "mid"
    elif res["_is_melee"]:
        res["_range_band"] = "melee"
    elif res["_is_homing"]:
        res["_range_band"] = "missile"
    elif desc in ("Explosive Thrower", "Flamethrower", "Diffuse Laser Cannon") or (0.0 < res["_range"] < 130.0):
        res["_range_band"] = "close"
    elif res["_range"] >= 260.0:
        res["_range_band"] = "long"
    else:
        res["_range_band"] = "mid"
    res["_damage_mit"] = (
        0.65 * float(u.get("DamageMitigation") or 0.0) + 0.35 * float(u.get("IGDamageMitigation") or 0.0)
        if is_shield else 0.0
    )
    if is_shield:
        held_eff = 0.65 * float(u.get("DamageMitigation") or 0.0) + 0.35 * float(u.get("ImpactDampening") or 0.0)
        ig_eff = 0.65 * float(u.get("IGDamageMitigation") or 0.0) + 0.35 * float(u.get("IGImpactDampening") or 0.0)
        dur_bonus = min(10.0, float(u.get("IGDuration") or 0.0) * 5.0)
        cool_bonus = (float(u.get("Cooling") or 100.0) - 100.0) * 0.08
        res["_shield_score"] = max(0.0, 0.50 * held_eff + 0.50 * ig_eff + dur_bonus + cool_bonus)
    else:
        res["_shield_score"] = 0.0
    res["_recoil"] = float(u.get("Recoil") or 0.0)
    res["_rf_norm"] = 0.0 if math.isnan(rf) else rf
    # Continuous recoil pressure using per-bullet raw RapidFire (avoids undercounting burst/auto & cliffing HARRIS/DUCKETT).
    is_one_shot = (u.get("ReloadType") == "Single Shot") and (res["_rf_norm"] <= 0.0)
    no_recoil_desc = desc in ("Flamethrower", "Explosive Thrower")
    if not is_shield and not res["_is_melee"] and not res["_has_hard_stance"] and not is_one_shot and not no_recoil_desc and res["_recoil"] > 0:
        eff_rate = min(12.0, raw_rf_for_recoil if raw_rf_for_recoil > 0.0 else 1.5)
        res["_recoil_load"] = res["_recoil"] * eff_rate
    else:
        res["_recoil_load"] = 0.0
    res["_chg_en_delta"] = max(0.0, float(u.get("ChgENLoad") or 0.0) - float(u.get("ENLoad") or 0.0))
    res["_chg_ideal_range"] = float(u.get("ChgIdealRange") or 0.0)
    res["_is_coral"] = res["_atk_type"] == "Coral"
    res["_add_effect"] = u.get("AdditionalEffect") or ""
    res["_pa_interference"] = float(u.get("PAInterference") or 0.0)
    res["_bullet_speed"] = float(u.get("BulletSpeed") or 0.0)
    res["_blast_radius"] = blast_r
    res["_bullet_cost"] = int(u.get("BulletCost") or 0)
    return res


class PartsCatalog:
    def __init__(self, path: Path = DATA_DIR / "parts_data.json") -> None:
        with path.open(encoding="utf-8") as f:
            raw: list[dict[str, Any]] = json.load(f)

        self.by_kind: dict[str, list[dict[str, Any]]] = {
            "Unit": [],
            "Head": [],
            "Core": [],
            "Arms": [],
            "Legs": [],
            "Booster": [],
            "FCS": [],
            "Generator": [],
            "Expansion": [],
        }
        self.by_kind_name: dict[tuple[str, str], dict[str, Any]] = {}

        for p in raw:
            kind = p["Kind"]
            item = _add_unit_derived_stats(p) if kind == "Unit" else dict(p)
            self.by_kind[kind].append(item)
            self.by_kind_name[(kind, item["Name"])] = item

        self.none_unit = _add_unit_derived_stats(NOTHING_UNIT)
        self.none_booster = dict(NOTHING_BOOSTER)
        self.none_expansion = dict(NOTHING_EXPANSION)
        self.by_kind_name[("Unit", "(NOTHING)")] = self.none_unit
        self.by_kind_name[("Booster", "(NOTHING)")] = self.none_booster
        self.by_kind_name[("Expansion", "(NOTHING)")] = self.none_expansion

        self.leg_types = sorted({p["LegType"] for p in self.by_kind["Legs"] if "LegType" in p})

    def get(self, kind: str, name: str | None) -> dict[str, Any]:
        if not name or name == "(NOTHING)":
            if kind == "Unit":
                return self.none_unit
            if kind == "Booster":
                return self.none_booster
            if kind == "Expansion":
                return self.none_expansion
        return self.by_kind_name.get((kind, name), self.none_unit if kind == "Unit" else {})

    def can_fit_slot(self, part: dict[str, Any], slot: str, weapon_bay: bool = False) -> bool:
        if part["Name"] == "(NOTHING)":
            return slot in UNIT_SLOTS or slot == "expansion"
        kind = part["Kind"]
        if slot == "rightArm":
            return kind == "Unit" and bool(part.get("RightArm"))
        if slot == "leftArm":
            return kind == "Unit" and bool(part.get("LeftArm"))
        if slot == "rightBack":
            if kind != "Unit":
                return False
            is_back = bool(part.get("RightBack")) and not bool(part.get("RightArm"))
            is_bay = bool(part.get("RightBack")) and bool(part.get("RightArm"))
            return is_back or (weapon_bay and is_bay)
        if slot == "leftBack":
            if kind != "Unit":
                return False
            is_back = bool(part.get("LeftBack")) and not bool(part.get("LeftArm"))
            is_bay = bool(part.get("LeftBack")) and bool(part.get("LeftArm"))
            return is_back or (weapon_bay and is_bay)
        return kind == SLOT_TO_KIND.get(slot)

    def all_part_names_by_slot(self, weapon_bay: bool = True) -> dict[str, list[str]]:
        res: dict[str, list[str]] = {}
        for slot in ALL_SLOTS:
            if slot in UNIT_SLOTS:
                res[slot] = [p["Name"] for p in self.by_kind["Unit"] if self.can_fit_slot(p, slot, weapon_bay)]
            else:
                res[slot] = [p["Name"] for p in self.by_kind[SLOT_TO_KIND[slot]]]
        return res

    def serialize_catalog(self) -> dict[str, Any]:
        """Minimal metadata for UI dropdowns, search, and leg-type filtering."""
        return {
            kind: [
                {
                    "name": p["Name"],
                    "legType": p.get("LegType"),
                    **({"desc": p.get("Description"), "isMelee": bool(p.get("_is_melee"))} if kind == "Unit" else {}),
                }
                for p in items
            ]
            for kind, items in self.by_kind.items()
        }


CATALOG = PartsCatalog()


def normalize_os_tuning(raw: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(DEFAULT_OS_TUNING)
    if not isinstance(raw, dict):
        return out
    for k, max_lvl in OS_LEVEL_MAX.items():
        val = raw.get(k, 0)
        if isinstance(val, bool):
            v = 0
        else:
            try:
                v = int(val)
            except (TypeError, ValueError, OverflowError):
                v = 0
        out[k] = max(0, min(max_lvl, v))
    wb = raw.get("weapon_bay", False)
    out["weapon_bay"] = wb.strip().lower() in ("1", "true", "yes", "on") if isinstance(wb, str) else bool(wb)
    return out


def _format_fcs_recs(recs: list[tuple[str, str]], owned_fcs: set[str] | None) -> str:
    """Format recommended FCS names, tagging unowned ones when owned_fcs is known."""
    if owned_fcs is None:
        return " / ".join(short for _, short in recs)
    parts = [f"{short} (not owned yet)" if full not in owned_fcs else short for full, short in recs]
    owned_note = f"; owned: {', '.join(sorted(owned_fcs))}" if owned_fcs else ""
    return " / ".join(parts) + owned_note


def _fcs_range_warning(
    fcs: dict[str, Any] | None,
    offensive: list[dict[str, Any]],
    owned_fcs: set[str] | None = None,
    arms_firearm_spec: float | None = None,
    offensive_scales: list[float] | None = None,
) -> str | None:
    """Return a warning if the FCS lacks assist for the build's non-homing, non-melee firearms."""
    if not fcs or not offensive:
        return None
    # Non-tracking utility/thrower/turret/jammer weapons do not rely on red-reticle FCS assist
    non_homing = [
        (u, offensive_scales[i] if (offensive_scales is not None and i < len(offensive_scales)) else 1.0)
        for i, u in enumerate(offensive)
        if not u.get("_is_homing") and not u.get("_is_melee") and u.get("Description") not in NON_TRACKING_DESCS
    ]
    if not non_homing:
        return None
    w_sum = 0.0
    rng_sum = 0.0
    close_w = 0.0
    for u, scale in non_homing:
        w = max(1.0, (float(u.get("_dps", 0.0)) + float(u.get("_acc_ips", 0.0))) * scale)
        u_rng = float(u.get("_range", 180.0))
        rng_sum += u_rng * w
        w_sum += w
        if u_rng < 130.0:
            close_w += w
    avg_rng = rng_sum / w_sum
    if any(float(u.get("_range", 0.0)) > 390.0 for u, _ in non_homing):
        return f"Weapon range exceeds 390m (FCS {fcs['Name']} loses intercept tracking past 390m and breaks lock at 450m)."
    # Mixed-tracking strategy (Chrightt #7): missile FCS paired with high Firearm Spec arms
    if (
        arms_firearm_spec is not None
        and arms_firearm_spec >= 115
        and fcs.get("MissileLockCorrection", 0) >= 120
        and any(u.get("_is_homing") for u in offensive)
    ):
        return None
    if avg_rng < 130 and fcs["CloseRangeAssist"] < 55:
        close_recs = (
            [("FC-006 ABBOT", "ABBOT"), ("FC-008 TALBOT", "TALBOT"), ("IA-C01F: OCELLUS", "OCELLUS")]
            if any(u.get("_is_homing") for u in offensive)
            else [("IA-C01F: OCELLUS", "OCELLUS"), ("FC-006 ABBOT", "ABBOT"), ("FC-008 TALBOT", "TALBOT")]
        )
        recs = _format_fcs_recs(close_recs, owned_fcs)
        return f"Close-range weapons (~{avg_rng:.0f}m) but FCS {fcs['Name']} only has Close Assist {fcs['CloseRangeAssist']} — consider {recs}."
    if 130 <= avg_rng < 260 and fcs["MediumRangeAssist"] < 50:
        recs = _format_fcs_recs(
            [("FCS-G2/P05", "P05"), ("IB-C03F: WLT 001", "WLT 001"), ("FC-008 TALBOT", "TALBOT")],
            owned_fcs,
        )
        return f"Mid-range weapons (~{avg_rng:.0f}m) but FCS {fcs['Name']} only has Medium Assist {fcs['MediumRangeAssist']} — consider {recs}."
    if avg_rng >= 130 and (close_w / w_sum) >= 0.35 and fcs["CloseRangeAssist"] < 55:
        recs = _format_fcs_recs(
            [("FC-008 TALBOT", "TALBOT"), ("FC-006 ABBOT", "ABBOT"), ("IB-C03F: WLT 001", "WLT 001")],
            owned_fcs,
        )
        return f"{(close_w / w_sum) * 100:.0f}% of direct-fire firepower is close-range (<130m) but FCS {fcs['Name']} only has Close Assist {fcs['CloseRangeAssist']} — consider {recs}."
    if avg_rng >= 260 and fcs["LongRangeAssist"] < 50:
        recs = _format_fcs_recs(
            [("VE-21A", "VE-21A"), ("VE-21B", "VE-21B"), ("IB-C03F: WLT 001", "WLT 001")],
            owned_fcs,
        )
        return f"Long-range weapons (~{avg_rng:.0f}m) but FCS {fcs['Name']} only has Long Assist {fcs['LongRangeAssist']} — consider {recs}."
    return None


def _compute_range_synergy(
    u: dict[str, Any],
    fcs: dict[str, Any],
    melee_boost: float,
) -> tuple[float, float]:
    """Return (synergy_score, weight); direct-fire guns outweigh auto-locking missiles."""
    if u.get("_is_homing"):
        return 0.75 + 0.0025 * (fcs["MissileLockCorrection"] + fcs["MultiLockCorrection"]) * 0.5, 0.45
    if u.get("_is_lunging_melee"):
        return 0.8 + 0.002 * fcs["CloseRangeAssist"] + 0.001 * (melee_boost / 5.0), 0.85
    if u.get("_is_ranged_melee"):
        return 0.82 + 0.002 * fcs["MediumRangeAssist"], 0.85
    if u.get("_is_melee"):
        return 0.8 + 0.002 * fcs["CloseRangeAssist"], 0.85
    if u.get("Description") in NON_TRACKING_DESCS:
        return 0.88, 0.45
    rng = u.get("_range", 200.0)
    if rng < 130:
        assist = fcs["CloseRangeAssist"]
    elif rng < 260:
        assist = fcs["MediumRangeAssist"]
    else:
        assist = fcs["LongRangeAssist"]
    return 0.75 + 0.003 * assist, 1.25


def is_arm_range_mismatch(ra: dict[str, Any], la: dict[str, Any]) -> bool:
    """Return True when both arms hold non-homing, non-melee direct-fire guns with ranges >= 90m apart."""
    for u in (ra, la):
        if (
            u["Name"] == "(NOTHING)"
            or u.get("_is_shield")
            or u.get("_is_melee")
            or u.get("_is_homing")
            or u.get("_has_hard_stance")
            or u.get("Description") in NON_TRACKING_DESCS
            or u.get("_range", 0.0) <= 0.0
        ):
            return False
    return abs(ra["_range"] - la["_range"]) >= 90.0


def compute_ac_stats(
    build: dict[str, str | None],
    os_tuning: dict[str, Any] | None = None,
    *,
    _pre_normalized_os: bool = False,
    _skip_warnings: bool = False,
    swap_style: str = "balanced",
) -> dict[str, Any]:
    """Compute exact AC6 stats + optimization scores for a build."""
    os_t = os_tuning if (_pre_normalized_os and os_tuning is not None) else normalize_os_tuning(os_tuning)
    swap_key = swap_style if swap_style in SWAP_PROFILES else "balanced"
    swap_prof = SWAP_PROFILES[swap_key]

    for s in ALL_SLOTS:
        val = build.get(s)
        if val is not None and not isinstance(val, str):
            raise ValueError(f"Invalid non-string value in slot '{s}': {val!r}")

    kn = CATALOG.by_kind_name
    head_n = build.get("head")
    core_n = build.get("core")
    arms_n = build.get("arms")
    legs_n = build.get("legs")
    head = kn.get(("Head", head_n)) if head_n and head_n != "(NOTHING)" else None
    core = kn.get(("Core", core_n)) if core_n and core_n != "(NOTHING)" else None
    arms = kn.get(("Arms", arms_n)) if arms_n and arms_n != "(NOTHING)" else None
    legs = kn.get(("Legs", legs_n)) if legs_n and legs_n != "(NOTHING)" else None
    if not (head and core and arms and legs):
        raise ValueError("Missing Frame part (Head/Core/Arms/Legs).")

    is_tank = legs.get("LegType") == "Tank"
    booster_n = build.get("booster")
    booster = CATALOG.none_booster if is_tank else (kn.get(("Booster", booster_n)) if booster_n and booster_n != "(NOTHING)" else None)
    fcs_n = build.get("fcs")
    gen_n = build.get("generator")
    fcs = kn.get(("FCS", fcs_n)) if fcs_n and fcs_n != "(NOTHING)" else None
    gen = kn.get(("Generator", gen_n)) if gen_n and gen_n != "(NOTHING)" else None
    exp_name = build.get("expansion")
    if exp_name and exp_name != "(NOTHING)":
        exp = kn.get(("Expansion", exp_name))
        if exp is None:
            raise ValueError(f"Invalid expansion: {exp_name}")
    else:
        exp = CATALOG.none_expansion
    if not (fcs and gen) or (not is_tank and (not booster or booster.get("Name") == "(NOTHING)")):
        raise ValueError("Missing valid Inner part (Booster/FCS/Generator).")

    units = []
    for s in UNIT_SLOTS:
        uname = build.get(s)
        if not uname or uname == "(NOTHING)":
            units.append(CATALOG.none_unit)
        else:
            uobj = kn.get(("Unit", uname))
            if uobj is None:
                raise ValueError(f"Invalid weapon in slot '{s}': {uname}")
            units.append(uobj)

    weight_units = sum(u.get("Weight", 0.0) for u in units)
    weight_frame = head["Weight"] + core["Weight"] + arms["Weight"] + legs["Weight"]
    weight_inner = booster.get("Weight", 0.0) + fcs["Weight"] + gen["Weight"]
    total_weight = weight_units + weight_frame + weight_inner

    arms_load = units[0].get("Weight", 0.0) + units[1].get("Weight", 0.0)
    arms_load_limit = arms["ArmsLoadLimit"]
    legs_load = total_weight - legs["Weight"]
    legs_load_limit = legs["LoadLimit"]

    en_load_units = sum(u.get("ENLoad", 0.0) for u in units)
    en_load_frame = head["ENLoad"] + core["ENLoad"] + arms["ENLoad"] + legs["ENLoad"]
    en_load_inner = booster.get("ENLoad", 0.0) + fcs["ENLoad"]
    total_en_load = en_load_units + en_load_frame + en_load_inner
    en_output = math.floor(gen["ENOutput"] * 0.01 * core["GeneratorOutputAdj"])

    overburdened = legs_load > legs_load_limit
    arms_overburdened = arms_load > arms_load_limit
    en_shortfall = total_en_load > en_output
    if _skip_warnings and (overburdened or arms_overburdened or en_shortfall):
        return {
            "valid": False,
            "overburdened": overburdened,
            "armsOverburdened": arms_overburdened,
            "enShortfall": en_shortfall,
        }

    ap = head["AP"] + core["AP"] + arms["AP"] + legs["AP"]
    def_k = head["AntiKineticDefense"] + core["AntiKineticDefense"] + arms["AntiKineticDefense"] + legs["AntiKineticDefense"]
    def_e = head["AntiEnergyDefense"] + core["AntiEnergyDefense"] + arms["AntiEnergyDefense"] + legs["AntiEnergyDefense"]
    def_x = head["AntiExplosiveDefense"] + core["AntiExplosiveDefense"] + arms["AntiExplosiveDefense"] + legs["AntiExplosiveDefense"]

    # OS Tuning ACS Dynamic Deflection Control reduces incoming damage by up to 15%
    # AC6 incoming damage multiplier is (2000 - Defense) / 1000
    mit_mult = 1.0 / (1.0 - (os_t["mitigation"] * OS_STEP_PCT["mitigation"]) / 100.0)
    eff_ap_k, eff_ap_e, eff_ap_x = (
        ap / max(0.1, (2000.0 - d) / 1000.0) * mit_mult
        for d in (def_k, def_e, def_x)
    )
    eff_ap_avg = (eff_ap_k + eff_ap_e + eff_ap_x) / 3.0

    # Slight durability bonus for equipped shield (legacy shieldMitigation kept intact; shieldScore blends IG/impact/duration)
    shield_bonus = sum(u.get("_damage_mit", 0.0) for u in units if u.get("_is_shield"))
    shield_score = sum(u.get("_shield_score", 0.0) for u in units if u.get("_is_shield"))
    att_stability = head["AttitudeStability"] + core["AttitudeStability"] + legs["AttitudeStability"]
    att_recovery = 100.0 * piecewise_linear(
        total_weight / 10000.0,
        [(4.0, 1.5), (6.0, 1.2), (8.0, 0.9), (11.0, 0.6), (14.0, 0.57)],
    )

    # Speeds
    load_ratio = legs_load / legs_load_limit if legs_load_limit > 0 else 2.0
    src = legs if is_tank else booster
    base_boost = legs["HighSpeedPerf"] if is_tank else booster["Thrust"] * 6.0 / 100.0
    if legs["Name"] == "EL-TL-11 FORTALEZA":
        boost_bp = TANK_FORTALEZA_BP
    elif legs["Name"] in ("VE-42B", "LG-022T BORNEMISSZA"):
        boost_bp = TANK_HEAVY_BP
    else:
        boost_bp = BOOST_BP

    def spd(base: float, bp: list[tuple[float, float]]) -> float:
        mult = piecewise_linear(total_weight / 10000.0, bp)
        if load_ratio > 1.0:
            mult *= piecewise_linear(load_ratio, OVERWEIGHT_BP)
        return base * mult

    boost_speed = spd(base_boost, boost_bp)
    qb_speed = spd(src["QBThrust"] / 50.0, QB_BP)
    ab_speed = spd(src["ABThrust"] * 6.0 / 100.0, AB_BP)
    upward_speed = spd(src["UpwardThrust"] * 6.0 / 100.0, UPWARD_BP)
    melee_boost = spd(src["MeleeAttackThrust"] * 6.0 / 100.0, MELEE_BP)

    qb_reload = src["QBReloadTime"] * piecewise_linear(
        (total_weight - src["QBReloadIdealWeight"]) / 10000.0,
        [(0.0, 1.0), (0.5, 1.1), (1.0, 1.3), (3.0, 3.0), (5.0, 3.5)],
    )
    qb_en = src["QBENConsumption"] * (2.0 - core["BoosterEfficiencyAdj"] / 100.0)
    ab_en = float(src.get("ABENConsumption") or 0.0)
    en_capacity = gen["ENCapacity"]
    max_ab_duration = en_capacity / ab_en if ab_en > 0 else 0.0
    en_supply_eff = 100.0 if en_shortfall else piecewise_linear(
        en_output - total_en_load,
        [(0.0, 1500.0), (1800.0, 9000.0), (3500.0, 16500.0)],
    )
    delay_factor = 2.0 - core["GeneratorSupplyAdj"] / 100.0
    en_recharge_delay = 1000.0 / gen["ENRecharge"] * delay_factor
    en_redline_delay = 1000.0 / gen["SupplyRecovery"] * delay_factor
    if gen.get("GeneratorType") == "Coral":
        post_rec = float(gen.get("PostRecoveryENSupply") or 0.0)
        full_recharge = en_redline_delay + max(0.0, en_capacity - post_rec) / en_supply_eff
    else:
        full_recharge = en_capacity / en_supply_eff + en_recharge_delay
    max_consec_qb = math.ceil(en_capacity / qb_en) if qb_en > 0 else 0

    # Offensive metrics with OS Tuning + Generator EN Firearm Spec + Arms Melee Spec + FCS synergy
    en_spec_mult = 1.0 + (gen["EnergyFirearmSpec"] - 100.0) * 0.005
    en_spec_time_mult = max(0.25, 2.0 - gen["EnergyFirearmSpec"] / 100.0)
    ml_lock_mult = max(0.25, 2.0 - fcs["MissileLockCorrection"] / 100.0)
    melee_spec_mult = 1.0 + (arms["MeleeSpecialization"] - 100.0) * 0.005
    dh_os_mult = 1.0 + (os_t["direct_hit"] * OS_STEP_PCT["direct_hit"]) / 100.0
    arms_load_ratio = arms_load / arms_load_limit if arms_load_limit > 0 else 2.0
    target_tracking = 100.0 * piecewise_linear(
        arms["FirearmSpecialization"],
        [(0.0, 0.0), (50.0, 0.8), (100.0, 0.9), (150.0, 1.0), (200.0, 1.2)],
    )
    if arms_load_ratio > 1.0:
        target_tracking *= piecewise_linear(
            arms_load_ratio,
            [(1.0, 1.0), (1.2, 0.5), (1.21, 0.3), (2.0, 0.05)],
        )

    total_dps = 0.0
    total_direct_dps = 0.0
    total_ips = 0.0
    total_acc_ips = 0.0
    raw_dps_sum = 0.0
    en_spec_dps = 0.0
    energy_dps = 0.0
    kinetic_dps = 0.0
    explosive_dps = 0.0
    coral_dps = 0.0
    recoil_load = 0.0
    melee_count = 0
    lunging_melee_count = 0
    homing_count = 0
    shield_count = 0
    vertical_kinetic_count = 0
    aoe_count = 0
    low_ammo_count = 0
    sustain_weapon_count = 0
    low_volley_count = 0
    good_charge_count = 0
    good_ranged_charge_count = 0
    total_ammo_cost = 0
    has_stagger_setup = False
    has_burst_punish = False
    hard_stance_count = 0
    charge_stance_count = 0
    max_pa_interference = 0.0
    pa_weapon_count = 0
    max_chg_en_delta = 0.0
    coral_weapon_count = 0
    has_burn = False
    has_shock = False
    has_shao_wei = False
    has_chainsaw = False
    manual_short_aoe_count = 0
    short_non_tracking_count = 0
    slow_proj_count = 0
    large_blast_count = 0
    tracking_firearm_count = 0
    best_charge_direct_dps = 0.0
    best_ranged_charge_direct_dps = 0.0
    melee_charge_direct_bonus = 0.0
    best_melee_punish_dmg = 0.0
    best_mobile_shot_impact = 0.0
    syn_weighted = 0.0
    syn_w_sum = 0.0
    band_close = 0.0
    band_mid = 0.0
    band_long = 0.0
    band_msl = 0.0
    equipped_unit_count = 0
    offensive_units: list[dict[str, Any]] = []
    offensive_scales: list[float] = []

    # Precompute Weapon Bay shared-trigger duty-cycle scaling per side (Right: 0/2, Left: 1/3)
    bay_mult: dict[int, tuple[float, float]] = {}
    bay_details: list[dict[str, Any]] = []
    bay_sw_per_sec = 0.0
    bay_wait_frac = 0.0
    bay_overheat_sides = 0
    for side_label, arm_i, back_i, arm_key in (("R", 0, 2, "RightArm"), ("L", 1, 3, "LeftArm")):
        arm_u, back_u = units[arm_i], units[back_i]
        if (
            arm_u["Name"] != "(NOTHING)"
            and back_u["Name"] != "(NOTHING)"
            and not arm_u.get("_is_shield")
            and not back_u.get("_is_shield")
            and back_u.get(arm_key)
        ):
            sim = simulate_weapon_bay_pair(arm_u, back_u, swap_prof["t_swap"])
            arm_melee_punish = bool(arm_u.get("_is_melee")) and not bool(back_u.get("_is_melee"))
            back_melee_punish = bool(back_u.get("_is_melee")) and not bool(arm_u.get("_is_melee"))
            d_floor = swap_prof["melee_direct_floor"]
            bay_mult[arm_i] = (sim["u_arm"], max(sim["u_arm"], d_floor) if arm_melee_punish else sim["u_arm"])
            bay_mult[back_i] = (sim["u_back"], max(sim["u_back"], d_floor) if back_melee_punish else sim["u_back"])
            bay_sw_per_sec += sim["sw_per_sec"]
            bay_wait_frac += sim["wait_frac"]
            if sim["has_overheat_gun"]:
                bay_overheat_sides += 1
            bay_details.append({
                "side": side_label,
                "arm": arm_u["Name"],
                "back": back_u["Name"],
                "uArm": sim["u_arm"],
                "uBack": sim["u_back"],
                "swPerSec": sim["sw_per_sec"],
                "waitFrac": sim["wait_frac"],
                "hasOverheat": sim["has_overheat_gun"],
            })

    for unit_idx, u in enumerate(units):
        if u["Name"] == "(NOTHING)":
            continue
        equipped_unit_count += 1
        if u.get("_is_shield"):
            shield_count += 1
            continue
        offensive_units.append(u)
        atk_t = u.get("_atk_type", "")
        dmg_mult = 1.0
        if u.get("_is_melee_spec"):
            dmg_mult *= melee_spec_mult
        if u.get("_is_melee"):
            melee_count += 1
            if u.get("_is_lunging_melee"):
                lunging_melee_count += 1
            dmg_mult *= 1.0 + (os_t["melee"] * OS_STEP_PCT["melee"]) / 100.0
        elif atk_t == "Kinetic":
            dmg_mult *= 1.0 + (os_t["kinetic"] * OS_STEP_PCT["kinetic"]) / 100.0
        elif atk_t == "Explosive":
            dmg_mult *= 1.0 + (os_t["explosive"] * OS_STEP_PCT["explosive"]) / 100.0
        elif atk_t == "Energy":
            dmg_mult *= 1.0 + (os_t["energy"] * OS_STEP_PCT["energy"]) / 100.0
        # MOONLIGHT uses both Melee Spec (arms) and EN Firearm Spec (generator); TAI-YANG-SHOU uses Explosive OS only
        u_dps = u["_dps"]
        u_direct_dps = u["_direct_dps"]
        u_ips = u["_ips"]
        u_acc = u["_acc_ips"]
        # Apply FCS MissileLockCorrection to homing lock time (incl. PFAU/SOUP) & EN Spec reload scaling to AURORA
        base_rel = u.get("_base_reload_time", 0.0)
        base_lock = u.get("_base_lock_time", 0.0)
        if base_rel > 0.0 and base_lock > 0.0:
            eff_rel = base_rel * (en_spec_time_mult if u["Name"] == "IA-C01W3: AURORA" else 1.0)
            eff_lock = base_lock * ml_lock_mult
            lock_del = u.get("_base_lock_delay", 0.0)
            raw_rf_h = u.get("_base_rf_raw", 0.0)
            hf = u.get("_pve_hit_factor", 1.0)
            if raw_rf_h > 0.0:
                eff_rf = 1.0 / max(1.0 / raw_rf_h, lock_del + eff_lock)
                grp_mag = u.get("_base_group_mag", 1.0)
                eff_dump = (grp_mag - 1.0) / eff_rf if grp_mag > 1.0 else 0.0
                eff_cycle = eff_rel + eff_dump + eff_lock
                u_dps = (grp_mag * u["_atk"] / eff_cycle) * hf
                u_ips = (grp_mag * u["_imp"] / eff_cycle) * hf
                u_acc = (grp_mag * u["_acc"] / eff_cycle) * hf
            else:
                eff_cycle = eff_rel + eff_lock + lock_del
                u_dps = (u["_atk"] / eff_cycle) * hf
                u_ips = (u["_imp"] / eff_cycle) * hf
                u_acc = (u["_acc"] / eff_cycle) * hf
            u_direct_dps = u_dps * (u["_dh_adj"] / 100.0)
        u_bay_sus = bay_mult[unit_idx][0] if unit_idx in bay_mult else 1.0
        offensive_scales.append(u_bay_sus)
        u_dps_scaled = u_dps * u_bay_sus
        raw_dps_sum += u_dps_scaled
        if u.get("_is_en_weapon"):
            dmg_mult *= en_spec_mult
            en_spec_dps += u_dps_scaled
        if atk_t == "Energy":
            energy_dps += u_dps_scaled
        elif atk_t == "Kinetic":
            kinetic_dps += u_dps_scaled
        elif atk_t == "Explosive":
            explosive_dps += u_dps_scaled
        if u.get("_is_coral"):
            coral_weapon_count += 1
            coral_dps += u_dps_scaled
        if u["Name"] == "DF-GA-09 SHAO-WEI":
            has_shao_wei = True
        elif u["Name"] == "WB-0010 DOUBLE TROUBLE":
            has_chainsaw = True
        if u.get("_is_manual_short_aoe"):
            manual_short_aoe_count += 1
        if u.get("_is_short_non_tracking"):
            short_non_tracking_count += 1
        is_tracking_proj = (not u.get("_is_homing")) and (not u.get("_is_melee")) and (u.get("Description") not in NON_TRACKING_DESCS)
        if is_tracking_proj and (not u.get("_is_short_non_tracking")) and (0.0 < u.get("_bullet_speed", 0.0) <= 1200.0):
            slow_proj_count += 1
        if is_tracking_proj and u.get("_blast_radius", 0.0) >= 60.0:
            large_blast_count += 1
        if u.get("Description") not in NON_TRACKING_DESCS and u.get("Description") not in ORBIT_DESCS and not u.get("_is_melee") and not u.get("_is_homing"):
            tracking_firearm_count += 1
        eff_tag = u.get("_add_effect", "")
        if eff_tag == "ACS Failure":
            has_burn = True
        elif eff_tag == "Shock":
            has_shock = True
        chg_delta = u.get("_chg_en_delta", 0.0)
        if chg_delta > max_chg_en_delta:
            max_chg_en_delta = chg_delta
        # Generator-adjusted charge-mode direct DPS (ChargeTime scales with EN Firearm Spec; homing lock scales with MLC)
        u_chg_direct = u.get("_chg_direct_dps", 0.0)
        u_chg_acc = u.get("_chg_acc_ips", 0.0)
        chg_lock_eff = u.get("_chg_lock_time", 0.0) * ml_lock_mult + u.get("_chg_lock_delay", 0.0)
        if u.get("_chg_time", 0.0) > 0.0 and (u.get("_is_en_weapon") or u.get("_chg_lock_time", 0.0) > 0.0):
            eff_chg_t = u["_chg_time"] * (en_spec_time_mult if u.get("_is_en_weapon") else 1.0)
            en_chg_cycle = eff_chg_t + u.get("_chg_cool_cycle", 0.0) + chg_lock_eff
            if en_chg_cycle > 0.0:
                hf = u.get("_pve_hit_factor", 1.0)
                u_chg_direct = (u["_chg_atk"] / en_chg_cycle) * (u["_chg_dh"] / 100.0) * dmg_mult * dh_os_mult * hf
                u_chg_acc = (u["_chg_acc"] / en_chg_cycle) * hf
        else:
            u_chg_direct *= dmg_mult * dh_os_mult
        u_fc_direct = u.get("_full_chg_direct_dps", 0.0) * dmg_mult * dh_os_mult
        u_fc_acc = u.get("_full_chg_acc_ips", 0.0)
        if u.get("_is_en_weapon") and u.get("_fc_time", 0.0) > 0.0:
            en_fc_cycle = u["_fc_time"] * en_spec_time_mult + u.get("_fc_cool_cycle", 0.0)
            if en_fc_cycle > 0.0:
                hf = u.get("_pve_hit_factor", 1.0)
                u_fc_direct = (u["_fc_atk"] / en_fc_cycle) * (u["_fc_dh"] / 100.0) * dmg_mult * dh_os_mult * hf
                u_fc_acc = (u["_fc_acc"] / en_fc_cycle) * hf
        if u_fc_direct > u_chg_direct:
            u_chg_direct = u_fc_direct
        if u_fc_acc > u_chg_acc:
            u_chg_acc = u_fc_acc
        u_chg_direct_eff = u_chg_direct * (bay_mult[unit_idx][1] if unit_idx in bay_mult else 1.0)
        if u_chg_direct_eff > best_charge_direct_dps:
            best_charge_direct_dps = u_chg_direct_eff
        if not u.get("_is_melee") and u_chg_direct_eff > best_ranged_charge_direct_dps:
            best_ranged_charge_direct_dps = u_chg_direct_eff
        if u.get("_is_melee"):
            u_dir_base = u_direct_dps * dmg_mult * dh_os_mult * (bay_mult[unit_idx][1] if unit_idx in bay_mult else 1.0)
            if u_chg_direct_eff > u_dir_base:
                melee_charge_direct_bonus += u_chg_direct_eff - u_dir_base
            ch_hits = float(u.get("ConsecutiveHits") or 1.0)
            single_unchg = u["_atk"] * ch_hits * (u["_dh_adj"] / 100.0) * dmg_mult * dh_os_mult
            single_chg = u.get("_chg_atk", 0.0) * (u.get("_chg_dh", u["_dh_adj"]) / 100.0) * dmg_mult * dh_os_mult
            punish_dmg = max(single_unchg, single_chg)
            if punish_dmg > best_melee_punish_dmg:
                best_melee_punish_dmg = punish_dmg
        elif (
            u.get("ReloadType") == "Single Shot"
            and not u.get("_is_homing")
            and not u.get("_has_hard_stance")
            and not u.get("_is_low_pve_utility")
        ):
            shot_imp = u["_imp"] * u.get("_pve_hit_factor", 1.0)
            if shot_imp > best_mobile_shot_impact:
                best_mobile_shot_impact = shot_imp

        # FCS range-band synergy (direct-fire guns outweigh homing missiles)
        syn_s, syn_w = _compute_range_synergy(u, fcs, melee_boost)
        syn_weighted += syn_s * syn_w
        syn_w_sum += syn_w

        # Apply Weapon Bay shared-trigger duty-cycle scaling to sustained output
        if unit_idx in bay_mult:
            u_sus, u_dir = bay_mult[unit_idx]
            total_dps += u_dps * dmg_mult * u_sus
            total_direct_dps += u_direct_dps * dmg_mult * dh_os_mult * u_dir
            total_ips += u_ips * u_sus
            total_acc_ips += u_acc * u_sus
        else:
            total_dps += u_dps * dmg_mult
            total_direct_dps += u_direct_dps * dmg_mult * dh_os_mult
            total_ips += u_ips
            total_acc_ips += u_acc

        is_homing = u.get("_is_homing")
        if is_homing:
            homing_count += 1
        if u.get("_is_vertical_kinetic"):
            vertical_kinetic_count += 1
        if u.get("_has_aoe"):
            aoe_count += 1
        if u.get("_is_low_ammo"):
            low_ammo_count += 1
        if u.get("_is_sustain_weapon"):
            sustain_weapon_count += 1
        if u.get("_is_low_volley"):
            low_volley_count += 1
        if (u_chg_direct > u_direct_dps * dmg_mult * dh_os_mult * 1.15) or (u_chg_acc > u_acc * 1.15):
            good_charge_count += 1
            if not u.get("_is_melee"):
                good_ranged_charge_count += 1
        if u.get("_has_hard_stance"):
            hard_stance_count += 1
        if u.get("_has_charge_stance"):
            charge_stance_count += 1
        ptags = u.get("_pairing_tags")
        if ptags:
            if "stagger_setup" in ptags:
                has_stagger_setup = True
            if "burst_punish" in ptags:
                has_burst_punish = True
        # Pulse Shield Launcher (EULE/60D) deploys defensive walls that block your own shots — not an offensive shield breaker
        pa_i = 0.0 if u.get("Description") == "Pulse Shield Launcher" else u.get("_pa_interference", 0.0)
        if pa_i > max_pa_interference:
            max_pa_interference = pa_i
        if pa_i >= 200.0:
            pa_weapon_count += 1
        recoil_load += u.get("_recoil_load", 0.0)
        if not u.get("_is_melee"):
            tr = u.get("TotalRounds") or 0
            if tr > 0:
                total_ammo_cost += int(u.get("_bullet_cost", 0)) * int(tr)
        b = u.get("_range_band", "mid")
        bw = (u_dps + u_acc) * u_bay_sus
        if b == "close" or b == "melee":
            band_close += bw
        elif b == "long":
            band_long += bw
        elif b == "missile":
            band_msl += bw
        else:
            band_mid += bw

    avg_synergy = (syn_weighted / syn_w_sum) if syn_w_sum > 0 else 0.75
    fcs_avg = (fcs["CloseRangeAssist"] + fcs["MediumRangeAssist"] + fcs["LongRangeAssist"]) / 3.0
    fcs_range_warning = None if _skip_warnings else _fcs_range_warning(
        fcs, offensive_units, arms_firearm_spec=arms["FirearmSpecialization"], offensive_scales=offensive_scales
    )
    en_charge_supply_eff = 100.0 if (total_en_load + max_chg_en_delta > en_output) else piecewise_linear(
        en_output - (total_en_load + max_chg_en_delta),
        [(0.0, 1500.0), (1800.0, 9000.0), (3500.0, 16500.0)],
    )
    leg_type = legs.get("LegType", "")
    is_tetra = leg_type == "Tetrapod"
    effective_firing_stance = 0 if (is_tank or is_tetra) else hard_stance_count

    ra, la = units[0], units[1]
    ra_desc = ra.get("Description") or ""
    la_desc = la.get("Description") or ""
    akimbo_pistol = ra_desc in AKIMBO_PISTOL_DESCS and la_desc in AKIMBO_PISTOL_DESCS
    akimbo_pair = akimbo_pistol or (ra_desc in AKIMBO_PAIR_DESCS and la_desc == ra_desc)
    arm_range_mismatch = is_arm_range_mismatch(ra, la)

    en_weapon_ratio = (en_spec_dps / raw_dps_sum) if raw_dps_sum > 0 else 0.0
    energy_weapon_ratio = (energy_dps / raw_dps_sum) if raw_dps_sum > 0 else 0.0
    kinetic_weapon_ratio = (kinetic_dps / raw_dps_sum) if raw_dps_sum > 0 else 0.0
    explosive_weapon_ratio = (explosive_dps / raw_dps_sum) if raw_dps_sum > 0 else 0.0
    coral_weapon_ratio = (coral_dps / raw_dps_sum) if raw_dps_sum > 0 else 0.0

    # Weight class breakpoints aligned with BOOST_BP & Patch 1.03.1+ curve (62.5k / 75k / 80k)
    if total_weight < 62500.0:
        weight_class = "Lightweight"
    elif total_weight <= 75000.0 or (is_tank and total_weight < 80000.0):
        weight_class = "Midweight"
    elif total_weight < 80000.0:
        weight_class = "Deadweight"
    else:
        weight_class = "Heavyweight"
    is_deadweight = (not is_tank) and (75000.0 < total_weight < 80000.0)

    # Tetrapod hover speeds
    ow_mult = piecewise_linear(load_ratio, OVERWEIGHT_BP) if load_ratio > 1.0 else 1.0
    hover_speed = round(float(legs["BaseHoverSpeed"]) * ow_mult, 1) if is_tetra and legs.get("BaseHoverSpeed") else None
    hover_qb_speed = round(float(legs["BaseHoverQBSpeed"]) * ow_mult, 1) if is_tetra and legs.get("BaseHoverQBSpeed") else None
    qb_jet_duration = float(src.get("QBJetDuration") or 0.0)

    # Primary combat band weighted by weapon impact + DPS
    if offensive_units:
        primary_band = "close"
        best_bw = band_close
        if band_mid > best_bw:
            primary_band, best_bw = "mid", band_mid
        if band_long > best_bw:
            primary_band, best_bw = "long", band_long
        if band_msl > best_bw:
            primary_band = "missile"
    else:
        primary_band = "mid"

    # Expansion bonus (small survivability/offense bonus score metadata)
    exp_name = exp.get("Name", "(NOTHING)")

    return {
        "ap": round(ap),
        "defKinetic": round(def_k),
        "defEnergy": round(def_e),
        "defExplosive": round(def_x),
        "effectiveAP": round(eff_ap_avg),
        "effectiveAPKinetic": round(eff_ap_k),
        "effectiveAPEnergy": round(eff_ap_e),
        "effectiveAPExplosive": round(eff_ap_x),
        "attitudeStability": round(att_stability),
        "attitudeRecovery": round(att_recovery, 1),
        "shieldMitigation": round(shield_bonus, 1),
        "shieldScore": round(shield_score, 1),
        "boostSpeed": round(boost_speed, 1),
        "qbSpeed": round(qb_speed, 1),
        "qbReloadTime": round(qb_reload, 2),
        "qbENConsumption": round(qb_en),
        "qbJetDuration": round(qb_jet_duration, 2),
        "hoverSpeed": hover_speed,
        "hoverQBSpeed": hover_qb_speed,
        "maxConsecQB": max_consec_qb,
        "abSpeed": round(ab_speed, 1),
        "abENConsumption": round(ab_en),
        "maxABDuration": round(max_ab_duration, 1),
        "upwardSpeed": round(upward_speed, 1),
        "upwardENConsumption": round(float(src.get("UpwardENConsumption") or 0.0)),
        "meleeBoost": round(melee_boost, 1),
        "meleeAtkENConsump": round(float(booster.get("MeleeAtkENConsump") or 0.0)) if not is_tank else 0,
        "jumpHeight": round(float(legs.get("JumpHeight") or 0.0)),
        "jumpDistance": round(float(legs.get("JumpDistance") or 0.0)),
        "enCapacity": round(en_capacity),
        "enOutput": round(en_output),
        "enLoad": round(total_en_load),
        "enSupplyEfficiency": round(en_supply_eff),
        "enChargeEnLoadPeak": round(max_chg_en_delta),
        "enChargeSupplyEff": round(en_charge_supply_eff),
        "enRechargeDelay": round(en_recharge_delay, 2),
        "enRedlineDelay": round(en_redline_delay, 2),
        "fullRechargeTime": round(full_recharge, 2),
        "generatorType": gen.get("GeneratorType", ""),
        "postRecoveryENSupply": round(gen.get("PostRecoveryENSupply", 0)),
        "enFirearmSpec": round(gen.get("EnergyFirearmSpec", 100)),
        "coreOutputAdj": round(core.get("GeneratorOutputAdj", 100)),
        "coreSupplyAdj": round(core.get("GeneratorSupplyAdj", 100)),
        "armsMeleeSpec": round(arms.get("MeleeSpecialization", 100)),
        "armsFirearmSpec": round(arms.get("FirearmSpecialization", 100)),
        "armsRecoilControl": round(arms.get("RecoilControl", 100)),
        "totalWeight": round(total_weight),
        "totalLoad": round(legs_load),
        "loadLimit": round(legs_load_limit),
        "totalArmsLoad": round(arms_load),
        "armsLoadLimit": round(arms_load_limit),
        "weightClass": weight_class,
        "isDeadweight": is_deadweight,
        "overburdened": overburdened,
        "armsOverburdened": arms_overburdened,
        "enShortfall": en_shortfall,
        "valid": not (overburdened or arms_overburdened or en_shortfall),
        "legType": leg_type,
        "dps": round(total_dps, 1),
        "directDps": round(total_direct_dps, 1),
        "impactPerSec": round(total_ips, 1),
        "accImpactPerSec": round(total_acc_ips, 1),
        "targetTracking": round(target_tracking, 1),
        "closeAssist": round(fcs["CloseRangeAssist"]),
        "fcsAvg": round(fcs_avg, 1),
        "rangeSynergy": round(avg_synergy, 3),
        **({} if _skip_warnings else {"fcsRangeWarning": fcs_range_warning}),
        "akimboPistol": akimbo_pistol,
        "akimboPair": akimbo_pair,
        "armRangeMismatch": arm_range_mismatch,
        "meleeCount": melee_count,
        "lungingMeleeCount": lunging_melee_count,
        "homingWeaponCount": homing_count,
        "shieldCount": shield_count,
        "verticalKineticCount": vertical_kinetic_count,
        "aoeWeaponCount": aoe_count,
        "lowAmmoCount": low_ammo_count,
        "sustainWeaponCount": sustain_weapon_count,
        "lowVolleyCount": low_volley_count,
        "goodChargeCount": good_charge_count,
        "goodRangedChargeCount": good_ranged_charge_count,
        "bestChargeDirectDps": round(best_charge_direct_dps, 1),
        "bestRangedChargeDirectDps": round(best_ranged_charge_direct_dps, 1),
        "meleeChargeDirectBonus": round(melee_charge_direct_bonus, 1),
        "bestMeleePunishDmg": round(best_melee_punish_dmg, 0),
        "bestMobileShotImpact": round(best_mobile_shot_impact, 1),
        "coralWeaponCount": coral_weapon_count,
        "hasBurn": has_burn,
        "hasShock": has_shock,
        "hasShaoWei": has_shao_wei,
        "hasChainsaw": has_chainsaw,
        "manualShortAoeCount": manual_short_aoe_count,
        "shortNonTrackingCount": short_non_tracking_count,
        "slowProjCount": slow_proj_count,
        "largeBlastCount": large_blast_count,
        "trackingFirearmCount": tracking_firearm_count,
        "scanStandbyTime": round(float(head.get("ScanStandbyTime") or 0.0), 1),
        "scanDistance": round(float(head.get("ScanDistance") or 0.0)),
        "scanEffectDuration": round(float(head.get("ScanEffectDuration") or 0.0), 1),
        "systemRecovery": round(float(head.get("SystemRecovery") or 0.0)),
        "chgIdealRangeMax": round(max((u.get("_chg_ideal_range", 0.0) for u in offensive_units), default=0.0)),
        "totalAmmoCost": total_ammo_cost,
        "hasStaggerPunishCombo": has_stagger_setup and has_burst_punish,
        "hardStanceCount": hard_stance_count,
        "chargeStanceCount": charge_stance_count,
        "effectiveFiringStance": effective_firing_stance,
        "enWeaponRatio": round(en_weapon_ratio, 2),
        "energyWeaponRatio": round(energy_weapon_ratio, 2),
        "kineticWeaponRatio": round(kinetic_weapon_ratio, 2),
        "explosiveWeaponRatio": round(explosive_weapon_ratio, 2),
        "coralWeaponRatio": round(coral_weapon_ratio, 2),
        "recoilLoad": round(recoil_load, 1),
        "primaryRangeBand": primary_band,
        "maxPAInterference": round(max_pa_interference, 0),
        "paWeaponCount": pa_weapon_count,
        "expansion": exp_name,
        "equippedUnitCount": equipped_unit_count,
        "swapStyle": swap_key,
        "bayPairCount": len(bay_details),
        "baySwapPerSec": round(bay_sw_per_sec, 3),
        "bayWaitFrac": round(bay_wait_frac / len(bay_details), 3) if bay_details else 0.0,
        "bayOverheatSides": bay_overheat_sides,
        "bayDetails": bay_details,
    }


ARCHETYPE_DISPLAY_LABELS: dict[str, str] = {
    "empty": "No Weapons Equipped",
    "pulse_breaker": "Pulse Shield Breaker",
    "energy_spec": "Energy Firepower (EN Firearm Spec)",
    "tank_juggernaut": "Tank Juggernaut (Brute-Force)",
    "melee_rush": "Close-Range Stagger & Melee Punish",
    "tetra_artillery": "Tetrapod Hover Heavy Artillery",
    "missile_kite": "Mobile Missile / AoE Pressure",
    "mid_kinetic": "Mid-Range All-Rounder",
}


def classify_archetype(stats: dict[str, Any]) -> str:
    """Single source of truth for classifying an AC build into its canonical archetype ID."""
    if stats.get("equippedUnitCount", 0) == 0:
        return "empty"
    if stats.get("paWeaponCount", 0) >= 2 or stats.get("maxPAInterference", 0) >= 450:
        return "pulse_breaker"
    if stats.get("enWeaponRatio", 0.0) >= 0.45 and stats.get("enFirearmSpec", 100) >= 120:
        return "energy_spec"
    if stats.get("legType") == "Tank":
        return "tank_juggernaut"
    if stats.get("lungingMeleeCount", 0) >= 1:
        return "melee_rush"
    if stats.get("legType") == "Tetrapod" and (stats.get("hardStanceCount", 0) >= 1 or stats.get("chargeStanceCount", 0) >= 1):
        return "tetra_artillery"
    if stats.get("homingWeaponCount", 0) >= 2 and stats.get("hardStanceCount", 0) == 0 and stats.get("primaryRangeBand") == "missile":
        return "missile_kite"
    return "mid_kinetic"


def analyze_build(
    build: dict[str, str | None],
    stats: dict[str, Any],
    os_tuning: dict[str, Any] | None = None,
    owned_fcs: set[str] | None = None,
    mission: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Diagnose an AC6 build's PvE archetype, strengths, and part-synergy issues."""
    units = [CATALOG.get("Unit", build.get(s)) for s in UNIT_SLOTS]
    offensive = [u for u in units if u["Name"] != "(NOTHING)" and not u.get("_is_shield")]
    fcs = CATALOG.get("FCS", build.get("fcs"))
    booster = CATALOG.get("Booster", build.get("booster"))

    leg_type = stats.get("legType", "")
    gen_type = stats.get("generatorType", "")

    archetype_id = classify_archetype(stats)
    archetype = ARCHETYPE_DISPLAY_LABELS.get(archetype_id, ARCHETYPE_DISPLAY_LABELS["mid_kinetic"])

    strengths: list[str] = []
    issues: list[dict[str, str]] = []

    if stats.get("equippedUnitCount", 0) == 0:
        issues.append({"severity": "warn", "text": "No weapons equipped in any of the 4 slots."})

    # Hard validity errors
    if stats.get("overburdened"):
        if (os_tuning or {}).get("weight_control"):
            issues.append({"severity": "error", "text": f"Legs overburdened ({stats['totalLoad']:,} / {stats['loadLimit']:,}) — deployable with Weight Control OS Tuning, but Boost/QB Speed are reduced."})
        else:
            issues.append({"severity": "error", "text": f"Legs overburdened ({stats['totalLoad']:,} / {stats['loadLimit']:,}) — reduce weapon/frame weight or pick higher-load legs."})
    if stats.get("armsOverburdened"):
        issues.append({"severity": "error", "text": f"Arms overburdened ({stats['totalArmsLoad']:,} / {stats['armsLoadLimit']:,}) — Target Tracking suffers heavily."})
    if stats.get("enShortfall"):
        issues.append({"severity": "error", "text": f"EN shortfall ({stats['enLoad']:,} / {stats['enOutput']:,}) — cannot sortie; upgrade Generator or Core EN Output Adj."})

    # Weight class breakpoint (only flag when actually inside the 75k-80k deadweight band)
    if stats.get("isDeadweight"):
        drop_kg = stats["totalWeight"] - 75000
        add_kg = 80000 - stats["totalWeight"]
        issues.append({
            "severity": "warn",
            "text": (
                f"Inside the 75k–80k deadweight zone ({stats['totalWeight']:,}): large speed penalty without Heavyweight durability "
                f"— drop {drop_kg:,} to hit ≤75,000 or add {add_kg:,} to reach ≥80,000."
            ),
        })

    # Firing stance check
    if stats.get("effectiveFiringStance", 0) >= 2:
        issues.append({
            "severity": "warn",
            "text": f"{stats['effectiveFiringStance']} weapons trigger Firing Stance lock on {leg_type} legs — leaves you exposed if fired outside Stagger punish windows. Keep at most 1 for punish, or switch to Tetrapod/Tank.",
        })
    elif leg_type in ("Tetrapod", "Tank") and (stats.get("hardStanceCount", 0) + stats.get("chargeStanceCount", 0)) >= 2:
        if leg_type == "Tetrapod":
            strengths.append("Tetrapod legs negate Firing Stance lock while hovering (grounded heavy back weapons still trigger stance)")
        else:
            strengths.append("Tank legs completely negate Firing Stance lock for heavy weapons")

    infinite_en = bool((mission or {}).get("infinite_en"))
    # FCS vs weapon range band
    if fcs and offensive:
        bay_slot_scale: dict[str, float] = {}
        for d in (stats.get("bayDetails") or ()):
            if d.get("side") == "R":
                bay_slot_scale["rightArm"] = float(d.get("uArm", 1.0))
                bay_slot_scale["rightBack"] = float(d.get("uBack", 1.0))
            elif d.get("side") == "L":
                bay_slot_scale["leftArm"] = float(d.get("uArm", 1.0))
                bay_slot_scale["leftBack"] = float(d.get("uBack", 1.0))
        offensive_scales = [
            bay_slot_scale.get(s, 1.0)
            for s, u in zip(UNIT_SLOTS, units)
            if u["Name"] != "(NOTHING)" and not u.get("_is_shield")
        ]
        if owned_fcs is not None:
            fcs_warn = _fcs_range_warning(
                fcs, offensive, owned_fcs=owned_fcs, arms_firearm_spec=stats.get("armsFirearmSpec"), offensive_scales=offensive_scales
            )
        else:
            fcs_warn = stats["fcsRangeWarning"] if "fcsRangeWarning" in stats else _fcs_range_warning(
                fcs, offensive, arms_firearm_spec=stats.get("armsFirearmSpec"), offensive_scales=offensive_scales
            )
        if fcs_warn:
            issues.append({"severity": "warn", "text": fcs_warn})
        if fcs["Name"] == "IB-C03F: WLT 001" and stats.get("primaryRangeBand") != "long" and not infinite_en and stats.get("enSupplyEfficiency", 0) < 6000:
            issues.append({
                "severity": "tip",
                "text": "FCS WLT 001 costs +254 EN Load over P05 — unless you need long-range assist, FCS-G2/P05 frees EN for faster recharge.",
            })
        if stats.get("homingWeaponCount", 0) >= 2 and fcs["MissileLockCorrection"] < 95:
            ml_recs = _format_fcs_recs(
                [("FCS-G2/P10SLT", "P10SLT"), ("FCS-G2/P12SML", "P12SML")],
                owned_fcs,
            )
            issues.append({
                "severity": "tip",
                "text": f"Heavy Missile/Drone loadout, but FCS {fcs['Name']} locks slowly (Missile Lock {fcs['MissileLockCorrection']}) — consider {ml_recs}.",
            })

    # Energy weapon <-> Generator synergy
    off_names = {u["Name"] for u in offensive}
    if stats.get("enWeaponRatio", 0.0) >= 0.45:
        if stats.get("enFirearmSpec", 100) >= 120:
            bonus_pct = round((stats["enFirearmSpec"] - 100) * 0.5)
            strengths.append(f"Generator {build.get('generator')} boosts Energy weapon damage by +{bonus_pct}%")
        else:
            issues.append({
                "severity": "warn",
                "text": f"Heavy Energy weapon use ({int(stats['enWeaponRatio']*100)}% DPS), but Generator {build.get('generator')} only has EN Firearm Spec {stats['enFirearmSpec']} — switch to VE-20B/VE-20C for a huge damage boost.",
            })
    elif (not infinite_en) and stats.get("enFirearmSpec", 100) >= 120 and stats.get("enWeaponRatio", 0.0) < 0.15:
        if stats.get("coralWeaponCount", 0) >= 1 and stats.get("enWeaponRatio", 0.0) == 0.0:
            issues.append({
                "severity": "tip",
                "text": f"Generator {build.get('generator')} (EN Spec {stats['enFirearmSpec']}) does NOT boost Coral weapons — a Combustion/Coral generator frees EN Output & Capacity.",
            })
        else:
            issues.append({
                "severity": "tip",
                "text": f"Generator {build.get('generator')} (EN Spec {stats['enFirearmSpec']}) barely benefits this loadout — a Combustion/Coral generator gives better EN flow.",
            })
    elif (stats.get("enFirearmSpec", 100) < 95 and stats.get("enWeaponRatio", 0.0) > 0.0) or (
        "IA-C01W2: MOONLIGHT" in off_names and stats.get("enFirearmSpec", 100) < 100
    ):
        pen_pct = round((100 - stats["enFirearmSpec"]) * 0.5)
        issues.append({
            "severity": "tip",
            "text": f"Generator {build.get('generator')} (EN Spec {stats['enFirearmSpec']}) cuts Energy firearm damage by -{pen_pct}% and slows charge (affects MOONLIGHT/EN guns).",
        })

    # Core <-> Generator / Booster synergy (skip regen tips on Infinite-EN missions like M43)
    if not infinite_en:
        if gen_type == "Coral":
            if stats.get("coreSupplyAdj", 100) >= 106:
                strengths.append(f"Core {build.get('core')} (Supply Adj {stats['coreSupplyAdj']}) shortens redline recharge on Coral Generator")
            else:
                issues.append({
                    "severity": "tip",
                    "text": "Coral Generators recover slowly unless redlined — pair with a high Supply Adj core (MAIN DISH, LAMMERGEIER/40F, HAL 826) for smoother EN flow.",
                })
        elif (
            stats.get("enFirearmSpec", 100) >= 125
            and stats.get("enSupplyEfficiency", 0) < 2500
            and build.get("core") not in ("IA-C01C: EPHEMERA", "IB-C03C: HAL 826", "VE-40A")
        ):
            issues.append({
                "severity": "tip",
                "text": f"Generator {build.get('generator')} has low EN Output, slowing recharge ({stats['enSupplyEfficiency']:,}) — consider a high Output Adj core (EPHEMERA, HAL 826, VE-40A).",
            })
        elif not stats.get("enShortfall") and stats.get("enSupplyEfficiency", 0) < 2200:
            issues.append({
                "severity": "tip",
                "text": f"Tight EN margin (Supply Efficiency {stats['enSupplyEfficiency']:,}, Full Recharge {stats['fullRechargeTime']:.2f}s) — freeing EN Load noticeably speeds recharge.",
            })
        if stats.get("coreSupplyAdj", 100) < 80:
            delay_pen = 100 - int(stats["coreSupplyAdj"])
            extra = " and Booster Efficiency Adj 76 (+24% QB EN cost)" if build.get("core") == "DF-BD-08 TIAN-QIANG" else ""
            issues.append({
                "severity": "tip",
                "text": f"Core {build.get('core')} has very low Generator Supply Adj ({stats['coreSupplyAdj']}) — EN recharge delay is +{delay_pen}% slower{extra}.",
            })
        if build.get("generator") == "AG-T-005 HOKUSHI" and stats.get("enRedlineDelay", 0.0) >= 2.3:
            issues.append({
                "severity": "tip",
                "text": f"HOKUSHI recovers fast when not empty ({stats['enRechargeDelay']:.2f}s) but redlines slowly ({stats['enRedlineDelay']:.2f}s) — avoid draining to zero.",
            })
        if stats.get("enChargeEnLoadPeak", 0) > 0:
            chg_eff = stats.get("enChargeSupplyEff", 9999)
            base_eff = max(1, stats.get("enSupplyEfficiency", 1))
            if chg_eff <= 100 or (chg_eff < 2200 and chg_eff < base_eff * 0.85) or chg_eff < base_eff * 0.65:
                issues.append({
                    "severity": "tip",
                    "text": f"Holding weapon charge adds +{stats['enChargeEnLoadPeak']} EN Load, dropping Supply Efficiency to {chg_eff:,} while charging.",
                })
    if (not infinite_en) and build.get("core") == "CC-2000 ORBITER":
        issues.append({
            "severity": "tip",
            "text": "Core ORBITER loses on net EN to VP-40S on every generator above 875 EN Output (Patch 1.09).",
        })
    if (not infinite_en) and build.get("generator") == "AG-J-098 JOSO":
        issues.append({
            "severity": "tip",
            "text": "Generator JOSO is outclassed by VE-20A on EN Output (+580), Capacity, Recharge, and EN Spec for only +170 weight (VE-20A has slower redline recovery).",
        })

    # Booster traps & QB Reload Ideal Weight (non-Tank only)
    if not (leg_type == "Tank") and booster and booster.get("Name") != "(NOTHING)":
        b_name = booster["Name"]
        base_qb_rel = float(booster.get("QBReloadTime") or 0.0)
        ideal_w = int(booster.get("QBReloadIdealWeight") or 0)
        if base_qb_rel > 0 and stats.get("qbReloadTime", 0.0) > base_qb_rel * 1.6:
            issues.append({
                "severity": "tip",
                "text": (
                    f"Booster {b_name} QB Reload stretched ({stats['qbReloadTime']:.2f}s vs {base_qb_rel:.2f}s base) — "
                    f"weight {stats['totalWeight']:,} exceeds ideal {ideal_w:,}."
                ),
            })
        if b_name == "BST-G2/P06SPD" and stats.get("qbSpeed", 0.0) <= stats.get("boostSpeed", 0.0) * 1.05:
            issues.append({
                "severity": "tip",
                "text": "P06SPD QB speed barely exceeds boost speed in mid-air — QB sideways/backwards rather than straight ahead.",
            })
        elif (not infinite_en) and b_name == "IA-C01B: GILLS" and stats.get("totalWeight", 0) < 70000:
            issues.append({
                "severity": "tip",
                "text": "GILLS rapid 0.30s QB drains EN quickly on lightweight frames (74k–75k or ALULA/NGI 001 is steadier).",
            })
        elif (not infinite_en) and b_name == "BC-0400 MULE" and leg_type == "Tetrapod":
            issues.append({
                "severity": "tip",
                "text": "MULE's low Upward EN cost does not reduce Tetrapod hover EN drain (hover cost is fixed per leg).",
            })
        elif b_name == "BC-0600 12345" and stats.get("totalWeight", 0) < 93500:
            issues.append({
                "severity": "tip",
                "text": "Booster 12345 is tuned for ultra-heavy frames (Ideal Weight 97,000); P04/NGI 001 usually performs better below ~93.5k.",
            })

    # Head Scan / System Recovery diagnostics
    scan_cd = float(stats.get("scanStandbyTime") or 0.0)
    needs_fast_scan = bool((mission or {}).get("stealth_enemies")) or any(
        float(u.get("HomingLockTime") or 0.0) >= 2.8 or u["Name"] in ("Vvc-700LD", "Vvc-70VPM")
        for u in offensive
    )
    if scan_cd >= 10.0 and needs_fast_scan:
        why = "against stealth enemies" if (mission or {}).get("stealth_enemies") else "with lock-on weapons"
        issues.append({
            "severity": "tip",
            "text": f"Head scan cooldown is slow ({scan_cd:.1f}s) {why} — VE-44B (4.8s) or KASUAR/44Z (3.6s) enables faster re-locks.",
        })
    sys_rec = float(stats.get("systemRecovery") or 100.0)
    if sys_rec > 0 and sys_rec < 85.0:
        issues.append({
            "severity": "tip",
            "text": f"Low Head System Recovery ({sys_rec:.0f}) — more vulnerable to Shock (Stun Gun) and Burn status buildup.",
        })
    if build.get("legs") == "KASUAR/42Z" and stats.get("totalLoad", 0) > stats.get("loadLimit", 1) * 0.92:
        issues.append({
            "severity": "tip",
            "text": "KASUAR/42Z has the lowest Reverse-Joint Load Limit (49,280, 2nd lowest overall) — watch weapon weight closely.",
        })

    # Arms <-> Melee / Recoil synergy
    if stats.get("lungingMeleeCount", 0) >= 1:
        if stats.get("armsMeleeSpec", 100) >= 130:
            strengths.append(f"Arms {build.get('arms')} (Melee Spec {stats['armsMeleeSpec']}) strongly amplify melee damage")
        elif stats.get("armsMeleeSpec", 100) < 110:
            issues.append({
                "severity": "tip",
                "text": f"Melee weapon equipped, but arms {build.get('arms')} only have Melee Spec {stats['armsMeleeSpec']} — BASHO or VP-46D/S noticeably boost punish damage.",
            })
        if leg_type == "Tank":
            issues.append({
                "severity": "warn",
                "text": "Tank legs lack a separate Booster, making melee lunges awkward — use Bipedal/RJ legs or swap to guns/cannons.",
            })
        elif booster and booster.get("Name") != "(NOTHING)":
            m_thrust = float(booster.get("MeleeAttackThrust") or 0.0)
            if m_thrust < 9500:
                issues.append({
                    "severity": "tip",
                    "text": f"Booster {booster['Name']} has low Melee Thrust ({m_thrust:.0f}) — KIKAKU / FLUEGEL / GRIDWALKER make melee lunges connect more reliably.",
                })
    elif any(u["Name"] == "DF-ET-09 TAI-YANG-SHOU" for u in offensive) and stats.get("armsMeleeSpec", 100) >= 145:
        issues.append({
            "severity": "tip",
            "text": "Note: TAI-YANG-SHOU (Explosive Thrower) does NOT scale with Arms Melee Spec.",
        })

    if any(u["Name"] == "DF-GA-09 SHAO-WEI" for u in offensive):
        issues.append({
            "severity": "tip",
            "text": "DF-GA-09 SHAO-WEI pauses firing during QB, melee, and AB startup.",
        })
        if stats.get("armsRecoilControl", 100) >= 135:
            issues.append({
                "severity": "tip",
                "text": "DF-GA-09 SHAO-WEI saturates Recoil Control even on heavy arms — stop spending arm weight on recoil and prioritize defense or tracking (e.g., EPHEMERA).",
            })

    if not stats.get("hasShaoWei") and stats.get("recoilLoad", 0.0) > stats.get("armsRecoilControl", 100) * RECOIL_WARN_FACTOR:
        spread_where = "at mid/long range" if stats.get("primaryRangeBand") in ("mid", "long") else "under sustained fire past ~60m"
        issues.append({
            "severity": "tip",
            "text": f"Sustained recoil exceeds Recoil Control ({stats['armsRecoilControl']}) on arms {build.get('arms')} — shots may spread {spread_where}.",
        })

    non_melee_firearms = stats.get("trackingFirearmCount", 0)
    if non_melee_firearms >= 1 and stats.get("armsFirearmSpec", 100) < LOW_FIREARM_SPEC_THRESHOLD and (
        stats.get("lungingMeleeCount", 0) == 0 or stats.get("primaryRangeBand") in ("mid", "long")
    ):
        band_txt = "mid/long-range guns" if stats.get("primaryRangeBand") in ("mid", "long") else "direct-fire guns"
        issues.append({
            "severity": "warn",
            "text": f"Arms {build.get('arms')} only have Firearm Spec {stats['armsFirearmSpec']} — weak Target Tracking for {band_txt}; consider arms with Firearm Spec ≥100.",
        })

    # PvE hazards & stagger/punish balance
    if any(u.get("_is_vertical_kinetic") for u in offensive):
        if not mission:
            issues.append({
                "severity": "tip",
                "text": "Vertical Missiles can hit ceilings in indoor/tight-corridor missions — Plasma Vertical (Vvc-70VPM) or MLT/DUO are more reliable indoors.",
            })
        elif not mission.get("is_arena") and "tight_corridor" in ((mission.get("terrain") or {}).get("tags") or []):
            issues.append({
                "severity": "warn",
                "text": "Vertical Missiles often hit ceilings in indoor PvE missions — Plasma Vertical (Vvc-70VPM) or MLT/DUO are more reliable.",
            })

    if stats.get("accImpactPerSec", 0.0) >= STRONG_STAGGER_ACC_IPS and stats.get("directDps", 0.0) >= STRONG_PUNISH_DIRECT_DPS:
        strengths.append(f"Balanced Stagger → Punish pairing (Acc. Impact {stats['accImpactPerSec']:.0f}/s, Direct DPS {stats['directDps']:.0f})")
    elif stats.get("hasStaggerPunishCombo") and stats.get("equippedUnitCount", 0) >= 2:
        strengths.append("Combines stagger-setup and burst-punish weapons")
    elif stats.get("enWeaponRatio", 0.0) < 0.45 and stats.get("accImpactPerSec", 0.0) < 220 and stats.get("equippedUnitCount", 0) >= 2:
        issues.append({
            "severity": "tip",
            "text": f"Slow Stagger buildup ({stats['accImpactPerSec']:.0f}/s) — bosses will take longer to open for Direct Hit.",
        })
    if stats.get("goodChargeCount", 0) >= 1:
        strengths.append(f"Strong charge-mode burst ({stats['goodChargeCount']} weapon{'s' if stats['goodChargeCount'] > 1 else ''})")
    if stats.get("coralWeaponCount", 0) >= 1:
        strengths.append("Coral weapons ignore enemy defense resistances (not boosted by EN Firearm Spec)")
    if stats.get("hasBurn"):
        strengths.append("Burn (ACS Failure) adds +50% incoming impact and pierces Pulse Armor/Shields")
    if stats.get("hasShock"):
        issues.append({
            "severity": "tip",
            "text": "Shock (Electrify) triggers true damage + mini-stagger; avoid proccing it right after ACS break (can interrupt stagger).",
        })
    if any(u.get("_has_full_charge") for u in offensive):
        issues.append({
            "severity": "tip",
            "text": "2-stage charge weapon equipped (KRSV/WLT 011): full charge hits hard but drains heavy ammo & heat.",
        })

    # Shield mechanics diagnostics
    shields = [u for u in units if u.get("_is_shield")]
    if shields:
        sh = shields[0]
        if sh["Name"] == "VE-61PSA":
            issues.append({
                "severity": "tip",
                "text": "VE-61PSA needs 4s idle for max mitigation — Quick Boosting resets that 4s timer.",
            })
        elif sh["Name"] == "IB-C03W4: NGI 028":
            dply_heat = int(sh.get("DplyHeatBuildup") or 450)
            if leg_type in ("Tetrapod", "Tank") and stats.get("chargeStanceCount", 0) >= 1:
                issues.append({
                    "severity": "warn",
                    "text": f"Coral Shield (NGI 028) drops during charged shots on Tetrapod/Tank legs, and QB adds {dply_heat} re-deploy heat.",
                })
            else:
                strengths.append("Coral Shield (NGI 028) covers 360° and stays up during stance shots")
                issues.append({
                    "severity": "tip",
                    "text": f"Coral Shield (NGI 028): Quick Boosting briefly drops and re-deploys the shield (+{dply_heat} heat).",
                })
        elif units[1]["Name"] != "(NOTHING)" or units[0].get("_has_hard_stance") or units[0].get("_has_charge_stance"):
            issues.append({
                "severity": "tip",
                "text": "Standard 180° shields drop when firing left-arm weapons (incl. melee) or right-arm stance/charged shots.",
            })
        if sh["Name"] == "SI-24: SU-Q5":
            issues.append({
                "severity": "tip",
                "text": "SI-24: SU-Q5 has the slowest shield cooling (88) — high overheat risk if staggered while guarding.",
            })
        if stats.get("expansion") in ("PULSE ARMOR", "TERMINAL ARMOR"):
            issues.append({
                "severity": "tip",
                "text": "Shields do NOT stack with Pulse Armor or Terminal Armor.",
            })
        if sh["Name"] != "IB-C03W4: NGI 028":
            issues.append({
                "severity": "tip",
                "text": "Standard 180° shields take extra accumulative impact against high-PA pulse weapons.",
            })

    # Specific missile/launcher caveats (Chrightt #8/#23/#24)
    if any(u.get("Description") in ORBIT_DESCS for u in offensive):
        issues.append({
            "severity": "tip",
            "text": "Deployable Orbits (ORBT/HUXLEY) auto-retract on any stagger or kick, forfeiting remaining salvos.",
        })
    if "Vvc-706PM" in off_names:
        issues.append({
            "severity": "tip",
            "text": "Vvc-706PM reloads 43% slower than 703PM (6.0s vs 4.2s) and overlapping plasma pools do not stack damage.",
        })
    if "BML-G2/P05MLT-10" in off_names:
        issues.append({
            "severity": "tip",
            "text": "10-cell MLT-10 starts reloading only after the 10th missile fires (can be interrupted by stagger).",
        })
    if "WR-0999 DELIVERY BOY" in off_names:
        issues.append({
            "severity": "tip",
            "text": "Delivery Boy stat sheet assumes 3 flyover passes; real moving-target hits average ~1.5 passes.",
        })
    if "BML-G1/P29CNT" in off_names:
        issues.append({
            "severity": "tip",
            "text": "Container Missile (P29CNT) is manual-aim only with a 12s reload (0 direct shell impact damage before sub-missiles deploy).",
        })
    if "EULE/60D" in off_names:
        issues.append({
            "severity": "tip",
            "text": "Pulse Shield Launcher (EULE/60D) blocks your own projectiles as well as enemy fire.",
        })

    ammo_imp = ((mission or {}).get("score_profile") or {}).get("ammo_importance")
    suppress_low_ammo_tip = bool(mission and (mission.get("is_arena") or ammo_imp == "low"))
    if stats.get("lowAmmoCount", 0) >= 2 and not suppress_low_ammo_tip:
        issues.append({
            "severity": "tip",
            "text": "Multiple low-ammo weapons — great for short boss fights, but may run dry on long missions.",
        })
    elif (
        mission
        and not mission.get("is_arena")
        and ((mission.get("score_profile") or {}).get("ammo_importance") == "high" or mission.get("length") == "long")
        and stats.get("sustainWeaponCount") == 0
        and stats.get("lowVolleyCount", 0) >= 2
    ):
        issues.append({
            "severity": "tip",
            "text": "No high-ammo sustain weapon or melee — multiple low-volley cannons can run dry clearing adds on long missions.",
        })

    bay_details = stats.get("bayDetails") or []
    if bay_details:
        parts_txt = ", ".join(
            f"{d['side']}: u={int(round(d['uArm']*100))}%/{int(round(d['uBack']*100))}% "
            f"({d['swPerSec']:.2f} sw/s, wait {int(round(d['waitFrac']*100))}%)"
            for d in bay_details
        )
        style_label = stats.get("swapStyle", "balanced")
        if style_label == "no_swap":
            style_label = "no_swap; est. 0.90s"
        issues.append({
            "severity": "tip",
            "text": (
                f"Weapon Bay ({len(bay_details)} side{'s' if len(bay_details) > 1 else ''}) "
                f"[{style_label}]: {parts_txt} — "
                "sustained DPS/Impact scaled for swap & reload/cool sharing."
            ),
        })

    if stats.get("armRangeMismatch"):
        issues.append({
            "severity": "tip",
            "text": "Primary arm weapons have mismatched engagement ranges — pairing closer-range guns improves FCS and arm synergy.",
        })
    elif stats.get("akimboPair"):
        strengths.append("Akimbo arm pairing boosts stagger/burst cadence")

    if build.get("rightArm") == "(NOTHING)" and stats.get("meleeCount", 0) >= 1:
        issues.append({
            "severity": "tip",
            "text": "Empty Right Arm saves weight and ammo while enabling Bare-Hand Punch stagger extensions (advanced S-Rank/hitless tactic).",
        })

    if mission:
        if build.get("expansion") == "PULSE ARMOR" and (mission.get("is_arena") or mission.get("boss")):
            strengths.append("Pulse Armor can be popped at duel start to block opening salvos for zero AP damage")
        traits = set(mission.get("recommended_traits") or [])
        has_short_gun = any(u.get("Description") in ("Shotgun", "Handgun", "Burst Handgun") for u in offensive)
        if has_short_gun and "mid_range" in traits and "close_range" not in traits:
            issues.append({
                "severity": "tip",
                "text": "Short-range guns (Shotgun/Handgun) may ricochet or lose damage at range on this mission — stay close or consider mid-range weapons.",
            })
        has_slow_proj = stats.get("slowProjCount", 0) >= 1
        if has_slow_proj and is_aerial_mission(mission):
            issues.append({
                "severity": "tip",
                "text": "Slow unguided projectiles (BulletSpeed ≤1200) can whiff agile/aerial targets — punish during stagger or close distance.",
            })
        if is_aerial_mission(mission):
            if stats.get("manualShortAoeCount", 0) >= 1:
                issues.append({
                    "severity": "tip",
                    "text": "Manual short-range AoE throwers (≤130m, non-tracking, hard firing stance) are very hard to land on fast/aerial enemies — save for ground brawls or stagger punish.",
                })
            elif stats.get("shortNonTrackingCount", 0) >= 1:
                issues.append({
                    "severity": "tip",
                    "text": "Ultra-short non-tracking weapons (≤130m) struggle to maintain contact against agile aerial enemies — stay aggressively close or swap to mid-range tracking guns.",
                })
        total_ammo_cost = stats.get("totalAmmoCost", 0)
        raw_bcr = mission.get("bullet_cost_rate")
        bcr = 1.0 if raw_bcr is None else float(raw_bcr)
        s_thr = mission.get("s_rank_threshold")
        if total_ammo_cost > 0 and bcr > 0.0 and s_thr is not None:
            # shortcut: empirical 30%/50% usage ratio from 9 S-Rank runs (12%–51% actual spend), tune with more data
            usage_ratio = 0.50 if mission.get("length") == "long" else 0.30
            est_ammo_cost = round(total_ammo_cost * usage_ratio)
            est_ammo_pts = est_ammo_cost * 0.055 * bcr
            if (s_thr > 0 and est_ammo_pts >= max(600.0, 0.30 * s_thr)) or (s_thr <= 0 and total_ammo_cost >= 150000):
                issues.append({
                    "severity": "tip",
                    "text": (
                        f"High ammo reserve ({total_ammo_cost:,} COAM; typical S-Rank spends ~{est_ammo_cost:,} COAM) "
                        "— avoid wasted shots if chasing S-Rank."
                    ),
                })

    sev_order = {"error": 0, "warn": 1, "tip": 2}
    issues.sort(key=lambda it: sev_order.get(it.get("severity", "tip"), 2))
    return {
        "archetype": archetype,
        "strengths": strengths[:4],
        "issues": issues[:6],
    }

"""Armored Core VI part database and derived stat calculator.

Formulas closely follow matteosal/ac6-advanced-garage (patch 1.09 data).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

UNIT_SLOTS = ("rightArm", "leftArm", "rightBack", "leftBack")
FRAME_SLOTS = ("head", "core", "arms", "legs")
INNER_SLOTS = ("booster", "fcs", "generator")
ALL_SLOTS = UNIT_SLOTS + FRAME_SLOTS + INNER_SLOTS + ("expansion",)

SINGLE_BULLET_RAPID_FIRE_UNITS = {
    "45-091 ORBT",
    "BO-044 HUXLEY",
    "MA-E-210 ETSUJIN",
    "MA-E-211 SAMPU",
    "MA-J-201 RANSETSU-AR",
}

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
        "Plasma Thrower", "Explosive Thrower", "Stun Baton",
    }
    is_shield = desc in shield_descs
    is_melee = desc in melee_descs or "ConsecutiveHits" in u

    bullet_group = float(raw_atk[1]) if isinstance(raw_atk, list) else 1.0
    rf = float(u["RapidFire"]) if u.get("RapidFire") else math.nan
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
                mag_size = max(bullet_group, (math.ceil(1000.0 / heat_per_shot) - 1) * bullet_group)
                reload_time = cool_delay + heat_per_shot * (mag_size / bullet_group) / cool

    dps = 0.0
    ips = 0.0
    acc_ips = 0.0
    if not is_shield:
        if not math.isnan(rf) and rf > 0:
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
            dps = atk / reload_time
            ips = imp / reload_time
            acc_ips = acc / reload_time
        else:
            # Turret / special fallback
            dps = atk * 0.25
            ips = imp * 0.25
            acc_ips = acc * 0.25
        # Utility/puddle launchers rarely land 100% of theoretical damage on moving targets
        if desc in ("Napalm Bomb Launcher", "Pulse Shield Launcher", "Jamming Bomb Launcher"):
            dps *= 0.5
            ips *= 0.5
            acc_ips *= 0.5

    res["_atk"] = atk
    res["_imp"] = imp
    res["_acc"] = acc
    res["_dh_adj"] = dh_adj
    res["_dps"] = dps
    res["_ips"] = ips
    res["_acc_ips"] = acc_ips
    res["_direct_dps"] = dps * (dh_adj / 100.0)
    res["_is_shield"] = is_shield
    res["_is_melee"] = is_melee
    res["_range"] = float(u.get("IdealRange") or u.get("EffectiveRange") or 0.0)
    res["_atk_type"] = u.get("AttackType") or ""
    res["_is_missile"] = ("Missile" in desc) or ("Missle" in desc)
    is_autonomous = any(k in desc for k in ("Orbit", "Drone", "Turret"))
    res["_is_en_weapon"] = (
        u.get("AttackType") == "Energy"
        and not is_melee
        and not res["_is_missile"]
        and not is_autonomous
    )
    res["_damage_mit"] = float(u.get("DamageMitigation") or 0.0) if is_shield else 0.0
    res["_impact_damp"] = float(u.get("ImpactDampening") or 0.0) if is_shield else 0.0
    res["_recoil"] = float(u.get("Recoil") or 0.0)
    res["_rf_norm"] = 0.0 if math.isnan(rf) else rf
    res["_pa_interference"] = float(u.get("PAInterference") or 0.0)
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
        return kind == ("FCS" if slot == "fcs" else slot.capitalize())

    def all_part_names_by_slot(self, weapon_bay: bool = True) -> dict[str, list[str]]:
        res: dict[str, list[str]] = {}
        for slot in ALL_SLOTS:
            if slot in UNIT_SLOTS:
                res[slot] = [p["Name"] for p in self.by_kind["Unit"] if self.can_fit_slot(p, slot, weapon_bay)]
            elif slot == "expansion":
                res[slot] = [p["Name"] for p in self.by_kind["Expansion"]]
            else:
                kind = "FCS" if slot == "fcs" else slot.capitalize()
                res[slot] = [p["Name"] for p in self.by_kind[kind]]
        return res

    def serialize_catalog(self) -> dict[str, Any]:
        """Minimal metadata for UI dropdowns, search, and leg-type filtering."""
        return {
            kind: [
                {"name": p["Name"], "legType": p.get("LegType")}
                for p in items
            ]
            for kind, items in self.by_kind.items()
        }


CATALOG = PartsCatalog()


def normalize_os_tuning(raw: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(DEFAULT_OS_TUNING)
    if not raw:
        return out
    for k, max_lvl in OS_LEVEL_MAX.items():
        try:
            v = int(raw.get(k, 0))
        except (TypeError, ValueError, OverflowError):
            v = 0
        out[k] = max(0, min(max_lvl, v))
    out["weapon_bay"] = bool(raw.get("weapon_bay", False))
    return out


def compute_ac_stats(build: dict[str, str | None], os_tuning: dict[str, Any] | None = None) -> dict[str, Any]:
    """Compute exact AC6 stats + optimization scores for a build."""
    os_t = normalize_os_tuning(os_tuning)

    head = CATALOG.get("Head", build.get("head"))
    core = CATALOG.get("Core", build.get("core"))
    arms = CATALOG.get("Arms", build.get("arms"))
    legs = CATALOG.get("Legs", build.get("legs"))
    if not (head and core and arms and legs):
        raise ValueError("Thiếu Frame part (Head/Core/Arms/Legs).")

    is_tank = legs.get("LegType") == "Tank"
    booster = CATALOG.none_booster if is_tank else CATALOG.get("Booster", build.get("booster"))
    fcs = CATALOG.get("FCS", build.get("fcs"))
    gen = CATALOG.get("Generator", build.get("generator"))
    exp = CATALOG.get("Expansion", build.get("expansion")) or CATALOG.none_expansion
    if not (fcs and gen) or (not is_tank and (not booster or booster.get("Name") == "(NOTHING)")):
        raise ValueError("Thiếu Inner part hợp lệ (Booster/FCS/Generator).")

    units = [CATALOG.get("Unit", build.get(s)) for s in UNIT_SLOTS]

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

    ap = head["AP"] + core["AP"] + arms["AP"] + legs["AP"]
    def_k = head["AntiKineticDefense"] + core["AntiKineticDefense"] + arms["AntiKineticDefense"] + legs["AntiKineticDefense"]
    def_e = head["AntiEnergyDefense"] + core["AntiEnergyDefense"] + arms["AntiEnergyDefense"] + legs["AntiEnergyDefense"]
    def_x = head["AntiExplosiveDefense"] + core["AntiExplosiveDefense"] + arms["AntiExplosiveDefense"] + legs["AntiExplosiveDefense"]

    # OS Tuning ACS Dynamic Deflection Control reduces incoming damage by up to 15%
    mit_mult = 1.0 + (os_t["mitigation"] * OS_STEP_PCT["mitigation"]) / 100.0
    eff_ap_k = ap * def_k / 1000.0 * mit_mult
    eff_ap_e = ap * def_e / 1000.0 * mit_mult
    eff_ap_x = ap * def_x / 1000.0 * mit_mult
    eff_ap_avg = (eff_ap_k + eff_ap_e + eff_ap_x) / 3.0

    # Slight durability bonus for equipped shield
    shield_bonus = sum(u.get("_damage_mit", 0.0) for u in units if u.get("_is_shield"))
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
    en_capacity = gen["ENCapacity"]
    en_supply_eff = 100.0 if en_shortfall else piecewise_linear(
        en_output - total_en_load,
        [(0.0, 1500.0), (1800.0, 9000.0), (3500.0, 16500.0)],
    )
    delay_factor = 2.0 - core["GeneratorSupplyAdj"] / 100.0
    en_recharge_delay = 1000.0 / gen["ENRecharge"] * delay_factor
    en_redline_delay = 1000.0 / gen["SupplyRecovery"] * delay_factor
    full_recharge = en_capacity / en_supply_eff + en_recharge_delay
    max_consec_qb = math.ceil(en_capacity / qb_en) if qb_en > 0 else 0

    # Offensive metrics with OS Tuning + Generator EN Firearm Spec + Arms Melee Spec + FCS synergy
    en_spec_mult = 1.0 + (gen["EnergyFirearmSpec"] - 100.0) * 0.005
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
    range_synergy_scores = []

    for u in units:
        if u["Name"] == "(NOTHING)" or u.get("_is_shield"):
            continue
        atk_t = u.get("_atk_type", "")
        dmg_mult = 1.0
        if u.get("_is_melee"):
            dmg_mult *= melee_spec_mult
            dmg_mult *= 1.0 + (os_t["melee"] * OS_STEP_PCT["melee"]) / 100.0
        else:
            if atk_t == "Kinetic":
                dmg_mult *= 1.0 + (os_t["kinetic"] * OS_STEP_PCT["kinetic"]) / 100.0
            elif atk_t == "Explosive":
                dmg_mult *= 1.0 + (os_t["explosive"] * OS_STEP_PCT["explosive"]) / 100.0
            elif atk_t == "Energy":
                dmg_mult *= 1.0 + (os_t["energy"] * OS_STEP_PCT["energy"]) / 100.0
                if u.get("_is_en_weapon"):
                    dmg_mult *= en_spec_mult

        # FCS range-band synergy
        if u.get("_is_missile"):
            syn = 0.75 + 0.0025 * (fcs["MissileLockCorrection"] + fcs["MultiLockCorrection"]) * 0.5
        elif u.get("_is_melee"):
            syn = 0.8 + 0.002 * fcs["CloseRangeAssist"] + 0.001 * (melee_boost / 5.0)
        else:
            rng = u.get("_range", 200.0)
            if rng < 140:
                assist = fcs["CloseRangeAssist"]
            elif rng < 260:
                assist = fcs["MediumRangeAssist"]
            else:
                assist = fcs["LongRangeAssist"]
            syn = 0.75 + 0.003 * assist
        range_synergy_scores.append(syn)

        total_dps += u["_dps"] * dmg_mult
        total_direct_dps += u["_direct_dps"] * dmg_mult * dh_os_mult
        total_ips += u["_ips"]
        total_acc_ips += u["_acc_ips"]

    avg_synergy = sum(range_synergy_scores) / len(range_synergy_scores) if range_synergy_scores else 0.75
    fcs_avg = (fcs["CloseRangeAssist"] + fcs["MediumRangeAssist"] + fcs["LongRangeAssist"]) / 3.0
    offensive_units = [u for u in units if u["Name"] != "(NOTHING)" and not u.get("_is_shield")]
    melee_count = sum(1 for u in offensive_units if u.get("_is_melee"))
    ranged_vals = [u.get("_range", 0.0) for u in offensive_units if not u.get("_is_melee") and u.get("_range", 0.0) > 0]
    avg_weapon_range = sum(ranged_vals) / len(ranged_vals) if ranged_vals else 0.0
    max_pa_interference = max((u.get("_pa_interference", 0.0) for u in offensive_units), default=0.0)
    pa_weapon_count = sum(1 for u in offensive_units if u.get("_pa_interference", 0.0) >= 200.0)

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
        "boostSpeed": round(boost_speed, 1),
        "qbSpeed": round(qb_speed, 1),
        "qbReloadTime": round(qb_reload, 2),
        "qbENConsumption": round(qb_en),
        "maxConsecQB": max_consec_qb,
        "abSpeed": round(ab_speed, 1),
        "upwardSpeed": round(upward_speed, 1),
        "meleeBoost": round(melee_boost, 1),
        "enCapacity": round(en_capacity),
        "enOutput": round(en_output),
        "enLoad": round(total_en_load),
        "enSupplyEfficiency": round(en_supply_eff),
        "enRechargeDelay": round(en_recharge_delay, 2),
        "enRedlineDelay": round(en_redline_delay, 2),
        "fullRechargeTime": round(full_recharge, 2),
        "totalWeight": round(total_weight),
        "totalLoad": round(legs_load),
        "loadLimit": round(legs_load_limit),
        "totalArmsLoad": round(arms_load),
        "armsLoadLimit": round(arms_load_limit),
        "overburdened": overburdened,
        "armsOverburdened": arms_overburdened,
        "enShortfall": en_shortfall,
        "valid": not (overburdened or arms_overburdened or en_shortfall),
        "legType": legs.get("LegType", ""),
        "dps": round(total_dps, 1),
        "directDps": round(total_direct_dps, 1),
        "impactPerSec": round(total_ips, 1),
        "accImpactPerSec": round(total_acc_ips, 1),
        "targetTracking": round(target_tracking, 1),
        "fcsAvg": round(fcs_avg, 1),
        "rangeSynergy": round(avg_synergy, 3),
        "meleeCount": melee_count,
        "avgWeaponRange": round(avg_weapon_range, 1),
        "maxPAInterference": round(max_pa_interference, 0),
        "paWeaponCount": pa_weapon_count,
        "expansion": exp_name,
        "equippedUnitCount": sum(1 for u in units if u["Name"] != "(NOTHING)"),
    }

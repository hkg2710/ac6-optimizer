# Design: Generalize Manual Short-Range AoE Weapons & Special Mission Logic

**Date:** 2026-12-30  
**Status:** Ready for user approval (builder check completed & findings resolved)

## Intent & Why

Two real-world AC6 mechanics caused `ac6-optimizer` to produce misleading recommendations (most visibly recommending `DF-ET-09 TAI-YANG-SHOU` in `#4 tetra_artillery` on `M43` — an upper-atmosphere infinite-EN aerial dogfight against V.IV Rusty):

1. **Manual short-range AoE throwers behave like close-range melee AoE, not guns or artillery.** `DF-ET-09 TAI-YANG-SHOU` (`Explosive Thrower`) has non-tracking manual aim, hard firing stance, ~110m combat range (`EffectiveRange = 125`), and an expanding explosive arc (`BlastRadius = 20`). Because it is not flagged `_is_melee`, it slipped past guards that already caught `44-143 HMMR` (`Plasma Thrower`), received `pve_hit_factor = 1.0`, earned `solo_reliable`/`stagger_setup` tags, and received `_has_hard_stance` bonuses in `mid_kinetic` (`+22`), `tetra_artillery` (`+65`), and `tank_juggernaut` (`+55`).
2. **Special mission flags (`infinite_en`, `stealth_enemies`, `aerial_mobility`/`aerial_boss`) were only partially wired into scoring, frame selection, and build diagnostics.** Most notably, `M43` (`infinite_en: true`) still scored `maxABDuration` on heavy/Tank builds, still picked Generators/Cores by `ENCapacity`/`ENRecharge`/`GeneratorSupplyAdj`/`BoosterEfficiencyAdj`, and still emitted EN-drain tips for `WLT 001` and `GILLS`. Similarly, `stealth_enemies` (`M10`, `M23-NG2`) didn't preserve fast-scan Heads in optimizer selection or reward fast scan on non-missile builds, and aerial missions didn't ensure top-`UpwardThrust` Boosters were retained in candidate selection.

## Goals, Non-Goals, and Anti-Goals

### Goals
- Classify manual short-range AoE weapons (`_is_manual_short_aoe`) and ultra-short non-tracking weapons (`_is_short_non_tracking`) from weapon attributes instead of hardcoding individual names.
- Keep `DF-ET-09 TAI-YANG-SHOU` honest in raw DPS/impact/pairing tags, prevent artillery/mid-range/kite archetypes and aerial missions from promoting it, while still allowing it to function reasonably when locked or in ground close-range/punish contexts.
- Make `infinite_en` missions completely ignore EN regeneration/drain/capacity/supply/efficiency in scoring, candidate selection, seeding, and diagnostics — while **always enforcing `ENOutput` feasibility (`enShortfall` / `valid`)** because AC6 still forbids deploying an EN-shortfall AC.
- Ensure `stealth_enemies` missions retain fast-scan Heads and factor scan cooldown into scoring even without homing missiles.
- Ensure aerial/high-vertical missions (`vertical_bonus >= 0.05`, `aerial_mobility`, or `aerial_boss`) retain high-`UpwardThrust` Boosters in optimizer selection and emit clear range warnings for manual short-range AoE / ultra-short non-tracking weapons.

### Non-Goals
- Do **not** alter `tight_corridor` (already prunes/penalizes `_is_vertical_kinetic` and `>=3` homing weapons) or `preset_ac` (`M39`, already warns `JAILBREAK` lock).
- Do **not** change `data/missions.json` or `data/parts_data.json` schemas.
- Do **not** penalize straight-firing tracking close-range weapons like `SB-033M MORLEY` (`Spread Bazooka`) or `VP-60LCD` (`Diffuse Laser Cannon`).
- Do **not** change `WB-0000 BAD COOK` (`Flamethrower`) `pve_hit_factor` on ground/MT-clearing missions (it streams continuously with reliable contact damage).

### Anti-Goals
- **No false `ENShortfall` bypass:** Never allow `infinite_en` to return builds that fail AC6's garage `ENOutput` check.
- **No blanket `_is_low_pve_utility` nerf:** Do not treat `TAI-YANG-SHOU` like `MA-T-223 KYORIKU` (0 damage utility); it remains a viable close-range ground/stagger-punish tool when locked.
- **No regressions to existing weapon/FCS exemptions:** Preserve `TAI-YANG-SHOU` ignoring `armsMeleeSpec`, scaling with Explosive OS tuning, staying excluded from `trackingFirearmCount`, and keeping its non-tracking FCS exemption.

## Constraints
- Preserve backward compatibility for direct callers of `_select_frame_inner_for_weapons` and `_matching_core_for_gen` (new `mission` / `infinite_en` parameters default to `None` / `False`).
- Follow existing codebase patterns (e.g., `hasChainsaw` in `stats.py`/`scoring.py`, `NON_TRACKING_DESCS` in `stats.py`).
- Keep `backend/stats.py` `_skip_warnings=True` fast path unchanged (only compute tip strings inside `analyze_build`).
- All existing unit tests in `tests/test_core.py` (plus new targeted regression tests) must pass.

## Approaches Considered

1. **Approach A — Targeted fix for `Explosive Thrower` + `infinite_en` only:** Smallest diff, fixes `TAI-YANG-SHOU` and `M43`, leaves `stealth_enemies` head selection and `aerial_mobility` booster selection untouched.
2. **Approach B — Attribute-based weapon classification + full special-mission audit *(Selected)*:** Defines `_is_manual_short_aoe` and `_is_short_non_tracking` by weapon stats (non-tracking, short range `<=130m`, AoE/hard-stance), wires all relevant special mission flags (`infinite_en`, `stealth_enemies`, `aerial_mobility`/`aerial_boss`/`vertical_bonus`) through `stats.py`, `scoring.py`, and `optimizer.py`, and verifies no unintended side effects on `MORLEY`, `VP-60LCD`, or `BAD COOK`.
3. **Approach C — Flag `Explosive Thrower` as `_is_low_pve_utility = True`:** Simplest one-line nerf, rejected because it unfairly equates a viable close-range AoE punish weapon with 0-DPS jamming launchers.

**Why Approach B:** Explicitly chosen by the user to systematically eliminate the whole class of weapon-role and special-mission blind spots carefully.

## Detailed Design

### 1. `backend/stats.py`

#### 1a. Attribute-based Unit Flags (`_augment_unit`)
Compute after `res["_range"]`, `res["_has_hard_stance"]`, and `blast_r`:
- `res["_is_short_non_tracking"]`:
  ```python
  (not is_shield)
  and (not res["_is_homing"])
  and (not res["_is_melee"])
  and (desc in NON_TRACKING_DESCS)
  and (desc != "Pulse Shield Launcher")
  and (0.0 < res["_range"] <= 130.0)
  ```
  Matches: `DF-ET-09 TAI-YANG-SHOU` (110m), `WB-0000 BAD COOK` (115m). Does **not** match `MORLEY`, `VP-60LCD`, `KYORAI`, `KYORIKU`, `THERAPIST`, `EULE/60D` (explicitly excluded defensive barrier, already `_is_low_pve_utility`), or `44-143 HMMR` (melee).
- `res["_is_manual_short_aoe"]`:
  ```python
  res["_is_short_non_tracking"] and res["_has_hard_stance"] and (blast_r >= 5.0)
  ```
  Matches: `DF-ET-09 TAI-YANG-SHOU` (and any future hard-stance short-range bomb/mine thrower). Does **not** match `WB-0000 BAD COOK` (`_has_hard_stance == False`).
- **Hit factor:** Multiply `pve_hit_factor` by `0.65` when `res["_is_manual_short_aoe"]` is `True` (before computing `_dps`, `_ips`, `_acc_ips`, `_direct_dps`, and `_pairing_tags`).
  - Wait: check evaluation order in `backend/stats.py`! `pve_hit_factor` is currently computed around line 378, while `_has_hard_stance`, `blast_r`, and `res["_range"]` are computed around lines 540–560. **Builder requirement:** compute `pve_hit_factor` cleanly using the exact same `desc`/`_range`/`blast_r`/`_has_hard_stance` (or hoist `blast_r`, `_range`, and `hard_stance_descs` check above line 378 so there is one single source of truth — preferred!).
  - Effect on `DF-ET-09 TAI-YANG-SHOU`:
    - `dps`: `368 → 239.2`
    - `direct_dps`: `700 → 455.0`
    - `ips`: `268 → 174.2`
    - `acc_ips`: `210 → 136.5`
    - `_pairing_tags`: automatically drops `solo_reliable` (`239.2 < 240.0`) and `stagger_setup` (`136.5 < 200.0`).

#### 1b. AC-Level Stats (`compute_ac_stats`)
Accumulate and expose in the returned stats dict (mirroring `hasChainsaw`):
- `manualShortAoeCount: int`
- `shortNonTrackingCount: int`

*(Left to builder: keep existing `non_homing` / `trackingFirearmCount` / `fcsRangeWarning` behavior unchanged.)*

#### 1c. Diagnostics (`analyze_build`)
- Hoist `infinite_en = bool((mission or {}).get("infinite_en"))` above the FCS block (~line 1588).
- Suppress under `infinite_en`:
  - `IB-C03F: WLT 001` EN-load/recharge tip (`stats.py:1588`)
  - Low-`enWeaponRatio` (`< 0.15`) high-`enFirearmSpec` (`>= 120`) "EN Output & Capacity" / "better EN flow" tips (`stats.py:1615-1626`)
  - `AG-J-098 JOSO` outclassed tip citing Capacity/Recharge/redline (`stats.py:1684-1688`) — on `M43`, `JOSO` is a legitimate lightest-weight generator for non-EN loadouts
  - `IA-C01B: GILLS` rapid-QB EN-drain tip (`stats.py:1699`)
  - `BC-0400 MULE` hover-EN-drain tip (`stats.py:1704`)
  - All existing tips already inside `if not infinite_en:` remain suppressed.
- Note: Keep `enShortfall` / `valid` error checks, high-`enWeaponRatio` low-`enFirearmSpec` damage warnings, and `enFirearmSpec < 95` damage/charge warnings active on `infinite_en` missions.
- Under `mission` with `"aerial_mobility"` in `recommended_traits` OR `"aerial_boss"` in `(mission.get("enemies") or {}).get("tags")`:
  - If `stats.get("manualShortAoeCount", 0) >= 1`: emit `tip` explaining that manual short-range AoE throwers (`<=130m`, hard firing stance, non-tracking) are very hard to land on fast/aerial enemies and work best for ground brawls or stagger punish.
  - Else if `stats.get("shortNonTrackingCount", 0) >= 1`: emit `tip` noting ultra-short non-tracking range (`<=130m`) struggles to maintain contact against agile aerial enemies.

### 2. `backend/scoring.py`

Define a small local helper `_is_aerial_mission(mission: dict[str, Any] | None) -> bool`:
```python
def _is_aerial_mission(mission: dict[str, Any] | None) -> bool:
    if not mission:
        return False
    traits = set(mission.get("recommended_traits") or [])
    enemy_tags = set((mission.get("enemies") or {}).get("tags") or [])
    return ("aerial_mobility" in traits) or ("aerial_boss" in enemy_tags)
```

#### 2a. `score_build`
- Compute `infinite_en = bool((mission or {}).get("infinite_en"))`.
- **Infinite EN:**
  - In `s_spd` heavy/Tank AB block: when `infinite_en`, use `ab_dur = 1.15` (infinite AB duration; only `abSpeed` differentiates).
  - Compute `eff_w_en = 0.0 if infinite_en else weights["en"]`, and use `eff_w_en` in both `raw` numerator and `total_w` denominator (so turning off `use_mission_preset` or dragging the EN slider on M43 cannot leak EN regen/capacity/delay/SupplyAdj/BoosterEffAdj into ranking).
  - Keep `enChargeEnLoadPeak` guard (`not infinite_en`) unchanged.
- **Manual short-range AoE archetype penalties:**
  - `tetra_artillery`: `-0.08` if `stats.get("manualShortAoeCount", 0) >= 1` (alongside `lungingMeleeCount`).
  - `missile_kite`: `-0.08` if `stats.get("manualShortAoeCount", 0) >= 1`.
  - `mid_kinetic`: `-0.05` if `stats.get("manualShortAoeCount", 0) >= 1`.
- **Aerial mission penalties (only when `mission and use_mission_preset and _is_aerial_mission(mission)`):**
  - `manual_cnt = stats.get("manualShortAoeCount", 0)` → `adj -= min(0.10, 0.05 * manual_cnt)`
  - `other_short_cnt = max(0, stats.get("shortNonTrackingCount", 0) - manual_cnt)` → `adj -= min(0.05, 0.025 * other_short_cnt)`
- **Stealth mission scan cooldown (physical mission rule, even if `use_mission_preset=False`):**
  - Extend the existing `scan_cd` adjustment (`scoring.py:356`) condition from `stats.get("homingWeaponCount", 0) >= 1` to `(stats.get("homingWeaponCount", 0) >= 1) or bool((mission or {}).get("stealth_enemies"))`. (Avoids double-stacking when a stealth mission also has homing weapons, and aligns `score_build` with `optimizer.py` and `stats.py`.)

#### 2b. `_unit_quick_score`
- Compute `infinite_en = bool((mission or {}).get("infinite_en"))` and use `eff_w_en = 0.0 if infinite_en else weights["en"]` for the `ENLoad` cost term.
- In `mid_kinetic`: change `u.get("_has_hard_stance") and desc != "Plasma Thrower"` to `u.get("_has_hard_stance") and desc != "Plasma Thrower" and not u.get("_is_manual_short_aoe")`; add `if u.get("_is_manual_short_aoe"): score -= 45.0`.
- In `tetra_artillery`: exclude `u.get("_is_manual_short_aoe")` from the `+65.0` hard/charge stance bonus and subtract `65.0`.
- In `tank_juggernaut`: exclude `u.get("_is_manual_short_aoe")` from the `+55.0` hard-stance/weight bonus (no extra penalty — ground tanks can still use it when appropriate/locked).
- In `missile_kite`: subtract `70.0` if `u.get("_is_manual_short_aoe")`.
- Aerial mission context (`mission and use_mission_preset and _is_aerial_mission(mission)`):
  - If `u.get("_is_manual_short_aoe")`: `score -= 70.0`.
  - Else if `u.get("_is_short_non_tracking")`: `score -= 35.0`.

*(Note: verify `44-143 HMMR` in `tetra_artillery`/`mid_kinetic`/`tank_juggernaut`/`missile_kite` — already handled by `_is_melee` and `desc != "Plasma Thrower"`. Do not double-penalize it.)*

### 3. `backend/optimizer.py`

Update `_select_frame_inner_for_weapons` and `_matching_core_for_gen` with optional mission context (default `None` / `False` for backward compatibility):

```python
def _select_frame_inner_for_weapons(
    cands: dict[str, list[str]],
    wp: dict[str, Any],
    archetype_id: str,
    weights: dict[str, float],
    mission: dict[str, Any] | None = None,
    use_mission_preset: bool = True,
) -> dict[str, list[str]]:
```
and
```python
def _matching_core_for_gen(gen_name: str, cores: list[str], infinite_en: bool = False) -> str:
```

When `mission` is provided:
- **`infinite_en = bool(mission.get("infinite_en"))`** (applies even if `use_mission_preset=False`, because infinite EN is a physical rule of the mission, not a preset preference!):
  - `gen_key`: rank by `-Weight` (normalized) + mild `ENOutput` adequacy + `EnergyFirearmSpec` bonus (when `wp["en_ratio"] >= 0.35`). Do **not** include `ENCapacity`, `ENRecharge`, or Combustion/Coral bonuses.
  - `gens_picked`: top 4 by `gen_key` + top 2 `ENOutput` + top 2 lightest `Weight` + top 1 `EnergyFirearmSpec` (when `wp["en_ratio"] >= 0.15`).
  - `cores_picked`: **skip** `GeneratorSupplyAdj` and `BoosterEfficiencyAdj` slots; retain top 2 `GeneratorOutputAdj`, top 3 `AP + AttitudeStability*2`, and top 3 lightest `Weight`.
  - `_matching_core_for_gen(..., infinite_en=True)`: ignore `Coral -> SupplyAdj`; if `EnergyFirearmSpec >= 120` pick max `GeneratorOutputAdj`, else pick max `AP + AttitudeStability*2` (from `cores`).
  - `raw_cg_seeds` in `_optimize_frame_for_weapons`: skip the `(cores_sup[0], coral_gens[0])` seed when `infinite_en` is True; keep `(cores_out[0], gens_out[0])` and `(cores_out[0], best_en_spec_gen)` when `wp["en_ratio"] >= 0.35`, and add `(cores_ap[0], gens_light[0])` or `(cores_light[0], gens_light[0])` for lightweight infinite-EN speed builds.
  - `boosters_picked`: also retain the lowest `QBReloadTime` booster (e.g., `GILLS`, `ALULA`) when `infinite_en` is True.
- **`aerial_mode = bool(use_mission_preset and (_is_aerial_mission(mission) or float((mission.get("score_profile") or {}).get("vertical_bonus", 0.0)) >= 0.05))`**:
  - `boosters_picked`: retain top 2 by `UpwardThrust` (e.g., `GRIDWALKER`, `NGI 001`).
- **`stealth_mode = bool(mission.get("stealth_enemies"))`** (physical rule of the mission, applies even if `use_mission_preset=False`):
  - `heads_picked`: retain top 2 heads ranked by lowest `ScanStandbyTime` (tie-break highest `ScanDistance`).

*Wait — check one subtle detail:* Should `stealth_mode` and `aerial_mode` apply to `heads_picked` / `boosters_picked` as extra retained candidates (never removing existing AP/weight leaders)? Yes! Retaining 1–2 extra specialized candidates in `cores_picked`/`gens_picked`/`boosters_picked`/`heads_picked` never hurts non-specialized builds because `score_build` still picks the highest-scoring legal build.

*(Note: verify `optimize_builds` passes `mission` and `use_mission_preset` into `_optimize_frame_for_weapons` — already passed at line 998/999; check all callers of `_select_frame_inner_for_weapons` and `_matching_core_for_gen`.)*

### 4. Tests (`tests/test_core.py`)
Add focused unit tests covering:
1. `_is_manual_short_aoe` and `_is_short_non_tracking` flags:
   - `DF-ET-09 TAI-YANG-SHOU`: both `True`, `pve_hit_factor == 0.65`, `solo_reliable` / `stagger_setup` absent.
   - `WB-0000 BAD COOK`: `_is_short_non_tracking == True`, `_is_manual_short_aoe == False`, `pve_hit_factor == 1.0`.
   - `SB-033M MORLEY`, `VP-60LCD`, `44-143 HMMR`, `EULE/60D`: both `False`.
   - Existing `TAI-YANG-SHOU` tests (ignores `armsMeleeSpec`, scales with Explosive OS, excluded from `trackingFirearmCount`, FCS exemption) remain green.
2. Archetype & aerial mission scoring:
   - `M43 pve_auto` top 5 builds do **not** include `DF-ET-09 TAI-YANG-SHOU`.
   - `tetra_artillery` and `mid_kinetic` strongly prefer tracking artillery/rifles over `TAI-YANG-SHOU`.
   - `TAI-YANG-SHOU` locked on `M43` emits the aerial short-range AoE `tip` in `analyze_build`.
   - `WB-0000 BAD COOK` locked on `M43` emits the short-range non-tracking `tip`, and stays viable on ground MT missions.
3. `infinite_en` (`M43`):
   - `score_build` ignores EN weight/stats and `maxABDuration` even when `use_mission_preset=False` or custom EN slider = `100`.
   - `ENOutput` / `enShortfall` is **still** enforced (e.g., `VE-20B` + heavy EN cannons remains invalid).
   - `analyze_build` suppresses `WLT 001`, `JOSO`, low-`enWeaponRatio` `enFirearmSpec >= 120` EN-flow, `GILLS`, and `MULE` EN tips on `M43`.
   - `_select_frame_inner_for_weapons` on `M43` retains lightest/high-`ENOutput` gens, `OutputAdj`/`AP`/light cores (without reserving Coral `SupplyAdj` / `BoosterEfficiencyAdj` slots), and lowest-`QBReloadTime` booster.
4. `stealth_enemies` (`M10`, `M23-NG2`):
   - `_select_frame_inner_for_weapons` retains fast-scan Heads (`ScanStandbyTime`).
   - `score_build` rewards fast scan vs slow scan on `M10` even with zero homing weapons (including when `use_mission_preset=False`).
5. Aerial mission (`M43` / `M44`):
   - `_select_frame_inner_for_weapons` retains top-`UpwardThrust` Boosters.

## Left to the Builder
- Exact helper placement/naming (`_is_aerial_mission` imported by `optimizer.py` and `stats.py` from `scoring.py` or a shared small helper to avoid circular imports — note `scoring.py` imports from `stats.py`, so put `is_aerial_mission` in `backend/stats.py` or `backend/missions.py` to keep the import graph acyclic!).
- Minor tuning of `raw_cg_seeds` list order (keep max 6 unique seeds for runtime budget).
- Checking runtime of `tests/test_core.py` and `tests/test_app.js` / smoke tests after edits (if adding 1–2 extra candidates in `heads_picked`/`boosters_picked` slows `optimize_builds` noticeably, keep candidate caps tight).

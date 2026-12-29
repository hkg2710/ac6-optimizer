# Manual Short-Range AoE Weapons & Special Missions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix `ac6-optimizer` to classify manual short-range AoE throwers (`DF-ET-09 TAI-YANG-SHOU`) and ultra-short non-tracking weapons (`WB-0000 BAD COOK`) by stats rather than names, and handle `infinite_en` (`M43`), `stealth_enemies` (`M10`, `M23-NG2`), and aerial/high-vertical missions consistently across stats, scoring, optimization, and diagnostics.

**Architecture:** Define `HARD_STANCE_DESCS` and `is_aerial_mission(mission)` once in `backend/stats.py` so `stats.py`, `scoring.py`, and `optimizer.py` share a single acyclic source of truth. Compute `_is_short_non_tracking` and `_is_manual_short_aoe` before `pve_hit_factor` in `backend/stats.py` (scaling DPS/impact/pairing tags automatically), mirror those counts plus `infinite_en` and `stealth_enemies` in `backend/scoring.py`, and pass `mission`/`use_mission_preset` into frame/core selection and seeding in `backend/optimizer.py`.

**Tech Stack:** Python 3.11+, stdlib `unittest`, existing `ac6-optimizer` backend (`backend/stats.py`, `backend/scoring.py`, `backend/optimizer.py`).

**Spec:** [2026-12-30-thrower-and-special-missions-design.md](file:///d:/ac6-optimizer/docs/superpowers/specs/2026-12-30-thrower-and-special-missions-design.md)

## Global Constraints

- Do **not** alter `tight_corridor` or `preset_ac` (`M39`) behavior.
- Do **not** change `data/missions.json` or `data/parts_data.json` schemas.
- Do **not** penalize straight-firing tracking weapons (`SB-033M MORLEY`, `VP-60LCD`) or `EULE/60D` (`Pulse Shield Launcher`), and do **not** lower `WB-0000 BAD COOK` (`Flamethrower`) `pve_hit_factor` on ground missions.
- **Always enforce `ENOutput` feasibility (`enShortfall` / `valid`)** on `infinite_en` missions.
- Preserve existing `TAI-YANG-SHOU` exemptions (ignores `armsMeleeSpec`, scales with Explosive OS, excluded from `trackingFirearmCount`, non-tracking FCS exemption, Melee Spec tip).
- Keep `_select_frame_inner_for_weapons` and `_matching_core_for_gen` backward-compatible via optional default parameters (`mission=None`, `use_mission_preset=True`, `infinite_en=False`).
- Keep `compute_ac_stats(..., _skip_warnings=True)` fast path free of warning string generation.

## Review Focus

1. **`pve_hit_factor` evaluation order:** Computing `_is_manual_short_aoe` after `pve_hit_factor` would silently leave `TAI-YANG-SHOU` DPS/Impact/tags inflated — pin exact scaled numbers (`dps`, `direct_dps`, `ips`, `acc_ips`, `_pairing_tags`) in Task 1 tests.
2. **Charge-mode & `Compute` stats double-scaling:** Verify `TAI-YANG-SHOU` charge/direct DPS and OS scaling reflect `pve_hit_factor == 0.65` without double-multiplying — pin in Task 1 tests.
3. **`infinite_en` with `use_mission_preset=False` or custom EN weight `100`:** Physical infinite EN must still ignore EN regen/capacity/`maxABDuration`/tips while rejecting `enShortfall` builds (`VE-20B` + heavy EN cannons) — pin in Task 2 and Task 3 tests.
4. **`stealth_enemies` with `use_mission_preset=False` and zero homing weapons:** Both `score_build` and `_select_frame_inner_for_weapons` must still favor fast-scan Heads (`ScanStandbyTime`) — pin in Task 2 and Task 3 tests.
5. **Dual-role `M43` (`infinite_en` + `aerial_mobility` + `aerial_boss`):** Verify `M43 pve_auto` top 5 avoids `TAI-YANG-SHOU`, preserves lightweight `JOSO` without emitting false `JOSO`/`GILLS`/`WLT 001` EN tips, and retains top-`UpwardThrust` and lowest-`QBReloadTime` Boosters — pin in Task 3 tests.

---

### Task 1: Attribute-based Weapon Flags, Hit Factor & Diagnostics (`backend/stats.py`)

**Files:**
- Modify: `backend/stats.py:43-55`, `backend/stats.py:375-420`, `backend/stats.py:530-620`, `backend/stats.py:1100-1470`, `backend/stats.py:1580-1715`, `backend/stats.py:1950-1980`
- Test: `tests/test_core.py`

**Interfaces:**
- Produces:
  - `HARD_STANCE_DESCS: frozenset[str]` (module-level constant in `backend/stats.py`)
  - `is_aerial_mission(mission: dict[str, Any] | None) -> bool` (module-level helper in `backend/stats.py`)
  - Unit dict keys: `_is_short_non_tracking: bool`, `_is_manual_short_aoe: bool`
  - `compute_ac_stats(...)` return dict keys: `manualShortAoeCount: int`, `shortNonTrackingCount: int`

- [ ] **Step 1: Write failing tests in `tests/test_core.py`**

Add `test_manual_short_aoe_flags_and_diagnostics` verifying:
- `CATALOG.get("Unit", "DF-ET-09 TAI-YANG-SHOU")`: `_is_short_non_tracking` is `True`, `_is_manual_short_aoe` is `True`, `_pve_hit_factor == 0.65`, `dps` ≈ `239.2`, `direct_dps` ≈ `455.0`, `ips` ≈ `174.2`, `acc_ips` ≈ `136.5`, neither `"solo_reliable"` nor `"stagger_setup"` in `_pairing_tags`.
- `CATALOG.get("Unit", "WB-0000 BAD COOK")`: `_is_short_non_tracking` is `True`, `_is_manual_short_aoe` is `False`, `_pve_hit_factor == 1.0`.
- `SB-033M MORLEY`, `VP-60LCD`, `44-143 HMMR`, `EULE/60D`: both flags `False`.
- `compute_ac_stats` returns `manualShortAoeCount == 1` and `shortNonTrackingCount == 2` when equipping `BAD COOK` + `TAI-YANG-SHOU`; `TAI-YANG-SHOU` still yields higher DPS with `explosive=5` OS and equal DPS between `AC-2000 TOOL ARM` and `AA-J-123 BASHO`.
- `is_aerial_mission(get_mission("ch5_breach_the_karman_line"))` is `True`, and `is_aerial_mission(get_mission("ch1_investigate_baws_arsenal_no_2"))` is `False`.
- `analyze_build` on `M43`:
  - Suppresses `WLT 001` EN-load tip, `JOSO` outclassed tip, low-`enWeaponRatio` `enFirearmSpec >= 120` EN-flow/Capacity tips, `GILLS` rapid-QB EN-drain tip, and `MULE` hover-EN-drain tip (while still warning on low `enFirearmSpec` when `enWeaponRatio >= 0.45` and keeping `enShortfall` invalid).
  - Emits aerial short-range AoE `tip` when `TAI-YANG-SHOU` is equipped on `M43` (mentioning ~130m / manual / hard stance / aerial).
  - Emits ultra-short non-tracking `tip` when `BAD COOK` (without `TAI-YANG-SHOU`) is equipped on `M43`.

- [ ] **Step 2: Run the new test to verify it fails**

Run: `python -m unittest tests.test_core.CoreTests.test_manual_short_aoe_flags_and_diagnostics -v` (adjust class name if needed)
Expected: FAIL (`KeyError: '_is_short_non_tracking'` / `ImportError: is_aerial_mission`).

- [ ] **Step 3: Implement in `backend/stats.py`**

1. Hoist `HARD_STANCE_DESCS` as module-level `frozenset` right after `NON_TRACKING_DESCS`, and add `is_aerial_mission(mission: dict[str, Any] | None) -> bool` checking `"aerial_mobility"` in `recommended_traits` or `"aerial_boss"` in `(mission.get("enemies") or {}).get("tags")`.
2. In unit preprocessing (around lines 375–565), hoist `unit_range`, `blast_r`, `has_hard_stance`, `is_short_non_tracking` (excluding `desc == "Pulse Shield Launcher"` and requiring `not is_shield and not is_homing and not is_melee and desc in NON_TRACKING_DESCS and 0.0 < unit_range <= 130.0`), and `is_manual_short_aoe` (`is_short_non_tracking and has_hard_stance and blast_r >= 5.0`) above `pve_hit_factor`; multiply `pve_hit_factor *= 0.65` when `is_manual_short_aoe`. Reuse those exact locals for `res["_range"]`, `res["_has_hard_stance"]`, `res["_is_short_non_tracking"]`, `res["_is_manual_short_aoe"]`, and `res["_has_aoe"]` so there is one source of truth (ensure charge-mode stats also use the updated `pve_hit_factor` without double-applying it).
3. In `compute_ac_stats`: accumulate `manual_short_aoe_count` and `short_non_tracking_count` across `offensive_units` and return `"manualShortAoeCount"` and `"shortNonTrackingCount"`.
4. In `analyze_build`:
   - Hoist `infinite_en = bool((mission or {}).get("infinite_en"))` above the FCS block (~line 1588).
   - Gate `WLT 001` EN-load tip, low-`enWeaponRatio` (`< 0.15`) high-`enFirearmSpec` (`>= 120`) tips, `AG-J-098 JOSO` tip, `IA-C01B: GILLS` tip, and `BC-0400 MULE` Tetrapod tip with `not infinite_en`.
   - Keep `enShortfall`, `enWeaponRatio >= 0.45` low-`enFirearmSpec` warning, and `enFirearmSpec < 95` warning active.
   - Inside `if mission:`, when `is_aerial_mission(mission)`: emit `tip` for `manualShortAoeCount >= 1` (`else if shortNonTrackingCount >= 1` emit the ultra-short non-tracking `tip`).

- [ ] **Step 4: Run targeted tests**

Run: `python -m unittest tests.test_core -v` (or targeted test class/method first, checking existing `TAI-YANG-SHOU` and `M43` tests)
Expected: Task 1 test PASS; existing `TAI-YANG-SHOU`, `BAD COOK`, `EULE`, `M43` tests PASS.

---

### Task 2: Scoring & Quick-Score Rules (`backend/scoring.py`)

**Files:**
- Modify: `backend/scoring.py:10-20`, `backend/scoring.py:185-215`, `backend/scoring.py:345-368`, `backend/scoring.py:510-555`, `backend/scoring.py:725-865`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `is_aerial_mission`, unit keys `_is_manual_short_aoe` / `_is_short_non_tracking`, stats keys `manualShortAoeCount` / `shortNonTrackingCount` from Task 1.
- Produces: updated `score_build(...)` and `_unit_quick_score(...)` (same signatures).

- [ ] **Step 1: Write failing tests in `tests/test_core.py`**

Add `test_thrower_aerial_stealth_and_infinite_en_scoring` verifying:
- On `M43` (`infinite_en: true`), `score_build` produces identical scores regardless of custom EN weight (`0` vs `100`) and regardless of `maxABDuration` differences when `use_mission_preset=False`.
- `VE-20B` + heavy EN cannons (`VP-60LCD`/`FASAN/60E`) still returns `valid=False` / score `-1e9` on `M43`.
- `_unit_quick_score` ranks `SB-033M MORLEY` / `44-141 JVLN ALPHA` clearly above `DF-ET-09 TAI-YANG-SHOU` in `tetra_artillery`, `mid_kinetic`, and `missile_kite`, and penalizes `TAI-YANG-SHOU` (`-70`) and `BAD COOK` (`-35`) on `M43` (`aerial_mobility` + `aerial_boss`).
- `score_build` applies the matching penalties for `manualShortAoeCount` in `tetra_artillery` (`-0.08`), `missile_kite` (`-0.08`), `mid_kinetic` (`-0.05`), and on aerial missions (`-0.05` capped `-0.10`, other short non-tracking `-0.025` capped `-0.05`).
- On `M10` (`stealth_enemies: true`) with zero homing weapons and `use_mission_preset=False`, fast-scan Head (`KASUAR/44Z`, 3.6s) scores strictly higher than slow-scan Head (`HC-3000 WRECKER`, >=10s) when normalized to identical frame/combat stats or direct comparison via `score_build` helper delta.

- [ ] **Step 2: Run the new test to verify it fails**

Run: `python -m unittest tests.test_core.CoreTests.test_thrower_aerial_stealth_and_infinite_en_scoring -v`
Expected: FAIL.

- [ ] **Step 3: Implement in `backend/scoring.py`**

1. Import `is_aerial_mission` from `.stats`.
2. In `score_build`:
   - `infinite_en = bool((mission or {}).get("infinite_en"))`
   - In heavy/Tank AB block: `ab_dur = 1.15 if infinite_en else min(1.15, stats.get("maxABDuration", 4.0) / 6.5)`
   - Use `eff_w_en = 0.0 if infinite_en else weights["en"]` in both `total_w` and `raw`.
   - Extend `scan_cd` condition to `(stats.get("homingWeaponCount", 0) >= 1) or bool((mission or {}).get("stealth_enemies"))`.
   - Archetype penalties: `-0.08` for `manualShortAoeCount >= 1` in `tetra_artillery` and `missile_kite`; `-0.05` in `mid_kinetic`.
   - Aerial mission penalties (gated on `mission and use_mission_preset and is_aerial_mission(mission)`): `-min(0.10, 0.05 * manual_cnt)` and `-min(0.05, 0.025 * other_short_cnt)`.
3. In `_unit_quick_score`:
   - `infinite_en = bool((mission or {}).get("infinite_en"))`; use `0.0 if infinite_en else weights["en"]` for the `ENLoad` cost term.
   - `mid_kinetic`: exclude `u.get("_is_manual_short_aoe")` from the `+22.0` hard-stance bonus and apply `-45.0`.
   - `tetra_artillery`: exclude `u.get("_is_manual_short_aoe")` from the `+65.0` stance bonus and apply `-65.0`.
   - `tank_juggernaut`: exclude `u.get("_is_manual_short_aoe")` from the `+55.0` hard-stance/weight bonus (no extra penalty).
   - `missile_kite`: apply `-70.0` if `u.get("_is_manual_short_aoe")`.
   - Aerial context (`mission and use_mission_preset and is_aerial_mission(mission)`): `-70.0` for `_is_manual_short_aoe`, else `-35.0` for `_is_short_non_tracking`.

- [ ] **Step 4: Run targeted tests**

Run: `python -m unittest tests.test_core.CoreTests.test_thrower_aerial_stealth_and_infinite_en_scoring -v`
Expected: PASS.

---

### Task 3: Mission-Aware Frame, Inner Part & Seed Selection (`backend/optimizer.py`)

**Files:**
- Modify: `backend/optimizer.py:10-25`, `backend/optimizer.py:736-912`, `backend/optimizer.py:989-1045`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `is_aerial_mission` from `backend.stats`.
- Produces:
  - `_select_frame_inner_for_weapons(cands, wp, archetype_id, weights, mission=None, use_mission_preset=True) -> dict[str, list[str]]`
  - `_matching_core_for_gen(gen_name, cores, infinite_en=False) -> str`

- [ ] **Step 1: Write failing tests in `tests/test_core.py`**

Add `test_optimizer_special_mission_selection` verifying:
- `optimize_builds(None, mission_id="ch5_breach_the_karman_line", preset_id="pve_auto", top_k=5)`:
  - Top 5 builds do **not** contain `DF-ET-09 TAI-YANG-SHOU`.
  - No returned build has `enShortfall=True`.
- `_select_frame_inner_for_weapons(..., mission=m43)`:
  - Retains lightest generator (`AG-J-098 JOSO` / `VP-20S`), highest-`ENOutput` generators, and `EnergyFirearmSpec` leader when `wp["en_ratio"] >= 0.15`.
  - Retains lowest-`QBReloadTime` booster (`IA-C01B: GILLS`) and top-2 `UpwardThrust` boosters (`BC-0200 GRIDWALKER` / `IB-C03B: NGI 001`).
  - Core list does not waste slots exclusively on Coral `SupplyAdj`/`BoosterEfficiencyAdj` (keeps `OutputAdj`, `AP+Stability`, and lightest cores).
- `_matching_core_for_gen("IB-C03G: NGI 000", cores, infinite_en=True)` does **not** select a Coral-`SupplyAdj`-only core over a higher `AP+Stability` core.
- `_select_frame_inner_for_weapons(..., mission=m10)` (`stealth_enemies`) retains top fast-scan Heads (`KASUAR/44Z`, `VE-44B`).
- `_select_frame_inner_for_weapons(..., mission=m44)` (`aerial_mobility`) retains top `UpwardThrust` Boosters.

- [ ] **Step 2: Run the new test to verify it fails**

Run: `python -m unittest tests.test_core.CoreTests.test_optimizer_special_mission_selection -v`
Expected: FAIL (`TypeError: unexpected keyword argument 'mission'`).

- [ ] **Step 3: Implement in `backend/optimizer.py`**

1. Import `is_aerial_mission` from `.stats`.
2. Update `_select_frame_inner_for_weapons` signature with `mission: dict[str, Any] | None = None, use_mission_preset: bool = True`:
   - `infinite_en = bool((mission or {}).get("infinite_en"))`
   - `stealth_mode = bool((mission or {}).get("stealth_enemies"))`
   - `aerial_mode = bool(mission and use_mission_preset and (is_aerial_mission(mission) or float((mission.get("score_profile") or {}).get("vertical_bonus", 0.0)) >= 0.05))`
   - When `infinite_en`:
     - `gen_key`: rank by light `Weight` + mild `ENOutput` adequacy + `EnergyFirearmSpec` bonus (when `wp["en_ratio"] >= 0.35`); drop `ENCapacity`, `ENRecharge`, and Combustion/Coral bonuses.
     - `gens_picked`: top 4 by `gen_key` + top 2 `ENOutput` + top 2 lightest `Weight` + top 1 `EnergyFirearmSpec` (if `wp["en_ratio"] >= 0.15`).
     - `cores_picked`: top 2 `GeneratorOutputAdj` + top 3 `AP + AttitudeStability * 2.0` + top 3 lightest `Weight` (skip `GeneratorSupplyAdj` and `BoosterEfficiencyAdj` slots).
     - `boosters_picked`: also retain lowest `QBReloadTime` booster (excluding `"(NOTHING)"`).
   - When `aerial_mode`:
     - `boosters_picked`: also retain top 2 by `UpwardThrust` (excluding `"(NOTHING)"`).
   - When `stealth_mode`:
     - `heads_picked`: also retain top 2 by `(ScanStandbyTime, -ScanDistance)` (excluding zero/missing scan standby times).
3. Update `_matching_core_for_gen(gen_name: str, cores: list[str], infinite_en: bool = False) -> str`:
   - When `infinite_en`: if `EnergyFirearmSpec >= 120`, return max `GeneratorOutputAdj`; else return max `AP + AttitudeStability * 2.0`.
4. Update `_optimize_frame_for_weapons`:
   - Pass `mission=mission, use_mission_preset=use_mission_preset` into `_select_frame_inner_for_weapons`.
   - Compute `infinite_en = bool((mission or {}).get("infinite_en"))` and pass it into `_matching_core_for_gen`.
   - Skip `(cores_sup[0], coral_gens[0])` seed when `infinite_en` is True, and add `(cores_ap[0], gens_light[0])` / `(cores_light[0], gens_light[0])` before slicing `[:6]`.

- [ ] **Step 4: Run full verification suite**

Run:
```powershell
python -m unittest discover -s tests -p "test_core.py" -v
```
And verify JS/smoke tests + inspect live `M43 pve_auto` output and `M43 locked TAI-YANG-SHOU` output via Python CLI check.
Expected: All tests PASS with 0 failures and 0 errors; `M43 pve_auto` top 5 contains no `TAI-YANG-SHOU`.

- [ ] **Step 5: Check `git diff --stat` and summarize**

Inspect modified files (do **not** commit unless requested by the user).

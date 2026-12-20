# Build Quality & Search Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Calibrate weapon range/lock-time/FCS modeling, tighten archetype identity scoring, and upgrade the optimizer search with capacity-budget pruning and joint `(core, generator)` + `legs[:5]` optimization.

**Architecture:** Fix weapon combat-range classification and missile lock-time cycle math at the source in `backend/stats.py`, then rebalance FCS/tracking/archetype scoring and upgrade `_generate_weapon_loadouts` + `_optimize_frame_for_weapons` in `backend/optimizer.py` while preserving the fast two-phase pipeline and deterministic output.

**Tech Stack:** Python 3.14, FastAPI/Pydantic, `unittest` (`python -m unittest discover -s tests -v`).

**Spec:** `docs/superpowers/specs/2026-12-21-build-quality-and-search-optimization-design.md`

## Global Constraints

- Preserve exact AC6 patch 1.09 mechanics in `compute_ac_stats` (weight breakpoints, overweight, `ENOutput = floor(ENOutput * 0.01 * CoreOutputAdj)`, Supply Efficiency, OS Tuning, Melee/EN Firearm Spec).
- Deterministic output: identical inputs always produce identical Top K builds in descending score order.
- Runtime budget: `optimize_builds(owned=None, preset_id="pve_auto")` on the full 231-part catalog must run in `<= 1.2s`.
- Do not modify `data/parts_data.json`, `data/missions.json`, `static/`, or `/api/optimize` & `/api/upgrades` schemas.
- User locks take precedence: builds with user-locked parts that contradict an archetype must still produce valid builds rather than returning empty/errors.

## Review Focus

- Weapons missing both `IdealRange` and `EffectiveRange` (e.g. `MA-T-223 KYORIKU`) must fall back cleanly without `TypeError` or `None` math in `_add_unit_derived_stats` (pinned in Task 1).
- User locking a hard-stance weapon (e.g. `EARSHOT`) under `missile_kite` or under tight leg filters must still produce valid builds rather than empty results (pinned in Task 2).
- Very tight Weight/EN budgets (e.g. locking lightweight `NACHTREIHER/42E` + heavy weapons in inventory) must trigger clean fallback in `_generate_weapon_loadouts` instead of returning zero loadouts (pinned in Task 3).
- Tank legs (`booster="(NOTHING)"`) inside `legs[:5]` + `(core, generator)` pair scanning must never crash or assign a non-`(NOTHING)` booster (pinned in Task 4).
- Full 231-part catalog `optimize_builds(owned=None, preset_id="pve_auto")` must complete in `<= 1.2s` despite expanded legs and pair scans (pinned in Task 4).

---

### Task 1: Combat-Realistic Weapon Derived Stats & Range Classification

**Files:**
- Modify: `backend/stats.py:185-267` and `backend/stats.py:744`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `parts_data.json` raw fields (`IdealRange`, `EffectiveRange`, `Description`, `BlastRadius`, `ReloadTime`, `HomingLockTime`, `HomingLockDelay`).
- Produces: accurate `u["_dps"]`, `u["_ips"]`, `u["_acc_ips"]`, `u["_direct_dps"]`, `u["_range"]`, and `u["_range_band"]` on every `CATALOG.by_kind["Unit"]` entry, consumed by `compute_ac_stats`, `analyze_build`, `_unit_quick_score`, and `_weapon_profile`.

- [ ] **Step 1: Write the failing test in `TestCatalogAndStats`**

Add `test_combat_range_and_homing_lock_cycle` to `TestCatalogAndStats` in `tests/test_core.py`:

```python
def test_combat_range_and_homing_lock_cycle(self) -> None:
    # Close/mid weapons lacking IdealRange must not be misclassified as long-range sniper weapons
    kranich = CATALOG.get("Unit", "KRANICH/60Z")
    morley = CATALOG.get("Unit", "SB-033M MORLEY")
    earshot = CATALOG.get("Unit", "EARSHOT")
    kyoriku = CATALOG.get("Unit", "MA-T-223 KYORIKU")
    self.assertEqual(kranich["_range_band"], "close")
    self.assertLess(kranich["_range"], 140.0)
    self.assertEqual(morley["_range_band"], "close")
    self.assertEqual(earshot["_range_band"], "mid")
    self.assertEqual(kyoriku["_range_band"], "mid")

    # Genuine long-range sniper/rail weapons keep long band
    ve60sna = CATALOG.get("Unit", "VE-60SNA")
    self.assertEqual(ve60sna["_range_band"], "long")

    # Slow-locking Active Homing missile cycle includes HomingLockTime + PvE reliability factor
    act02 = CATALOG.get("Unit", "BML-G3/P05ACT-02")
    duo03 = CATALOG.get("Unit", "BML-G1/P32DUO-03")
    self.assertLess(act02["_dps"], 120.0)
    self.assertGreater(duo03["_dps"], act02["_dps"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestCatalogAndStats.test_combat_range_and_homing_lock_cycle -v`
Expected: FAIL (`'KRANICH/60Z'` has `_range_band == 'long'`, `act02["_dps"] == 231.4`).

- [ ] **Step 3: Implement combat-range mapping and homing lock-time cycle in `backend/stats.py`**

In `_add_unit_derived_stats` (`backend/stats.py`):
1. In the `elif not math.isnan(reload_time) and reload_time > 0:` branch (`stats.py:194-197`), compute:
   `cycle = reload_time + (0.0 if math.isnan(lock_time) else lock_time) + (0.0 if math.isnan(lock_delay) else lock_delay)`
   and divide `atk`, `imp`, `acc` by `cycle`.
2. Right after the `Napalm/Pulse Shield/Jamming` 0.5x reliability block (`stats.py:204-207`), apply PvE reliability multipliers: `0.72` when `desc == "Active Homing Missile Launcher"`, and `0.75` when `desc == "Cluster Missile Launcher"`.
3. Define a compact `COMBAT_RANGE_BY_DESC: dict[str, float]` mapping for weapons where `IdealRange is None`:
   - `"Pulse Shield Launcher": 80.0`, `"Explosive Thrower": 110.0`, `"Flamethrower": 115.0`, `"Pulse Gun": 130.0`, `"Pulse Cannon": 135.0`
   - `"Napalm Bomb Launcher": 170.0`, `"Stun Bomb Launcher": 180.0`, `"Bazooka": 190.0`, `"Grenade Launcher": 200.0`, `"Plasma Rifle": 200.0`, `"Detonating Bazooka": 210.0`, `"Grenade Cannon": 210.0`, `"Multi Energy Rifle": 220.0`, `"Coral Rifle": 230.0`, `"Plasma Cannon": 250.0`
   - For `"Spread Bazooka"`: `135.0` if `float(u.get("BlastRadius") or 0.0) <= 40.0` else `200.0`.
   - When `u.get("IdealRange")` is present, keep `res["_range"] = float(u["IdealRange"])`; otherwise resolve from `COMBAT_RANGE_BY_DESC` with fallback `min(float(u.get("EffectiveRange") or 200.0), 230.0)` (for non-shield/non-melee/non-homing; homing/melee keep `EffectiveRange or 0.0`).
4. In `_range_band` classification (`stats.py:253-266`), remove the `or desc in ("Plasma Cannon", "Stun Needle Launcher", "Detonating Bazooka", "Grenade Launcher")` override so `"long"` triggers strictly on `res["_range"] >= 260.0` (which `VE-60SNA` and long-range rifles satisfy via `IdealRange >= 260`).
5. Align `analyze_build` (`stats.py:744`) close-range boundary from `avg_rng < 135` to `avg_rng < 140` to match `compute_ac_stats`.

- [ ] **Step 4: Run test and full suite to verify**

Run: `python -m unittest tests.test_core.TestCatalogAndStats -v`
Expected: PASS on all `TestCatalogAndStats` tests including `test_combat_range_and_homing_lock_cycle`.

- [ ] **Step 5: Commit**

```bash
git add backend/stats.py tests/test_core.py
git commit -m "fix(stats): use combat range bands and missile lock-time cycles"
```

---

### Task 2: FCS Weighting, Tracking Sensitivity & Archetype Identity Calibration

**Files:**
- Modify: `backend/optimizer.py:95-101`, `backend/optimizer.py:197-203`, `backend/optimizer.py:342-385`, `backend/optimizer.py:665-698`, `backend/optimizer.py:810-822`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: updated `_range`, `_range_band`, `_dps`, `_acc_ips` from Task 1.
- Produces: calibrated `score_build(...)`, `_unit_quick_score(...)`, and `ARCHETYPES["missile_kite"]["max_hard_stance"] = 0`.

- [ ] **Step 1: Write the failing test in `TestOptimizer`**

Add `test_fcs_matching_and_archetype_identity` to `TestOptimizer` in `tests/test_core.py`:

```python
def test_fcs_matching_and_archetype_identity(self) -> None:
    # Close-range melee_rush must not settle for weak starter FCS-G1/P01 or long-range VE-21A
    boss_res = optimize_builds(owned=None, preset_id="pve_boss", top_k=5)
    melee_builds = [b for b in boss_res["builds"] if b["archetype"] == "melee_rush"]
    self.assertTrue(melee_builds)
    self.assertNotIn(melee_builds[0]["build"]["fcs"], ("FCS-G1/P01", "VE-21A"))

    # Balteus mission top build must not pair close-range weapons with long-range VE-21A
    balt = optimize_builds(owned=None, mission_id="ch1_attack_the_watchpoint", top_k=3)
    self.assertNotEqual(balt["builds"][0]["build"]["fcs"], "VE-21A")

    # Full catalog preset identities: pve_tank leads with tank_juggernaut; pve_shield leads with pulse_breaker
    tank_top = optimize_builds(owned=None, preset_id="pve_tank", top_k=3)["builds"][0]
    self.assertEqual(tank_top["archetype"], "tank_juggernaut")
    shield_top = optimize_builds(owned=None, preset_id="pve_shield", top_k=3)["builds"][0]
    self.assertEqual(shield_top["archetype"], "pulse_breaker")

    # missile_kite must not equip hard-stance bazookas/cannons unless user-locked
    auto_res = optimize_builds(owned=None, preset_id="pve_auto", top_k=5)
    kite_builds = [b for b in auto_res["builds"] if b["archetype"] == "missile_kite"]
    for kb in kite_builds:
        self.assertEqual(kb["stats"]["hardStanceCount"], 0)

    # User locking a hard-stance weapon under tight leg/back constraints still yields valid builds
    locked_kite = optimize_builds(
        owned=None,
        preset_id="pve_auto",
        locked={"rightBack": "EARSHOT", "leftBack": "BML-G2/P03MLT-06", "legs": "KASUAR/42Z"},
        top_k=2,
    )
    self.assertIsNone(locked_kite["error"])
    self.assertGreaterEqual(len(locked_kite["builds"]), 1)

    # tetra_artillery must not pick short-range whip 44-143 HMMR
    tetra_builds = [b for b in auto_res["builds"] if b["archetype"] == "tetra_artillery"]
    for tb in tetra_builds:
        self.assertNotIn("44-143 HMMR", tb["build"].values())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestOptimizer.test_fcs_matching_and_archetype_identity -v`
Expected: FAIL (`FCS-G1/P01` or `VE-21A` selected, `pve_tank` #1 is `energy_spec`, `pve_shield` #1 is `melee_rush`, `tetra_artillery` picks `44-143 HMMR`).

- [ ] **Step 3: Calibrate `score_build`, `_unit_quick_score`, and `ARCHETYPES` in `backend/optimizer.py`**

1. In `ARCHETYPES["missile_kite"]` (`optimizer.py:95-101`): set `"max_hard_stance": 0`.
2. In `_generate_weapon_loadouts`'s `fits_archetype_identity(c4)` (`optimizer.py:810-822`): for `missile_kite`, require `sum(1 for u in us if u.get("_has_hard_stance")) == 0` (when no slot is user-locked to a hard-stance weapon, i.e., `locked_stance == 0`).
3. In `_unit_quick_score` (`optimizer.py:665-669`) for `tetra_artillery`: remove `and desc != "Plasma Thrower"` so all short-range melee weapons receive `-65.0`. In `score_build` (`optimizer.py:359-364`) for `tetra_artillery`: penalize `-0.08` if `stats.get("lungingMeleeCount", 0) >= 1` (not limited to `is_tetra`).
4. In `score_build` (`optimizer.py:197-202`):
   - `synergy = 0.52 + 0.48 * min(1.15, stats["rangeSynergy"])`
   - `track_factor = 0.78 + 0.22 * min(1.2, stats["targetTracking"] / 100.0)`
   - When `non_melee_firearms >= 1 and stats["rangeSynergy"] < 0.90`, subtract `min(0.09, 0.06 * ((0.90 - stats["rangeSynergy"]) / 0.10))` from `adj`.
5. In `score_build` preset blocks (when `not mission`):
   - `pve_tank` (`optimizer.py:342-346`): give `+0.10` for `is_tank`, plus `+0.07` when `archetype_id == "tank_juggernaut"`.
   - `pve_shield` (`optimizer.py:347-357`): add `+0.06` when `archetype_id == "pulse_breaker"` and `stats.get("maxPAInterference", 0.0) >= 200.0`. Also in `_unit_quick_score` (`optimizer.py:693`), avoid giving `melee_rush` the extra `+120 * pa/500` pulse bonus when `pulse_breaker` is the dedicated shield-breaker (apply full `+120` only for `pulse_breaker` or when `archetype_id != "melee_rush"`).

- [ ] **Step 4: Run test and full suite to verify**

Run: `python -m unittest tests.test_core.TestOptimizer.test_fcs_matching_and_archetype_identity -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/optimizer.py tests/test_core.py
git commit -m "feat(optimizer): calibrate FCS/tracking weights and archetype identities"
```

---

### Task 3: Capacity-Budget-Aware Weapon Beam Search

**Files:**
- Modify: `backend/optimizer.py:701-849`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `cands: dict[str, list[str]]`, `archetype_id: str | None` in `_generate_weapon_loadouts`.
- Produces: `_estimate_capacity_budget(cands: dict[str, list[str]], archetype_id: str | None) -> dict[str, float]` and budget-pruned `next_beam` in `_generate_weapon_loadouts`.

- [ ] **Step 1: Write the failing test in `TestOptimizer`**

Add `test_capacity_budget_pruning_and_tight_lock_fallback` to `TestOptimizer` in `tests/test_core.py`:

```python
def test_capacity_budget_pruning_and_tight_lock_fallback(self) -> None:
    from backend.optimizer import _build_candidates, _estimate_capacity_budget

    # Tight lightweight legs inventory: heavy cannons exceed leg capacity and should be pruned when lighter weapons exist
    owned_light = {
        "rightArm": ["DF-GA-08 HU-BEN", "MA-E-210 ETSUJIN"],
        "leftArm": ["DF-GA-08 HU-BEN", "HI-32: BU-TT/A"],
        "rightBack": ["VE-60LCB", "BML-G1/P20MLT-04"],
        "leftBack": ["VE-60LCB", "BML-G1/P20MLT-04"],
        "head": ["HC-2000 FINDER EYE"],
        "core": ["CC-2000 ORBITER"],
        "arms": ["AC-2000 TOOL ARM"],
        "legs": ["NACHTREIHER/42E"],
        "booster": ["BST-G1/P10"],
        "fcs": ["FCS-G1/P01"],
        "generator": ["AG-J-098 JOSO"],
        "expansion": [],
    }
    cands = _build_candidates(owned_light, {}, set(), None, False)
    budget = _estimate_capacity_budget(cands, "mid_kinetic")
    self.assertGreater(budget["weapon_weight_cap"], 0.0)
    self.assertGreater(budget["weapon_en_cap"], 0.0)

    res = optimize_builds(owned=owned_light, preset_id="pve_auto", top_k=3)
    self.assertIsNone(res["error"])
    self.assertGreaterEqual(len(res["builds"]), 1)
    self.assertTrue(all(b["stats"]["valid"] for b in res["builds"]))

    # Extreme impossible lock fallback must still not crash _generate_weapon_loadouts
    loadouts = _generate_weapon_loadouts(
        cands,
        {"ap": 50, "speed": 70, "stagger": 80, "damage": 90, "en": 60, "stability": 50},
        archetype_id="melee_rush",
        locked={"rightArm": "DF-GA-08 HU-BEN"},
    )
    self.assertGreaterEqual(len(loadouts), 1)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestOptimizer.test_capacity_budget_pruning_and_tight_lock_fallback -v`
Expected: FAIL (`ImportError: cannot import name '_estimate_capacity_budget'`).

- [ ] **Step 3: Implement `_estimate_capacity_budget` and Beam Search budget checks in `backend/optimizer.py`**

1. Implement `_estimate_capacity_budget(cands: dict[str, list[str]], archetype_id: str | None) -> dict[str, float]`:
   - Filter `legs` by `ARCHETYPES[archetype_id]["leg_types"]` (fallback to `cands["legs"]`).
   - Compute `max_total_weight_cap = max(l["LoadLimit"] + l["Weight"] for l in leg_objs)` and `min_leg_w = min(l["Weight"] for l in leg_objs)`, `min_leg_en = min(l["ENLoad"] for l in leg_objs)`.
   - Compute minimum weight & EN load across `head`, `core`, `arms`, `fcs`, and `booster` (`0.0` if all candidate legs are `Tank` else min booster weight/EN).
   - Compute `max_en_output = max(math.floor(g["ENOutput"] * 0.01 * max_core_out_adj) for g in gens)` using max `GeneratorOutputAdj` in `cands["core"]`.
   - Return `weapon_weight_cap = max(0.0, max_total_weight_cap - min_non_unit_w)`, `weapon_en_cap = max(0.0, max_en_output - min_non_unit_en)`, `min_non_unit_weight = min_non_unit_w`.
2. In `_generate_weapon_loadouts` (`backend/optimizer.py`):
   - Call `budget = _estimate_capacity_budget(cands, archetype_id)`.
   - Inside the inner loop over `ranked[slot]`, compute `cur_w = sum(CATALOG.get("Unit", p).get("Weight", 0.0) for p in combo)` and `cur_en = sum(CATALOG.get("Unit", p).get("ENLoad", 0.0) for p in combo)`.
   - If `not is_locked_slot`, skip candidate if `cur_w + u.get("Weight", 0.0) > budget["weapon_weight_cap"]` or `cur_en + u.get("ENLoad", 0.0) > budget["weapon_en_cap"]`.
   - For agile archetypes (`"melee_rush"`, `"missile_kite"`, `"mid_kinetic"`), if `cur_w + u.get("Weight", 0.0) + budget["min_non_unit_weight"] > 75000.0`, subtract `min(45.0, (est_total - 75000.0) / 300.0)` from `s` (replacing flat single-part weight thresholds with whole-loadout weight awareness).
   - Keep the existing `if not next_beam:` fallback so tight locks never return empty.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_core.TestOptimizer.test_capacity_budget_pruning_and_tight_lock_fallback -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/optimizer.py tests/test_core.py
git commit -m "feat(optimizer): add capacity-budget pruning to weapon beam search"
```

---

### Task 4: Expanded `Legs[:5]` + Joint `(Core, Generator)` Pair Optimization & Benchmark

**Files:**
- Modify: `backend/optimizer.py:1009-1017`, `backend/optimizer.py:1147-1288`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `score_build`, `compute_ac_stats`, `_select_frame_inner_for_weapons`, `_matching_core_for_gen` in `backend/optimizer.py`.
- Produces: upgraded `_optimize_frame_for_weapons` exploring `sel["legs"][:5]`, up to 6 synergistic `(core, generator)` seed pairs, and a cached `4x4` `(core, generator)` joint pair scan within `<= 1.2s` full-catalog runtime.

- [ ] **Step 1: Write the failing test in `TestOptimizer`**

Add `test_joint_core_gen_pair_and_full_catalog_latency` to `TestOptimizer` in `tests/test_core.py`:

```python
def test_joint_core_gen_pair_and_full_catalog_latency(self) -> None:
    import time

    # Scenario where 1-slot coordinate ascent from a low-OutputAdj core + Combustion gen gets stuck
    # and misses VE-20B + high-OutputAdj EPHEMERA core needed to power dual Energy weapons
    owned_en_pair = {
        "rightArm": ["VP-66LR"],
        "leftArm": ["VP-66LR"],
        "rightBack": ["VP-60LCS"],
        "leftBack": ["VP-60LCS"],
        "head": ["VP-44D"],
        "core": ["BD-011 MELANDER", "IA-C01C: EPHEMERA"],
        "arms": ["AR-011 MELANDER"],
        "legs": ["VP-422"],
        "booster": ["ALULA/21E"],
        "fcs": ["FCS-G2/P05"],
        "generator": ["VP-20C", "VE-20B"],
        "expansion": [],
    }
    res_pair = optimize_builds(owned=owned_en_pair, preset_id="pve_boss", top_k=1)
    self.assertIsNone(res_pair["error"])
    top = res_pair["builds"][0]
    self.assertEqual(top["build"]["generator"], "VE-20B")
    self.assertEqual(top["build"]["core"], "IA-C01C: EPHEMERA")

    # Tank legs must also work cleanly inside expanded legs[:5] + pair scan
    tank_res = optimize_builds(owned=None, preset_id="pve_tank", top_k=3)
    self.assertIsNone(tank_res["error"])
    self.assertEqual(tank_res["builds"][0]["build"]["booster"], "(NOTHING)")

    # Full 231-part catalog benchmark must remain <= 1.2s (allow modest CI margin <= 1.5s)
    t0 = time.perf_counter()
    full_res = optimize_builds(owned=None, preset_id="pve_auto", top_k=5)
    elapsed = time.perf_counter() - t0
    self.assertIsNone(full_res["error"])
    self.assertEqual(len(full_res["builds"]), 5)
    self.assertLessEqual(elapsed, 1.5, f"Full catalog optimize took {elapsed:.3f}s")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestOptimizer.test_joint_core_gen_pair_and_full_catalog_latency -v`
Expected: FAIL or inspect whether `VE-20B + EPHEMERA` is missed / check baseline behavior.

- [ ] **Step 3: Upgrade `_select_frame_inner_for_weapons` and `_optimize_frame_for_weapons` in `backend/optimizer.py`**

1. In `_select_frame_inner_for_weapons` (`optimizer.py:1010`): retain top `5` legs in `legs_picked = leg_pool_sorted[:5]` before appending light/high-load extras.
2. In `_optimize_frame_for_weapons` (`optimizer.py:1175-1288`):
   - Iterate `for leg in sel["legs"][:5]:`.
   - Maintain a per-`(leg)` memoized stats/score helper or `(core, generator)` pair-seed builder producing up to **6 unique `(core, gen)` seed pairs**:
     - Top `sel["generator"][:3]` paired with `_matching_core_for_gen(g, sel["core"])`.
     - `(cores_out[0], gens_out[0])`.
     - If `wp["en_ratio"] >= 0.35`, pair `(cores_out[0], max(sel["generator"], key=lambda g: CATALOG.get("Generator", g).get("EnergyFirearmSpec", 100)))`.
     - If any Coral generator is in `sel["generator"]`, pair `(max(sel["core"], key=lambda c: CATALOG.get("Core", c)["GeneratorSupplyAdj"]), coral_gen)`.
   - After pass 1 of coordinate ascent, run **1 joint `(core, generator)` pair scan** over `sel["core"][:4] x sel["generator"][:4]` (skipping the current `(cur["core"], cur["generator"])` and deduplicating via a `seen_cg` set per `(leg, cur["arms"], cur["head"], cur["booster"], cur["fcs"])` state) and keep any valid pair that beats `cur_score`, then run pass 2 of single-slot coordinate ascent if improved.
   - Measure `optimize_builds(owned=None, preset_id="pve_auto")` timing; if runtime exceeds `1.0s`, tighten `seen_cg` / pair scan to `sel["core"][:3] x sel["generator"][:3]` or `seed_pairs[:5]` so total latency stays comfortably `<= 1.2s`.

- [ ] **Step 4: Run full test suite and benchmark**

Run: `python -m unittest discover -s tests -v`
Expected: All tests PASS (0 failures, 0 errors), and run a diagnostic check across all 5 presets and 5 sample missions (`ch1_attack_the_watchpoint`, `ch3_destroy_the_ice_worm`, `ch4_intercept_the_redguns`, `ch4_reach_the_coral_convergence`, `ch5_bring_down_the_xylem`) to confirm build quality and latency.

- [ ] **Step 5: Commit**

```bash
git add backend/optimizer.py tests/test_core.py
git commit -m "feat(optimizer): expand legs search and add joint core-generator pair optimization"
```

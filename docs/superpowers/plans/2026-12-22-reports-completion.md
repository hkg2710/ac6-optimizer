# AC6 Optimizer Reports Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve `F-01` (`OsReinforce` save parser), all 7 Chrightt code discrepancies, both FightinCowboy false positives, both dsaBOSS tip additions, and `T-01` (standalone Python Playwright E2E smoke test + CI job).

**Architecture:** All stat/diagnostic/archetype fixes stay localized inside `backend/stats.py` and `backend/scoring.py` following existing conventions. `backend/save_parser.py` parses the verified 80-byte `OsReinforce` `<20I` block into `os_tuning` with a safe fallback when length != 80, and `static/app.js` applies it in memory without overwriting stored preferences. `T-01` lives in a separate `tests/test_e2e_smoke.py` + `requirements-dev.txt` + Ubuntu CI job so runtime dependencies stay minimal.

**Tech Stack:** Python 3.12+ (FastAPI, uvicorn, cryptography, unittest), Node 20+ (`node:test`), Playwright (dev-only for `T-01`).

**Spec:** [2026-12-22-reports-completion-design.md](file:///d:/ac6-optimizer/docs/superpowers/specs/2026-12-22-reports-completion-design.md)

## Global Constraints

- Keep `requirements.txt` unchanged (Playwright goes in `requirements-dev.txt`).
- Do **not** alter PvE weapon/part weights using dsaBOSS PvP scores.
- Do **not** change `pve_hit_factor` or melee cycle heuristic values (`D-05` remains unchanged/documented).
- Preserve `save_parser.py` read-only, Steam-path-locked, 100 MB RAM-limit behavior.
- Keep `effectiveFiringStance = 0` for hovering Tetrapod and keep `pulse_breaker` / `pve_shield` working with existing `maxPAInterference` tests.
- Keep `compute_ac_stats(..., _skip_warnings=True)` omitting `"fcsRangeWarning"`.

## Review Focus

1. `OsReinforce` payload with unexpected length (e.g., 40 or 100 bytes) must fall back to `os_status = "present_manual"` without raising `struct.error`.
2. `OsReinforce` with out-of-range level (e.g., `99` in a level slot) must clamp cleanly to `maxLv` instead of passing invalid OS bonuses to `compute_ac_stats`.
3. `applySaveData` receiving `os_status = "parsed"` must populate `state.osTuning` (including `weapon_bay` and `expansions`) without overwriting `localStorage`.
4. Build with `WB-0000 BAD COOK` (Flamethrower) + `P10SLT` must not emit a close-range FCS assist warning; a mixed-tracking build (`P10SLT` + `NACHTREIHER/46E` + homing weapon) must not emit a generic FCS range warning.
5. `AURORA` equipped with `VE-20B` (EN Firearm Spec `150`) must show higher DPS than with `VP-20C` (spec `100`) by **more** than the damage multiplier alone because reload time also scales (`2.0 - spec/100`), and `ChargeEnergyLoad` peak must never produce `ZeroDivisionError` even with `enShortfall`.

---

### Task 1: `F-01` — Parse `OsReinforce` 80-byte block in `save_parser.py` and wire UI

**Files:**
- Modify: `backend/save_parser.py`
- Modify: `static/app.js`
- Test: `tests/test_core.py`, `tests/test_app.js`

**Interfaces:**
- Produces: `parse_os_reinforce(os_sec: bytes | None) -> tuple[str, str, dict[str, Any] | None]` in `backend/save_parser.py`.
- `parse_save_bytes` / `parse_save_file` return `"os_tuning": dict | None` alongside `"os_status"` (`"missing" | "empty" | "parsed" | "present_manual"`) and `"os_message"`.
- `os_tuning` dict keys: `kinetic`, `energy`, `explosive`, `melee`, `direct_hit`, `mitigation`, `weapon_bay` (`bool`), `expansions` (`list[str]`), plus informational `repair_kits`, `access_speed`, `boost_kick`, `weight_control`, `manual_aim`, `quick_turn`.

- [ ] **Step 1: Update/add failing tests** in `tests/test_core.py` (update synthetic save test to expect `"parsed"` + `kinetic == 1`, add malformed-length fallback test, out-of-range clamping test, and real-save assertion verifying `{mitigation: 1, weapon_bay: True, expansions: ["ASSAULT ARMOR"]}` if local save is present) and `tests/test_app.js` (`applySaveData` handles `"parsed"` without mutating `localStorage`).
- [ ] **Step 2: Run tests to verify RED** (`python -m unittest tests/test_core.py -k TestSaveParser` and `node --test tests/test_app.js`).
- [ ] **Step 3: Implement `parse_os_reinforce` and wire into `_parse_save_bytes_inner` and `static/app.js` `applySaveData`**.
- [ ] **Step 4: Run tests to verify GREEN**.

### Task 2: Chrightt, FightinCowboy, and dsaBOSS Fixes in `backend/stats.py` & `backend/scoring.py`

**Files:**
- Modify: `backend/stats.py`
- Modify: `backend/scoring.py`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: existing `PartsCatalog`, `compute_ac_stats`, `analyze_build`, `classify_archetype`.
- Produces (new/updated fields in `compute_ac_stats` output):
  - `weightClass`: `"Lightweight"` when `total_weight < 62500.0` (was `65000.0`).
  - `enChargeEnLoadPeak`: `int` (max `enLoad` delta while charging any equipped weapon).
  - `enChargeSupplyEff`: `int` (derived `enSupplyEfficiency` at peak charge load).
  - `homingWeaponCount`, `primaryRangeBand`, `rangeSynergy` using `130.0` close-range cutoff.
  - `_fcs_range_warning(..., owned_fcs=None, arms_firearm_spec=None)` exempts `Flamethrower`, suppresses mixed-tracking (`MissileLockCorrection >= 120` & `arms_firearm_spec >= 115` & has ≥1 homing weapon), warns when non-homing firearm `_range > 390` (intercept cutoff).
  - `ORBIT_SALVOS_PER_OVERHEAT = 6` for `BO-044 HUXLEY` and `45-091 ORBT`.
  - One-shot weapons (`ReloadType == "Single Shot"` and no `RapidFire`) have `_recoil_load = 0.0`.
  - `AURORA` scales DPS/IPS/acc_ips by `1 / max(0.25, 2.0 - en_spec / 100.0)`.
  - `classify_archetype()` requires homing dominance (`primaryRangeBand == "missile"` or `homingWeaponCount * 2 >= offensive_count`) before returning `"missile_kite"`.
  - `analyze_build()` adds: `WLT 001` `+254 EN` tip vs `P05`, `enChargeSupplyEff` drop tip, `SHAO-WEI` recoil-saturation note, Tetrapod hover-only stance clarification, `LAMMERGEIER/40F` in Coral core tip, `GRIDWALKER` in Melee Thrust tip.
  - `scoring.py`: add concise caveat comment on post-1.05 `PAInterference` proxy status.

- [ ] **Step 1: Add failing unit tests** in `tests/test_core.py` covering every item above + Review Focus #4 and #5.
- [ ] **Step 2: Run new tests to verify RED**.
- [ ] **Step 3: Implement changes minimally in `backend/stats.py` and `backend/scoring.py`**.
- [ ] **Step 4: Run full Python test suite (`python -m unittest tests/test_core.py -v`) and verify GREEN**.

### Task 3: `T-01` — Standalone Python Playwright Smoke Test & CI Job

**Files:**
- Create: `requirements-dev.txt`
- Create: `tests/test_e2e_smoke.py`
- Modify: `.github/workflows/test.yml`

**Interfaces:**
- Uses real DOM IDs verified from `static/index.html`: `#demoSelect`, `#invCountBadge`, `#topBuildsList`, `#btnOptimize`, `.tab[data-tab="upgrades"]`, `#upgradesContent`, `#saveStatus`.
- Starts `uvicorn backend.main:app` on an ephemeral `127.0.0.1` port (`socket` port 0), checks `/api/init` returns 200, runs headless Chromium assertions (0 console errors, 0 HTTP >= 400, Demo Chapter 1 loads, Optimize renders cards, Upgrades tab renders), tears down process cleanly in `finally`.

- [ ] **Step 1: Create `requirements-dev.txt`, `tests/test_e2e_smoke.py`, and add `e2e` job to `.github/workflows/test.yml`**.
- [ ] **Step 2: Verify syntax (`python -m compileall -q backend tests`) and YAML validity**.

### Task 4: Final Verification & Summary

- [ ] Run `python -m compileall -q backend tests`
- [ ] Run `node --check static/app.js`
- [ ] Run `node --test tests/test_app.js`
- [ ] Run `python -m unittest tests/test_core.py -v`
- [ ] Review `git diff --stat` and confirm no unintended changes or regressions.

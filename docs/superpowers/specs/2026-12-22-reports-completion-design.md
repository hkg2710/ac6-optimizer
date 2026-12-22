# AC6 Optimizer — Completion Based on the 5 Analysis Reports

- **Date:** 2026-12-22
- **Base commit:** `0e95866` (`main`)
- **Scope selected by user:** Option C (all report-driven engine/heuristic fixes + `F-01` OS Tuning save parser + `T-01` Playwright smoke test; `D-05` documented as blocked pending in-game benchmark measurements)

## Intent & Why

Bring `ac6-optimizer` in line with the findings across the 5 reference documents in `docs/`:
1. `ac6-optimizer-issues-backlog.docx` (remaining open items: `F-01`, `T-01`, `D-05`)
2. `chrightt-ac6-playlist-analysis.docx` (7 code discrepancies verified against Patch 1.09)
3. `dsaboss-core-knowledge-playlist-analysis.docx` (2 tip-text improvements; explicit rule NOT to copy PvP weapon scores into PvE weights)
4. `fightincowboy-ac6-playlist-analysis.docx` (2 heuristic false positives)
5. `ac6-complete-mechanics-guide.md` (baseline mechanics through 1.07; superseded by Patch 1.09 data where they differ)

## Goals, Non-Goals, Anti-Goals

**Goals:**
- Resolve `F-01`: parse the 80-byte `OsReinforce` section (`u32[20]` in `OsReinforce.param` ID-ascending order, verified 4/4 against the user's real `AC60000.sl2` save) and auto-populate OS Tuning sliders, `weapon_bay`, and unlocked Core Expansions in the UI.
- Resolve all 7 Chrightt code discrepancies in `backend/stats.py` and `backend/scoring.py` cleanly and accurately.
- Resolve both FightinCowboy false positives in `backend/stats.py`.
- Apply both dsaBOSS tip-text additions (`LAMMERGEIER/40F`, `GRIDWALKER`).
- Resolve `T-01`: add a standalone Python Playwright E2E smoke test (`tests/test_e2e_smoke.py`) with `requirements-dev.txt` and a dedicated CI job in `.github/workflows/test.yml`.
- Keep all existing unit tests, JS tests, and data integrity checks passing, plus add targeted tests for every new behavior.

**Non-Goals:**
- Do **not** alter PvE weapon/part weights using dsaBOSS PvP tier scores.
- Do **not** modify `pve_hit_factor` or melee cycle heuristic numbers (`D-05`) without real in-game AC Test/boss benchmark measurements; keep them clearly marked as heuristic.
- Do **not** add Playwright to `requirements.txt` (keeps runtime install lightweight).
- Do **not** refactor unrelated modules or change skipped backlog items (`F-10`, `D-07`, `T-04`).

**Anti-Goals:**
- Breaking `save_parser.py` safety guarantees (read-only save access, Steam path locking, 100 MB RAM limit).
- Silently mis-mapping unverified `OsReinforce` slots (for `id=20` vs `id=30`, keep explicit comment noting ordering follows param ID / `textId`).
- Introducing false positives or regressions in existing optimizer diversity/preset tests.

## Approaches Considered

1. **Engine fixes only (no E2E, no `F-01`/`D-05`)** — smallest diff, low risk, leaves `T-01` and `F-01` open. Rejected because user chose full coverage (Option C).
2. **Engine fixes + Node `@playwright/test`** — adds `package.json`/`npm` toolchain the repo does not currently use. Rejected.
3. **Selected: Engine fixes + `F-01` (`OsReinforce` verified parser) + `T-01` (separate Python Playwright smoke test & `requirements-dev.txt`)** — minimal toolchain addition, matches repo's Python stack, closes every unblocked backlog and report item.

## Detailed Design

### 1. `F-01` — `OsReinforce` Save Parser (`backend/save_parser.py`, `static/app.js`)

**Verified binary layout:** 80 bytes = `<20I` in `OsReinforce.param` **ID-ascending** order:

| Index | Param ID | `maxLv` | `exp_lv1` | Meaning | Verified on user save |
|---:|---:|---:|---:|---|---|
| 0 | 10 | 5 | 2 | `kinetic` (+3%/lvl) | 0 |
| 1 | 20 | 5 | 2 | `energy` (+3%/lvl) | 0 |
| 2 | 30 | 5 | 2 | `explosive` (+3%/lvl) | 0 |
| 3 | 40 | 3 | 3 | `melee` (+5%/lvl) | 0 |
| 4 | 50 | 3 | 4 | `direct_hit` (+5%/lvl) | 0 |
| 5 | 1010 | 5 | 2 | `mitigation` (ACS Dynamic Deflection, +3%/lvl) | **1** (matches user) |
| 6–8 | 1011–1013 | 5 | 2 | unused (`textId=0`) | 0 |
| 9 | 2020 | 4 | 3 | Repair Kits Optimization (informational) | 0 |
| 10 | 3010 | 2 | 2 | Access Speed (informational) | 0 |
| 11 | 4010 | 1 | 3 | Weight Control | 0 |
| 12 | 5010 | 3 | 1 | `ASSAULT ARMOR` | **1** (matches user) |
| 13 | 5020 | 2 | 3 | `PULSE PROTECTION` | 0 |
| 14 | 5030 | 3 | 2 | `PULSE ARMOR` | 0 |
| 15 | 5040 | 1 | 5 | `TERMINAL ARMOR` | 0 |
| 16 | 5050 | 1 | 1 | Boost Kick | **1** (matches user) |
| 17 | 5060 | 1 | 2 | Manual Aiming | 0 |
| 18 | 5070 | 1 | 2 | `weapon_bay` | **1** (matches user + equipped `XUAN-GE` on `rightBack`) |
| 19 | 5080 | 1 | 1 | Quick Turn | 0 |

**Note (builder's call):** `id=10, 20, 30` follow param ID / `textId` order (`221000` Kinetic, `221010` Energy, `221020` Explosive). Add a one-line comment noting `20`/`30` haven't been toggled live on a save diff pair yet.

**API contract:**
- When `os_sec` exists and is 80 bytes: unpack `<20I`, clamp levels to `maxLv`, build `os_tuning` dict (`kinetic`, `energy`, `explosive`, `melee`, `direct_hit`, `mitigation`, `weapon_bay`, `expansions`), set:
  - `os_status = "empty"` if all bytes are 0
  - `os_status = "parsed"` if non-zero and valid 80 bytes (return `os_tuning` in response dict, human-readable `os_message` summarizing what was loaded)
- Fall back to `"missing"` / `"present_manual"` only if section is absent or length != 80.
- In `static/app.js` (`applySaveData`): when `data.os_status === "parsed"` and `data.os_tuning` is present, populate `state.osTuning` in memory (including `weapon_bay` and `expansions`) without overwriting stored endgame defaults if user switches modes (mirroring the `"empty"` behavior).

### 2. Chrightt 7 Findings (`backend/stats.py`, `backend/scoring.py`)

1. **FCS boundaries & warnings (`stats.py`):**
   - Change close-range threshold from `140` to **`130`** in `_range_band`, `_fcs_range_warning`, and `_compute_range_synergy` (`0–130m` Close, `130–260m` Mid, `260–390m` Long).
   - Add a tip warning when a non-homing, non-melee firearm has `_range > 390` (intercept tracking turns off past `390m`, hard lock breaks at `450m`).
   - Add a tip warning when `WLT 001` is equipped on a build whose `primaryRangeBand != "long"` and `enSupplyEfficiency < 4000` (flags the `+254 EN` premium over `P05`: 486 vs 232 EN Load).
2. **EN Firearm Spec charge/reload & Charge EN Load (`stats.py`):**
   - In `_add_unit_derived_stats`, store `_chg_time` and `_chg_en_load` (defaulting to regular `ENLoad` if absent) and `_reload_time_raw`.
   - In `compute_ac_stats`, compute `en_spec_time_mult = 2.0 - gen["EnergyFirearmSpec"] / 100.0`:
     - Scale `AURORA`'s reload/cycle DPS by `1 / en_spec_time_mult` (effective since patch 1.03.1; clamped safely against zero/negative).
     - Expose `enChargeEnLoadPeak` (worst-case `enLoad` delta if holding a weapon's `ChgENLoad`) and `enChargeSupplyEff` when any equipped weapon has `ChgENLoad > ENLoad`. Add a concise `tip` in `analyze_build` when charging drops `enChargeSupplyEff` severely (e.g., `< 1500` or `< 60%` of base `enSupplyEfficiency`).
     - Scale charge-mode DPS estimate inside `compute_ac_stats` only where needed (keep base `_add_unit_derived_stats` generator-independent).
3. **Recoil Control exceptions (`stats.py`, `scoring.py`):**
   - One-shot weapons (`ReloadType == "Single Shot"` and no `RapidFire`, e.g., `ZIMMERMAN`, `HALDEMAN`, `SWEET SIXTEEN`) set `_recoil_load = 0.0` (no continuous rapid-fire recoil buildup penalty).
   - `DF-GA-09 SHAO-WEI`: mark via stat/behavior note — keep its real recoil load (`3.0 * min(8, 14.3) = 24.0`), and in `analyze_build` add a concise note only if `SHAO-WEI` is equipped alongside low-recoil arms so users know `Shao-Wei` saturates recoil control. (Builder's call: avoid changing scoring penalty constants aggressively so existing builds aren't reshuffled.)
4. **Lightweight breakpoint label (`stats.py`):**
   - Change `weightClass` threshold from `65000.0` to **`62500.0`** to match `BOOST_BP` (`6.25`) and Chrightt/Patch 1.03.1+.
5. **Mixed Tracking false positive (`stats.py`):**
   - In `_fcs_range_warning`, suppress the generic close/mid FCS warning when `fcs["MissileLockCorrection"] >= 120` **and** `armsFirearmSpec >= 115` (intentional mixed-tracking setup like `P10SLT` + `NACHTREIHER/46E` — `#7 Sky Steel: Hunter`). Check `non_homing` vs `homing` balance: only suppress when the build actually carries ≥1 homing weapon.
6. **`PAInterference` & Tetrapod firing stance (`stats.py`, `scoring.py`):**
   - **Tetrapod stance:** keep `effectiveFiringStance = 0` when hovering (preserves `test_core.py:485` contract), and update the `analyze_build` strength string to explicitly clarify *"while hovering (grounded heavy back weapons still trigger stance)"*.
   - **`PAInterference`:** keep `maxPAInterference` and `pulse_breaker`/`pve_shield` classification working (existing tests assert `maxPAInterference >= 140/200/450` on `pve_shield`), **but** add a short caveat in code/UI-safe note that post-1.05 `PAInterference` is an approximate proxy rather than exact shield-break DPS. Do **not** zero out `pve_shield` scoring until true shield-break HP/hit params exist in `parts_data.json`.
7. **`HUXLEY` & `ORBT` salvo count (`stats.py`):**
   - Replace `active_time = 4.5` fallback with exact **`ORBIT_SALVOS_PER_OVERHEAT = 6`** (`mag_size = 6 * bullet_group`) for `BO-044 HUXLEY` and `45-091 ORBT`, retaining the Patch 1.09 `OverheatCoolingDelay` (`1.6s`) and `OverheatCoolingScale` (`0.85`).

### 3. FightinCowboy 2 Heuristic Refinements (`backend/stats.py`)

1. **Flamethrower / Manual Aim FCS warning exemption:**
   - Exclude `Description == "Flamethrower"` (`WB-0000 BAD COOK`) from `non_homing` FCS assist warnings (does not rely on red-reticle tracking).
   - *(Note on Manual Aim: the optimizer does not currently store a per-build `manual_aim` flag in `build` dicts, so keep `_fcs_range_warning` free of a speculative flag unless requested — builder's call.)*
2. **`classify_archetype()` hand-weapon priority:**
   - When `homingWeaponCount >= 2`, only classify as `missile_kite` if homing weapons represent the majority of offensive weapon weight (e.g., `band_msl` vs hand weapons, or no dual hand non-homing firearms like `Bad Cook` / `NB-Redshift` / `ML-Redshift` dominating). Specifically, expose `primaryRangeBand` (already computed by `dps + acc_ips`) and require `homing_dominant` (at least half of offensive weapons are homing, or `primaryRangeBand == "missile"`), so builds like `#18 Chef` (`2× Bad Cook` + `2× Laser Drone`) stay `mid_kinetic` instead of `missile_kite`.

### 4. dsaBOSS 2 Tip-Text Additions (`backend/stats.py`)

- Line ~1091 (`Coral` core Supply Adj tip): `(MAIN DISH, LAMMERGEIER/40F, HAL 826)`
- Line ~1118 (low Melee Thrust tip): `KIKAKU / FLUEGEL / GRIDWALKER`

### 5. `T-01` — Python Playwright E2E Smoke Test (`tests/test_e2e_smoke.py`, `requirements-dev.txt`, `.github/workflows/test.yml`)

- Create `requirements-dev.txt` containing `playwright>=1.48,<2`.
- Create `tests/test_e2e_smoke.py`:
  - Starts `uvicorn backend.main:app` on an ephemeral localhost port in a subprocess (or background thread), waits until `/api/init` returns 200.
  - Uses Playwright sync Chromium (headless) to:
    1. Load the app URL and assert 0 console errors & 0 HTTP ≥400 responses.
    2. Click Demo Chapter 1 → assert inventory badge updates and build cards render.
    3. Trigger Optimize → assert Top 5 cards render.
    4. Switch to Upgrades tab → assert upgrade recommendations render without JS errors.
  - Shuts down the server cleanly in `finally`.
- Update `.github/workflows/test.yml` to add a separate `e2e` job (Ubuntu only to stay fast) that installs `requirements.txt` + `requirements-dev.txt`, runs `python -m playwright install --with-deps chromium`, and executes `python tests/test_e2e_smoke.py`.

### 6. `D-05` Status

Left unchanged and documented explicitly: `pve_hit_factor` (Turret `0.4`, Napalm/Shield/Jamming `0.5`, Active Homing `0.72`, Cluster `0.75`) and melee cycle timing (`max(2.6 + 0.65 * ch, ...)`) cannot be verified from `param/`/`xml/` alone and require in-game AC Test/boss benchmark captures.

## Builder's Calls (Please Verify)

1. `OsReinforce` indices `[1]=20 (energy)` and `[2]=30 (explosive)` follow param ID / `textId` ascending order (all 4 non-zero slots `{5, 12, 16, 18}` verified against the user's save).
2. `PAInterference` keeps existing `pulse_breaker` / `pve_shield` classification with an explicit code caveat because `parts_data.json` lacks true shield-break DPS multipliers.
3. `Manual Aim` exemption in `_fcs_range_warning` is skipped because builds have no `manual_aim` flag (avoiding unrequested schema bloat).
4. `SHAO-WEI` keeps its real `_recoil_load` and gets a diagnostic note rather than silently zeroing recoil.
5. `T-01` runs as a separate Ubuntu-only CI job so normal `unittest` stays fast and `requirements.txt` stays minimal.

## Verification Plan

- `python -m compileall -q backend tests`
- `node --check static/app.js`
- `node --test tests/test_app.js`
- `python -m unittest tests/test_core.py -v` (with new unit tests covering `OsReinforce` parsing, `130m` FCS threshold, `>390m` intercept warning, `WLT 001` EN tip, `AURORA` EN Spec reload scaling, `ChgENLoad` peak efficiency, one-shot recoil exemption, `62,500` Lightweight breakpoint, mixed-tracking suppression, `HUXLEY`/`ORBT` 6 salvos, Flamethrower FCS exemption, `classify_archetype` homing dominance, and dsaBOSS tip strings)
- Run `tests/test_e2e_smoke.py` locally only if user consents to installing Playwright/Chromium (~150 MB), otherwise verify syntax and CI config cleanly and state clearly what was not executed locally.

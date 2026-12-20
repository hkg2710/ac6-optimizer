# Mission-Aware Build Advisor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add automatic/manual AC6 campaign mission detection and mission-tactical build analysis so `ac6-optimizer` tailors its Top 5 builds, warnings, and upgrade recommendations to each mission's enemies, terrain, boss damage profile, and length.

**Architecture:** Introduce a structured AC6 mission database (`data/missions.json` + `backend/missions.py`), parse `MissionFlag`/`MissionAchieve` read-only from `USER_DATA000` in `backend/save_parser.py` with inventory-based Chapter fallback, adapt `backend/optimizer.py` and `backend/main.py` to score and explain builds using mission profiles without double-stacking preset bonuses, and add Mission selection + Tactical Brief UI to `static/`.

**Tech Stack:** Python 3.10+, FastAPI, Pydantic, `unittest`, vanilla HTML/CSS/JS, Node.js (`node --check` for JS syntax verification).

**Spec:** `docs/superpowers/specs/2026-12-21-mission-aware-build-advisor-design.md`

## Global Constraints

- Read-only save access: never write, edit, or create `.sl2` files; keep `127.0.0.1:8765`, Steam path whitelist, and 100 MB upload cap intact.
- Conservative `save_flags` detection: `MissionFlag`/`MissionAchieve` live in `USER_DATA000` (`pt`, not `GameDataMan`); emit `detection_mode="save_flags"` and `confidence="high"` only when at least one mapped `save_mission_ids` entry matches, otherwise fall back to `inventory_inferred`.
- Do not block or crash optimization when `required_weapons` (e.g., `VE-60SNA` for Ice Worm) are missing, excluded, or blocked by locks: return valid builds plus `mission_warnings`.
- Keep free-mode workflow intact (`"— Tự do (Không theo Mission) —"`), and when clicking a Preset while a Mission is active, keep the Mission active (`use_mission_preset=False`) and replace generic preset bonuses with `mission["score_profile"]` (never double-stack).
- All UI copy and tactical summaries in Vietnamese, keeping official Garage part names and stat labels in English (`AP`, `Direct Hit`, `PA Interference`, `Upward Speed`).
- No new Python dependencies (`requirements.txt` unchanged); tests use `unittest` and direct FastAPI handler calls matching `tests/test_core.py`.

## Review Focus

1. **Truncated or missing `MissionFlag`/`MissionAchieve` sections in `.sl2`:** Parser must never raise `struct.error`/`IndexError` and must fall back cleanly to `inventory_inferred` (tested in Task 2).
2. **Unmapped or NG+ mission IDs alongside `MissionAchieve` `0xFF` vs `0..4` ranks:** Parser must not assign `confidence="high"` from unmapped IDs and must treat `rank == 0xFF` as unranked/attempted rather than cleared unless `MissionFlag` `state != 0` (tested in Task 2).
3. **Missing, excluded, or lock-blocked `required_weapons` (e.g., Ice Worm without `VE-60SNA`):** Optimizer must still return valid builds and populate `mission_warnings` without error (tested in Task 3).
4. **Unknown `mission_id` or `mission_id` combined with `use_mission_preset=False`:** Optimizer and API must handle unknown `mission_id` safely without `KeyError`, and `use_mission_preset=False` with `preset="pve_tank"` must apply Tank playstyle while keeping the mission's `score_profile` and brief (tested in Task 3 and Task 4).
5. **Auto-watch 6-second save reload vs initial load & manual selection (`static/app.js`):** Initial load auto-selects `recommended_mission_id` regardless of confidence, whereas `isAutoWatch` reload preserves manual mission or `"Tự do"` choice while refreshing suggestion pills (verified in Task 5).

---

### Task 1: Mission Tactical Database (`data/missions.json` & `backend/missions.py`)

**Files:**
- Create: `data/missions.json`
- Create: `backend/missions.py`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `backend.stats.CATALOG` (to validate `required_weapons` and `clue_parts`), `backend.optimizer.PRESETS` / `ARCHETYPES` IDs.
- Produces:
  - `backend.missions.MISSIONS_LIST: list[dict[str, Any]]`
  - `backend.missions.MISSION_CATALOG: dict[str, dict[str, Any]]`
  - `backend.missions.get_mission(mission_id: str | None) -> dict[str, Any] | None`
  - `backend.missions.summarize_mission(mission: dict[str, Any]) -> dict[str, Any]`
  - `backend.missions.validate_missions_catalog() -> list[str]`

- [ ] **Step 1: Write the failing test in `tests/test_core.py`**

Add `TestMissionsCatalog` verifying:
- `len(MISSIONS_LIST) >= 55` covering Chapters 1–5 (`{1, 2, 3, 4, 5}`), including `"NG"`, `"NG+"`, and `"NG++"` entries and branching `branch_group` entries.
- Every mission has unique `id` and `order`, `length in {"short", "medium", "long"}`, `preset_base in PRESETS`, every archetype in `preferred_archetypes` is in `ARCHETYPES`, `score_profile["defense_bias"]` keys are `{"kinetic", "energy", "explosive"}` summing within `[0.95, 1.05]`, and every entry in `required_weapons` / `clue_parts` exists in `CATALOG`.
- Verified Chapter 1 `save_mission_ids` (`2010`, `7900`, `7920`, `7970`, `7980`) exist on Chapter 1 missions; `ch3_ice_worm` requires `"VE-60SNA"`; Balteus (`ch1_attack_the_watchpoint`) has `shield_break_bonus > 0`.
- `validate_missions_catalog()` returns `[]`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestMissionsCatalog -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'backend.missions'`

- [ ] **Step 3: Create `data/missions.json` and `backend/missions.py`**

Create `data/missions.json` containing the full AC6 campaign missions across Chapters 1–5 (including Decision pairs and NG+/NG++ exclusive/alt missions) following the exact schema in Spec §5.1, with verified Chapter 1 IDs (`2010` on M01 Illegal Entry, `7900` on M02 Destroy Artillery Installations, `7920` on M03 Grid 135 Cleanup, `7970` on M05 Destroy the Tester AC, `7980` on M06 Attack the Dam Complex) and `[]` for unverified IDs.
Create `backend/missions.py` with `MISSIONS_LIST`, `MISSION_CATALOG`, `get_mission(mission_id)`, `summarize_mission(mission)`, and `validate_missions_catalog()` (checking schema, part names against `CATALOG`, `preset_base`, `preferred_archetypes`, and `defense_bias`).

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m unittest tests.test_core.TestMissionsCatalog -v`
Expected: PASS (all assertions in `TestMissionsCatalog` green)

- [ ] **Step 5: Commit**

```bash
git add data/missions.json backend/missions.py tests/test_core.py
git commit -m "feat: add AC6 campaign mission tactical catalog"
```

---

### Task 2: Read-Only Save Progress Extraction & Inference (`backend/save_parser.py`)

**Files:**
- Modify: `backend/save_parser.py:229-262`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `backend.missions.MISSIONS_LIST`, `backend.missions.MISSION_CATALOG`, `backend.save_parser._find_section`
- Produces:
  - `backend.save_parser.parse_mission_sections(pt: bytes) -> tuple[dict[int, int], dict[int, int]]` (returns `(mission_flags, mission_achieve)` safely from `USER_DATA000` `pt` starting at offset `4`)
  - `backend.save_parser.infer_mission_progress(mission_flags: dict[int, int], mission_achieve: dict[int, int], owned: dict[str, list[str]]) -> dict[str, Any]`
  - `parse_save_bytes()` and `parse_save_file()` include `"mission_progress"` key matching Spec §5.2.

- [ ] **Step 1: Write the failing tests in `tests/test_core.py`**

Add `TestMissionProgressParser` covering:
1. `test_save_flags_tier1_cleared_and_open_candidate`: synthetic `.sl2` with `MissionFlag` at `pt` (header `<II` `(256, 2)`, cleared `2010: 0x13`, `7900: 0x13`, `7920: 0x03`, `7970: 0x13`, open `7980: 0x00`) and `MissionAchieve` (count=4 with `0xFF` unranked entries) -> asserts `detection_mode == "save_flags"`, `confidence == "high"`, `recommended_mission_id` is Attack the Dam Complex (`7980`), and `2010`/`7970` are in `cleared_mission_ids`.
2. `test_mission_achieve_rank_vs_0xff`: `MissionFlag` empty, `MissionAchieve` has `(2010, 0)` (S-rank) and `(7980, 0xFF)` -> `2010` is cleared, `7980` is NOT marked cleared via `MissionAchieve` alone.
3. `test_unmapped_ids_fallback_to_inventory_inferred`: `MissionFlag` contains only unmapped ID `999999` -> `detection_mode == "inventory_inferred"`, `confidence in {"medium", "low"}`, valid `recommended_mission_id` and non-empty `candidate_mission_ids`.
4. `test_truncated_or_missing_mission_sections_safe`: existing minimal test `.sl2` without `MissionFlag`/`MissionAchieve` and truncated 6-byte `MissionFlag` / 7-byte `MissionAchieve` payloads -> no crash, falls back cleanly to `inventory_inferred`.
5. `test_local_save_if_present_parses_mission_progress`: if `discover_save_files()` finds a save, `parse_save_file()` returns valid `mission_progress` with `recommended_mission_id in MISSION_CATALOG`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestMissionProgressParser -v`
Expected: FAIL with `ImportError` (`infer_mission_progress` / `mission_progress` missing)

- [ ] **Step 3: Implement `parse_mission_sections` and `infer_mission_progress` in `backend/save_parser.py`**

Implement:
- `parse_mission_sections(pt: bytes) -> tuple[dict[int, int], dict[int, int]]`: locate `MissionFlag` and `MissionAchieve` in `pt` (`start=4`). Parse `MissionFlag` after 8-byte header in 8-byte `(mission_id, state)` strides until `mission_id == 0` or bounds end. Parse `MissionAchieve` as consecutive `<I count` lists of 5-byte `(mission_id, rank)` strides (`struct.unpack_from("<IB", ...)`), guarding every offset against `len(sec)`.
- `infer_mission_progress(mission_flags: dict[int, int], mission_achieve: dict[int, int], owned: dict[str, list[str]]) -> dict[str, Any]`:
  - Tier 1 (`save_flags`): map `save_mission_ids` to missions; cleared = `achieve.get(mid, 0xFF) != 0xFF` or `flags.get(mid, 0) != 0`; open = `mid in flags and flags[mid] == 0`. If any mapped mission matches, select `recommended_mission_id` (earliest open candidate by `order`, or next mission after highest cleared `order`), collect up to 4 `candidate_mission_ids` (including sibling `branch_group` missions), set `detection_mode="save_flags"`, `confidence="high"`.
  - Tier 2 (`inventory_inferred`): inspect `owned` parts against mission `clue_parts` and unique part count thresholds to infer Chapter 1–5, select `recommended_mission_id` and up to 4 `candidate_mission_ids`, `confidence="medium"` if clue parts matched else `"low"`.
- Attach `"mission_progress": infer_mission_progress(m_flags, m_achieve, owned_sorted)` in `_parse_save_bytes_inner`.

- [ ] **Step 4: Run tests to verify pass**

Run: `python -m unittest tests.test_core.TestMissionProgressParser -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/save_parser.py tests/test_core.py
git commit -m "feat: extract and infer mission progress from AC60000.sl2"
```

---

### Task 3: Mission-Aware Scoring, Loadout Generation, Explanations & Upgrades (`backend/optimizer.py`)

**Files:**
- Modify: `backend/optimizer.py:142-420,609-845,1267-1569`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `backend.missions.get_mission`, `backend.missions.summarize_mission`
- Produces:
  - `score_build(stats, weights, preset_id="pve_mission", archetype_id=None, mission=None) -> float`
  - `_select_active_archetypes(cands, preset_id, locked, mission=None, use_mission_preset=True) -> list[str]`
  - `_generate_weapon_loadouts(cands, weights, max_loadouts=6, preset_id="pve_mission", archetype_id=None, locked=None, required_weapons=None) -> list[tuple[str, str, str, str]]`
  - `_explain_build(build, stats, preset_id, archetype_id=None, baseline_stats=None, mission=None) -> list[str]`
  - `optimize_builds(..., mission_id: str | None = None, use_mission_preset: bool = True) -> dict[str, Any]` (adds `"mission"` and `"mission_warnings"` to return dict)
  - `compute_shop_upgrades(..., mission_id: str | None = None, use_mission_preset: bool = True) -> dict[str, Any]` (passes mission context to `optimize_builds` and `score_build`, includes `"mission"` and `"mission_warnings"`)

- [ ] **Step 1: Write the failing tests in `tests/test_core.py`**

Add `TestMissionOptimizer` covering:
1. `test_balteus_mission_prioritizes_shield_break_and_explanations`: running `optimize_builds` on `midgame` demo with Balteus mission (`ch1_attack_the_watchpoint`) returns `mission` summary, `mission_warnings == []`, top build includes PA Interference (`maxPAInterference >= 200`), and reasons mention Balteus/khiên/chiến thuật màn.
2. `test_long_mission_penalizes_low_ammo`: running on *Intercept the Redguns* (`ch4_intercept_the_redguns`, `length="long"`, `mt_swarm`) ranks ammo-sustainable loadouts ahead of double low-ammo weapons and favors AoE/sustain.
3. `test_ice_worm_requires_stun_needle_when_owned_and_warns_when_missing`:
   - On `full` inventory, Ice Worm mission (`ch3_destroy_the_ice_worm`) includes `"VE-60SNA"` in top build(s) and `mission_warnings == []`.
   - On `chapter1` inventory (missing `VE-60SNA`), or `full` with `"VE-60SNA"` excluded, or both shoulder slots locked to other weapons: still returns valid builds (`error is None`, `len(builds) >= 1`) and `mission_warnings` mentions `"VE-60SNA"`.
4. `test_use_mission_preset_false_respects_user_preset_without_double_stacking`: calling `optimize_builds(..., preset_id="pve_tank", mission_id="ch1_attack_the_watchpoint", use_mission_preset=False)` yields a Tank build in top results while retaining `res["mission"]["id"] == "ch1_attack_the_watchpoint"`; and `score_build` uses `mission["score_profile"]` instead of stacking `pve_shield`'s `+0.24` on top.
5. `test_unknown_mission_id_and_upgrades_with_mission`: unknown `mission_id="nonexistent"` returns cleanly (`mission=None`, `mission_warnings` or normal preset behavior without `KeyError`), and `compute_shop_upgrades(DEMO_PRESETS["chapter1"]["owned"], mission_id="ch3_destroy_the_ice_worm")` runs cleanly and surfaces `VE-60SNA` or mission-relevant upgrades.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestMissionOptimizer -v`
Expected: FAIL with `TypeError: optimize_builds() got an unexpected keyword argument 'mission_id'`

- [ ] **Step 3: Implement mission-aware logic in `backend/optimizer.py`**

Implement in `backend/optimizer.py`:
- In `score_build(..., mission=None)`: when `mission` is provided, skip the generic `if preset_id in ("pve_boss", "pve_mission", "pve_tank", "pve_shield"):` block (no double-stacking) and apply `mission["score_profile"]` modifiers:
  - `defense_bias`: weighted `mission_eff_ap` adjustment relative to `NORM_REF["effectiveAP"]`.
  - `length == "long"` / `ammo_importance == "high"`: extra penalty for `lowAmmoCount` and bonus for `aoe_bonus` when `aoeWeaponCount >= 1`.
  - `shield_break_bonus`: scale `maxPAInterference` bonus (`>=450`, `>=200`, `>=140`) cleanly.
  - `vertical_bonus` / `open_sky` / `aerial_boss`: reward `upwardSpeed`, `abSpeed`, Tetrapod `hoverSpeed`, and `enCapacity`; apply `tank_penalty` if `is_tank and eff_boost < 325`.
  - `tight_corridor`: small penalty for vertical kinetic missiles (`_is_vertical_kinetic`) or double homing launchers.
  - `required_weapons`: bonus when equipped loadout contains at least one required weapon.
- In `_select_active_archetypes(..., mission=None, use_mission_preset=True)`: when `mission` is active and `use_mission_preset` is `True`, prioritize `mission["preferred_archetypes"]` (filtered by available parts/legs as today); when `use_mission_preset` is `False`, use `preset_id`'s order.
- In `_generate_weapon_loadouts(..., required_weapons=None)`: if a required weapon is available in `cands["rightBack"]` or `cands["leftBack"]` (or arm slots) and not blocked by locks, seed/prioritize weapon combos containing it alongside normal beam search candidates.
- In `_explain_build(..., mission=None)`: append 1–2 concise Vietnamese bullets explaining mission fit (ammo/AoE for long missions, PA break for shield bosses, mobility/hover for aerial fights, boss defense bias, or required weapon equipped).
- In `optimize_builds` and `compute_shop_upgrades`: resolve `mission = get_mission(mission_id)`, apply `mission["preset_base"]` & `mission["weights"]` when `use_mission_preset=True` (still letting explicit `custom_weights` override), check `required_weapons` availability to build `mission_warnings`, and return `"mission": summarize_mission(mission) if mission else None` and `"mission_warnings": mission_warnings`.

- [ ] **Step 4: Run tests to verify pass**

Run: `python -m unittest tests.test_core.TestMissionOptimizer -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/optimizer.py tests/test_core.py
git commit -m "feat: add mission-aware scoring, loadout rules, and upgrades"
```

---

### Task 4: FastAPI Endpoints & Demo Progress (`backend/main.py`)

**Files:**
- Modify: `backend/main.py:130-262`
- Test: `tests/test_core.py`

**Interfaces:**
- Consumes: `backend.missions.MISSIONS_LIST`, `backend.missions.summarize_mission`, `backend.save_parser.infer_mission_progress`, `backend.optimizer.optimize_builds`, `backend.optimizer.compute_shop_upgrades`
- Produces:
  - `GET /api/meta` adds `"missions": [summarize_mission(m) for m in MISSIONS_LIST]` and `"chapters": [1, 2, 3, 4, 5]`
  - `GET /api/demo/{demo_id}` adds `"mission_progress": infer_mission_progress({}, {}, d["owned"])`
  - `OptimizeRequest` & `UpgradesRequest` add `mission_id: str | None = None` and `use_mission_preset: bool = True`

- [ ] **Step 1: Write the failing test in `tests/test_core.py`**

Extend `TestAPI.test_endpoints_direct` (or add `test_mission_api_endpoints`) verifying:
- `get_meta()` returns `"missions"` (non-empty list with `id`, `chapter`, `weights`, `preset_base`, `tactical_summary`) and `"chapters" == [1, 2, 3, 4, 5]`.
- `api_get_demo("chapter1")` and `api_get_demo("midgame")` return `"mission_progress"` with `detection_mode == "inventory_inferred"` and valid `recommended_mission_id`.
- `api_optimize(OptimizeRequest(owned=demo["owned"], mission_id="ch1_attack_the_watchpoint", use_mission_preset=False, preset="pve_tank"))` returns `res["mission"]["id"] == "ch1_attack_the_watchpoint"` and valid builds.
- `api_upgrades(UpgradesRequest(owned=demo["owned"], mission_id="ch3_destroy_the_ice_worm"))` returns `"mission"` and `"mission_warnings"`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests.test_core.TestAPI -v`
Expected: FAIL (`KeyError: 'missions'` / `ValidationError` or unexpected kwargs)

- [ ] **Step 3: Update `backend/main.py`**

Wire `MISSIONS_LIST`, `summarize_mission`, `infer_mission_progress`, `mission_id`, and `use_mission_preset` into `OptimizeRequest`, `UpgradesRequest`, `get_meta`, `api_get_demo`, `api_optimize`, and `api_upgrades`.

- [ ] **Step 4: Run test to verify pass**

Run: `python -m unittest tests.test_core.TestAPI -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/main.py tests/test_core.py
git commit -m "feat: expose mission metadata and mission_id in FastAPI routes"
```

---

### Task 5: Frontend Mission Selector, Auto-Select, Preset Integration & Brief (`static/`)

**Files:**
- Modify: `static/index.html:40-115`
- Modify: `static/style.css` (add styles for `.mission-panel`, `.mission-badge`, `.candidate-pills`, `.mission-brief-card`)
- Modify: `static/app.js:66-175,370-530,674-705,844-926`

**Interfaces:**
- Consumes: `/api/meta` (`missions`, `chapters`), `/api/saves/load` & `/api/saves/upload` & `/api/demo/{id}` (`mission_progress`), `/api/optimize` & `/api/upgrades` (`mission_id`, `use_mission_preset`, `mission`, `mission_warnings`).
- Produces:
  - Sidebar Mission selector grouped by Chapter 1–5 + `"— Tự do (Không theo Mission) —"` option
  - Detection badge (`Từ Save` / `Ước lượng (Tự chọn)` / `Chọn tay`) + 1-click `#missionCandidates` pills + `#btnUseSaveMission` when manual choice differs from save hint
  - `#missionBriefCard` above `#baselineAnalysis` displaying length, enemy summary, terrain summary, boss note, recommended archetypes, and `mission_warnings`

- [ ] **Step 1: Update `static/index.html` and `static/style.css`**

Add the Mission sidebar panel above `Mục tiêu tối ưu (Preset)` (`#missionStatusBadge`, `#btnUseSaveMission`, `#missionNote`, `#missionCandidates`, `#missionSelect`) and add `#missionBriefCard` inside `#tab-results` right after `#optimizeError`. Add clean dark-slate styling matching existing `--bg-panel`, `--border`, `--accent`, `--accent-2` tokens in `static/style.css`.

- [ ] **Step 2: Update `static/app.js` state and Mission handlers**

Implement in `static/app.js`:
- Add `missionId: null`, `useMissionPreset: true`, `missionSelectionMode: "auto"`, `missionProgress: null` to `state`.
- `renderMissionDropdown()`: populate `<optgroup>` for Chapters 1–5 plus `"— Tự do (Không theo Mission) —"`.
- `selectMission(missionId, { mode = "manual", triggerOptimize = true } = {})`: sets `state.missionId`, `state.missionSelectionMode = mode`, `state.useMissionPreset = true`; if `missionId` is set, copies `mission.preset_base` -> `state.preset` and `mission.weights` -> `state.weights` and re-renders presets/sliders; sets `state.upgradesDirty = true`.
- `renderMissionStatus()`: updates `#missionStatusBadge`, `#missionNote`, `#missionCandidates` pills (1-click switch), and toggles `#btnUseSaveMission` when `state.missionSelectionMode === "manual"` and save suggests a different mission.
- Preset click handler in `renderPresets()`: keeps `state.missionId` intact (does NOT clear it), sets `state.useMissionPreset = false`, updates `state.preset` + `state.weights`, re-renders sliders, and marks `upgradesDirty = true` (plus triggers `runOptimize()` only on explicit Optimize or consistent with current UI — keep existing UX: sliders/preset update immediately, user clicks TỐI ƯU BUILD or auto-optimize if already matching existing pattern; check existing `renderPresets()` behavior so we stay 100% consistent).
- `applySaveData(data, { isAutoWatch = false } = {})`:
  - Save `state.missionProgress = data.mission_progress || null`.
  - If `!isAutoWatch`: reset `state.missionSelectionMode = "auto"` and call `selectMission(recId, { mode: "auto", triggerOptimize: false })` whenever `recommended_mission_id` exists (even if confidence is `"medium"`/`"low"`).
  - If `isAutoWatch && state.missionSelectionMode === "auto"` and `recId`: update to `recId` seamlessly; if `state.missionSelectionMode === "manual"`: keep `state.missionId` untouched.
  - Call `renderMissionStatus()`, then `runOptimize()`.
- `runOptimize()` and `loadUpgrades()`: send `mission_id: state.missionId` and `use_mission_preset: state.useMissionPreset`.
- `renderResults()`: render `#missionBriefCard` (mission title, Chapter, length badge, enemies, terrain, boss note, preferred archetypes, and any `mission_warnings`), hiding it when `res.mission` is null; update `#upgradeNote` when mission is active.
- Ensure all dynamic mission strings pass through `escapeHtml()`.

- [ ] **Step 3: Verify JS syntax, backend tests, and live UI smoke check**

Run:
1. `node --check static/app.js` -> Expected: exit code 0, no syntax errors.
2. `python -m unittest tests/test_core.py -v` -> Expected: all tests PASS.
3. Start local uvicorn or verify `app.js` state logic with a quick Node/Python check confirming `applySaveData` auto-select + `isAutoWatch` preservation + Preset keeping Mission active.

- [ ] **Step 4: Commit**

```bash
git add static/index.html static/style.css static/app.js
git commit -m "feat: add mission selector, auto-detection UI, and tactical brief"
```

---

## Self-Review Checklist (Completed Before Handoff)

- **Spec coverage:** `data/missions.json` & `backend/missions.py` (Task 1), `MissionFlag`/`MissionAchieve` read-only parsing & conservative Tier 1/2 fallback (Task 2), mission-aware `score_build` replacing generic preset bonuses + `required_weapons` + `compute_shop_upgrades` (Task 3), FastAPI routes + Demo progress (Task 4), UI auto-select on load, preserve manual on `isAutoWatch`, keep Mission when switching Preset, and `#missionBriefCard` (Task 5) — 100% covered.
- **Type & name consistency:** `mission_id`, `use_mission_preset`, `mission_progress`, `recommended_mission_id`, `candidate_mission_ids`, `cleared_mission_ids`, `mission_warnings`, `get_mission`, `summarize_mission`, `infer_mission_progress` match across all tasks.
- **Review Focus tests:** All 5 edge cases have dedicated tests in Tasks 2, 3, 4, and 5.
